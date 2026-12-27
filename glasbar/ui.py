"""GlasBar LU: Tk desktop controller and independent shortcut windows."""
from __future__ import annotations
import base64, copy, logging, math, os, subprocess, sys, time
from collections import deque
import queue, threading
from dataclasses import asdict
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog
from PIL import Image, ImageDraw, ImageTk
from . import __version__, native, renderer
from .animation import HoverTransition
from .monitor import MonitorService, Sample, Reading, key_for
from .weather import WeatherService, weather_key, search_cities
from .process_ui import ProcessWindow
from .game_mode import GameMode, MODES as GAME_MODES
from .appearance import THEME_NAMES, normalize_preferences, palette as ui_palette
from .ui_style import UIStyle, tree_tags
from .audio_meter import AudioService, clock_reading, audio_frame_token, audio_poll_delay
from . import profiles, workspaces
from .storage import ConfigStore
from .system_shortcuts import PRESETS, append_presets, valid_icon_reference, preset_for
from .desktop import (Rect, AutoHideState, snap_position, dock_position, nearest_edge, reveal_rect,
                      resize_hit, ResizeSession, fit_widget_size, settings_window_bounds)
from .model import (Bar, Shortcut, Config, default_config, load_config, save_config,
                    shortcut_name, panel_layout, visual_layout, shape_radius, reorder, uid, HEX, count_shortcuts, group_selected, ungroup, regenerate_ids, new_widget, WIDGET_TYPES, SYSTEM_WIDGET_TYPES, MONITOR_WIDGET_TYPES, WIDGET_NAMES, WIDGET_MIN_WIDTH, WIDGET_MAX_WIDTH,
                    WIDGET_MIN_HEIGHT, WIDGET_MAX_HEIGHT, integer)

# Used by the few hand-drawn UI affordances, not by Bar colors.
BG = '#11141b'; SURFACE = '#1a1f29'; INPUT = '#242b37'; FG = '#edf2fb'; MUTED = '#a6b0c1'; ACCENT = '#83ddd1'; SELECT = '#335761'


def apply_palette_globals(p):
    global BG,SURFACE,INPUT,FG,MUTED,ACCENT,SELECT
    BG,SURFACE,INPUT,FG,MUTED,ACCENT,SELECT=p.bg,p.surface,p.input,p.fg,p.muted,p.accent,p.selected


def setup_style(root,config=None):
    manager=UIStyle(root);p=manager.apply(config or Config())
    apply_palette_globals(p)
    return manager


def center(win, parent, w, h):
    parent.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width()-w)//2
    y = parent.winfo_rooty() + (parent.winfo_height()-h)//2
    x, y = native.ensure_visible(parent, x, y, w, h)
    # Tk decorated window geometry treats negative offsets specially; use size
    # first, then reposition the actual outer Windows window if needed.
    if native.IS_WINDOWS:
        win.geometry(f'{w}x{h}')
        win.update_idletasks()
        native.SetWindowPos(native.hwnd(win), None, x, y, 0, 0, 0x0010 | 0x0004 | 0x0001)
    else:
        win.geometry(f'{w}x{h}{x:+d}{y:+d}')


def populate_system_menu(menu,on_select,*,all_items=False,automatic=False):
    """Four original shell icons; load lazily and retain them with the menu."""
    menu._system_photos=[]
    for preset in PRESETS:
        menu.add_command(label=preset.name,command=lambda p=preset:on_select(p))
    if all_items:
        menu.add_separator();menu.add_command(label='Добавить все четыре',command=lambda:on_select(None))
    if automatic:
        menu.add_separator();menu.add_command(label='Автоматически (по ярлыку)',command=lambda:on_select(None))
    def prepare():
        if menu._system_photos:return
        for i,preset in enumerate(PRESETS):
            image=renderer.icon_for(preset.create(),24) or renderer.fallback_tile(preset.name,24,ACCENT)
            photo=ImageTk.PhotoImage(image,master=menu);menu._system_photos.append(photo)
            menu.entryconfigure(i,image=photo,compound='left')
    menu.configure(postcommand=prepare)
    return menu


def system_menu_button(parent,label,on_select,*,all_items=False,automatic=False):
    button=ttk.Menubutton(parent,text=label)
    menu=populate_system_menu(tk.Menu(button,tearoff=False),on_select,all_items=all_items,automatic=automatic)
    button.configure(menu=menu)
    return button


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2-x1)/2, (y2-y1)/2))
    if not r: return canvas.create_rectangle(x1,y1,x2,y2,**kw)
    pts = (x1+r,y1, x1+r,y1, x2-r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y1+r,
           x2,y2-r, x2,y2-r, x2,y2, x2-r,y2, x2-r,y2, x1+r,y2, x1+r,y2,
           x1,y2, x1,y2-r, x1,y2-r, x1,y1+r, x1,y1+r, x1,y1)
    return canvas.create_polygon(pts, smooth=True, splinesteps=24, **kw)


def contrasting_text(c):
    r,g,b = (int(c[i:i+2],16) for i in (1,3,5))
    return '#191c22' if (0.2126*r+0.7152*g+0.0722*b)>155 else '#ffffff'


class ModernSlider(tk.Canvas):
    """Flat, antialiased slider with mouse and keyboard interaction."""
    def __init__(self,parent,var,low,high,on_change=None):
        super().__init__(parent,height=30,width=120,background=BG,highlightthickness=0,borderwidth=0,takefocus=True,cursor='hand2')
        self.var,self.low,self.high,self.on_change=var,low,high,on_change
        self.photo=None;self.focused=False;self.dragging=False
        self.bind('<Configure>',lambda e:self.draw())
        self.bind('<Button-1>',self.press);self.bind('<B1-Motion>',self.move);self.bind('<ButtonRelease-1>',self.release)
        self.bind('<FocusIn>',lambda e:self.focus_changed(True));self.bind('<FocusOut>',lambda e:self.focus_changed(False))
        self.bind('<Left>',lambda e:self.step(-1));self.bind('<Down>',lambda e:self.step(-1))
        self.bind('<Right>',lambda e:self.step(1));self.bind('<Up>',lambda e:self.step(1))
        self.bind('<Home>',lambda e:self.set_value(self.low));self.bind('<End>',lambda e:self.set_value(self.high))
        self.trace=self.var.trace_add('write',self.changed)
        self.bind('<Destroy>',self.cleanup,add='+')
        self.draw()

    def cleanup(self,event):
        if event.widget==self:
            try:self.var.trace_remove('write',self.trace)
            except tk.TclError:pass

    def focus_changed(self,value):self.focused=value;self.draw()
    def changed(self,*_):
        self.draw()
        if self.on_change:self.on_change()
    def set_value(self,value):
        value=max(self.low,min(self.high,round(value)))
        if value!=self.var.get():self.var.set(value)
        return 'break'
    def step(self,delta):return self.set_value(self.var.get()+delta)
    def position(self,event):
        left=11;right=max(left+1,self.winfo_width()-12)
        return self.low+(self.high-self.low)*(event.x-left)/(right-left)
    def press(self,event):self.focus_set();self.dragging=True;self.set_value(self.position(event));self.draw()
    def move(self,event):self.set_value(self.position(event))
    def release(self,event):self.dragging=False;self.set_value(self.position(event));self.draw()

    def draw(self):
        if not self.winfo_exists():return
        w=max(35,self.winfo_width() if self.winfo_width()>1 else 120);h=max(28,self.winfo_height())
        frac=(self.var.get()-self.low)/max(1,self.high-self.low)
        im=renderer.slider_image(w,h,frac,self.focused or self.dragging,BG,ACCENT)
        self.photo=ImageTk.PhotoImage(im,master=self)
        self.delete('slider');self.create_image(0,0,image=self.photo,anchor='nw',tags='slider')


class ResizeOutline:
    """A temporary, non-activating size preview; no Pillow rendering mid-drag."""
    def __init__(self,parent,topmost=True):
        self.win=tk.Toplevel(parent);self.win.withdraw();self.win.overrideredirect(True)
        self.topmost=topmost;native.prepare_window_layer(self.win,topmost,passive=True)
        color='#ff00fe'
        self.win.configure(background=color)
        try:
            if not native.IS_WINDOWS:raise tk.TclError('transparent key unavailable')
            self.win.attributes('-transparentcolor',color)
        except tk.TclError:
            color=BG
            self.win.configure(background=color)
            try:self.win.attributes('-alpha',.42)
            except tk.TclError:pass
        self.canvas=tk.Canvas(self.win,background=color,highlightthickness=0,borderwidth=0,takefocus=False)
        self.canvas.pack(fill='both',expand=True);self.last=None
        self.win.update_idletasks()
        if native.IS_WINDOWS:
            # Tool window, click-through and no activation. The original widget
            # retains the Tk mouse grab while the outline tracks the pointer.
            handle=native.hwnd(self.win)
            if handle:native.SetWLP(handle,-20,native.GetWLP(handle,-20)|0x08000000|0x80|0x20)

    def show(self,rect):
        if rect==self.last:return
        first=self.last is None;self.last=rect
        w,h=rect.w,rect.h
        self.canvas.delete('all')
        self.canvas.create_rectangle(1,1,w-2,h-2,outline=ACCENT,width=2,dash=(6,3))
        x,y=w/2,h/2
        round_rect(self.canvas,x-69,y-17,x+69,y+17,8,fill=BG,outline=ACCENT,width=1)
        self.canvas.create_text(x,y,text=f'{w} × {h} px',fill=FG,font=('Segoe UI',11,'bold'))
        if first:self.win.deiconify()
        native.place(self.win,rect.x,rect.y,w,h)
        if first:native.finish_window_layer(self.win,self.topmost,passive=True)

    def close(self):
        try:self.win.destroy()
        except tk.TclError:pass


