"""Launch regressions: package import errors are not Tcl/Tk errors."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from unittest import TestCase

ROOT=Path(__file__).resolve().parents[1]
CHECK=ROOT/'tools'/'launch_check.py'
ENTRY=ROOT/'GlasBar_LU.pyw'


class SourceLaunchTests(TestCase):
    def run_script(self,script,*args,cwd=None,env=None,ignore_env=True):
        flags=['-E'] if ignore_env else []
        return subprocess.run([sys.executable,*flags,'-P',str(script),*args],cwd=cwd,env=env,
                              capture_output=True,text=True,timeout=30)

    def test_preflight_safe_path_and_foreign_working_directory(self):
        with tempfile.TemporaryDirectory(prefix='GlasBar ! тест ') as td:
            foreign=Path(td)
            (foreign/'glasbar.py').write_text('raise RuntimeError("Wrong package")')
            env={**os.environ,'PYTHONSAFEPATH':'1','PYTHONPATH':td}
            # Even explicit -P with an inherited PYTHONPATH works: the exact
            # project root is inserted before resolving our package.
            result=self.run_script(CHECK,cwd=foreign,env=env,ignore_env=False)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_main_entry_safe_path_and_foreign_working_directory(self):
        with tempfile.TemporaryDirectory(prefix='GlasBar launch ') as td:
            (Path(td)/'glasbar.py').write_text('raise RuntimeError("Wrong package")')
            result=self.run_script(ENTRY,'--help',cwd=td,env={**os.environ,'PYTHONPATH':td,'PYTHONSAFEPATH':'1'},ignore_env=False)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('--portable',result.stdout)

    def test_python_environment_is_ignored_by_launcher_flags(self):
        with tempfile.TemporaryDirectory() as td:
            # PYTHONHOME would fail before the script ran without -E.
            env={**os.environ,'PYTHONHOME':str(Path(td)/'missing_python'),
                 'PYTHONPATH':td,'PYTHONSAFEPATH':'1'}
            result=self.run_script(CHECK,cwd=td,env=env)
            self.assertEqual(result.returncode,0,result.stderr)

    def mock_project(self,td,runtime):
        root=Path(td)/'Папка с пробелами !';(root/'tools').mkdir(parents=True)
        shutil.copy(CHECK,root/'tools'/'launch_check.py');(root/'GlasBar_LU.pyw').touch()
        (root/'glasbar').mkdir();(root/'glasbar'/'__init__.py').touch()
        if runtime is not None:(root/'glasbar'/'runtime_env.py').write_text(runtime)
        return root/'tools'/'launch_check.py'

    def test_incomplete_archive_reports_source_not_tcl(self):
        with tempfile.TemporaryDirectory() as td:
            result=self.run_script(self.mock_project(td,None),cwd=td)
            self.assertEqual(result.returncode,10,result.stderr)
            self.assertIn('source files missing',result.stderr)
            self.assertNotIn('Tcl/Tk initialization failed',result.stderr)

    def test_broken_package_import_reports_source_not_tcl(self):
        with tempfile.TemporaryDirectory() as td:
            result=self.run_script(self.mock_project(td,'raise ModuleNotFoundError("fixture")'),cwd=td)
            self.assertEqual(result.returncode,10,result.stderr)
            self.assertIn('source import failed',result.stderr)
            self.assertNotIn('Tcl/Tk initialization failed',result.stderr)

    def test_actual_initialization_failure_has_distinct_code(self):
        with tempfile.TemporaryDirectory() as td:
            runtime='def prepare_source_tk_environment():\n    raise RuntimeError("fixture Tcl problem")\n'
            result=self.run_script(self.mock_project(td,runtime),cwd=td)
            self.assertEqual(result.returncode,20,result.stderr)
            self.assertIn('Tcl/Tk initialization failed',result.stderr)
            self.assertNotIn('source import failed',result.stderr)

    def test_batch_uses_absolute_probe_and_preserves_portable_mode(self):
        script=(ROOT/'Start_GlasBar_LU.cmd').read_text(encoding='ascii')
        self.assertNotIn('from glasbar.runtime_env',script)
        self.assertNotIn('cd /d',script)
        self.assertEqual(script.count('"%~dp0tools\\launch_check.py"\nif "%ERRORLEVEL%"=="20" goto tclfailed'),2)
        self.assertEqual(script.count('"%~dp0GlasBar_LU.pyw" --portable'),3)
        self.assertIn('setlocal DisableDelayedExpansion',script)
        self.assertIn('py -3.11 -E -P',script)
