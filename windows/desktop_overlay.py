"""
Desktop Overlay - прозрачное клик-сквозь окно для снегопада и сугробов на Windows 11.
Работает в физических пикселях для идеальной поддержки Multi-Monitor с разным DPI.
"""

import time
import logging
import ctypes
from ctypes import wintypes
from typing import Optional, List
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtGui import QPainter, QColor, QPen, QGuiApplication, QTransform

from windows.win32_api import (
    user32, HWND_BOTTOM, HWND_NOTOPMOST,
    WS_EX_TRANSPARENT, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
    SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_NOZORDER,
    get_virtual_screen_rect, set_window_ex_style, attach_to_desktop,
)
from core.particle_system import ParticleSystem
from core.snow_accumulation import SnowAccumulation
from windows.desktop_detector import DesktopDetector
from core.config import ConfigManager

logger = logging.getLogger(__name__)

class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD)
    ]

def get_physical_work_areas() -> List[QRect]:
    """Возвращает список физических прямоугольников рабочих областей для каждого монитора."""
    rects = []
    monitors = []

    MonitorEnumProc = ctypes.WINFUNCTYPE(
        ctypes.c_bool,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM
    )

    def callback(hMonitor, hdc, lprcMonitor, data):
        monitors.append(hMonitor)
        return True

    ctypes.windll.user32.EnumDisplayMonitors(None, None, MonitorEnumProc(callback), 0)

    ctypes.windll.user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    ctypes.windll.user32.GetMonitorInfoW.restype = wintypes.BOOL

    for hMonitor in monitors:
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if ctypes.windll.user32.GetMonitorInfoW(hMonitor, ctypes.byref(mi)):
            rc = mi.rcWork
            rects.append(QRect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top))
    return rects


