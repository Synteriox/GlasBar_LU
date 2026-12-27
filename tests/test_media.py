import math
import time
import unittest
from array import array
from dataclasses import asdict
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from glasbar.audio_meter import (
    AudioService, WASAPILoopback, N, BANDS, WAVE, SILENCE,
    analyze, decode_pcm, fft_magnitudes, clock_reading, clock_text,
)
from glasbar.model import Bar, new_widget, SYSTEM_WIDGET_TYPES
from glasbar.monitor import demo_reading, Reading, Sample
from glasbar.renderer import render_panel, render_base

def wait_for(predicate, timeout=2):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if predicate():return True
        time.sleep(.015)
    return bool(predicate())

class MediaTests(unittest.TestCase):
    def test_old_config_and_validated_media_fields(self):
        old=Bar.from_dict({'name':'test','widget_type':'ram','widget_width':500,'opacity':37})
        self.assertEqual((old.widget_width,old.opacity,old.audio_style,old.clock_style),(500,37,'bars','digital'))
        b=Bar.from_dict({'widget_type':'audio','audio_style':'bad','audio_gain':999,'audio_bands':-1,'audio_fps':0})
        self.assertEqual((b.audio_style,b.audio_gain,b.audio_bands,b.audio_fps),('bars',300,12,10))
        for kind in ('audio','clock'):
            b=new_widget(kind);b.audio_style='dots';b.clock_style='analog';b.clock_seconds=False;b.clock_date=False;b.clock_24h=False;b.clock_numbers=False
            self.assertEqual(asdict(b),asdict(Bar.from_dict(asdict(b))))
        self.assertEqual(len(SYSTEM_WIDGET_TYPES),5)
    def test_fft_peak(self):
        # Numeric DSP fixture, no playback or file.
        x=[.5*math.sin(math.tau*64*i/N) for i in range(N)]
        m=fft_magnitudes(x)
        self.assertEqual(max(range(len(m)),key=m.__getitem__),64)
        self.assertAlmostEqual(m[64],.5,places=2)
        v=analyze(x,48000)
        self.assertEqual(len(v['wave']),WAVE);self.assertEqual(len(v['bands']),BANDS)
        self.assertGreater(max(v['bands']),.8)
        self.assertTrue(all(0<=n<=1 for n in v['bands']))
    def test_silence_and_no_fft_in_wave_mode(self):
        self.assertEqual(analyze([0.]*N,48000),SILENCE)
        with patch('glasbar.audio_meter.fft_magnitudes',side_effect=AssertionError):
            a=analyze([.2]*N,48000,False)
        self.assertAlmostEqual(a['rms'],.2);self.assertEqual(a['bands'],SILENCE['bands'])
        self.assertTrue(all(abs(v-.2)<1e-5 for v in a['wave']))
    def test_decode(self):
        self.assertEqual(decode_pcm(array('h',[16384,-16384,16384,-16384]).tobytes(),2,False),[.5,.5])
        self.assertEqual(decode_pcm(array('f',[.5,.25,-.5,-.25]).tobytes(),2,True),[.375,-.375])
        self.assertEqual(decode_pcm(array('f',[float('nan'),2,-2]).tobytes(),1,True),[0,1,-1])
    def test_backend_only_default_loopback(self):
        stream=Mock();engine=Mock()
        engine.get_default_wasapi_loopback.return_value={'isLoopbackDevice':True,'index':7,'maxInputChannels':2,'defaultSampleRate':48000.}
        engine.open.return_value=stream
        mod=SimpleNamespace(PyAudio=lambda:engine,paFloat32=1,paInt16=2,paContinue=0)
        backend=WASAPILoopback(mod)
        engine.get_default_wasapi_loopback.assert_called_once()
        opts=engine.open.call_args.kwargs
        self.assertEqual(opts['input_device_index'],7)
        self.assertTrue(opts['input']);self.assertNotIn('output',opts)
        raw=array('f',[.2,.3]).tobytes();self.assertEqual(opts['stream_callback'](raw,1,{},0),(None,0))
        self.assertEqual(backend.chunks()[0][1],raw)
        backend.close();stream.close.assert_called_once();engine.terminate.assert_called_once()
    def test_denies_non_loopback_and_cleans_up(self):
        engine=Mock();engine.get_default_wasapi_loopback.return_value={'isLoopbackDevice':False}
        with self.assertRaises(RuntimeError):WASAPILoopback(SimpleNamespace(PyAudio=lambda:engine))
        engine.open.assert_not_called();engine.terminate.assert_called_once()
    def test_integer_pcm_fallback(self):
        engine=Mock();engine.get_default_wasapi_loopback.return_value={'isLoopbackDevice':True,'index':8,'maxInputChannels':2,'defaultSampleRate':44100}
        stream=Mock();engine.open.side_effect=[OSError('format unsupported'),stream]
        backend=WASAPILoopback(SimpleNamespace(PyAudio=lambda:engine,paFloat32=1,paInt16=2,paContinue=0))
        self.assertFalse(backend.float_pcm);self.assertEqual(engine.open.call_args.kwargs['format'],2)
        backend.close()
    def test_lazy_shared_worker_and_hide(self):
        backend=Mock(channels=1,rate=48000,float_pcm=True);backend.alive.return_value=True;backend.chunks.return_value=[]
        factory=Mock(return_value=backend);svc=AudioService(factory)
        self.assertIsNone(svc.thread);factory.assert_not_called()
        try:
            svc.set_requests(True,True,20)
            self.assertTrue(wait_for(lambda:svc.reading() is not None))
            self.assertEqual(svc.reading().current.values,SILENCE)
            svc.set_requests(True,False,30);time.sleep(.07);factory.assert_called_once()
            svc.set_requests(False)
            self.assertTrue(wait_for(lambda:backend.close.called));self.assertIsNone(svc.reading())
            svc.set_requests(True,True,20);self.assertTrue(wait_for(lambda:factory.call_count==2))
        finally:
            svc.close();svc.thread.join(2)
        self.assertFalse(svc.thread.is_alive())
    def test_missing_backend_and_restart(self):
        factory=Mock(side_effect=RuntimeError('Установи PyAudioWPatch'));svc=AudioService(factory)
        try:
            svc.set_requests(True)
            self.assertTrue(wait_for(lambda:svc.reading() is not None))
            self.assertEqual(svc.reading().current.error,'Установи PyAudioWPatch')
            svc.restart();self.assertTrue(wait_for(lambda:factory.call_count==2))
        finally:
            svc.close();svc.thread.join(2)
    def test_clock_format_and_stable_tokens(self):
        dt=datetime(2026,12,25,22,42,18)
        self.assertEqual(clock_text(dt,True,True),'22:42:18')
        self.assertEqual(clock_text(dt,False,False),'10:42 PM')
        self.assertEqual(clock_reading(False,dt)[1],clock_reading(False,dt.replace(second=59))[1])
        self.assertNotEqual(clock_reading(True,dt)[1],clock_reading(True,dt.replace(second=59))[1])
    def test_all_media_modes_at_min_max_and_zero_background(self):
        for kind,key,styles in [('audio','audio_style',('wave','bars','dots')),('clock','clock_style',('analog','digital'))]:
            for size in ((260,150),(960,600),(300,500),(960,150)):
                images=[]
                for style in styles:
                    b=new_widget(kind);b.widget_width,b.widget_height=size;setattr(b,key,style)
                    b.opacity=0;b.border_opacity=0;b.shadow_enabled=False;b.glow_enabled=False;b.radius=60
                    base=render_base(b);self.assertEqual(base.getchannel('A').getextrema(),(0,0))
                    im=render_panel(b,reading=demo_reading(kind),base=base)
                    self.assertEqual(im.size,size);self.assertEqual(im.getpixel((0,0))[3],0)
                    self.assertGreater(im.getchannel('A').getextrema()[1],200);images.append(im.tobytes())
                self.assertEqual(len(set(images)),len(styles))
    def test_controller_routes_media_away_from_system_monitor(self):
        from glasbar.ui import Panel
        audio=Mock();audio.reading.return_value=demo_reading('audio')
        app=SimpleNamespace(audio=audio,monitor=Mock())
        p=SimpleNamespace(display_bar=new_widget('audio'),app=app)
        reading,token=Panel.widget_reading(p)
        self.assertIs(reading,audio.reading.return_value);self.assertEqual(token[0],'audio')
        p.display_bar=new_widget('clock')
        reading,token=Panel.widget_reading(p)
        self.assertIsInstance(reading.current.values['datetime'],datetime)
        app.monitor.reading.assert_not_called()
    def test_controller_requests_only_visible_audio(self):
        from glasbar.ui import App
        def panel(kind,visible=True,hidden=False,style='bars',fps=20):
            b=new_widget(kind);b.visible=visible;b.audio_style=style;b.audio_fps=fps
            return SimpleNamespace(display_bar=b,auto_state=SimpleNamespace(hidden=hidden))
        app=SimpleNamespace(panels={1:panel('audio',style='wave',fps=12),
             2:panel('audio',hidden=True,fps=30),3:panel('audio',visible=False),
             4:panel('clock')},audio=Mock(),root=Mock(),audio_job=None,refresh_audio_widgets=Mock())
        app.audio_panels=lambda:App.audio_panels(app)
        App.update_audio_requests(app)
        app.audio.set_requests.assert_called_with(True,False,12)
        app.root.after.assert_called_once()
        app.panels[2].auto_state.hidden=False
        App.update_audio_requests(app);app.audio.set_requests.assert_called_with(True,True,30)
        app.panels[1].display_bar.visible=False;app.panels[2].display_bar.visible=False
        App.update_audio_requests(app);app.audio.set_requests.assert_called_with(False,False,20)
    def test_silent_vs_active_graph(self):
        for style in ('wave','bars','dots'):
            b=new_widget('audio');b.audio_style=style
            silent=render_panel(b,reading=Reading(Sample(0,dict(SILENCE))))
            active=render_panel(b,reading=demo_reading('audio'))
            self.assertNotEqual(silent.tobytes(),active.tobytes())

if __name__=='__main__':unittest.main()
