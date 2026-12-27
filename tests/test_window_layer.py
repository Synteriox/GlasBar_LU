"""Portable tests of desktop Z-order policy; no fabricated Windows execution."""
from contextlib import ExitStack
from dataclasses import asdict
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from glasbar import native
from glasbar.desktop import AutoHideState, Rect
from glasbar.model import Bar, Config, WIDGET_TYPES, new_widget
from glasbar.ui import App, Panel, Settings


class FakeZOrder:
    """Front-to-back desktop model with separate topmost/non-topmost bands."""
    def __init__(self, windows, topmost=()):
        self.windows=list(windows);self.topmost=set(topmost);self.moves=[]
    def previous(self,h):
        i=self.windows.index(h);return self.windows[i-1] if i else None
    def next(self,h):
        i=self.windows.index(h);return self.windows[i+1] if i+1<len(self.windows) else None
    def is_topmost(self,h):return h in self.topmost
    def move(self,h,target):
        self.moves.append((h,target));old=self.windows.index(h);was_topmost=h in self.topmost;self.windows.remove(h)
        if target==native.HWND_BOTTOM:
            self.topmost.discard(h);self.windows.append(h)
        elif target==native.HWND_NOTOPMOST:
            # Microsoft documents NOTOPMOST as a demotion, not a way to
            # raise a window that already belongs to the normal band.
            self.topmost.discard(h)
            i=next((i for i,w in enumerate(self.windows) if w not in self.topmost),len(self.windows)) if was_topmost else old
            self.windows.insert(i,h)
        elif target==native.HWND_TOP:
            i=0 if h in self.topmost else next((i for i,w in enumerate(self.windows) if w not in self.topmost),len(self.windows))
            self.windows.insert(i,h)
        elif target==native.HWND_TOPMOST:
            self.topmost.add(h);self.windows.insert(0,h)
        else:
            if target in self.topmost:self.topmost.add(h)
            self.windows.insert(self.windows.index(target)+1,h)
        return True
    def sync(self,group,host):
        return native.order_desktop_group(group,host,self.previous,self.next,self.is_topmost,self.move)


