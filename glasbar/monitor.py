"""One background sampler for system widgets; no Tk calls or synthetic live values."""
from __future__ import annotations
from dataclasses import dataclass
from collections import deque
import ctypes as C
import math
import os
from pathlib import Path
from .gpu import GPUProvider
from .processes import ProcessCollector
import threading
import time
try:
    import psutil
except ImportError:
    psutil=None

MAX_HISTORY=121

@dataclass(frozen=True)
class Sample:
    time: float
    values: dict
    error: str = ''

@dataclass(frozen=True)
class Reading:
    current: Sample
    history: tuple[Sample,...] = ()

def key_for(bar):
    if bar.widget_type=='gpu':return 'gpu',-1 if bar.widget_gpu_auto else bar.widget_gpu
    if bar.widget_type=='network':return 'network',bar.widget_network
    if bar.widget_type=='disk':return 'disk',bar.widget_disk
    return bar.widget_type,''

def percent(value):
    if value is None:return None
    try:
        n=float(value)
        return min(100.,max(0.,n)) if math.isfinite(n) else None
    except (TypeError,ValueError,OverflowError):return None

def default_disk():
    return (os.environ.get('SystemDrive','C:').rstrip('\\/')+'\\') if os.name=='nt' else '/'

def disk_path(value):
    p=value.strip() or default_disk()
    if os.name=='nt':
        if len(p)==2 and p[1]==':':p+='\\'
        if p.startswith(('\\\\','//')) or len(p)<3 or p[1]!=':' or p[2] not in ('\\','/'):
            raise ValueError('Укажи путь локального тома (C:, D:)')
    return p

class NVML:
    """Read-only NVIDIA driver API; no administrator rights or external processes."""
    class Util(C.Structure):
        _fields_=[('gpu',C.c_uint),('memory',C.c_uint)]
    class Memory(C.Structure):
        _fields_=[('total',C.c_ulonglong),('free',C.c_ulonglong),('used',C.c_ulonglong)]
    def __init__(self):
        self.lib=None;self.initialized=False;self.retry_at=0.
    def _open(self):
        if self.initialized:return True
        now=time.monotonic()
        if now<self.retry_at:return False
        self.retry_at=now+30
        if os.name=='nt':
            candidates=[Path(os.environ.get('WINDIR','C:/Windows'))/'System32'/'nvml.dll',
                        Path(os.environ.get('ProgramW6432',os.environ.get('ProgramFiles','C:/Program Files')))/'NVIDIA Corporation'/'NVSMI'/'nvml.dll']
            paths=[str(p) for p in candidates if p.is_file()]
        else:paths=['libnvidia-ml.so.1']
        for path in paths:
            try:
                lib=C.CDLL(path)
                init=lib.nvmlInit_v2;init.argtypes=[];init.restype=C.c_int
                shutdown=lib.nvmlShutdown;shutdown.argtypes=[];shutdown.restype=C.c_int
                handle=lib.nvmlDeviceGetHandleByIndex_v2;handle.argtypes=[C.c_uint,C.POINTER(C.c_void_p)];handle.restype=C.c_int
                if init()!=0:continue
                self.lib=lib;self.initialized=True;return True
            except (OSError,AttributeError):continue
        return False
    def _call(self,name,args,*values):
        try:
            fn=getattr(self.lib,name);fn.argtypes=args;fn.restype=C.c_int
            return fn(*values)==0
        except (AttributeError,OSError):return False
    def count(self):
        if not self._open():return 0
        count=C.c_uint()
        return int(count.value) if self._call('nvmlDeviceGetCount_v2',[C.POINTER(C.c_uint)],C.byref(count)) else 0
    def read(self,index):
        if not self._open():raise RuntimeError('Драйвер NVIDIA/NVML недоступен')
        device=C.c_void_p()
        if not self._call('nvmlDeviceGetHandleByIndex_v2',[C.c_uint,C.POINTER(C.c_void_p)],index,C.byref(device)):
            raise RuntimeError(f'GPU {index} недоступна')
        name=C.create_string_buffer(96);util=self.Util();mem=self.Memory();temp=C.c_uint()
        n=self._call('nvmlDeviceGetName',[C.c_void_p,C.POINTER(C.c_char),C.c_uint],device,name,len(name))
        u=self._call('nvmlDeviceGetUtilizationRates',[C.c_void_p,C.POINTER(self.Util)],device,C.byref(util))
        m=self._call('nvmlDeviceGetMemoryInfo',[C.c_void_p,C.POINTER(self.Memory)],device,C.byref(mem))
        t=self._call('nvmlDeviceGetTemperature',[C.c_void_p,C.c_uint,C.POINTER(C.c_uint)],device,0,C.byref(temp))
        if not (u or m or t):raise RuntimeError('Датчики NVIDIA недоступны')
        return dict(name=name.value.decode('utf-8','replace') if n else f'NVIDIA GPU {index}',
                    load=percent(util.gpu) if u else None,temp=float(temp.value) if t else None,
                    used=int(mem.used) if m else None,total=int(mem.total) if m and mem.total else None)
    def close(self):
        if self.initialized:
            try:self.lib.nvmlShutdown()
            except (AttributeError,OSError):pass
        if self.initialized:self.retry_at=0.
        self.lib=None;self.initialized=False

