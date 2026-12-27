"""Read-only Windows desktop diagnostic. No registry writes or uploads."""
import argparse
import json
from datetime import datetime
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from glasbar import __version__, native


def describe(h):
    if not h or not native.IsWindow(h):return None
    pid=native._window_pid(h)
    geometry=native._monitor_geometry(h)
    return {'hwnd':int(h),'pid':pid,'process':native._process_name(pid),
            'class':native._window_class(h),'visible':bool(native.IsWindowVisible(h)),
            'minimized':bool(native.IsIconic(h)),'cloaked':native._cloaked(h),
            'topmost':native._is_topmost(h),'rect':geometry[0] if geometry else None,
            'monitor':geometry[1] if geometry else None}


def snapshot():
    host=native.desktop_host()
    layers=[]
    for z,h in enumerate(native._top_level_windows()):
        cls=native._window_class(h)
        # Only known desktop surfaces and Tk top-level windows. No window
        # titles, executable paths, command lines or file contents are exported.
        if cls in native.DESKTOP_CLASSES or cls=='TkTopLevel':
            info=describe(h)
            if info:layers.append({'z':z,**info})
        if len(layers)>=100:break
    return {'time':datetime.now().astimezone().isoformat(timespec='seconds'),
            'registered_shell':describe(native.GetShellWindow()),
            'desktop_host':describe(host),'foreground':describe(native.GetForegroundWindow()),
            'fullscreen_detected':native.fullscreen_foreground(), 'layers':layers}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds',type=int,default=15,choices=range(1,61),metavar='1..60')
    args=parser.parse_args()
    if not native.IS_WINDOWS:
        print('This diagnostic requires Windows.');return 2
    native.init_dpi()
    print('Open desktop context menu, Explorer and click the desktop during the next',args.seconds,'seconds.',flush=True)
    samples=[]
    for i in range(args.seconds):
        samples.append(snapshot())
        if i+1<args.seconds:time.sleep(1)
    path=Path.cwd()/f'DESKTOP_DIAGNOSTIC_{datetime.now():%Y%m%d_%H%M%S}.json'
    with path.open('x',encoding='utf-8') as f:
        json.dump({'glasbar_version':__version__,'samples':samples},f,ensure_ascii=False,indent=2)
    print('Saved locally:',path)
    return 0


if __name__=='__main__':raise SystemExit(main())
