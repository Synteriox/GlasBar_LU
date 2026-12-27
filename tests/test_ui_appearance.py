"""Appearance preferences, bounded theme assets and actual Tk smoke tests."""
import tempfile
from pathlib import Path
from dataclasses import asdict
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock,patch

from glasbar.appearance import (THEMES,THEME_NAMES,normalize_preferences,palette,contrast,DEFAULT_THEME)
from glasbar.model import Config,Bar,new_widget,save_config,load_config
from glasbar import workspaces, native
from glasbar.ui_style import UIStyle,button_sprite,check_sprite,tab_sprite,SPRITE_COUNT
from glasbar.ui import App

class PaletteTests(TestCase):
    def test_theme_validation(self):
        for theme in (None,False,[],{},'unknown'):
            self.assertEqual(normalize_preferences(theme,'BAD',999,'true'),(DEFAULT_THEME,'',100,False))
        self.assertEqual(normalize_preferences('crimson','#AA00BB',0,True),('crimson','#aa00bb',75,True))
        self.assertEqual(normalize_preferences('ocean','',True,False),('ocean','',100,False))
        self.assertEqual(normalize_preferences('frost','',float('nan'),False),('frost','',100,False))

    def test_text_contrast(self):
        self.assertEqual(set(THEMES),set(THEME_NAMES))
        for theme in THEMES:
            for accent in ('','#000000','#101010','#ffffff','#ff0000'):
                with self.subTest(theme=theme,accent=accent):
                    p=palette(theme,accent)
                    self.assertGreaterEqual(contrast(p.fg,p.surface),4.5)
                    self.assertGreaterEqual(contrast(p.muted,p.input),4.5)
                    self.assertGreaterEqual(contrast(p.accent,p.input),4.5)
                    self.assertGreaterEqual(contrast(p.accent_ink,p.accent),4.5)
                    self.assertGreaterEqual(contrast(p.fg,p.selected),4.5)

    def test_small_antialiased_assets(self):
        p=palette('crimson')
        for im in (button_sprite(p,'secondary','normal'),button_sprite(p,'primary','focus'),
                   check_sprite(p,'selected'),tab_sprite(p,'focus')):
            self.assertEqual(im.mode,'RGBA');self.assertLessEqual(im.getpixel((0,0))[3],3)
            self.assertLessEqual(im.width,28);self.assertLessEqual(im.height,28)
            self.assertGreater(im.getbbox()[2],0)
        self.assertEqual(SPRITE_COUNT,20)

    def test_preferences_are_global_not_workspace_fields(self):
        b=new_widget('weather');b.weather_city='Test';b.weather_lat='50.00000';b.weather_lon='8.00000'
        cfg=Config(bars=[b],ui_theme='ocean',ui_accent='#fa88aa',ui_opacity=91,ui_blur=True)
        a=workspaces.create_workspace(cfg,'A')
        fields=asdict(a.bars[0]);self.assertNotIn('ui_theme',a.workspaces[0]['bars'][0])
        b=workspaces.create_workspace(a,'B');c=workspaces.activate_workspace(b,a.active_workspace_id)
        self.assertEqual((c.ui_theme,c.ui_accent,c.ui_opacity,c.ui_blur),('ocean','#fa88aa',91,True))
        self.assertEqual(asdict(c.bars[0]),fields)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'config.json';save_config(p,c);self.assertEqual(asdict(load_config(p)),asdict(c))

    def test_old_configuration_defaults(self):
        cfg=Config.from_dict({'schema':1,'bars':[asdict(Bar(name='Existing'))]})
        self.assertEqual((cfg.ui_theme,cfg.ui_accent,cfg.ui_opacity,cfg.ui_blur),('graphite','',100,False))
        self.assertEqual(cfg.bars[0].name,'Existing')

