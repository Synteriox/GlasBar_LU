"""One optional WASAPI output meter. In-memory analysis only; never records files."""
from __future__ import annotations
from array import array
from collections import deque
from functools import lru_cache
import math
import sys
import threading
import time
from datetime import datetime

from .monitor import Sample, Reading

N = 2048
BANDS = 48
WAVE = 96
SILENCE = {'wave':(0.,)*WAVE, 'bands':(0.,)*BANDS, 'rms':0.}

def clock_reading(seconds=True, now=None):
    now = now or datetime.now()
    token = now.replace(microsecond=0, second=now.second if seconds else 0)
    return Reading(Sample(time.monotonic(), {'datetime':token})), token

def clock_text(dt, seconds=True, hour24=True):
    return dt.strftime(('%H' if hour24 else '%I')+':%M'+(':%S' if seconds else '')+('' if hour24 else ' %p'))

def decode_pcm(raw, channels, float_pcm):
    a = array('f' if float_pcm else 'h')
    a.frombytes(raw)
    scale = 1. if float_pcm else 32768.
    # Average channels for the waveform. Pick the strongest channel in the
    # rare case that opposite-phase stereo would cancel the entire mix.
    if channels == 1: out = [v/scale for v in a]
    else:
        n = len(a)//channels
        out = [sum(a[i:i+channels])/(scale*channels) for i in range(0,n*channels,channels)]
        if out and max(map(abs,out)) < .001:
            strongest = max(range(channels),key=lambda c:sum(abs(v) for v in a[c::channels]))
            out = [v/scale for v in a[strongest::channels]]
    return [max(-1.,min(1.,v)) if math.isfinite(v) else 0. for v in out]

