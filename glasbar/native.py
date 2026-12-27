"""Small Windows integration layer. No third-party dependencies."""
from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import ntpath, os, shutil, struct, sys, time, uuid, zlib
from .system_shortcuts import system_icon, EXPLORER, CONTROL
from collections import deque
from pathlib import Path
from .runtime_env import external_launch_environment

IS_WINDOWS = sys.platform == 'win32'

# Z order only: never change geometry, activate a window, or move its owner.
HWND_TOP, HWND_BOTTOM, HWND_TOPMOST, HWND_NOTOPMOST = 0, 1, -1, -2
ZORDER_FLAGS = 0x0001 | 0x0002 | 0x0010 | 0x0200
WS_EX_TOPMOST, WS_EX_NOACTIVATE = 0x00000008, 0x08000000
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
GW_HWNDNEXT, GW_HWNDPREV, GW_OWNER = 2, 3, 4
WS_CHILD, WS_CAPTION = 0x40000000, 0x00C00000
DESKTOP_CLASSES = frozenset(('Progman', 'WorkerW'))
# WinRust's desktop deliberately uses the same classes as Explorer. Do not
# require the registered shell PID: both desktops can coexist in one session.
DESKTOP_PROCESSES = frozenset(('explorer.exe', 'rust-explorer.exe'))
SHELL_PROCESSES = DESKTOP_PROCESSES | frozenset(('rs-shell.exe', 'topbar.exe'))
_process_names = {}  # bounded PID -> (expiry, basename); no permanent handles



def png_rgba(width, height, rgba):
    def chunk(tag, data):
        return struct.pack('!I', len(data)) + tag + data + struct.pack('!I', zlib.crc32(tag + data) & 0xFFFFFFFF)
    stride = width * 4
    scan = b''.join(b'\x00' + rgba[offset:offset+stride] for offset in range(0, len(rgba), stride))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(scan)) + chunk(b'IEND', b''))


def blend_icon(black, white):
    """Recover straight alpha from Windows icons drawn onto black and white."""
    rgba = bytearray()
    for i in range(0, len(black), 4):
        b, g, r = black[i:i+3]
        wb, wg, wr = white[i:i+3]
        transparency = max(0, min(255, round(((wb-b)+(wg-g)+(wr-r))/3)))
        a = 255 - transparency
        if a:
            rgba.extend((min(255, round(r*255/a)), min(255, round(g*255/a)), min(255, round(b*255/a)), a))
        else:
            rgba.extend((0, 0, 0, 0))
    return bytes(rgba)


