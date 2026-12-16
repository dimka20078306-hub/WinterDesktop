"""
Отслеживание открытых окон Windows для накопления снега на их верхних границах.
- Перечисление окон в порядке Z-order (сверху вниз)
- Получение точных границ без теней DWM (DWMWA_EXTENDED_FRAME_BOUNDS)
- Исключение свёрнутых, скрытых (cloaked), прозрачных и развёрнутых на весь экран окон
- Вычисление перекрытий (occluders) вышележащими окнами
"""

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import List, Optional, Set, Tuple

from windows.win32_api import (
    user32,
    MONITORINFO,
    MONITOR_DEFAULTTONEAREST,
    GWL_EXSTYLE,
    WS_EX_TRANSPARENT,
    WS_EX_TOOLWINDOW,
    WS_EX_NOACTIVATE,
    RECT,
    is_window_valid,
    get_window_class_name,
    get_window_extended_frame_bounds,
    is_window_cloaked,
    is_window_maximized,
    is_window_minimized,
)

_IGNORED_CLASSES = frozenset({
    "Progman",
    "WorkerW",
    "EdgeUiInputTopWndClass",
    "EdgeUiInputWndClass",
})

_OCCLUDER_ONLY_CLASSES = frozenset({
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Button",
    "NotifyIconOverflowWindow",
    "TaskListThumbnailWnd",
    "#32768",
    "Windows.UI.Core.CoreWindow",
    "MultitaskingViewFrame",
    "XamlExplorerHostIslandWindow",
})


@dataclass
class TrackedWindow:
    hwnd: int
    class_name: str
    left: int
    top: int
    right: int
    bottom: int
    is_maximized: bool
    is_target: bool
    occluders_above: List[Tuple[int, int, int, int]] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


class WindowTracker:
    """Быстрый трекер открытых окон в Z-order с детекцией перекрытий."""

    def __init__(self, enum_interval_ms: float = 220.0):
        self._enum_interval_ms = enum_interval_ms
        self._last_enum_ms = 0.0
        self._last_fg_hwnd = 0
        self._ordered_windows: List[TrackedWindow] = []

    def _is_fullscreen_on_monitor(self, hwnd: int, rc: RECT) -> bool:
        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return False
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        if (
            rc.left <= m.left + 2
            and rc.top <= m.top + 2
            and rc.right >= m.right - 2
            and rc.bottom >= m.bottom - 2
        ):
            return True
        return False

    def _inspect_hwnd(self, hwnd: int, own_hwnds: Set[int]) -> Optional[TrackedWindow]:
        if not hwnd or hwnd in own_hwnds or not is_window_valid(hwnd):
            return None
        if not user32.IsWindowVisible(hwnd) or is_window_minimized(hwnd):
            return None

        ex_style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TRANSPARENT:
            return None

        cls = get_window_class_name(hwnd)
        if cls in _IGNORED_CLASSES:
            return None

        if is_window_cloaked(hwnd):
            return None

        rc = get_window_extended_frame_bounds(hwnd)
        w = rc.right - rc.left
        h = rc.bottom - rc.top
        if w < 80 or h < 36:
            return None

        is_max = is_window_maximized(hwnd) or self._is_fullscreen_on_monitor(hwnd, rc)
        is_occluder_only = (
            cls in _OCCLUDER_ONLY_CLASSES
            or bool(ex_style & WS_EX_TOOLWINDOW)
            or bool(ex_style & WS_EX_NOACTIVATE)
            or is_max
        )

        return TrackedWindow(
            hwnd=hwnd,
            class_name=cls,
            left=rc.left,
            top=rc.top,
            right=rc.right,
            bottom=rc.bottom,
            is_maximized=is_max,
            is_target=not is_occluder_only,
        )

    def _compute_occlusions(self, ordered: List[TrackedWindow]):
        occluders: List[Tuple[int, int, int, int]] = []
        for win in ordered:
            if win.is_target:
                relevant = []
                w_left, w_top, w_right = win.left, win.top, win.right
                for ol, ot, oright, ob in occluders:
                    if oright > w_left and ol < w_right and ob >= w_top - 48 and ot <= w_top + 8:
                        relevant.append((ol, ot, oright, ob))
                win.occluders_above = relevant
            occluders.append((win.left, win.top, win.right, win.bottom))

    def refresh_full(self, own_hwnds: Set[int]) -> List[TrackedWindow]:
        """Полный опрос EnumWindows в Z-order (вызывается периодически или при смене фокуса)."""
        raw_hwnds: List[int] = []

        def _enum_cb(hwnd, _lparam):
            raw_hwnds.append(hwnd)
            return True

        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(EnumWindowsProc(_enum_cb), 0)

        ordered: List[TrackedWindow] = []
        for hwnd in raw_hwnds:
            info = self._inspect_hwnd(hwnd, own_hwnds)
            if info is not None:
                ordered.append(info)

        self._compute_occlusions(ordered)
        self._ordered_windows = ordered
        self._last_enum_ms = time.perf_counter() * 1000.0
        self._last_fg_hwnd = user32.GetForegroundWindow() or 0
        return self._ordered_windows

    def update(self, own_hwnds: Set[int], force_full: bool = False) -> List[TrackedWindow]:
        """Обновляет позиции окон на каждом кадре; при необходимости делает полный EnumWindows."""
        now_ms = time.perf_counter() * 1000.0
        fg = user32.GetForegroundWindow() or 0

        if (
            force_full
            or not self._ordered_windows
            or fg != self._last_fg_hwnd
            or (now_ms - self._last_enum_ms) >= self._enum_interval_ms
        ):
            return self.refresh_full(own_hwnds)

        updated: List[TrackedWindow] = []
        for prev in self._ordered_windows:
            info = self._inspect_hwnd(prev.hwnd, own_hwnds)
            if info is not None:
                updated.append(info)

        self._compute_occlusions(updated)
        self._ordered_windows = updated
        return self._ordered_windows

    def get_target_windows(self) -> List[TrackedWindow]:
        return [w for w in self._ordered_windows if w.is_target]

    def get_all_windows(self) -> List[TrackedWindow]:
        return list(self._ordered_windows)
