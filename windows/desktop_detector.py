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
    user32, kernel32, shcore, SMTO_NORMAL, ULONG_PTR,
    LVM_GETITEMCOUNT, LVM_GETITEMRECT, LVM_GETITEMPOSITION, LVIR_ICON,
    MONITORINFO, MONITOR_DEFAULTTOPRIMARY, MONITOR_DEFAULTTONEAREST,
    get_window_rect_safe, is_window_valid, find_taskbar, find_all_taskbars, find_desktop_listview,
    get_monitor_rect_logical, get_monitor_info_logical,
)


# ============================================================
# DPI Awareness Constants
# ============================================================
MDT_EFFECTIVE_DPI = 0
MDT_ANGULAR_DPI = 1
MDT_RAW_DPI = 2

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
    - Таскбары (Shell_TrayWnd / Shell_SecondaryTrayWnd / TaskbarFrameHost) на всех мониторах
    - Иконки рабочего стола (SysListView32 -> LVM_GETITEMRECT)
    """

    def __init__(self):
        self._taskbar_rects: List[QRect] = []  # Список прямоугольников таскбаров (по одному на монитор)
        self._taskbar_hwnds: List[int] = []    # HWNDs таскбаров
        self._listview_hwnd = 0
        self._icons_rects: List[QRect] = []
        self._physical_icons_rects: List[QRect] = []
        self._icons_valid = False
        self._last_update_time = 0

        self._explorer_pid = 0
        self._explorer_handle = 0
        self._remote_rect_addr = 0

        self._update_interval_ms = 2000
        self._force_update_on_next = True

    def initialize(self) -> bool:
        """Initialize detector using Qt screen geometries (logical coordinates)."""
        # Find HWNDs for potential future use (icons, etc.)
        self._taskbar_hwnds = find_all_taskbars()

        # Use Qt screen geometries to determine taskbar positions (always logical coordinates)
        self._update_taskbar_rects_from_qt_screens()
        for hwnd, rect in zip(self._taskbar_hwnds, self._taskbar_rects):
            print(f"[Detector] Taskbar detected: HWND={hwnd}, rect={rect}")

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

    def _update_taskbar_rects_from_qt_screens(self):
        """Update taskbar rects using Qt screen geometries (always logical coordinates).
        Matches HWNDs to screens by position.
        """
        from PySide6.QtGui import QGuiApplication

        # Build screen rect map: monitor handle -> QRect (logical)
        # We can't easily get monitor handle from Qt, so match by geometry
        screens = QGuiApplication.screens()
        screen_rects = []
        for screen in screens:
            geom = screen.geometry()
            avail = screen.availableGeometry()
            # Taskbar is typically at the bottom of available geometry
            # Detect which edge has the gap
            gap_bottom = geom.bottom() - avail.bottom()
            gap_top = avail.top() - geom.top()
            gap_left = avail.left() - geom.left()
            gap_right = geom.right() - avail.right()

            if gap_bottom > 0:
                # Taskbar at bottom
                screen_rects.append(QRect(avail.left(), avail.bottom(), avail.width(), gap_bottom))
            elif gap_top > 0:
                # Taskbar at top
                screen_rects.append(QRect(avail.left(), geom.top(), avail.width(), gap_top))
            elif gap_left > 0:
                # Taskbar at left
                screen_rects.append(QRect(geom.left(), avail.top(), gap_left, avail.height()))
            elif gap_right > 0:
                # Taskbar at right
                screen_rects.append(QRect(avail.right(), avail.top(), gap_right, avail.height()))

        # Match HWNDs to screen rects by position overlap
        new_rects = []
        matched_screens = set()

        for hwnd in self._taskbar_hwnds:
            if not is_window_valid(hwnd):
                continue

            # Get Win32 rect and convert to LOGICAL coordinates for matching
            rect = get_window_rect_safe(hwnd)
            if rect.right <= rect.left or rect.bottom <= rect.top:
                continue

            # Convert Win32 physical rect to LOGICAL coordinates using monitor DPI
            monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
            dpi_x = wintypes.UINT()
            dpi_y = wintypes.UINT()
            shcore.GetDpiForMonitor(monitor, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
            scale = dpi_x.value / 96.0 if dpi_x.value > 0 else 1.0

            if scale != 1.0:
                hwnd_rect = QRect(
                    int(round(rect.left / scale)),
                    int(round(rect.top / scale)),
                    int(round((rect.right - rect.left) / scale)),
                    int(round((rect.bottom - rect.top) / scale))
                )
            else:
                hwnd_rect = QRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)

            # Find matching screen rect (best overlap)
            best_match = None
            best_overlap = 0
            for i, srect in enumerate(screen_rects):
                if i in matched_screens:
                    continue
                # Check overlap
                overlap = hwnd_rect.intersected(srect)
                if not overlap.isEmpty():
                    area = overlap.width() * overlap.height()
                    if area > best_overlap:
                        best_overlap = area
                        best_match = (i, srect)

            if best_match:
                i, srect = best_match
                matched_screens.add(i)
                new_rects.append(srect)
            else:
                # Fallback: use converted hwnd rect (logical coordinates)
                new_rects.append(hwnd_rect)

        if new_rects:
            self._taskbar_rects = new_rects
        else:
            self._taskbar_rects = []

    def _update_taskbar_rects(self):
        """Runtime update: use Qt screen geometries (logical coordinates only).
        No Win32 DPI conversion needed - Qt screens are always logical."""
        self._update_taskbar_rects_from_qt_screens()

    def _update_icons_rects(self):
        if not self._listview_hwnd or not is_window_valid(self._listview_hwnd):
            _, _, listview = find_desktop_listview()
            self._listview_hwnd = listview or 0
            if not self._listview_hwnd or not is_window_valid(self._listview_hwnd):
                self._icons_rects = []
                self._physical_icons_rects = []
                return

        if not user32.IsWindowVisible(self._listview_hwnd):
            self._icons_rects = []
            self._physical_icons_rects = []
            return

        if not self._explorer_handle or not self._remote_rect_addr:
            self._init_explorer_process()
            if not self._explorer_handle or not self._remote_rect_addr:
                self._icons_rects = []
                self._physical_icons_rects = []
                return

        item_count = ULONG_PTR(0)
        ok = user32.SendMessageTimeoutW(
            self._listview_hwnd, LVM_GETITEMCOUNT, 0, 0,
            SMTO_NORMAL, 500, ctypes.byref(item_count)
        )
        if not ok:
            self._icons_rects = []
            self._physical_icons_rects = []
            return

        count = int(item_count.value)
        if count <= 0:
            self._icons_rects = []
            self._physical_icons_rects = []
            return

        new_rects = []
        new_phys_rects = []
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
                        pw = rect_struct.right - rect_struct.left
                        ph = rect_struct.bottom - rect_struct.top
                        if pw > 4 and ph > 4:
                            new_phys_rects.append(QRect(top_left.x, top_left.y, pw, ph))
                            new_rects.append(self._physical_to_logical_rect(top_left.x, top_left.y, pw, ph))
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
                        new_phys_rects.append(QRect(top_left.x, top_left.y, 76, 76))
                        new_rects.append(self._physical_to_logical_rect(top_left.x, top_left.y, 76, 76))

        self._physical_icons_rects = new_phys_rects
        self._icons_rects = new_rects

    def get_physical_icons_rects(self) -> List[QRect]:
        return list(self._physical_icons_rects)

    def update_icons_only(self, force: bool = False) -> bool:
        """Обновляет только прямоугольники иконок рабочего стола; возвращает True если изменились."""
        import time
        now = time.time() * 1000
        if not force and not self._force_update_on_next:
            if now - self._last_update_time < self._update_interval_ms:
                return False
        self._last_update_time = now
        self._force_update_on_next = False
        old_phys = list(self._physical_icons_rects)
        self._update_icons_rects()
        self._icons_valid = len(self._physical_icons_rects) > 0
        return old_phys != self._physical_icons_rects

    @staticmethod
    def _physical_to_logical_rect(x: int, y: int, w: int, h: int) -> QRect:
        """Конвертирует физический Win32 RECT иконки в логические координаты соответствующего монитора."""
        pt = wintypes.POINT(x, y)
        monitor = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        dpi_x = wintypes.UINT()
        dpi_y = wintypes.UINT()
        scale = 1.0
        if monitor and shcore.GetDpiForMonitor(monitor, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
            if dpi_x.value > 0:
                scale = dpi_x.value / 96.0
        if scale == 1.0:
            return QRect(x, y, w, h)
        return QRect(
            int(round(x / scale)),
            int(round(y / scale)),
            max(1, int(round(w / scale))),
            max(1, int(round(h / scale))),
        )

    def update(self, force: bool = False):
        import time
        now = time.time() * 1000
        if not force and not self._force_update_on_next:
            if now - self._last_update_time < self._update_interval_ms:
                return

        self._last_update_time = now
        self._force_update_on_next = False

        old_taskbars = list(self._taskbar_rects)
        self._update_taskbar_rects()
        if old_taskbars != self._taskbar_rects:
            print(f"[Detector] Taskbar geometry changed: {self._taskbar_rects}")

        old_count = len(self._icons_rects)
        self._update_icons_rects()
        if len(self._icons_rects) != old_count:
            print(f"[Detector] Icons count changed: {old_count} -> {len(self._icons_rects)}")

    def invalidate_cache(self):
        self._force_update_on_next = True

    def get_taskbar_rect(self) -> QRect:
        """Возвращает основной (первый) таскбар для обратной совместимости."""
        if self._taskbar_rects:
            return self._taskbar_rects[0]
        return QRect()

    def get_taskbar_rects(self) -> List[QRect]:
        """Возвращает все таскбары (по одному на монитор)."""
        return list(self._taskbar_rects)

    def get_icons_rects(self) -> List[QRect]:
        return self._icons_rects

    def get_surfaces_for_collision(self) -> List[QRect]:
        surfaces = []

        for taskbar_rect in self._taskbar_rects:
            if not taskbar_rect.isEmpty():
                surfaces.append(QRect(
                    taskbar_rect.left(),
                    taskbar_rect.top() - 2,
                    taskbar_rect.width(),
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

        for taskbar_rect in self._taskbar_rects:
            if not taskbar_rect.isEmpty():
                if taskbar_rect.left() <= x <= taskbar_rect.right():
                    ground_y = min(ground_y, taskbar_rect.top())

        for icon_rect in self._icons_rects:
            if icon_rect.left() <= x <= icon_rect.right():
                ground_y = min(ground_y, icon_rect.top())

        return ground_y

    def get_icon_at_point(self, x: float, y: float) -> Optional[QRect]:
        for rect in self._icons_rects:
            if rect.left() <= x <= rect.right() and rect.top() <= y <= rect.bottom():
                return rect
        return None