class Panel:
    def __init__(self, app, bar):
        self.app, self.bar = app, bar
        self.win = tk.Toplevel(app.root, background=bar.background)
        self.win.withdraw(); self.win.overrideredirect(True)
        self.canvas = tk.Canvas(self.win, highlightthickness=0, borderwidth=0, background=bar.background)
        self.canvas.pack(fill='both', expand=True)
        self.cells=[]; self.photo=None; self.base=None; self._draft=None;self.widget_token=None;self.widget_last_draw=0.
        self.transition=HoverTransition();self.anim_job=None
        self.auto_state=AutoHideState();self.last_monitor_check=0.;self.reveal_win=None;self.reveal_bounds=None;self.popup_active=False;self._menu=None;self._menu_photos=[];self.drag_edge='none'
        self.presenter=native.LayeredPresenter(self.win); self.layered_ok=True
        self.hover_index = -1; self.press = None; self.tip = None; self.tip_after = None
        self.resize_session=None;self.resize_outline=None;self.resize_failed=False
        self.hooks, self.drops = [], deque()
        self.canvas.bind('<ButtonPress-1>', self.left_down)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.left_up)
        self.canvas.bind('<Motion>', self.motion)
        self.canvas.bind('<Leave>', self.leave)
        self.canvas.bind('<Button-3>', self.menu)
        self.win.bind('<Escape>',self.cancel_resize)
        self.canvas.bind('<Escape>',self.cancel_resize)
        self.win.protocol('WM_DELETE_WINDOW', lambda: self.app.toggle_bar(bar.id))
        self.refresh()
        if native.IS_WINDOWS and not bar.is_widget:
            self.win.update_idletasks()
            handles = {native.hwnd(self.win), self.canvas.winfo_id()}
            self.hooks = [native.DropHook(handle, self.drops) for handle in handles if handle]

    @property
    def display_bar(self):return self._draft if self._draft is not None else self.bar

    def preview(self,draft):
        if self.press or self.resize_session:return  # don't resize underneath an active drag
        draft.x,draft.y=self.bar.x,self.bar.y;draft.visible=self.bar.visible
        # Behaviour remains committed until Apply; visual preview only.
        draft.topmost=self.bar.topmost;draft.locked=self.bar.locked
        for key in ('dock_edge','auto_hide','snap_edges','snap_panels','hide_delay','reveal_size','snap_distance','panel_gap'):
            setattr(draft,key,getattr(self.bar,key))
        if self._draft is not None and draft==self._draft:return
        self.refresh(draft)

    def restore_preview(self):
        if self._draft is not None:self.refresh()

    def refresh(self,draft=None):
        if self.resize_session:self.cancel_resize()
        self.leave(repaint=False);self.cancel_animation();self.transition.reset();self._draft=draft
        self.auto_state.reset(time.perf_counter());self.hide_reveal_tab()
        b=self.display_bar
        if b.is_widget:
            work=native.work_area(self.app.root,b.x,b.y)
            b.widget_width,b.widget_height=fit_widget_size(b.widget_width,b.widget_height,work)
        w,h,self.left,self.top,self.logical_w,self.logical_h,self.cells=visual_layout(b);self.w,self.h=w,h
        self.win.configure(background=b.background);self.canvas.configure(background=b.background,width=w,height=h)
        self.canvas.delete('all');self.base=None;self.widget_token=None;self.widget_last_draw=0.
        if not b.is_widget:work=native.work_area(self.app.root,b.x,b.y,self.logical_w,self.logical_h)
        b.x,b.y=dock_position(Rect(b.x,b.y,self.logical_w,self.logical_h),work,b.dock_edge)
        if b.visible and not getattr(self.app,'game_paused',False):
            native.prepare_window_layer(self.win,b.topmost)
            self.win.deiconify();native.place(self.win,b.x-self.left,b.y-self.top,w,h);self.paint()
            native.finish_window_layer(self.win,b.topmost)
        else:self.win.withdraw()

    def paint(self,amounts=None):
        b=self.display_bar
        if not b.visible or self.auto_state.hidden or getattr(self.app,'game_paused',False):return
        try:
            if self.w*self.h>12_000_000 or max(self.w,self.h)>24_000:raise ValueError('Панель слишком длинная; раздели ярлыки.')
            if self.base is None:self.base=renderer.render_base(b)
            if amounts is None and b.hover_animation and not b.is_widget:amounts=self.transition.values(time.perf_counter())[0]
            reading=None
            if b.is_widget:
                reading,self.widget_token=self.widget_reading()
                self.widget_last_draw=time.monotonic()
            image=renderer.render_panel(b,self.hover_index,base=self.base,hover_amounts=amounts,reading=reading)
        except ValueError as exc:
            self.canvas.delete('all');self.canvas.create_text(65,20,text=str(exc),fill=FG,anchor='w');return
        if native.IS_WINDOWS:
            was_ok=self.layered_ok
            self.layered_ok=self.presenter.present(renderer.premultiplied_bgra(image),b.x-self.left,b.y-self.top,self.w,self.h,b.native_blur)
            if was_ok and not self.layered_ok:
                import logging
                logging.warning('Layered renderer: %s',self.presenter.error)
            if self.layered_ok:
                if self.photo is not None:self.canvas.delete('bar-image');self.photo=None
                return
        self.photo=ImageTk.PhotoImage(image,master=self.canvas)
        self.canvas.delete('bar-image');self.canvas.create_image(0,0,image=self.photo,anchor='nw',tags='bar-image')
        # A software fallback has an opaque canvas, so no transparent shadow
        # outside its true rectangular bounds is promised.
        native.shape(self.win,self.logical_w,self.logical_h,shape_radius(b,self.logical_w,self.logical_h),self.left,self.top)

    def widget_reading(self):
        b=self.display_bar;key=key_for(b)
        if b.widget_type=='clock':return clock_reading(b.clock_seconds)
        if b.widget_type=='audio':
            reading=self.app.audio.reading()
            return reading,audio_frame_token(reading,b.audio_style)
        if b.widget_type=='weather':
            location=weather_key(b)
            if location is None:return Reading(Sample(0,{},'Выберите город в настройках')),('weather','not-configured')
            reading=self.app.weather.reading(location)
            return reading,('weather',location,reading.current.time if reading else None)
        reading=self.app.monitor.reading(key)
        if reading is None:return None,(key,None)
        current=reading.current
        if time.monotonic()-current.time>max(6,b.widget_interval*2+2):
            return Reading(Sample(current.time,{},'Нет свежих данных')), (key,current.time,'stale')
        return reading,(key,current.values.get('sample_time',current.time) if b.widget_type=='processes' else current.time,current.error)

    def update_widget(self):
        b=self.display_bar
        if not b.is_widget or not b.visible or self.auto_state.hidden or self.press or self.resize_session or getattr(self.app,'game_paused',False):return
        interval=1/b.audio_fps if b.widget_type=='audio' else (.3 if b.widget_type=='clock' else b.widget_interval)
        if time.monotonic()-self.widget_last_draw<interval:return
        _,token=self.widget_reading()
        if token!=self.widget_token:self.paint();return True
        return False

    def cancel_animation(self):
        if self.anim_job is not None:
            try:self.win.after_cancel(self.anim_job)
            except tk.TclError:pass
            self.anim_job=None

    def animate_to(self,index):
        self.cancel_animation();b=self.display_bar
        if not b.hover_animation:
            self.transition.reset();self.paint();return
        self.transition.retarget(index,time.perf_counter(),b.hover_duration)
        self.animate_tick()

    def animate_tick(self):
        self.anim_job=None
        started=time.perf_counter();amounts,active=self.transition.values(started);self.paint(amounts)
        if active and self.display_bar.visible and not getattr(self.app,'game_paused',False):
            delay=max(1,round(25-(time.perf_counter()-started)*1000))
            self.anim_job=self.win.after(delay,self.animate_tick)

    def index(self,x,y):
        for i,(cx,cy,w,h) in enumerate(self.cells):
            if cx-2 <= x <= cx+w+2 and cy-2 <= y <= cy+h+2: return i
        return -1

    def widget_resize_direction(self,x,y):
        b=self.display_bar
        if not b.is_widget or self.bar.locked:return ''
        return resize_hit(x-self.left,y-self.top,self.logical_w,self.logical_h,
                          shape_radius(b,self.logical_w,self.logical_h),self.bar.dock_edge)

    def resize_cursor(self,direction):
        names={'n':'size_ns','s':'size_ns','w':'size_we','e':'size_we',
               'nw':'size_nw_se','se':'size_nw_se','ne':'size_ne_sw','sw':'size_ne_sw'}
        fallback={'n':'sb_v_double_arrow','s':'sb_v_double_arrow','w':'sb_h_double_arrow','e':'sb_h_double_arrow',
                  'nw':'top_left_corner','se':'bottom_right_corner','ne':'top_right_corner','sw':'bottom_left_corner'}
        for cursor in (names.get(direction,'fleur'),fallback.get(direction,'fleur'),'fleur'):
            try:self.canvas.configure(cursor=cursor);break
            except tk.TclError:continue

    def begin_resize(self,event,direction):
        b=self.display_bar
        self.press=None;self.resize_failed=False
        work=native.work_area(self.app.root,b.x,b.y,self.logical_w,self.logical_h)
        origin=Rect(b.x,b.y,self.logical_w,self.logical_h)
        self.resize_session=ResizeSession(origin,direction,event.x_root,event.y_root,work,self.bar.dock_edge)
        self.resize_cursor(direction)
        try:self.canvas.focus_set();self.canvas.grab_set()
        except tk.TclError:self.cancel_resize()

    def move_resize(self,event):
        session=self.resize_session
        if session is None:return
        rect=session.target(event.x_root,event.y_root)
        if self.resize_failed:return
        if rect==session.origin and self.resize_outline is None:return
        try:
            if self.resize_outline is None:self.resize_outline=ResizeOutline(self.win,self.bar.topmost)
            self.resize_outline.show(rect)
        except tk.TclError:
            # Even without a visual outline, the final size remains actionable.
            if self.resize_outline:self.resize_outline.close()
            self.resize_outline=None;self.resize_failed=True

    def cancel_resize(self,_event=None):
        active=self.resize_session is not None
        self.resize_session=None
        if self.resize_outline:self.resize_outline.close();self.resize_outline=None
        self.resize_failed=False
        if active:
            try:
                if self.canvas.grab_current()==self.canvas:self.canvas.grab_release()
                self.canvas.configure(cursor='arrow' if self.bar.locked else 'fleur')
            except tk.TclError:pass
            self.auto_state.last_inside=time.perf_counter()
            return 'break'

    def finish_resize(self,event):
        session=self.resize_session
        if session is None:return
        rect=session.target(event.x_root,event.y_root)
        self.cancel_resize()
        if self.bar.locked or rect==session.origin:return
        # Commit ONLY the mouse-resized geometry; unrelated pending fields in
        # an open settings window still require Apply and can be cancelled.
        b=self.bar;b.x,b.y,b.widget_width,b.widget_height=rect.x,rect.y,rect.w,rect.h
        settings=self.app.settings.get(b.id)
        if settings:
            settings.sync_widget_size(rect.w,rect.h)
            if settings.live.get():
                self.preview(settings.draft())
            else:self.refresh()
        else:self.refresh()
        self.app.refresh_list(b.id);self.app.persist()

    def left_down(self,event):
        self.leave()
        b=self.display_bar
        direction=self.widget_resize_direction(event.x,event.y)
        if direction:self.begin_resize(event,direction);return
        self.press = (event.x_root,event.y_root,b.x,b.y,self.index(event.x,event.y));self.drag_edge=self.bar.dock_edge
        self.canvas.grab_set()

    def magnet(self,x,y):
        work=native.work_area(self.app.root,x,y,self.logical_w,self.logical_h)
        others=[Rect(p.display_bar.x,p.display_bar.y,p.logical_w,p.logical_h) for p in self.app.panels.values()
                if p is not self and p.bar.visible and not p.auto_state.hidden]
        return snap_position(Rect(x,y,self.logical_w,self.logical_h),work,others,self.bar.snap_distance,self.bar.snap_edges,self.bar.snap_panels,self.bar.panel_gap,self.display_bar.orientation)

    def drag(self,event):
        if self.resize_session:self.move_resize(event);return
        if not self.press:return
        sx,sy,bx,by,index=self.press
        if index<0 and not self.bar.locked:
            x,y,self.drag_edge=self.magnet(bx+event.x_root-sx,by+event.y_root-sy)
            self.bar.x,self.bar.y=x,y;b=self.display_bar;b.x,b.y=x,y
            if native.IS_WINDOWS:native.SetWindowPos(native.hwnd(self.win),None,x-self.left,y-self.top,0,0,0x0010|0x0004|0x0001)
            else:native.place(self.win,x-self.left,y-self.top,self.w,self.h)

    def left_up(self,event):
        if self.resize_session:self.finish_resize(event);return
        if not self.press: return
        self.canvas.grab_release()
        sx,sy,bx,by,index = self.press; self.press = None
        distance = max(abs(event.x_root-sx),abs(event.y_root-sy))
        current = self.index(event.x,event.y)
        if 0<=index<len(self.bar.shortcuts) and distance<6 and current==index:
            item=self.bar.shortcuts[index]
            if item.kind=='group':self.group_menu(item,event.x_root,event.y_root)
            elif item.kind=='shortcut':self.launch_item(item)
        elif 0<=index<len(self.bar.shortcuts) and distance>=6 and 0<=current<len(self.bar.shortcuts) and current!=index and not self.bar.locked:
            item = self.bar.shortcuts.pop(index); self.bar.shortcuts.insert(current,item)
            self.app.changed(self.bar.id)
        elif index < 0 and distance < 6 and not self.bar.shortcuts and not self.bar.is_widget:
            self.app.add_shortcut(self.bar.id)
        elif index < 0 and distance >= 6 and not self.bar.locked:
            x,y,edge=self.magnet(bx+event.x_root-sx,by+event.y_root-sy)
            self.bar.x,self.bar.y,self.bar.dock_edge=x,y,edge
            b=self.display_bar;b.x,b.y,b.dock_edge=x,y,edge
            native.place(self.win,x-self.left,y-self.top,self.w,self.h);self.auto_state.reset(time.perf_counter());self.paint();self.app.refresh_list(self.bar.id);self.app.persist()

    def motion(self,event):
        if self.bar.is_widget:
            direction=self.widget_resize_direction(event.x,event.y)
            if direction:self.resize_cursor(direction)
            else:self.canvas.configure(cursor='fleur' if not self.bar.locked else 'arrow')
            return
        i=self.index(event.x,event.y)
        if i>=0 and self.bar.shortcuts[i].kind=='separator':i=-1
        if i == self.hover_index:
            if i<0:self.canvas.configure(cursor='fleur' if not self.bar.locked else 'arrow')
            return
        self.leave(repaint=False); self.hover_index = i
        self.animate_to(i)
        if i >= 0:
            self.canvas.configure(cursor='hand2')
            self.tip_after = self.win.after(600,lambda: self.show_tip(i,event.x_root,event.y_root))
        else: self.canvas.configure(cursor='fleur' if not self.bar.locked else 'arrow')

    def show_tip(self,index,x,y):
        self.tip_after = None
        if self.hover_index != index or index >= len(self.bar.shortcuts) or getattr(self.app,'game_paused',False): return
        self.tip = tk.Toplevel(self.win); self.tip.withdraw(); self.tip.overrideredirect(True)
        native.prepare_window_layer(self.tip,self.bar.topmost,passive=True)
        tk.Label(self.tip,text=self.bar.shortcuts[index].name,background=SURFACE,foreground=FG,padx=10,pady=5).pack()
        self.tip.update_idletasks()
        w,h=self.tip.winfo_reqwidth(),self.tip.winfo_reqheight()
        tx,ty=native.ensure_visible(self.app.root,x+10,y+20,w,h)
        self.tip.deiconify();native.place(self.tip,tx,ty,w,h)
        native.finish_window_layer(self.tip,self.bar.topmost,passive=True)

    def leave(self,_event=None,repaint=True):
        previous=self.hover_index
        self.hover_index = -1
        if previous>=0 and repaint:self.animate_to(-1)
        if self.tip_after is not None:
            try: self.win.after_cancel(self.tip_after)
            except tk.TclError: pass
            self.tip_after = None
        if self.tip:
            self.tip.destroy(); self.tip = None

    def launch_item(self,item):
        try:native.launch(item,self.win)
        except OSError as exc:messagebox.showerror('GlasBar LU',str(exc),parent=self.win)

    def open_popup(self,menu,x,y,photos=None):
        if self._menu is not None:
            try:self._menu.destroy()
            except tk.TclError:pass
        self._menu=menu;self._menu_photos=photos or [];self.popup_active=True
        def closed(_event=None):
            if self._menu is menu:
                self.popup_active=False;self._menu=None;self._menu_photos=[];self.auto_state.last_inside=time.perf_counter()
            try:self.win.after_idle(lambda:menu.destroy() if menu.winfo_exists() else None)
            except tk.TclError:pass
        menu.bind('<Unmap>',closed,add='+')
        try:menu.tk_popup(x,y)
        finally:
            try:menu.grab_release()
            except tk.TclError:pass

    def group_menu(self,item,x,y):
        bar=self.bar;menu=tk.Menu(self.win,tearoff=False);photos=[]
        if not item.children:menu.add_command(label='Группа пока пуста',state='disabled')
        for child in item.children:
            im=renderer.icon_for(child,22) or renderer.fallback_tile(child.name,22,bar.hover)
            photo=ImageTk.PhotoImage(im,master=self.win);photos.append(photo)
            menu.add_command(label=child.name,image=photo,compound='left',command=lambda c=child:self.launch_item(c))
        menu.add_separator()
        index=next((i for i,s in enumerate(bar.shortcuts) if s.id==item.id),-1)
        menu.add_command(label='Редактировать группу',command=lambda:self.app.edit_shortcut(bar.id,index))
        self.open_popup(menu,x,y,photos)

    def menu(self,event):
        if self.resize_session:self.cancel_resize();return
        self.leave();i=self.index(event.x,event.y);b=self.bar;menu=tk.Menu(self.win,tearoff=False)
        if i>=0:
            item=b.shortcuts[i]
            if item.kind!='separator':menu.add_command(label=f'Изменить: {item.name}',command=lambda:self.app.edit_shortcut(b.id,i))
            if item.kind=='group':menu.add_command(label='Разгруппировать',command=lambda:self.app.ungroup_items(b.id,i))
            menu.add_command(label='Сдвинуть назад',state='normal' if i>0 else 'disabled',command=lambda:self.app.move_shortcut(b.id,i,-1))
            menu.add_command(label='Сдвинуть вперёд',state='normal' if i<len(b.shortcuts)-1 else 'disabled',command=lambda:self.app.move_shortcut(b.id,i,1))
            menu.add_command(label='Удалить элемент',command=lambda:self.app.delete_shortcut(b.id,i));menu.add_separator()
        if not b.is_widget:
            menu.add_command(label='Добавить файл / ярлык',command=lambda:self.app.add_file(b.id))
            menu.add_command(label='Добавить путь / сайт',command=lambda:self.app.add_shortcut(b.id))
            system_menu=tk.Menu(menu,tearoff=False)
            def add_system(preset):self.app.add_system_shortcuts(b.id,(preset.key,) if preset else tuple(p.key for p in PRESETS))
            populate_system_menu(system_menu,add_system,all_items=True)
            menu.add_cascade(label='Системные ярлыки',menu=system_menu)
            menu.add_command(label='Добавить разделитель',command=lambda:self.app.add_separator(b.id,i+1 if i>=0 else None))
            menu.add_command(label='Новая группа',command=lambda:self.app.new_group(b.id));menu.add_separator()
        menu.add_command(label='Настроить виджет' if b.is_widget else 'Настроить панель',command=lambda:self.app.open_settings(b.id))
        menu.add_command(label='Профили оформления…',command=lambda:self.app.open_settings(b.id,appearance=True))
        if b.is_widget:menu.add_command(label='Размеры виджета…',command=lambda:self.app.open_settings(b.id,layout=True))
        if b.widget_type=='processes':menu.add_command(label='Диспетчер процессов…',command=self.app.open_process_window)
        if b.widget_type=='audio':menu.add_command(label='Переподключить системный звук',command=self.app.audio.restart)
        if b.widget_type=='weather':menu.add_command(label='Источник погоды: Open-Meteo.com',command=lambda:self.launch_item(Shortcut(name='Open-Meteo',target='https://open-meteo.com/')))
        layers=tk.Menu(menu,tearoff=False)
        for label,mode in [('Только рабочий стол',False),('Поверх окон',True)]:
            layers.add_command(label=('✓ ' if b.topmost==mode else '')+label,command=lambda m=mode:self.app.set_topmost(b.id,m))
        menu.add_cascade(label='Размещение',menu=layers)
        dock=tk.Menu(menu,tearoff=False)
        for edge,label in [('none','Свободно'),('top','Сверху'),('bottom','Снизу'),('left','Слева'),('right','Справа')]:
            dock.add_command(label=('✓ ' if b.dock_edge==edge else '')+label,command=lambda e=edge:self.app.set_dock(b.id,e))
        menu.add_cascade(label='Привязать к краю',menu=dock)
        menu.add_command(label='Выключить автоскрытие' if b.auto_hide else 'Включить автоскрытие',command=lambda:self.app.toggle_auto_hide(b.id))
        menu.add_command(label=('Разблокировать перемещение и размер' if b.locked else 'Заблокировать перемещение и размер') if b.is_widget else ('Разблокировать положение' if b.locked else 'Заблокировать положение'),command=lambda:self.app.toggle_lock(b.id))
        menu.add_command(label='Скрыть панель',command=lambda:self.app.toggle_bar(b.id))
        menu.add_command(label='Новая панель',command=self.app.new_bar);menu.add_separator()
        menu.add_command(label='Открыть GlasBar LU',command=self.app.show_manager)
        self.open_popup(menu,event.x_root,event.y_root)

    def hide_reveal_tab(self):
        if self.reveal_win is not None:
            try:self.reveal_win.withdraw()
            except tk.TclError:pass
        self.reveal_bounds=None

    def show_reveal_tab(self):
        if getattr(self.app,'game_paused',False):return False
        b=self.bar;work=native.work_area(self.app.root,b.x,b.y,self.logical_w,self.logical_h)
        bounds=reveal_rect(Rect(b.x,b.y,self.logical_w,self.logical_h),work,b.dock_edge,b.reveal_size)
        if not bounds:return False
        if self.reveal_win is None:
            self.reveal_win=tk.Toplevel(self.app.root);self.reveal_win.withdraw();self.reveal_win.overrideredirect(True)
            self.reveal_win.bind('<Enter>',lambda e:self.reveal())
            self.reveal_win.bind('<Button-1>',lambda e:self.reveal())
            self.reveal_win.bind('<Button-3>',lambda e:(self.reveal(),self.app.open_settings(self.bar.id)))
        self.reveal_bounds=bounds;self.reveal_win.configure(background=b.border)
        native.prepare_window_layer(self.reveal_win,b.topmost,passive=True)
        self.reveal_win.deiconify();native.place(self.reveal_win,bounds.x,bounds.y,bounds.w,bounds.h)
        native.shape(self.reveal_win,bounds.w,bounds.h,min(bounds.w,bounds.h)//2)
        native.finish_window_layer(self.reveal_win,b.topmost,passive=True)
        return True

    def hide_automatically(self):
        # Never withdraw the only accessible panel if a reveal strip failed.
        try:ready=self.show_reveal_tab()
        except tk.TclError:ready=False
        if not ready:
            self.hide_reveal_tab();self.auto_state.reveal(time.perf_counter());return
        self.leave(repaint=False);self.cancel_animation();self.transition.reset();self.win.withdraw()
        self.app.refresh_list()

    def reveal(self):
        if getattr(self.app,'game_paused',False):return
        self.auto_state.reveal(time.perf_counter());self.hide_reveal_tab()
        b=self.display_bar
        if b.visible:
            work=native.work_area(self.app.root,b.x,b.y,self.logical_w,self.logical_h)
            x,y=dock_position(Rect(b.x,b.y,self.logical_w,self.logical_h),work,b.dock_edge)
            moved=(x,y)!=(b.x,b.y);b.x,b.y=x,y
            native.prepare_window_layer(self.win,b.topmost)
            self.win.deiconify();native.place(self.win,x-self.left,y-self.top,self.w,self.h);self.paint()
            native.finish_window_layer(self.win,b.topmost)
            if moved and self._draft is None:self.app.persist()
        self.app.refresh_list()

    def auto_poll(self,position,now):
        if not self.bar.visible:return
        b=self.bar;enabled=b.auto_hide and b.dock_edge!='none'
        if not enabled and not self.auto_state.hidden:return
        inside=Rect(b.x-self.left,b.y-self.top,self.w,self.h).contains(*position)
        over_tab=bool(self.reveal_bounds and self.reveal_bounds.contains(*position))
        if not b.topmost and native.IS_WINDOWS:
            if over_tab:over_tab=bool(self.reveal_win and native.point_hits_window(self.reveal_win,position))
            if inside and not self.auto_state.hidden:inside=native.point_hits_window(self.win,position)
        try:grab=self.win.grab_current()
        except tk.TclError:grab=None
        own_block=bool(self.press or self.resize_session or self.popup_active or self.bar.id in self.app.settings)
        # An unrelated modal must not expand already hidden bars.
        blocked=own_block or (bool(grab) and not self.auto_state.hidden)
        action=self.auto_state.tick(now,inside,enabled,blocked,b.hide_delay,over_tab)
        if action=='hide':self.hide_automatically()
        elif action=='show':self.reveal()

    def desktop_windows(self):
        # Only surfaces which are supposed to be on-screen. Auxiliary
        # windows inherit the layer and stay in front of their own panel.
        if self.bar.topmost or not self.bar.visible or getattr(getattr(self,'app',None),'game_paused',False):return []
        if self.auto_state.hidden:
            return [self.reveal_win] if self.reveal_win is not None and self.reveal_bounds is not None else []
        windows=[]
        if self.tip is not None:windows.append(self.tip)
        if self.resize_outline is not None:windows.append(self.resize_outline.win)
        return windows+[self.win]

    def monitor_check(self,now):
        if now is None or now-self.last_monitor_check<1.1:return
        self.last_monitor_check=now
        if not self.bar.visible or self.press or self.resize_session or self._draft is not None:return
        b=self.bar;work=native.work_area(self.app.root,b.x,b.y,self.logical_w,self.logical_h)
        if b.is_widget:
            work=native.work_area(self.app.root,b.x,b.y)
            size=fit_widget_size(b.widget_width,b.widget_height,work)
            if size!=(b.widget_width,b.widget_height):
                b.widget_width,b.widget_height=size
                settings=self.app.settings.get(b.id)
                if settings:settings.sync_widget_size(*size)
                self.refresh();self.app.persist();return
        x,y=dock_position(Rect(b.x,b.y,self.logical_w,self.logical_h),work,b.dock_edge)
        if (x,y)!=(b.x,b.y):
            b.x,b.y=x,y
            if self.auto_state.hidden:
                try:
                    if not self.show_reveal_tab():self.reveal()
                except tk.TclError:self.reveal()
            else:native.place(self.win,x-self.left,y-self.top,self.w,self.h);self.paint()
            self.app.persist()
        elif self.auto_state.hidden and self.reveal_bounds!=reveal_rect(Rect(x,y,self.logical_w,self.logical_h),work,b.dock_edge,b.reveal_size):
            try:
                if not self.show_reveal_tab():self.reveal()
            except tk.TclError:self.reveal()

    def poll(self,position=None,now=None):
        if self.resize_session:
            try:
                if self.canvas.grab_current()!=self.canvas:self.cancel_resize()
            except tk.TclError:self.cancel_resize()
        while self.drops:
            paths=self.drops.popleft();self.app.add_paths(self.bar.id,paths)
        self.monitor_check(now)
        if position is not None:self.auto_poll(position,now)

    def suspend_for_game(self):
        # This is runtime visibility only. Do not edit or save bar.visible.
        if self.press:
            _,_,x,y,index=self.press
            if index<0:
                self.bar.x,self.bar.y=x,y
                self.display_bar.x,self.display_bar.y=x,y
            self.press=None
            try:
                if self.canvas.grab_current()==self.canvas:self.canvas.grab_release()
            except tk.TclError:pass
        if self.resize_session or self.resize_outline:self.cancel_resize()
        self.leave(repaint=False);self.cancel_animation();self.transition.reset()
        if self._menu is not None:
            menu=self._menu;self._menu=None;self.popup_active=False;self._menu_photos=[]
            try:menu.destroy()
            except tk.TclError:pass
        self.hide_reveal_tab();self.win.withdraw()

    def resume_from_game(self):
        if not self.bar.visible:return
        if self.auto_state.hidden:
            # Preserve the auto-hidden body and restore only the reveal strip.
            if self.show_reveal_tab():return
        self.refresh(self._draft)

    def destroy(self):
        if self.resize_session or self.resize_outline:self.cancel_resize()
        self.leave(repaint=False);self.cancel_animation()
        if self._menu is not None:
            try:self._menu.destroy()
            except tk.TclError:pass
        for hook in self.hooks:hook.close()
        self.presenter.disable()
        if self.reveal_win is not None:self.reveal_win.destroy()
        self.win.destroy()


class ShortcutDialog:
    def __init__(self, app, parent, original, callback):
        self.app,self.parent,self.callback=app,parent,callback
        self.original=original
        self.win=tk.Toplevel(parent,background=BG); self.win.title('Изменить ярлык' if original else 'Новый ярлык')
        self.win.resizable(True,False); self.win.transient(parent)
        app.ui_style.register(self.win)
        values=original or Shortcut(name='')
        self.vars={key:tk.StringVar(value=getattr(values,key)) for key in ('name','target','icon','arguments','working_dir')}
        p=ttk.Frame(self.win,padding=18); p.pack(fill='both',expand=True); p.columnconfigure(0,weight=1)
        ttk.Label(p,text='Ссылка или приложение',style='Title.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,5))
        ttk.Label(p,text='Можно указать EXE, ярлык, папку, файл или URL.',style='Muted.TLabel').grid(row=1,column=0,columnspan=3,sticky='w',pady=(0,12))
        row=2
        for key,label in [('name','Название'),('target','Путь / URL'),('icon','Иконка (системная или своя)'),('arguments','Аргументы запуска'),('working_dir','Рабочая папка')]:
            ttk.Label(p,text=label).grid(row=row,column=0,columnspan=3,sticky='w',pady=(7,3)); row+=1
            ent=ttk.Entry(p,textvariable=self.vars[key]); ent.grid(row=row,column=0,sticky='ew',padx=(0,5))
            if key=='name': ent.focus_set()
            if key=='target':
                ttk.Button(p,text='Файл',command=lambda:self.browse('target')).grid(row=row,column=1,padx=3)
                ttk.Button(p,text='Папка',command=lambda:self.folder('target')).grid(row=row,column=2)
            elif key=='icon':
                ttk.Button(p,text='Файл',command=lambda:self.browse('icon')).grid(row=row,column=1,padx=3)
                system_menu_button(p,'Системная',lambda preset:self.vars['icon'].set(preset.icon if preset else ''),automatic=True).grid(row=row,column=2,sticky='ew')
            elif key=='working_dir': ttk.Button(p,text='Выбрать',command=lambda:self.folder('working_dir')).grid(row=row,column=1,columnspan=2,sticky='ew')
            else: ent.grid_configure(columnspan=3,padx=0)
            row+=1
        actions=ttk.Frame(p); actions.grid(row=row,column=0,columnspan=3,sticky='e',pady=(18,0))
        ttk.Button(actions,text='Отмена',command=self.win.destroy).pack(side='left',padx=5)
        ttk.Button(actions,text='Сохранить',style='Accent.TButton',command=self.save).pack(side='left')
        self.win.bind('<Escape>',lambda e:self.win.destroy()); self.win.protocol('WM_DELETE_WINDOW',self.win.destroy)
        center(self.win,parent,600,490); self.win.grab_set()

    def browse(self,key):
        kinds=[('Иконки','*.png *.gif *.webp *.jpg *.jpeg *.bmp *.ico *.exe *.dll *.lnk'),('Все файлы','*.*')] if key=='icon' else [('Приложения и ярлыки','*.exe *.lnk *.url *.bat *.cmd'),('Все файлы','*.*')]
        path=filedialog.askopenfilename(parent=self.win,filetypes=kinds)
        if path:
            self.vars[key].set(path)
            if key=='target' and not self.vars['name'].get().strip(): self.vars['name'].set(shortcut_name(path))

    def folder(self,key):
        path=filedialog.askdirectory(parent=self.win)
        if path:
            self.vars[key].set(path)
            if key=='target' and not self.vars['name'].get().strip(): self.vars['name'].set(shortcut_name(path))

    def save(self):
        fields={k:v.get().strip() for k,v in self.vars.items()}
        if not fields['target']:
            messagebox.showwarning('GlasBar LU','Укажи путь или URL.',parent=self.win); return
        if not valid_icon_reference(fields['icon']):
            messagebox.showwarning('GlasBar LU','Файл собственной иконки не найден.',parent=self.win); return
        if not fields['name']: fields['name']=shortcut_name(fields['target'])
        item=Shortcut(id=self.original.id if self.original else uid(),**fields)
        self.callback(item); self.win.destroy()


class GroupDialog:
    """Edit a flat group (one level only); save changes atomically to the bar."""
    def __init__(self,app,parent,original,callback):
        self.app,self.callback=app,callback;self.item=copy.deepcopy(original) if original else Shortcut(name='Новая группа',kind='group')
        self.win=tk.Toplevel(parent,background=BG);self.win.title('Редактор группы');self.win.transient(parent);self.win.minsize(580,420)
        app.ui_style.register(self.win)
        frame=ttk.Frame(self.win,padding=16);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Группа ярлыков',style='Title.TLabel').pack(anchor='w')
        header=ttk.Frame(frame);header.pack(fill='x',pady=(11,6));self.name=tk.StringVar(value=self.item.name);self.icon=tk.StringVar(value=self.item.icon)
        ttk.Label(header,text='Название').pack(side='left',padx=(0,8));ttk.Entry(header,textvariable=self.name).pack(side='left',fill='x',expand=True)
        iconrow=ttk.Frame(frame);iconrow.pack(fill='x',pady=(0,8));ttk.Label(iconrow,text='Своя иконка').pack(side='left',padx=(0,8))
        ttk.Entry(iconrow,textvariable=self.icon).pack(side='left',fill='x',expand=True,padx=(0,5));ttk.Button(iconrow,text='Файл',command=self.browse_icon).pack(side='right')
        system_menu_button(iconrow,'Системная',lambda preset:self.icon.set(preset.icon if preset else ''),automatic=True).pack(side='right',padx=(0,5))
        holder=ttk.Frame(frame);holder.pack(fill='both',expand=True);self.tree=ttk.Treeview(holder,columns=('name','target'),show='headings',selectmode='browse')
        self.tree.heading('name',text='Название');self.tree.heading('target',text='Путь / URL');self.tree.column('name',width=160);self.tree.column('target',width=300)
        scroll=ttk.Scrollbar(holder,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set);self.tree.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y')
        self.tree.bind('<Double-1>',lambda e:self.edit())
        buttons=ttk.Frame(frame);buttons.pack(fill='x',pady=(9,4))
        for label,cmd in [('+ Файл',self.add_files),('+ URL / путь',self.add),('Изменить',self.edit),('Удалить',self.remove)]:ttk.Button(buttons,text=label,command=cmd).pack(side='left',padx=(0,5))
        bottom=ttk.Frame(frame);bottom.pack(fill='x',pady=(5,0))
        ttk.Button(bottom,text='↑',command=lambda:self.move(-1)).pack(side='left',padx=(0,4));ttk.Button(bottom,text='↓',command=lambda:self.move(1)).pack(side='left')
        system_menu_button(bottom,'+ Системные',self.add_system,all_items=True).pack(side='left',padx=(6,0))
        ttk.Button(bottom,text='Сохранить',style='Accent.TButton',command=self.save).pack(side='right');ttk.Button(bottom,text='Отмена',command=self.win.destroy).pack(side='right',padx=5)
        self.win.bind('<Escape>',lambda e:self.win.destroy());self.refresh();center(self.win,parent,680,480);self.win.grab_set()
    def browse_icon(self):
        path=filedialog.askopenfilename(parent=self.win,filetypes=[('Иконки','*.png *.ico *.webp *.jpg *.exe *.dll'),('Все файлы','*.*')])
        if path:self.icon.set(path)
    def refresh(self,select=None):
        saved=self.tree.selection();self.tree.delete(*self.tree.get_children())
        for child in self.item.children:self.tree.insert('','end',iid=child.id,values=(child.name,child.target))
        target=select or (saved[0] if saved else None)
        if target and self.tree.exists(target):self.tree.selection_set(target)
    def index(self):
        sel=self.tree.selection()
        return next((i for i,c in enumerate(self.item.children) if sel and c.id==sel[0]),None)
    def add_files(self):
        paths=filedialog.askopenfilenames(parent=self.win,filetypes=[('Все файлы','*.*')])
        for path in paths:self.item.children.append(Shortcut(name=shortcut_name(path),target=path))
        self.refresh(self.item.children[-1].id if paths else None)
    def add_system(self,preset):
        added=append_presets(self.item.children,(preset.key,) if preset else tuple(p.key for p in PRESETS))
        if added:self.refresh(added[-1].id)
    def child_dialog(self,original,callback):
        dialog=ShortcutDialog(self.app,self.win,original,callback);self.win.wait_window(dialog.win)
        if self.win.winfo_exists():self.win.grab_set()
    def add(self):
        def save(child):self.item.children.append(child);self.refresh(child.id)
        self.child_dialog(None,save)
    def edit(self):
        i=self.index()
        if i is None:return
        def save(child):self.item.children[i]=child;self.refresh(child.id)
        self.child_dialog(self.item.children[i],save)
    def remove(self):
        i=self.index()
        if i is not None:self.item.children.pop(i);self.refresh()
    def move(self,shift):
        i=self.index()
        if i is not None:
            index=reorder(self.item.children,i,shift);self.refresh(self.item.children[index].id)
    def save(self):
        self.item.name=self.name.get().strip()[:128] or 'Группа';self.item.icon=self.icon.get().strip()
        if not valid_icon_reference(self.item.icon):
            messagebox.showwarning('GlasBar LU','Файл иконки группы не найден.',parent=self.win);return
        self.callback(self.item);self.win.destroy()



class ScrollPage(ttk.Frame):
    """Scrollable settings page for small displays and high Windows DPI."""
    def __init__(self,parent):
        super().__init__(parent)
        self.canvas=tk.Canvas(self,background=BG,highlightthickness=0,borderwidth=0)
        self.scroll=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.scroll.pack(side='right',fill='y');self.canvas.pack(side='left',fill='both',expand=True)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.content=ttk.Frame(self.canvas,padding=12);self.window=self.canvas.create_window((0,0),window=self.content,anchor='nw')
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(self.window,width=e.width))
        self.content.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<MouseWheel>',self.wheel)
    def wheel(self,event):self.canvas.yview_scroll(-max(-5,min(5,round(event.delta/120))),'units')


class AppearanceDialog:
    def __init__(self,app):
        self.app=app;self.win=tk.Toplevel(app.root,background=BG)
        self.win.title('GlasBar LU — Интерфейс')
        self.win.resizable(True,True);self.win.minsize(460,380)
        self.win.protocol('WM_DELETE_WINDOW',self.close);app.ui_style.register(self.win)
        cfg=app.config
        self.theme=tk.StringVar(value=THEME_NAMES[cfg.ui_theme])
        self.accent=tk.StringVar(value=cfg.ui_accent)
        self.opacity=tk.IntVar(value=cfg.ui_opacity);self.blur=tk.BooleanVar(value=cfg.ui_blur)
        shell=ttk.Frame(self.win,padding=20);shell.pack(fill='both',expand=True)
        ttk.Label(shell,text='Интерфейс',style='Title.TLabel').pack(anchor='w')
        ttk.Label(shell,text='Глобальные настройки окон GlasBar LU.\nНе меняют оформление виджетов и хотбаров.',style='Muted.TLabel').pack(anchor='w',pady=(4,13))
        page=ScrollPage(shell);page.pack(fill='both',expand=True)
        page.content.configure(padding=(0,0,8,0));p=page.content
        body=ttk.Frame(p);body.pack(fill='x');body.columnconfigure(1,weight=1)
        ttk.Label(body,text='Цветовая тема').grid(row=0,column=0,sticky='w',pady=6,padx=(0,12))
        combo=ttk.Combobox(body,textvariable=self.theme,values=list(THEME_NAMES.values()),state='readonly')
        combo.grid(row=0,column=1,columnspan=2,sticky='ew',pady=6)
        ttk.Label(body,text='Свой акцент').grid(row=1,column=0,sticky='w',pady=6)
        entry=ttk.Entry(body,textvariable=self.accent);entry.grid(row=1,column=1,sticky='ew',pady=6)
        ttk.Button(body,text='Цвет…',command=self.choose_accent).grid(row=1,column=2,padx=(6,0))
        ttk.Label(body,text='Пустое поле — акцент выбранной темы.',style='Muted.TLabel').grid(row=2,column=1,columnspan=2,sticky='w')
        self.chips=ttk.Frame(body);self.chips.grid(row=3,column=1,columnspan=2,sticky='ew',pady=(8,10))
        self.swatches=[]
        for i in range(4):
            chip=tk.Label(self.chips,width=8,height=1,text='',relief='flat');chip.pack(side='left',fill='x',expand=True,padx=(0,5));self.swatches.append(chip)
        ttk.Label(body,text='Непрозрачность').grid(row=4,column=0,sticky='w',pady=6)
        self.opacity_value=ttk.Label(body,style='Value.TLabel',width=6,anchor='e')
        self.opacity_value.grid(row=4,column=2,sticky='e')
        ModernSlider(body,self.opacity,75,100,lambda:self.opacity_value.configure(text=f'{self.opacity.get()}%')).grid(row=4,column=1,sticky='ew')
        self.opacity_value.configure(text=f'{self.opacity.get()}%')
        ttk.Checkbutton(p,text='Экспериментальное размытие Windows',variable=self.blur).pack(anchor='w',pady=(9,2))
        ttk.Label(p,text='Размытие зависит от Windows и драйвера. Непрозрачность влияет на всё окно, включая текст. Для максимальной чёткости оставь 100%.',style='Muted.TLabel',wraplength=465).pack(anchor='w',pady=(0,12))
        self.status=tk.StringVar(value='')
        footer=ttk.Frame(shell);footer.pack(side='bottom',fill='x',before=page)
        ttk.Separator(shell).pack(side='bottom',fill='x',pady=(0,10),before=page)
        ttk.Label(shell,textvariable=self.status,style='Success.TLabel').pack(side='bottom',anchor='w',pady=(0,5),before=page)
        ttk.Button(footer,text='Сбросить',command=self.reset).pack(side='left')
        ttk.Button(footer,text='Закрыть',command=self.close).pack(side='right',padx=(5,0))
        ttk.Button(footer,text='Применить',style='Accent.TButton',command=self.apply).pack(side='right')
        for var in (self.theme,self.accent,self.opacity,self.blur):var.trace_add('write',self.changed)
        self.changed()
        self.win.update_idletasks()
        a,t,c,d=native.work_area(app.root,app.root.winfo_rootx(),app.root.winfo_rooty())
        w=min(max(460,c-a-32),max(535,self.win.winfo_reqwidth(),page.content.winfo_reqwidth()+60))
        h=min(max(380,d-t-66),max(455,self.win.winfo_reqheight()-page.canvas.winfo_reqheight()+page.content.winfo_reqheight()+5))
        center(self.win,app.root,w,h)
        self.win.bind('<Escape>',lambda e:self.close())

    def theme_key(self):
        return next((k for k,v in THEME_NAMES.items() if v==self.theme.get()),'graphite')

    def changed(self,*_):
        self.status.set('')
        p=ui_palette(self.theme_key(),self.accent.get().strip())
        for chip,color in zip(self.swatches,(p.bg,p.surface,p.input,p.accent)):
            chip.configure(background=color)

    def choose_accent(self):
        p=ui_palette(self.theme_key(),self.accent.get().strip())
        _,color=colorchooser.askcolor(color=p.accent,parent=self.win,title='Акцент интерфейса')
        if color:self.accent.set(color.lower())

    def reset(self):
        self.theme.set(THEME_NAMES['graphite']);self.accent.set('');self.opacity.set(100);self.blur.set(False)

    def apply(self):
        accent=self.accent.get().strip()
        if accent and not HEX.fullmatch(accent):
            messagebox.showwarning('Интерфейс','Введите цвет в формате #RRGGBB или оставьте поле пустым.',parent=self.win);return
        if self.app.apply_ui_preferences(self.theme_key(),accent,self.opacity.get(),self.blur.get()):
            self.status.set('Изменения применены')
        else:messagebox.showerror('Интерфейс','Не удалось сохранить настройки. Изменения отменены.',parent=self.win)

    def close(self):
        self.app.appearance_dialog=None;self.win.destroy()


class Settings:
    def __init__(self,app,bar):
        self.app,self.bar=app,bar;self.fields={};self.color_swatch={};self.preview_job=None;self.preview_image=None;self.preset_images=[];self.dimension_entries={};self._profile_staging=False;self.city_search_job=None
        self.win=tk.Toplevel(app.root,background=BG);self.win.title(f'Настройки — {bar.name}')
        app.ui_style.register(self.win)
        work=native.work_area(app.root,bar.x,bar.y)
        bounds,minimum=settings_window_bounds(work,app.config.settings_width,app.config.settings_height)
        self.initial_size=(bounds.w,bounds.h);self.win.minsize(*minimum)
        self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.live=tk.BooleanVar(value=True)
        shell=ttk.Frame(self.win,padding=16);shell.pack(fill='both',expand=True)
        header=ttk.Frame(shell);header.pack(fill='x',pady=(0,5))
        title=ttk.Frame(header);title.pack(side='left',fill='x',expand=True)
        ttk.Label(title,text='Настройки виджета' if bar.is_widget else 'Настройки хотбара',style='Title.TLabel').pack(anchor='w')
        ttk.Label(title,text=bar.name,style='Muted.TLabel').pack(anchor='w',pady=(2,0))
        ttk.Button(header,text='Интерфейс…',command=app.open_appearance).pack(side='right',anchor='n')
        preview_header=ttk.Frame(shell);preview_header.pack(fill='x',pady=(9,4))
        ttk.Label(preview_header,text='Предпросмотр',style='Section.TLabel').pack(side='left')
        ttk.Label(preview_header,text='Демо-данные • прозрачность' if bar.is_widget else 'Шахматный фон показывает прозрачность',style='Muted.TLabel').pack(side='right')
        self.preview=tk.Canvas(shell,height=min(210,max(120,bounds.h//4)) if bar.is_widget else min(150,max(100,bounds.h//5)),background='#252d39',highlightthickness=0,borderwidth=0)
        self.preview.pack(fill='x',pady=(0,12));self.preview.bind('<Configure>',lambda e:self.schedule_preview())
        tabs=ttk.Notebook(shell);tabs.pack(fill='both',expand=True);self.tabs=tabs
        appearance=ScrollPage(tabs);gradient=ScrollPage(tabs);effects=ScrollPage(tabs);layout=ScrollPage(tabs);self.layout_tab=layout;desktop=ScrollPage(tabs);self.shortcuts_tab=ScrollPage(tabs) if bar.is_widget else ttk.Frame(tabs,padding=12)
        self.profile_tab=ScrollPage(tabs);tabs.add(self.profile_tab,text='Профили')
        tabs.add(appearance,text='Палитра');tabs.add(gradient,text='Градиент');tabs.add(effects,text='Эффекты');tabs.add(layout,text='Размеры');tabs.add(desktop,text='Рабочий стол');tabs.add(self.shortcuts_tab,text='Виджет' if bar.is_widget else 'Ярлыки')
        self.choices={
            'topmost':{'Только рабочий стол':False,'Поверх окон':True},
            'audio_style':{'Синусоидная волна':'wave','Столбики':'bars','Точки':'dots'},
            'process_sort':{'По загрузке CPU':'cpu','По потреблению RAM':'ram'},
            'clock_style':{'Цифровые':'digital','Аналоговые':'analog'},
            'orientation':{'Горизонтальная':'horizontal','Вертикальная':'vertical'},
            'shape':{'Скруглённая':'rounded','Прямоугольная':'square','Капсула':'pill'},
            'background_mode':{'Градиент':'gradient','Сплошной цвет':'solid'},
            'dock_edge':{'Свободное положение':'none','Верхний край':'top','Нижний край':'bottom','Левый край':'left','Правый край':'right'},
            'gradient_direction':{'↘ По диагонали':'diagonal','→ Слева направо':'horizontal','↓ Сверху вниз':'vertical','↙ Обратная диагональ':'diagonal_reverse','Свободный угол':'custom'},
        }
        if bar.is_widget:self.choices['shape'].pop('Капсула',None)
        self.build_appearance(appearance.content);self.build_gradient(gradient.content);self.build_effects(effects.content);self.build_layout(layout.content);self.build_desktop(desktop.content)
        if bar.is_widget:self.build_widget_tab(self.shortcuts_tab.content);tabs.select(self.shortcuts_tab if bar.widget_type in ('audio','clock','weather','processes','gpu') else layout)
        else:self.build_shortcut_tab();tabs.select(appearance)
        self.build_profiles(self.profile_tab.content)
        tabs.bind('<<NotebookTabChanged>>',lambda e:self.refresh_profile_preview())
        self.apply_status=tk.StringVar(value='')
        self.apply_notice=ttk.Label(shell,textvariable=self.apply_status,style='Success.TLabel')
        for var in self.fields.values():var.trace_add('write',self.field_edited)
        for display,_,_ in self.dimension_entries.values():display.trace_add('write',self.clear_apply_notice)
        footer=ttk.Frame(shell);footer.pack(side='bottom',fill='x',pady=(8,0),before=tabs)
        ttk.Separator(shell).pack(side='bottom',fill='x',pady=(5,0),before=tabs)
        self.apply_notice.pack(side='bottom',anchor='e',pady=(5,0),before=tabs)
        ttk.Checkbutton(footer,text='Предпросмотр на рабочем столе',variable=self.live,command=self.toggle_live).pack(side='left')
        ttk.Button(footer,text='Закрыть / отменить',command=self.close).pack(side='right',padx=(8,0))
        ttk.Button(footer,text='Применить',style='Accent.TButton',command=self.apply).pack(side='right')
        # Use the widget's screen and its actual work area. For decorated
        # Windows windows move the outer frame without overriding client size.
        self.win.geometry(f'{bounds.w}x{bounds.h}')
        self.win.update_idletasks()
        if native.IS_WINDOWS:native.SetWindowPos(native.hwnd(self.win),None,bounds.x,bounds.y,0,0,0x0010|0x0004|0x0001)
        else:self.win.geometry(f'{bounds.w}x{bounds.h}{bounds.x:+d}{bounds.y:+d}')
        self.schedule_preview()

    def choice(self,parent,row,key,label):
        v=tk.StringVar(value=next(k for k,val in self.choices[key].items() if val==getattr(self.bar,key)));self.fields[key]=v
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky='w',pady=4,padx=(0,8))
        ttk.Combobox(parent,textvariable=v,values=list(self.choices[key]),state='readonly',width=20).grid(row=row,column=1,columnspan=2,sticky='ew',pady=4)

    def color_row(self,parent,row,key,label):
        v=tk.StringVar(value=getattr(self.bar,key));self.fields[key]=v
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky='w',pady=4,padx=(0,8))
        entry=ttk.Entry(parent,textvariable=v,width=12);entry.grid(row=row,column=1,sticky='ew',pady=4,padx=(0,5))
        swatch=tk.Label(parent,text='●',width=3,background=v.get(),foreground=contrasting_text(v.get()),cursor='hand2',relief='flat',pady=4)
        swatch.grid(row=row,column=2,sticky='ew');swatch.bind('<Button-1>',lambda e:self.choose_color(key));self.color_swatch[key]=swatch
        v.trace_add('write',lambda *_:self.update_swatch(key))

    def slider(self,parent,row,key,label,low,high,suffix=''):
        v=tk.IntVar(value=getattr(self.bar,key));self.fields[key]=v
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky='w',pady=3,padx=(0,10))
        value=ttk.Label(parent,text=f'{v.get()}{suffix}',style='Value.TLabel',width=6,anchor='e');value.grid(row=row,column=2,sticky='e')
        control=ModernSlider(parent,v,low,high,lambda:value.configure(text=f'{v.get()}{suffix}'))
        control.grid(row=row,column=1,sticky='ew',pady=2)

    def dimension(self,parent,row,key,label,low,high):
        v=tk.IntVar(value=getattr(self.bar,key));self.fields[key]=v
        display=tk.StringVar(value=str(v.get()));self.dimension_entries[key]=(display,low,high)
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky='w',pady=3,padx=(0,8))
        ModernSlider(parent,v,low,high).grid(row=row,column=1,sticky='ew',pady=2)
        holder=ttk.Frame(parent);holder.grid(row=row,column=2,sticky='e',padx=(5,0))
        validate=(self.win.register(lambda value: value=='' or (value.isdigit() and len(value)<=4)),'%P')
        entry=ttk.Entry(holder,textvariable=display,width=5,justify='right',validate='key',validatecommand=validate)
        entry.pack(side='left');ttk.Label(holder,text='px',style='Muted.TLabel').pack(side='left',padx=(3,0))
        entry.bind('<Return>',lambda e:self.commit_dimension(key))
        entry.bind('<FocusOut>',lambda e:self.commit_dimension(key))
        v.trace_add('write',lambda *_:display.set(str(v.get())))

    def commit_dimension(self,key):
        display,low,high=self.dimension_entries[key];v=self.fields[key]
        n=integer(display.get(),v.get(),low,high)
        if n!=v.get():v.set(n)
        display.set(str(n))
        return 'break'

    def sync_widget_size(self,w,h):
        for key,value in (('widget_width',w),('widget_height',h)):
            if key in self.fields:
                self.fields[key].set(value)
                if key in self.dimension_entries:self.dimension_entries[key][0].set(str(value))

    def size_preset(self,w,h):
        self.sync_widget_size(w,h);self.schedule_preview()

    def build_appearance(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        ttk.Label(page,text='Готовые палитры',style='Section.TLabel').grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,5))
        presets=ttk.Frame(page);presets.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(0,13))
        for i,palette in enumerate(renderer.PALETTES):
            title,start,end,frame,hover,direction=palette
            sw=renderer.gradient_rgb(96,22,start,end,direction).convert('RGBA')
            sw.putalpha(renderer.round_mask(96,22,6))
            photo=ImageTk.PhotoImage(sw,master=self.win);self.preset_images.append(photo)
            b=ttk.Button(presets,image=photo,text=title,compound='top',style='Swatch.TButton',command=lambda p=palette:self.apply_preset(p))
            b.grid(row=0,column=i,sticky='ew',padx=(0,5) if i<5 else 0);presets.columnconfigure(i,weight=1)
        left=ttk.Frame(page);left.grid(row=2,column=0,sticky='nsew',padx=(0,14));left.columnconfigure(1,weight=1)
        right=ttk.Frame(page);right.grid(row=2,column=1,sticky='nsew',padx=(14,0));right.columnconfigure(1,weight=1)
        ttk.Label(left,text='Цвет и градиент',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,6))
        self.choice(left,1,'background_mode','Тип фона')
        self.choice(left,2,'gradient_direction','Направление')
        self.color_row(left,3,'background','Цвет 1 / фон')
        self.color_row(left,4,'background_end','Цвет 2')
        self.color_row(left,5,'border','Цвет рамки')
        if not self.bar.is_widget:self.color_row(left,6,'hover','Наведение')
        ttk.Label(left,text='Укажи HEX или нажми на цвет.',style='Muted.TLabel').grid(row=7,column=0,columnspan=3,sticky='w',pady=(6,0))
        ttk.Label(right,text='Прозрачность и эффекты',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,6))
        self.slider(right,1,'opacity','Фон',0,100,'%')
        self.slider(right,2,'border_opacity','Рамка',0,100,'%')
        if not self.bar.is_widget:self.slider(right,3,'hover_opacity','Наведение',0,100,'%')
        self.slider(right,4,'highlight','Стеклянный блик',0,40,'%')
        ttk.Label(right,text='Показатели не теряют читаемость при изменении прозрачности фона.' if self.bar.is_widget else 'Иконки не меняют прозрачность вместе с фоном. Блик не изменяет альфа-канал.',style='Muted.TLabel',wraplength=300).grid(row=5,column=0,columnspan=3,sticky='w',pady=(12,0))
        ttk.Button(right,text='Сделать фон прозрачным',command=lambda:self.fields['opacity'].set(0)).grid(row=6,column=0,columnspan=3,sticky='ew',pady=(10,0))

    def check(self,parent,row,key,label):
        var=tk.BooleanVar(value=getattr(self.bar,key));self.fields[key]=var
        ttk.Checkbutton(parent,text=label,variable=var).grid(row=row,column=0,columnspan=3,sticky='w',pady=3)

    def build_gradient(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        left=ttk.Frame(page);left.grid(row=0,column=0,sticky='nsew',padx=(0,12));left.columnconfigure(1,weight=1)
        right=ttk.Frame(page);right.grid(row=0,column=1,sticky='nsew',padx=(12,0));right.columnconfigure(1,weight=1)
        ttk.Label(left,text='Трёхцветный градиент',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,8))
        self.check(left,1,'gradient_three','Добавить средний цвет')
        self.fields['gradient_three'].trace_add('write',lambda *_:self.fields['background_mode'].set('Градиент') if self.fields['gradient_three'].get() and not self._profile_staging else None)
        self.color_row(left,2,'background_middle','Цвет середины')
        self.slider(left,3,'gradient_midpoint','Положение',5,95,'%')
        ttk.Label(left,text='Начальный и конечный цвета находятся на вкладке «Палитра».',style='Muted.TLabel',wraplength=300).grid(row=4,column=0,columnspan=3,sticky='w',pady=(12,4))
        ttk.Button(left,text='Применить Aurora 3',style='Accent.TButton',command=self.gradient_preset).grid(row=5,column=0,columnspan=3,sticky='ew',pady=(8,0))
        ttk.Label(right,text='Произвольный угол',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,8))
        self.slider(right,1,'gradient_angle','Направление',0,359,'°')
        self.fields['gradient_angle'].trace_add('write',lambda *_:self.use_custom_angle() if not self._profile_staging else None)
        ttk.Button(right,text='Включить свободный угол',command=self.use_custom_angle).grid(row=2,column=0,columnspan=3,sticky='ew',pady=(10,0))
        ttk.Label(right,text='0° — слева направо, 90° — сверху вниз, 180° — справа налево. Ползунок меняет угол при включённом свободном направлении.',style='Muted.TLabel',wraplength=300).grid(row=3,column=0,columnspan=3,sticky='w',pady=(12,0))
        quick=ttk.Frame(right);quick.grid(row=4,column=0,columnspan=3,sticky='ew',pady=12)
        for angle in (0,45,90,135,180):
            ttk.Button(quick,text=f'{angle}°',command=lambda a=angle:self.set_angle(a),style='Swatch.TButton').pack(side='left',padx=(0,4))

    def use_custom_angle(self):self.fields['gradient_direction'].set('Свободный угол');self.fields['background_mode'].set('Градиент')
    def set_angle(self,angle):self.use_custom_angle();self.fields['gradient_angle'].set(angle)
    def gradient_preset(self):
        self.fields['background'].set('#322459');self.fields['background_middle'].set('#166477');self.fields['background_end'].set('#3e235b')
        self.fields['gradient_three'].set(True);self.fields['gradient_midpoint'].set(46);self.set_angle(28)

    def build_effects(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        top=ttk.Frame(page);top.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,9))
        ttk.Label(top,text='Пресеты эффектов',style='Section.TLabel').pack(side='left',padx=(0,12))
        for label,mode in [('Мягкая тень','soft'),('Неон','neon'),('Минимализм','none')]:
            ttk.Button(top,text=label,style='Swatch.TButton',command=lambda m=mode:self.effect_preset(m)).pack(side='left',padx=4)
        left=ttk.Frame(page);left.grid(row=1,column=0,sticky='nsew',padx=(0,12));left.columnconfigure(1,weight=1)
        right=ttk.Frame(page);right.grid(row=1,column=1,sticky='nsew',padx=(12,0));right.columnconfigure(1,weight=1)
        ttk.Label(left,text='Мягкая тень',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w')
        self.check(left,1,'shadow_enabled','Включить тень');self.color_row(left,2,'shadow_color','Цвет тени')
        self.slider(left,3,'shadow_opacity','Интенсивность',0,100,'%');self.slider(left,4,'shadow_blur','Мягкость',1,24,' px');self.slider(left,5,'shadow_offset','Смещение вниз',0,18,' px')
        ttk.Label(left,text='Матовое стекло Windows',style='Section.TLabel').grid(row=6,column=0,columnspan=3,sticky='w',pady=(9,0))
        self.check(left,7,'native_blur','Размытие (экспериментально)')
        ttk.Label(left,text='Может игнорироваться Windows. Не захватывает экран; обычная прозрачность остаётся резервом.',style='Muted.TLabel',wraplength=300).grid(row=8,column=0,columnspan=3,sticky='w',pady=(3,0))
        ttk.Label(right,text='Свечение рамки',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w')
        self.check(right,1,'glow_enabled','Включить свечение');self.color_row(right,2,'glow_color','Цвет свечения')
        self.slider(right,3,'glow_opacity','Интенсивность',0,100,'%');self.slider(right,4,'glow_radius','Радиус',1,24,' px')
        if not self.bar.is_widget:
            ttk.Label(right,text='Анимация иконок',style='Section.TLabel').grid(row=5,column=0,columnspan=3,sticky='w',pady=(9,0))
            self.check(right,6,'hover_animation','Плавное увеличение / затухание')
            self.slider(right,7,'hover_scale','Увеличение',0,35,'%');self.slider(right,8,'hover_duration','Длительность',80,450,' ms')

    def effect_preset(self,mode):
        vals={'shadow_enabled':mode!='none','glow_enabled':mode=='neon','hover_animation':mode!='none','native_blur':False}
        if mode=='soft':vals.update(shadow_opacity=45,shadow_blur=10,shadow_offset=6,hover_duration=180,hover_scale=15)
        elif mode=='neon':vals.update(shadow_opacity=40,shadow_blur=9,shadow_offset=4,glow_opacity=62,glow_radius=9,glow_color=self.fields['border'].get() if HEX.fullmatch(self.fields['border'].get()) else '#77e0d0',hover_duration=160,hover_scale=20)
        for k,v in vals.items():
            if k in self.fields:self.fields[k].set(v)

    def build_layout(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        left=ttk.Frame(page);left.grid(row=0,column=0,sticky='nsew',padx=(0,14));left.columnconfigure(1,weight=1)
        right=ttk.Frame(page);right.grid(row=0,column=1,sticky='nsew',padx=(14,0));right.columnconfigure(1,weight=1)
        ttk.Label(left,text='Геометрия',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,6))
        self.fields['name']=tk.StringVar(value=self.bar.name)
        ttk.Label(left,text='Имя панели').grid(row=1,column=0,sticky='w',pady=4,padx=(0,8))
        ttk.Entry(left,textvariable=self.fields['name']).grid(row=1,column=1,columnspan=2,sticky='ew',pady=4)
        if not self.bar.is_widget:self.choice(left,2,'orientation','Ориентация')
        self.choice(left,3,'shape','Форма')
        self.slider(left,4,'radius','Скругление',0,60,' px')
        self.slider(left,5,'border_width','Толщина рамки',0,5,' px')
        ttk.Label(right,text='Размеры и поведение' if self.bar.is_widget else 'Иконки и поведение',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,6))
        if self.bar.is_widget:
            self.dimension(right,1,'widget_width','Ширина',WIDGET_MIN_WIDTH,WIDGET_MAX_WIDTH)
            self.dimension(right,2,'widget_height','Высота',WIDGET_MIN_HEIGHT,WIDGET_MAX_HEIGHT)
        else:
            self.slider(right,1,'icon_size','Размер иконок',24,128,' px')
            self.slider(right,2,'spacing','Интервал',0,40,' px')
        self.slider(right,3,'padding','Отступы',4,36,' px')
        checks=[('locked','Заблокировать перемещение и размер' if self.bar.is_widget else 'Заблокировать положение')]
        if not self.bar.is_widget:checks.append(('labels','Показывать подписи'))
        for row,(key,label) in enumerate(checks,4):
            self.fields[key]=tk.BooleanVar(value=getattr(self.bar,key));ttk.Checkbutton(right,text=label,variable=self.fields[key]).grid(row=row,column=0,columnspan=3,sticky='w',pady=3)
        if not self.bar.is_widget:
            self.check(right,6,'label_custom_color','Свой цвет подписей')
            self.color_row(right,7,'label_color','Цвет подписей')
            self.slider(right,8,'label_font_size','Размер текста',8,14,' px')
        if self.bar.is_widget:
            presets=ttk.Frame(right);presets.grid(row=6,column=0,columnspan=3,sticky='ew',pady=(9,4))
            standard=new_widget(self.bar.widget_type)
            for title,w,h in [('Компактный',260,150),('Стандартный',standard.widget_width,standard.widget_height),('Большой',640,340)]:
                ttk.Button(presets,text=title,style='Swatch.TButton',command=lambda w=w,h=h:self.size_preset(w,h)).pack(side='left',padx=(0,5))
            ttk.Label(right,text='На рабочем столе потяни за край или угловую ручку. Размер сохранится после отпускания мыши. Можно также ввести точные значения здесь.',style='Muted.TLabel',wraplength=365).grid(row=7,column=0,columnspan=3,sticky='w',pady=(8,0))

    def build_desktop(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        layer=ttk.Frame(page);layer.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,16));layer.columnconfigure(1,weight=1)
        ttk.Label(layer,text='Размещение окон',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,7))
        self.choice(layer,1,'topmost','Режим')
        ttk.Label(layer,text='Рабочий стол — за окнами приложений. Поверх окон — панель остаётся видимой над обычными окнами. Настройка применяется отдельно к каждой панели и ручке автоскрытия.',style='Muted.TLabel',wraplength=650).grid(row=2,column=0,columnspan=3,sticky='w',pady=(5,0))
        left=ttk.Frame(page);left.grid(row=1,column=0,sticky='nsew',padx=(0,12));left.columnconfigure(1,weight=1)
        right=ttk.Frame(page);right.grid(row=1,column=1,sticky='nsew',padx=(12,0));right.columnconfigure(1,weight=1)
        ttk.Label(left,text='Магнитное выравнивание',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,7))
        self.check(left,1,'snap_edges','Привязка при переносе к границам экрана')
        self.check(left,2,'snap_panels','Выравнивание относительно других панелей')
        self.slider(left,3,'snap_distance','Дистанция',0,40,' px');self.slider(left,4,'panel_gap','Зазор между',0,40,' px')
        ttk.Label(left,text='Магниты учитывают границы рабочей области монитора и не включают тень/свечение.',style='Muted.TLabel',wraplength=310).grid(row=5,column=0,columnspan=3,sticky='w',pady=(8,0))
        ttk.Label(right,text='Привязка и автоскрытие',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,7))
        self.choice(right,1,'dock_edge','Край экрана');self.check(right,2,'auto_hide','Автоматически скрывать панель')
        self.slider(right,3,'hide_delay','Задержка',250,4000,' ms');self.slider(right,4,'reveal_size','Ручка у края',4,14,' px')
        ttk.Label(right,text='При автоскрытии останется небольшая видимая ручка. Наведение возвращает панель. Если край не указан, при применении выбирается ближайший.',style='Muted.TLabel',wraplength=310).grid(row=5,column=0,columnspan=3,sticky='w',pady=(8,0))
        if not self.bar.is_widget:
            ttk.Label(left,text='Разделители',style='Section.TLabel').grid(row=6,column=0,columnspan=3,sticky='w',pady=(14,4))
            self.slider(left,7,'separator_size','Ширина',4,28,' px');self.slider(left,8,'separator_opacity','Непрозрачность',0,100,'%')

    def build_profiles(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        ttk.Label(page,text='Коллекция оформления',style='Section.TLabel').grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,7))
        left=ttk.Frame(page);left.grid(row=1,column=0,sticky='nsew',padx=(0,12));left.columnconfigure(0,weight=1)
        right=ttk.Frame(page);right.grid(row=1,column=1,sticky='nsew',padx=(12,0));right.columnconfigure(0,weight=1)
        self.profile_tree=ttk.Treeview(left,columns=('type',),show='tree headings',height=7,selectmode='browse')
        self.profile_tree.heading('#0',text='Название');self.profile_tree.heading('type',text='Тип')
        self.profile_tree.column('#0',width=190,minwidth=130);self.profile_tree.column('type',width=90,minwidth=75,anchor='center')
        self.profile_tree.grid(row=0,column=0,sticky='nsew')
        scroll=ttk.Scrollbar(left,orient='vertical',command=self.profile_tree.yview);scroll.grid(row=0,column=1,sticky='ns')
        self.profile_tree.configure(yscrollcommand=scroll.set)
        self.profile_tree.bind('<<TreeviewSelect>>',lambda e:self.refresh_profile_preview())
        self.profile_tree.bind('<Double-1>',lambda e:self.stage_selected_profile())
        controls=ttk.Frame(left);controls.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(9,0))
        ttk.Button(controls,text='Сохранить текущий стиль',command=self.save_current_profile).pack(side='left',padx=(0,5))
        ttk.Button(controls,text='Копия',command=self.copy_profile).pack(side='left')
        management=ttk.Frame(left);management.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(6,0))
        ttk.Button(management,text='Переименовать',command=self.rename_profile).pack(side='left',padx=(0,5))
        ttk.Button(management,text='Обновить',command=self.update_profile).pack(side='left',padx=(0,5))
        ttk.Button(management,text='Удалить',command=self.delete_profile).pack(side='left')
        files=ttk.Frame(left);files.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(6,0))
        ttk.Button(files,text='Импорт',command=self.import_profile_file).pack(side='left',padx=(0,5))
        ttk.Button(files,text='Экспорт',command=self.export_profile_file).pack(side='left',padx=(0,5))
        ttk.Button(files,text='Экспорт всех моих',command=lambda:self.export_profile_file(True)).pack(side='left')
        ttk.Label(right,text='Предпросмотр выбранного профиля',style='Section.TLabel').grid(row=0,column=0,sticky='w',pady=(0,4))
        self.profile_image=tk.Label(right,background='#252d39',borderwidth=0);self.profile_image.grid(row=1,column=0,sticky='ew')
        self.profile_scope=tk.StringVar(value='Всё оформление')
        combo=ttk.Combobox(right,textvariable=self.profile_scope,values=list(profiles.SCOPE_NAMES),state='readonly')
        combo.grid(row=2,column=0,sticky='ew',pady=(8,4));combo.bind('<<ComboboxSelected>>',lambda e:self.refresh_profile_preview())
        ttk.Button(right,text='Выбрать для этой панели',style='Accent.TButton',command=self.stage_selected_profile).grid(row=3,column=0,sticky='ew',pady=4)
        ttk.Button(right,text='Применить ко всем панелям',command=self.apply_selected_profile_all).grid(row=4,column=0,sticky='ew',pady=4)
        defaults=ttk.Frame(right);defaults.grid(row=5,column=0,sticky='ew',pady=(4,0))
        ttk.Button(defaults,text='Для новых панелей',command=self.set_selected_default).pack(side='left',padx=(0,5))
        ttk.Button(defaults,text='Сбросить',command=lambda:self.app.set_default_profile('')).pack(side='left')
        self.profile_default=tk.StringVar()
        ttk.Label(right,textvariable=self.profile_default,style='Muted.TLabel',wraplength=365).grid(row=6,column=0,sticky='w',pady=(4,0))
        self.profile_status=tk.StringVar(value='Выбранный стиль не изменяет ярлыки, источники данных и настройки рабочего стола.')
        ttk.Label(right,textvariable=self.profile_status,style='Muted.TLabel',wraplength=365).grid(row=7,column=0,sticky='w',pady=(6,0))
        # Stack columns on narrow displays; ScrollPage provides vertical
        # scrolling, so the profile actions remain reachable.
        narrow=[None]
        def reflow(event):
            compact=event.width<780
            if compact==narrow[0]:return
            narrow[0]=compact
            if compact:
                left.grid_configure(row=1,column=0,columnspan=2,padx=0)
                right.grid_configure(row=2,column=0,columnspan=2,padx=0,pady=(14,0))
            else:
                left.grid_configure(row=1,column=0,columnspan=1,padx=(0,12))
                right.grid_configure(row=1,column=1,columnspan=1,padx=(12,0),pady=0)
        page.bind('<Configure>',reflow,add='+')
        self.profile_rows={};self.profile_swatches=[];self.profile_photo=None
        self.refresh_profile_list()

    def refresh_profile_list(self,select=None):
        previous=self.profile_tree.selection()
        self.profile_tree.delete(*self.profile_tree.get_children())
        self.profile_rows={};self.profile_swatches=[]
        for p in profiles.builtin_profiles()+self.app.config.profiles:
            ident=p['id'];self.profile_rows[ident]=p
            b=profiles.styled_bar(self.bar,p,'all')
            image=renderer.checkerboard(38,17,5)
            image.alpha_composite(renderer.background_layer(b,38,17))
            photo=ImageTk.PhotoImage(image,master=self.win);self.profile_swatches.append(photo)
            self.profile_tree.insert('','end',iid=ident,text=p['name'],image=photo,values=('Встроенный' if ident.startswith('builtin:') else 'Мой',))
        default=self.profile_rows.get(self.app.config.default_profile_id)
        self.profile_default.set('Для новых: '+(default['name'] if default else 'стандартное оформление'))
        target=select or (previous[0] if previous else None)
        if target and self.profile_tree.exists(target):self.profile_tree.selection_set(target)
        elif self.profile_rows:self.profile_tree.selection_set(next(iter(self.profile_rows)))
        self.refresh_profile_preview()

    def focus_profile(self,ident):
        if self.profile_tree.exists(ident):
            self.profile_tree.selection_set(ident);self.profile_tree.see(ident)

    def selected_profile(self):
        rows=self.profile_tree.selection()
        return self.profile_rows.get(rows[0]) if rows else None

    def selected_scope(self):
        return profiles.SCOPE_NAMES.get(self.profile_scope.get(),'all')

    def refresh_profile_preview(self):
        if not hasattr(self,'profile_tree') or self.tabs.select()!=str(self.profile_tab):return
        p=self.selected_profile()
        if not p:return
        try:
            draft=profiles.styled_bar(self.draft(),p,self.selected_scope())
            self.profile_photo=ImageTk.PhotoImage(renderer.preview_panel(draft,320,135),master=self.win)
            self.profile_image.configure(image=self.profile_photo)
        except (ValueError,tk.TclError):pass

    def stage_style(self,patch):
        # Skip the interactive gradient callbacks during a multi-field update.
        # A profile with a solid background and a stored angle must stay solid.
        self._profile_staging=True
        try:
            for k,v in patch.items():
                if k not in self.fields:continue
                if k in self.choices:v=next(label for label,value in self.choices[k].items() if value==v)
                self.fields[k].set(v)
        finally:self._profile_staging=False
        self.schedule_preview()

    def stage_selected_profile(self):
        p=self.selected_profile()
        if not p:return
        self.stage_style(profiles.style_patch(self.bar,p,self.selected_scope()))
        self.profile_status.set(f'«{p["name"]}» выбран. Нажми «Применить» внизу, чтобы сохранить оформление этой панели.')

    def save_current_profile(self):
        name=simpledialog.askstring('Новый профиль','Название профиля:',parent=self.win)
        if name is None:return
        try:
            draft=self.draft(strict=True)
            rows,p=profiles.add_profile(self.app.config.profiles,profiles.make_profile(name,draft))
            if self.app.replace_profiles(rows):
                self.focus_profile(p['id'])
                self.profile_status.set(f'Профиль «{p["name"]}» сохранён. Оформление панели пока не изменено.')
        except (ValueError,tk.TclError) as exc:messagebox.showwarning('GlasBar LU',str(exc),parent=self.win)

    def copy_profile(self):
        p=self.selected_profile()
        if not p:return
        try:
            rows,added=profiles.add_profile(self.app.config.profiles,{'id':uid(),'name':p['name'],'style':dict(p['style'])})
            if self.app.replace_profiles(rows):self.focus_profile(added['id'])
        except ValueError as exc:messagebox.showwarning('GlasBar LU',str(exc),parent=self.win)

    def custom_profile(self):
        p=self.selected_profile()
        if not p or p['id'].startswith('builtin:'):
            self.profile_status.set('Встроенные темы нельзя изменять. Сначала создай копию.')
            return None
        return p

    def rename_profile(self):
        p=self.custom_profile()
        if not p:return
        name=simpledialog.askstring('Переименовать профиль','Новое название:',initialvalue=p['name'],parent=self.win)
        if name is None:return
        name=profiles.clean_name(name)
        if not name:return
        others=[v for v in self.app.config.profiles if v['id']!=p['id']]
        name=profiles.unique_name(name,others)
        rows=[dict(v,name=name) if v['id']==p['id'] else v for v in self.app.config.profiles]
        if self.app.replace_profiles(rows):self.focus_profile(p['id'])

    def update_profile(self):
        p=self.custom_profile()
        if not p or not messagebox.askyesno('Обновить профиль',f'Заменить оформление профиля «{p["name"]}» текущим стилем из настроек? Уже настроенные панели не изменятся.',parent=self.win):return
        try:
            draft=self.draft(strict=True)
            rows=[dict(v,style=profiles.style_snapshot(draft)) if v['id']==p['id'] else v for v in self.app.config.profiles]
            if self.app.replace_profiles(rows):
                self.focus_profile(p['id']);self.profile_status.set('Профиль обновлён.')
        except (ValueError,tk.TclError) as exc:messagebox.showwarning('GlasBar LU',str(exc),parent=self.win)

    def set_selected_default(self):
        p=self.selected_profile()
        if p and self.app.set_default_profile(p['id']):
            self.profile_status.set('Полный профиль будет использоваться при создании новых панелей. Существующие панели не изменены.')

    def delete_profile(self):
        p=self.custom_profile()
        if p and messagebox.askyesno('Удалить профиль',f'Удалить «{p["name"]}» из коллекции? Настроенные панели не изменятся.',parent=self.win):
            if self.app.replace_profiles([v for v in self.app.config.profiles if v['id']!=p['id']]):
                self.profile_status.set('Профиль удалён. Оформление панелей сохранено.')

    def import_profile_file(self):
        filename=filedialog.askopenfilename(parent=self.win,filetypes=[('Профили JSON','*.json')])
        if not filename:return
        try:
            rows,added=profiles.import_profiles(filename,self.app.config.profiles)
            if self.app.replace_profiles(rows):
                self.focus_profile(added[0]['id'])
                self.profile_status.set(f'Импортировано профилей: {len(added)}. Прежняя коллекция сохранена.')
        except (OSError,ValueError) as exc:messagebox.showerror('Ошибка импорта',str(exc),parent=self.win)

    def export_profile_file(self,all_custom=False):
        p=self.selected_profile()
        rows=self.app.config.profiles if all_custom else ([p] if p else [])
        if not rows:
            self.profile_status.set('Нет профилей для экспорта.');return
        filename=filedialog.asksaveasfilename(parent=self.win,defaultextension='.json',initialfile='GlasBar_LU_profiles.json' if all_custom else 'GlasBar_LU_profile.json',filetypes=[('Профиль JSON','*.json')])
        if not filename:return
        try:profiles.export_profiles(filename,rows);self.profile_status.set('Профиль экспортирован без ярлыков и данных панелей.')
        except (OSError,ValueError) as exc:messagebox.showerror('Ошибка экспорта',str(exc),parent=self.win)

    def apply_selected_profile_all(self):
        p=self.selected_profile()
        if not p:return
        n=len(self.app.config.bars)
        if not messagebox.askyesno('Оформление всех панелей',f'Применить «{p["name"]}» ({self.profile_scope.get()}) ко всем {n} панелям, включая скрытые? Выбранные поля оформления в открытых настройках будут заменены. Остальные настройки останутся прежними.',parent=self.win):return
        if self.app.apply_profile_all(p,self.selected_scope()):
            self.profile_status.set(f'«{p["name"]}» применён ко всем панелям.')

    def apply_preset(self,palette):
        title,start,end,frame,hover,direction=palette
        for key,val in {'background':start,'background_end':end,'border':frame,'hover':hover,
                        'background_mode':'gradient','gradient_direction':direction,'gradient_three':False}.items():
            if key in self.choices:val=next(k for k,v in self.choices[key].items() if v==val)
            if key in self.fields:self.fields[key].set(val)
        self.schedule_preview()

    def choose_color(self,key):
        current=self.fields[key].get()
        if not HEX.fullmatch(current):current=getattr(self.bar,key)
        _,selected=colorchooser.askcolor(color=current,parent=self.win,title='Цвет панели')
        if selected:self.fields[key].set(selected.lower())

    def update_swatch(self,key):
        value=self.fields[key].get()
        if HEX.fullmatch(value):self.color_swatch[key].configure(background=value,foreground=contrasting_text(value))

    def draft(self,strict=False):
        if strict:
            for key in self.dimension_entries:self.commit_dimension(key)
        b=copy.copy(self.bar)
        for key,var in self.fields.items():
            val=var.get()
            if key in self.choices:val=self.choices[key][val]
            elif key in ('background','background_end','background_middle','border','hover','shadow_color','glow_color','widget_text','widget_accent','widget_secondary','label_color'):
                if not HEX.fullmatch(val):
                    if strict:raise ValueError('Цвет должен быть в формате #RRGGBB.')
                    val=getattr(self.bar,key)
                else:val=val.lower()
            elif key=='name':val=val.strip()[:128] or 'Новая панель'
            elif key=='widget_disk':val=val.strip()[:512]
            elif key=='widget_network':val=val.strip()[:128]
            setattr(b,key,val)
        if b.is_widget:
            work=native.work_area(self.app.root,b.x,b.y)
            b.widget_width,b.widget_height=fit_widget_size(b.widget_width,b.widget_height,work)
        return b

    def clear_apply_notice(self,*_):
        self.apply_status.set('')

    def field_edited(self,*_):
        self.clear_apply_notice()
        self.schedule_preview()

    def schedule_preview(self):
        if self._profile_staging:return
        if self.preview_job is not None:
            try:self.win.after_cancel(self.preview_job)
            except tk.TclError:pass
        self.preview_job=self.win.after(85,self.refresh_preview)

    def refresh_preview(self):
        self.preview_job=None
        if not self.win.winfo_exists():return
        try:
            width=max(250,self.preview.winfo_width());height=max(80,self.preview.winfo_height())
            draft=self.draft()
            self.preview_image=ImageTk.PhotoImage(renderer.preview_panel(draft,width,height),master=self.preview)
            self.preview.delete('all');self.preview.create_image(0,0,image=self.preview_image,anchor='nw')
            panel=self.app.panels.get(self.bar.id)
            if self.live.get() and panel:panel.preview(draft)
        except (ValueError,tk.TclError):pass

    def toggle_live(self):
        panel=self.app.panels.get(self.bar.id)
        if panel and not self.live.get():panel.restore_preview()
        self.schedule_preview()

    def apply(self):
        self.clear_apply_notice()
        try:edited=self.draft(strict=True)
        except (ValueError,tk.TclError) as exc:messagebox.showwarning('GlasBar LU',str(exc),parent=self.win);return
        if edited.is_widget:self.sync_widget_size(edited.widget_width,edited.widget_height)
        if edited.auto_hide and edited.dock_edge=='none':
            w,h,_=panel_layout(edited);work=native.work_area(self.app.root,edited.x,edited.y,w,h)
            edited.dock_edge=nearest_edge(Rect(edited.x,edited.y,w,h),work,edited.orientation)
            self.fields['dock_edge'].set(next(k for k,v in self.choices['dock_edge'].items() if v==edited.dock_edge))
        success=self.app.apply_bar_settings(self.bar,edited,self.fields)
        self.win.title(f'Настройки — {self.bar.name}')
        self.schedule_preview()
        self.apply_notice.configure(style='Success.TLabel' if success else 'Error.TLabel')
        self.apply_status.set('Изменения применены' if success else 'Не удалось сохранить изменения. Повтори попытку.')

    def build_widget_tab(self,page):
        page.columnconfigure(0,weight=1);page.columnconfigure(1,weight=1)
        left=ttk.Frame(page);left.grid(row=0,column=0,sticky='nsew',padx=(0,12));left.columnconfigure(1,weight=1)
        right=ttk.Frame(page);right.grid(row=0,column=1,sticky='nsew',padx=(12,0));right.columnconfigure(1,weight=1)
        ttk.Label(left,text=WIDGET_NAMES[self.bar.widget_type],style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,7))
        kind=self.bar.widget_type
        if kind in MONITOR_WIDGET_TYPES:self.slider(left,1,'widget_interval','Обновление',1,10,' с')
        if kind in ('cpu','network'):self.slider(left,2,'widget_history','История',15,120,' с')
        if kind=='audio':
            self.choice(left,1,'audio_style','Вид графика')
            self.slider(left,2,'audio_gain','Чувствительность',25,300,'%')
            self.slider(left,3,'audio_fps','Частота кадров',10,30,' FPS')
            self.slider(left,4,'audio_bands','Полосы спектра',12,48)
            ttk.Button(left,text='Переподключить звук',command=self.app.audio.restart).grid(row=5,column=0,columnspan=3,sticky='ew',pady=4)
            note='Звук устройства вывода Windows (WASAPI). Полосы влияют на столбики и точки; чувствительность не меняет громкость звука.'
        elif kind=='clock':
            self.choice(left,1,'clock_style','Вид часов')
            self.check(left,2,'clock_seconds','Показывать секунды')
            self.check(left,3,'clock_date','Показывать дату')
            self.check(left,4,'clock_24h','24-часовой формат (цифры)')
            self.check(left,5,'clock_numbers','Цифры на циферблате')
            note='Местное системное время. Формат 12/24 ч применяется к цифровому отображению.'
        elif kind=='gpu':
            self.check(left,2,'widget_gpu_auto','Автоматически выбирать видеокарту')
            self.slider(left,3,'widget_gpu','Ручной индекс GPU',0,15)
            reading=self.app.monitor.reading(key_for(self.bar))
            detected=tuple(reading.current.values.get('adapters',())) if reading else ()
            if detected:
                ttk.Label(left,text=' • '.join(f'{i}: {name}' for i,name in enumerate(detected)),wraplength=310,style='Muted.TLabel').grid(row=4,column=0,columnspan=3,sticky='w',pady=4)
            note='DXGI определяет NVIDIA, AMD и Intel. Автовыбор предпочитает GPU с большей выделенной памятью. Ручной индекс применяется при отключении автовыбора. Температура доступна при наличии NVML.'
        elif kind=='weather':
            for field in ('weather_city','weather_lat','weather_lon'):
                self.fields[field]=tk.StringVar(value=getattr(self.bar,field))
            ttk.Label(left,text='Город').grid(row=1,column=0,sticky='w')
            ttk.Entry(left,textvariable=self.fields['weather_city'],state='readonly').grid(row=1,column=1,columnspan=2,sticky='ew',pady=3)
            self.city_query=tk.StringVar()
            ttk.Entry(left,textvariable=self.city_query).grid(row=2,column=0,columnspan=2,sticky='ew',pady=4)
            self.city_button=ttk.Button(left,text='Найти',command=self.find_city);self.city_button.grid(row=2,column=2,sticky='ew',padx=(3,0))
            self.city_results=ttk.Combobox(left,state='readonly',width=22);self.city_results.grid(row=3,column=0,columnspan=3,sticky='ew',pady=4)
            self.city_results.bind('<<ComboboxSelected>>',self.select_city)
            self.city_matches=()
            self.city_status=tk.StringVar(value='Введите название города и выберите результат.')
            ttk.Label(left,textvariable=self.city_status,style='Muted.TLabel',wraplength=310).grid(row=4,column=0,columnspan=3,sticky='w')
            note='Данные Open-Meteo / GeoNames. Интернет необходим; обновление раз в 15 минут. Геолокация не используется. Бесплатный API предназначен для некоммерческого использования.'
        elif kind=='processes':
            self.choice(left,2,'process_sort','Ранжирование')
            ttk.Button(left,text='Открыть диспетчер процессов',command=self.app.open_process_window).grid(row=3,column=0,columnspan=3,sticky='ew',pady=4)
            note='Топ-4 по CPU или рабочему набору RAM. Первый замер CPU требует двух выборок. Данные собираются только при видимости виджета или открытом диспетчере.'
        elif kind=='cpu':note='Общая загрузка, история и логические ядра. Температура CPU показывается только при доступном системном датчике.'
        elif kind=='ram':note='Занятая, общая и доступная физическая память.'
        elif kind=='network':
            v=tk.StringVar(value=self.bar.widget_network);self.fields['widget_network']=v
            ttk.Label(left,text='Интерфейс').grid(row=3,column=0,sticky='w',pady=4)
            reading=self.app.monitor.reading(key_for(self.bar))
            values=('',)+tuple(reading.current.values.get('interfaces',())) if reading else ('',)
            ttk.Combobox(left,textvariable=v,values=values).grid(row=3,column=1,columnspan=2,sticky='ew',pady=4)
            note='Пустое поле — все интерфейсы. Можно указать точное системное имя адаптера (например Ethernet). Скорость — байты в секунду.'
        else:
            v=tk.StringVar(value=self.bar.widget_disk);self.fields['widget_disk']=v
            ttk.Label(left,text='Путь тома').grid(row=2,column=0,sticky='w',pady=4)
            ttk.Entry(left,textvariable=v).grid(row=2,column=1,columnspan=2,sticky='ew',pady=4)
            note='Пустое поле — системный диск. Укажи букву или путь тома (C:, D:). Чтение/запись — суммарно по всем дискам.'
        ttk.Label(left,text=note,style='Muted.TLabel',wraplength=310).grid(row=6 if kind in ('audio','clock','gpu','weather') else 4,column=0,columnspan=3,sticky='w',pady=(9,4))
        ttk.Label(right,text='Цвета данных',style='Section.TLabel').grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,7))
        self.color_row(right,1,'widget_text','Текст');self.color_row(right,2,'widget_accent','Основной');self.color_row(right,3,'widget_secondary','Дополнительный')
        ttk.Label(right,text='Цвета графиков и цифр независимы от прозрачности фона. Ширина и высота — во вкладке «Размеры».',style='Muted.TLabel',wraplength=290).grid(row=4,column=0,columnspan=3,sticky='w',pady=(9,0))

    def find_city(self):
        query=self.city_query.get().strip()
        if len(query)<2:self.city_status.set('Введите не менее двух букв.');return
        if self.city_search_job is not None:return
        result=queue.Queue(maxsize=1)
        self.city_button.configure(state='disabled');self.city_status.set('Поиск города…')
        self.city_matches=();self.city_results.configure(values=());self.city_results.set('')
        def worker():
            try:result.put((search_cities(query),None))
            except Exception:result.put(((),'Не удалось найти город. Проверьте интернет.'))
        threading.Thread(target=worker,name='GlasBar-CitySearch',daemon=True).start()
        def poll():
            try:matches,error=result.get_nowait()
            except queue.Empty:self.city_search_job=self.win.after(120,poll);return
            self.city_search_job=None;self.city_button.configure(state='normal')
            self.city_matches=matches
            self.city_results.configure(values=[m[0] for m in matches])
            self.city_status.set(error or ('Выберите нужный город из списка.' if matches else 'Города не найдены.'))
            if len(matches)==1:self.city_results.current(0);self.select_city()
        self.city_search_job=self.win.after(120,poll)

    def select_city(self,_event=None):
        index=self.city_results.current()
        if 0<=index<len(self.city_matches):
            city,lat,lon=self.city_matches[index]
            for field,value in (('weather_city',city),('weather_lat',lat),('weather_lon',lon)):
                self.fields[field].set(value)
            self.city_status.set('Город выбран. Нажмите «Применить» для сохранения.')

    def build_shortcut_tab(self):
        p=self.shortcuts_tab
        ttk.Label(p,text='Ctrl/Shift — выбрать несколько ярлыков и сгруппировать. Двойной щелчок — изменить.',style='Muted.TLabel',wraplength=560).pack(anchor='w',pady=(0,9))
        frame=ttk.Frame(p); frame.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(frame,columns=('name','target'),show='headings',selectmode='extended')
        self.tree.heading('name',text='Название'); self.tree.heading('target',text='Путь / URL')
        self.tree.column('name',width=160,minwidth=100); self.tree.column('target',width=340,minwidth=120)
        scroll=ttk.Scrollbar(frame,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left',fill='both',expand=True); scroll.pack(side='right',fill='y')
        self.tree.bind('<Double-1>',lambda e:self.selected_action(self.app.edit_shortcut))
        a=ttk.Frame(p); a.pack(fill='x',pady=(9,4))
        ttk.Button(a,text='+ Файл',command=lambda:self.app.add_file(self.bar.id,parent=self.win)).pack(side='left',padx=(0,5))
        ttk.Button(a,text='+ Ярлык / URL',command=lambda:self.app.add_shortcut(self.bar.id,parent=self.win)).pack(side='left',padx=(0,5))
        ttk.Button(a,text='Изменить',command=lambda:self.selected_action(self.app.edit_shortcut)).pack(side='left',padx=(0,5))
        ttk.Button(a,text='Удалить',command=lambda:self.selected_action(self.app.delete_shortcut)).pack(side='left')
        a2=ttk.Frame(p); a2.pack(fill='x')
        ttk.Button(a2,text='↑ Назад',command=lambda:self.move(-1)).pack(side='left',padx=(0,5))
        ttk.Button(a2,text='↓ Вперёд',command=lambda:self.move(1)).pack(side='left',padx=(0,5))
        ttk.Button(a2,text='+ Разделитель',command=lambda:self.app.add_separator(self.bar.id)).pack(side='left',padx=(0,5))
        ttk.Button(a2,text='+ Группа',command=lambda:self.app.new_group(self.bar.id,self.win)).pack(side='left',padx=(0,5))
        ttk.Button(a2,text='Сгруппировать',command=self.group_selection).pack(side='left')
        a3=ttk.Frame(p);a3.pack(fill='x',pady=(4,0));ttk.Button(a3,text='Разгруппировать',command=self.ungroup_selection).pack(side='left',padx=(0,5))
        self.system_button=system_menu_button(a3,'+ Системные ярлыки',lambda preset:self.app.add_system_shortcuts(self.bar.id,(preset.key,) if preset else tuple(p.key for p in PRESETS)),all_items=True)
        self.system_button.pack(side='left')
        self.update_shortcuts()

    def selected_indices(self):
        ids=set(self.tree.selection());return [i for i,item in enumerate(self.bar.shortcuts) if item.id in ids]
    def selected_index(self):
        values=self.selected_indices();return values[0] if len(values)==1 else None
    def group_selection(self):self.app.group_selection(self.bar.id,self.selected_indices(),self.win)
    def ungroup_selection(self):
        i=self.selected_index()
        if i is not None:self.app.ungroup_items(self.bar.id,i,self.win)
    def selected_action(self,fn):
        i=self.selected_index()
        if i is not None: fn(self.bar.id,i,parent=self.win)

    def move(self,shift):
        i=self.selected_index()
        if i is not None: self.app.move_shortcut(self.bar.id,i,shift)

    def update_shortcuts(self):
        if self.bar.is_widget:self.schedule_preview();return
        selected=self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for item in self.bar.shortcuts:
            desc=f'Группа · {len(item.children)} ярлыков' if item.kind=='group' else ('Разделитель' if item.kind=='separator' else item.target)
            preset=preset_for(item)
            if preset:desc=f'Системный ярлык · {preset.name}'
            self.tree.insert('','end',iid=item.id,values=(item.name,desc))
        keep=[x for x in selected if self.tree.exists(x)]
        if keep:self.tree.selection_set(keep)
        self.schedule_preview()

    def close(self):
        city_job=getattr(self,'city_search_job',None)
        if city_job is not None:
            try:self.win.after_cancel(city_job)
            except tk.TclError:pass
            self.city_search_job=None
        if self.preview_job is not None:
            try:self.win.after_cancel(self.preview_job)
            except tk.TclError:pass
            self.preview_job=None
        panel=self.app.panels.get(self.bar.id)
        if panel:panel.restore_preview()
        # UI preference is independent of Apply/Cancel for panel appearance.
        try:
            actual=(self.win.winfo_width(),self.win.winfo_height())
            if self.win.state()=='normal' and actual!=self.initial_size:
                self.app.remember_settings_size(*actual)
        except tk.TclError:pass
        self.app.settings.pop(self.bar.id,None);self.win.destroy()


def startup_command(portable,hidden=True,quote_exe=False):
    if getattr(sys,'frozen',False):command=[sys.executable]
    else:
        exe=Path(sys.executable);pythonw=exe.with_name('pythonw.exe')
        command=[str(pythonw if pythonw.exists() else exe),str(Path(__file__).resolve().parent.parent/'GlasBar_LU.pyw')]
    if portable:command.append('--portable')
    if hidden:command.append('--start-hidden')
    if quote_exe:return '"'+command[0]+'"'+(' '+subprocess.list2cmdline(command[1:]) if len(command)>1 else '')
    return subprocess.list2cmdline(command)


def startup_matches(value,portable):
    if not isinstance(value,str):return False
    return value.strip().casefold() in {startup_command(portable,hidden,quoted).casefold() for hidden in (True,False) for quoted in (True,False)}


def startup_enabled(portable=False):
    if not native.IS_WINDOWS:return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
            value,_=winreg.QueryValueEx(key,'GlasBar LU')
            return startup_matches(value,portable)
    except FileNotFoundError:return False


def set_startup(enabled,portable):
    if not native.IS_WINDOWS:raise OSError('Доступно только в Windows')
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run',0,winreg.KEY_QUERY_VALUE|winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key,'GlasBar LU',0,winreg.REG_SZ,startup_command(portable))
        else:
            try:
                value,_=winreg.QueryValueEx(key,'GlasBar LU')
                if startup_matches(value,portable):winreg.DeleteValue(key,'GlasBar LU')
            except FileNotFoundError:pass


class App:
    def __init__(self,root,path,portable):
        self.root,self.path,self.portable=root,path,portable
        self.panels,self.settings={},{};self.tray=None;self.closing=False;self.monitor=MonitorService();self.audio=AudioService();self.weather=WeatherService();self.process_window=None;self.widget_cursor=0;self.audio_cursor=0;self.audio_job=None;self.poll_job=None;self.menu_job=None
        self.root.title('GlasBar LU')
        self.appearance_dialog=None
        self.store=ConfigStore(path);result=self.store.open()
        self.config=result.config;self.save_blocked=result.blocked;first_run=result.first_run
        self.game=GameMode('auto' if self.config.game_auto else 'off')
        self.game_paused=False;self.next_game_probe=0.;self.next_desktop_sync=0.
        self.ui_style=setup_style(root,self.config)
        if result.notice:
            if result.blocked:messagebox.showerror('GlasBar LU',result.notice,parent=root)
            else:messagebox.showwarning('GlasBar LU',result.notice,parent=root)
        self.build_manager()
        if first_run and self.config.bars:
            b=self.config.bars[0]; w,h,_=panel_layout(b)
            left,top,right,bottom=native.work_area(root,0,0)
            b.x=max(left,(left+right-w)//2); b.y=max(top,bottom-h-24)
        for bar in self.config.bars: self.panels[bar.id]=Panel(self,bar)
        asset=Path(__file__).resolve().parent.parent/'assets'/'glasbar.ico'
        if native.IS_WINDOWS:
            try:root.iconbitmap(str(asset))
            except tk.TclError:pass
        self.tray=native.TrayController(root,asset)
        self.refresh_list();self.persist()
        self.root.protocol('WM_DELETE_WINDOW',self.on_close)
        self.poll_job=self.root.after(140,self.poll)

    def build_manager(self):
        frame=ttk.Frame(self.root,padding=(20,15));frame.pack(fill='both',expand=True)
        top=ttk.Frame(frame);top.pack(fill='x',pady=(0,11))
        brand=ttk.Frame(top);brand.pack(side='left',fill='x',expand=True)
        title=ttk.Frame(brand);title.pack(anchor='w')
        ttk.Label(title,text='GlasBar LU',style='Title.TLabel').pack(side='left')
        ttk.Label(title,text=f'v{__version__}',style='Muted.TLabel').pack(side='left',padx=(10,0),pady=(7,0))
        ttk.Label(brand,text='Управление рабочим столом',style='Muted.TLabel').pack(anchor='w',pady=(3,0))
        ttk.Button(top,text='+ Панель',command=self.new_bar).pack(side='right')
        self.widget_button=ttk.Button(top,text='+ Виджет',style='Accent.TButton',command=self.widget_menu)
        self.widget_button.pack(side='right',padx=(0,7))
        ttk.Button(top,text='Интерфейс…',command=self.open_appearance).pack(side='right',padx=(0,7))
        self.build_workspace_controls(frame)
        game_row=ttk.Frame(frame);game_row.pack(fill='x',pady=(9,0))
        ttk.Label(game_row,text='Игровой режим:',style='Muted.TLabel').pack(side='left',padx=(0,8))
        self.game_combo=ttk.Combobox(game_row,state='readonly',width=22,values=list(GAME_MODES.values()))
        self.game_combo.set(GAME_MODES[self.game.mode]);self.game_combo.pack(side='left',padx=(0,10))
        self.game_combo.bind('<<ComboboxSelected>>',lambda e:self.choose_game_mode(next(k for k,v in GAME_MODES.items() if v==self.game_combo.get())))
        self.game_status=tk.StringVar()
        ttk.Label(game_row,textvariable=self.game_status,style='Muted.TLabel').pack(side='left',fill='x',expand=True)
        self.refresh_game_status()
        table_header=ttk.Frame(frame);table_header.pack(fill='x',pady=(12,5))
        ttk.Label(table_header,text='Панели и виджеты',style='Section.TLabel').pack(side='left')
        self.panel_count=tk.StringVar()
        ttk.Label(table_header,textvariable=self.panel_count,style='Muted.TLabel').pack(side='left',padx=(12,0))
        placement=ttk.Frame(frame);placement.pack(fill='x',pady=(0,7))
        ttk.Label(placement,text='Размещение всех:',style='Muted.TLabel').pack(side='left',padx=(0,8))
        self.desktop_button=ttk.Button(placement,text='На рабочий стол',command=lambda:self.set_all_topmost(False))
        self.desktop_button.pack(side='left',padx=(0,5))
        self.topmost_button=ttk.Button(placement,text='Поверх окон',command=lambda:self.set_all_topmost(True))
        self.topmost_button.pack(side='left')
        self.layer_status=tk.StringVar()
        ttk.Label(placement,textvariable=self.layer_status,style='Muted.TLabel').pack(side='right')
        holder=ttk.Frame(frame,style='Card.TFrame',padding=1);holder.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(holder,columns=('name','layout','icons','size','layer','status'),show='headings',selectmode='browse',height=2)
        for key,label,width,minwidth in [('name','Название панели',260,125),('layout','Тип',120,78),('icons','Ярлыки',70,58),('size','Размер',100,80),('layer','Размещение',134,92),('status','Состояние',100,76)]:
            self.tree.heading(key,text=label,anchor='w' if key=='name' else 'center');self.tree.column(key,width=width,minwidth=minwidth,anchor='w' if key=='name' else 'center',stretch=key=='name')
        tree_tags(self.tree,self.ui_style.palette)
        scrollbar=ttk.Scrollbar(holder,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side='left',fill='both',expand=True);scrollbar.pack(side='right',fill='y')
        self.tree.bind('<Double-1>',lambda e:self.with_selected(self.open_settings))
        self.tree.bind('<Return>',lambda e:self.with_selected(self.open_settings))
        buttons=ttk.Frame(frame);buttons.pack(fill='x',pady=(8,8))
        actions=[('Настроить',self.open_settings,'Accent.TButton'),
                 ('Оформление…',lambda ident:self.open_settings(ident,appearance=True),'TButton'),
                 ('Скрыть / показать',self.toggle_bar,'TButton'),('Копировать',self.duplicate_bar,'TButton'),
                 ('Вернуть на экран',self.reset_position,'TButton'),('Удалить',self.delete_bar,'Danger.TButton')]
        self.panel_actions=[]
        for label,fn,style in actions:
            btn=ttk.Button(buttons,text=label,style=style,command=lambda f=fn:self.with_selected(f))
            btn.pack(side='left',padx=(0,5));self.panel_actions.append(btn)
        self.tree.bind('<<TreeviewSelect>>',self.update_panel_actions)
        separator=ttk.Separator(frame);separator.pack(fill='x',pady=(0,7))
        data=ttk.Frame(frame);data.pack(fill='x')
        ttk.Button(data,text='Экспорт JSON',command=self.export_config).pack(side='left',padx=(0,5))
        ttk.Button(data,text='Импорт JSON',command=self.import_config).pack(side='left',padx=(0,5))
        ttk.Button(data,text='Процессы',command=self.open_process_window).pack(side='left',padx=(0,8))
        self.auto=tk.BooleanVar(value=False)
        try:self.auto.set(startup_enabled(self.portable))
        except OSError:pass
        check=ttk.Checkbutton(data,text='Запуск с Windows',variable=self.auto,command=self.change_startup);check.pack(side='left')
        if not native.IS_WINDOWS:check.state(['disabled'])
        ttk.Button(data,text='Выход',style='Danger.TButton',command=self.exit_app).pack(side='right',padx=(5,0))
        ttk.Button(data,text='В трей',command=self.hide_manager).pack(side='right')
        self.status=tk.StringVar(value='Перетащи ярлык из Проводника на хотбар или добавь новый виджет.')
        status_label=ttk.Label(frame,textvariable=self.status,style='Muted.TLabel',wraplength=790)
        status_label.pack(side='bottom',anchor='w',pady=(7,0),before=holder)
        data.pack(side='bottom',fill='x',before=holder)
        separator.pack(side='bottom',fill='x',pady=(0,7),before=holder)
        buttons.pack(side='bottom',fill='x',pady=(8,8),before=holder)
        a,t,c,d=native.work_area(self.root,self.root.winfo_rootx(),self.root.winfo_rooty())
        available_w=max(620,c-a-32);available_h=max(440,d-t-66)
        self.root.update_idletasks()
        minimum_w=min(available_w,max(820,self.root.winfo_reqwidth()+8))
        minimum_h=min(available_h,max(530,self.root.winfo_reqheight()+8))
        self.root.minsize(minimum_w,minimum_h)
        self.root.geometry(f'{max(minimum_w,min(1060,available_w))}x{max(minimum_h,min(720,available_h))}')

    def build_workspace_controls(self,frame):
        group=ttk.Frame(frame,style='Card.TFrame',padding=(12,9))
        group.pack(fill='x')
        header=ttk.Frame(group,style='CardInner.TFrame');header.pack(fill='x',pady=(0,5))
        ttk.Label(header,text='Рабочее пространство',style='CardSection.TLabel').pack(side='left')
        row=ttk.Frame(group,style='CardInner.TFrame');row.pack(fill='x')
        self.workspace_combo=ttk.Combobox(row,state='readonly',width=22)
        self.workspace_combo.pack(side='left',fill='x',expand=True,padx=(0,6))
        self.workspace_combo.bind('<<ComboboxSelected>>',lambda e:self.update_workspace_buttons())
        self.activate_button=ttk.Button(row,text='Активировать',command=self.choose_workspace)
        self.activate_button.pack(side='left',padx=(0,5))
        ttk.Button(row,text='Сохранить как…',command=self.create_workspace).pack(side='left',padx=(0,5))
        self.rename_workspace_button=ttk.Button(row,text='Имя…',command=self.rename_workspace)
        self.rename_workspace_button.pack(side='left',padx=(0,5))
        self.delete_workspace_button=ttk.Button(row,text='Удалить',style='Danger.TButton',command=self.delete_workspace)
        self.delete_workspace_button.pack(side='left')
        self.workspace_status=tk.StringVar()
        ttk.Label(group,textvariable=self.workspace_status,style='CardMuted.TLabel',wraplength=730).pack(anchor='w',pady=(5,0))
        self.refresh_workspace_controls()

    def update_panel_actions(self,_event=None):
        selected=bool(self.tree.selection())
        for button in self.panel_actions:button.configure(state='normal' if selected else 'disabled')

    def open_appearance(self):
        if self.appearance_dialog is None:self.appearance_dialog=AppearanceDialog(self)
        else:self.appearance_dialog.win.deiconify();self.appearance_dialog.win.lift()

    def refresh_appearance(self):
        before=self.ui_style.palette
        after=self.ui_style.apply(self.config);apply_palette_globals(after)
        if before==after:return
        # The only painter changes on palette switch: existing control canvases,
        # not desktop panel renderers or monitoring workers.
        def visit(w):
            if isinstance(w,ModernSlider):w.configure(background=BG);w.draw()
            elif isinstance(w,ScrollPage):w.canvas.configure(background=BG)
            elif isinstance(w,ttk.Treeview):tree_tags(w,after)
            for child in w.winfo_children():
                if isinstance(child,tk.Toplevel):continue
                visit(child)
        for window in list(self.ui_style.windows):
            if window.winfo_exists():visit(window)

    def apply_ui_preferences(self,theme,accent,opacity,blur):
        fields=('ui_theme','ui_accent','ui_opacity','ui_blur')
        current=tuple(getattr(self.config,key) for key in fields)
        desired=normalize_preferences(theme,accent,opacity,blur)
        if current==desired:return True
        for key,value in zip(fields,desired):setattr(self.config,key,value)
        if not self.persist():
            for key,value in zip(fields,current):setattr(self.config,key,value)
            return False
        self.refresh_appearance()
        return True

    def selected_workspace(self):
        index=self.workspace_combo.current()
        return self.workspace_ids[index] if 0<=index<len(self.workspace_ids) else ''

    def update_workspace_buttons(self):
        ident=self.selected_workspace()
        self.activate_button.configure(state='normal' if ident!=self.config.active_workspace_id else 'disabled')
        for button in (self.rename_workspace_button,self.delete_workspace_button):
            button.configure(state='normal' if ident else 'disabled')

    def refresh_workspace_controls(self):
        rows=self.config.workspaces
        self.workspace_ids=['']+[p['id'] for p in rows]
        # Include a prefix on the unprofiled entry so a user name can never
        # make the built-in option indistinguishable from another entry.
        self.workspace_combo.configure(values=['— Без профиля —']+['Профиль: '+p['name'] for p in rows])
        ident=self.config.active_workspace_id
        self.workspace_combo.current(self.workspace_ids.index(ident) if ident in self.workspace_ids else 0)
        active=next((p for p in rows if p['id']==ident),None)
        self.workspace_status.set(f'Активен: {active["name"]} • изменения сохраняются автоматически' if active else 'Текущая конфигурация без профиля. Сохрани её под своим именем.')
        self.update_workspace_buttons()

    def commit_workspace(self,candidate):
        # Construct state without touching live panels. Failed I/O leaves
        # both the current layout and the previous snapshots intact.
        previous=self.config
        rebuild=candidate.bars is not previous.bars
        self.config=candidate
        if not self.persist():
            self.config=previous
            self.refresh_workspace_controls()
            messagebox.showerror('Рабочее пространство','Не удалось сохранить профиль. Изменения отменены.',parent=self.root)
            return False
        if rebuild:
            for panel in list(self.panels.values()):panel.destroy()
            self.panels.clear()
            for bar in candidate.bars:self.panels[bar.id]=Panel(self,bar)
        if getattr(self,'game',None) and previous.game_auto!=candidate.game_auto:
            self.game.choose('auto' if candidate.game_auto else 'off')
            self.next_game_probe=0.;self.check_game_mode(force=True)
        if getattr(self,'ui_style',None) and any(getattr(previous,k)!=getattr(candidate,k) for k in ('ui_theme','ui_accent','ui_opacity','ui_blur')):
            self.refresh_appearance()
            if self.appearance_dialog:self.appearance_dialog.close()
        self.refresh_workspace_controls()
        self.refresh_list()
        self.sync_desktop_layers()
        return True

    def create_workspace(self):
        name=simpledialog.askstring('Рабочее пространство','Название нового профиля:',parent=self.root)
        if name is None:return
        try:candidate=workspaces.create_workspace(self.config,name)
        except ValueError as exc:messagebox.showwarning('Рабочее пространство',str(exc),parent=self.root);return
        if self.commit_workspace(candidate):self.status.set('Рабочее пространство сохранено и активировано.')

    def choose_workspace(self):
        ident=self.selected_workspace()
        if ident==self.config.active_workspace_id:return
        if ident:
            text='Переключить рабочее пространство? Открытые настройки без «Применить» будут отменены.'
            if not self.config.active_workspace_id:text+='\nТекущая конфигурация без профиля будет заменена. Чтобы оставить её, сначала нажми «Сохранить как…».'
            if not messagebox.askyesno('Рабочее пространство',text,parent=self.root):return
            for settings in list(self.settings.values()):settings.close()
        try:candidate=workspaces.activate_workspace(self.config,ident)
        except ValueError as exc:messagebox.showwarning('Рабочее пространство',str(exc),parent=self.root);return
        if self.commit_workspace(candidate):self.status.set('Рабочее пространство активировано.' if ident else 'Работа без профиля. Текущие панели сохранены.')

    def rename_workspace(self):
        ident=self.selected_workspace()
        row=next((p for p in self.config.workspaces if p['id']==ident),None)
        if not row:return
        name=simpledialog.askstring('Переименование','Новое название:',initialvalue=row['name'],parent=self.root)
        if name is None:return
        try:candidate=workspaces.rename_workspace(self.config,ident,name)
        except ValueError as exc:messagebox.showwarning('Рабочее пространство',str(exc),parent=self.root);return
        if self.commit_workspace(candidate):self.status.set('Название профиля сохранено.')

    def delete_workspace(self):
        ident=self.selected_workspace()
        row=next((p for p in self.config.workspaces if p['id']==ident),None)
        if not row:return
        if not messagebox.askyesno('Удалить профиль',f'Удалить «{row["name"]}»? Текущие панели останутся на рабочем столе.',parent=self.root):return
        if self.commit_workspace(workspaces.delete_workspace(self.config,ident)):self.status.set('Профиль удалён. Текущие панели не удалены.')

    def show_manager(self):
        self.root.deiconify();self.root.lift();self.root.focus_force()

    def hide_manager(self):
        if self.tray and self.tray.available:self.root.withdraw()
        else:self.root.iconify()

    def with_selected(self,fn):
        selected=self.tree.selection()
        if selected: fn(selected[0])
        else: self.status.set('Сначала выбери панель в списке.')

    def find(self,ident): return next((b for b in self.config.bars if b.id==ident),None)

    def refresh_list(self,select=None):
        previous=self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for index,b in enumerate(self.config.bars):
            panel=self.panels.get(b.id)
            state='Скрыта' if not b.visible else ('Пауза (игра)' if getattr(self,'game_paused',False) else ('Автоскрыта' if panel and panel.auto_state.hidden else 'Видима'))
            typ={'cpu':'CPU','ram':'RAM','gpu':'GPU','network':'Сеть','disk':'Диск','audio':'Аудио','clock':'Часы','weather':'Погода','processes':'Процессы'}.get(b.widget_type) if b.is_widget else ('Горизонтальная' if b.orientation=='horizontal' else 'Вертикальная')
            w,h,_=panel_layout(b)
            self.tree.insert('','end',iid=b.id,values=(b.name,typ,'—' if b.is_widget else count_shortcuts(b.shortcuts),f'{w} × {h}','Поверх окон' if b.topmost else 'Рабочий стол',state),tags=(('even' if index%2==0 else 'odd'),)+(() if b.visible else ('hidden',)))
        target=select or (previous[0] if previous else None)
        if target and self.tree.exists(target): self.tree.selection_set(target)
        elif self.config.bars: self.tree.selection_set(self.config.bars[0].id)
        count=len(self.config.bars);visible=sum(b.visible for b in self.config.bars)
        self.panel_count.set(f'{count} всего · {visible} '+('на паузе' if getattr(self,'game_paused',False) else 'видимы'))
        self.update_panel_actions()
        modes={b.topmost for b in self.config.bars}
        self.layer_status.set('Нет панелей' if not modes else ('Смешанный режим' if len(modes)>1 else ('Поверх окон' if True in modes else 'Только рабочий стол')))
        self.desktop_button.configure(state='normal' if modes and True in modes else 'disabled')
        self.topmost_button.configure(state='normal' if modes and False in modes else 'disabled')

    def persist(self):
        if self.save_blocked:
            self.status.set('Сохранение отключено: исходная конфигурация защищена. Можно экспортировать JSON.'); return False
        try:
            self.store.save(self.config)
            if native.IS_WINDOWS and any(p.bar.visible and not p.layered_ok for p in self.panels.values()):
                self.status.set('Настройки сохранены. Windows не приняла послойную прозрачность; включён резервный рендерер.')
            elif native.IS_WINDOWS and any(p.bar.visible and p.bar.native_blur and p.presenter.blur_result=='unavailable' for p in self.panels.values()):
                self.status.set('Настройки сохранены. Windows не приняла экспериментальное размытие; используется прозрачный фон.')
            else:self.status.set('Настройки сохранены')
            return True
        except OSError as exc:
            self.status.set('Не удалось сохранить: '+str(exc)); return False

    def changed(self,ident):
        if ident in self.panels: self.panels[ident].refresh()
        if ident in self.settings: self.settings[ident].update_shortcuts()
        self.refresh_list(ident); return self.persist()

    def apply_bar_settings(self,bar,edited,fields):
        # Panel.refresh may clamp dimensions/coordinates to the screen;
        # save its final values and roll back all fields if persistence fails.
        previous=bar.__dict__.copy()
        for key in fields:setattr(bar,key,getattr(edited,key))
        if self.changed(bar.id):return True
        bar.__dict__.update(previous)
        if bar.id in self.panels:self.panels[bar.id].refresh()
        self.refresh_list(bar.id)
        return False

    def replace_profiles(self,rows):
        previous=self.config.profiles;previous_default=self.config.default_profile_id
        self.config.profiles=rows
        if not any(p['id']==previous_default for p in profiles.builtin_profiles()+rows):self.config.default_profile_id=''
        if not self.persist():
            self.config.profiles=previous;self.config.default_profile_id=previous_default
            messagebox.showerror('Профили','Коллекцию не удалось сохранить. Изменения отменены.',parent=self.root)
            return False
        for settings in list(self.settings.values()):settings.refresh_profile_list()
        return True

    def set_default_profile(self,ident):
        if ident and not any(p['id']==ident for p in profiles.builtin_profiles()+self.config.profiles):return False
        previous=self.config.default_profile_id
        if ident==previous:return True
        self.config.default_profile_id=ident
        if not self.persist():
            self.config.default_profile_id=previous
            messagebox.showerror('Профили','Не удалось сохранить профиль по умолчанию.',parent=self.root)
            return False
        for settings in list(self.settings.values()):settings.refresh_profile_list()
        return True

    def apply_default_profile(self,bar):
        ident=self.config.default_profile_id
        if ident:
            profile=next((p for p in profiles.builtin_profiles()+self.config.profiles if p['id']==ident),None)
            if profile:
                for k,v in profiles.style_patch(bar,profile).items():setattr(bar,k,v)
        return bar

    def apply_profile_all(self,profile,scope):
        patches=[(b,profiles.style_patch(b,profile,scope)) for b in self.config.bars]
        previous=[(b,{k:getattr(b,k) for k in patch}) for b,patch in patches]
        for b,patch in patches:
            for k,v in patch.items():setattr(b,k,v)
        if not self.persist():
            for b,patch in previous:
                for k,v in patch.items():setattr(b,k,v)
            messagebox.showerror('Профили','Оформление не удалось сохранить. Изменения отменены.',parent=self.root)
            return False
        for b,patch in patches:
            if b.id in self.panels:self.panels[b.id].refresh()
            if b.id in self.settings:self.settings[b.id].stage_style(patch)
        self.refresh_list()
        return True

    def remember_settings_size(self,w,h):
        size=(integer(w,self.config.settings_width,640,3840),integer(h,self.config.settings_height,440,2160))
        if size!=(self.config.settings_width,self.config.settings_height):
            self.config.settings_width,self.config.settings_height=size;self.persist()

    def new_bar(self):
        b=Bar(name=f'Панель {len(self.config.bars)+1}',shadow_enabled=True,hover_animation=True)
        self.apply_default_profile(b)
        b.x=80+len(self.config.bars)*28; b.y=150+len(self.config.bars)*38
        self.config.bars.append(b); self.panels[b.id]=Panel(self,b); self.refresh_list(b.id); self.persist(); self.open_settings(b.id)

    def open_process_window(self):
        if self.process_window is None:self.process_window=ProcessWindow(self)
        else:self.process_window.win.deiconify();self.process_window.win.lift()
        if getattr(self,'game_paused',False):self.process_window.pause()

    def widget_menu(self):
        menu=tk.Menu(self.root,tearoff=False)
        for kind in WIDGET_TYPES:menu.add_command(label=WIDGET_NAMES[kind],command=lambda k=kind:self.create_widget(k))
        menu.add_separator();menu.add_command(label='Набор из 5 системных виджетов',command=self.create_widget_set)
        self.widget_popup=menu
        try:menu.tk_popup(self.widget_button.winfo_rootx(),self.widget_button.winfo_rooty()+self.widget_button.winfo_height())
        finally:menu.grab_release()

    def place_new_widget(self,b):
        self.apply_default_profile(b)
        work=native.work_area(self.root,self.root.winfo_rootx(),self.root.winfo_rooty())
        a,t,c,d=work;w,h,_=panel_layout(b)
        others=[Rect(p.bar.x,p.bar.y,p.logical_w,p.logical_h) for p in self.panels.values() if p.bar.visible]
        from .desktop import widget_position
        b.x,b.y=widget_position(w,h,work,others)
        self.config.bars.append(b);self.panels[b.id]=Panel(self,b)

    def create_widget(self,kind):
        b=new_widget(kind);self.place_new_widget(b);self.refresh_list(b.id);self.persist();self.open_settings(b.id)

    def create_widget_set(self):
        existing={b.widget_type for b in self.config.bars if b.is_widget}
        last=None
        for kind in SYSTEM_WIDGET_TYPES:
            if kind not in existing:
                b=new_widget(kind);self.place_new_widget(b);last=b.id
        if last:self.refresh_list(last);self.persist()
        else:self.status.set('Все пять типов виджетов уже добавлены.')

    def duplicate_bar(self,ident):
        source=self.find(ident)
        if not source: return
        b=copy.deepcopy(source);b.id=uid();b.name+=' — копия';b.x+=30;b.y+=50;b.visible=True;b.dock_edge='none';b.auto_hide=False
        for item in b.shortcuts:regenerate_ids(item)
        self.config.bars.append(b); self.panels[b.id]=Panel(self,b); self.refresh_list(b.id); self.persist()

    def toggle_bar(self,ident):
        b=self.find(ident);p=self.panels.get(ident)
        if not b:return
        if b.visible and p and p.auto_state.hidden and not getattr(self,'game_paused',False):p.reveal();return
        b.visible=not b.visible;self.changed(ident)

    def set_topmost(self,ident,topmost):
        b=self.find(ident)
        if not b or b.topmost==bool(topmost):return
        b.topmost=bool(topmost)
        settings=self.settings.get(ident)
        if settings and 'topmost' in settings.fields:
            settings.fields['topmost'].set(next(k for k,v in settings.choices['topmost'].items() if v==b.topmost))
        self.changed(ident)
        self.sync_desktop_layers()

    def set_all_topmost(self,topmost):
        mode=bool(topmost)
        previous=[(b,b.topmost) for b in self.config.bars]
        if not previous:return False
        for b,_ in previous:b.topmost=mode
        if not self.persist():
            for b,old in previous:b.topmost=old
            messagebox.showerror('Размещение','Не удалось сохранить размещение. Изменения отменены.',parent=self.root)
            return False
        for b,old in previous:
            if b.id in self.panels and old!=mode:self.panels[b.id].refresh()
            settings=self.settings.get(b.id)
            if settings and 'topmost' in settings.fields:
                settings.fields['topmost'].set(next(k for k,v in settings.choices['topmost'].items() if v==mode))
        self.refresh_list()
        self.sync_desktop_layers()
        self.status.set('Все панели закреплены только на рабочем столе.' if not mode else 'Все панели размещены поверх окон.')
        return True

    def set_dock(self,ident,edge):
        b=self.find(ident)
        if not b:return
        b.dock_edge=edge
        if edge=='none':b.auto_hide=False
        self.changed(ident)
        settings=self.settings.get(ident)
        if settings:
            settings.fields['dock_edge'].set(next(k for k,v in settings.choices['dock_edge'].items() if v==edge))
            settings.fields['auto_hide'].set(b.auto_hide)

    def toggle_auto_hide(self,ident):
        b=self.find(ident)
        if not b:return
        b.auto_hide=not b.auto_hide
        if b.auto_hide and b.dock_edge=='none':
            w,h,_=panel_layout(b);work=native.work_area(self.root,b.x,b.y,w,h)
            b.dock_edge=nearest_edge(Rect(b.x,b.y,w,h),work,b.orientation)
        self.changed(ident)
        settings=self.settings.get(ident)
        if settings:
            settings.fields['auto_hide'].set(b.auto_hide)
            settings.fields['dock_edge'].set(next(k for k,v in settings.choices['dock_edge'].items() if v==b.dock_edge))

    def all_visible(self,visible):
        for b in self.config.bars:b.visible=visible;self.panels[b.id].refresh()
        self.refresh_list();self.persist()


    def toggle_lock(self,ident):
        b=self.find(ident)
        if b: b.locked=not b.locked; self.changed(ident)

    def reset_position(self,ident):
        b=self.find(ident)
        if b:b.x=80;b.y=80;b.visible=True;b.dock_edge='none';b.auto_hide=False;self.changed(ident)

    def delete_bar(self,ident):
        b=self.find(ident)
        if not b or not messagebox.askyesno('Удалить панель',f'Удалить «{b.name}» и её ярлыки?\nФайлы на диске не будут удалены.',parent=self.root):return
        if ident in self.settings: self.settings[ident].close()
        self.panels.pop(ident).destroy(); self.config.bars.remove(b); self.refresh_list(); self.persist()

    def open_settings(self,ident,layout=False,appearance=False):
        b=self.find(ident)
        if not b:return
        panel=self.panels.get(ident)
        if panel and panel.auto_state.hidden:panel.reveal()
        if ident in self.settings:
            settings=self.settings[ident]
            if layout:settings.tabs.select(settings.layout_tab)
            elif appearance:settings.tabs.select(settings.profile_tab)
            settings.win.lift();settings.win.focus_force();return
        settings=Settings(self,b);self.settings[ident]=settings
        if layout:settings.tabs.select(settings.layout_tab)
        elif appearance:settings.tabs.select(settings.profile_tab)

    def add_paths(self,ident,paths):
        b=self.find(ident)
        if not b or b.is_widget:return
        for path in paths: b.shortcuts.append(Shortcut(name=shortcut_name(path),target=path))
        self.changed(ident)

    def add_file(self,ident,parent=None):
        paths=filedialog.askopenfilenames(parent=parent or self.panels[ident].win,filetypes=[('Программы и ярлыки','*.exe *.lnk *.url *.cmd *.bat'),('Все файлы','*.*')])
        if paths:self.add_paths(ident,paths)

    def add_shortcut(self,ident,parent=None):
        b=self.find(ident)
        if not b:return
        def callback(item): b.shortcuts.append(item); self.changed(ident)
        ShortcutDialog(self,parent or self.panels[ident].win,None,callback)

    def add_system_shortcuts(self,ident,keys):
        b=self.find(ident)
        if not b or b.is_widget:return False
        before=len(b.shortcuts)
        added=append_presets(b.shortcuts,keys)
        if not added:
            self.status.set('Выбранные системные ярлыки уже есть на панели.')
            return False
        if self.changed(ident):
            self.status.set(f'Системные ярлыки добавлены: {len(added)}. Настройки сохранены.')
            return True
        # Like appearance edits, do not claim changes were saved if saving failed.
        del b.shortcuts[before:]
        if ident in self.panels:self.panels[ident].refresh()
        if ident in self.settings:self.settings[ident].update_shortcuts()
        self.refresh_list(ident)
        return False

    def add_separator(self,ident,index=None):
        b=self.find(ident)
        if not b:return
        item=Shortcut(name='Разделитель',kind='separator')
        b.shortcuts.insert(len(b.shortcuts) if index is None else index,item);self.changed(ident)

    def new_group(self,ident,parent=None):
        b=self.find(ident)
        if not b:return
        def callback(item):b.shortcuts.append(item);self.changed(ident)
        GroupDialog(self,parent or self.panels[ident].win,None,callback)

    def group_selection(self,ident,indices,parent=None):
        b=self.find(ident)
        if not b:return
        parent=parent or self.root
        if not indices or any(i>=len(b.shortcuts) or b.shortcuts[i].kind!='shortcut' for i in indices):
            messagebox.showwarning('GlasBar LU','Выбери обычные ярлыки (Ctrl/Shift) для группы.',parent=parent);return
        name=simpledialog.askstring('Создать группу','Название группы:',initialvalue='Новая группа',parent=parent)
        if name is None:return
        try:group_selected(b.shortcuts,indices,name);self.changed(ident)
        except ValueError as exc:messagebox.showwarning('GlasBar LU',str(exc),parent=parent)

    def ungroup_items(self,ident,index,parent=None):
        b=self.find(ident)
        if not b:return
        try:ungroup(b.shortcuts,index);self.changed(ident)
        except ValueError as exc:messagebox.showwarning('GlasBar LU',str(exc),parent=parent or self.root)

    def edit_shortcut(self,ident,index,parent=None):
        b=self.find(ident)
        if not b or not 0<=index<len(b.shortcuts):return
        original=b.shortcuts[index]
        def callback(item):
            i=next((i for i,s in enumerate(b.shortcuts) if s.id==original.id),None)
            if i is not None:b.shortcuts[i]=item; self.changed(ident)
        if original.kind=='group':GroupDialog(self,parent or self.panels[ident].win,original,callback)
        elif original.kind=='shortcut':ShortcutDialog(self,parent or self.panels[ident].win,original,callback)

    def move_shortcut(self,ident,index,shift):
        b=self.find(ident)
        if b:reorder(b.shortcuts,index,shift);self.changed(ident)

    def delete_shortcut(self,ident,index,parent=None):
        b=self.find(ident)
        if not b or not 0<=index<len(b.shortcuts):return
        item=b.shortcuts[index];extra=f'\nТакже удалятся {len(item.children)} вложенных ярлыков. Файлы останутся на диске.' if item.kind=='group' else ''
        if messagebox.askyesno('Удалить элемент',f'Убрать «{item.name}» из панели?{extra}',parent=parent or self.panels[ident].win):
            b.shortcuts.pop(index);self.changed(ident)

    def export_config(self):
        filename=filedialog.asksaveasfilename(parent=self.root,defaultextension='.json',initialfile='GlasBar_LU_backup.json',filetypes=[('JSON','*.json')])
        if filename:
            if Path(filename).resolve() in (self.path.resolve(),self.store.backup.resolve()):
                messagebox.showwarning('Экспорт JSON','Выбери другой файл, чтобы не перезаписывать рабочую конфигурацию или автоматическую копию.',parent=self.root);return
            try:save_config(Path(filename),self.config);self.status.set('Резервная копия сохранена.')
            except OSError as exc:messagebox.showerror('Ошибка экспорта',str(exc),parent=self.root)

    def import_config(self):
        filename=filedialog.askopenfilename(parent=self.root,filetypes=[('JSON','*.json')])
        if not filename:return
        try: config=load_config(Path(filename))
        except (OSError,ValueError) as exc:messagebox.showerror('Ошибка импорта',str(exc),parent=self.root);return
        if not messagebox.askyesno('Импорт JSON','Текущие панели, рабочие пространства и профили оформления будут заменены. Продолжить импорт?\nПеред заменой будет сохранена резервная копия.',parent=self.root):return
        try:save_config(self.path.with_name('config.before-import.json'),self.config)
        except OSError as exc:messagebox.showerror('Ошибка резервного копирования',str(exc),parent=self.root);return
        for s in list(self.settings.values()):s.close()
        if self.commit_workspace(config):self.status.set('Конфигурация импортирована.')

    def change_startup(self):
        try:set_startup(self.auto.get(),self.portable);self.status.set('Настройка автозапуска изменена.')
        except OSError as exc:
            self.auto.set(not self.auto.get());messagebox.showerror('Ошибка автозапуска',str(exc),parent=self.root)

    def refresh_game_status(self):
        self.game_combo.set(GAME_MODES[self.game.mode])
        self.game_status.set('Пауза: панели скрыты, сбор данных остановлен' if self.game_paused else
                             ('Ожидание полноэкранного приложения' if self.game.mode=='auto' else 'Обычная работа'))

    def choose_game_mode(self,mode):
        if mode not in GAME_MODES:return
        # Manual suspension is session-only. Save only the automatic policy.
        if mode!='manual':
            old=self.config.game_auto;self.config.game_auto=mode=='auto'
            if old!=self.config.game_auto and not self.persist():
                self.config.game_auto=old;self.refresh_game_status();return
        self.game.choose(mode);self.next_game_probe=0.
        self.check_game_mode(force=True);self.refresh_game_status()

    def check_game_mode(self,force=False):
        game=getattr(self,'game',None)
        if game is None:return
        now=time.monotonic()
        if not force and now<self.next_game_probe:return
        self.next_game_probe=now+1.
        match=False
        if game.mode=='auto':
            try:match=native.fullscreen_foreground()
            except OSError:pass
        if game.update(now,match):self.set_game_paused(game.active)

    def set_game_paused(self,paused):
        if self.game_paused==paused:return
        self.game_paused=paused
        if paused:
            # Stop all periodic producers before hiding surfaces. In-flight
            # driver/network calls may finish, but no new requests are made.
            self.monitor.set_requests(())
            self.weather.set_requests(())
            self.audio.set_requests(False)
            if self.audio_job is not None:
                self.root.after_cancel(self.audio_job);self.audio_job=None
            if self.process_window is not None:self.process_window.pause()
            for panel in self.panels.values():panel.suspend_for_game()
        else:
            for panel in self.panels.values():panel.resume_from_game()
            self.next_desktop_sync=0.
            self.sync_desktop_layers()
        self.refresh_list();self.refresh_game_status()

    def tray_menu(self):
        if not self.tray or not self.tray.available:return
        entries=[(1,'Открыть GlasBar LU',False),(2,'Новая панель',False),(6,'Новый виджет',False),(7,'Диспетчер процессов',False),(8,'Интерфейс…',False),(None,'',False),(9,'Игровой режим: автоматически',self.game.mode=='auto'),(10,'Игровой режим: пауза вручную',self.game.mode=='manual'),(11,'Игровой режим: выключить',self.game.mode=='off'),(None,'',False),(3,'Показать все панели',False),(4,'Скрыть все панели',False),(None,'',False)]
        commands={}
        for i,b in enumerate(self.config.bars[:24],100):
            entries.append((i,b.name[:80],b.visible));commands[i]=b.id
        entries.extend([(None,'',False),(5,'Выйти из GlasBar LU',False)])
        cmd=self.tray.popup(entries)
        if cmd==1:self.show_manager()
        elif cmd==2:self.show_manager();self.new_bar()
        elif cmd==6:
            self.show_manager()
            if self.menu_job is None:self.menu_job=self.root.after(50,self.open_tray_widget_menu)
        elif cmd==7:self.open_process_window()
        elif cmd==8:self.show_manager();self.open_appearance()
        elif cmd in (9,10,11):self.choose_game_mode({9:'auto',10:'manual',11:'off'}[cmd])
        elif cmd==3:self.all_visible(True)
        elif cmd==4:self.all_visible(False)
        elif cmd==5:self.exit_app()
        elif cmd in commands:self.toggle_bar(commands[cmd])

    def open_tray_widget_menu(self):
        self.menu_job=None
        if not self.closing:self.widget_menu()

    def poll(self):
        self.poll_job=None
        if self.closing:return
        if self.tray:
            while self.tray.events and not self.closing:
                event=self.tray.events.popleft()
                if event=='open':self.show_manager()
                elif event=='menu':self.tray_menu()
                elif event=='restore' and not self.tray.add():self.show_manager()
        if self.closing:return
        self.check_game_mode()
        if getattr(self,'game_paused',False):
            # One slow UI heartbeat for tray and automatic resume only.
            self.poll_job=self.root.after(500,self.poll);return
        shown=[p.display_bar for p in self.panels.values() if p.display_bar.visible and not p.auto_state.hidden]
        keys={key_for(b) for b in shown if b.widget_type in MONITOR_WIDGET_TYPES}
        manager=getattr(self,'process_window',None)
        if manager is not None:keys.add(('processes',''));manager.update(self.monitor.reading(('processes','')))
        self.monitor.set_requests(keys)
        weather=getattr(self,'weather',None)
        if weather is not None:weather.set_requests(weather_key(b) for b in shown if b.widget_type=='weather')
        now=time.perf_counter();position=native.pointer_position(self.root) if any(b.visible and b.auto_hide for b in self.config.bars) else None
        for panel in list(self.panels.values()):panel.poll(position,now)
        if now>=getattr(self,'next_desktop_sync',0.):
            self.next_desktop_sync=now+.25;self.sync_desktop_layers()
        self.refresh_widgets()
        self.update_audio_requests()
        self.poll_job=self.root.after(120,self.poll)

    def sync_desktop_layers(self):
        if not native.IS_WINDOWS or getattr(self,'game_paused',False):return
        windows=[w for p in self.panels.values() for w in p.desktop_windows()]
        if not windows:return
        ok=native.sync_desktop_windows(windows)
        if not ok and not getattr(self,'desktop_layer_failed',False):
            import logging
            logging.warning('Desktop layer update failed; will retry')
        self.desktop_layer_failed=not ok

    def audio_panels(self):
        if getattr(self,'game_paused',False):return []
        return [p for p in self.panels.values() if p.display_bar.widget_type=='audio' and p.display_bar.visible and not p.auto_state.hidden]

    def update_audio_requests(self):
        panels=self.audio_panels()
        self.audio.set_requests(bool(panels),any(p.display_bar.audio_style!='wave' for p in panels),
                                max((p.display_bar.audio_fps for p in panels),default=20))
        if panels and self.audio_job is None:self.audio_job=self.root.after(10,self.refresh_audio_widgets)
        elif not panels and self.audio_job is not None:
            self.root.after_cancel(self.audio_job);self.audio_job=None

    def refresh_audio_widgets(self):
        self.audio_job=None
        if self.closing:return
        panels=self.audio_panels()
        if not panels:return
        n=len(panels);start=self.audio_cursor%n
        for offset in range(n):
            i=(start+offset)%n
            if panels[i].update_widget():
                self.audio_cursor=(i+1)%n;break
        delay=audio_poll_delay(self.audio.reading(),max(p.display_bar.audio_fps for p in panels),len(panels))
        self.audio_job=self.root.after(delay,self.refresh_audio_widgets)

    def refresh_widgets(self):
        if getattr(self,'game_paused',False):return
        # Stagger expensive compositing across event-loop iterations instead
        # of rendering every visible widget in one Tk callback.
        widgets=[p for p in self.panels.values() if p.bar.is_widget and p.bar.widget_type!='audio' and p.bar.visible and not p.auto_state.hidden]
        n=len(widgets)
        if not n:return
        budget=max(1,min(3,math.ceil(n/8)))
        start=self.widget_cursor%n;drawn=0
        for offset in range(n):
            i=(start+offset)%n
            if widgets[i].update_widget():
                self.widget_cursor=(i+1)%n;drawn+=1
                if drawn>=budget:break

    def on_close(self):
        if self.tray and self.tray.available:self.hide_manager()
        else:self.exit_app()

    def exit_app(self):
        self.show_manager()
        if not messagebox.askyesno('GlasBar LU','Полностью закрыть GlasBar LU и все панели?',parent=self.root):return
        if not self.persist():
            if not messagebox.askyesno('Сохранение','Не удалось сохранить конфигурацию. Закрыть без сохранения? Можно отменить выход и экспортировать JSON в другой файл.',parent=self.root):return
        self.shutdown()

    def shutdown(self):
        if self.closing:return
        self.closing=True
        for job in (self.poll_job,self.audio_job,self.menu_job):
            if job is not None:
                try:self.root.after_cancel(job)
                except tk.TclError:pass
        self.poll_job=self.audio_job=self.menu_job=None
        self.monitor.close();self.audio.close()
        weather=getattr(self,'weather',None)
        if weather is not None:weather.close()
        manager=getattr(self,'process_window',None)
        if manager is not None:manager.close()
        try:
            for settings in list(self.settings.values()):
                try:settings.close()
                except Exception:logging.exception('Settings cleanup')
            self.persist()
        finally:
            for panel in list(self.panels.values()):
                try:panel.destroy()
                except Exception:logging.exception('Panel cleanup')
            self.panels.clear();self.settings.clear()
            if self.tray:
                try:self.tray.close()
                except Exception:logging.exception('Tray cleanup')
            for service in (self.monitor,self.audio,weather):
                if service is None:continue
                if not service.wait_closed(1.0):logging.warning('Worker did not stop within 1 second')
            self.root.destroy()