if IS_WINDOWS:
    user = C.WinDLL('user32', use_last_error=True)
    shell = C.WinDLL('shell32', use_last_error=True)
    gdi = C.WinDLL('gdi32', use_last_error=True)
    kernel = C.WinDLL('kernel32', use_last_error=True)
    LRESULT = C.c_ssize_t
    WNDPROC = C.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    HANDLE = W.HANDLE
    LONGPTR = C.c_ssize_t

    def api(dll, name, args, restype):
        fn = getattr(dll, name); fn.argtypes = args; fn.restype = restype
        return fn

    GetAncestor = api(user,'GetAncestor',[W.HWND,W.UINT],W.HWND)
    SetWindowPos = api(user,'SetWindowPos',[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT],W.BOOL)
    GetShellWindow = api(user,'GetShellWindow',[],W.HWND)
    GetWindow = api(user,'GetWindow',[W.HWND,W.UINT],W.HWND)
    FindWindowEx = api(user,'FindWindowExW',[W.HWND,W.HWND,W.LPCWSTR,W.LPCWSTR],W.HWND)
    IsWindow = api(user,'IsWindow',[W.HWND],W.BOOL)
    IsWindowVisible = api(user,'IsWindowVisible',[W.HWND],W.BOOL)
    IsIconic = api(user,'IsIconic',[W.HWND],W.BOOL)
    GetForegroundWindow = api(user,'GetForegroundWindow',[],W.HWND)
    GetTopWindow = api(user,'GetTopWindow',[W.HWND],W.HWND)
    GetClassName = api(user,'GetClassNameW',[W.HWND,W.LPWSTR,C.c_int],C.c_int)
    GetWindowText = api(user,'GetWindowTextW',[W.HWND,W.LPWSTR,C.c_int],C.c_int)
    GetWindowThreadProcessId = api(user,'GetWindowThreadProcessId',[W.HWND,C.POINTER(W.DWORD)],W.DWORD)
    IsZoomed = api(user,'IsZoomed',[W.HWND],W.BOOL)
    ShowWindow = api(user,'ShowWindow',[W.HWND,C.c_int],W.BOOL)
    WindowFromPoint = api(user,'WindowFromPoint',[W.POINT],W.HWND)
    GetWindowRect = api(user,'GetWindowRect',[W.HWND,C.POINTER(W.RECT)],W.BOOL)
    SetWindowRgn = api(user,'SetWindowRgn',[W.HWND,HANDLE,W.BOOL],C.c_int)
    CreateRoundRectRgn = api(gdi,'CreateRoundRectRgn',[C.c_int]*6,HANDLE)
    DeleteObject = api(gdi,'DeleteObject',[HANDLE],W.BOOL)
    GetSystemMetrics = api(user,'GetSystemMetrics',[C.c_int],C.c_int)
    MonitorFromRect = api(user,'MonitorFromRect',[C.POINTER(W.RECT),W.DWORD],HANDLE)
    class MONITORINFO(C.Structure):
        _fields_=[('cbSize',W.DWORD),('rcMonitor',W.RECT),('rcWork',W.RECT),('dwFlags',W.DWORD)]
    GetMonitorInfo = api(user,'GetMonitorInfoW',[HANDLE,C.POINTER(MONITORINFO)],W.BOOL)
    CreateMutex = api(kernel,'CreateMutexW',[C.c_void_p,W.BOOL,W.LPCWSTR],HANDLE)
    CloseHandle = api(kernel,'CloseHandle',[HANDLE],W.BOOL)
    OpenProcess = api(kernel,'OpenProcess',[W.DWORD,W.BOOL,W.DWORD],HANDLE)
    QueryFullProcessImageName = api(kernel,'QueryFullProcessImageNameW',[HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)],W.BOOL)
    SetDllDirectory = api(kernel,'SetDllDirectoryW',[W.LPCWSTR],W.BOOL)
    GetWLP = api(user,'GetWindowLongPtrW' if C.sizeof(C.c_void_p)==8 else 'GetWindowLongW',[W.HWND,C.c_int],LONGPTR)
    SetWLP = api(user,'SetWindowLongPtrW' if C.sizeof(C.c_void_p)==8 else 'SetWindowLongW',[W.HWND,C.c_int,LONGPTR],LONGPTR)
    CallWnd = api(user,'CallWindowProcW',[C.c_void_p,W.HWND,W.UINT,W.WPARAM,W.LPARAM],LRESULT)
    DragAccept = api(shell,'DragAcceptFiles',[W.HWND,W.BOOL],None)
    DragQuery = api(shell,'DragQueryFileW',[HANDLE,W.UINT,W.LPWSTR,W.UINT],W.UINT)
    DragFinish = api(shell,'DragFinish',[HANDLE],None)
    ShellExecute = api(shell,'ShellExecuteW',[W.HWND,W.LPCWSTR,W.LPCWSTR,W.LPCWSTR,W.LPCWSTR,C.c_int],C.c_void_p)

    class SHFILEINFO(C.Structure):
        _fields_=[('hIcon',HANDLE),('iIcon',C.c_int),('dwAttributes',W.DWORD),('szDisplayName',W.WCHAR*260),('szTypeName',W.WCHAR*80)]
    # The first argument is either a WCHAR path or an absolute PIDL.
    SHGetFileInfo = api(shell,'SHGetFileInfoW',[C.c_void_p,W.DWORD,C.POINTER(SHFILEINFO),W.UINT,W.UINT],C.c_size_t)
    class SHSTOCKICONINFO(C.Structure):
        _fields_=[('cbSize',W.DWORD),('hIcon',HANDLE),('iSysImageIndex',C.c_int),('iIcon',C.c_int),('szPath',W.WCHAR*260)]
    SHGetStockIconInfo=api(shell,'SHGetStockIconInfo',[C.c_int,W.UINT,C.POINTER(SHSTOCKICONINFO)],C.c_long)
    LoadImage = api(user,'LoadImageW',[HANDLE,W.LPCWSTR,W.UINT,C.c_int,C.c_int,W.UINT],HANDLE)
    DestroyIcon = api(user,'DestroyIcon',[HANDLE],W.BOOL)
    DrawIconEx = api(user,'DrawIconEx',[HANDLE,C.c_int,C.c_int,HANDLE,C.c_int,C.c_int,W.UINT,HANDLE,W.UINT],W.BOOL)
    CreateCompatibleDC = api(gdi,'CreateCompatibleDC',[HANDLE],HANDLE)
    DeleteDC = api(gdi,'DeleteDC',[HANDLE],W.BOOL)
    SelectObject = api(gdi,'SelectObject',[HANDLE,HANDLE],HANDLE)
    class BITMAPINFOHEADER(C.Structure):
        _fields_=[('biSize',W.DWORD),('biWidth',W.LONG),('biHeight',W.LONG),('biPlanes',W.WORD),('biBitCount',W.WORD),('biCompression',W.DWORD),('biSizeImage',W.DWORD),('biXPelsPerMeter',W.LONG),('biYPelsPerMeter',W.LONG),('biClrUsed',W.DWORD),('biClrImportant',W.DWORD)]
    class BITMAPINFO(C.Structure):
        _fields_=[('bmiHeader',BITMAPINFOHEADER),('bmiColors',W.DWORD*1)]
    CreateDIBSection = api(gdi,'CreateDIBSection',[HANDLE,C.POINTER(BITMAPINFO),W.UINT,C.POINTER(C.c_void_p),HANDLE,W.DWORD],HANDLE)
    GdiFlush = api(gdi,'GdiFlush',[],W.BOOL)
    class GUID(C.Structure):
        _fields_=[('Data1',W.DWORD),('Data2',W.WORD),('Data3',W.WORD),('Data4',C.c_ubyte*8)]
    SHGetKnownFolderIDList=api(shell,'SHGetKnownFolderIDList',[C.POINTER(GUID),W.DWORD,HANDLE,C.POINTER(C.c_void_p)],C.c_long)
    IID_IImageList=GUID(0x46EB5926,0x582E,0x4017,(C.c_ubyte*8)(0x9F,0xDF,0xE8,0x99,0x8D,0xAA,0x09,0x50))
    # Windows 10/11 notification-area icon (Unicode, correctly aligned on x64).
    class NOTIFYICONDATAW(C.Structure):
        _fields_=[('cbSize',W.DWORD),('hWnd',W.HWND),('uID',W.UINT),('uFlags',W.UINT),('uCallbackMessage',W.UINT),('hIcon',HANDLE),('szTip',W.WCHAR*128),('dwState',W.DWORD),('dwStateMask',W.DWORD),('szInfo',W.WCHAR*256),('uVersion',W.UINT),('szInfoTitle',W.WCHAR*64),('dwInfoFlags',W.DWORD),('guidItem',GUID),('hBalloonIcon',HANDLE)]
    ShellNotifyIcon=api(shell,'Shell_NotifyIconW',[W.DWORD,C.POINTER(NOTIFYICONDATAW)],W.BOOL)
    RegisterWindowMessage=api(user,'RegisterWindowMessageW',[W.LPCWSTR],W.UINT)
    LoadIcon=api(user,'LoadIconW',[HANDLE,C.c_void_p],HANDLE)
    GetCursorPos=api(user,'GetCursorPos',[C.POINTER(W.POINT)],W.BOOL)
    CreatePopupMenu=api(user,'CreatePopupMenu',[],HANDLE)
    AppendMenu=api(user,'AppendMenuW',[HANDLE,W.UINT,C.c_size_t,W.LPCWSTR],W.BOOL)
    TrackPopupMenu=api(user,'TrackPopupMenu',[HANDLE,W.UINT,C.c_int,C.c_int,C.c_int,W.HWND,C.c_void_p],W.BOOL)
    DestroyMenu=api(user,'DestroyMenu',[HANDLE],W.BOOL)
    SetForegroundWindow=api(user,'SetForegroundWindow',[W.HWND],W.BOOL)
    PostMessage=api(user,'PostMessageW',[W.HWND,W.UINT,W.WPARAM,W.LPARAM],W.BOOL)

    try: SHGetImageList=api(shell,'SHGetImageList',[C.c_int,C.POINTER(GUID),C.POINTER(C.c_void_p)],C.c_long)
    except AttributeError: SHGetImageList=None
    class SIZE(C.Structure):
        _fields_=[('cx',W.LONG),('cy',W.LONG)]
    class BLENDFUNCTION(C.Structure):
        _fields_=[('BlendOp',C.c_ubyte),('BlendFlags',C.c_ubyte),('SourceConstantAlpha',C.c_ubyte),('AlphaFormat',C.c_ubyte)]
    UpdateLayeredWindow=api(user,'UpdateLayeredWindow',[W.HWND,HANDLE,C.POINTER(W.POINT),C.POINTER(SIZE),HANDLE,C.POINTER(W.POINT),W.DWORD,C.POINTER(BLENDFUNCTION),W.DWORD],W.BOOL)
    try: SetProcessDpiAwarenessContext=api(user,'SetProcessDpiAwarenessContext',[C.c_void_p],W.BOOL)
    except AttributeError: SetProcessDpiAwarenessContext=None
    ole=C.WinDLL('ole32',use_last_error=True)
    CoInitializeEx=api(ole,'CoInitializeEx',[C.c_void_p,W.DWORD],C.c_long)
    CoUninitialize=api(ole,'CoUninitialize',[],None)
    CoTaskMemFree=api(ole,'CoTaskMemFree',[C.c_void_p],None)
    # Undocumented accent policy is opt-in only. The supported DWM blur API
    # no longer produces a blur on Windows 8 and later; this experimental
    # request may be rejected or ignored by the compositor.
    class ACCENT_POLICY(C.Structure):
        _fields_=[('state',C.c_int),('flags',C.c_int),('color',W.DWORD),('animation',C.c_int)]
    class WCA_DATA(C.Structure):
        _fields_=[('attribute',C.c_int),('data',C.c_void_p),('size',C.c_size_t)]
    try: SetWindowCompositionAttribute=api(user,'SetWindowCompositionAttribute',[W.HWND,C.POINTER(WCA_DATA)],W.BOOL)
    except AttributeError:SetWindowCompositionAttribute=None
    try:
        dwm=C.WinDLL('dwmapi',use_last_error=True)
        DwmSetWindowAttribute=api(dwm,'DwmSetWindowAttribute',[W.HWND,W.DWORD,C.c_void_p,W.DWORD],C.c_long)
    except (OSError,AttributeError):DwmSetWindowAttribute=None
    try:DwmGetWindowAttribute=api(dwm,'DwmGetWindowAttribute',[W.HWND,W.DWORD,C.c_void_p,W.DWORD],C.c_long)
    except (NameError,AttributeError):DwmGetWindowAttribute=None




