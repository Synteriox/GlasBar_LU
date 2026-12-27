import ctypes as C
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import time
import unittest

from glasbar.model import Bar,Config,Shortcut,WIDGET_TYPES,new_widget,panel_layout,visual_layout,save_config,load_config
from glasbar.monitor import Collector,MonitorService,NVML,Sample,Reading,demo_reading,key_for,MAX_HISTORY
from glasbar.renderer import render_panel,render_base,preview_panel
from glasbar.widget_render import speed,pct,gib,nice_max
from glasbar.desktop import widget_position,Rect

class Source:
    def __init__(self):
        self.net={'Ethernet':NS(bytes_recv=5000,bytes_sent=1000),'VPN':NS(bytes_recv=2000,bytes_sent=800)}
        self.io=NS(read_bytes=8000,write_bytes=500)
        self.cpu_calls=0
    def cpu_percent(self,interval,percpu):
        assert interval is None and percpu
        self.cpu_calls+=1;return [10,30,50,70]
    def sensors_temperatures(self):
        return {'coretemp':[NS(current=30.5),NS(current=42.0)]}
    def virtual_memory(self):return NS(total=10000,available=6000,percent=40.)
    def net_io_counters(self,pernic,nowrap):
        assert pernic and not nowrap
        return self.net
    def disk_usage(self,path):
        if path=='missing':raise FileNotFoundError('Диск отсутствует')
        return NS(used=2000,total=4000,percent=50.)
    def disk_io_counters(self,nowrap):
        assert not nowrap
        return self.io

class GPU:
    def __init__(self):self.closed=False
    def read(self,index):
        if index:raise RuntimeError('GPU недоступна')
        return dict(name='Mock NVIDIA',load=26.,temp=43.,used=100,total=400)
    def close(self):self.closed=True

