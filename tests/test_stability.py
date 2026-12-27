import copy
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch
from PIL import Image
from glasbar import renderer, workspaces, storage
from glasbar.model import Bar, Shortcut, new_widget, Config, save_config, load_config
from glasbar.monitor import Reading, Sample, MonitorService
from glasbar.audio_meter import SILENCE, audio_frame_token, audio_poll_delay, AudioService
from glasbar.ui import App, startup_matches, startup_command


class StorageTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'config.json'

    def test_first_save_and_noop(self):
        store=storage.ConfigStore(self.path);result=store.open()
        self.assertTrue(result.first_run);store.save(result.config)
        self.assertEqual(self.path.read_bytes(),store.backup.read_bytes())
        with patch.object(storage,'atomic_bytes') as write:
            store.save(result.config);write.assert_not_called()

    def test_previous_valid_backup_and_profile_recovery(self):
        store=storage.ConfigStore(self.path);cfg=workspaces.create_workspace(store.open().config,'Работа')
        cfg.bars.append(new_widget('gpu'));store.save(cfg);before=self.path.read_bytes()
        cfg.bars[0].x=555;store.save(cfg)
        self.assertEqual(store.backup.read_bytes(),before)
        self.path.write_bytes(b'{not json')
        recovered=storage.ConfigStore(self.path);loaded=recovered.open()
        self.assertIn('Восстановлена',loaded.notice);self.assertEqual(loaded.config.active_workspace_id,cfg.active_workspace_id)
        self.assertNotEqual(loaded.config.bars[0].x,555);self.assertEqual(len(loaded.config.bars),2)
        archives=list(self.path.parent.glob('*.invalid-*.json'))
        self.assertEqual(len(archives),1);self.assertEqual(archives[0].read_bytes(),b'{not json')
        recovered.save(loaded.config);self.assertEqual(load_config(self.path),loaded.config)

    def test_deleted_primary_recovers_backup(self):
        store=storage.ConfigStore(self.path);cfg=store.open().config;store.save(cfg)
        self.path.unlink();recovery=storage.ConfigStore(self.path);loaded=recovery.open()
        self.assertFalse(loaded.first_run);self.assertEqual(loaded.config,cfg)
        recovery.save(loaded.config);self.assertTrue(self.path.exists())

    def test_future_schema_is_not_overwritten(self):
        raw=b'{"schema":999,"bars":[]}'
        self.path.write_bytes(raw);store=storage.ConfigStore(self.path);res=store.open()
        self.assertTrue(res.blocked)
        with self.assertRaises(OSError):store.save(res.config)
        self.assertEqual(self.path.read_bytes(),raw)

    def test_corrupt_primary_and_backup_protected(self):
        store=storage.ConfigStore(self.path);self.path.write_bytes(b'broken');store.backup.write_bytes(b'bad backup')
        result=store.open();self.assertTrue(result.blocked)
        with self.assertRaises(OSError):store.save(result.config)
        self.assertEqual(self.path.read_bytes(),b'broken');self.assertEqual(store.backup.read_bytes(),b'bad backup')

    def test_external_edit_blocks_overwrite(self):
        store=storage.ConfigStore(self.path);cfg=store.open().config;store.save(cfg)
        external=Config(bars=[Bar(name='external')]);save_config(self.path,external)
        cfg.bars.clear()
        with self.assertRaisesRegex(OSError,'вне приложения'):store.save(cfg)
        self.assertEqual(load_config(self.path),external)

    def test_first_failed_write_does_not_leave_uncommitted_backup(self):
        store=storage.ConfigStore(self.path);cfg=store.open().config
        with patch.object(storage,'atomic_bytes',side_effect=OSError('disk error')):
            with self.assertRaises(OSError):store.save(cfg)
        self.assertFalse(self.path.exists());self.assertFalse(store.backup.exists())

    def test_backup_failure_prevents_replacing_primary(self):
        store=storage.ConfigStore(self.path);cfg=store.open().config;store.save(cfg)
        old=self.path.read_bytes();cfg.bars[0].x+=20
        with patch.object(storage,'atomic_bytes',side_effect=OSError('backup error')):
            with self.assertRaises(OSError):store.save(cfg)
        self.assertEqual(self.path.read_bytes(),old);self.assertEqual(store.expected,old)

    def test_main_failure_keeps_previous_profile_and_retries(self):
        store=storage.ConfigStore(self.path);cfg=workspaces.create_workspace(store.open().config,'A');store.save(cfg)
        old=self.path.read_bytes();snap=copy.deepcopy(cfg.workspaces);cfg.bars[0].x+=50
        def fail_primary(path,data):
            if path==self.path:raise OSError('primary write failed')
            return storage_atomic(path,data)
        storage_atomic=storage.atomic_bytes
        with patch.object(storage,'atomic_bytes',side_effect=fail_primary):
            with self.assertRaises(OSError):store.save(cfg)
        self.assertEqual(cfg.workspaces,snap);self.assertEqual(self.path.read_bytes(),old)
        store.save(cfg);self.assertEqual(load_config(self.path),cfg)

    def test_old_schema_migration_keeps_full_layout(self):
        cfg=workspaces.create_workspace(Config(bars=[new_widget('clock'),Bar(shortcuts=[Shortcut(target='explorer.exe')])]),'Old')
        save_config(self.path,cfg);store=storage.ConfigStore(self.path)
        self.assertEqual(store.open().config,cfg);store.save(cfg)
        self.assertEqual(load_config(self.path),cfg)