def init_dpi():
    if IS_WINDOWS:
        try:
            if SetProcessDpiAwarenessContext and SetProcessDpiAwarenessContext(C.c_void_p(-4)):
                return
            user.SetProcessDPIAware()
        except Exception: pass


def single_instance():
    if not IS_WINDOWS:
        return True, None
    C.set_last_error(0)
    handle = CreateMutex(None, False, 'Local\\GlasBar_LU_Desktop_Instance_v1')
    if not handle: raise OSError(C.get_last_error(),'Не удалось создать мьютекс GlasBar LU')
    return C.get_last_error() != 183, handle


def release_instance(handle):
    if IS_WINDOWS and handle: CloseHandle(handle)


def hwnd(widget):
    if not IS_WINDOWS: return None
    return GetAncestor(widget.winfo_id(), 2) or widget.winfo_id()


def place(widget, x, y, width, height):
    widget.geometry(f'{width}x{height}')
    widget.update_idletasks()
    if IS_WINDOWS:
        SetWindowPos(hwnd(widget), None, x, y, width, height, 0x0010 | 0x0004)
    else:
        widget.geometry(f'{width}x{height}{x:+d}{y:+d}')


def _is_topmost(handle):
    return bool(handle and GetWLP(handle,-20)&WS_EX_TOPMOST)


