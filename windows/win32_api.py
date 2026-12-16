"""
Win32 API constants, structures and helpers for Windows 11.
"""

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
shcore = ctypes.windll.shcore
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14

HWND = wintypes.HWND
HDC = wintypes.HDC
HINSTANCE = wintypes.HINSTANCE
LPARAM = wintypes.LPARAM
WPARAM = wintypes.WPARAM
LRESULT = ctypes.c_ssize_t  # LRESULT is LONG_PTR (pointer-sized signed)
ULONG_PTR = ctypes.c_size_t  # DWORD_PTR / ULONG_PTR
UINT = wintypes.UINT
DWORD = wintypes.DWORD
LONG = wintypes.LONG
BOOL = wintypes.BOOL
RECT = wintypes.RECT
POINT = wintypes.POINT
SIZE = wintypes.SIZE
LPVOID = ctypes.c_void_p
HANDLE = wintypes.HANDLE


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", DWORD),
    ]

# Window Styles
WS_OVERLAPPED = 0x00000000
WS_POPUP = 0x80000000
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_DISABLED = 0x08000000
WS_CLIPSIBLINGS = 0x04000000
WS_CLIPCHILDREN = 0x02000000
WS_MAXIMIZE = 0x01000000
WS_BORDER = 0x00800000
WS_DLGFRAME = 0x00400000
WS_VSCROLL = 0x00200000
WS_HSCROLL = 0x00100000
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_GROUP = 0x00020000
WS_TABSTOP = 0x00010000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_MINIMIZE = 0x20000000
WS_CAPTION = WS_BORDER | WS_DLGFRAME
WS_TILED = WS_OVERLAPPED
WS_ICONIC = WS_MINIMIZE
WS_SIZEBOX = WS_THICKFRAME
WS_TILEDWINDOW = WS_OVERLAPPEDWINDOW = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX

# Extended Window Styles
WS_EX_DLGMODALFRAME = 0x00000001
WS_EX_NOPARENTNOTIFY = 0x00000004
WS_EX_TOPMOST = 0x00000008
WS_EX_ACCEPTFILES = 0x00000010
WS_EX_TRANSPARENT = 0x00000020
WS_EX_MDICHILD = 0x00000040
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_WINDOWEDGE = 0x00000100
WS_EX_CLIENTEDGE = 0x00000200
WS_EX_CONTEXTHELP = 0x00000400
WS_EX_RIGHT = 0x00001000
WS_EX_LEFT = 0x00000000
WS_EX_RTLREADING = 0x00002000
WS_EX_LTRREADING = 0x00000000
WS_EX_LEFTSCROLLBAR = 0x00004000
WS_EX_RIGHTSCROLLBAR = 0x00000000
WS_EX_CONTROLPARENT = 0x00010000
WS_EX_STATICEDGE = 0x00020000
WS_EX_APPWINDOW = 0x00040000
WS_EX_OVERLAPPEDWINDOW = WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE
WS_EX_PALETTEWINDOW = WS_EX_WINDOWEDGE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
WS_EX_LAYERED = 0x00080000
WS_EX_NOINHERITLAYOUT = 0x00100000
WS_EX_NOREDIRECTIONBITMAP = 0x00200000
WS_EX_LAYOUTRTL = 0x00400000
WS_EX_COMPOSITED = 0x02000000
WS_EX_NOACTIVATE = 0x08000000

GWL_WNDPROC = -4
GWL_HINSTANCE = -6
GWL_HWNDPARENT = -8
GWL_STYLE = -16
GWL_EXSTYLE = -20
GWL_USERDATA = -21
GWL_ID = -12

LWA_COLORKEY = 0x00000001
LWA_ALPHA = 0x00000002

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOREDRAW = 0x0008
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
SWP_NOCOPYBITS = 0x0100
SWP_NOOWNERZORDER = 0x0200
SWP_NOSENDCHANGING = 0x0400
SWP_DEFERERASE = 0x2000
SWP_ASYNCWINDOWPOS = 0x4000

# SendMessageTimeout flags
SMTO_NORMAL = 0x0000
SMTO_BLOCK = 0x0001
SMTO_ABORTIFHUNG = 0x0002
SMTO_NOTIMEOUTIFNOTHUNG = 0x0008

HWND_TOP = 0
HWND_BOTTOM = 1
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2