class DesktopOverlay(QWidget):
    def __init__(self, config: Optional[ConfigManager] = None, parent=None, debug: bool = False):
        super().__init__(parent)

        self._config = config if config is not None else ConfigManager()
        self._debug_overlay = debug

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowTransparentForInput |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        # ИСПОЛЬЗУЕМ ФИЗИЧЕСКИЕ КООРДИНАТЫ WIN32
        vrect = get_virtual_screen_rect()
        self._cached_vrect = QRect(vrect.left, vrect.top, max(1, vrect.right - vrect.left), max(1, vrect.bottom - vrect.top))

        self.setGeometry(self._cached_vrect)

        self._detector = DesktopDetector()
        self._detector.initialize()

        # Получаем физические рабочие области
        self._tb_rects = self._get_surfaces_for_all_monitors()

        self._accumulation = SnowAccumulation(
            self._cached_vrect,
            self._config,
            surface_rects=self._tb_rects
        )

        self._particle_system = ParticleSystem(
            self._cached_vrect,
            self._config,
            detector=self._detector,
            accumulation=self._accumulation
        )

        target_fps = max(15, min(120, int(self._config.get('performance.target_fps', 60))))
        self._frame_interval_ms = max(8, int(round(1000.0 / target_fps)))

        self._last_tick_time = time.perf_counter()
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_animation_tick)
        self._anim_timer.start(self._frame_interval_ms)

        self._geometry_timer = QTimer(self)
        self._geometry_timer.timeout.connect(self._check_geometry_changes)
        self._geometry_timer.start(1000)

        self._paused = False
        self._frame_count = 0
        self.winId()

    def _get_surfaces_for_all_monitors(self) -> List[QRect]:
        surfaces = []
        for area in get_physical_work_areas():
            # Нижняя граница рабочей области = верх таскбара (или низ экрана)
            surfaces.append(QRect(area.left(), area.bottom(), area.width(), 1))
        return surfaces

    def showEvent(self, event):
        super().showEvent(event)

        hwnd = int(self.winId())
        vrect = get_virtual_screen_rect()

        # ПРИНУДИТЕЛЬНО РАСТЯГИВАЕМ ОКНО НА ФИЗИЧЕСКИЙ ЭКРАН
        user32.SetWindowPos(
            hwnd, 0,
            vrect.left, vrect.top,
            vrect.right - vrect.left, vrect.bottom - vrect.top,
            SWP_NOACTIVATE | SWP_NOZORDER | SWP_FRAMECHANGED
        )

        self._apply_win32_styles()
        self._setup_z_order()

    def _check_geometry_changes(self, force=False):
        vrect = get_virtual_screen_rect()
        new_rect = QRect(vrect.left, vrect.top, max(1, vrect.right - vrect.left), max(1, vrect.bottom - vrect.top))
        rect_changed = new_rect != self._cached_vrect

        if rect_changed or force:
            self._cached_vrect = new_rect
            self.setGeometry(new_rect)

            self._tb_rects = self._get_surfaces_for_all_monitors()

            self._particle_system.on_screen_resize(new_rect, self._tb_rects)
            self._accumulation.on_screen_resize(new_rect, self._tb_rects)
            self._setup_z_order()

    def _on_animation_tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick_time))
        self._last_tick_time = now

        self._particle_system.update(dt)
        self._frame_count += 1
        self.update()

    def _apply_win32_styles(self):
        hwnd = int(self.winId())
        set_window_ex_style(
            hwnd,
            add_flags=WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            remove_flags=0
        )

    def _setup_z_order(self):
        hwnd = int(self.winId())
        if not attach_to_desktop(hwnd):
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED)
            user32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # СБРАСЫВАЕМ DPI-МАСШТАБИРОВАНИЕ QT, ЧТОБЫ РИСОВАТЬ 1 В 1
        painter.setTransform(QTransform())

        painter.translate(-self._cached_vrect.left(), -self._cached_vrect.top())

        if self._accumulation:
            self._accumulation.render(painter)

        self._particle_system.render(painter)

        if self._debug_overlay:
            painter.resetTransform()
            self._draw_debug_info(painter)

    def _draw_debug_info(self, painter):
        painter.setPen(QPen(QColor(255, 0, 0), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        x, y, w, h = 10, 10, 350, 210
        painter.drawRect(x, y, w, h)
        painter.setPen(QColor(255, 255, 255))
        stats = self._particle_system.get_stats()
        accum_stats = self._accumulation.get_stats() if self._accumulation else {}
        painter.drawText(x + 5, y + 18, "Winter Desktop (Physical Mode)")
        painter.drawText(x + 5, y + 36, f"Particles: {stats['total']} / {self._particle_system.max_particles}")
        painter.drawText(x + 5, y + 54, f"Overlay: {self._cached_vrect.width()}x{self._cached_vrect.height()}")
        painter.drawText(x + 5, y + 72, f"Surfaces: {accum_stats.get('surfaces', 0)}")
        painter.drawText(x + 5, y + 90, f"Snow vol={accum_stats.get('total_volume', 0):.1f}")

    def closeEvent(self, event):
        self._anim_timer.stop()
        self._geometry_timer.stop()
        if self._detector: self._detector.cleanup()
        super().closeEvent(event)

    # Публичный API (без изменений)
    def is_paused(self) -> bool: return self._paused
    def set_paused(self, paused: bool):
        self._paused = bool(paused)
        if self._paused:
            self._anim_timer.stop()
            self._geometry_timer.stop()
        else:
            self._last_tick_time = time.perf_counter()
            self._anim_timer.start(self._frame_interval_ms)
            self._geometry_timer.start(1000)

    def set_intensity(self, value: float):
        self._config.set('snowfall.intensity', float(value))
        self._particle_system.update_config()

    def set_wind_strength(self, value: float):
        self._config.set('snowfall.wind_strength', float(value))
        self._particle_system.update_config()

    def set_wind_direction(self, direction: str):
        self._config.set('snowfall.wind_direction', str(direction))
        self._particle_system.update_config()

    def set_size_range(self, min_size: float, max_size: float):
        s_min, s_max = float(min_size), float(max_size)
        if s_min > s_max: s_max = s_min
        self._config.set('snowfall.flake_size_min', s_min)
        self._config.set('snowfall.flake_size_max', s_max)
        self._particle_system.update_config()

    def set_speed_multiplier(self, value: float):
        self._config.set('snowfall.fall_speed_multiplier', float(value))
        self._particle_system.update_config()

    def set_max_particles(self, value: int):
        self._config.set('performance.max_particles', int(value))
        self._particle_system.update_config()

    def set_target_fps(self, fps: int):
        fps = max(15, min(120, int(fps)))
        self._config.set('performance.target_fps', fps)
        self._frame_interval_ms = max(8, int(round(1000.0 / fps)))
        if not self._paused:
            self._anim_timer.start(self._frame_interval_ms)

    def set_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('enabled', enabled)
        self._particle_system.set_enabled(enabled)
        if self._accumulation:
            self._accumulation.enabled = enabled and bool(self._config.get('accumulation.enabled', True))
            if not enabled: self._accumulation.clear()
        self._config.save()
        self.update()

    def set_accumulation_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('accumulation.enabled', enabled)
        if self._accumulation:
            self._accumulation.enabled = enabled and bool(self._config.get('enabled', True))
            if not enabled: self._accumulation.clear()
        self._config.save()
        self.update()

    def set_melt_speed(self, value: float):
        self._config.set('accumulation.melt_speed', float(value))
        if self._accumulation: self._accumulation.update_config()

    def set_build_speed(self, value: float):
        self._config.set('accumulation.build_speed', float(value))
        if self._accumulation: self._accumulation.update_config()

    def set_max_height(self, value: int):
        self._config.set('accumulation.max_height', int(value))
        if self._accumulation: self._accumulation.update_config()

    def set_diffusion(self, value: float):
        self._config.set('accumulation.diffusion', float(value))
        if self._accumulation: self._accumulation.update_config()