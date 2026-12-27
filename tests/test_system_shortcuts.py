"""Presets, icon caching, Win32 resource ownership and real Tk controls."""
import ctypes as C
from dataclasses import asdict
from io import BytesIO
import ntpath
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch
import uuid
from PIL import Image
from glasbar import native, renderer, workspaces
from glasbar.model import Bar, Config, Shortcut, new_widget, save_config, load_config
from glasbar.system_shortcuts import PRESETS, BY_KEY, append_presets, icon_reference, preset_for, system_icon, valid_icon_reference
from glasbar.ui import App, ShortcutDialog, system_menu_button, setup_style


class SystemShortcutTests(TestCase):
    def test_exact_four_presets_and_new_ids(self):
        self.assertEqual([p.key for p in PRESETS],['computer','recycle','explorer','control'])
        self.assertEqual([p.create().arguments for p in PRESETS],['shell:MyComputerFolder','shell:RecycleBinFolder','',''])
        for p in PRESETS:
            a,b=p.create(),p.create()
            self.assertNotEqual(a.id,b.id);self.assertEqual(a.name,p.name)
            self.assertTrue(valid_icon_reference(a.icon));self.assertEqual(preset_for(a),p)
            self.assertEqual(Shortcut.from_dict(asdict(a)),a)

    def test_legacy_manual_equivalent_and_add_all_without_duplicates(self):
        manual=Shortcut(name='PC',target=r'C:\Windows\explorer.exe',arguments='shell:MyComputerFolder')
        self.assertEqual(icon_reference(manual),'system:computer')
        rows=[manual,Shortcut(target='a.exe',icon='system:recycle')]
        added=append_presets(rows,[p.key for p in PRESETS]);self.assertEqual(len(added),3)
        self.assertIs(rows[0],manual);self.assertEqual(len(rows),5)
        self.assertEqual(append_presets(rows,[p.key for p in PRESETS]),[])
        self.assertEqual(preset_for(Shortcut(target='explorer.exe',arguments='shell:ControlPanelFolder')),BY_KEY['control'])
        self.assertIsNone(preset_for(Shortcut(target='explorer.exe',arguments='C:\\Temp')))

    def test_config_persistence_and_workspace_roundtrip(self):
        with TemporaryDirectory() as td:
            path=Path(td)/'config.json';bar=Bar(shortcuts=[p.create() for p in PRESETS]);cfg=Config(bars=[bar])
            save_config(path,cfg);loaded=load_config(path)
            self.assertEqual(asdict(loaded.bars[0]),asdict(bar))
            other=workspaces.create_workspace(loaded,'Other')
            restored=workspaces.activate_workspace(other,loaded.active_workspace_id)
            self.assertEqual(restored.bars[0].shortcuts,bar.shortcuts)

    def test_system_picker_and_custom_override(self):
        item=BY_KEY['computer'].create();item.icon='system:control';self.assertEqual(icon_reference(item),'system:control')
        self.assertIsNone(system_icon('system:invalid'));self.assertFalse(valid_icon_reference('system:invalid'))
        with TemporaryDirectory() as td:
            f=Path(td)/'my.png';Image.new('RGBA',(48,48),'red').save(f)
            item.icon=str(f);self.assertTrue(valid_icon_reference(item.icon))
            self.assertEqual(renderer.icon_for(item,32).getpixel((16,16)),(255,0,0,255))
        renderer.clear_icons()

    def test_native_launch_uses_absolute_windows_path_and_arguments(self):
        with patch.object(native,'IS_WINDOWS',True),patch.dict(os.environ,{'SystemRoot':r'D:\Windows'}),patch.object(native.os.path,'expandvars',ntpath.expandvars),patch.object(native,'hwnd',return_value=9),patch.object(native,'ShellExecute',return_value=33,create=True) as launch:
            for p in PRESETS:
                native.launch(p.create(),None)
                path=r'D:\Windows\System32\control.exe' if p.key=='control' else r'D:\Windows\explorer.exe'
                launch.assert_called_with(9,'open',path,p.arguments or None,None,1)

    def test_shared_system_icon_cache_and_alpha(self):
        renderer.clear_icons();self.addCleanup(renderer.clear_icons)
        raw=BytesIO();Image.new('RGBA',(256,256),(30,90,120,190)).save(raw,format='PNG')
        with patch.object(native,'icon_png',return_value=raw.getvalue()) as extract:
            for size in (48,96):
                icon=renderer.icon_for(BY_KEY['computer'].create(),size)
                self.assertEqual(icon.size,(size,size));self.assertEqual(icon.getpixel((0,0))[3],190)
            renderer.icon_for(Shortcut(target='other.exe',icon='system:computer'),48)
            extract.assert_called_once_with('','system:computer',256)

    def test_known_folder_api_pidl_and_cleanup(self):
        class Guid(C.Structure):
            _fields_=[('a',C.c_uint32),('b',C.c_uint16),('c',C.c_uint16),('d',C.c_uint8*8)]
        def get_id(ref,flags,token,out):
            self.assertEqual(C.string_at(ref,16),uuid.UUID(BY_KEY['computer'].folder_id).bytes_le)
            C.cast(out,C.POINTER(C.c_void_p))[0]=1234;return 0
        with patch.object(native,'GUID',Guid,create=True),patch.object(native,'SHGetKnownFolderIDList',side_effect=get_id,create=True),patch.object(native,'CoTaskMemFree',create=True) as free,patch.object(native,'_shell_hicon',return_value=777) as icon:
            self.assertEqual(native._known_folder_hicon(BY_KEY['computer'].folder_id),777)
            self.assertEqual(icon.call_args.args[0].value,1234);self.assertEqual(icon.call_args.args[1],0x8)
            self.assertEqual(free.call_args.args[0].value,1234)

    def test_normal_file_info_preserves_unicode_pointer(self):
        class Info(C.Structure):_fields_=[('iIcon',C.c_int)]
        def query(ptr,attr,out,size,flags):
            self.assertEqual(C.wstring_at(ptr),r'C:\Папка\file.exe')
            self.assertEqual(flags,0x4000);C.cast(out,C.POINTER(Info)).contents.iIcon=42;return 1
        with patch.object(native,'SHFILEINFO',Info,create=True),patch.object(native,'SHGetFileInfo',side_effect=query,create=True):
            self.assertEqual(native._shell_file_info(r'C:\Папка\file.exe',0x4000).iIcon,42)

    def test_system_hicon_prefers_known_folder_and_stock_fallback(self):
        with patch.object(native,'_known_folder_hicon',return_value=101) as known,patch.object(native,'_stock_hicon',return_value=202) as stock:
            self.assertEqual(native._system_hicon(BY_KEY['recycle']),101);stock.assert_not_called()
            known.return_value=None;self.assertEqual(native._system_hicon(BY_KEY['recycle']),202);stock.assert_called_once_with(31)

    def test_app_persistence_and_duplicate_noop(self):
        b=Bar();app=NS(find=lambda _:b,status=Mock(),changed=Mock(return_value=True),panels={},settings={},refresh_list=Mock())
        self.assertTrue(App.add_system_shortcuts(app,b.id,['computer','recycle']));self.assertEqual(len(b.shortcuts),2)
        self.assertFalse(App.add_system_shortcuts(app,b.id,['computer']));app.changed.assert_called_once_with(b.id)
        b2=new_widget('cpu');app.find=lambda _:b2;self.assertFalse(App.add_system_shortcuts(app,b2.id,['control']))

    def test_app_rolls_back_unsaved_addition(self):
        b=Bar(shortcuts=[Shortcut(target='existing.exe')]);panel=Mock();settings=Mock()
        app=NS(find=lambda _:b,status=Mock(),changed=Mock(return_value=False),panels={b.id:panel},settings={b.id:settings},refresh_list=Mock())
        self.assertFalse(App.add_system_shortcuts(app,b.id,['control']));self.assertEqual(len(b.shortcuts),1)
        panel.refresh.assert_called_once();settings.update_shortcuts.assert_called_once()


