"""
Детекция поверхностей рабочего стола Windows 11.
- Таскбар: FindWindow + GetWindowRect
- Иконки: LVM_GETITEMRECT через SysListView32 (с VirtualAllocEx для 64-bit)
"""

import ctypes
from ctypes import wintypes
from typing import List, Optional
from PySide6.QtCore import QRect

from windows.win32_api import (
    user32, kernel32, SMTO_NORMAL, ULONG_PTR,
    LVM_GETITEMCOUNT, LVM_GETITEMRECT, LVM_GETITEMPOSITION, LVIR_ICON,
    MONITORINFO, MONITOR_DEFAULTTOPRIMARY,
    get_window_rect_safe, is_window_valid, find_taskbar, find_desktop_listview,
)


# ============================================================
# Константы для VirtualAllocEx
# ============================================================
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_QUERY_INFORMATION = 0x0400

MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04

INFINITE = 0xFFFFFFFF


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


# ============================================================
# Хелперы для работы с памятью explorer.exe
# ============================================================
def _get_explorer_process_id() -> int:
    progman = user32.FindWindowW("Progman", None)
    if not progman:
        return 0
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(progman, ctypes.byref(pid))
    return pid.value


def _open_process(pid: int) -> int:
    return kernel32.OpenProcess(
        PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_QUERY_INFORMATION,
        False, pid
    )


def _alloc_remote_memory(h_process: int, size: int) -> int:
    return kernel32.VirtualAllocEx(h_process, 0, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)


def _free_remote_memory(h_process: int, addr: int):
    kernel32.VirtualFreeEx(h_process, addr, 0, MEM_RELEASE)


def _read_process_memory(h_process: int, addr: int, buffer: ctypes.Structure, size: int) -> bool:
    bytes_read = ctypes.c_size_t()
    return kernel32.ReadProcessMemory(h_process, addr, ctypes.byref(buffer), size, ctypes.byref(bytes_read))


def _write_process_memory(h_process: int, addr: int, buffer: ctypes.Structure, size: int) -> bool:
    bytes_written = ctypes.c_size_t()
    return kernel32.WriteProcessMemory(h_process, addr, ctypes.byref(buffer), size, ctypes.byref(bytes_written))