GW_HWNDFIRST = 0
GW_HWNDLAST = 1
GW_HWNDNEXT = 2
GW_HWNDPREV = 3
GW_OWNER = 4
GW_CHILD = 5
GW_ENABLEDPOPUP = 6

SM_CXSCREEN = 0
SM_CYSCREEN = 1
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CMONITORS = 80
SM_SAMEDISPLAYFORMAT = 81

MONITOR_DEFAULTTONULL = 0x00000000
MONITOR_DEFAULTTOPRIMARY = 0x00000001
MONITOR_DEFAULTTONEAREST = 0x00000002

PROCESS_DPI_UNAWARE = 0
PROCESS_SYSTEM_DPI_AWARE = 1
PROCESS_PER_MONITOR_DPI_AWARE = 2
PROCESS_PER_MONITOR_DPI_AWARE_V2 = 3

LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_GETITEMRECT = LVM_FIRST + 14
LVM_GETITEMPOSITION = LVM_FIRST + 16
LVM_GETITEMSTATE = LVM_FIRST + 44
LVIR_BOUNDS = 0
LVIR_ICON = 1
LVIR_LABEL = 2
LVIR_SELECTBOUNDS = 3

# Function prototypes
user32.GetWindowLongPtrW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_longlong

user32.SetWindowLongPtrW.argtypes = [HWND, ctypes.c_int, ctypes.c_longlong]
user32.SetWindowLongPtrW.restype = ctypes.c_longlong

user32.SetLayeredWindowAttributes.argtypes = [HWND, wintypes.COLORREF, wintypes.BYTE, DWORD]
user32.SetLayeredWindowAttributes.restype = BOOL

user32.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, UINT]
user32.SetWindowPos.restype = BOOL

user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = HWND

user32.FindWindowExW.argtypes = [HWND, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = HWND

user32.GetWindow.argtypes = [HWND, UINT]
user32.GetWindow.restype = HWND

user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = BOOL

user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(RECT)]
user32.GetClientRect.restype = BOOL

user32.ScreenToClient.argtypes = [HWND, ctypes.POINTER(POINT)]
user32.ScreenToClient.restype = BOOL

user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(POINT)]
user32.ClientToScreen.restype = BOOL

user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

user32.MonitorFromWindow.argtypes = [HWND, DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR

user32.MonitorFromPoint.argtypes = [POINT, DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR

user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = BOOL

user32.SendMessageTimeoutW.argtypes = [HWND, UINT, WPARAM, LPARAM, UINT, UINT, ctypes.POINTER(ULONG_PTR)]
user32.SendMessageTimeoutW.restype = LRESULT

shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
shcore.SetProcessDpiAwareness.restype = ctypes.c_int

shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, ctypes.c_int, ctypes.POINTER(UINT), ctypes.POINTER(UINT)]
shcore.GetDpiForMonitor.restype = ctypes.c_int

user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM), LPARAM]
user32.EnumWindows.restype = BOOL

user32.EnumChildWindows.argtypes = [HWND, ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM), LPARAM]
user32.EnumChildWindows.restype = BOOL

user32.IsWindow.argtypes = [HWND]
user32.IsWindow.restype = BOOL

kernel32.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
kernel32.OpenProcess.restype = HANDLE

kernel32.VirtualAllocEx.argtypes = [HANDLE, LPVOID, ctypes.c_size_t, DWORD, DWORD]
kernel32.VirtualAllocEx.restype = LPVOID

kernel32.VirtualFreeEx.argtypes = [HANDLE, LPVOID, ctypes.c_size_t, DWORD]
kernel32.VirtualFreeEx.restype = BOOL

