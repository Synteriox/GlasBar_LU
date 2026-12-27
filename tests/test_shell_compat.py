"""Deterministic Win32 models; no claim to run WinRust on Linux."""
from contextlib import ExitStack
from unittest import TestCase
from unittest.mock import Mock, patch
from glasbar import native

FULL=(0,0,1920,1080)


class ShellCompatibilityTests(TestCase):
    def stack(self, registered=10, *, hidden=(), cloaked=(), owner='rust-explorer.exe', bounds=FULL, icons=True):
        # Explorer folder, third-party spoof, WinRust folder, WinRust wallpaper,
        # ordinary Explorer's desktop. Front-to-back native z-order.
        z=[30,31,32,20,10]
        classes={30:'CabinetWClass',31:'WorkerW',32:'CabinetWClass',20:'Progman',10:'Progman'}
        pids={30:102,31:103,32:104,20:104,10:102}
        names={102:'explorer.exe',103:'unknown.exe',104:owner}
        hooks={'IS_WINDOWS':True,'GetShellWindow':lambda:registered,
               'GetTopWindow':lambda _:z[0],
               'GetWindow':lambda h,d:z[z.index(h)+1] if z.index(h)+1<len(z) else None,
               '_window_pid':lambda h:pids[h],'_window_class':lambda h:classes[h],
               '_process_name':Mock(side_effect=names.get),
               'IsWindowVisible':lambda h:h not in hidden,'_cloaked':lambda h:h in cloaked,
               'FindWindowEx':lambda h,*_:200 if h==20 and icons else None,
               'GetWindowText':lambda h,buf,n:0,
               '_monitor_geometry':lambda h:(bounds if h==20 else FULL,FULL)}
        st=ExitStack()
        for k,v in hooks.items():st.enter_context(patch.object(native,k,v,create=True))
        self.addCleanup(st.close)
        return hooks

    def test_winrust_overlay_is_selected_even_if_explorer_registered(self):
        self.stack()
        self.assertEqual(native.desktop_host(),20)

    def test_winrust_replacement_without_registered_shell(self):
        self.stack(registered=None)
        self.assertEqual(native.desktop_host(),20)

    def test_winrust_itself_is_registered_shell(self):
        self.stack(registered=20)
        self.assertEqual(native.desktop_host(),20)

    def test_native_desktop_mode_or_hidden_overlay(self):
        self.stack(hidden=(20,))
        self.assertEqual(native.desktop_host(),10)

    def test_cloaked_overlay_ignored(self):
        self.stack(cloaked=(20,))
        self.assertEqual(native.desktop_host(),10)

    def test_unrelated_window_with_desktop_class_not_selected(self):
        self.stack(owner='other-widget.exe')
        self.assertEqual(native.desktop_host(),10)

    def test_small_worker_without_icons_not_selected(self):
        self.stack(bounds=(0,0,320,240),icons=False)
        self.assertEqual(native.desktop_host(),10)

    def test_unavailable_process_identity_fails_closed(self):
        self.stack(owner='',registered=None,hidden=(10,))
        self.assertIsNone(native.desktop_host())

    def test_inaccessible_winrust_process_matches_exact_desktop_signature(self):
        self.stack(owner='')
        def caption(h,buf,n):
            buf.value='rs-desktop' if h==20 else 'Other';return len(buf.value)
        with patch.object(native,'GetWindowText',side_effect=caption):
            self.assertEqual(native.desktop_host(),20)

    def test_signature_needs_both_caption_and_icon_view(self):
        self.stack(owner='',icons=False)
        def caption(h,buf,n):buf.value='rs-desktop';return len(buf.value)
        with patch.object(native,'GetWindowText',side_effect=caption):
            self.assertEqual(native.desktop_host(),10)

    def test_limited_access_handle_closed_and_basename_only(self):
        def query(h,flags,buf,size):buf.value=r'C:\Program Files\WinRust\RUST-EXPLORER.EXE';return True
        with patch.object(native,'IS_WINDOWS',True),patch.object(native,'OpenProcess',return_value=123,create=True) as op,patch.object(native,'QueryFullProcessImageName',side_effect=query,create=True),patch.object(native,'CloseHandle',create=True) as close:
            self.assertEqual(native._query_process_name(8),'rust-explorer.exe')
            op.assert_called_once_with(0x1000,False,8);close.assert_called_once_with(123)

    def test_wallpaper_surface_without_icons_still_works(self):
        self.stack(icons=False)
        self.assertEqual(native.desktop_host(),20)

    def test_actual_game_is_not_excluded_by_winrust_presence(self):
        hooks={'IS_WINDOWS':True,'GetForegroundWindow':lambda:11,'IsWindow':lambda h:True,
               'IsWindowVisible':lambda h:True,'IsIconic':lambda h:False,'_cloaked':lambda h:False,
               '_window_pid':lambda h:99 if h==11 else 88,'GetShellWindow':lambda:10,
               '_monitor_geometry':lambda h:(FULL,FULL),'_window_class':lambda h:'Borderless',
               'GetWLP':lambda h,i:0,'IsZoomed':lambda h:False}
        with ExitStack() as st:
            for k,v in hooks.items():st.enter_context(patch.object(native,k,v,create=True))
            with patch.object(native,'_process_name',return_value='game.exe'):
                self.assertTrue(native.fullscreen_foreground())
            for component in native.SHELL_PROCESSES:
                with patch.object(native,'_process_name',return_value=component):
                    self.assertFalse(native.fullscreen_foreground(),component)

    def test_process_identity_cache_ttl_and_memory_bound(self):
        with patch.object(native,'_process_names',{}),patch.object(native,'_query_process_name',return_value='rust-explorer.exe') as query,patch.object(native.time,'monotonic',return_value=100.) as clock:
            self.assertEqual(native._process_name(8),'rust-explorer.exe')
            self.assertEqual(native._process_name(8),'rust-explorer.exe');query.assert_called_once_with(8)
            clock.return_value=106.;query.return_value='game.exe'
            self.assertEqual(native._process_name(8),'game.exe');self.assertEqual(query.call_count,2)
            for pid in range(1000,1200):native._process_name(pid)
            self.assertEqual(len(native._process_names),64)

    def test_denied_process_access_retried_after_short_ttl(self):
        with patch.object(native,'_process_names',{}),patch.object(native,'_query_process_name',side_effect=['','rust-explorer.exe']) as query,patch.object(native.time,'monotonic',return_value=10.) as clock:
            self.assertEqual(native._process_name(8),'')
            self.assertEqual(native._process_name(8),'');self.assertEqual(query.call_count,1)
            clock.return_value=11.1;self.assertEqual(native._process_name(8),'rust-explorer.exe')
