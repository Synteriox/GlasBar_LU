"""New 1.1 release features; network/native calls simulated unless explicitly noted."""
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
import ctypes as C
import tempfile
import time
import unittest

from glasbar.model import Bar,Config,new_widget,save_config,load_config
from glasbar import weather,workspaces
from glasbar.monitor import Collector,MonitorService,Reading,Sample,key_for,demo_reading
from glasbar.processes import ProcessCollector,rank_processes,terminate_process
from glasbar.gpu import Adapter,GPUProvider,aggregate_engines,aggregate_memory,parse_luid,CounterValue,CounterItem,WddmCounters
from glasbar.renderer import render_panel

class WeatherTests(unittest.TestCase):
    def test_geocode_disambiguation(self):
        def fetch(url,params):
            self.assertEqual(url,weather.GEOCODE_URL)
            self.assertEqual(params['name'],'Франкфурт')
            return {'results':[{'name':'Франкфурт','admin1':'Гессен','country':'Германия','latitude':50.11,'longitude':8.68},
                               {'name':'Франкфурт','admin1':'Бранденбург','country':'Германия','latitude':52.34,'longitude':14.55},
                               {'name':'bad','latitude':999,'longitude':0}]}
        matches=weather.search_cities(' Франкфурт ',fetch)
        self.assertEqual(len(matches),2);self.assertEqual(matches[0],('Франкфурт, Гессен, Германия','50.11000','8.68000'))
    def test_invalid_coordinates_and_no_implicit_city(self):
        for lat,lon in [('nan','0'),('0','inf'),(91,0),(0,181),(True,0),(None,0)]:
            self.assertIsNone(weather.coordinates(lat,lon))
        self.assertIsNone(weather.weather_key(new_widget('weather')))
        self.assertEqual(Bar.from_dict({'weather_city':'bad','weather_lat':'nan','weather_lon':'0'}).weather_city,'')
    def test_forecast_contract(self):
        def fetch(url,p):
            self.assertEqual(url,weather.FORECAST_URL);self.assertEqual(p['wind_speed_unit'],'ms');self.assertEqual(p['temperature_unit'],'celsius')
            self.assertEqual(p['timezone'],'auto');self.assertEqual(p['forecast_days'],1)
            return {'current':dict(temperature_2m=-3.2,apparent_temperature=-5,relative_humidity_2m=77,
                    wind_speed_10m=4.2,weather_code=71,is_day=0),'daily':dict(temperature_2m_min=[-7],temperature_2m_max=[0])}
        v=weather.fetch_weather(('50.11000','8.68000'),fetch)
        self.assertEqual((v['temperature'],v['condition'],v['day'],v['low'],v['high']),(-3.2,'Снег',False,-7.,0.))
        self.assertFalse(v['stale'])
    def test_missing_data_not_zero(self):
        v=weather.fetch_weather(('0','0'),lambda *_:{'current':{'temperature_2m':4}})
        self.assertIsNone(v['humidity']);self.assertIsNone(v['wind']);self.assertIsNone(v['low'])
        self.assertEqual(v['condition'],'Нет описания')
        with self.assertRaises(ValueError):weather.fetch_weather(('0','0'),lambda *_:{'current':{'temperature_2m':'NaN'}})
    def test_persistence_workspace_roundtrip(self):
        b=new_widget('weather');b.weather_city='Москва';b.weather_lat='55.75000';b.weather_lon='37.62000'
        p=new_widget('processes');p.process_sort='ram'
        cfg=workspaces.create_workspace(Config(bars=[b,p]),'Desktop')
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'config.json';save_config(path,cfg);loaded=load_config(path)
            self.assertEqual(asdict(cfg),asdict(loaded))
    def test_lazy_shared_worker_and_stale(self):
        calls=[]
        def fetch(key):
            calls.append(key)
            if len(calls)>1:raise TimeoutError()
            return dict(temperature=15,updated='12:34',stale=False)
        service=weather.WeatherService(fetch);key=('50.11000','8.68000')
        self.assertIsNone(service.thread)
        service.set_requests([None]);self.assertIsNone(service.thread)
        try:
            service.set_requests([key,key])
            self.wait_for(lambda:service.reading(key) is not None)
            self.assertEqual(calls,[key]);self.assertEqual(service.reading(key).current.values['temperature'],15)
            with service.lock:service.due[key]=0
            service.signal.set()
            self.wait_for(lambda:service.reading(key).current.values['stale'])
            v=service.reading(key).current.values
            self.assertEqual((v['temperature'],v['updated']),(15,'12:34'))
            service.set_requests([]);self.assertIsNone(service.reading(key))
        finally:service.close();self.assertTrue(service.wait_closed())
    def test_first_failure_visible(self):
        def fetch(_):raise OSError()
        service=weather.WeatherService(fetch);key=('0','0')
        try:
            service.set_requests([key]);self.wait_for(lambda:service.reading(key) is not None)
            self.assertTrue(service.reading(key).current.error)
            self.assertEqual(service.reading(key).current.values,{})
        finally:service.close();self.assertTrue(service.wait_closed())
    def wait_for(self,condition):
        end=time.monotonic()+3
        while not condition() and time.monotonic()<end:time.sleep(.01)
        self.assertTrue(condition())