kernel32.ReadProcessMemory.argtypes = [HANDLE, LPVOID, LPVOID, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = BOOL

kernel32.WriteProcessMemory.argtypes = [HANDLE, LPVOID, LPVOID, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.WriteProcessMemory.restype = BOOL

kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = BOOL

user32.GetClassNameW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.IsWindowVisible.argtypes = [HWND]
user32.IsWindowVisible.restype = BOOL

user32.GetParent.argtypes = [HWND]
user32.GetParent.restype = HWND

user32.GetDesktopWindow.argtypes = []
user32.GetDesktopWindow.restype = HWND

user32.GetShellWindow.argtypes = []
user32.GetShellWindow.restype = HWND

user32.IsIconic.argtypes = [HWND]
user32.IsIconic.restype = BOOL

user32.IsZoomed.argtypes = [HWND]
user32.IsZoomed.restype = BOOL

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = HWND

dwmapi.DwmGetWindowAttribute.argtypes = [HWND, DWORD, LPVOID, DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

try:
    user32.SetProcessDpiAwarenessContext.argtypes = [LPVOID]
    user32.SetProcessDpiAwarenessContext.restype = BOOL
    user32.GetThreadDpiAwarenessContext.argtypes = []
    user32.GetThreadDpiAwarenessContext.restype = LPVOID
    user32.GetAwarenessFromDpiAwarenessContext.argtypes = [LPVOID]
    user32.GetAwarenessFromDpiAwarenessContext.restype = ctypes.c_int
    user32.AreDpiAwarenessContextsEqual.argtypes = [LPVOID, LPVOID]
    user32.AreDpiAwarenessContextsEqual.restype = BOOL
except AttributeError:
    pass


# ============================================================
# Helper functions
# ============================================================

# ============================================================
# DPI Awareness Constants
# ============================================================
PROCESS_DPI_UNAWARE = 0
PROCESS_SYSTEM_DPI_AWARE = 1
PROCESS_PER_MONITOR_DPI_AWARE = 2
PROCESS_PER_MONITOR_DPI_AWARE_V2 = 3

MDT_EFFECTIVE_DPI = 0
MDT_ANGULAR_DPI = 1
MDT_RAW_DPI = 2


def get_virtual_screen_rect() -> RECT:
    """Returns virtual screen rectangle (all monitors) in PHYSICAL pixels.

    NOTE: This uses GetSystemMetrics which returns physical pixels.
    For LOGICAL coordinates, use get_virtual_screen_rect_logical() after QApplication is created.
    """
    rect = RECT()
    rect.left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    rect.top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    rect.right = rect.left + user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    rect.bottom = rect.top + user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    return rect


def get_virtual_screen_rect_logical() -> RECT:
    """Returns virtual screen rectangle in LOGICAL coordinates using Qt screens.

    This function should be called after QApplication is created.
    Uses Qt screen geometries which are always in logical coordinates (96 DPI reference).
    """
    from PySide6.QtGui import QGuiApplication
    left = 1000000
    top = 1000000
    right = -1000000
    bottom = -1000000
    for screen in QGuiApplication.screens():
        geom = screen.geometry()
        left = min(left, geom.left())
        top = min(top, geom.top())
        right = max(right, geom.right())
        bottom = max(bottom, geom.bottom())
    rect = RECT()
    rect.left = left
    rect.top = top
    rect.right = right
    rect.bottom = bottom
    return rect


def get_monitor_dpi(hwnd) -> tuple:
    """Get DPI for the monitor containing the given window.
    Returns (dpi_x, dpi_y, scale_factor) where scale_factor = dpi / 96.0
    """
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    dpi_x = UINT()
    dpi_y = UINT()
    shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))  # MDT_EFFECTIVE_DPI
    scale = dpi_x.value / 96.0
    return dpi_x.value, dpi_y.value, scale


def get_monitor_rect_logical(hwnd: HWND) -> RECT:
    """Returns work area of monitor containing the window in LOGICAL coordinates.

    Converts from physical pixels to logical using monitor's DPI.
    """
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return RECT()

    # Get monitor DPI for conversion
    dpi_x = UINT()
    dpi_y = UINT()
    shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
    scale = dpi_x.value / 96.0 if dpi_x.value > 0 else 1.0

    if scale != 1.0:
        w = info.rcWork
        rect = RECT()
        rect.left = int(round(w.left / scale))
        rect.top = int(round(w.top / scale))
        rect.right = int(round(w.right / scale))
        rect.bottom = int(round(w.bottom / scale))
        return rect

    return info.rcWork


def get_monitor_info_logical(hwnd: HWND) -> tuple:
    """Returns (rcMonitor_logical, rcWork_logical, dpi_x, dpi_y, scale) for the monitor."""
    monitor = user32.MonitorFromWindow(hwnd, 2)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return (RECT(), RECT(), 96, 96, 1.0)

    dpi_x = UINT()
    dpi_y = UINT()
    shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
    scale = dpi_x.value / 96.0 if dpi_x.value > 0 else 1.0

    if scale != 1.0:
        m = info.rcMonitor
        w = info.rcWork
        m_logical = RECT(int(round(m.left/scale)), int(round(m.top/scale)),
                        int(round(m.right/scale)), int(round(m.bottom/scale)))
        w_logical = RECT(int(round(w.left/scale)), int(round(w.top/scale)),
                        int(round(w.right/scale)), int(round(w.bottom/scale)))
        return (m_logical, w_logical, dpi_x.value, dpi_y.value, scale)

    return (info.rcMonitor, info.rcWork, dpi_x.value, dpi_y.value, 1.0)


def set_window_ex_style(hwnd: HWND, add_flags: int = 0, remove_flags: int = 0) -> int:
    """Safely modifies extended window styles."""
    current = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new_style = (current | add_flags) & ~remove_flags
    if new_style != current:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new_style)
    return new_style


