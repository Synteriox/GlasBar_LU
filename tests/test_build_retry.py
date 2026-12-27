"""Transactional release publishing tests (no compiler or network required)."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import json
import subprocess
from tools import build_windows as build


class BuildRetryTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.release=Path(temp.name)/'dist'/('V'+build.__version__)
        self.exe=self.release/'GlasBar_LU.exe'
        self.smoke=self.release/'SMOKE_TEST.json'
        self.manifest=self.release/'BUILD_MANIFEST.json'
        replacements=patch.multiple(build,RELEASE=self.release,EXE=self.exe,SMOKE=self.smoke,MANIFEST=self.manifest,INSTALLER=self.release/'GlasBar_LU_Setup_x64.exe')
        replacements.start();self.addCleanup(replacements.stop)
        venv=patch.object(build.venv,'EnvBuilder');venv.start();self.addCleanup(venv.stop)
        self.commands=[]
        self.fail_tests=False;self.fail_smoke=False
        run=patch.object(build,'run',side_effect=self.simulate);run.start();self.addCleanup(run.stop)

    def simulate(self,args,**kwargs):
        self.commands.append([str(a) for a in args])
        self.assertFalse(self.release.exists(),'Unverified release was exposed before smoke test')
        if 'unittest' in args and self.fail_tests:raise subprocess.CalledProcessError(1,args)
        if any(Path(str(arg)).name=='collect_licenses.py' for arg in args):
            dest=Path(args[-1]);dest.mkdir();(dest/'INDEX.json').write_text('{}',encoding='utf-8')
        if 'PyInstaller' in args:
            stage=Path(args[args.index('--distpath')+1]);self.assertEqual(stage.parent.parent,self.release.parent)
            (stage/self.exe.name).write_bytes(b'fake compiler result - test fixture only')
        if '--self-test' in args:
            reports={'version':build.__version__,'ok':not self.fail_smoke,'checks':{'layered_window':True,'tcl_tk':True}}
            Path(args[-1]).write_text(json.dumps(reports),encoding='utf-8')
            if self.fail_smoke:raise subprocess.CalledProcessError(1,args)
        return SimpleNamespace(stdout='test-package==1.0\n')

    def test_test_failure_does_not_block_retry(self):
        self.fail_tests=True
        with self.assertRaises(subprocess.CalledProcessError):build.build_exe()
        self.assertFalse(self.release.exists());self.assertEqual(list(self.release.parent.iterdir()),[])
        self.fail_tests=False;build.build_exe()
        self.assertTrue(self.exe.is_file());self.assertTrue(self.manifest.is_file())

    def test_smoke_failure_keeps_diagnostic_not_unverified_exe(self):
        self.fail_smoke=True
        with self.assertRaisesRegex(RuntimeError,'failed-smoke.json'):build.build_exe()
        self.assertFalse(self.release.exists())
        files=list(self.release.parent.iterdir());self.assertEqual(len(files),1)
        self.assertTrue(files[0].name.endswith('.failed-smoke.json'))
        self.assertFalse(json.loads(files[0].read_text(encoding='utf-8'))['ok'])
        self.assertFalse(list(self.release.parent.rglob('*.exe')))

    def test_verified_manifest_and_existing_release_guard(self):
        build.build_exe();manifest=json.loads(self.manifest.read_text(encoding='utf-8'))
        self.assertEqual(manifest['exe_sha256'],build.sha(self.exe))
        self.assertEqual(manifest['smoke_sha256'],build.sha(self.smoke))
        self.assertTrue((self.release/'Start_Portable.cmd').is_file())
        self.assertTrue((self.release/'WINDOWS_TEST_CHECKLIST.md').is_file())
        for name in build.PUBLIC_DOCS:self.assertEqual((self.release/name).read_bytes(),(build.ROOT/name).read_bytes())
        self.assertTrue((self.release/build.NOTICE_DIR/'INDEX.json').is_file())
        build.write_checksums();self.assertIn(build.sha(self.exe),(self.release/'SHA256SUMS.txt').read_text())
        sums=(self.release/'SHA256SUMS.txt').read_text(encoding='utf-8')
        self.assertIn('  LICENSE\n',sums);self.assertIn('  THIRD_PARTY_LICENSES/INDEX.json\n',sums)
        before=self.exe.read_bytes();commands=len(self.commands)
        with self.assertRaisesRegex(RuntimeError,'already exists'):build.build_exe()
        self.assertEqual(self.exe.read_bytes(),before);self.assertEqual(len(self.commands),commands)

    def test_installer_without_verified_release_fails_with_instructions(self):
        with self.assertRaisesRegex(RuntimeError,'Run Build_EXE_Windows.cmd successfully first'):build.build_installer(Path('ISCC.exe'))
        self.assertEqual(self.commands,[])
