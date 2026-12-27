"""Geometry, actual controller methods with Tk fakes, responsive renderer."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch

from glasbar.desktop import (Rect,ResizeSession,resize_widget_rect,resize_hit,resize_grip,
                            fit_widget_size,settings_window_bounds,AutoHideState)
from glasbar.model import (Bar,Config,new_widget,load_config,save_config,WIDGET_TYPES,
                          WIDGET_MIN_WIDTH,WIDGET_MAX_WIDTH,WIDGET_MIN_HEIGHT,WIDGET_MAX_HEIGHT,
                          shape_radius)
from glasbar.monitor import demo_reading
from glasbar import renderer
from glasbar.widget_render import widget_scale
from glasbar.ui import Panel,Settings,App

WORK=(0,0,1920,1040)

class ResizeGeometryTests(unittest.TestCase):
    def test_southeast_and_minmax(self):
        r=Rect(200,100,360,200)
        self.assertEqual(resize_widget_rect(r,'se',120,90,WORK),Rect(200,100,480,290))
        self.assertEqual(resize_widget_rect(r,'se',-2000,-2000,WORK),Rect(200,100,WIDGET_MIN_WIDTH,WIDGET_MIN_HEIGHT))
        self.assertEqual(resize_widget_rect(r,'se',2000,2000,WORK),Rect(200,100,WIDGET_MAX_WIDTH,WIDGET_MAX_HEIGHT))
    def test_northwest_opposite_anchor(self):
        r=Rect(300,300,360,200)
        self.assertEqual(resize_widget_rect(r,'nw',-50,-70,WORK),Rect(250,230,410,270))
        q=resize_widget_rect(r,'nw',1000,1000,WORK)
        self.assertEqual((q.right,q.bottom),(r.right,r.bottom))
        self.assertEqual((q.w,q.h),(WIDGET_MIN_WIDTH,WIDGET_MIN_HEIGHT))
    def test_single_axis(self):
        r=Rect(300,300,400,250)
        q=resize_widget_rect(r,'w',-50,999,WORK)
        self.assertEqual(q,Rect(250,300,450,250))
        q=resize_widget_rect(r,'s',999,80,WORK)
        self.assertEqual(q,Rect(300,300,400,330))
    def test_dock_anchors(self):
        r=Rect(1560,100,360,200)
        self.assertEqual(resize_widget_rect(r,'sw',-80,80,WORK,'right'),Rect(1480,100,440,280))
        self.assertEqual(resize_widget_rect(r,'e',100,0,WORK,'right'),r)
        r=Rect(200,840,360,200)
        self.assertEqual(resize_widget_rect(r,'ne',100,-80,WORK,'bottom'),Rect(200,760,460,280))
        self.assertEqual(resize_widget_rect(Rect(0,200,360,200),'se',100,80,WORK,'left'),Rect(0,200,460,280))
        self.assertEqual(resize_widget_rect(Rect(200,0,360,200),'se',100,80,WORK,'top'),Rect(200,0,460,280))
    def test_negative_monitor_and_work_limit(self):
        work=(-1280,0,0,680)
        r=Rect(-500,420,360,200)
        q=resize_widget_rect(r,'se',500,500,work)
        self.assertEqual((q.right,q.bottom),(0,680))
        q=resize_widget_rect(r,'nw',-2000,-2000,work)
        self.assertEqual(q.x,max(work[0],r.right-WIDGET_MAX_WIDTH))
        self.assertEqual(q.y,max(work[1],r.bottom-WIDGET_MAX_HEIGHT))
    def test_grip_is_inside_hit_region_for_all_docks(self):
        for dock,direction in [('none','se'),('left','se'),('top','se'),('right','sw'),('bottom','ne')]:
            for radius in (0,15,60):
                g,d=resize_grip(360,190,radius,dock)
                self.assertEqual(d,direction)
                self.assertEqual(resize_hit(g.x+g.w//2,g.y+g.h//2,360,190,radius,dock),d)
    def test_hits_edges_and_excludes_shadow(self):
        self.assertEqual(resize_hit(0,100,360,200,15),'w')
        self.assertEqual(resize_hit(359,100,360,200,15),'e')
        self.assertEqual(resize_hit(150,0,360,200,15),'n')
        self.assertEqual(resize_hit(150,199,360,200,15),'s')
        self.assertEqual(resize_hit(0,0,360,200,15),'nw')
        self.assertEqual(resize_hit(-1,40,360,200,15),'')
        self.assertEqual(resize_hit(360,40,360,200,15),'')
        self.assertEqual(resize_hit(90,90,360,200,15),'')
        self.assertEqual(resize_hit(359,100,360,200,15,'right'),'')
        self.assertEqual(resize_hit(359,199,360,200,15,'right'),'s')
    def test_session_no_incremental_drift(self):
        r=Rect(100,100,360,200)
        s=ResizeSession(r,'se',400,280,WORK)
        self.assertEqual(s.target(500,350),Rect(100,100,460,270))
        self.assertEqual(s.target(400,280),r)
        self.assertEqual(s.target(500,350),Rect(100,100,460,270))
    def test_screen_fit_and_window_preferences(self):
        self.assertEqual(fit_widget_size(960,600,(0,0,800,550)),(800,550))
        r,minimum=settings_window_bounds((0,0,1920,1040))
        self.assertEqual((r.w,r.h),(1120,820));self.assertEqual(minimum,(900,600))
        r,minimum=settings_window_bounds((0,0,1366,728),1600,1000)
        self.assertLessEqual(r.right,1366);self.assertLessEqual(r.bottom+32,728)
        r,minimum=settings_window_bounds((-1280,0,0,688),1000,620)
        self.assertEqual((r.w,r.h),(1000,620));self.assertLess(r.x,0)
        r,minimum=settings_window_bounds((0,0,800,480))
        self.assertEqual((r.w,r.h),minimum)
        self.assertLessEqual(r.bottom+32,480)
    def test_config_preservation_and_size_preferences(self):
        b=new_widget('network');b.widget_width=940;b.widget_height=580;b.widget_network='Ethernet';b.dock_edge='right'
        cfg=Config(bars=[b],settings_width=1250,settings_height=840)
        with TemporaryDirectory() as td:
            p=Path(td)/'config.json';save_config(p,cfg);self.assertEqual(load_config(p),cfg)
        old=Config.from_dict({'schema':1,'bars':[{'widget_type':'ram','widget_width':342,'widget_height':177,'background':'#112233'}]})
        self.assertEqual((old.settings_width,old.settings_height),(1120,820))
        self.assertEqual((old.bars[0].widget_width,old.bars[0].widget_height,old.bars[0].background),(342,177,'#112233'))

class ResizeControllerTests(unittest.TestCase):
    def panel(self):
        p=Panel.__new__(Panel)
        p.bar=new_widget('ram');p.bar.x=200;p.bar.y=100;p._draft=None
        p.logical_w,p.logical_h=p.bar.widget_width,p.bar.widget_height
        p.left=20;p.top=20;p.press=None;p.resize_session=None;p.resize_outline=None;p.resize_failed=False
        p.canvas=Mock();p.canvas.grab_current.return_value=p.canvas;p.win=Mock()
        p.app=NS(root=Mock(),settings={},refresh_list=Mock(),persist=Mock())
        p.auto_state=AutoHideState();p.refresh=Mock();p.preview=Mock()
        return p
    def test_handle_hit_and_lock(self):
        p=self.panel()
        g,d=resize_grip(p.logical_w,p.logical_h,shape_radius(p.bar,p.logical_w,p.logical_h))
        self.assertEqual(p.widget_resize_direction(p.left+g.x+3,p.top+g.y+3),d)
        self.assertEqual(p.widget_resize_direction(1,1),'')
        p.bar.locked=True
        self.assertEqual(p.widget_resize_direction(p.left+g.x+3,p.top+g.y+3),'')
    def test_drag_preview_only_then_commit_once(self):
        p=self.panel();start=NS(x_root=555,y_root=270);end=NS(x_root=655,y_root=320)
        with patch('glasbar.ui.native.work_area',return_value=WORK),patch('glasbar.ui.ResizeOutline') as outline:
            p.begin_resize(start,'se');p.move_resize(end)
            self.assertEqual((p.bar.widget_width,p.bar.widget_height),(360,174))
            p.app.persist.assert_not_called();p.refresh.assert_not_called()
            outline.return_value.show.assert_called_once_with(Rect(200,100,460,224))
            p.finish_resize(end)
            self.assertEqual((p.bar.widget_width,p.bar.widget_height),(460,224))
            p.app.persist.assert_called_once();p.refresh.assert_called_once()
            outline.return_value.close.assert_called_once()
            self.assertIsNone(p.resize_session);self.assertIsNone(p.resize_outline)
    def test_cancel_does_not_change_config(self):
        p=self.panel()
        with patch('glasbar.ui.native.work_area',return_value=WORK),patch('glasbar.ui.ResizeOutline') as outline:
            p.begin_resize(NS(x_root=555,y_root=270),'se');p.move_resize(NS(x_root=700,y_root=400))
            p.cancel_resize()
            self.assertEqual((p.bar.widget_width,p.bar.widget_height),(360,174))
            p.app.persist.assert_not_called();p.refresh.assert_not_called()
            outline.return_value.close.assert_called_once();p.canvas.grab_release.assert_called_once()
    def test_noop_resize_not_saved(self):
        p=self.panel();start=NS(x_root=555,y_root=270)
        with patch('glasbar.ui.native.work_area',return_value=WORK):
            p.begin_resize(start,'se');p.finish_resize(start)
        p.app.persist.assert_not_called();p.refresh.assert_not_called()
    def test_resize_with_settings_keeps_pending_appearance(self):
        p=self.panel();original=p.bar.opacity
        settings=Mock();settings.live.get.return_value=True
        def draft():
            b=copy.copy(p.bar);b.opacity=20;return b
        settings.draft.side_effect=draft;p.app.settings[p.bar.id]=settings
        with patch('glasbar.ui.native.work_area',return_value=WORK):
            p.begin_resize(NS(x_root=555,y_root=270),'se')
            p.finish_resize(NS(x_root=655,y_root=320))
        self.assertEqual(p.bar.opacity,original)
        settings.sync_widget_size.assert_called_once_with(460,224)
        p.preview.assert_called_once();self.assertEqual(p.preview.call_args.args[0].opacity,20)
        p.app.persist.assert_called_once()
    def test_numeric_dimension_entry_clamp_and_sync(self):
        import tkinter as tk
        master=tk.Tcl()
        w=tk.IntVar(master=master,value=360);h=tk.IntVar(master=master,value=174)
        wt=tk.StringVar(master=master,value='9999');ht=tk.StringVar(master=master,value='100')
        settings=NS(fields={'widget_width':w,'widget_height':h},dimension_entries={
            'widget_width':(wt,260,960),'widget_height':(ht,150,600)})
        Settings.commit_dimension(settings,'widget_width')
        Settings.commit_dimension(settings,'widget_height')
        self.assertEqual((w.get(),h.get(),wt.get(),ht.get()),(960,150,'960','150'))
        Settings.sync_widget_size(settings,410,220)
        self.assertEqual((w.get(),h.get(),wt.get(),ht.get()),(410,220,'410','220'))
    def test_remember_settings_size_once(self):
        app=NS(config=Config(),persist=Mock())
        App.remember_settings_size(app,1200,850);App.remember_settings_size(app,1200,850)
        self.assertEqual((app.config.settings_width,app.config.settings_height),(1200,850))
        app.persist.assert_called_once()

class ResizeVisualTests(unittest.TestCase):
    def test_scaled_text_and_all_widget_extremes(self):
        self.assertLess(widget_scale(260,150),1);self.assertEqual(widget_scale(360,184),1)
        self.assertGreater(widget_scale(960,600),1)
        for kind in WIDGET_TYPES:
            for w,h in ((260,150),(960,600)):
                with self.subTest(kind=kind,w=w,h=h):
                    b=new_widget(kind);b.widget_width=w;b.widget_height=h;b.shadow_enabled=False;b.opacity=0
                    b.border_opacity=0;b.radius=60;b.padding=36
                    im=renderer.render_panel(b,reading=demo_reading(kind))
                    self.assertEqual(im.size,(w,h));self.assertEqual(im.getpixel((0,0))[3],0)
                    self.assertGreater(im.getchannel('A').getextrema()[1],200)
    def test_grip_clickable_even_when_invisible_background_and_lock(self):
        b=new_widget('gpu');b.opacity=0;b.border_opacity=0;b.shadow_enabled=False;b.radius=60
        for edge in ('none','right','bottom'):
            b.dock_edge=edge;b.locked=False
            g,_=resize_grip(b.widget_width,b.widget_height,shape_radius(b,b.widget_width,b.widget_height),edge)
            im=renderer.render_panel(b)
            self.assertGreater(im.getpixel((g.x+g.w//2,g.y+g.h//2))[3],0)
            b.locked=True;locked=renderer.render_panel(b)
            self.assertEqual(locked.getpixel((g.x+g.w//2,g.y+g.h//2))[3],0)
    def test_mask_cache_byte_budget(self):
        renderer.clear_mask_cache()
        first=renderer.round_mask(780,510,20)
        self.assertIs(renderer.round_mask(780,510,20),first)
        for n in range(1,15):renderer.round_mask(780+n,510,20)
        count,nbytes=renderer.mask_cache_info()
        self.assertLessEqual(nbytes,renderer.MASK_CACHE_LIMIT)
        self.assertLess(count,15)
        self.assertIsNot(renderer.round_mask(780,510,20),first)
        renderer.clear_mask_cache()

if __name__=='__main__':unittest.main()
