"""Appearance-only profile lifecycle, scoped application, renderer and GUI glue."""
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import tkinter as tk
from glasbar import profiles, renderer
from glasbar.model import Bar, Config, Shortcut, new_widget, WIDGET_TYPES, panel_layout, save_config, load_config
from glasbar.monitor import demo_reading
from glasbar.ui import App, Settings

class ProfileTests(TestCase):
    def test_builtin_collection_independent_and_valid(self):
        themes=profiles.builtin_profiles()
        self.assertEqual(len(themes),8)
        self.assertEqual(len({p['id'] for p in themes}),8)
        for theme in themes:
            self.assertEqual(set(theme['style']),set(profiles.STYLE_FIELDS))
            self.assertEqual(profiles.clean_style(theme['style']),theme['style'])
            self.assertTrue(theme['id'].startswith('builtin:'))
        themes[0]['style']['opacity']=1
        self.assertNotEqual(profiles.builtin_profiles()[0]['style']['opacity'],1)
    def test_style_profile_has_no_launch_or_device_data(self):
        b=new_widget('audio');b.x=123;b.y=-500;b.audio_style='dots';b.audio_gain=160
        b.topmost=False;b.visible=False;b.widget_width=777;b.widget_height=321;b.native_blur=True
        b.shortcuts=[Shortcut(name='Test',target='C:/private.exe',arguments='arg')]
        p=profiles.make_profile(' My profile ',b)
        self.assertEqual(p['name'],'My profile')
        d=json.dumps(p)
        for bad in ('shortcuts','private.exe','audio_style','audio_gain','widget_width','widget_height','topmost','visible','native_blur'):
            self.assertNotIn(bad,d)
    def test_apply_every_type_without_touching_data_or_layout(self):
        p=profiles.builtin_profiles()[2]
        for kind in ('none',)+WIDGET_TYPES:
            b=Bar() if kind=='none' else new_widget(kind)
            b.widget_width=800;b.widget_height=360;b.x=-400;b.y=200;b.audio_style='dots';b.clock_style='analog'
            b.widget_disk='D:';b.widget_network='Ethernet';b.topmost=False;b.visible=False;b.locked=True;b.auto_hide=True
            b.shortcuts=[Shortcut(name='Test',target='C:/private.exe')]
            old=asdict(b);out=profiles.styled_bar(b,p)
            changed={k for k in old if old[k]!=asdict(out)[k]}
            self.assertTrue(changed)
            self.assertTrue(changed<=set(profiles.STYLE_FIELDS))
            self.assertEqual(asdict(b),old)
    def test_scopes_preserve_unselected_fields(self):
        b=Bar();p=profiles.builtin_profiles()[-1]
        for scope,keys in profiles.SCOPES.items():
            result=profiles.styled_bar(b,p,scope)
            changed={k for k in asdict(b) if getattr(b,k)!=getattr(result,k)}
            self.assertTrue(changed<=set(keys))
        self.assertEqual(profiles.styled_bar(b,p,'palette').opacity,b.opacity)
        self.assertEqual(profiles.styled_bar(b,p,'effects').background,b.background)
        self.assertEqual(profiles.styled_bar(b,p,'shape').background,b.background)
    def test_widget_pill_normalized_and_hotbar_specific_fields_skipped(self):
        b=Bar(shape='pill',label_font_size=14,label_custom_color=True)
        p=profiles.make_profile('Pill',b)
        widget=new_widget('ram')
        patch=profiles.style_patch(widget,p)
        self.assertEqual(patch['shape'],'rounded')
        self.assertNotIn('label_font_size',patch)
        self.assertNotIn('hover',patch)
        self.assertNotIn('widget_accent',profiles.style_patch(Bar(),p))
    def test_malformed_style_clamped_and_whitelisted(self):
        s=profiles.clean_style({'opacity':1000,'radius':-90,'label_font_size':44,'background':'javascript:bad','topmost':True,
                                'target':'bad','shape':'notreal','gradient_angle':900})
        self.assertEqual(s['opacity'],100);self.assertEqual(s['radius'],0)
        self.assertEqual(s['label_font_size'],14);self.assertEqual(s['background'],Bar().background)
        self.assertEqual(s['gradient_angle'],359);self.assertNotIn('target',s);self.assertNotIn('topmost',s)
    def test_config_legacy_and_full_roundtrip(self):
        old={'schema':1,'bars':[{'name':'Legacy','topmost':False,'widget_width':500,'background':'#abcdef'}]}
        cfg=Config.from_dict(old);self.assertEqual(cfg.profiles,[]);self.assertEqual(cfg.default_profile_id,'')
        self.assertFalse(cfg.bars[0].topmost);self.assertEqual(cfg.bars[0].widget_width,500)
        self.assertFalse(cfg.bars[0].label_custom_color);self.assertEqual(cfg.bars[0].label_font_size,8)
        p=profiles.make_profile('Custom',Bar());cfg.profiles=[p];cfg.default_profile_id=p['id']
        with TemporaryDirectory() as td:
            path=Path(td)/'config.json';save_config(path,cfg)
            self.assertEqual(asdict(load_config(path)),asdict(cfg))
        cfg.default_profile_id='builtin:arctic';self.assertEqual(Config.from_dict(asdict(cfg)).default_profile_id,'builtin:arctic')
        cfg.default_profile_id='missing';self.assertEqual(Config.from_dict(asdict(cfg)).default_profile_id,'')
    def test_profile_import_renames_collisions_and_never_replaces(self):
        p=profiles.make_profile('My Glass',Bar(background='#123456'))
        with TemporaryDirectory() as td:
            path=Path(td)/'profile.json';profiles.export_profiles(path,[p])
            rows,added=profiles.import_profiles(path,[p])
            self.assertEqual(len(rows),2);self.assertEqual(rows[0],p)
            self.assertEqual(added[0]['style'],p['style'])
            self.assertNotEqual(added[0]['id'],p['id']);self.assertEqual(added[0]['name'],'My Glass (2)')
            self.assertEqual(json.loads(path.read_text())['format'],profiles.PROFILE_FORMAT)
    def test_import_wrong_format_invalid_rows_and_size_rejected(self):
        p=profiles.make_profile('Original',Bar())
        with TemporaryDirectory() as td:
            path=Path(td)/'profile.json'
            path.write_text(json.dumps({'schema':1,'bars':[]}))
            with self.assertRaises(ValueError):profiles.import_profiles(path,[p])
            path.write_text(json.dumps({'format':profiles.PROFILE_FORMAT,'version':1,'profiles':[p,{'name':'bad','style':{'target':'bad'}}]}))
            with self.assertRaises(ValueError):profiles.import_profiles(path,[p])
            path.write_bytes(b' '* (profiles.MAX_PROFILE_BYTES+1))
            with self.assertRaises(ValueError):profiles.import_profiles(path,[p])
    def test_normalize_reserved_ids_duplicates_and_name_controls(self):
        p=profiles.make_profile('Name',Bar())
        rows=profiles.normalize_profiles([p,p,{'id':'builtin:mint','name':' A\x00 B ','style':{'opacity':5}},None])
        self.assertEqual(len(rows),3);self.assertEqual(len({r['id'] for r in rows}),3)
        self.assertEqual(rows[1]['name'],'Name (2)');self.assertEqual(rows[2]['name'],'A B')
        self.assertFalse(rows[2]['id'].startswith('builtin:'))
    def test_limit_no_overwrite(self):
        p=profiles.make_profile('X',Bar());rows=[dict(p,id=f'{i:032x}',name=f'P{i}') for i in range(profiles.MAX_PROFILES)]
        with self.assertRaises(ValueError):profiles.add_profile(rows,p)
        self.assertEqual(len(rows),profiles.MAX_PROFILES)
    def test_all_presets_render_all_widgets_and_bar(self):
        for theme in profiles.builtin_profiles():
            for kind in ('none',)+WIDGET_TYPES:
                b=Bar(shortcuts=[Shortcut(name='App',target='nonexistent.exe')],labels=True) if kind=='none' else new_widget(kind)
                b=profiles.styled_bar(b,theme)
                reading=demo_reading(kind) if b.is_widget else None
                im=renderer.render_panel(b,reading=reading)
                self.assertGreater(im.getchannel('A').getextrema()[1],190)
            # Tiny profile swatches must work even with gradients, border and clear glass.
            sw=renderer.background_layer(b,38,17);self.assertEqual(sw.size,(38,17))
    def test_custom_hotbar_label_color_and_font_size(self):
        b=Bar(labels=True,shortcuts=[Shortcut(name='TEST',target='unknown.exe')],shadow_enabled=False)
        old=panel_layout(b);im1=renderer.render_panel(b)
        b.label_font_size=14;b.label_custom_color=True;b.label_color='#ff1744'
        new=panel_layout(b);im2=renderer.render_panel(b)
        self.assertGreater(new[1],old[1]);self.assertEqual(new[0],old[0])
        self.assertNotEqual(im1.size,im2.size)
        reds=[p for p in getattr(im2,'get_flattened_data',im2.getdata)() if p[0]>210 and p[1]<70 and p[2]<110 and p[3]>160]
        self.assertTrue(reds)