def make_window_layered(hwnd: HWND, alpha: int = 255, color_key: int = 0, use_alpha: bool = True) -> bool:
    """Makes window layered with given transparency."""
    flags = LWA_ALPHA if use_alpha else LWA_COLORKEY
    return user32.SetLayeredWindowAttributes(hwnd, color_key, alpha, flags)


def set_window_noactivate_topmost(hwnd: HWND) -> bool:
    """Sets window TOPMOST without activation."""
    return user32.SetWindowPos(
        hwnd, HWND_TOPMOST, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
    )


def set_window_z_order_below(hwnd: HWND, target_hwnd: HWND) -> bool:
    """Places window directly BELOW target_hwnd in Z-order."""
    return user32.SetWindowPos(
        hwnd, target_hwnd, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
    )


def find_desktop_listview():
    """Finds desktop window chain: Progman (or WorkerW) -> SHELLDLL_DefView -> SysListView32"""
    progman = user32.FindWindowW("Progman", None)
    if not progman:
        return (None, None, None)

    user32.SendMessageTimeoutW(progman, 0x052C, 0, 0, 0x0000, 1000, None)

    defview = user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
    if not defview:
        # On Windows 10/11 SHELLDLL_DefView may be hosted under a top-level WorkerW
        found_defview = [None]

        def _enum_cb(hwnd, lparam):
            dv = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
            if dv:
                found_defview[0] = dv
                return False
            return True

        EnumWindowsProc = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)
        user32.EnumWindows(EnumWindowsProc(_enum_cb), 0)
        defview = found_defview[0]

    if not defview:
        return (progman, None, None)

    listview = user32.FindWindowExW(defview, 0, "SysListView32", None)
    return (progman, defview, listview)


def find_taskbar() -> HWND:
    """Finds primary taskbar window. Windows 11: Shell_TrayWnd or TaskbarFrameHost"""
    tray = user32.FindWindowW("Shell_TrayWnd", None)
    if tray:
        return tray

    tray = user32.FindWindowW("TaskbarFrameHost", None)
    if tray:
        return tray

    tray = user32.FindWindowW("Windows.UI.Core.CoreWindow", None)
    if tray:
        parent = user32.GetParent(tray)
        if parent:
            class_name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(parent, class_name, 256)
            if "Taskbar" in class_name.value or "Tray" in class_name.value:
                return tray

    return HWND(0)


def find_all_taskbars() -> list:
    """Finds all taskbar windows (primary + secondary monitors).
    Returns list of HWNDs for Shell_TrayWnd and Shell_SecondaryTrayWnd."""
    taskbars = []

    # Primary taskbar
    primary = user32.FindWindowW("Shell_TrayWnd", None)
    if primary and is_window_valid(primary):
        taskbars.append(primary)

    # Secondary taskbars - enumerate all Shell_SecondaryTrayWnd windows
    def enum_cb(hwnd, lparam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        if class_name.value == "Shell_SecondaryTrayWnd" and is_window_valid(hwnd):
            taskbars.append(hwnd)
        return True

    EnumWindowsProc = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)
    user32.EnumWindows(EnumWindowsProc(enum_cb), 0)

    # Also check for TaskbarFrameHost on secondary monitors (Windows 11 22H2+)
    def enum_cb2(hwnd, lparam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        if class_name.value == "TaskbarFrameHost" and is_window_valid(hwnd):
            # Avoid duplicates
            if hwnd not in taskbars:
                taskbars.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(enum_cb2), 0)

    return taskbars


