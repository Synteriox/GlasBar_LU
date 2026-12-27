"""Windows GUI entry point for GlasBar LU."""
from pathlib import Path
import argparse, logging, sys
from logging.handlers import RotatingFileHandler

# Source launches may inherit PYTHONSAFEPATH or run with -P. Resolve our
# package relative to the actual entry point, never the current directory.
# PyInstaller already sets the frozen package path; leave it untouched.
if not getattr(sys,'frozen',False):
    source_root=Path(__file__).resolve().parent
    if not (source_root/'glasbar'/'__init__.py').is_file():
        raise SystemExit('GlasBar LU source package is missing. Extract the entire archive.')
    sys.path.insert(0,str(source_root))

from glasbar import native
from glasbar.runtime_env import prepare_source_tk_environment
from glasbar.model import config_path


def configure_logging(folder):
    try:
        folder.mkdir(parents=True,exist_ok=True)
        handler=RotatingFileHandler(folder/'glasbar-error.log',maxBytes=512*1024,backupCount=2,encoding='utf-8')
        logging.basicConfig(handlers=[handler],level=logging.WARNING,format='%(asctime)s %(levelname)s %(message)s')
    except OSError:logging.basicConfig(level=logging.WARNING)


def main():
    parser=argparse.ArgumentParser(description='GlasBar LU — панели быстрого запуска')
    parser.add_argument('--portable',action='store_true',help='Хранить config.json рядом с программой')
    parser.add_argument('--start-hidden',action='store_true',help='Запустить виджеты без окна менеджера, если доступен трей')
    parser.add_argument('--self-test',type=Path,metavar='REPORT_JSON',help='Проверить сборку, не открывая пользовательскую конфигурацию')
    args=parser.parse_args()
    if args.self_test:
        from glasbar.selftest import run_selftest
        return run_selftest(args.self_test)
    path=config_path(args.portable);configure_logging(path.parent)
    root=None;handle=None;app=None
    try:
        prepare_source_tk_environment()
        import tkinter as tk
        from tkinter import messagebox
        native.init_dpi()
        ok,handle=native.single_instance()
        if not ok:
            if not args.start_hidden:
                root=tk.Tk();root.withdraw()
                messagebox.showinfo('GlasBar LU','Приложение уже запущено. Открой его через значок в системном трее или меню панели.',parent=root)
            return 0
        root=tk.Tk();root.withdraw()
        def callback_exception(exc_type,exc,tb):
            logging.error('GUI callback',exc_info=(exc_type,exc,tb))
            messagebox.showerror('GlasBar LU',f'Ошибка интерфейса: {exc}\nПодробности: glasbar-error.log',parent=root)
        root.report_callback_exception=callback_exception
        from glasbar.ui import App
        if not native.IS_WINDOWS:
            messagebox.showwarning('GlasBar LU','Windows-интеграции в текущей ОС недоступны.',parent=root)
        root.deiconify();app=App(root,path,args.portable)
        if args.start_hidden and app.tray and app.tray.available:app.hide_manager()
        root.mainloop()
    except Exception as exc:
        logging.exception('Startup error')
        if root is not None:
            try:messagebox.showerror('GlasBar LU',f'Ошибка запуска: {exc}\nПодробности: glasbar-error.log',parent=root)
            except Exception:pass
        elif native.IS_WINDOWS:
            try:native.user.MessageBoxW(None,f'Ошибка запуска: {exc}','GlasBar LU',0x10)
            except Exception:pass
        return 1
    finally:
        if app is not None and not app.closing:
            try:app.shutdown()
            except Exception:logging.exception('Shutdown')
        if root is not None:
            try:root.destroy()
            except tk.TclError:pass
        native.release_instance(handle)
    return 0


if __name__=='__main__':raise SystemExit(main())
