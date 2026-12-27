"""Source-launch preflight with distinct exit codes for source and Tcl/Tk."""
from pathlib import Path
import sys
import traceback

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ERROR = 10
TCL_ERROR = 20


def main():
    # -P / PYTHONSAFEPATH may omit the script directory; the script itself
    # also lives in tools/, not the package root. Never use cwd to import.
    required = ('GlasBar_LU.pyw', 'glasbar/__init__.py', 'glasbar/runtime_env.py')
    missing = [name for name in required if not (PROJECT_ROOT/name).is_file()]
    if missing:
        print('GlasBar LU source files missing: '+', '.join(missing), file=sys.stderr)
        return SOURCE_ERROR
    sys.path.insert(0,str(PROJECT_ROOT))
    try:
        from glasbar.runtime_env import prepare_source_tk_environment
    except Exception:
        print('GlasBar LU source import failed:',file=sys.stderr)
        traceback.print_exc()
        return SOURCE_ERROR
    try:
        prepare_source_tk_environment()
        import tkinter as tk
        # Verify Tcl loads its scripts. On the target OS verify Tk too;
        # the root is immediately withdrawn and destroyed.
        if sys.platform=='win32':
            root=tk.Tk()
            try:root.withdraw()
            finally:root.destroy()
        else:
            tk.Tcl()
    except Exception:
        print('Tcl/Tk initialization failed:',file=sys.stderr)
        traceback.print_exc()
        return TCL_ERROR
    return 0


if __name__=='__main__':raise SystemExit(main())
