from contextlib import ExitStack
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace
import os,sys,tempfile
from glasbar import native
from glasbar.runtime_env import (
    is_mei_path, prepare_source_tk_environment, external_launch_environment
)

class RuntimeEnvironmentTests(TestCase):
    def make_tk(self,root):
        tcl=root/'tcl'/'tcl8.6';tk=root/'tcl'/'tk8.6'
        tcl.mkdir(parents=True);tk.mkdir(parents=True)
        (tcl/'init.tcl').touch();(tk/'tk.tcl').touch()
        return tcl,tk

    def test_stale_pyinstaller_paths_replaced_with_stock_libraries(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);tcl,tk=self.make_tk(root)
            env={'TCL_LIBRARY':r'C:\Users\TestUser\AppData\Local\Temp\_MEIexample123\_tcl_data',
                 'TK_LIBRARY':r'C:\Users\TestUser\AppData\Local\Temp\_MEIexample123\_tk_data','OTHER':'keep'}
            prepare_source_tk_environment(env,platform='win32',frozen=False,base_prefix=root,versions=('8.6','8.6'))
            self.assertEqual(env,{'TCL_LIBRARY':str(tcl),'TK_LIBRARY':str(tk),'OTHER':'keep'})

    def test_even_existing_old_mei_path_is_not_used_by_source(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);tcl,tk=self.make_tk(root)
            bundle=root/'_MEI123'/'_tcl_data';bundle.mkdir(parents=True);(bundle/'init.tcl').touch()
            env={'TCL_LIBRARY':str(bundle)}
            prepare_source_tk_environment(env,platform='win32',frozen=False,base_prefix=root,versions=('8.6','8.6'))
            self.assertEqual(env['TCL_LIBRARY'],str(tcl))
        self.assertTrue(is_mei_path(r'C:\TEMP\_MeI123\_tcl_data'))
        self.assertFalse(is_mei_path(r'C:\TEMP\my_MEI123\tcl'))

    def test_valid_custom_path_preserved_and_missing_stock_not_fabricated(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);custom=root/'custom';custom.mkdir();(custom/'init.tcl').touch()
            env={'TCL_LIBRARY':str(custom),'TK_LIBRARY':str(root/'missing')}
            prepare_source_tk_environment(env,platform='win32',frozen=False,base_prefix=root,versions=('8.6','8.6'))
            self.assertEqual(env,{'TCL_LIBRARY':str(custom)})

    def test_frozen_and_nonwindows_are_never_modified(self):
        original={'TCL_LIBRARY':r'C:\Temp\_MEI123\_tcl_data'}
        for platform,frozen in [('win32',True),('linux',False)]:
            env=original.copy()
            prepare_source_tk_environment(env,platform=platform,frozen=frozen,versions=('8.6','8.6'))
            self.assertEqual(env,original)

    def test_actual_tcl_interpreter_loads_after_stale_environment_is_removed(self):
        import tkinter as tk
        with patch.dict(os.environ,{'TCL_LIBRARY':r'C:\Temp\_MEIexpired\_tcl_data',
                                   'TK_LIBRARY':r'C:\Temp\_MEIexpired\_tk_data'}):
            prepare_source_tk_environment(platform='win32',frozen=False)
            interpreter=tk.Tcl()
            library=Path(str(interpreter.eval('info library')))
            self.assertTrue((library/'init.tcl').is_file())
            self.assertNotIn('_MEIexpired',str(library))

    def test_external_launch_isolates_tk_and_bundle_path_and_restores_on_error(self):
        bundle=r'C:\Temp\_MEI123'
        original={'TCL_LIBRARY':bundle+r'\_tcl_data','TK_LIBRARY':bundle+r'\_tk_data',
                  'PATH':bundle+';'+bundle+r'\lib;C:\Windows;C:\Temp\_MEI1234','OTHER':'keep'}
        env=original.copy();dll=Mock(return_value=True)
        with self.assertRaisesRegex(OSError,'launch failed'):
            with external_launch_environment(env,bundle=bundle,set_dll_directory=dll):
                self.assertNotIn('TCL_LIBRARY',env);self.assertNotIn('TK_LIBRARY',env)
                self.assertEqual(env['PATH'],r'C:\Windows;C:\Temp\_MEI1234')
                self.assertEqual(env['OTHER'],'keep')
                raise OSError('launch failed')
        self.assertEqual(env,original)
        self.assertEqual([x.args for x in dll.call_args_list],[(None,),(bundle,)])

    def test_failed_dll_reset_does_not_launch_and_restores_environment(self):
        env={'TCL_LIBRARY':'x','PATH':r'C:\Windows'};old=env.copy();dll=Mock(return_value=False)
        with self.assertRaises(OSError):
            with external_launch_environment(env,bundle=r'C:\Temp\_MEI123',set_dll_directory=dll):
                self.fail('External launch must not run when isolation failed')
        self.assertEqual(env,old);dll.assert_called_once_with(None)

    def test_source_launch_does_not_leave_modified_environment(self):
        env={'TCL_LIBRARY':'custom','PATH':'unchanged'}
        with external_launch_environment(env):
            self.assertEqual(env,{'PATH':'unchanged'})
        self.assertEqual(env,{'TCL_LIBRARY':'custom','PATH':'unchanged'})

    def test_actual_native_launch_wrapper_cleans_only_during_shell_execute(self):
        bundle=r'C:\Temp\_MEI123'
        initial={'TCL_LIBRARY':bundle+r'\_tcl_data','TK_LIBRARY':bundle+r'\_tk_data',
                 'PATH':bundle+r';C:\Windows'}
        seen={}
        def shell(*args):
            seen.update(os.environ)
            self.assertEqual(args,(99,'open','explorer.exe',None,None,1))
            return 33
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ,initial,clear=True))
            for key,val in {'IS_WINDOWS':True,'hwnd':lambda w:99,'ShellExecute':shell,'SetDllDirectory':Mock(return_value=True)}.items():
                stack.enter_context(patch.object(native,key,val,create=True))
            stack.enter_context(patch.object(sys,'frozen',True,create=True))
            stack.enter_context(patch.object(sys,'_MEIPASS',bundle,create=True))
            native.launch(SimpleNamespace(target='explorer.exe',arguments='',working_dir=''),None)
            self.assertEqual(dict(os.environ),initial)
            self.assertEqual(seen,{'PATH':r'C:\Windows'})
