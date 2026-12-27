"""Lightweight shared ttk style; no per-window renderer or animation timers."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk
from weakref import WeakSet
from PIL import Image,ImageDraw,ImageTk
from .appearance import palette, mix, ink, normalize_preferences
from . import native

# Small shared state sprites; reused in place on every palette change.
BUTTON_STATES=('normal','hover','pressed','focus','disabled')
BUTTON_VARIANTS=('secondary','primary')
CHECK_STATES=('normal','selected','focus','focus_selected','disabled','disabled_selected')
TAB_STATES=('normal','active','selected','focus')
SPRITE_COUNT=len(BUTTON_VARIANTS)*len(BUTTON_STATES)+len(CHECK_STATES)+len(TAB_STATES)

def button_colors(p,variant,state):
    if variant=='primary':
        fill={'normal':p.accent,'hover':mix(p.accent,'#ffffff',.12),
              'pressed':mix(p.accent,p.bg,.12),'focus':p.accent,
              'disabled':p.input}[state]
        border=p.fg if state=='focus' else fill
    else:
        fill={'normal':p.surface,'hover':p.hover,'pressed':p.pressed,
              'focus':p.input,'disabled':p.bg}[state]
        border=p.accent if state=='focus' else (p.surface if state=='disabled' else p.border)
    return fill,border

def button_sprite(p,variant,state,size=28):
    """Tiny reusable 9-slice image, supersampled just when appearance changes."""
    q=3;radius=max(4,round(size*.26))
    im=Image.new('RGBA',(size*q,size*q),(0,0,0,0))
    draw=ImageDraw.Draw(im);fill,border=button_colors(p,variant,state)
    draw.rounded_rectangle((1,1,size*q-2,size*q-2),radius*q,fill=fill,outline=border,width=q)
    return im.resize((size,size),Image.Resampling.LANCZOS)

def check_sprite(p,state,size=24):
    q=3;im=Image.new('RGBA',(size*q,size*q),(0,0,0,0))
    draw=ImageDraw.Draw(im);selected='selected' in state;disabled='disabled' in state;focused='focus' in state
    extent=max(12,round(size*.66));x=1;y=(size-extent)/2
    border=p.accent if focused else (p.border if not disabled else p.surface)
    fill=(p.input if disabled else p.accent) if selected else p.input
    draw.rounded_rectangle((round(x*q),round(y*q),round((x+extent)*q),round((y+extent)*q)),
        radius=round(extent*.22*q),fill=fill,outline=p.fg if selected and focused else border,width=q)
    if selected:
        points=[(x+extent*.23,y+extent*.51),(x+extent*.43,y+extent*.70),(x+extent*.80,y+extent*.30)]
        draw.line([(round(a*q),round(b*q)) for a,b in points],fill=p.disabled if disabled else p.accent_ink,
            width=max(q,round(extent*.12*q)),joint='curve')
    return im.resize((size,size),Image.Resampling.LANCZOS)

def tab_sprite(p,state,size=24):
    fill=p.input if state in ('selected','focus') else p.hover if state=='active' else p.surface
    q=3;im=Image.new('RGBA',(size*q,size*q))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((1,1,size*q-2,size*q-2),radius=round(size*.20*q),fill=fill,
                        outline=p.accent if state=='focus' else p.border if state=='selected' else fill,width=q)
    return im.resize((size,size),Image.Resampling.LANCZOS)


class UIStyle:
    def __init__(self,root):
        self.root=root;self.style=ttk.Style(root)
        self.style.theme_use('clam')
        self.windows=WeakSet();self.images={};self.installed=False
        self.rounded=True;self.preferences=None;self.palette=palette()
        # Tk scaling is pixels/point. Size sprites once, not on resize.
        self.scale=max(.8,min(2.5,float(root.tk.call('tk','scaling'))/1.33333333))
        self.sprite_size=max(20,round(24*self.scale))
        self.original_layouts={name:self.style.layout(name) for name in ('TButton','Accent.TButton','TCheckbutton','TNotebook.Tab')}
        self.register(root)
    def register(self,window):
        if window in self.windows:return
        self.windows.add(window)
        # Bind to a real decorated toplevel only. Desktop panels never register.
        window.bind('<Map>',lambda e,w=window:self.apply_window(w) if e.widget is w else None,add='+')
        window.bind('<Destroy>',lambda e,w=window:self.windows.discard(w) if e.widget is w else None,add='+')
        if self.preferences is not None:self.apply_window(window)
    def apply_window(self,window):
        if self.preferences is None:return
        try:
            if not window.winfo_exists():return
            # Check nonmapped toplevels later at Map, so no HWND is created
            # merely to style a hidden manager.
            window.configure(background=self.palette.bg)
            if not window.winfo_ismapped():return
            _,_,opacity,blur=self.preferences
            # The alpha attribute affects the ENTIRE window including text.
            # Keep the default opaque and don't introduce layering on default.
            previous=getattr(window,'_glas_opacity',100)
            if previous!=opacity:
                try:window.attributes('-alpha',opacity/100)
                except tk.TclError:pass
                else:window._glas_opacity=opacity
            if native.IS_WINDOWS:
                handle=native.hwnd(window)
                desktop_signature=(handle,blur,opacity)
                if getattr(window,'_glas_chrome',None)!=desktop_signature:
                    native.request_dark_caption(handle)
                    if blur or getattr(window,'_glas_blur',False):
                        window._glas_blur=native.request_native_blur(handle,blur) if blur else False
                        if not blur:native.request_native_blur(handle,False)
                    window._glas_chrome=desktop_signature
        except (tk.TclError,OSError,AttributeError):pass
    def _sprites(self):
        if not self.rounded:return
        try:
            def save(key,im):
                if key not in self.images:self.images[key]=ImageTk.PhotoImage(im,master=self.root)
                else:self.images[key].paste(im)
            for variant in BUTTON_VARIANTS:
                for state in BUTTON_STATES:save((variant,state),button_sprite(self.palette,variant,state,self.sprite_size))
            for state in CHECK_STATES:save(('check',state),check_sprite(self.palette,state,self.sprite_size))
            for state in TAB_STATES:save(('tab',state),tab_sprite(self.palette,state,self.sprite_size))
            if not self.installed:
                b=max(5,round(self.sprite_size*.34))
                for variant,stylename in (('secondary','TButton'),('primary','Accent.TButton')):
                    name='Glasbar.'+variant+'.surface'
                    img=lambda state:self.images[(variant,state)]
                    self.style.element_create(name,'image',img('normal'),
                        ('disabled',img('disabled')),('pressed',img('pressed')),
                        ('focus',img('focus')),('active',img('hover')),border=b,padding=2,sticky='nsew')
                    self.style.layout(stylename,[(name,{'sticky':'nsew','children':[
                        ('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})])
                # Keep normal Tk commands, keyboard navigation and accessibility;
                # only drawing elements of the check and tab widgets change.
                img=lambda state:self.images[('check',state)]
                self.style.element_create('Glasbar.check.indicator','image',img('normal'),
                    ('disabled','selected',img('disabled_selected')),('disabled',img('disabled')),
                    ('focus','selected',img('focus_selected')),('focus',img('focus')),('selected',img('selected')))
                self.style.layout('TCheckbutton',[('Checkbutton.padding',{'sticky':'nsew','children':[
                    ('Glasbar.check.indicator',{'side':'left','sticky':''}),
                    ('Checkbutton.label',{'side':'left','sticky':'nsew'})]})])
                img=lambda state:self.images[('tab',state)]
                self.style.element_create('Glasbar.tab.surface','image',img('normal'),
                    ('selected','focus',img('focus')),('selected',img('selected')),('active',img('active')),
                    border=b,padding=2,sticky='nsew')
                self.style.layout('TNotebook.Tab',[('Glasbar.tab.surface',{'sticky':'nsew','children':[
                    ('Notebook.padding',{'sticky':'nsew','children':[('Notebook.label',{'sticky':'nsew'})]})]})])
                self.installed=True
        except (tk.TclError,ValueError,RuntimeError):
            # Preserve the functional built-in theme if custom elements are unavailable.
            self.rounded=False
            for name,layout in self.original_layouts.items():
                try:self.style.layout(name,layout)
                except tk.TclError:pass
    def apply(self,config):
        values=normalize_preferences(config.ui_theme,config.ui_accent,config.ui_opacity,config.ui_blur)
        if values==self.preferences:return self.palette
        old=self.preferences;self.preferences=values
        p=palette(values[0],values[1]);colors_changed=old is None or old[:2]!=values[:2]
        self.palette=p;s=self.style
        if colors_changed:
            self._sprites()
            self.root.option_add('*Menu.font',('Segoe UI',10))
            self.root.option_add('*Listbox.font',('Segoe UI',10))
            for key,color in (('background',p.surface),('foreground',p.fg),
                    ('activeBackground',p.selected),('activeForeground',p.fg),('disabledForeground',p.disabled)):
                self.root.option_add('*Menu.'+key,color)
            self.root.option_add('*Menu.borderWidth',1)
            for key,color in (('background',p.input),('foreground',p.fg),
                              ('selectBackground',p.selected),('selectForeground',p.fg)):
                self.root.option_add('*TCombobox*Listbox.'+key,color)
            s.configure('.',background=p.bg,foreground=p.fg,fieldbackground=p.input,
                bordercolor=p.border,lightcolor=p.border,darkcolor=p.border,troughcolor=p.bg,
                focuscolor=p.accent,font=('Segoe UI',10))
            s.configure('TFrame',background=p.bg)
            s.configure('Card.TFrame',background=p.surface,relief='solid',borderwidth=1,bordercolor=p.border)
            s.configure('CardInner.TFrame',background=p.surface)
            s.configure('TLabel',background=p.bg,foreground=p.fg)
            s.configure('Title.TLabel',foreground=p.fg,font=('Segoe UI',24,'bold'))
            s.configure('Muted.TLabel',foreground=p.muted)
            s.configure('Success.TLabel',foreground=p.success)
            s.configure('Error.TLabel',foreground=p.danger)
            s.configure('Section.TLabel',foreground=p.fg,font=('Segoe UI',12,'bold'))
            s.configure('Value.TLabel',foreground=p.accent,font=('Consolas',10,'bold'))
            s.configure('Card.TLabel',background=p.surface,foreground=p.fg)
            s.configure('CardMuted.TLabel',background=p.surface,foreground=p.muted)
            s.configure('CardSection.TLabel',background=p.surface,foreground=p.fg,font=('Segoe UI',11,'bold'))
            s.configure('TButton',background=p.surface,foreground=p.fg,width=0,padding=(10,6),relief='flat',
                        focusthickness=1,focuscolor=p.accent,borderwidth=1)
            s.map('TButton',background=[('disabled',p.bg),('pressed',p.pressed),('active',p.hover)],
                  foreground=[('disabled',p.disabled),('!disabled',p.fg)])
            s.configure('TMenubutton',background=p.surface,foreground=p.fg,arrowcolor=p.muted,padding=(10,6),relief='flat',borderwidth=1)
            s.map('TMenubutton',background=[('disabled',p.bg),('pressed',p.pressed),('active',p.hover)],foreground=[('disabled',p.disabled),('!disabled',p.fg)])
            s.configure('Accent.TButton',background=p.bg if self.rounded else p.accent,foreground=p.accent_ink,font=('Segoe UI',10,'bold'))
            s.map('Accent.TButton',background=[('disabled',p.bg),('pressed',p.bg),('active',p.bg)] if self.rounded else [('disabled',p.input),('pressed',mix(p.accent,p.bg,.12)),('active',mix(p.accent,'#ffffff',.12))],
                  foreground=[('disabled',p.disabled),('pressed',ink(mix(p.accent,p.bg,.12))),('active',ink(mix(p.accent,'#ffffff',.12))),('!disabled',p.accent_ink)])
            s.configure('Danger.TButton',foreground=p.danger)
            s.map('Danger.TButton',foreground=[('disabled',p.disabled),('!disabled',p.danger)])
            s.configure('Swatch.TButton',padding=(4,4),font=('Segoe UI',8))
            s.configure('TEntry',fieldbackground=p.input,foreground=p.fg,insertcolor=p.accent,padding=(9,7),relief='flat')
            s.map('TEntry',bordercolor=[('focus',p.accent),('!focus',p.border)],foreground=[('disabled',p.disabled)])
            s.configure('TCombobox',fieldbackground=p.input,foreground=p.fg,background=p.surface,
                        arrowcolor=p.muted,padding=(8,6),arrowsize=max(13,round(13*self.scale)))
            s.map('TCombobox',fieldbackground=[('readonly',p.input),('disabled',p.surface)],
                  foreground=[('disabled',p.disabled),('readonly',p.fg)],selectbackground=[('readonly',p.input)],selectforeground=[('readonly',p.fg)],
                  bordercolor=[('focus',p.accent)])
            s.configure('Treeview',background=p.surface,fieldbackground=p.surface,foreground=p.fg,
                        rowheight=max(28,round(32*self.scale)),borderwidth=0,relief='flat')
            s.configure('Treeview.Heading',background=p.input,foreground=p.muted,padding=(10,9),
                        font=('Segoe UI',9,'bold'),relief='flat',borderwidth=1)
            s.map('Treeview.Heading',background=[('active',p.hover)])
            s.map('Treeview',background=[('selected',p.selected)],foreground=[('selected',p.fg)])
            s.configure('TNotebook',background=p.bg,borderwidth=0,tabmargins=(0,0,0,0))
            s.configure('TNotebook.Tab',padding=(12,7),background=p.surface,foreground=p.muted,borderwidth=0,lightcolor=p.surface,darkcolor=p.surface,bordercolor=p.border)
            s.map('TNotebook.Tab',background=[('selected',p.input),('active',p.hover)],
                  foreground=[('selected',p.accent),('active',p.fg)])
            s.configure('TCheckbutton',background=p.bg,foreground=p.fg,padding=(0,5),indicatorcolor=p.input)
            s.map('TCheckbutton',background=[('active',p.bg)],foreground=[('disabled',p.disabled)],
                  indicatorcolor=[('selected',p.accent),('!selected',p.input)])
            s.configure('TScale',background=p.accent,troughcolor=p.input)
            s.configure('TLabelframe',background=p.bg,foreground=p.fg,bordercolor=p.border,relief='solid',borderwidth=1)
            s.configure('TLabelframe.Label',background=p.bg,foreground=p.muted)
            for orient in ('Vertical','Horizontal'):
                name=orient+'.TScrollbar'
                s.configure(name,background=p.border,troughcolor=p.bg,arrowcolor=p.muted,
                            bordercolor=p.bg,lightcolor=p.border,darkcolor=p.border,arrowsize=max(10,round(11*self.scale)),borderwidth=0)
                s.map(name,background=[('pressed',p.accent),('active',p.muted)])
            s.configure('TSeparator',background=p.border)
        for window in list(self.windows):self.apply_window(window)
        return p

def tree_tags(tree,p):
    tree.tag_configure('even',background=p.surface)
    tree.tag_configure('odd',background=p.stripe)
    tree.tag_configure('hidden',foreground=p.muted)
    tree.tag_configure('top',foreground=p.accent)