@lru_cache(maxsize=1)
def _fft_plan():
    bits = N.bit_length()-1
    rev = tuple(int(f'{i:0{bits}b}'[::-1],2) for i in range(N))
    win = tuple(.5-.5*math.cos(2*math.pi*i/(N-1)) for i in range(N))
    twiddles = []
    step=2
    while step<=N:
        twiddles.append(tuple(complex(math.cos(-2*math.pi*j/step),math.sin(-2*math.pi*j/step)) for j in range(step//2)))
        step*=2
    return rev,win,twiddles

def fft_magnitudes(samples):
    rev,win,twiddles = _fft_plan()
    x = [complex(samples[i]*win[i]) for i in rev]
    for tw in twiddles:
        half=len(tw); step=2*half
        for start in range(0,N,step):
            for j,t in enumerate(tw):
                a=x[start+j]; b=x[start+j+half]*t
                x[start+j]=a+b; x[start+j+half]=a-b
    return tuple(abs(v)*4/N for v in x[:N//2+1])

@lru_cache(maxsize=8)
def _band_ranges(rate):
    high=min(16000.,rate/2)
    if high<=40:return ((1,2),)*BANDS
    edges=[40*(high/40)**(i/BANDS) for i in range(BANDS+1)]
    return tuple((max(1, min(N//2,int(edges[i]*N/rate))), min(N//2+1,max(2,int(edges[i+1]*N/rate)+1))) for i in range(BANDS))

def analyze(samples, rate, spectrum=True):
    samples=list(samples)[-N:]
    if not samples:return dict(SILENCE)
    rms=math.sqrt(sum(v*v for v in samples)/len(samples))
    if rms<.0001:return dict(SILENCE)
    if len(samples)<N:samples=[0.]*(N-len(samples))+samples
    # Show a contiguous short window rather than averaging many cycles away.
    segment=samples[-min(N,max(WAVE,rate//40)):]
    wave=tuple(segment[round(i*(len(segment)-1)/(WAVE-1))] for i in range(WAVE))
    bands=SILENCE['bands']
    if spectrum:
        mag=fft_magnitudes(samples)
        bands=tuple(max(0.,min(1.,(20*math.log10(max(1e-8,max(mag[a:b],default=0.)))+65)/65)) for a,b in _band_ranges(rate))
    return {'wave':wave,'bands':bands,'rms':rms}

def audio_frame_token(reading,style):
    if reading is None:return ('audio',None)
    current=reading.current;v=current.values
    return ('audio',current.error,v.get('rms'),v.get('wave' if style=='wave' else 'bands'))


def audio_poll_delay(reading,fps,count):
    """Avoid 80+ UI wakeups/sec for silence or an unavailable endpoint."""
    if reading is None or reading.current.error:return 140
    if reading.current.values.get('rms',0.)<.0001:return 80
    return max(8,min(50,round(1000/(2*max(10,fps)*max(1,count)))))


class WASAPILoopback:
    """Default playback endpoint only. No fallback to microphone."""
    def __init__(self, module=None):
        if module is None:
            if sys.platform!='win32':raise RuntimeError('Системный звук доступен в Windows')
            try:import pyaudiowpatch as module
            except ImportError as exc:raise RuntimeError('Установи PyAudioWPatch') from exc
        self.module=module
        self.engine=module.PyAudio()
        self.stream=None; self.queue=deque(maxlen=6)
        try:
            dev=self.engine.get_default_wasapi_loopback()
            if not dev.get('isLoopbackDevice'):raise RuntimeError('Нет устройства WASAPI loopback')
            self.channels=int(dev['maxInputChannels']);self.rate=int(dev['defaultSampleRate'])
            if self.channels<1 or self.rate<8000:raise RuntimeError('Некорректное устройство вывода')
            self.float_pcm=True
            def callback(raw,count,times,status):
                self.queue.append((time.monotonic(),raw))
                return None,module.paContinue
            options=dict(channels=self.channels,rate=self.rate,input=True,input_device_index=int(dev['index']),frames_per_buffer=1024,stream_callback=callback)
            try:self.stream=self.engine.open(format=module.paFloat32,**options)
            except Exception:
                self.queue.clear();self.float_pcm=False
                self.stream=self.engine.open(format=module.paInt16,**options)
        except Exception:
            self.close()
            raise
    def chunks(self):
        chunks=[]
        while True:
            try:chunks.append(self.queue.popleft())
            except IndexError:return chunks
    def alive(self):
        return bool(self.stream and self.stream.is_active())
    def close(self):
        if self.stream:
            try:self.stream.stop_stream()
            except Exception:pass
            try:self.stream.close()
            except Exception:pass
            self.stream=None
        try:self.engine.terminate()
        except Exception:pass
        self.queue.clear()

class AudioService:
    def __init__(self, factory=WASAPILoopback):
        self.factory=factory;self.lock=threading.Lock();self.wake=threading.Event()
        self.active=False;self.spectrum=False;self.fps=20;self.stop=False;self.reconnect=False
        self.thread=None;self.latest=None
    def reading(self):
        with self.lock:return self.latest
    def set_requests(self, active, spectrum=False, fps=20):
        request=(bool(active),bool(spectrum),max(10,min(30,int(fps))))
        with self.lock:
            if self.stop:return
            if request==(self.active,self.spectrum,self.fps):return
            self.active,self.spectrum,self.fps=request
            if not self.active:self.latest=None
            if self.active and self.thread is None:
                self.thread=threading.Thread(target=self._run,name='GlasBarAudio',daemon=True)
                self.thread.start()
        self.wake.set()
    def restart(self):
        with self.lock:self.reconnect=True;self.latest=None
        self.wake.set()
    def close(self):
        with self.lock:self.stop=True;self.active=False;self.latest=None
        self.wake.set()
    def wait_closed(self,timeout=1.0):
        if self.thread:self.thread.join(timeout)
        return self.thread is None or not self.thread.is_alive()

    def _publish(self, values, error=''):
        with self.lock:
            if not self.active or self.stop:return
            current=self.latest.current if self.latest else None
            now=time.monotonic()
            if current and current.error==error and current.values==values and now-current.time<1:return
            self.latest=Reading(Sample(now,values,error))
    def _run(self):
        backend=None; samples=deque(maxlen=N); last=0.; retry=0.;check=0.; smooth=SILENCE['bands']
        try:
            while True:
                self.wake.clear()
                with self.lock:
                    stop,active,spectrum,fps,reconnect=self.stop,self.active,self.spectrum,self.fps,self.reconnect
                    self.reconnect=False
                if stop:break
                if not active or reconnect:
                    if backend:backend.close();backend=None
                    samples.clear();smooth=SILENCE['bands'];last=0.;retry=0.
                if not active:
                    self.wake.wait();continue
                now=time.monotonic()
                try:
                    if backend is None and now>=retry:
                        backend=self.factory();last=0.;check=0.
                    if backend is not None:
                        if now>=check:
                            if not backend.alive():raise RuntimeError('Устройство вывода отключено')
                            check=now+1
                        for timestamp,raw in backend.chunks():
                            last=timestamp;samples.extend(decode_pcm(raw,backend.channels,backend.float_pcm))
                        values=analyze(samples,backend.rate,spectrum) if now-last<.25 else dict(SILENCE)
                        if values['rms']<.0001:samples.clear();smooth=SILENCE['bands']
                        elif spectrum:
                            smooth=tuple(max(v,old*.72) for v,old in zip(values['bands'],smooth))
                            values['bands']=smooth
                        else:smooth=SILENCE['bands']
                        self._publish(values)
                except Exception as exc:
                    if backend:backend.close();backend=None
                    samples.clear();smooth=SILENCE['bands'];retry=time.monotonic()+5
                    self._publish({},str(exc) if isinstance(exc,RuntimeError) else 'Нет доступа к системному звуку')
                self.wake.wait(1/fps if backend else .5)
        finally:
            if backend:backend.close()
