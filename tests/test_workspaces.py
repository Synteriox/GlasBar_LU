"""Workspace persistence and controller regression checks without Windows."""
import copy
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from glasbar import workspaces, profiles
from glasbar.model import Bar, Config, Shortcut, new_widget, load_config, save_config
from glasbar.ui import App, Settings


class WorkspaceTests(TestCase):
    def config(self):
        bar=Bar(name='Запуск',x=-45,y=150,topmost=False,locked=True,opacity=43,
                shortcuts=[Shortcut(name='Проводник',target='explorer.exe'),
                           Shortcut(kind='group',name='Инструменты',children=[Shortcut(name='Терминал',target='cmd.exe')])])
        clock=new_widget('clock');clock.clock_style='analog';clock.widget_width=420
        audio=new_widget('audio');audio.audio_style='dots';audio.audio_fps=20;audio.visible=False
        return Config(bars=[bar,clock,audio],profiles=[profiles.make_profile('Мой стиль',bar)],
                      default_profile_id='builtin:clear',settings_width=1250)

    def test_legacy_config_keeps_all_fields(self):
        old=asdict(self.config());old.pop('workspaces');old.pop('active_workspace_id')
        restored=Config.from_dict(old)
        self.assertEqual(restored.workspaces,[])
        self.assertEqual(restored.active_workspace_id,'')
        self.assertEqual({k:v for k,v in asdict(restored).items() if k in old},old)

    def test_create_preserves_live_objects_and_all_properties(self):
        config=self.config()
        created=workspaces.create_workspace(config,'  Работа  ')
        self.assertIs(created.bars,config.bars)
        self.assertEqual(created.workspaces[0]['name'],'Работа')
        self.assertEqual(created.active_workspace_id,created.workspaces[0]['id'])
        self.assertEqual(created.workspaces[0]['bars'],[asdict(b) for b in config.bars])
        self.assertEqual(config.workspaces,[])
        self.assertEqual(created.profiles,config.profiles)

    def test_save_reload_and_automatic_snapshot_update(self):
        config=workspaces.create_workspace(self.config(),'Мой профиль')
        other=workspaces.create_workspace(config,'Второй')
        other.bars[0].x=780;other.bars[0].shortcuts[0].name='Файлы'
        other.bars[1].widget_width=510;other.bars[2].topmost=False
        other.bars.append(new_widget('gpu'))
        with TemporaryDirectory() as td:
            path=Path(td)/'config.json';save_config(path,other)
            restored=load_config(path)
            self.assertEqual(restored,other)
            self.assertEqual(restored.active_workspace_id,other.active_workspace_id)
            self.assertEqual(restored.workspaces[0]['bars'][0]['x'],-45)
            self.assertEqual(restored.bars[0].shortcuts[0].name,'Файлы')
            self.assertEqual(restored.bars[1].widget_width,510)
            self.assertEqual(len(restored.bars),4)
            self.assertEqual(restored.workspaces[1]['bars'],[asdict(b) for b in restored.bars])

    def test_switch_keeps_unsaved_live_commit_and_separate_bars(self):
        a=workspaces.create_workspace(self.config(),'A')
        b=workspaces.create_workspace(a,'B');bid=b.active_workspace_id
        b.bars[0].x=222;b.bars[0].shortcuts.clear();b.bars.pop()
        first=workspaces.activate_workspace(b,a.active_workspace_id)
        self.assertEqual(first.bars[0].x,-45);self.assertEqual(len(first.bars),3)
        self.assertEqual(len(first.bars[0].shortcuts),2)
        self.assertEqual(first.bars[0].id,b.bars[0].id)
        self.assertIsNot(first.bars[0],b.bars[0])
        first.bars[1].clock_style='digital'
        second=workspaces.activate_workspace(first,bid)
        self.assertEqual(second.bars[0].x,222);self.assertEqual(second.bars[0].shortcuts,[])
        self.assertEqual(len(second.bars),2);self.assertEqual(second.bars[1].clock_style,'analog')
        self.assertEqual(second.workspaces[0]['bars'][1]['clock_style'],'digital')

    def test_active_empty_workspace_is_not_replaced_by_defaults(self):
        config=workspaces.create_workspace(Config(),'Пусто')
        with TemporaryDirectory() as td:
            path=Path(td)/'config.json';save_config(path,config)
            self.assertEqual(load_config(path).bars,[])
            self.assertEqual(load_config(path).active_workspace_id,config.active_workspace_id)

    def test_active_snapshot_is_restored_even_if_root_layout_differs(self):
        config=workspaces.create_workspace(self.config(),'A')
        data=asdict(config);data['bars']=[]
        restored=Config.from_dict(data)
        self.assertEqual(restored.bars,config.bars)

    def test_invalid_snapshot_falls_back_to_live_config(self):
        config=workspaces.create_workspace(self.config(),'A')
        data=asdict(config);data['workspaces'][0]['bars']=[None]
        restored=Config.from_dict(data)
        self.assertEqual(restored.bars,config.bars)
        self.assertEqual(restored.active_workspace_id,'')
        self.assertEqual(restored.workspaces,[])

    def test_distinct_labels_and_stable_ids(self):
        a=workspaces.create_workspace(self.config(),'Работа')
        b=workspaces.create_workspace(a,'работа')
        self.assertEqual(b.workspaces[1]['name'],'работа (2)')
        renamed=workspaces.rename_workspace(b,a.active_workspace_id,'Вечер')
        self.assertEqual(renamed.workspaces[0]['name'],'Вечер')
        self.assertEqual(renamed.workspaces[0]['id'],a.active_workspace_id)
        self.assertEqual(renamed.active_workspace_id,b.active_workspace_id)

    def test_delete_active_preserves_layout(self):
        a=workspaces.create_workspace(self.config(),'A')
        b=workspaces.delete_workspace(a,a.active_workspace_id)
        self.assertIs(a.bars,b.bars)
        self.assertEqual(b.active_workspace_id,'');self.assertEqual(b.workspaces,[])
        self.assertEqual(len(a.workspaces),1)

    def test_leave_active_keeps_snapshot_and_live_then_detaches(self):
        a=workspaces.create_workspace(self.config(),'A')
        a.bars[0].x=999
        b=workspaces.activate_workspace(a,'')
        self.assertIs(a.bars,b.bars)
        self.assertEqual(b.workspaces[0]['bars'][0]['x'],999)
        b.bars[0].x=222
        restored=workspaces.activate_workspace(b,a.active_workspace_id)
        self.assertEqual(restored.bars[0].x,999)

    def test_failed_atomic_save_does_not_change_snapshot_or_disk(self):
        config=workspaces.create_workspace(self.config(),'A')
        with TemporaryDirectory() as td:
            path=Path(td)/'config.json';save_config(path,config)
            before=path.read_bytes();snap=copy.deepcopy(config.workspaces)
            config.bars[0].x=199
            with patch('glasbar.model.os.replace',side_effect=OSError('disk error')):
                with self.assertRaises(OSError):save_config(path,config)
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(config.workspaces,snap)
            self.assertEqual(list(Path(td).iterdir()),[path])

    def test_invalid_names_ids_and_limit(self):
        config=self.config()
        with self.assertRaises(ValueError):workspaces.create_workspace(config,'  ')
        with self.assertRaises(ValueError):workspaces.activate_workspace(config,'missing')
        config.workspaces=[{'id':str(i),'name':str(i),'bars':[]} for i in range(workspaces.MAX_WORKSPACES)]
        with self.assertRaises(ValueError):workspaces.create_workspace(config,'A')