class TkSystemShortcutTests(TestCase):
    def setUp(self):
        import tkinter as tk
        try:self.root=tk.Tk()
        except tk.TclError:self.skipTest('No test display')
        self.addCleanup(self.root.destroy);self.style=setup_style(self.root)

    def test_menu_actions_with_live_tk_images(self):
        # Windows Tk's native Menu.post may run a nested modal message loop.
        # Never put an interactive popup on the user's desktop in a build test.
        # Execute exactly the registered postcommand, then invoke real Tk menu
        # entries while the root is hidden; verify the images and callbacks.
        self.root.withdraw()
        selected=[];button=system_menu_button(self.root,'+ Системные ярлыки',selected.append,all_items=True)
        button.pack();self.root.update_idletasks();menu=button.nametowidget(button.cget('menu'))
        self.assertEqual(menu.entrycget(0,'label'),'Мой компьютер')
        self.assertEqual(menu._system_photos,[])
        postcommand=menu.cget('postcommand')
        self.assertTrue(postcommand)
        menu.tk.call(postcommand)
        self.assertEqual(len(menu._system_photos),4)
        names=[str(p) for p in menu._system_photos]
        for i,name in enumerate(names):self.assertEqual(str(menu.entrycget(i,'image')),name)
        menu.tk.call(postcommand) # reopening must not allocate extra images
        self.assertEqual([str(p) for p in menu._system_photos],names)
        menu.invoke(1);menu.invoke(5)
        self.assertEqual(selected,[BY_KEY['recycle'],None])

    def test_edit_system_icon_and_save(self):
        values=[];app=NS(ui_style=self.style)
        dialog=ShortcutDialog(app,self.root,BY_KEY['computer'].create(),values.append)
        dialog.vars['icon'].set('system:control');dialog.save()
        self.assertEqual(values[0].icon,'system:control');self.assertEqual(values[0].arguments,'shell:MyComputerFolder')


class SystemSettingsIntegrationTests(TestCase):
    def test_settings_menu_add_all_and_save_to_actual_config(self):
        import tkinter as tk
        try:root=tk.Tk()
        except tk.TclError:self.skipTest('No test display')
        app=None
        try:
            with TemporaryDirectory() as td:
                path=Path(td)/'config.json';bar=Bar(name='Test system shortcuts',visible=False)
                save_config(path,Config(bars=[bar]));app=App(root,path,True)
                try:
                    app.open_settings(bar.id);settings=app.settings[bar.id]
                    settings.tabs.select(settings.shortcuts_tab);root.update_idletasks()
                    menu=settings.system_button.nametowidget(settings.system_button.cget('menu'))
                    menu.invoke(0);menu.invoke(5);root.update_idletasks()
                    saved=load_config(path);self.assertEqual([x.icon for x in saved.bars[0].shortcuts],[p.icon for p in PRESETS])
                    self.assertEqual(len(settings.tree.get_children()),4)
                    menu.invoke(5);self.assertEqual(len(app.find(bar.id).shortcuts),4)
                finally:app.shutdown();app=None;root=None
        finally:
            if app is not None:app.shutdown()
            elif root is not None:root.destroy()