def enum_child_windows(hwnd: HWND):
    """Returns list of child windows."""
    children = []
    def callback(child_hwnd, lparam):
        children.append(child_hwnd)
        return True
    EnumChildProc = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)
    user32.EnumChildWindows(hwnd, EnumChildProc(callback), 0)
    return children


def get_window_class_name(hwnd: HWND) -> str:
    """Returns window class name."""
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def get_window_rect_safe(hwnd: HWND) -> RECT:
    """Safely gets window RECT."""
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


def get_window_extended_frame_bounds(hwnd: HWND) -> RECT:
    """Returns DWM extended frame bounds (without invisible Win10/11 shadow margins), falling back to GetWindowRect."""
    rect = RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(rect),
        ctypes.sizeof(RECT),
    )
    if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
        return rect
    return get_window_rect_safe(hwnd)


def is_window_cloaked(hwnd: HWND) -> bool:
    """Checks if window is DWM-cloaked (hidden UWP/virtual-desktop/system shell window)."""
    cloaked = DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(DWORD))
    return hr == 0 and cloaked.value != 0


def is_window_maximized(hwnd: HWND) -> bool:
    return bool(user32.IsZoomed(hwnd))


def is_window_minimized(hwnd: HWND) -> bool:
    return bool(user32.IsIconic(hwnd))


def is_window_valid(hwnd: HWND) -> bool:
    """Checks if HWND is valid."""
    return bool(hwnd) and bool(user32.IsWindow(hwnd))


def find_worker_w() -> list:
    """
    Finds WorkerW windows (wallpaper hosts).
    WorkerW windows are created as children of Progman after sending 0x052C message.
    Returns list of WorkerW HWNDs.
    """
    worker_windows = []

    def callback(hwnd, lparam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        if class_name.value == "WorkerW" and user32.IsWindowVisible(hwnd):
            worker_windows.append(hwnd)
        return True

    EnumWindowsProc = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)
    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return worker_windows


def find_worker_w_under_progman(progman_hwnd: HWND) -> list:
    """
    Finds WorkerW windows that are children of Progman.
    These are the actual wallpaper windows.
    """
    worker_windows = []

    def callback(hwnd, lparam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        if class_name.value == "WorkerW" and user32.IsWindowVisible(hwnd):
            worker_windows.append(hwnd)
        return True

    EnumChildProc = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)
    user32.EnumChildWindows(progman_hwnd, EnumChildProc(callback), 0)
    return worker_windows


def _ensure_worker_w() -> HWND:
    """Ask Progman to spawn WorkerW (needed on Win10/11 desktop layering)."""
    progman = user32.FindWindowW("Progman", None)
    if not progman:
        return HWND(0)
    result = ULONG_PTR(0)
    # 0x052C spawns WorkerW behind desktop icons on modern Windows.
    user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 0, SMTO_NORMAL, 1000, ctypes.byref(result))
    user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 1, SMTO_NORMAL, 1000, ctypes.byref(result))
    return progman


def attach_to_desktop(hwnd: HWND, peer_hwnds: set = None) -> bool:
    """
    Place overlay in desktop z-order: above desktop/icons, below normal application windows.
    No topmost flag, no window tracking.

    Strategy:
    - Ensure WorkerW exists (standard Progman 0x052C handshake).
    - Remove TOPMOST.
    - Place window just above Progman (bottom of normal windows, but above desktop shell).
      Normal application windows remain above it naturally.
    """
    if not hwnd or not is_window_valid(hwnd):
        return False

    progman = _ensure_worker_w()
    if not progman:
        progman = user32.FindWindowW("Progman", None)

    # Remove topmost if it was ever set.
    user32.SetWindowPos(
        hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOZORDER
    )

    if progman and is_window_valid(progman):
        # Walk upwards from Progman across peer overlay HWNDs to avoid ping-ponging
        # between per-monitor overlay windows that all sit right above Progman.
        cursor = progman
        prev = user32.GetWindow(cursor, GW_HWNDPREV)
        while prev:
            if prev == hwnd:
                return True
            if peer_hwnds and prev in peer_hwnds:
                cursor = prev
                prev = user32.GetWindow(cursor, GW_HWNDPREV)
            else:
                break

        insert_after = prev if prev else HWND_BOTTOM
        user32.SetWindowPos(
            hwnd, insert_after, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
        )
    else:
        # Fallback: bottom of normal z-band.
        user32.SetWindowPos(
            hwnd, HWND_BOTTOM, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
        )
    return True