def _zmove(handle,anchor):
    return bool(SetWindowPos(handle,anchor,0,0,0,0,ZORDER_FLAGS))


def _window_pid(handle):
    pid=W.DWORD()
    GetWindowThreadProcessId(handle,C.byref(pid))
    return pid.value


def _window_class(handle):
    name=C.create_unicode_buffer(256)
    GetClassName(handle,name,len(name))
    return name.value


def _cloaked(handle):
    if not DwmGetWindowAttribute:return False
    value=W.DWORD()
    return DwmGetWindowAttribute(handle,14,C.byref(value),C.sizeof(value))==0 and bool(value.value)


def _monitor_geometry(handle):
    rect=W.RECT()
    if not GetWindowRect(handle,C.byref(rect)):return None
    if rect.right<=rect.left or rect.bottom<=rect.top:return None
    monitor=MonitorFromRect(C.byref(rect),2)
    info=MONITORINFO();info.cbSize=C.sizeof(info)
    if not monitor or not GetMonitorInfo(monitor,C.byref(info)):return None
    return ((rect.left,rect.top,rect.right,rect.bottom),
            (info.rcMonitor.left,info.rcMonitor.top,info.rcMonitor.right,info.rcMonitor.bottom))


def covers_monitor(rect,monitor,tolerance=2):
    """Physical pixel bounds, including negative secondary-screen coordinates."""
    l,t,r,b=rect;ml,mt,mr,mb=monitor
    return mr>ml and mb>mt and l<=ml+tolerance and t<=mt+tolerance and r>=mr-tolerance and b>=mb-tolerance


def _query_process_name(pid):
    """Only query the specific window owner, with minimal access rights."""
    if not IS_WINDOWS or not pid:return ''
    handle=OpenProcess(0x1000,False,pid) # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:return ''
    try:
        name=C.create_unicode_buffer(32768)
        size=W.DWORD(len(name))
        if QueryFullProcessImageName(handle,0,name,C.byref(size)):
            return ntpath.basename(name.value).casefold()
        return ''
    finally:CloseHandle(handle)


def _process_name(pid):
    if not pid:return ''
    now=time.monotonic();cached=_process_names.get(pid)
    if cached and cached[0]>now:return cached[1]
    name=_query_process_name(pid)
    # Expire quickly so a restarted shell / recycled PID is rediscovered.
    # Negative results are retried instead of assuming a permanent failure.
    if len(_process_names)>=64 and pid not in _process_names:
        _process_names.pop(next(iter(_process_names)))
    _process_names[pid]=(now+(5 if name else 1),name)
    return name


def _top_level_windows():
    h=GetTopWindow(None);seen=set()
    while h and h not in seen and len(seen)<2048:
        seen.add(h)
        yield h
        h=GetWindow(h,GW_HWNDNEXT)


def _winrust_desktop_signature(handle):
    """Fallback for an elevated, inaccessible rust-explorer process.

    Match the documented Progman caption AND icon view, not arbitrary
    fullscreen windows; called only when owner identity is unavailable.
    No title is retained or exported.
    """
    if not FindWindowEx(handle,None,'SHELLDLL_DefView',None):return False
    title=C.create_unicode_buffer(32)
    return bool(GetWindowText(handle,title,len(title)) and title.value=='rs-desktop')


def desktop_host():
    """Find the frontmost visible Explorer/WinRust desktop independently
    of GetShellWindow. A WinRust overlay can have another PID, or Windows
    can have no registered shell HWND during a replacement/restart.

    Check class before PID lookup; no broad process enumeration. Only known
    desktop surfaces or the registered shell can become a Z-order anchor.
    """
    if not IS_WINDOWS:return None
    shell=GetShellWindow()
    shell_pid=_window_pid(shell) if shell else 0
    for h in _top_level_windows():
        cls=_window_class(h)
        if cls not in DESKTOP_CLASSES or not IsWindowVisible(h) or _cloaked(h):continue
        pid=_window_pid(h)
        if not pid:continue
        if pid!=shell_pid:
            name=_process_name(pid)
            if name not in DESKTOP_PROCESSES:
                if name or cls!='Progman' or not _winrust_desktop_signature(h):continue
        if FindWindowEx(h,None,'SHELLDLL_DefView',None):return h
        geometry=_monitor_geometry(h)
        if geometry and covers_monitor(*geometry):return h
    return shell if shell and IsWindowVisible(shell) and not _cloaked(shell) else None


def fullscreen_candidate(rect,monitor,window_class='',style=0,maximized=False):
    """Conservative fullscreen heuristic; it is not game classification."""
    if window_class in ('Progman','WorkerW','Shell_TrayWnd','Shell_SecondaryTrayWnd','#32768','DV2ControlHost','MultitaskingViewFrame','TaskSwitcherWnd','XamlExplorerHostIslandWindow'):
        return False
    if style&WS_CHILD or style&WS_CAPTION==WS_CAPTION:return False
    return covers_monitor(rect,monitor)