class FakeProcesses:
    def __init__(self):self.data=[];self.calls=0
    def cpu_count(self):return 4
    def process_iter(self,attrs,ad_value):
        self.calls+=1
        return [NS(info=row) for row in self.data]

def proc(pid,name,cpu,rss,created=1):
    return {'pid':pid,'name':name,'create_time':created,'cpu_times':NS(user=cpu,system=0),'memory_info':NS(rss=rss)}

class ProcessTests(unittest.TestCase):
    def test_cpu_deltas_ranking_and_cache(self):
        source=FakeProcesses();source.data=[proc(1,'A',10,500),proc(2,'B',20,1000),proc(3,'C',3,300)]
        c=ProcessCollector(source)
        first=c.read(1);self.assertTrue(all(r['cpu'] is None for r in first['rows']))
        source.data=[proc(1,'A',14,500),proc(2,'B',21,1000),proc(3,'C',3,300)]
        self.assertIs(c.read(2),first);self.assertEqual(source.calls,1)
        second=c.read(3);rows=rank_processes(second['rows'],'cpu',4)
        self.assertEqual([r['name'] for r in rows],['A','B','C'])
        self.assertEqual([r['cpu'] for r in rows],[50.,12.5,0.])
        self.assertEqual(rank_processes(second['rows'],'ram',1)[0]['name'],'B')
    def test_pid_reuse_gap_and_reset(self):
        source=FakeProcesses();c=ProcessCollector(source)
        source.data=[proc(12,'old',2,100,1)];c.read(1)
        source.data=[proc(12,'new',100,200,2)];self.assertIsNone(c.read(3)['rows'][0]['cpu'])
        source.data=[proc(12,'new',200,200,2)];self.assertIsNone(c.read(30)['rows'][0]['cpu'])
        c.reset();self.assertIsNone(c.read(31)['rows'][0]['cpu'])
    def test_top_four_and_missing_values(self):
        rows=[dict(pid=i,name=str(i),cpu=float(i) if i!=9 else None,rss=i) for i in range(10)]
        self.assertEqual([r['pid'] for r in rank_processes(rows,'cpu',4)],[8,7,6,5])
        self.assertEqual([r['pid'] for r in rank_processes(rows,'ram',4)],[9,8,7,6])
    def test_sampler_does_not_accumulate_process_tables(self):
        source=FakeProcesses();source.data=[proc(8,'app',1,200)]
        service=MonitorService(Collector(source,gpu=NS(close=lambda:None)))
        try:
            service.set_requests([('processes','')]);end=time.monotonic()+3
            while not service.reading(('processes','')) and time.monotonic()<end:time.sleep(.01)
            reading=service.reading(('processes',''));self.assertIsNotNone(reading)
            self.assertEqual(reading.history,());self.assertEqual(len(reading.current.values['rows']),1)
            service.set_requests([]);self.assertIsNone(service.reading(('processes','')))
        finally:service.close();self.assertTrue(service.wait_closed())
    def test_reject_protected_reused_foreign_and_self(self):
        row={'pid':12345,'created':100}
        import os
        me=NS(pid=os.getpid(),parents=lambda:[],username=lambda:'user')
        target=Mock();target.create_time.return_value=100;target.name.return_value='app.exe';target.username.return_value='user';target.exe.return_value='D:/Apps/app.exe';target.is_running.return_value=True
        source=NS(Process=lambda pid:me if pid==me.pid else target)
        for name,owner,created in [('lsass.exe','user',100),('app.exe','other',100),('app.exe','user',200)]:
            target.name.return_value=name;target.username.return_value=owner;target.create_time.return_value=created
            with self.assertRaises(ValueError):terminate_process(source,row)
        with self.assertRaises(ValueError):terminate_process(source,{'pid':me.pid,'created':100})
        target.terminate.assert_not_called()
        target.name.return_value='app.exe';target.username.return_value='user';target.create_time.return_value=100
        terminate_process(source,row);target.terminate.assert_called_once()