class PreferenceControllerTests(TestCase):
    def make_app(self,success=True):
        return NS(config=Config(bars=[Bar(name='original')]),persist=Mock(return_value=success),refresh_appearance=Mock())

    def test_success_only_after_persistence(self):
        app=self.make_app();bar=app.config.bars[0]
        self.assertTrue(App.apply_ui_preferences(app,'crimson','#ff0000',87,True))
        self.assertEqual((app.config.ui_theme,app.config.ui_accent,app.config.ui_opacity,app.config.ui_blur),('crimson','#ff0000',87,True))
        self.assertIs(app.config.bars[0],bar)
        app.persist.assert_called_once();app.refresh_appearance.assert_called_once()

    def test_failure_does_not_change_runtime_or_saved_values(self):
        app=self.make_app(False)
        self.assertFalse(App.apply_ui_preferences(app,'ocean','#ff0000',80,True))
        self.assertEqual((app.config.ui_theme,app.config.ui_accent,app.config.ui_opacity,app.config.ui_blur),('graphite','',100,False))
        app.refresh_appearance.assert_not_called()

    def test_noop_does_not_write(self):
        app=self.make_app()
        self.assertTrue(App.apply_ui_preferences(app,'graphite','',100,False))
        app.persist.assert_not_called();app.refresh_appearance.assert_not_called()

    def test_whole_window_alpha_is_opt_in_and_restored(self):
        style=UIStyle.__new__(UIStyle);style.palette=palette()
        win=NS(winfo_exists=lambda:1,winfo_ismapped=lambda:1,configure=Mock(),attributes=Mock())
        with patch.object(native,'IS_WINDOWS',False):
            style.preferences=('graphite','',100,False);style.apply_window(win)
            win.attributes.assert_not_called()
            style.preferences=('graphite','',80,False);style.apply_window(win)
            win.attributes.assert_called_once_with('-alpha',.8)
            style.apply_window(win);self.assertEqual(win.attributes.call_count,1)
            style.preferences=('graphite','',100,False);style.apply_window(win)
            self.assertEqual(win.attributes.call_args.args,('-alpha',1.))
        # Unmapped window does not enable alpha or create a native HWND.
        win.winfo_ismapped=lambda:0;win.attributes.reset_mock()
        style.preferences=('graphite','',75,True)
        with patch.object(native,'hwnd') as hwnd:style.apply_window(win)
        win.attributes.assert_not_called();hwnd.assert_not_called()

    def test_dark_caption_supported_and_legacy_fallback(self):
        call=Mock(side_effect=[-1,0])
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'DwmSetWindowAttribute',call,create=True):
            self.assertTrue(native.request_dark_caption(123))
            self.assertEqual([x.args[1] for x in call.call_args_list],[20,19])
        with patch.object(native,'IS_WINDOWS',False):self.assertFalse(native.request_dark_caption(123))

class TkAppearanceTests(TestCase):
    def setUp(self):
        import tkinter as tk
        try:self.root=tk.Tk()
        except tk.TclError:self.skipTest('No test display')
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_themes_reuse_images_and_keep_controls_functional(self):
        import tkinter as tk
        from tkinter import ttk
        style=UIStyle(self.root);cfg=Config()
        style.apply(cfg)
        # Standard clam is an intentional safe fallback if image elements
        # are unavailable; switching must still preserve the controls.
        clicked=[];btn=ttk.Button(self.root,command=lambda:clicked.append(1),style='Accent.TButton')
        checked=tk.BooleanVar(value=False);check=ttk.Checkbutton(self.root,variable=checked)
        tabs=ttk.Notebook(self.root);a=ttk.Frame(tabs);b=ttk.Frame(tabs);tabs.add(a,text='A');tabs.add(b,text='B');tabs.select(b)
        for w in (btn,check,tabs):w.pack()
        self.root.update_idletasks()
        handles=set(self.root.tk.call('image','names'))
        ids={k:str(v) for k,v in style.images.items()}
        for name in list(THEMES)*3:
            cfg.ui_theme=name;style.apply(cfg);self.root.update_idletasks()
        self.assertEqual(set(self.root.tk.call('image','names')),handles)
        self.assertEqual({k:str(v) for k,v in style.images.items()},ids)
        if style.rounded:self.assertEqual(len(style.images),SPRITE_COUNT)
        btn.invoke();check.invoke();self.assertEqual(clicked,[1]);self.assertTrue(checked.get())
        self.assertEqual(tabs.select(),str(b))

    def test_decorated_window_registration_is_bounded(self):
        import tkinter as tk
        style=UIStyle(self.root);style.apply(Config())
        for _ in range(5):
            win=tk.Toplevel(self.root);win.withdraw();style.register(win);self.assertEqual(len(style.windows),2)
            win.destroy();self.root.update_idletasks();self.assertEqual(len(style.windows),1)