def fullscreen_foreground():
    if not IS_WINDOWS:return False
    h=GetForegroundWindow()
    if not h or not IsWindow(h) or not IsWindowVisible(h) or IsIconic(h) or _cloaked(h):return False
    pid=_window_pid(h)
    if not pid or pid==os.getpid():return False
    shell=GetShellWindow()
    if shell and pid==_window_pid(shell):return False
    geometry=_monitor_geometry(h)
    if not geometry or not fullscreen_candidate(*geometry,_window_class(h),GetWLP(h,-16),bool(IsZoomed(h))):return False
    # WinRust may have several shell components and a different PID from
    # GetShellWindow(). A fullscreen shell window is NOT a game.
    return _process_name(pid) not in SHELL_PROCESSES


def _independent_surface(handle,style):
    """Tk override-redirect surfaces must not inherit manager hide/minimize.
    Remove ownership only from our own top-level window, not from Explorer.
    """
    if GetWindow(handle,GW_OWNER) and not GetWLP(handle,-16)&WS_CHILD:
        SetWLP(handle,-8,0)
    return (style|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW)&~WS_EX_APPWINDOW


def order_desktop_group(handles,host,previous,next_window,is_topmost,move):
    """Put our windows directly above the desktop host, below application
    windows. All callbacks are injectable for deterministic Win32 model tests.

    Do not promote a desktop window into the topmost band. Reorder only when
    needed, so periodic checks do not repeatedly raise/repaint stable windows.
    """
    handles=list(dict.fromkeys(h for h in handles if h and h!=host))
    if not handles:return True
    group=set(handles)
    if not host or is_topmost(host):
        # Shell restarting or an unusual shell. Fail closed (bottom, not on
        # top of programs). Avoid repeating work when already at the bottom.
        after=None;stable=True
        for handle in reversed(handles):
            if is_topmost(handle) or next_window(handle)!=after:stable=False
            after=handle
        if stable:return True
        ok=True
        for handle in handles:
            if not move(handle,HWND_BOTTOM):ok=False
        return ok
    before=previous(host)
    visited=set()
    while before in group:
        if before in visited:return False
        visited.add(before);before=previous(before)
    # If the desktop is the first non-topmost window, a normal window must
    # be positioned at the front of the NORMAL band, not after a topmost HWND.
    # HWND_NOTOPMOST is only for demotion; it can do nothing if already normal.
    # HWND_TOP raises within the existing band without promoting a normal HWND.
    target=before if before and not is_topmost(before) else HWND_TOP
    ok=True
    for handle in handles:
        prev=previous(handle)
        correct=(not prev or is_topmost(prev)) if target==HWND_TOP else prev==target
        if is_topmost(handle):
            if not move(handle,HWND_NOTOPMOST):
                move(handle,HWND_BOTTOM);ok=False;continue
            correct=False
        if not correct and not move(handle,target):
            move(handle,HWND_BOTTOM);ok=False;continue
        target=handle
    return ok


def prepare_window_layer(widget,topmost,passive=False):
    """Set Tk's committed flag and no-activation policy before mapping."""
    import tkinter as tk
    try:widget.attributes('-topmost',bool(topmost))
    except tk.TclError:pass
    if not IS_WINDOWS:return
    widget.update_idletasks()
    h=hwnd(widget)
    if not h:return
    style=GetWLP(h,-20)
    # Preserve the other extended styles (layered alpha, tool-window,
    # drop target, etc.). A desktop panel still receives mouse input.
    new=_independent_surface(h,style) if not topmost else (style | WS_EX_NOACTIVATE if passive else style & ~WS_EX_NOACTIVATE)
    if new!=style:SetWLP(h,-20,new)
    if not topmost and _is_topmost(h):_zmove(h,HWND_NOTOPMOST)


def sync_desktop_windows(widgets):
    """Revalidate the shell anchor (also after Win+D / Explorer restart)."""
    if not IS_WINDOWS or not widgets:return True
    handles=[]
    host=desktop_host()
    for widget in widgets:
        h=hwnd(widget)
        if not h or not IsWindow(h):continue
        style=GetWLP(h,-20)
        new=_independent_surface(h,style)
        if new!=style:SetWLP(h,-20,new)
        # HWND visibility is independent of foreground activation. The caller
        # only registers logically visible surfaces (and never paused ones).
        if IsIconic(h) or not IsWindowVisible(h):
            ShowWindow(h,4) # SW_SHOWNOACTIVATE; do not steal focus
        if not IsWindowVisible(h) or IsIconic(h):continue
        handles.append(h)
    return order_desktop_group(handles,host,lambda h:GetWindow(h,GW_HWNDPREV),
                               lambda h:GetWindow(h,GW_HWNDNEXT),_is_topmost,_zmove)


def finish_window_layer(widget,topmost,passive=False):
    """Apply the layer immediately after mapping; periodic repair is desktop-only."""
    if not IS_WINDOWS:
        if not topmost:
            try:widget.lower()
            except Exception:pass
        return True
    h=hwnd(widget)
    if not h:return False
    style=GetWLP(h,-20)
    new=_independent_surface(h,style) if not topmost else (style | WS_EX_NOACTIVATE if passive else style & ~WS_EX_NOACTIVATE)
    if new!=style:SetWLP(h,-20,new)
    if topmost:return _is_topmost(h) or _zmove(h,HWND_TOPMOST)
    return sync_desktop_windows([widget])