# ============================================================
# Основной класс детектора
# ============================================================
class DesktopDetector:
    """
    Обнаруживает и кэширует геометрию поверхностей рабочего стола:
    - Таскбар (Shell_TrayWnd / TaskbarFrameHost)
    - Иконки рабочего стола (SysListView32 -> LVM_GETITEMRECT)
    """

    def __init__(self):
        self._taskbar_rect = QRect()
        self._taskbar_hwnd = 0
        self._listview_hwnd = 0
        self._icons_rects: List[QRect] = []
        self._icons_valid = False
        self._last_update_time = 0

        self._explorer_pid = 0
        self._explorer_handle = 0
        self._remote_rect_addr = 0

        self._update_interval_ms = 2000
        self._force_update_on_next = True

    def initialize(self) -> bool:
        self._taskbar_hwnd = find_taskbar()
        self._update_taskbar_rect()
        if not self._taskbar_rect.isEmpty():
            print(f"[Detector] Taskbar detected: HWND={self._taskbar_hwnd}, rect={self._taskbar_rect}")

        progman, defview, listview = find_desktop_listview()
        if listview:
            self._listview_hwnd = listview
            self._init_explorer_process()
            self._update_icons_rects()
            print(f"[Detector] ListView found: HWND={listview}, icons={len(self._icons_rects)}")
        else:
            print("[Detector] WARNING: SysListView32 not found, icon detection disabled")

        self._icons_valid = len(self._icons_rects) > 0
        return True

    def _init_explorer_process(self):
        self.cleanup()
        self._explorer_pid = _get_explorer_process_id()
        if self._explorer_pid:
            self._explorer_handle = _open_process(self._explorer_pid)
            if self._explorer_handle:
                self._remote_rect_addr = _alloc_remote_memory(self._explorer_handle, ctypes.sizeof(RECT))
                print(f"[Detector] Explorer PID={self._explorer_pid}, handle={self._explorer_handle}, remote_addr={hex(self._remote_rect_addr or 0)}")
            else:
                print("[Detector] WARNING: Failed to open explorer process")
        else:
            print("[Detector] WARNING: Could not get explorer PID")

    def cleanup(self):
        if self._remote_rect_addr and self._explorer_handle:
            _free_remote_memory(self._explorer_handle, self._remote_rect_addr)
            self._remote_rect_addr = 0
        if self._explorer_handle:
            kernel32.CloseHandle(self._explorer_handle)
            self._explorer_handle = 0

    def _update_taskbar_rect(self):
        if not self._taskbar_hwnd or not is_window_valid(self._taskbar_hwnd):
            self._taskbar_hwnd = find_taskbar()
        if self._taskbar_hwnd and is_window_valid(self._taskbar_hwnd):
            rect = get_window_rect_safe(self._taskbar_hwnd)
            qrect = QRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
            if not qrect.isEmpty():
                self._taskbar_rect = qrect
                return

        # Fallback через рабочую область основного монитора (rcMonitor vs rcWork)
        monitor = user32.MonitorFromPoint(wintypes.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
        if monitor:
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                m = info.rcMonitor
                w = info.rcWork
                if w.bottom < m.bottom:
                    self._taskbar_rect = QRect(m.left, w.bottom, m.right - m.left, m.bottom - w.bottom)
                    return
                if w.top > m.top:
                    self._taskbar_rect = QRect(m.left, m.top, m.right - m.left, w.top - m.top)
                    return
                if w.left > m.left:
                    self._taskbar_rect = QRect(m.left, m.top, w.left - m.left, m.bottom - m.top)
                    return
                if w.right < m.right:
                    self._taskbar_rect = QRect(w.right, m.top, m.right - w.right, m.bottom - m.top)
                    return

        self._taskbar_rect = QRect()

    def _update_icons_rects(self):
        if not self._listview_hwnd or not is_window_valid(self._listview_hwnd):
            _, _, listview = find_desktop_listview()
            self._listview_hwnd = listview or 0
            if not self._listview_hwnd or not is_window_valid(self._listview_hwnd):
                self._icons_rects = []
                return

        if not self._explorer_handle or not self._remote_rect_addr:
            self._init_explorer_process()
            if not self._explorer_handle or not self._remote_rect_addr:
                self._icons_rects = []
                return

        item_count = ULONG_PTR(0)
        ok = user32.SendMessageTimeoutW(
            self._listview_hwnd, LVM_GETITEMCOUNT, 0, 0,
            SMTO_NORMAL, 500, ctypes.byref(item_count)
        )
        if not ok:
            self._icons_rects = []
            return

        count = int(item_count.value)
        if count <= 0:
            self._icons_rects = []
            return

        new_rects = []
        rect_struct = RECT()
        point_struct = POINT()
        msg_result = ULONG_PTR(0)

        for i in range(count):
            # Пробуем точный прямоугольник иконки через LVM_GETITEMRECT
            rect_struct.left = LVIR_ICON
            rect_struct.top = 0
            rect_struct.right = 0
            rect_struct.bottom = 0
            wrote = _write_process_memory(
                self._explorer_handle, self._remote_rect_addr,
                rect_struct, ctypes.sizeof(RECT)
            )
            got_rect = False
            if wrote:
                ok = user32.SendMessageTimeoutW(
                    self._listview_hwnd, LVM_GETITEMRECT,
                    i, self._remote_rect_addr,
                    SMTO_NORMAL, 500, ctypes.byref(msg_result)
                )
                if ok and msg_result.value:
                    if _read_process_memory(
                        self._explorer_handle, self._remote_rect_addr,
                        rect_struct, ctypes.sizeof(RECT)
                    ):
                        top_left = wintypes.POINT(rect_struct.left, rect_struct.top)
                        user32.ClientToScreen(self._listview_hwnd, ctypes.byref(top_left))
                        screen_rect = QRect(
                            top_left.x, top_left.y,
                            rect_struct.right - rect_struct.left,
                            rect_struct.bottom - rect_struct.top
                        )
                        if screen_rect.width() > 4 and screen_rect.height() > 4:
                            new_rects.append(screen_rect)
                            got_rect = True

            if not got_rect:
                ok = user32.SendMessageTimeoutW(
                    self._listview_hwnd, LVM_GETITEMPOSITION,
                    i, self._remote_rect_addr,
                    SMTO_NORMAL, 500, ctypes.byref(msg_result)
                )
                if ok and msg_result.value:
                    if _read_process_memory(
                        self._explorer_handle, self._remote_rect_addr,
                        point_struct, ctypes.sizeof(POINT)
                    ):
                        top_left = wintypes.POINT(point_struct.x, point_struct.y)
                        user32.ClientToScreen(self._listview_hwnd, ctypes.byref(top_left))
                        screen_rect = QRect(top_left.x, top_left.y, 76, 76)
                        new_rects.append(screen_rect)

        self._icons_rects = new_rects

    def update(self, force: bool = False):
        import time
        now = time.time() * 1000
        if not force and not self._force_update_on_next:
            if now - self._last_update_time < self._update_interval_ms:
                return

        self._last_update_time = now
        self._force_update_on_next = False

        old_taskbar = self._taskbar_rect
        self._update_taskbar_rect()
        if old_taskbar != self._taskbar_rect:
            print(f"[Detector] Taskbar geometry changed: {self._taskbar_rect}")

        old_count = len(self._icons_rects)
        self._update_icons_rects()
        if len(self._icons_rects) != old_count:
            print(f"[Detector] Icons count changed: {old_count} -> {len(self._icons_rects)}")

    def invalidate_cache(self):
        self._force_update_on_next = True

    def get_taskbar_rect(self) -> QRect:
        return self._taskbar_rect

    def get_icons_rects(self) -> List[QRect]:
        return self._icons_rects

    def get_surfaces_for_collision(self) -> List[QRect]:
        surfaces = []

        if not self._taskbar_rect.isEmpty():
            surfaces.append(QRect(
                self._taskbar_rect.left(),
                self._taskbar_rect.top() - 2,
                self._taskbar_rect.width(),
                4
            ))

        for icon_rect in self._icons_rects:
            surfaces.append(QRect(
                icon_rect.left(),
                icon_rect.top() - 2,
                icon_rect.width(),
                4
            ))

        return surfaces

    def get_ground_y(self, x: float, screen_bottom: int) -> float:
        ground_y = screen_bottom

        if not self._taskbar_rect.isEmpty():
            if self._taskbar_rect.left() <= x <= self._taskbar_rect.right():
                ground_y = min(ground_y, self._taskbar_rect.top())

        for icon_rect in self._icons_rects:
            if icon_rect.left() <= x <= icon_rect.right():
                ground_y = min(ground_y, icon_rect.top())

        return ground_y

    def get_icon_at_point(self, x: float, y: float) -> Optional[QRect]:
        for rect in self._icons_rects:
            if rect.left() <= x <= rect.right() and rect.top() <= y <= rect.bottom():
                return rect
        return None