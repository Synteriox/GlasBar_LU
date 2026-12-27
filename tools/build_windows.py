"""Native Windows-only release build. Run with x64 CPython 3.11."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import venv

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from glasbar import __version__
from glasbar.runtime_env import prepare_source_tk_environment

RELEASE=ROOT/'dist'/('V'+__version__)
EXE=RELEASE/'GlasBar_LU.exe'
INSTALLER=RELEASE/'GlasBar_LU_Setup_x64.exe'
SMOKE=RELEASE/'SMOKE_TEST.json'
MANIFEST=RELEASE/'BUILD_MANIFEST.json'
PUBLIC_DOCS=('LICENSE','DISCLAIMER.md','THIRD_PARTY_NOTICES.md','PRIVACY.md')
NOTICE_DIR='THIRD_PARTY_LICENSES'


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def run(args,**kw):
    print('>',subprocess.list2cmdline([str(a) for a in args]),flush=True)
    return subprocess.run([str(a) for a in args],cwd=ROOT,check=True,**kw)


def require_windows():
    if sys.platform!='win32' or sys.version_info[:2]!=(3,11) or struct.calcsize('P')!=8 or platform.machine().lower() not in ('amd64','x86_64'):
        raise RuntimeError('Use native Windows x64 CPython 3.11 (py -3.11). Cross-compilation is not supported.')


def locate_iscc(explicit=None):
    if explicit:
        p=Path(explicit).resolve()
        return p if p.is_file() else None
    opts=[shutil.which('ISCC.exe')]
    for name in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
        base=os.environ.get(name)
        if not base:continue
        for parent in (Path(base),Path(base)/'Programs'):
            opts.append(parent/'Inno Setup 6'/'ISCC.exe')
    return next((Path(p) for p in opts if p and Path(p).is_file()),None)


def file_version_resource():
    return """VSVersionInfo(
  ffi=FixedFileInfo(filevers=(1,2,5,2), prodvers=(1,2,5,2), mask=0x3f, flags=0x2, OS=0x40004, fileType=0x1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName','GlasBar LU'),
    StringStruct('FileDescription','GlasBar LU Desktop Widgets'),
    StringStruct('FileVersion','1.2.5.2'),
    StringStruct('InternalName','GlasBar_LU'),
    StringStruct('OriginalFilename','GlasBar_LU.exe'),
    StringStruct('ProductName','GlasBar LU'),
    StringStruct('ProductVersion','%s')])]),
    VarFileInfo([VarStruct('Translation',[1033,1200])])])""" % __version__


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def build_exe():
    if RELEASE.exists():raise RuntimeError(f'Release directory already exists: {RELEASE}. Move it aside before rebuilding.')
    RELEASE.parent.mkdir(parents=True,exist_ok=True)
    # Stage beside the final release, so a failed test, compiler or smoke
    # check never leaves an empty/partial release directory blocking retry.
    # Same-volume rename publishes only the verified complete artifact set.
    with tempfile.TemporaryDirectory(prefix='.GlasBarRelease-',dir=RELEASE.parent) as stage_dir:
        stage=Path(stage_dir)/'release';stage.mkdir()
        exe=stage/EXE.name;smoke=stage/SMOKE.name;manifest=stage/MANIFEST.name
        with tempfile.TemporaryDirectory(prefix='GlasBarBuild-') as tmp:
            tmp=Path(tmp);env=tmp/'venv'
            venv.EnvBuilder(with_pip=True).create(env)
            python=env/'Scripts'/'python.exe'
            run([python,'-m','pip','install','--only-binary=:all:','-r',ROOT/'requirements-build.txt'])
            run([python,'-m','pip','check'])
            run([python,'-m','unittest','discover','-s','tests','-q'])
            freeze=run([python,'-m','pip','freeze','--all'],capture_output=True,text=True).stdout
            (stage/'DEPENDENCIES_RESOLVED.txt').write_text(freeze,encoding='utf-8')
            run([python,'-E','-P',ROOT/'tools'/'collect_licenses.py',stage/NOTICE_DIR])
            if not (stage/NOTICE_DIR/'INDEX.json').is_file():raise RuntimeError('Third-party notice inventory was not created.')
            for name in PUBLIC_DOCS:shutil.copy2(ROOT/name,stage/name)
            resource=tmp/'version.txt';resource.write_text(file_version_resource(),encoding='utf-8')
            run([python,'-m','PyInstaller','--noconfirm','--clean','--windowed','--onefile','--noupx',
                 '--name','GlasBar_LU','--version-file',resource,'--icon',ROOT/'assets'/'glasbar.ico',
                 '--add-data',str(ROOT/'assets'/'glasbar.ico')+';assets','--collect-all','pyaudiowpatch',
                 '--specpath',tmp,'--workpath',tmp/'work','--distpath',stage,ROOT/'GlasBar_LU.pyw'])
        try:
            run([exe,'--self-test',smoke],timeout=120)
            report=json.loads(smoke.read_text(encoding='utf-8'))
            if not report.get('ok') or report.get('version')!=__version__ or not report.get('checks',{}).get('layered_window') or not report.get('checks',{}).get('tcl_tk'):
                raise RuntimeError('Packaged smoke test failed.')
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
            # Keep diagnostics, not the unverified executable. The unique
            # staging name also prevents overwriting an earlier failure log.
            if smoke.is_file():
                diagnostic=RELEASE.parent/f'{RELEASE.name}-{Path(stage_dir).name}.failed-smoke.json'
                shutil.copy2(smoke,diagnostic)
                raise RuntimeError(f'Packaged smoke test failed. See {diagnostic}') from exc
            raise
        write_json(manifest,{'version':__version__,'architecture':'x64','exe_sha256':sha(exe),'smoke_sha256':sha(smoke),'python':sys.version,'platform':platform.platform(),'signed':False})
        (stage/'Start_Portable.cmd').write_text('@echo off\nstart "" "%~dp0GlasBar_LU.exe" --portable\n',encoding='ascii')
        shutil.copy2(ROOT/'WINDOWS_TEST_CHECKLIST.md',stage/'WINDOWS_TEST_CHECKLIST.md')
        if RELEASE.exists():raise RuntimeError(f'Release directory already exists: {RELEASE}. Move it aside before rebuilding.')
        stage.rename(RELEASE)


def build_installer(iscc):
    if not all(p.is_file() for p in (EXE,SMOKE,MANIFEST)):
        raise RuntimeError('No verified EXE release found. Run Build_EXE_Windows.cmd successfully first.')
    manifest=json.loads(MANIFEST.read_text(encoding='utf-8'))
    if manifest.get('version')!=__version__ or manifest.get('exe_sha256')!=sha(EXE) or manifest.get('smoke_sha256')!=sha(SMOKE):
        raise RuntimeError('EXE or smoke report is different from the verified build.')
    if not all((RELEASE/name).is_file() for name in PUBLIC_DOCS) or not (RELEASE/NOTICE_DIR/'INDEX.json').is_file():
        raise RuntimeError('Release lacks the legal notice files. Rebuild the EXE from the GitHub source package first.')
    if INSTALLER.exists():raise RuntimeError('Installer already exists; move it aside before rebuilding.')
    run([iscc,f'/DReleaseDir={RELEASE}',f'/DReleaseVersion={__version__}',ROOT/'installer'/'GlasBar_LU.iss'])
    if not INSTALLER.is_file():raise RuntimeError('Installer compiler did not produce the expected file.')
    manifest['installer_sha256']=sha(INSTALLER);write_json(MANIFEST,manifest)


def write_checksums():
    files=[p for p in (EXE,INSTALLER,SMOKE,MANIFEST,RELEASE/'DEPENDENCIES_RESOLVED.txt') if p.is_file()]
    files += [RELEASE/name for name in PUBLIC_DOCS if (RELEASE/name).is_file()]
    files += sorted(p for p in (RELEASE/NOTICE_DIR).rglob('*') if p.is_file())
    (RELEASE/'SHA256SUMS.txt').write_text(''.join(f'{sha(p)}  {p.relative_to(RELEASE).as_posix()}\n' for p in files),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--exe-only',action='store_true')
    modes.add_argument('--installer-only',action='store_true')
    parser.add_argument('--iscc',help='Explicit path to Inno Setup 6 ISCC.exe')
    args=parser.parse_args()
    try:
        require_windows()
        if not args.installer_only:
            prepare_source_tk_environment()
            import tkinter as tk
            try:tk.Tcl() # actual init.tcl load, not just Python module import
            except tk.TclError as exc:raise RuntimeError('Tcl/Tk initialization failed. Repair Python 3.11 Tcl/Tk support: '+str(exc)) from exc
            build_exe()
        if not args.exe_only:
            iscc=locate_iscc(args.iscc)
            if not iscc:
                if not args.installer_only:write_checksums()
                raise RuntimeError('Inno Setup 6.3+ compiler not found. EXE (if built) remains in dist. Install Inno Setup, then run Build_Installer_Windows.cmd.')
            build_installer(iscc)
        write_checksums();print('Output:',RELEASE)
        return 0
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print('Build stopped:',exc,file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main())