class GPUTests(unittest.TestCase):
    def test_legacy_auto_migration(self):
        self.assertEqual(key_for(Bar.from_dict({'widget_type':'gpu','widget_gpu':0})),('gpu',-1))
        self.assertEqual(key_for(Bar.from_dict({'widget_type':'gpu','widget_gpu':2})),('gpu',2))
        self.assertEqual(key_for(Bar.from_dict({'widget_type':'gpu','widget_gpu_auto':False})),('gpu',0))
    def test_wddm_group_by_engine_and_adapter(self):
        rows=[('pid_1_luid_0x00000000_0x00000023_phys_0_eng_0_engtype_3D',30.),
              ('pid_2_luid_0x00000000_0x00000023_phys_0_eng_0_engtype_3D',25.),
              ('pid_2_luid_0x00000000_0x00000023_phys_0_eng_1_engtype_Copy',89.),
              ('pid_3_luid_0xffffffff_0x00000024_phys_0_eng_0_engtype_3D',20.),
              ('bad',99.)]
        self.assertEqual(aggregate_engines(rows),{(0,35):89.,(0xffffffff,36):20.})
        self.assertIsNone(parse_luid('bad'))
        self.assertEqual(aggregate_memory([('luid_0x0_0x23_phys_0',100.),('luid_0x0_0x23_phys_1',200.)]),{(0,35):300})
    def test_auto_select_discrete_and_manual_integrated(self):
        devices=(Adapter(0,'Intel Graphics',0x8086,(0,1),0,8*2**30),
                 Adapter(1,'AMD Radeon',0x1002,(0,2),8*2**30,8*2**30))
        counter=NS(read=lambda:{'engines':[('pid_1_luid_0x0_0x2_phys_0_eng_1',35.)],
                     'dedicated':[('luid_0x0_0x2_phys_0',12345.)],'shared':[('luid_0x0_0x1_phys_0',4321.)]},close=lambda:None)
        provider=GPUProvider(NS(close=lambda:None),lambda:devices,counter)
        self.assertEqual(provider.read(-1)['name'],'AMD Radeon')
        self.assertEqual(provider.read(-1)['load'],35.)
        self.assertEqual(provider.read(-1)['used'],12345)
        integrated=provider.read(0)
        self.assertEqual(integrated['memory_label'],'Общая память');self.assertEqual(integrated['used'],4321)
        self.assertIsNone(integrated['temp']);self.assertIsNone(integrated['load'])
        with self.assertRaises(RuntimeError):provider.read(8)
        provider.close()
    def test_nvml_temperature_matches_correct_adapter(self):
        devices=(Adapter(0,'Intel',0x8086,(0,1),0,100),Adapter(1,'NVIDIA GeForce GTX 1050 Ti',0x10de,(0,2),400,100))
        nv=NS(count=lambda:1,read=lambda i:dict(name='GeForce GTX 1050 Ti',load=15.,temp=31.,used=70,total=400),close=lambda:None)
        provider=GPUProvider(nv,lambda:devices,NS(read=lambda:{},close=lambda:None))
        self.assertEqual(provider.read(-1)['temp'],31.);self.assertIsNone(provider.read(0)['temp'])
        provider.close()
    def test_duplicate_nvidia_names_never_mix_telemetry(self):
        devices=tuple(Adapter(i,'NVIDIA same',0x10de,(0,i),800,100) for i in range(2))
        nv=NS(count=lambda:2,read=lambda i:dict(name='same',temp=40+i),close=lambda:None)
        provider=GPUProvider(nv,lambda:devices,NS(read=lambda:{},close=lambda:None))
        self.assertIsNone(provider.read(0)['temp']);self.assertIsNone(provider.read(1)['temp'])
    def test_gpu_fallback(self):
        nv=NS(read=lambda i:dict(name='NVML',load=12,temp=45,total=100,used=20),close=lambda:None)
        provider=GPUProvider(nv,lambda:(),NS(close=lambda:None))
        self.assertEqual(provider.read(-1)['name'],'NVML')
    def test_pdh_struct_native_64bit_layout(self):
        if C.sizeof(C.c_void_p)==8:
            self.assertEqual(C.sizeof(CounterValue),16);self.assertEqual(CounterValue.value.offset,8)
            self.assertEqual(C.sizeof(CounterItem),24);self.assertEqual(CounterItem.formatted.offset,8)

class RenderTests(unittest.TestCase):
    def test_new_widgets_min_default_max(self):
        for kind in ('weather','processes'):
            for w,h in ((260,150),(360,204),(960,600)):
                for option in (False,True):
                    b=new_widget(kind);b.widget_width=w;b.widget_height=h;b.locked=option
                    if kind=='processes':b.process_sort='ram' if option else 'cpu'
                    if kind=='weather':b.weather_city='Франкфурт-на-Майне, Гессен, Германия'
                    im=render_panel(b,reading=demo_reading(kind));self.assertGreaterEqual(im.width,w);self.assertGreaterEqual(im.height,h)
    def test_no_live_demo_for_unconfigured_weather(self):
        from glasbar.ui import Panel
        p=NS(display_bar=new_widget('weather'))
        reading,token=Panel.widget_reading(p)
        self.assertTrue(reading.current.error);self.assertEqual(reading.current.values,{})