class ResourceTests(TestCase):
    def test_bounded_lru_evicts_old_and_oversize(self):
        @renderer.bounded_image_cache(800,3)
        def image(key,size):return Image.new('RGBA',(size,size))
        a=image('a',10);b=image('b',10)
        self.assertIs(image('a',10),a);image('c',10)
        self.assertEqual(image.cache_usage(),(2,800));self.assertIsNot(image('b',10),b)
        x=image('large',20);self.assertIsNot(image('large',20),x)
        image.cache_clear();self.assertEqual(image.cache_usage(),(0,0))

    def test_large_custom_icon_is_bounded_and_still_sharp(self):
        renderer.clear_icons()
        with TemporaryDirectory() as td:
            p=Path(td)/'large.png';Image.new('RGBA',(2048,1024),(25,180,210,255)).save(p)
            item=Shortcut(icon=str(p),target='test')
            result=renderer.icon_for(item,172)
            self.assertEqual(result.size,(172,86))
            self.assertEqual(result.getpixel((80,40)),(25,180,210,255))
            self.assertLessEqual(renderer._source_icon.cache_usage()[1],384*384*4)
        renderer.clear_icons()

    def test_gradient_exact_diagonal_reversal_and_single_pixel(self):
        for w,h in ((1,1),(1,5),(5,1),(27,13),(260,150)):
            x=renderer.gradient_rgb(w,h,'#123456','#abcdef','diagonal','#884422',47)
            y=renderer.gradient_rgb(w,h,'#123456','#abcdef','diagonal_reverse','#884422',47)
            self.assertEqual(y.tobytes(),x.transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes())

    def test_audio_heartbeat_does_not_change_visual_token(self):
        r1=Reading(Sample(1,dict(SILENCE)));r2=Reading(Sample(2,dict(SILENCE)))
        for style in ('wave','bars','dots'):
            self.assertEqual(audio_frame_token(r1,style),audio_frame_token(r2,style))
        active=Reading(Sample(3,{**SILENCE,'rms':.2,'bands':(.5,)*48}))
        self.assertNotEqual(audio_frame_token(r1,'bars'),audio_frame_token(active,'bars'))

    def test_audio_idle_poll_delay(self):
        silence=Reading(Sample(1,dict(SILENCE)))
        active=Reading(Sample(2,{**SILENCE,'rms':.2}))
        self.assertEqual(audio_poll_delay(silence,30,1),80)
        self.assertEqual(audio_poll_delay(None,30,1),140)
        self.assertLess(audio_poll_delay(active,30,1),audio_poll_delay(silence,30,1))
        self.assertLessEqual(audio_poll_delay(active,30,3),audio_poll_delay(active,30,1))

    def test_workers_stop_and_release(self):
        monitor=MonitorService();audio=AudioService()
        monitor.close();audio.close()
        self.assertTrue(monitor.wait_closed(1));self.assertTrue(audio.wait_closed(1))

    def test_hidden_audio_cancels_ui_timer(self):
        app=NS(audio_panels=lambda:[],audio=Mock(),root=Mock(),audio_job='after1',refresh_audio_widgets=Mock())
        App.update_audio_requests(app)
        app.root.after_cancel.assert_called_once_with('after1');self.assertIsNone(app.audio_job)

    def test_shutdown_cancels_and_destroys_once(self):
        app=NS(closing=False,poll_job='p',audio_job='a',menu_job='m',root=Mock(),
               monitor=Mock(),audio=Mock(),settings={'s':Mock()},panels={'p':Mock()},tray=Mock(),persist=Mock())
        App.shutdown(app);App.shutdown(app)
        self.assertEqual(app.root.after_cancel.call_count,3);app.root.destroy.assert_called_once()
        app.monitor.close.assert_called_once();app.audio.wait_closed.assert_called_once()
        self.assertEqual(app.panels,{});self.assertEqual(app.settings,{})

    def test_autostart_points_to_current_mode_and_accepts_explicit_quotes(self):
        with patch('glasbar.ui.sys.frozen',True,create=True),patch('glasbar.ui.sys.executable',r'C:\Tools\GlasBar_LU.exe'):
            self.assertTrue(startup_matches(startup_command(False),False))
            self.assertTrue(startup_matches(startup_command(False,True,True),False))
            self.assertFalse(startup_matches(startup_command(True),False))
            self.assertFalse(startup_matches(r'C:\Old\GlasBar_LU.exe',False))


