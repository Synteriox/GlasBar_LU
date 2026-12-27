"""Cross-vendor Windows GPU discovery (DXGI) and WDDM performance counters.
NVIDIA NVML remains an optional source of vendor-specific telemetry.
"""
from __future__ import annotations
from dataclasses import dataclass
import ctypes as C
import math
import os
import re
import time
import uuid
from collections import defaultdict

@dataclass(frozen=True)
class Adapter:
    index: int
    name: str
    vendor: int
    luid: tuple[int,int]
    dedicated: int
    shared: int

class LUID(C.Structure):
    _fields_=[('low',C.c_uint32),('high',C.c_int32)]

class AdapterDesc(C.Structure):
    _fields_=[('description',C.c_wchar*128),('vendor',C.c_uint32),('device',C.c_uint32),
              ('subsystem',C.c_uint32),('revision',C.c_uint32),('dedicated',C.c_size_t),
              ('system',C.c_size_t),('shared',C.c_size_t),('luid',LUID),('flags',C.c_uint32)]

def adapters():
    if os.name!='nt':return ()
    dxgi=C.WinDLL('dxgi.dll',use_last_error=True)
    create=dxgi.CreateDXGIFactory1
    create.argtypes=[C.c_void_p,C.POINTER(C.c_void_p)];create.restype=C.c_long
    iid=(C.c_ubyte*16).from_buffer_copy(uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le)
    factory=C.c_void_p()
    if create(C.byref(iid),C.byref(factory))!=0 or not factory:return ()
    def method(obj,index,restype,*argtypes):
        table=C.cast(obj,C.POINTER(C.POINTER(C.c_void_p))).contents
        return C.WINFUNCTYPE(restype,C.c_void_p,*argtypes)(table[index])
    result=[]
    try:
        enum=method(factory,12,C.c_long,C.c_uint32,C.POINTER(C.c_void_p))
        for index in range(64):
            adapter=C.c_void_p()
            if enum(factory,index,C.byref(adapter))!=0 or not adapter:break
            try:
                desc=AdapterDesc()
                if method(adapter,10,C.c_long,C.POINTER(AdapterDesc))(adapter,C.byref(desc))==0 and not desc.flags&2:
                    result.append(Adapter(len(result),desc.description or f'GPU {index}',desc.vendor,
                        (desc.luid.high&0xffffffff,desc.luid.low),int(desc.dedicated),int(desc.shared)))
            finally:method(adapter,2,C.c_uint32)(adapter)
    finally:method(factory,2,C.c_uint32)(factory)
    return tuple(result)

_LUID=re.compile(r'luid_0x([0-9a-f]+)_0x([0-9a-f]+)',re.I)
_ENGINE=re.compile(r'phys_(\d+)_eng_(\d+)',re.I)

def parse_luid(name):
    m=_LUID.search(name)
    return tuple(int(v,16)&0xffffffff for v in m.groups()) if m else None

def aggregate_engines(rows):
    engines=defaultdict(float)
    for name,value in rows:
        luid=parse_luid(name);engine=_ENGINE.search(name)
        if luid is not None and engine and math.isfinite(value) and value>=0:
            engines[(luid,*engine.groups())]+=value
    result={}
    for (luid,*_),load in engines.items():result[luid]=min(100.,max(load,result.get(luid,0.)))
    return result

def aggregate_memory(rows):
    result=defaultdict(int)
    for name,value in rows:
        luid=parse_luid(name)
        if luid is not None and math.isfinite(value) and value>=0:result[luid]+=int(value)
    return dict(result)

class CounterValue(C.Structure):
    # The largest union member is 8 bytes. Native alignment is essential.
    _fields_=[('status',C.c_uint32),('value',C.c_double)]

class CounterItem(C.Structure):
    _fields_=[('name',C.c_wchar_p),('formatted',CounterValue)]

class CounterInfoPrefix(C.Structure):
    _fields_=[('length',C.c_uint32),('type',C.c_uint32),('version',C.c_uint32),('status',C.c_uint32),
              ('scale',C.c_int32),('default_scale',C.c_int32),('user',C.c_size_t),('query_user',C.c_size_t),
              ('full_path',C.c_wchar_p)]

