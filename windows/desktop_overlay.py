"""
Desktop Overlay - прозрачные клик-сквозь окна для снегопада и сугробов на Windows 11.
Создает отдельный оверлей на каждый монитор (QScreen) в нативных логических координатах Qt,
благодаря чему каждый монитор корректно использует свой devicePixelRatio (100%, 175%, 200%, 225%, 300%).
"""

import time
import logging
from typing import Optional, List, Dict, Callable, Set
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import QObject, Qt, QTimer, QRect, QEvent
from PySide6.QtGui import QPainter, QColor, QPen, QGuiApplication, QScreen

from windows.win32_api import (
    WS_EX_TRANSPARENT, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
    set_window_ex_style, attach_to_desktop,
)
from core.particle_system import ParticleSystem, WindField
from core.snow_accumulation import SnowAccumulation
from core.config import ConfigManager

logger = logging.getLogger(__name__)


def compute_surface_rect_for_screen(screen: QScreen) -> QRect:
    """Возвращает прямоугольник поверхности накопления в локальных логических координатах экрана."""
    geom = screen.geometry()
    avail = screen.availableGeometry()
    local_avail = avail.translated(-geom.topLeft())

    surf_left = max(0, local_avail.left())
    surf_width = max(1, min(geom.width() - surf_left, local_avail.width()))
    # Если панель задач снизу, local_avail.bottom() + 1 — её верхняя кромка.
    # Если панель задач скрыта или с другого края, local_avail.bottom() + 1 == geom.height().
    surf_bottom_y = min(geom.height(), max(1, local_avail.bottom() + 1))

    # SnowAccumulation._add_surface использует rect.top() + 1 как координату поверхности y.
    return QRect(surf_left, surf_bottom_y - 1, surf_width, 1)