class ProfileControllerTests(TestCase):
    def app(self):
        bars=[Bar(),new_widget('clock')]
        return NS(config=Config(bars=bars),persist=Mock(return_value=True),root=Mock(),
                  panels={b.id:Mock() for b in bars},settings={b.id:Mock() for b in bars},refresh_list=Mock())
    def test_global_apply_is_single_persist_and_scope_only(self):
        a=self.app();p=profiles.builtin_profiles()[-1];old=[asdict(b) for b in a.config.bars]
        self.assertTrue(App.apply_profile_all(a,p,'effects'))
        a.persist.assert_called_once();a.refresh_list.assert_called_once()
        for b,previous in zip(a.config.bars,old):
            self.assertEqual(b.opacity,0)
            self.assertTrue({k for k in previous if previous[k]!=getattr(b,k)}<=set(profiles.EFFECT_FIELDS))
            a.panels[b.id].refresh.assert_called_once();a.settings[b.id].stage_style.assert_called_once()
    def test_global_apply_rolls_back_on_failed_save(self):
        a=self.app();old=asdict(a.config);a.persist.return_value=False
        with patch('glasbar.ui.messagebox.showerror'):
            self.assertFalse(App.apply_profile_all(a,profiles.builtin_profiles()[2],'all'))
        self.assertEqual(asdict(a.config),old)
        for panel in a.panels.values():panel.refresh.assert_not_called()
    def test_replace_profiles_clears_deleted_default_not_panel_style(self):
        a=self.app();p=profiles.make_profile('Custom',Bar())
        a.config.profiles=[p];a.config.default_profile_id=p['id']
        before=[asdict(b) for b in a.config.bars]
        self.assertTrue(App.replace_profiles(a,[]))
        self.assertEqual(a.config.default_profile_id,'');self.assertEqual(a.config.profiles,[])
        self.assertEqual([asdict(b) for b in a.config.bars],before)
    def test_replace_profiles_rolls_back_default_and_collection(self):
        a=self.app();p=profiles.make_profile('Keep',Bar())
        a.config.profiles=[p];a.config.default_profile_id=p['id'];a.persist.return_value=False
        with patch('glasbar.ui.messagebox.showerror'):
            self.assertFalse(App.replace_profiles(a,[]))
        self.assertEqual(a.config.profiles,[p]);self.assertEqual(a.config.default_profile_id,p['id'])
    def test_default_style_applies_only_to_new_panel(self):
        a=self.app();old=[asdict(b) for b in a.config.bars]
        self.assertTrue(App.set_default_profile(a,'builtin:clear'))
        self.assertEqual(a.config.default_profile_id,'builtin:clear');self.assertEqual([asdict(b) for b in a.config.bars],old)
        fresh=new_widget('cpu');width=fresh.widget_width;oldmode=fresh.topmost
        self.assertIs(App.apply_default_profile(a,fresh),fresh)
        self.assertEqual(fresh.opacity,0);self.assertEqual(fresh.widget_width,width);self.assertEqual(fresh.topmost,oldmode)
        self.assertTrue(App.set_default_profile(a,''));self.assertNotEqual(App.apply_default_profile(a,Bar()).opacity,0)
    def test_staged_profile_does_not_commit_or_trigger_gradient_callbacks(self):
        root=tk.Tcl()
        b=Bar();fields={'background_mode':tk.StringVar(master=root,value='Градиент'),
                        'gradient_angle':tk.IntVar(master=root,value=45),
                        'gradient_direction':tk.StringVar(master=root,value='По диагонали'),
                        'name':tk.StringVar(master=root,value='Pending name')}
        s=NS(bar=b,fields=fields,choices={'background_mode':{'Градиент':'gradient','Сплошной':'solid'},
                                         'gradient_direction':{'По диагонали':'diagonal','Угол':'custom'}},
             schedule_preview=Mock(),_profile_staging=False)
        def on_angle(*_):
            if not s._profile_staging:fields['background_mode'].set('Градиент')
        fields['gradient_angle'].trace_add('write',on_angle)
        Settings.stage_style(s,{'background_mode':'solid','gradient_angle':75,'gradient_direction':'diagonal'})
        self.assertEqual(fields['background_mode'].get(),'Сплошной')
        self.assertEqual(fields['name'].get(),'Pending name');self.assertEqual(b.background_mode,'gradient')
        self.assertEqual(fields['gradient_angle'].get(),75);self.assertFalse(s._profile_staging)
        s.schedule_preview.assert_called_once()