class MonitorTests(unittest.TestCase):
    def setUp(self):self.source=Source();self.gpu=GPU();self.c=Collector(self.source,self.gpu)
    def test_widget_model_roundtrip_migration(self):
        old=Bar.from_dict({'name':'test','shortcuts':[{'name':'app','target':'app.exe'}]})
        self.assertFalse(old.is_widget);self.assertEqual(len(old.shortcuts),1)
        widgets=[new_widget(k) for k in WIDGET_TYPES]
        for b in widgets:
            b.widget_network='Ethernet';b.widget_disk='D:';b.widget_gpu=2;b.widget_accent='#123456'
            b.widget_width=640;b.widget_height=320
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'config.json';config=Config(bars=[old,*widgets]);save_config(p,config)
            self.assertEqual(asdict(load_config(p)),asdict(config))
    def test_clamp_and_layout(self):
        b=Bar.from_dict({'widget_type':'ram','widget_width':9000,'widget_height':-5,'widget_interval':0,
                         'widget_history':999,'widget_gpu':100,'widget_text':'invalid','shape':'pill','hover_animation':True})
        self.assertEqual((b.widget_width,b.widget_height,b.widget_interval,b.widget_history,b.widget_gpu),(960,150,1,120,15))
        self.assertEqual(b.shape,'rounded');self.assertFalse(b.hover_animation)
        self.assertEqual(panel_layout(b),(960,150,[]))
        self.assertEqual(b.widget_text,'#ecf5ff')
    def test_cpu_priming_and_core_values(self):
        key=('cpu','')
        first=self.c.collect([key],1.)[key]
        self.assertIsNone(first.values['load']);self.assertEqual(first.values['count'],4)
        second=self.c.collect([key],2.)[key]
        self.assertEqual(second.values['load'],40.);self.assertEqual(second.values['cores'],(10.,30.,50.,70.))
        self.assertEqual(second.values['temp'],42.)
        self.c.collect([],3.);self.assertIsNone(self.c.collect([key],4.)[key].values['load'])
    def test_ram_physical_memory(self):
        r=self.c.collect([('ram','')],1.)[('ram','')]
        self.assertEqual(r.values,dict(used=4000,total=10000,load=40.))
    def test_network_two_intervals_and_reset(self):
        key=('network','Ethernet')
        self.assertIsNone(self.c.collect([key],10.)[key].values['rx'])
        self.source.net['Ethernet']=NS(bytes_recv=7000,bytes_sent=1600)
        s=self.c.collect([key],12.)[key]
        self.assertEqual((s.values['rx'],s.values['tx']),(1000.,300.))
        self.source.net['Ethernet']=NS(bytes_recv=12,bytes_sent=0)
        self.assertIsNone(self.c.collect([key],13.)[key].values['rx'])
    def test_network_aggregate_interface_change_and_member_reset(self):
        key=('network','')
        self.c.collect([key],1.)
        self.source.net['Ethernet']=NS(bytes_recv=6000,bytes_sent=1600)
        self.source.net['VPN']=NS(bytes_recv=2500,bytes_sent=1000)
        r=self.c.collect([key],2.)[key]
        self.assertEqual((r.values['rx'],r.values['tx']),(1500.,800.))
        self.source.net['VPN']=NS(bytes_recv=0,bytes_sent=0)
        self.source.net['Ethernet']=NS(bytes_recv=16000,bytes_sent=16000)
        self.assertIsNone(self.c.collect([key],3.)[key].values['rx'])
        del self.source.net['VPN']
        self.assertIsNone(self.c.collect([key],4.)[key].values['rx'])
    def test_disk_aggregate_shared_between_volumes(self):
        keys=[('disk','C:'),('disk','D:')]
        self.c.collect(keys,1.)
        self.source.io=NS(read_bytes=10000,write_bytes=1500)
        r=self.c.collect(keys,2.)
        for k in keys:
            self.assertEqual((r[k].values['read'],r[k].values['write']),(2000.,1000.))
            self.assertEqual(r[k].values['load'],50.)
    def test_unavailable_disk_io_is_unknown_and_restarts(self):
        key=('disk','')
        self.c.collect([key],1.)
        self.source.io=None
        r=self.c.collect([key],2.)[key]
        self.assertIsNone(r.values['read']);self.assertEqual(r.values['load'],50.)
        self.source.io=NS(read_bytes=10000,write_bytes=1000)
        self.assertIsNone(self.c.collect([key],3.)[key].values['read'])
    def test_widget_round_robin_draw_budget(self):
        from glasbar.ui import App
        order=[]
        panels={i:NS(bar=new_widget('cpu'),auto_state=NS(hidden=False),update_widget=lambda i=i:order.append(i) or True) for i in range(5)}
        app=NS(panels=panels,widget_cursor=0)
        for i in range(6):App.refresh_widgets(app)
        self.assertEqual(order,[0,1,2,3,4,0])
    def test_widget_stale_reading_not_displayed_as_current(self):
        from glasbar.ui import Panel
        from unittest.mock import patch
        b=new_widget('cpu');key=key_for(b)
        r=Reading(Sample(10,{'load':53.}))
        panel=NS(display_bar=b,app=NS(monitor=NS(reading=lambda k:r)))
        with patch('glasbar.ui.time.monotonic',return_value=11):
            self.assertIs(Panel.widget_reading(panel)[0],r)
        with patch('glasbar.ui.time.monotonic',return_value=30):
            stale,token=Panel.widget_reading(panel)
            self.assertEqual(stale.current.error,'Нет свежих данных')
            self.assertEqual(token,(key,10,'stale'));self.assertEqual(stale.current.values,{})
    def test_missing_sensor_isolation(self):
        keys=[('network','missing'),('gpu',2),('disk','missing'),('ram','')]
        r=self.c.collect(keys,1.)
        self.assertTrue(all(r[k].error for k in keys[:3]));self.assertFalse(r[keys[3]].error)
        self.assertEqual(r[keys[3]].values['load'],40.)
    def test_gpu_and_missing_psutil(self):
        c=Collector(None,self.gpu);r=c.collect([('gpu',0),('cpu','')],1.)
        self.assertEqual(r[('gpu',0)].values['temp'],43.)
        self.assertIn('psutil',r[('cpu','')].error)
        c.close();self.assertTrue(self.gpu.closed)
    def test_gpu_ctypes_mapping(self):
        class Fn:
            def __init__(self,f):self.f=f
            def __call__(self,*args):return self.f(*args)
        nv=NVML();nv.initialized=True
        def handler(i,p):C.cast(p,C.POINTER(C.c_void_p))[0]=123;return 0
        def name(h,buf,n):buf.value=b'GeForce GTX 1050 Ti';return 0
        def util(h,p):C.cast(p,C.POINTER(NVML.Util)).contents.gpu=23;return 0
        def mem(h,p):
            v=C.cast(p,C.POINTER(NVML.Memory)).contents;v.total=4*2**30;v.used=2**30;return 0
        def temperature(h,sensor,p):C.cast(p,C.POINTER(C.c_uint))[0]=45;return 0
        nv.lib=NS(nvmlDeviceGetHandleByIndex_v2=Fn(handler),nvmlDeviceGetName=Fn(name),
                  nvmlDeviceGetUtilizationRates=Fn(util),nvmlDeviceGetMemoryInfo=Fn(mem),
                  nvmlDeviceGetTemperature=Fn(temperature),nvmlShutdown=Fn(lambda:0))
        data=nv.read(0);self.assertEqual(data['name'],'GeForce GTX 1050 Ti')
        self.assertEqual(data['load'],23.);self.assertEqual(data['temp'],45.)
        self.assertEqual(data['used'],2**30);self.assertEqual(data['total'],4*2**30)
        nv.close()
    def test_rate_gap_and_nonmonotonic(self):
        key=('network','Ethernet')
        self.c.collect([key],1.);self.source.net['Ethernet']=NS(bytes_recv=9000,bytes_sent=9999)
        self.assertIsNone(self.c.collect([key],20.)[key].values['rx'])
        self.assertIsNone(self.c.collect([key],19.)[key].values['rx'])
    def test_service_lifecycle_and_shared_requests(self):
        service=MonitorService(self.c)
        try:
            self.assertIsNone(service.reading(('cpu','')))
            service.set_requests([('cpu',''),('cpu',''),('ram','')])
            until=time.monotonic()+3
            while service.reading(('cpu','')) is None and time.monotonic()<until:time.sleep(.03)
            self.assertIsNotNone(service.reading(('cpu','')))
            self.assertEqual(self.source.cpu_calls,1)
            self.assertEqual(service.reading(('ram','')).current.values['load'],40.)
            self.assertLessEqual(len(service.reading(('cpu','')).history),MAX_HISTORY)
            service.set_requests([]);self.assertIsNone(service.reading(('ram','')))
        finally:
            service.close();service.thread.join(3)
        self.assertFalse(service.thread.is_alive());self.assertTrue(self.gpu.closed)
    def test_widget_render_all_modes_and_missing_data(self):
        for kind in WIDGET_TYPES:
            with self.subTest(kind=kind):
                b=new_widget(kind);b.widget_width=300;b.widget_height=170;b.shadow_enabled=False;b.opacity=0;b.border_opacity=0
                ready=render_panel(b,reading=demo_reading(kind))
                waiting=render_panel(b)
                unavailable=render_panel(b,reading=Reading(Sample(0,{},'Недоступно')))
                self.assertEqual(ready.size,(300,170))
                self.assertNotEqual(ready.tobytes(),waiting.tobytes())
                self.assertNotEqual(waiting.tobytes(),unavailable.tobytes())
                self.assertEqual(ready.getpixel((1,1))[3],0)
                self.assertGreater(ready.getchannel('A').getextrema()[1],200)
                self.assertEqual(preview_panel(b,500,200).size,(500,200))
    def test_base_cache_and_true_alpha(self):
        b=new_widget('ram');b.opacity=0;b.border_opacity=0;b.shadow_enabled=False;b.glow_enabled=False
        content=demo_reading('ram');base=render_base(b);image=render_panel(b,base=base,reading=content)
        self.assertEqual(base.getchannel('A').getextrema(),(0,0));self.assertEqual(image.getpixel((b.widget_width//2,b.widget_height-3))[3],0)
    def test_placement_nonoverlap_negative_monitor(self):
        work=(-1440,0,0,800);others=[]
        for kind in WIDGET_TYPES:
            w,h,_=panel_layout(new_widget(kind));x,y=widget_position(w,h,work,others)
            r=Rect(x,y,w,h)
            self.assertTrue(work[0]<=x and r.right<=work[2] and work[1]<=y and r.bottom<=work[3])
            self.assertTrue(all(r.right<=o.x or r.x>=o.right or r.bottom<=o.y or r.y>=o.bottom for o in others))
            others.append(r)
    def test_formatting(self):
        self.assertEqual(speed(None),'—');self.assertEqual(speed(1024),'1,0 КиБ/с')
        self.assertEqual(pct(None),'—');self.assertEqual(gib(2**30),'1,0 ГиБ')
        self.assertGreaterEqual(nice_max(98217),98217)

if __name__=='__main__':unittest.main()