class WindowLayerTests(TestCase):
    def test_group_behind_programs_above_wallpaper(self):
        z=FakeZOrder([90,11,30,12,31,40,41],[90])
        self.assertTrue(z.sync([11,12],40))
        self.assertEqual(z.windows,[90,30,31,11,12,40,41])
        self.assertEqual(z.topmost,{90})
        self.assertTrue(all(h in (11,12) for h,t in z.moves))
        z.moves.clear();z.sync([11,12],40);self.assertEqual(z.moves,[])
    def test_topmost_panel_can_switch_to_desktop(self):
        z=FakeZOrder([11,90,30,40],[11,90])
        self.assertTrue(z.sync([11],40))
        self.assertEqual(z.windows,[90,30,11,40]);self.assertEqual(z.topmost,{90})
    def test_show_desktop_and_return_to_application(self):
        z=FakeZOrder([90,40,30,11,12],[90])
        z.sync([11,12],40)
        self.assertEqual(z.windows,[90,11,12,40,30]);self.assertEqual(z.topmost,{90})
        self.assertEqual(z.moves[0],(11,native.HWND_TOP))
        # The shell puts wallpaper back below the application when returning.
        z.windows.remove(40);z.windows.append(40)
        z.sync([11,12],40)
        self.assertEqual(z.windows,[90,30,11,12,40])
        self.assertEqual(z.topmost,{90})
    def test_repair_after_click_or_shell_reordering(self):
        z=FakeZOrder([90,11,30,12,31,40],[90])
        z.sync([11,12],40);self.assertEqual(z.windows,[90,30,31,11,12,40])
        # New app appears below one panel: next check repairs the group.
        z.windows.insert(z.windows.index(40),32)
        z.sync([11,12],40);self.assertEqual(z.windows,[90,30,31,32,11,12,40])
    def test_no_shell_bottom_fallback_is_stable(self):
        z=FakeZOrder([11,90,30,12,41],[11,90])
        z.sync([11,12],None);self.assertEqual(z.windows,[90,30,41,11,12])
        self.assertEqual(z.topmost,{90})
        z.moves.clear();z.sync([11,12],None);self.assertEqual(z.moves,[])
        # Reacquire a newly-created desktop host without persisting an HWND.
        z.windows.append(42);z.sync([11,12],42);self.assertEqual(z.windows,[90,30,41,11,12,42])
    def test_empty_group_no_op_duplicate_handles(self):
        z=FakeZOrder([30,11,40])
        z.sync([],40);z.sync([11,11,None,40],40)
        self.assertEqual(z.moves,[])
    def test_failed_zorder_write_reported(self):
        z=FakeZOrder([11,30,40])
        self.assertFalse(native.order_desktop_group([11],40,z.previous,z.next,z.is_topmost,lambda *_:False))
    def test_zorder_flags_preserve_geometry_activation_and_owner(self):
        self.assertEqual(native.ZORDER_FLAGS & 0x0013,0x0013)
        self.assertEqual(native.ZORDER_FLAGS & 0x0200,0x0200)
        self.assertFalse(native.ZORDER_FLAGS & 0x0004)
    def test_shell_host_discovery_prefers_frontmost_wallpaper_layer(self):
        # A visible WorkerW above the icon host is precisely the case in
        # which the old implementation placed all panels behind wallpaper.
        order=[30,20,21,10]
        classes={30:'CabinetWClass',20:'WorkerW',21:'WorkerW',10:'Progman'}
        bindings={'IS_WINDOWS':True,'GetShellWindow':lambda:10,
                  '_window_pid':lambda h:42,'_process_name':lambda pid:'unknown.exe','GetTopWindow':lambda _:order[0],
                  'GetWindow':lambda h,d:order[order.index(h)+1] if order.index(h)+1<len(order) else None,
                  '_window_class':lambda h:classes[h], 'IsWindowVisible':lambda h:True,
                  '_cloaked':lambda h:False,
                  'FindWindowEx':lambda h,*_:50 if h==21 else None,
                  '_monitor_geometry':lambda h:((0,0,1920,1080),(0,0,1920,1080))}
        with ExitStack() as stack:
            for k,v in bindings.items():stack.enter_context(patch.object(native,k,v,create=True))
            self.assertEqual(native.desktop_host(),20)
            # Hidden/cloaked wallpaper must not be used as an anchor.
            with patch.object(native,'_cloaked',side_effect=lambda h:h==20):
                self.assertEqual(native.desktop_host(),21)
            with patch.object(native,'_window_pid',side_effect=lambda h:53 if h==20 else 42):
                self.assertEqual(native.desktop_host(),21)
    def test_desktop_window_owner_is_removed_without_touching_explorer(self):
        with patch.object(native,'GetWindow',return_value=99,create=True),patch.object(native,'GetWLP',return_value=0,create=True),patch.object(native,'SetWLP',create=True) as wr:
            result=native._independent_surface(11,0x80000|native.WS_EX_APPWINDOW)
            wr.assert_called_once_with(11,-8,0)
            self.assertEqual(result,0x80000|native.WS_EX_NOACTIVATE|native.WS_EX_TOOLWINDOW)
    def test_prepare_preserves_layered_and_tool_styles(self):
        w=Mock();style=0x80000|0x80|native.WS_EX_TOPMOST
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'hwnd',return_value=11),patch.object(native,'GetWLP',return_value=style,create=True),patch.object(native,'SetWLP',create=True) as wr,patch.object(native,'GetWindow',return_value=None,create=True),patch.object(native,'_zmove') as move:
            native.prepare_window_layer(w,False)
            w.attributes.assert_called_once_with('-topmost',False)
            wr.assert_called_once_with(11,-20,style|native.WS_EX_NOACTIVATE)
            move.assert_called_once_with(11,native.HWND_NOTOPMOST)
    def test_switch_back_to_topmost_restores_activation_policy(self):
        w=Mock();style=0x80000|0x80|native.WS_EX_NOACTIVATE
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'hwnd',return_value=11),patch.object(native,'GetWLP',return_value=style,create=True),patch.object(native,'SetWLP',create=True) as wr,patch.object(native,'_zmove',return_value=True) as move:
            self.assertTrue(native.finish_window_layer(w,True))
            wr.assert_called_once_with(11,-20,style&~native.WS_EX_NOACTIVATE)
            move.assert_called_once_with(11,native.HWND_TOPMOST)
    def test_passive_topmost_auxiliary_remains_noactivate(self):
        w=Mock();style=0x80000|native.WS_EX_TOPMOST|native.WS_EX_NOACTIVATE
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'hwnd',return_value=11),patch.object(native,'GetWLP',return_value=style,create=True),patch.object(native,'SetWLP',create=True) as wr:
            self.assertTrue(native.finish_window_layer(w,True,passive=True));wr.assert_not_called()
    def test_sync_restores_registered_windows_even_with_other_foreground(self):
        visible={11:False,12:True};show=Mock(side_effect=lambda h,cmd:visible.__setitem__(h,True))
        bindings={'IS_WINDOWS':True,'desktop_host':Mock(return_value=40),'GetShellWindow':Mock(return_value=40),
                  'GetForegroundWindow':Mock(return_value=40),'hwnd':lambda w:w,'IsWindow':lambda h:True,
                  'IsWindowVisible':lambda h:visible[h],'IsIconic':lambda h:False,'ShowWindow':show,
                  'GetWLP':lambda h,i:native.WS_EX_NOACTIVATE|native.WS_EX_TOOLWINDOW,'GetWindow':Mock(return_value=None),
                  'order_desktop_group':Mock(return_value=True)}
        with ExitStack() as stack:
            for k,v in bindings.items():stack.enter_context(patch.object(native,k,v,create=True))
            self.assertTrue(native.sync_desktop_windows([11,12]))
            show.assert_called_once_with(11,4)
            self.assertEqual(bindings['order_desktop_group'].call_args.args[:2],([11,12],40))
            show.reset_mock();visible[11]=False
            bindings['GetForegroundWindow'].return_value=30
            native.sync_desktop_windows([11,12]);show.assert_called_once_with(11,4)
            self.assertEqual(bindings['order_desktop_group'].call_args.args[:2],([11,12],40))
    def test_legacy_config_modes_and_all_widgets_roundtrip(self):
        for kind in ('none',)+WIDGET_TYPES:
            for mode in (False,True):
                b=Bar(widget_type='none') if kind=='none' else new_widget(kind)
                b.topmost=mode;d=asdict(Config(bars=[b]))
                self.assertEqual(asdict(Config.from_dict(d)),d)
        self.assertFalse(Bar.from_dict({'topmost':False}).topmost)
        self.assertTrue(Bar.from_dict({'topmost':True}).topmost)
        self.assertTrue(Bar.from_dict({}).topmost)


