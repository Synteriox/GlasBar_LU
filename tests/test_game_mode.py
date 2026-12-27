from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch
import tempfile,time
from glasbar import native
from glasbar.game_mode import GameMode
from glasbar.model import Bar,Config,new_widget,save_config,load_config
from glasbar.ui import App,Panel
from glasbar.monitor import MonitorService,Sample

class GameLogicTests(TestCase):
    def test_auto_entry_and_delayed_exit(self):
        g=GameMode()
        self.assertFalse(g.update(0,False))
        self.assertTrue(g.update(1,True));self.assertTrue(g.active)
        self.assertFalse(g.update(2,False));self.assertTrue(g.active)
        self.assertFalse(g.update(3.9,False))
        self.assertTrue(g.update(4,False));self.assertFalse(g.active)
    def test_manual_and_off_are_explicit(self):
        g=GameMode('manual')
        self.assertTrue(g.update(1));self.assertFalse(g.update(99))
        g.choose('off');self.assertTrue(g.update(100,True));self.assertFalse(g.active)
        g.choose('auto');self.assertTrue(g.update(101,True))
    def test_fullscreen_geometry_multiple_monitors(self):
        bounds=(-1920,0,0,1080)
        self.assertTrue(native.fullscreen_candidate(bounds,bounds,'Game',0))
        self.assertTrue(native.fullscreen_candidate((-1921,-1,1,1081),bounds,'Game',0))
        self.assertFalse(native.fullscreen_candidate((-1920,0,0,1040),bounds,'Game',0))
        self.assertFalse(native.fullscreen_candidate(bounds,bounds,'Game',native.WS_CAPTION))
        self.assertFalse(native.fullscreen_candidate(bounds,bounds,'WorkerW',0))
        self.assertFalse(native.fullscreen_candidate(bounds,bounds,'#32768',0))
        self.assertFalse(native.fullscreen_candidate(bounds,bounds,'Game',native.WS_CHILD))
    def test_foreground_filter_own_shell_and_cloaked_windows(self):
        bounds=(0,0,1920,1080)
        bindings={'IS_WINDOWS':True,'GetForegroundWindow':lambda:11,'IsWindow':lambda h:True,
                  'IsWindowVisible':lambda h:True,'IsIconic':lambda h:False,'_cloaked':lambda h:False,
                  '_window_pid':lambda h:99 if h==11 else 88,'_process_name':lambda pid:'game.exe','GetShellWindow':lambda:10,
                  '_monitor_geometry':lambda h:(bounds,bounds),'_window_class':lambda h:'Game',
                  'GetWLP':lambda h,i:0,'IsZoomed':lambda h:False}
        with ExitStack() as stack:
            for k,v in bindings.items():stack.enter_context(patch.object(native,k,v,create=True))
            self.assertTrue(native.fullscreen_foreground())
            with patch.object(native.os,'getpid',return_value=99):self.assertFalse(native.fullscreen_foreground())
            with patch.object(native,'_window_pid',return_value=88):self.assertFalse(native.fullscreen_foreground())
            with patch.object(native,'_cloaked',return_value=True):self.assertFalse(native.fullscreen_foreground())
    def test_old_configs_and_global_policy(self):
        self.assertTrue(Config.from_dict({'schema':1,'bars':[]}).game_auto)
        self.assertFalse(Config.from_dict({'schema':1,'bars':[],'game_auto':False}).game_auto)
        self.assertTrue(Config.from_dict({'schema':1,'bars':[],'game_auto':'false'}).game_auto)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'config.json';cfg=Config(game_auto=False,bars=[Bar(topmost=False)])
            save_config(p,cfg);self.assertEqual(asdict(load_config(p)),asdict(cfg))

