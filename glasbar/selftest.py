"""Explicit, isolated entry-point smoke test for Windows packaging."""
from __future__ import annotations
from pathlib import Path
import platform
import sys
import tempfile
import traceback
from . import __version__, native


def run_selftest(report: Path):
    result={'version':__version__,'platform':platform.platform(),'checks':{},'ok':False}
    root=None;presenter=None
    try:
        from .runtime_env import prepare_source_tk_environment
        prepare_source_tk_environment()
        import tkinter as tk
        import PIL, psutil
        from PIL import ImageTk
        from . import renderer, workspaces
        from .model import Config, new_widget, Bar, Shortcut, WIDGET_TYPES
        from .monitor import demo_reading
        from .storage import ConfigStore
        result['checks']['dependencies']={'Pillow':PIL.__version__,'psutil':psutil.__version__}
        if native.IS_WINDOWS:
            import pyaudiowpatch
            result['checks']['audio_import']=True
        with tempfile.TemporaryDirectory(prefix='glasbar-selftest-') as td:
            store=ConfigStore(Path(td)/'config.json');cfg=store.open().config
            cfg=workspaces.create_workspace(cfg,'Smoke test');store.save(cfg)
            if ConfigStore(store.path).open().config!=cfg:raise RuntimeError('Config round-trip')
            result['checks']['config_roundtrip']=True
        images=[renderer.render_panel(new_widget(kind),reading=demo_reading(kind)) for kind in WIDGET_TYPES]
        images.append(renderer.render_panel(Bar(shortcuts=[Shortcut(target='explorer.exe')])))
        result['checks']['renderer']=len(images)
        from .system_shortcuts import PRESETS
        result['checks']['system_shortcuts']={p.key:p.create().icon for p in PRESETS}
        if native.IS_WINDOWS:
            # Native retrieval can legitimately fail on a replaced/limited
            # shell; record actual results instead of misrepresenting fallbacks.
            result['checks']['system_icons']={p.key:renderer.icon_for(p.create(),64) is not None for p in PRESETS}
        else:result['checks']['system_icons']='Windows only' 
        native.init_dpi();root=tk.Tk();root.withdraw()
        photo=ImageTk.PhotoImage(images[0],master=root)
        result['checks']['tk']=photo.width()>0
        # Catch a package that accidentally resolves Tcl/Tk against an
        # unrelated Python installation instead of its extracted assets.
        tcl=Path(str(root.tk.call('info','library'))).resolve()
        tk_dir=Path(str(root.tk.call('set','tk_library'))).resolve()
        if not (tcl/'init.tcl').is_file() or not (tk_dir/'tk.tcl').is_file():
            raise RuntimeError('Tcl/Tk script library is incomplete')
        if native.IS_WINDOWS and getattr(sys,'frozen',False):
            bundle=Path(sys._MEIPASS).resolve()
            if not tcl.is_relative_to(bundle) or not tk_dir.is_relative_to(bundle):
                raise RuntimeError('Frozen Tcl/Tk library escaped the application bundle')
        result['checks']['tcl_tk']=True
        # The frozen release must create and restyle interactive native Tk controls.
        from tkinter import ttk
        from .ui_style import UIStyle
        styling=UIStyle(root);styling.apply(Config())
        clicked=[]
        button=ttk.Button(root,text='Test',style='Accent.TButton',command=lambda:clicked.append(True))
        button.pack();root.update_idletasks();button.invoke()
        if not clicked:raise RuntimeError('UI button command')
        handles=set(root.tk.call('image','names'))
        styling.apply(Config(ui_theme='crimson'));root.update_idletasks()
        if set(root.tk.call('image','names'))!=handles:raise RuntimeError('UI image handles grew during theme switch')
        result['checks']['ui_style']=True
        if native.IS_WINDOWS:
            window=tk.Toplevel(root);window.overrideredirect(True)
            window.geometry('32x32+0+0');window.update_idletasks()
            from PIL import Image
            presenter=native.LayeredPresenter(window)
            surface=Image.new('RGBA',(32,32),(25,90,120,128))
            if not presenter.present(renderer.premultiplied_bgra(surface),0,0,32,32):
                raise RuntimeError('Layered presenter: '+presenter.error)
            result['checks']['layered_window']=True
        result['ok']=True
    except Exception:
        result['error']=traceback.format_exc()
    finally:
        if presenter:presenter.disable()
        if root:
            try:root.destroy()
            except Exception:pass
        from .model import save_json
        save_json(Path(report),result)
    return 0 if result['ok'] else 1