class LayerControllerTests(TestCase):
    def panel(self,mode=False,visible=True,hidden=False):
        p=Panel.__new__(Panel);p.bar=Bar(topmost=mode,visible=visible)
        p.win=Mock();p.tip=None;p.resize_outline=None;p.reveal_win=None;p.reveal_bounds=None
        p.auto_state=AutoHideState();p.auto_state.hidden=hidden
        return p
    def test_only_visible_desktop_surfaces_join_layer(self):
        p=self.panel();self.assertEqual(p.desktop_windows(),[p.win])
        p.tip=Mock();p.resize_outline=NS(win=Mock())
        self.assertEqual(p.desktop_windows(),[p.tip,p.resize_outline.win,p.win])
        p.bar.visible=False;self.assertEqual(p.desktop_windows(),[])
        p.bar.visible=True;p.bar.topmost=True;self.assertEqual(p.desktop_windows(),[])
    def test_autohide_only_reveal_tab_joins_layer(self):
        p=self.panel(hidden=True);self.assertEqual(p.desktop_windows(),[])
        p.reveal_win=Mock();p.reveal_bounds=Rect(1,1,6,40)
        self.assertEqual(p.desktop_windows(),[p.reveal_win])
        p.bar.topmost=True;self.assertEqual(p.desktop_windows(),[])
    def test_context_switch_updates_settings_and_saves_once(self):
        b=Bar(topmost=True);field=Mock()
        settings=NS(fields={'topmost':field},choices={'topmost':{'Только рабочий стол':False,'Поверх окон':True}})
        app=NS(find=lambda ident:b,settings={b.id:settings},changed=Mock(),sync_desktop_layers=Mock())
        App.set_topmost(app,b.id,False)
        self.assertFalse(b.topmost);field.set.assert_called_once_with('Только рабочий стол')
        app.changed.assert_called_once_with(b.id);app.sync_desktop_layers.assert_called_once()
        App.set_topmost(app,b.id,False);app.changed.assert_called_once()
    def test_hidden_handle_covered_by_app_does_not_reveal(self):
        p=self.panel(hidden=True);p.bar.auto_hide=True;p.bar.dock_edge='right';p.bar.x=80;p.bar.y=80
        p.left=p.top=0;p.w=100;p.h=100;p.reveal_win=Mock();p.reveal_bounds=Rect(100,80,6,40)
        p.press=p.resize_session=None;p.popup_active=False;p.app=NS(settings={})
        p.win.grab_current.return_value=None;p.reveal=Mock()
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'point_hits_window',return_value=False):
            p.auto_poll((102,85),2.)
            p.reveal.assert_not_called();self.assertTrue(p.auto_state.hidden)
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'point_hits_window',return_value=True):
            p.auto_poll((102,85),3.)
            p.reveal.assert_called_once()
