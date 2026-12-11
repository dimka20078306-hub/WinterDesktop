"""
Desktop Overlay - прозрачное клик-сквозь окно для снегопада и сугробов на Windows 11.
"""

import time
from typing import Optional
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtGui import QPainter, QColor, QPen

from windows.win32_api import (
    user32, HWND_BOTTOM, HWND_NOTOPMOST,
    WS_EX_TRANSPARENT, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
    SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE, SWP_FRAMECHANGED,
    get_virtual_screen_rect, set_window_ex_style, attach_to_desktop,
)
from core.particle_system import ParticleSystem
from core.snow_accumulation import SnowAccumulation
from windows.desktop_detector import DesktopDetector
from core.config import ConfigManager


class DesktopOverlay(QWidget):
    """
    Полноэкранный прозрачный оверлей над рабочим столом и панелью задач.
    - WA_TranslucentBackground: честная альфа-прозрачность (сглаживание и полупрозрачность)
    - WS_EX_TRANSPARENT + WindowTransparentForInput: все клики и перетаскивания проходят сквозь
    - WS_EX_NOACTIVATE + WindowDoesNotAcceptFocus: не перехватывает фокус
    - WS_EX_TOOLWINDOW: скрыто из панели задач и Alt+Tab
    """

    def __init__(self, config: Optional[ConfigManager] = None, parent=None, debug: bool = False):
        super().__init__(parent)

        self._config = config if config is not None else ConfigManager()
        self._debug_overlay = debug

        # Важно: БЕЗ WindowStaysOnTopHint. Окно должно быть ниже обычных приложений,
        # но выше рабочего стола/иконок (размещение в desktop z-order).
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowTransparentForInput |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        self._cached_vrect = self._query_virtual_rect()
        self.setGeometry(self._cached_vrect)

        self._detector = DesktopDetector()
        self._detector.initialize()

        self._accumulation = SnowAccumulation(
            self._cached_vrect,
            self._config,
            surface_rect=self._detector.get_taskbar_rect()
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

    @staticmethod
    def _query_virtual_rect() -> QRect:
        vrect = get_virtual_screen_rect()
        return QRect(vrect.left, vrect.top, max(1, vrect.right - vrect.left), max(1, vrect.bottom - vrect.top))

    def _on_animation_tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick_time))
        self._last_tick_time = now

        self._particle_system.update(dt)
        self._frame_count += 1
        self.update()

    def _check_geometry_changes(self):
        new_rect = self._query_virtual_rect()
        if new_rect != self._cached_vrect:
            self._cached_vrect = new_rect
            self.setGeometry(new_rect)
            self._particle_system.on_screen_resize(new_rect)
            self._setup_z_order()

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_win32_styles()
        self._setup_z_order()

    def _apply_win32_styles(self):
        """Добавляет Win32-флаги прозрачности для ввода и отсутствия фокуса."""
        hwnd = int(self.winId())
        set_window_ex_style(
            hwnd,
            add_flags=WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            remove_flags=0
        )

    def _setup_z_order(self):
        """Размещает overlay над рабочим столом/иконками, но ниже обычных окон."""
        hwnd = int(self.winId())
        # Основной путь: привязка к desktop z-order (без TOPMOST).
        if not attach_to_desktop(hwnd):
            # Fallback: хотя бы убрать TOPMOST и опустить в низ обычного z-order.
            user32.SetWindowPos(
                hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED
            )
            user32.SetWindowPos(
                hwnd, HWND_BOTTOM, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
            )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Переходим из локальных координат виджета (0, 0) в виртуальные экранные координаты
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
        x, y, w, h = 10, 10, 320, 210
        painter.drawRect(x, y, w, h)

        painter.setPen(QColor(255, 255, 255))
        stats = self._particle_system.get_stats()
        accum_stats = self._accumulation.get_stats() if self._accumulation else {}

        painter.drawText(x + 5, y + 18, "Winter Desktop (Debug)")
        painter.drawText(x + 5, y + 36, f"Particles: {stats['total']} / {self._particle_system.max_particles}")
        painter.drawText(x + 5, y + 54, f"Overlay: {self.geometry().width()}x{self.geometry().height()}")
        painter.drawText(x + 5, y + 72, f"Taskbar: {self._detector.get_taskbar_rect()}")
        painter.drawText(x + 5, y + 90, f"Snow vol={accum_stats.get('total_volume', 0):.1f}")

    def closeEvent(self, event):
        self._anim_timer.stop()
        self._geometry_timer.stop()
        if self._detector:
            self._detector.cleanup()
        super().closeEvent(event)

    # ============================================================
    # Публичный API для настроек и трея
    # ============================================================

    def is_paused(self) -> bool:
        return self._paused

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
        s_min = float(min_size)
        s_max = float(max_size)
        if s_min > s_max:
            s_max = s_min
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
            if not enabled:
                self._accumulation.clear()
        self._config.save()
        self.update()

    def set_accumulation_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('accumulation.enabled', enabled)
        if self._accumulation:
            self._accumulation.enabled = enabled and bool(self._config.get('enabled', True))
            if not enabled:
                self._accumulation.clear()
        self._config.save()
        self.update()

    def set_melt_speed(self, value: float):
        self._config.set('accumulation.melt_speed', float(value))
        if self._accumulation:
            self._accumulation.update_config()

    def set_build_speed(self, value: float):
        self._config.set('accumulation.build_speed', float(value))
        if self._accumulation:
            self._accumulation.update_config()

    def set_max_height(self, value: int):
        self._config.set('accumulation.max_height', int(value))
        if self._accumulation:
            self._accumulation.update_config()

    def set_diffusion(self, value: float):
        self._config.set('accumulation.diffusion', float(value))
        if self._accumulation:
            self._accumulation.update_config()