class ControllerTests(TestCase):
    def app(self,config,success=True):
        return NS(config=config,root=Mock(),persist=Mock(return_value=success),
                  panels={b.id:Mock() for b in config.bars},settings={},
                  refresh_list=Mock(),refresh_workspace_controls=Mock(),
                  sync_desktop_layers=Mock(),status=Mock())

    def test_workspace_switch_recreates_only_after_save(self):
        cfg=workspaces.create_workspace(Config(bars=[Bar()]),'A')
        cfg=workspaces.create_workspace(cfg,'B')
        candidate=workspaces.activate_workspace(cfg,cfg.workspaces[0]['id'])
        app=self.app(cfg);old=next(iter(app.panels.values()))
        with patch('glasbar.ui.Panel') as panel:
            self.assertTrue(App.commit_workspace(app,candidate))
        app.persist.assert_called_once();old.destroy.assert_called_once()
        panel.assert_called_once_with(app,candidate.bars[0])
        self.assertIs(app.config,candidate)

    def test_workspace_commit_failure_leaves_old_panel_objects(self):
        cfg=workspaces.create_workspace(Config(bars=[Bar()]),'A')
        candidate=workspaces.create_workspace(cfg,'B')
        app=self.app(cfg,False);old=next(iter(app.panels.values()))
        with patch('glasbar.ui.messagebox.showerror'),patch('glasbar.ui.Panel') as panel:
            self.assertFalse(App.commit_workspace(app,candidate))
        self.assertIs(app.config,cfg);old.destroy.assert_not_called();panel.assert_not_called()

    def test_workspace_creation_does_not_rebuild_panels(self):
        cfg=Config(bars=[Bar()])
        app=self.app(cfg);old=next(iter(app.panels.values()))
        self.assertTrue(App.commit_workspace(app,workspaces.create_workspace(cfg,'A')))
        old.destroy.assert_not_called()

    def test_bulk_desktop_includes_hidden_and_updates_settings(self):
        bars=[Bar(topmost=True),new_widget('clock'),new_widget('audio')]
        bars[2].visible=False
        cfg=Config(bars=bars);app=self.app(cfg)
        field=Mock();app.settings[bars[0].id]=NS(fields={'topmost':field},
            choices={'topmost':{'Только рабочий стол':False,'Поверх окон':True}})
        self.assertTrue(App.set_all_topmost(app,False))
        self.assertTrue(all(not b.topmost for b in bars));self.assertFalse(bars[2].visible)
        app.persist.assert_called_once();field.set.assert_called_once_with('Только рабочий стол')
        app.sync_desktop_layers.assert_called_once()
        for p in app.panels.values():p.refresh.assert_called_once()
        self.assertTrue(App.set_all_topmost(app,True));self.assertTrue(all(b.topmost for b in bars))

    def test_bulk_failure_restores_modes_and_does_not_refresh(self):
        cfg=Config(bars=[Bar(topmost=False),Bar(topmost=True)])
        app=self.app(cfg,False)
        with patch('glasbar.ui.messagebox.showerror'):
            self.assertFalse(App.set_all_topmost(app,False))
        self.assertEqual([b.topmost for b in cfg.bars],[False,True])
        for p in app.panels.values():p.refresh.assert_not_called()

    def test_apply_settings_failure_reverts_committed_bar(self):
        b=Bar(name='Old',opacity=45)
        app=self.app(Config(bars=[b]));app.changed=Mock(return_value=False)
        edited=copy.copy(b);edited.name='New';edited.opacity=70
        self.assertFalse(App.apply_bar_settings(app,b,edited,['name','opacity']))
        self.assertEqual((b.name,b.opacity),('Old',45))
        app.panels[b.id].refresh.assert_called_once()

    def test_apply_settings_success_preserves_bar_identity(self):
        b=Bar(name='Old');app=self.app(Config(bars=[b]));app.changed=Mock(return_value=True)
        edit=copy.copy(b);edit.name='New'
        self.assertTrue(App.apply_bar_settings(app,b,edit,['name']))
        self.assertIs(app.config.bars[0],b);self.assertEqual(b.name,'New')

    def test_apply_message_correct_for_success_and_failure(self):
        b=Bar()
        for success in (True,False):
            settings=NS(bar=b,app=NS(apply_bar_settings=Mock(return_value=success)),
                        draft=Mock(return_value=b),fields={},win=Mock(),apply_status=Mock(),
                        clear_apply_notice=Mock(),schedule_preview=Mock(),apply_notice=Mock())
            Settings.apply(settings)
            msg=settings.apply_status.set.call_args.args[0]
            self.assertEqual(msg,'Изменения применены' if success else 'Не удалось сохранить изменения. Повтори попытку.')
            settings.apply_notice.configure.assert_called_once_with(style='Success.TLabel' if success else 'Error.TLabel')