class BuildTests(TestCase):
    def test_build_platform_guard_and_version_metadata(self):
        from tools import build_windows
        with patch.object(build_windows.sys,'platform','linux'):
            with self.assertRaises(RuntimeError):build_windows.require_windows()
        resource=build_windows.file_version_resource()
        self.assertIn('1.2.5-rc.2',resource)
        self.assertIn("filevers=(1,2,5,2)",resource)

    def test_explicit_inno_compiler_and_manifest_guard(self):
        from tools import build_windows
        with TemporaryDirectory() as td:
            p=Path(td)/'ISCC.exe';p.write_bytes(b'compiler path fixture')
            self.assertEqual(build_windows.locate_iscc(p),p)
            self.assertIsNone(build_windows.locate_iscc(p.with_suffix('.missing')))
            exe=Path(td)/'app.exe';exe.write_bytes(b'changed')
            smoke=Path(td)/'smoke.json';smoke.write_bytes(b'{}')
            manifest=Path(td)/'manifest.json'
            manifest.write_text(json.dumps({'version':'1.2.5-rc.2','exe_sha256':'invalid','smoke_sha256':build_windows.sha(smoke)}))
            with patch.multiple(build_windows,EXE=exe,SMOKE=smoke,MANIFEST=manifest),patch.object(build_windows,'run') as command:
                with self.assertRaises(RuntimeError):build_windows.build_installer(p)
                command.assert_not_called()

    def test_exit_warns_on_unsaved_configuration(self):
        app=NS(root=Mock(),show_manager=Mock(),persist=Mock(return_value=False),shutdown=Mock())
        with patch('glasbar.ui.messagebox.askyesno',side_effect=[True,False]) as confirm:
            App.exit_app(app)
        self.assertEqual(confirm.call_count,2);app.shutdown.assert_not_called()

    def test_system_sampling_excludes_hidden_widgets(self):
        clock=new_widget('clock');cpu=new_widget('cpu');ram=new_widget('ram');gpu=new_widget('gpu');gpu.visible=False
        panels=[NS(display_bar=b,auto_state=NS(hidden=(b is ram)),poll=Mock()) for b in (clock,cpu,ram,gpu)]
        app=NS(closing=False,tray=None,panels={str(i):p for i,p in enumerate(panels)},config=Config(bars=[clock,cpu,ram,gpu]),monitor=Mock(),root=Mock(),sync_desktop_layers=Mock(),refresh_widgets=Mock(),update_audio_requests=Mock(),poll=Mock(),check_game_mode=Mock())
        App.poll(app)
        self.assertEqual(list(app.monitor.set_requests.call_args.args[0]),[('cpu','')])
