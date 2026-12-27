"""Isolate Tcl/Tk and PyInstaller runtime environment from external programs."""
from __future__ import annotations
from contextlib import contextmanager
import ntpath
import os
from pathlib import Path
import re
import sys

TK_VARIABLES = (('TCL_LIBRARY', 'tcl', 'init.tcl'), ('TK_LIBRARY', 'tk', 'tk.tcl'))


def is_mei_path(value):
    """Match extraction directory components, not arbitrary substrings."""
    return any(re.fullmatch(r'_MEI[^/\\]*', part, re.IGNORECASE)
               for part in re.split(r'[/\\]+', str(value)))


def prepare_source_tk_environment(environ=None, *, platform=None, frozen=None,
                                  base_prefix=None, versions=None):
    """Before initializing Tk in Windows source mode, ignore stale bundle
    paths and restore the installed interpreter's own Tcl/Tk when available.

    Valid user-supplied non-bundle paths and the frozen runtime are preserved.
    No registry changes or modification of the parent process environment.
    """
    if platform is None:platform=sys.platform
    if frozen is None:frozen=bool(getattr(sys,'frozen',False))
    if platform!='win32' or frozen:return
    if environ is None:environ=os.environ
    for name,_,marker in TK_VARIABLES:
        value=environ.get(name)
        if value and (is_mei_path(value) or not (Path(value)/marker).is_file()):
            environ.pop(name,None)
    if versions is None:
        import _tkinter
        versions=(_tkinter.TCL_VERSION,_tkinter.TK_VERSION)
    base=Path(base_prefix if base_prefix is not None else sys.base_prefix)/'tcl'
    for (name,prefix,marker),version in zip(TK_VARIABLES,versions):
        if not environ.get(name):
            candidate=base/(prefix+version)
            if (candidate/marker).is_file():environ[name]=str(candidate)


def _inside_bundle(value, bundle):
    # Windows path semantics regardless of where portable unit tests run.
    if not value or not bundle:return False
    value=ntpath.normcase(ntpath.normpath(value.strip('"')))
    bundle=ntpath.normcase(ntpath.normpath(str(bundle)))
    try:return ntpath.commonpath((value,bundle))==bundle
    except ValueError:return False


@contextmanager
def external_launch_environment(environ=None, *, bundle=None, set_dll_directory=None):
    """Temporarily prevent our Tcl/Tk and bundle DLL search paths leaking
    through ShellExecute, which does not accept a per-launch environment.
    Restore all process-local values even on failed launches.
    """
    if environ is None:environ=os.environ
    saved={name:environ.get(name) for name,_,_ in TK_VARIABLES}
    old_path=environ.get('PATH');dll_reset=False
    try:
        # Even a valid Tcl path could belong to a different interpreter than
        # the program launched by the user. Do not pass ours to that program.
        for name in saved:environ.pop(name,None)
        if bundle and old_path is not None:
            environ['PATH']=';'.join(p for p in old_path.split(';') if not _inside_bundle(p,bundle))
        if bundle and set_dll_directory is not None:
            if not set_dll_directory(None):raise OSError('Не удалось изолировать путь DLL при запуске ярлыка')
            dll_reset=True
        yield
    finally:
        try:
            if dll_reset and not set_dll_directory(str(bundle)):
                # Tcl is already initialized, but do not silently ignore a
                # failure that may affect a later lazy native dependency.
                import logging
                logging.error('Could not restore PyInstaller DLL directory')
        finally:
            if bundle and old_path is not None:environ['PATH']=old_path
            for name,value in saved.items():
                if value is None:environ.pop(name,None)
                else:environ[name]=value