class GameControllerTests(TestCase):
    def make_app(self):
        return NS(game=GameMode(),game_paused=False,monitor=Mock(),weather=Mock(),audio=Mock(),
                  audio_job='job',root=Mock(),process_window=Mock(),panels={'a':Mock(),'b':Mock()},
                  refresh_list=Mock(),refresh_game_status=Mock(),sync_desktop_layers=Mock())
    def test_pause_cancels_all_producers_then_resumes_once(self):
        a=self.make_app()
        App.set_game_paused(a,True)
        self.assertTrue(a.game_paused);a.monitor.set_requests.assert_called_once_with(())
        a.weather.set_requests.assert_called_once_with(());a.audio.set_requests.assert_called_once_with(False)
        a.root.after_cancel.assert_called_once_with('job');self.assertIsNone(a.audio_job)
        a.process_window.pause.assert_called_once()
        for p in a.panels.values():p.suspend_for_game.assert_called_once()
        App.set_game_paused(a,True)
        a.monitor.set_requests.assert_called_once()
        App.set_game_paused(a,False)
        self.assertFalse(a.game_paused);a.sync_desktop_layers.assert_called_once()
        for p in a.panels.values():p.resume_from_game.assert_called_once()
    def test_paused_poll_only_schedules_slow_heartbeat(self):
        a=self.make_app();a.game_paused=True;a.closing=False;a.tray=None
        a.check_game_mode=Mock();a.poll=Mock();a.refresh_widgets=Mock();a.update_audio_requests=Mock()
        App.poll(a)
        a.root.after.assert_called_once_with(500,a.poll);a.monitor.set_requests.assert_not_called()
        a.refresh_widgets.assert_not_called();a.update_audio_requests.assert_not_called()
        for p in a.panels.values():p.poll.assert_not_called()
        self.assertEqual(App.audio_panels(a),[])
    def test_manual_not_persisted_and_auto_failure_rolls_back(self):
        a=self.make_app();a.config=Config();a.persist=Mock(return_value=False);a.check_game_mode=Mock()
        App.choose_game_mode(a,'manual');self.assertEqual(a.game.mode,'manual');a.persist.assert_not_called()
        App.choose_game_mode(a,'off');self.assertTrue(a.config.game_auto);self.assertEqual(a.game.mode,'manual')
        a.persist.return_value=True;App.choose_game_mode(a,'off');self.assertFalse(a.config.game_auto);self.assertEqual(a.game.mode,'off')
    def test_desktop_registry_never_restores_paused_surfaces(self):
        p=Panel.__new__(Panel);p.app=NS(game_paused=True);p.bar=Bar(topmost=False)
        self.assertEqual(p.desktop_windows(),[])

class IdleWorkerTests(TestCase):
    def test_monitor_sleeps_and_resumes_without_repeated_device_reset(self):
        collector=Mock();collector.collect.side_effect=lambda keys,now:{k:Sample(now,{'load':1}) for k in keys}
        svc=MonitorService(collector)
        def until(predicate):
            deadline=time.monotonic()+2
            while not predicate() and time.monotonic()<deadline:time.sleep(.02)
            self.assertTrue(predicate())
        try:
            until(lambda:collector.reset.called)
            baseline=collector.reset.call_count
            time.sleep(1.1);self.assertEqual(collector.reset.call_count,baseline)
            svc.set_requests([('cpu','')]);until(lambda:svc.reading(('cpu','')) is not None)
            svc.set_requests(());until(lambda:collector.reset.call_count>baseline)
            total=collector.collect.call_count;time.sleep(1.1);self.assertEqual(collector.collect.call_count,total)
            svc.set_requests([('cpu','')]);until(lambda:svc.reading(('cpu','')) is not None)
        finally:svc.close();self.assertTrue(svc.wait_closed(2))

class GameTkTests(TestCase):
    def test_actual_pause_resume_preserves_hidden_and_autohide_and_new_panels(self):
        import tkinter as tk
        try:root=tk.Tk()
        except tk.TclError:self.skipTest('No test display')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'config.json'
            visible=Bar(name='Visible',topmost=False,x=30,y=60)
            manual_hidden=Bar(name='Hidden',visible=False)
            auto=Bar(name='Auto',auto_hide=True,dock_edge='right',topmost=False)
            cfg=Config(bars=[visible,manual_hidden,auto],game_auto=False)
            save_config(p,cfg)
            app=App(root,p,True)
            try:
                root.update();a,b,c=[app.panels[x.id] for x in cfg.bars]
                c.auto_state.hidden=True;c.hide_automatically();root.update()
                self.assertTrue(a.win.winfo_ismapped());self.assertFalse(b.win.winfo_ismapped())
                self.assertTrue(c.reveal_win.winfo_ismapped())
                before=[asdict(x) for x in app.config.bars]
                app.choose_game_mode('manual');root.update()
                self.assertTrue(app.game_paused);self.assertFalse(a.win.winfo_ismapped())
                self.assertFalse(c.reveal_win.winfo_ismapped())
                self.assertEqual([asdict(x) for x in app.config.bars],before)
                new=Bar(name='New',x=80,y=80);app.config.bars.append(new);app.panels[new.id]=Panel(app,new)
                root.update();self.assertFalse(app.panels[new.id].win.winfo_ismapped())
                app.choose_game_mode('off');root.update()
                self.assertFalse(app.game_paused);self.assertTrue(a.win.winfo_ismapped())
                self.assertFalse(b.win.winfo_ismapped());self.assertTrue(c.auto_state.hidden)
                self.assertTrue(c.reveal_win.winfo_ismapped());self.assertFalse(c.win.winfo_ismapped())
                self.assertTrue(app.panels[new.id].win.winfo_ismapped())
                self.assertEqual([asdict(x) for x in app.config.bars[:3]],before)
            finally:app.shutdown()