class MonitorOverlayWidget(QWidget):
    """Оверлей снегопада и сугробов для одного монитора (QScreen)."""

    def __init__(
        self,
        screen: QScreen,
        config: ConfigManager,
        shared_wind: WindField,
        wind_offset: tuple,
        peer_hwnds_provider: Optional[Callable[[], Set[int]]] = None,
        debug: bool = False,
        parent=None,
    ):
        super().__init__(parent)

        self._screen = screen
        self._config = config
        self._shared_wind = shared_wind
        self._peer_hwnds_provider = peer_hwnds_provider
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

        self._last_geom = screen.geometry()
        self._last_avail = screen.availableGeometry()
        self._last_dpr = screen.devicePixelRatio()
        self._syncing = False

        local_rect = QRect(0, 0, max(1, self._last_geom.width()), max(1, self._last_geom.height()))
        surface_rect = compute_surface_rect_for_screen(screen)

        self._accumulation = SnowAccumulation(
            local_rect,
            self._config,
            surface_rects=[surface_rect],
        )

        self._particle_system = ParticleSystem(
            local_rect,
            self._config,
            accumulation=self._accumulation,
            wind=self._shared_wind,
            wind_offset=wind_offset,
        )

        self._dpr_sync_timer = QTimer(self)
        self._dpr_sync_timer.setSingleShot(True)
        self._dpr_sync_timer.timeout.connect(lambda: self.sync_to_screen(force=True))

        self.winId()
        self._bind_to_screen()

    def _bind_to_screen(self):
        wh = self.windowHandle()
        if wh is not None and wh.screen() != self._screen:
            wh.setScreen(self._screen)
        geom = self._screen.geometry()
        if self.geometry() != geom:
            self.setGeometry(geom)

    def hwnd_int(self) -> int:
        return int(self.winId())

    def showEvent(self, event):
        super().showEvent(event)
        self._bind_to_screen()
        self._apply_win32_styles()
        self.setup_z_order()

    def event(self, e):
        res = super().event(e)
        if e.type() == QEvent.Type.DevicePixelRatioChange:
            if not self._syncing and hasattr(self, '_dpr_sync_timer'):
                self._dpr_sync_timer.start(0)
        return res

    def _apply_win32_styles(self):
        hwnd = self.hwnd_int()
        set_window_ex_style(
            hwnd,
            add_flags=WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            remove_flags=0,
        )

    def setup_z_order(self):
        hwnd = self.hwnd_int()
        peers = self._peer_hwnds_provider() if self._peer_hwnds_provider else None
        attach_to_desktop(hwnd, peer_hwnds=peers)

    def sync_to_screen(self, wind_offset: Optional[tuple] = None, force: bool = False) -> bool:
        if self._syncing or self._particle_system is None:
            return False

        self._syncing = True
        try:
            if wind_offset is not None:
                self._particle_system.set_wind_offset(wind_offset[0], wind_offset[1])

            geom = self._screen.geometry()
            avail = self._screen.availableGeometry()
            dpr = self._screen.devicePixelRatio()

            changed = (
                force
                or geom != self._last_geom
                or avail != self._last_avail
                or abs(dpr - self._last_dpr) > 1e-3
            )
            if not changed:
                return False

            self._last_geom = geom
            self._last_avail = avail
            self._last_dpr = dpr

            self._bind_to_screen()

            local_rect = QRect(0, 0, max(1, geom.width()), max(1, geom.height()))
            surface_rect = compute_surface_rect_for_screen(self._screen)

            self._particle_system.on_screen_resize(local_rect, [surface_rect])
            self.setup_z_order()
            self.update()
            logger.info(
                f"Synced monitor overlay '{self._screen.name()}': "
                f"geom={geom.width()}x{geom.height()}@{geom.x()},{geom.y()}, "
                f"avail={avail.width()}x{avail.height()}@{avail.x()},{avail.y()}, "
                f"DPR={dpr:.2f}, surface_y={surface_rect.top() + 1}"
            )
            return True
        finally:
            self._syncing = False

    def step(self, dt: float):
        self._particle_system.update(dt)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Рисуем в нативных логических координатах окна — Qt сам применяет devicePixelRatio монитора.
        if self._accumulation:
            self._accumulation.render(painter)

        self._particle_system.render(painter)

        if self._debug_overlay:
            self._draw_debug_info(painter)

    def _draw_debug_info(self, painter: QPainter):
        painter.setPen(QPen(QColor(255, 0, 0), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        x, y, w, h = 10, 10, 360, 125
        painter.drawRect(x, y, w, h)
        painter.setPen(QColor(255, 255, 255))
        stats = self._particle_system.get_stats()
        accum_stats = self._accumulation.get_stats() if self._accumulation else {}
        painter.drawText(x + 8, y + 20, f"Winter Desktop [{self._screen.name()}] DPR={self._screen.devicePixelRatio():.2f}")
        painter.drawText(x + 8, y + 40, f"Particles: {stats['total']} / {self._particle_system.effective_max_particles}")
        painter.drawText(x + 8, y + 60, f"Logical size: {self.width()}x{self.height()}")
        painter.drawText(x + 8, y + 80, f"Surface Y: {self._accumulation.surfaces[0].y if self._accumulation.surfaces else 0:.0f}")
        painter.drawText(x + 8, y + 100, f"Snow vol={accum_stats.get('total_volume', 0):.1f}")


class DesktopOverlay(QObject):
    """Менеджер оверлеев для всех подключённых мониторов."""

    def __init__(self, config: Optional[ConfigManager] = None, parent=None, debug: bool = False):
        super().__init__(parent)

        self._config = config if config is not None else ConfigManager()
        self._debug_overlay = debug
        self._shown = False
        self._paused = False
        self._frame_count = 0

        self._monitors: Dict[QScreen, MonitorOverlayWidget] = {}
        self._screen_connections: Dict[QScreen, List] = {}

        vrect = self._compute_logical_virtual_rect()
        self._shared_wind = WindField(vrect.width(), vrect.height(), self._config)

        for screen in QGuiApplication.screens():
            self._add_screen(screen)

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._on_screen_added)
            app.screenRemoved.connect(self._on_screen_removed)

        target_fps = max(15, min(120, int(self._config.get('performance.target_fps', 60))))
        self._frame_interval_ms = max(8, int(round(1000.0 / target_fps)))

        self._last_tick_time = time.perf_counter()
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_animation_tick)
        self._anim_timer.start(self._frame_interval_ms)

        # Запасной таймер на случай изменения панели задач без сигнала Qt
        self._geometry_timer = QTimer(self)
        self._geometry_timer.timeout.connect(self._check_geometry_changes)
        self._geometry_timer.start(1000)

    def _compute_logical_virtual_rect(self) -> QRect:
        screens = QGuiApplication.screens()
        if not screens:
            return QRect(0, 0, 1920, 1080)
        left = min(s.geometry().left() for s in screens)
        top = min(s.geometry().top() for s in screens)
        right = max(s.geometry().left() + s.geometry().width() for s in screens)
        bottom = max(s.geometry().top() + s.geometry().height() for s in screens)
        return QRect(left, top, max(1, right - left), max(1, bottom - top))

    def _peer_hwnds(self) -> Set[int]:
        return {w.hwnd_int() for w in self._monitors.values()}

    def _wind_offset_for_screen(self, screen: QScreen, vrect: QRect) -> tuple:
        geom = screen.geometry()
        return (float(geom.left() - vrect.left()), float(geom.top() - vrect.top()))

    def _add_screen(self, screen: QScreen):
        if screen in self._monitors:
            return
        vrect = self._compute_logical_virtual_rect()
        self._shared_wind.width = vrect.width()
        self._shared_wind.height = vrect.height()
        offset = self._wind_offset_for_screen(screen, vrect)

        widget = MonitorOverlayWidget(
            screen=screen,
            config=self._config,
            shared_wind=self._shared_wind,
            wind_offset=offset,
            peer_hwnds_provider=self._peer_hwnds,
            debug=self._debug_overlay,
        )
        self._monitors[screen] = widget

        c1 = screen.geometryChanged.connect(lambda _g, s=screen: self._on_screen_changed(s))
        c2 = screen.availableGeometryChanged.connect(lambda _a, s=screen: self._on_screen_changed(s))
        c3 = screen.logicalDotsPerInchChanged.connect(lambda _d, s=screen: self._on_screen_changed(s))
        self._screen_connections[screen] = [
            (screen.geometryChanged, c1),
            (screen.availableGeometryChanged, c2),
            (screen.logicalDotsPerInchChanged, c3),
        ]

        if self._shown:
            widget.show()

        logger.info(
            f"Added monitor overlay '{screen.name()}': "
            f"geom={screen.geometry().width()}x{screen.geometry().height()}@{screen.geometry().x()},{screen.geometry().y()}, "
            f"DPR={screen.devicePixelRatio():.2f}"
        )

    def _remove_screen(self, screen: QScreen):
        conns = self._screen_connections.pop(screen, [])
        for sig, conn in conns:
            try:
                sig.disconnect(conn)
            except Exception:
                pass
        widget = self._monitors.pop(screen, None)
        if widget is not None:
            widget.close()
            widget.deleteLater()
            logger.info(f"Removed monitor overlay '{screen.name()}'")

    def _on_screen_added(self, screen: QScreen):
        self._add_screen(screen)
        self._sync_all_monitors(force=False)

    def _on_screen_removed(self, screen: QScreen):
        self._remove_screen(screen)
        self._sync_all_monitors(force=False)

    def _on_screen_changed(self, screen: QScreen):
        self._sync_all_monitors(force=False, target_screen=screen)

    def _sync_all_monitors(self, force: bool = False, target_screen: Optional[QScreen] = None):
        vrect = self._compute_logical_virtual_rect()
        self._shared_wind.width = vrect.width()
        self._shared_wind.height = vrect.height()

        for screen, widget in list(self._monitors.items()):
            offset = self._wind_offset_for_screen(screen, vrect)
            should_force = force and (target_screen is None or target_screen == screen)
            widget.sync_to_screen(wind_offset=offset, force=should_force)

    def _check_geometry_changes(self):
        # Сверяем набор экранов и геометрию каждого монитора
        current_screens = set(QGuiApplication.screens())
        for removed in [s for s in self._monitors if s not in current_screens]:
            self._remove_screen(removed)
        for added in [s for s in QGuiApplication.screens() if s not in self._monitors]:
            self._add_screen(added)
        self._sync_all_monitors(force=False)

    def _on_animation_tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick_time))
        self._last_tick_time = now

        self._shared_wind.update(dt)
        for widget in list(self._monitors.values()):
            widget.step(dt)

        self._frame_count += 1

    def show(self):
        self._shown = True
        for widget in list(self._monitors.values()):
            widget.show()

    def update(self):
        for widget in list(self._monitors.values()):
            widget.update()

    def close(self):
        self._shown = False
        self._anim_timer.stop()
        self._geometry_timer.stop()
        for screen in list(self._monitors.keys()):
            self._remove_screen(screen)

    def clear_accumulation(self):
        for widget in list(self._monitors.values()):
            if widget._accumulation:
                widget._accumulation.clear()
            widget.update()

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

    def _update_all_particles_config(self):
        for widget in list(self._monitors.values()):
            widget._particle_system.update_config()

    def _update_all_accumulation_config(self):
        for widget in list(self._monitors.values()):
            if widget._accumulation:
                widget._accumulation.update_config()

    def set_intensity(self, value: float):
        self._config.set('snowfall.intensity', float(value))
        self._update_all_particles_config()

    def set_wind_strength(self, value: float):
        v = float(value)
        self._config.set('snowfall.wind_strength', v)
        self._shared_wind.base_strength = v
        self._update_all_particles_config()

    def set_wind_direction(self, direction: str):
        d = str(direction)
        self._config.set('snowfall.wind_direction', d)
        self._shared_wind.set_direction_mode(d)
        self._update_all_particles_config()

    def set_size_range(self, min_size: float, max_size: float):
        s_min, s_max = float(min_size), float(max_size)
        if s_min > s_max:
            s_max = s_min
        self._config.set('snowfall.flake_size_min', s_min)
        self._config.set('snowfall.flake_size_max', s_max)
        self._update_all_particles_config()

    def set_speed_multiplier(self, value: float):
        self._config.set('snowfall.fall_speed_multiplier', float(value))
        self._update_all_particles_config()

    def set_max_particles(self, value: int):
        self._config.set('performance.max_particles', int(value))
        self._update_all_particles_config()

    def set_target_fps(self, fps: int):
        fps = max(15, min(120, int(fps)))
        self._config.set('performance.target_fps', fps)
        self._frame_interval_ms = max(8, int(round(1000.0 / fps)))
        if not self._paused:
            self._anim_timer.start(self._frame_interval_ms)

    def set_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('enabled', enabled)
        accum_cfg = bool(self._config.get('accumulation.enabled', True))
        for widget in list(self._monitors.values()):
            widget._particle_system.set_enabled(enabled)
            if widget._accumulation:
                widget._accumulation.enabled = enabled and accum_cfg
                if not enabled:
                    widget._accumulation.clear()
            widget.update()
        self._config.save()

    def set_accumulation_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('accumulation.enabled', enabled)
        main_enabled = bool(self._config.get('enabled', True))
        for widget in list(self._monitors.values()):
            if widget._accumulation:
                widget._accumulation.enabled = enabled and main_enabled
                if not enabled:
                    widget._accumulation.clear()
            widget.update()
        self._config.save()

    def set_melt_speed(self, value: float):
        self._config.set('accumulation.melt_speed', float(value))
        self._update_all_accumulation_config()

    def set_build_speed(self, value: float):
        self._config.set('accumulation.build_speed', float(value))
        self._update_all_accumulation_config()

    def set_max_height(self, value: int):
        self._config.set('accumulation.max_height', int(value))
        self._update_all_accumulation_config()

    def set_diffusion(self, value: float):
        self._config.set('accumulation.diffusion', float(value))
        self._update_all_accumulation_config()