def point_hits_window(widget,position):
    """A covered auto-hide strip must not respond through another window."""
    if not IS_WINDOWS:return True
    handle=hwnd(widget)
    hit=WindowFromPoint(W.POINT(*position))
    return bool(handle and hit and (hit==handle or GetAncestor(hit,2)==handle))


def position(widget):
    if IS_WINDOWS:
        r = W.RECT()
        if GetWindowRect(hwnd(widget), C.byref(r)): return r.left, r.top
    return widget.winfo_x(), widget.winfo_y()


def work_area(root, x, y, width=1, height=1):
    if IS_WINDOWS:
        r = W.RECT(x, y, x + max(width, 1), y + max(height, 1))
        h = MonitorFromRect(C.byref(r), 2)
        mi = MONITORINFO(); mi.cbSize = C.sizeof(mi)
        if h and GetMonitorInfo(h, C.byref(mi)):
            return mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def ensure_visible(root, x, y, width, height):
    left, top, right, bottom = work_area(root, x, y, width, height)
    # Keep at least the grab handle on a real monitor, including negative coords.
    return min(max(x, left), max(left, right - min(width, right-left))), min(max(y, top), max(top, bottom - min(height, bottom-top)))


def shape(widget, width, height, radius, left=0, top=0):
    if not IS_WINDOWS:return
    handle=hwnd(widget)
    if radius<=0 and not left and not top:
        SetWindowRgn(handle,None,True);return
    # Fallback clips to inner geometry; no giant opaque effect margin.
    region=CreateRoundRectRgn(left,top,left+width+1,top+height+1,max(1,radius*2),max(1,radius*2))
    if region and not SetWindowRgn(handle,region,True):DeleteObject(region)


def launch(item, widget):
    target = os.path.expandvars(os.path.expanduser(item.target))
    working = os.path.expandvars(item.working_dir) or None
    if IS_WINDOWS:
        bundle=getattr(sys,'_MEIPASS',None) if getattr(sys,'frozen',False) else None
        # ShellExecute inherits our environment. Protect Python, Explorer and
        # other programs from PyInstaller's temporary Tcl/Tk/DLL paths.
        with external_launch_environment(bundle=bundle,
                                         set_dll_directory=SetDllDirectory if bundle else None):
            result = ShellExecute(hwnd(widget), 'open', target, item.arguments or None, working, 1)
        if not result or result <= 32:
            reasons = {2:'Файл не найден',3:'Путь не найден',5:'Доступ запрещён',31:'Нет приложения для открытия файла'}
            raise OSError(reasons.get(result, f'Ошибка запуска Windows ({result or 0})'))
    else:
        raise OSError('Запуск ярлыков реализован для Windows.')


class DropHook:
    """Receive Explorer file drops on an HWND and queue them for the Tk loop."""
    def __init__(self, handle, queue):
        self.handle, self.queue, self.old, self.callback = handle, queue, None, None
        if not IS_WINDOWS or not handle: return
        self.callback = WNDPROC(self.dispatch)
        C.set_last_error(0)
        self.old = SetWLP(handle, -4, C.cast(self.callback, C.c_void_p).value)
        if self.old: DragAccept(handle, True)
        else: self.callback = None

    def dispatch(self, handle, message, wparam, lparam):
        if message == 0x0233:  # WM_DROPFILES
            try:
                count = DragQuery(wparam, 0xFFFFFFFF, None, 0)
                paths = []
                for i in range(count):
                    n = DragQuery(wparam, i, None, 0)
                    buf = C.create_unicode_buffer(n+1)
                    DragQuery(wparam, i, buf, n+1)
                    if buf.value: paths.append(buf.value)
                if paths: self.queue.append(paths)
            finally: DragFinish(wparam)
            return 0
        return CallWnd(self.old, handle, message, wparam, lparam)

    def close(self):
        if IS_WINDOWS and self.old:
            DragAccept(self.handle, False)
            SetWLP(self.handle, -4, self.old)
            self.old = None


def _image_list_icon(index):
    """Read an icon from the shared image list; release only our COM ref."""
    if SHGetImageList is None or index<0:return None
    for kind in (4,2): # SHIL_JUMBO, SHIL_EXTRALARGE
        obj=C.c_void_p()
        if SHGetImageList(kind,C.byref(IID_IImageList),C.byref(obj))<0 or not obj:continue
        vtable=C.cast(obj,C.POINTER(C.POINTER(C.c_void_p))).contents
        release=C.WINFUNCTYPE(W.ULONG,C.c_void_p)(vtable[2])
        get_icon=C.WINFUNCTYPE(C.c_long,C.c_void_p,C.c_int,W.UINT,C.POINTER(HANDLE))(vtable[10])
        try:
            icon=HANDLE()
            if get_icon(obj,index,1,C.byref(icon))>=0 and icon:return icon
        finally:release(obj)
    return None


def _shell_file_info(source,flags):
    # Explicit cast keeps the Unicode buffer / PIDL alive throughout the call.
    ptr=C.cast(C.c_wchar_p(source),C.c_void_p) if isinstance(source,str) else source
    info=SHFILEINFO()
    return info if SHGetFileInfo(ptr,0x80,C.byref(info),C.sizeof(info),flags) else None


def _shell_hicon(source,flags=0):
    """Caller has initialized COM. Prefer a 256/48px image-list handle."""
    if SHGetImageList is not None:
        info=_shell_file_info(source,0x4000|flags)  # SHGFI_SYSICONINDEX
        if info:
            icon=_image_list_icon(info.iIcon)
            if icon:return icon
    info=_shell_file_info(source,0x100|flags)  # SHGFI_ICON
    return info.hIcon if info else None