class Collector:
    """Sampling and counter deltas. Only called by the sampler thread."""
    def __init__(self,source=psutil,gpu=None):
        self.source=source;self.gpu=gpu if gpu is not None else GPUProvider(NVML())
        self.previous={};self.cpu_primed=False;self.gpu_active=False;self.processes=ProcessCollector(source)
    def reset(self):
        self.previous.clear();self.cpu_primed=False;self.processes.reset()
        if self.gpu_active:self.gpu.close();self.gpu_active=False
    def _rates(self,key,now,values,identity=None):
        old=self.previous.get(key);self.previous[key]=(now,values,identity)
        if old is None or old[2]!=identity or now<=old[0] or now-old[0]>8 or any(n<o for n,o in zip(values,old[1])):
            return (None,)*len(values)
        return tuple((n-o)/(now-old[0]) for n,o in zip(values,old[1]))
    def _cpu(self):
        s=self.source;raw=s.cpu_percent(interval=None,percpu=True)
        cores=tuple(percent(x) for x in raw)
        valid=tuple(x for x in cores if x is not None)
        ready=self.cpu_primed;self.cpu_primed=True
        temp=None
        try:
            sensors=s.sensors_temperatures()
            for group in ('coretemp','k10temp','zenpower','cpu_thermal'):
                readings=sensors.get(group,())
                vals=[float(v.current) for v in readings if math.isfinite(v.current)]
                if vals:temp=max(vals);break
        except (AttributeError,OSError,RuntimeError,ValueError,TypeError):pass
        return dict(load=sum(valid)/len(valid) if ready and valid else None,
                    cores=cores if ready else (),count=len(raw),temp=temp)
    def _ram(self):
        m=self.source.virtual_memory()
        return dict(used=max(0,m.total-m.available),total=m.total,load=percent(m.percent))
    def _network(self,key,now):
        counters=self.source.net_io_counters(pernic=True,nowrap=False) or {}
        interface=key[1]
        if interface and interface not in counters:raise RuntimeError('Сетевой интерфейс не найден')
        if not counters:raise RuntimeError('Нет сетевых интерфейсов')
        selected={interface:counters[interface]} if interface else counters
        # The identity detects interface addition/removal. Counter resets
        # restart the baseline (never display a spurious rate).
        names=tuple(sorted(selected))
        rates=self._rates(key,now,tuple(v for name in names for v in (selected[name].bytes_recv,selected[name].bytes_sent)),names)
        rx,tx=(None,None) if any(v is None for v in rates) else (sum(rates[::2]),sum(rates[1::2]))
        return dict(rx=rx,tx=tx,name=interface or 'Все интерфейсы',interfaces=tuple(sorted(counters)))
    def _disk(self,key,now,io):
        path=disk_path(key[1]);usage=self.source.disk_usage(path)
        # Throughput is total across disks, not the selected logical volume.
        rd,wr=io
        return dict(name=path,used=usage.used,total=usage.total,load=percent(usage.percent),read=rd,write=wr)
    def collect(self,keys,now):
        keys=set(keys);result={}
        gpu_requested=any(k[0]=='gpu' for k in keys)
        if self.gpu_active and not gpu_requested:self.gpu.close()
        self.gpu_active=gpu_requested
        if not any(k[0]=='cpu' for k in keys):self.cpu_primed=False
        if not any(k[0]=='processes' for k in keys):self.processes.reset()
        for key in list(self.previous):
            if key not in keys and (key!=('_disk_io','') or not any(k[0]=='disk' for k in keys)):self.previous.pop(key,None)
        io=(None,None)
        if self.source and any(k[0]=='disk' for k in keys):
            try:
                c=self.source.disk_io_counters(nowrap=False)
                if c:io=self._rates(('_disk_io',''),now,(c.read_bytes,c.write_bytes))
                else:self.previous.pop(('_disk_io',''),None)
            except Exception:self.previous.pop(('_disk_io',''),None)
        for key in sorted(keys):
            kind,_=key
            try:
                if kind=='gpu':values=self.gpu.read(key[1])
                elif self.source is None:raise RuntimeError('Не установлен psutil')
                elif kind=='cpu':values=self._cpu()
                elif kind=='ram':values=self._ram()
                elif kind=='processes':values=self.processes.read(now)
                elif kind=='network':values=self._network(key,now)
                elif kind=='disk':values=self._disk(key,now,io)
                else:raise RuntimeError('Неизвестный датчик')
                result[key]=Sample(now,values)
            except Exception as exc:
                self.previous.pop(key,None)
                if kind=='cpu':self.cpu_primed=False
                result[key]=Sample(now,{},str(exc)[:160] or 'Данные недоступны')
        return result
    def close(self):self.gpu.close()