class WddmCounters:
    PATHS={'engines':r'\GPU Engine(*)\Utilization Percentage',
           'dedicated':r'\GPU Adapter Memory(*)\Dedicated Usage',
           'shared':r'\GPU Adapter Memory(*)\Shared Usage'}
    MORE_DATA=0x800007d2
    FORMAT=0x200|0x1000  # DOUBLE | NOSCALE; memory counters remain bytes.
    def __init__(self):
        self.lib=None;self.query=C.c_void_p();self.counters={};self.retry_at=0.
    def _bind(self,name,args):
        func=getattr(self.lib,name);func.argtypes=args;func.restype=C.c_uint32
        return func
    def _open(self):
        if self.query:return True
        now=time.monotonic()
        if os.name!='nt' or now<self.retry_at:return False
        self.retry_at=now+30
        try:
            self.lib=C.WinDLL('pdh.dll')
            ptr=C.POINTER(C.c_void_p);size=C.POINTER(C.c_uint32)
            open_query=self._bind('PdhOpenQueryW',[C.c_wchar_p,C.c_size_t,ptr])
            self.close_query=self._bind('PdhCloseQuery',[C.c_void_p])
            add=self._bind('PdhAddEnglishCounterW',[C.c_void_p,C.c_wchar_p,C.c_size_t,ptr])
            localized_add=self._bind('PdhAddCounterW',[C.c_void_p,C.c_wchar_p,C.c_size_t,ptr])
            info=self._bind('PdhGetCounterInfoW',[C.c_void_p,C.c_int,size,C.c_void_p])
            remove=self._bind('PdhRemoveCounter',[C.c_void_p])
            self.collect=self._bind('PdhCollectQueryData',[C.c_void_p])
            self.array=self._bind('PdhGetFormattedCounterArrayW',[C.c_void_p,C.c_uint32,size,size,C.c_void_p])
            if open_query(None,0,C.byref(self.query))!=0:return False
            for key,path in self.PATHS.items():
                counter=C.c_void_p()
                if add(self.query,path,0,C.byref(counter))!=0:continue
                # Resolve English names to the localized wildcard path, where
                # supported; preserve wildcard so changing process instances can
                # be sampled without recreating the query on every interval.
                needed=C.c_uint32()
                if info(counter,0,C.byref(needed),None)==self.MORE_DATA and 0<needed.value<=65536:
                    buffer=C.create_string_buffer(needed.value)
                    if info(counter,0,C.byref(needed),buffer)==0:
                        full=C.cast(buffer,C.POINTER(CounterInfoPrefix)).contents.full_path
                        replacement=C.c_void_p()
                        if full and localized_add(self.query,full,0,C.byref(replacement))==0:
                            remove(counter);counter=replacement
                self.counters[key]=counter
            if self.counters:return True
        except (OSError,AttributeError,ValueError):pass
        self.close(reset_retry=False);return False
    def _rows(self,counter):
        size=C.c_uint32();count=C.c_uint32()
        if self.array(counter,self.FORMAT,C.byref(size),C.byref(count),None)!=self.MORE_DATA:return ()
        for _ in range(3):
            if not 0<size.value<=8*1024*1024:return ()
            raw=C.create_string_buffer(size.value)
            status=self.array(counter,self.FORMAT,C.byref(size),C.byref(count),raw)
            if status==self.MORE_DATA:continue
            if status!=0 or count.value>C.sizeof(raw)//C.sizeof(CounterItem):return ()
            items=C.cast(raw,C.POINTER(CounterItem))
            return tuple((items[i].name or '',items[i].formatted.value) for i in range(count.value)
                         if items[i].formatted.status in (0,1))
        return ()
    def read(self):
        if not self._open():return {}
        if self.collect(self.query)!=0:return {}
        return {key:self._rows(counter) for key,counter in self.counters.items()}
    def close(self,reset_retry=True):
        if self.query:
            try:self.close_query(self.query)
            except Exception:pass
        self.query=C.c_void_p();self.counters={};self.lib=None
        if reset_retry:self.retry_at=0.

def normalize_name(name):
    return re.sub(r'[^a-z0-9]','',name.casefold().replace('nvidia',''))

class GPUProvider:
    """One hardware/counter sample shared across all GPU widgets."""
    def __init__(self,nvml,discover=adapters,counters=None):
        self.nvml=nvml;self.discover=discover;self.counters=counters or WddmCounters()
        self.devices=();self.next_detection=0.;self.cached={};self.sample_time=-1.
    def _sample(self,now):
        if now>=self.next_detection:
            try:self.devices=self.discover()
            except Exception:self.devices=()
            self.next_detection=now+30
        if not self.devices:
            self.cached={};self.sample_time=now;return
        try:raw=self.counters.read()
        except Exception:raw={}
        load=aggregate_engines(raw.get('engines',()))
        dedicated=aggregate_memory(raw.get('dedicated',()))
        shared=aggregate_memory(raw.get('shared',()))
        nvidia=[d for d in self.devices if d.vendor==0x10de];nv=[]
        if nvidia:
            try:
                count=min(32,self.nvml.count())
            except Exception:count=0
            for index in range(count):
                try:nv.append(self.nvml.read(index))
                except Exception:pass
        names=tuple(d.name for d in self.devices)
        result={}
        for d in self.devices:
            use_shared=d.dedicated==0
            data=dict(name=d.name,load=load.get(d.luid),temp=None,
                      used=(shared if use_shared else dedicated).get(d.luid),
                      total=(d.shared if use_shared else d.dedicated) or None,
                      memory_label='Общая память' if use_shared else 'Видеопамять',adapters=names)
            if d.vendor==0x10de:
                matches=[n for n in nv if normalize_name(n['name'])==normalize_name(d.name)]
                unique=sum(normalize_name(x.name)==normalize_name(d.name) for x in nvidia)==1
                match=matches[0] if unique and len(matches)==1 else (nv[0] if len(nvidia)==len(nv)==count==1 else None)
                if match:
                    for key in ('load','temp','used','total'):
                        if match.get(key) is not None:data[key]=match[key]
                    if match.get('total'):data['memory_label']='Видеопамять'
            result[d.index]=data
        self.cached=result;self.sample_time=now
    def read(self,index):
        now=time.monotonic()
        if self.sample_time<0 or now-self.sample_time>=.8:self._sample(now)
        if self.devices:
            if index<0:
                # A stable default, not a fluctuating load-based choice.
                index=max(self.devices,key=lambda d:(d.dedicated>0,d.dedicated,-d.index)).index
            if index not in self.cached:raise RuntimeError('Выбранная видеокарта не найдена')
            return self.cached[index]
        # Preserve NVIDIA support on machines without working DXGI/WDDM.
        try:
            data=self.nvml.read(max(0,index))
            data['memory_label']='Видеопамять';return data
        except Exception:raise RuntimeError('Видеокарта или драйвер датчиков недоступны') from None
    def close(self):
        self.counters.close();self.nvml.close()
        self.devices=();self.next_detection=0.;self.cached={};self.sample_time=-1.