def _known_folder_hicon(folder_id):
    """Shell namespace icons cannot be extracted by treating them as paths."""
    guid=GUID.from_buffer_copy(uuid.UUID(folder_id).bytes_le)
    pidl=C.c_void_p()
    try:
        if SHGetKnownFolderIDList(C.byref(guid),0,None,C.byref(pidl))>=0 and pidl:
            return _shell_hicon(pidl,0x8)  # SHGFI_PIDL
        return None
    finally:
        if pidl:CoTaskMemFree(pidl)


def _stock_hicon(stock_id):
    info=SHSTOCKICONINFO();info.cbSize=C.sizeof(info)
    if SHGetStockIconInfo(stock_id,0x4000,C.byref(info))>=0:
        icon=_image_list_icon(info.iSysImageIndex)
        if icon:return icon
    if SHGetStockIconInfo(stock_id,0x100,C.byref(info))>=0:return info.hIcon
    return None


def _file_hicon(path):
    path=shutil.which(path) or path
    flags=0
    if not os.path.exists(path):
        path='file.url' if ':' in path and not Path(path).suffix else path
        flags=0x10  # SHGFI_USEFILEATTRIBUTES
    return _shell_hicon(path,flags)


def _system_hicon(preset):
    # Explorer has a native executable icon. The other three use the exact
    # Windows known-folder icon, independent of language and resource indexes.
    if preset.folder_id:
        icon=_known_folder_hicon(preset.folder_id)
        if icon:return icon
    if preset.key in ('explorer','control'):
        path=os.path.expandvars(EXPLORER if preset.key=='explorer' else CONTROL)
        if os.path.isfile(path):
            icon=_file_hicon(path)
            if icon:return icon
    if preset.stock_id is not None:return _stock_hicon(preset.stock_id)
    return None


def icon_png(target, custom, size):
    """Extract a high-resolution original shell icon, retaining transparency."""
    if not IS_WINDOWS:return None
    preset=system_icon(custom)
    path=os.path.expandvars(os.path.expanduser(custom or target))
    hicon=None
    if not preset and custom and path.lower().endswith('.ico'):
        hicon=LoadImage(None,path,1,size,size,0x0010)
    if not hicon:
        hr=CoInitializeEx(None,2)
        try:
            hicon=_system_hicon(preset) if preset else _file_hicon(path)
        except (OSError,ValueError):hicon=None
        finally:
            if hr>=0:CoUninitialize()
    if not hicon:return None
    dc = bitmap = old = None
    try:
        dc=CreateCompatibleDC(None)
        if not dc:return None
        bmi=BITMAPINFO();bmi.bmiHeader=BITMAPINFOHEADER(40,size,-size,1,32,0,size*size*4,0,0,0,0)
        bits=C.c_void_p()
        bitmap=CreateDIBSection(dc,C.byref(bmi),0,C.byref(bits),None,0)
        if not bitmap or not bits:return None
        old=SelectObject(dc,bitmap)
        memories=[]
        for bg in (0,255):
            GdiFlush();C.memset(bits,bg,size*size*4)
            if not DrawIconEx(dc,0,0,hicon,size,size,0,None,3):return None
            GdiFlush();memories.append(C.string_at(bits,size*size*4))
        return png_rgba(size,size,blend_icon(*memories))
    finally:
        if old:SelectObject(dc,old)
        if bitmap:DeleteObject(bitmap)
        if dc:DeleteDC(dc)
        DestroyIcon(hicon)


def request_dark_caption(handle):
    """Best-effort system dark chrome, keeping native resizing and system menu."""
    if not IS_WINDOWS or not DwmSetWindowAttribute or not handle:return False
    enabled=W.BOOL(True)
    for attribute in (20,19):
        try:
            if DwmSetWindowAttribute(handle,attribute,C.byref(enabled),C.sizeof(enabled))==0:return True
        except (OSError,ValueError,TypeError):pass
    return False


def request_native_blur(handle,enabled):
    """Best-effort accent request, never screenshot/capture the desktop."""
    if not IS_WINDOWS or not SetWindowCompositionAttribute:return False
    try:
        policy=ACCENT_POLICY(3 if enabled else 0,0,0,0)
        data=WCA_DATA(19,C.cast(C.byref(policy),C.c_void_p),C.sizeof(policy))
        return bool(SetWindowCompositionAttribute(handle,C.byref(data)))
    except (OSError,ValueError,TypeError):return False