class MonitorService:
    """Bounded histories, one polling thread, collection pauses without widgets."""
    def __init__(self,collector=None):
        self.collector=collector or Collector();self.lock=threading.Lock()
        self.keys=frozenset();self.readings={};self.signal=threading.Event();self.stop=threading.Event()
        self.thread=threading.Thread(target=self._run,name='GlasBar-Monitor',daemon=True);self.thread.start()
    def set_requests(self,keys):
        keys=frozenset(keys)
        with self.lock:
            if keys==self.keys:return
            self.keys=keys
            self.readings={k:v for k,v in self.readings.items() if k in keys}
        self.signal.set()
    def reading(self,key):
        with self.lock:return self.readings.get(key)
    def _run(self):
        histories={};last=0.
        try:
            while not self.stop.is_set():
                self.signal.clear()
                if self.stop.is_set():break
                with self.lock:keys=self.keys
                # No visible widgets: do not poll or accumulate stale counters.
                if not keys:
                    histories.clear();self.collector.reset();last=0.
                    self.signal.wait();continue
                now=time.monotonic()
                if now-last<1.0:
                    self.signal.wait(max(0.,1.0-(now-last)));continue
                last=now
                values=self.collector.collect(keys,now)
                with self.lock:
                    active=self.keys
                    histories={k:v for k,v in histories.items() if k in active}
                    for key,sample in values.items():
                        if key not in active:continue
                        if key[0]=='processes':
                            self.readings[key]=Reading(sample);continue
                        history=histories.setdefault(key,deque(maxlen=MAX_HISTORY))
                        if history and sample.time-history[-1].time>8:history.clear()
                        history.append(sample)
                        self.readings[key]=Reading(sample,tuple(history))
        finally:self.collector.close()
    def close(self):self.stop.set();self.signal.set()

    def wait_closed(self,timeout=1.0):
        self.thread.join(timeout)
        return not self.thread.is_alive()


def demo_reading(kind,now=120.):
    """Only for explicitly labelled static preview; never used by live panels."""
    if kind=='clock':
        from datetime import datetime
        return Reading(Sample(now,{'datetime':datetime(2026,12,25,10,42,18)}))
    if kind=='audio':
        return Reading(Sample(now,{'wave':tuple(.65*math.sin(i*.22)*(.65+.35*math.cos(i*.09)) for i in range(96)),
                                   'bands':tuple(max(.06,min(.95,.18+.66*abs(math.sin(i*.27))*math.exp(-i/48))) for i in range(48)),
                                   'rms':.32}))
    if kind=='weather':
        return Reading(Sample(now,dict(temperature=15,feels=13,humidity=66,wind=3.2,code=2,condition='Переменная облачность',day=True,low=8,high=17,updated='10:42',stale=False,city='Пример города')))
    if kind=='processes':
        return Reading(Sample(now,dict(primed=True,sample_time=now,rows=tuple(dict(pid=i,name=name,cpu=cpu,rss=mb*2**20,created=0) for i,(name,cpu,mb) in enumerate([('browser.exe',16.2,820),('editor.exe',8.4,365),('player.exe',3.1,170),('terminal.exe',1.8,94)],1)))))
    data={
        'cpu':dict(load=37.8,cores=(35,56,24,76,15,32,49,21),count=8,temp=46.),
        'ram':dict(load=29.8,used=int(4.62*2**30),total=int(15.5*2**30)),
        'gpu':dict(name='NVIDIA GTX 1050 Ti',load=21.,temp=48.,used=int(.72*2**30),total=4*2**30),
        'network':dict(name='Все интерфейсы',rx=2.3*2**20,tx=412*2**10),
        'disk':dict(name='C:\\',load=54.1,used=int(241.5*2**30),total=446*2**30,read=3.1*2**20,write=756*2**10),
    }[kind]
    history=[]
    for i in range(60):
        v=dict(data)
        if kind=='cpu':v['load']=percent(18+16*math.sin(i*.27)+9*math.sin(i*.91)+18*(i%13==0))
        elif kind=='network':
            v['rx']=max(0,2**20*(.5+.7*math.sin(i*.42)+2.5*(i%12==0)))
            v['tx']=max(0,2**20*(.13+.13*math.cos(i*.51)+.5*(i%17==0)))
        history.append(Sample(now-60+i,v))
    sample=Sample(now,data)
    return Reading(sample,tuple(history+[sample]))