class LayeredPresenter:
    """Present a true per-pixel-alpha RGBA surface on a Tk top-level HWND.

    UpdateLayeredWindow uses a top-down premultiplied BGRA DIB. The window
    retains ordinary Tk mouse events, menus and drag/drop; no global hooks.
    """
    def __init__(self,widget):self.widget=widget;self.handle=None;self.error='';self.blur_state=None;self.blur_result='off'

    def disable(self):
        if IS_WINDOWS and self.handle:
            if self.blur_state:request_native_blur(self.handle,False)
            current=GetWLP(self.handle,-20)
            SetWLP(self.handle,-20,current & ~0x80000)
        self.handle=None;self.blur_state=None;self.blur_result='off'

    def present(self,bgra,x,y,w,h,native_blur=False):
        if not IS_WINDOWS:return False
        if len(bgra)!=w*h*4 or w<=0 or h<=0:
            self.error='Invalid layered buffer';return False
        handle=hwnd(self.widget)
        if not handle:return False
        if self.handle!=handle:
            self.handle=handle;self.blur_state=None;self.blur_result='off'
            # Previous shape/alpha modes must not clip antialiased pixels.
            SetWindowRgn(handle,None,True)
        style=GetWLP(handle,-20)
        if not style&0x80000:SetWLP(handle,-20,style|0x80000)
        dc=bitmap=old=None
        try:
            dc=CreateCompatibleDC(None)
            if not dc:raise OSError('CreateCompatibleDC')
            bmi=BITMAPINFO();bmi.bmiHeader=BITMAPINFOHEADER(40,w,-h,1,32,0,w*h*4,0,0,0,0)
            bits=C.c_void_p();bitmap=CreateDIBSection(dc,C.byref(bmi),0,C.byref(bits),None,0)
            if not bitmap or not bits:raise OSError('CreateDIBSection')
            old=SelectObject(dc,bitmap)
            if not old:raise OSError('SelectObject')
            C.memmove(bits,bgra,len(bgra))
            dst=W.POINT(x,y);src=W.POINT(0,0);dims=SIZE(w,h);blend=BLENDFUNCTION(0,0,255,1)
            def update():return UpdateLayeredWindow(handle,None,C.byref(dst),C.byref(dims),dc,C.byref(src),0,C.byref(blend),2)
            if not update():
                # Experimental blur must never block the regular panel.
                if self.blur_state:
                    request_native_blur(handle,False);self.blur_result='unavailable'
                # SetLayeredWindowAttributes (possibly called by the windowing
                # system) prevents ULW until the layered style is toggled.
                style=GetWLP(handle,-20)
                SetWLP(handle,-20,style & ~0x80000);SetWLP(handle,-20,style|0x80000)
                if not update():raise OSError(f'UpdateLayeredWindow error {C.get_last_error()}')
            if bool(native_blur)!=bool(self.blur_state):
                ok=request_native_blur(handle,bool(native_blur))
                self.blur_state=bool(native_blur)
                self.blur_result=('requested' if ok else 'unavailable') if native_blur else 'off'
            self.error='';return True
        except OSError as exc:
            self.error=str(exc);self.disable();return False
        finally:
            if old:SelectObject(dc,old)
            if bitmap:DeleteObject(bitmap)
            if dc:DeleteDC(dc)


def pointer_position(widget):
    if IS_WINDOWS:
        point=W.POINT()
        if GetCursorPos(C.byref(point)):return point.x,point.y
    return widget.winfo_pointerxy()


class TrayController:
    """Native notification area icon; WndProc just queues events for Tk."""
    MSG=0x8000+0x54
    def __init__(self,root,icon_path=None):
        self.root=root;self.handle=None;self.old=None;self.callback=None;self.icon=None
        self.owns_icon=False;self.available=False;self.events=deque();self.taskbar_message=0
        if not IS_WINDOWS:return
        root.update_idletasks();self.handle=hwnd(root)
        if not self.handle:return
        if icon_path:
            self.icon=LoadImage(None,str(icon_path),1,32,32,0x0010);self.owns_icon=bool(self.icon)
        if not self.icon:self.icon=LoadIcon(None,C.c_void_p(32512))
        self.taskbar_message=RegisterWindowMessage('TaskbarCreated');self.callback=WNDPROC(self.dispatch)
        self.old=SetWLP(self.handle,-4,C.cast(self.callback,C.c_void_p).value)
        if self.old:self.add()

    def data(self):
        data=NOTIFYICONDATAW();data.cbSize=C.sizeof(data);data.hWnd=self.handle;data.uID=1
        data.uFlags=0x1|0x2|0x4;data.uCallbackMessage=self.MSG;data.hIcon=self.icon;data.szTip='GlasBar LU'
        return data

    def add(self):
        if not IS_WINDOWS or not self.old or not self.icon:return False
        data=self.data();self.available=bool(ShellNotifyIcon(0,C.byref(data)))
        if not self.available:self.available=bool(ShellNotifyIcon(1,C.byref(data)))
        return self.available

    def dispatch(self,handle,message,wparam,lparam):
        if message==self.MSG:
            event=lparam&0xffff
            if event in (0x202,0x203):self.events.append('open')
            elif event in (0x205,0x7b):self.events.append('menu')
            return 0
        if self.taskbar_message and message==self.taskbar_message:self.events.append('restore')
        return CallWnd(self.old,handle,message,wparam,lparam)

    def popup(self,entries):
        if not IS_WINDOWS or not self.handle:return 0
        menu=CreatePopupMenu()
        if not menu:return 0
        try:
            for command,label,checked in entries:
                if command is None:AppendMenu(menu,0x800,0,None)
                else:AppendMenu(menu,0x8 if checked else 0,command,label)
            x,y=pointer_position(self.root);SetForegroundWindow(self.handle)
            return int(TrackPopupMenu(menu,0x100|0x2|0x80,x,y,0,self.handle,None))
        finally:
            PostMessage(self.handle,0,0,0);DestroyMenu(menu)

    def close(self):
        if IS_WINDOWS and self.handle:
            if self.old:
                data=self.data();ShellNotifyIcon(2,C.byref(data))
            if self.old:SetWLP(self.handle,-4,self.old)
            if self.owns_icon and self.icon:DestroyIcon(self.icon)
        self.available=False;self.old=None;self.handle=None;self.callback=None;self.icon=None
