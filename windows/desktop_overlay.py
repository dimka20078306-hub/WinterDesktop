"""
Desktop Overlay - прозрачные клик-сквозь окна для снегопада и сугробов на Windows 11.
Создает отдельный оверлей на каждый монитор (QScreen) в нативных логических координатах Qt,
благодаря чему каждый монитор корректно использует свой devicePixelRatio (100%, 175%, 200%, 225%, 300%).
"""

import time
import ctypes
import logging
from ctypes import wintypes
from typing import Optional, List, Dict, Callable, Set
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import QObject, Qt, QTimer, QRect, QEvent
from PySide6.QtGui import QPainter, QColor, QPen, QGuiApplication, QScreen

from windows.win32_api import (
    user32, shcore, MONITORINFO, MONITOR_DEFAULTTONEAREST,
    WS_EX_TRANSPARENT, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST,
    set_window_ex_style, attach_to_desktop, set_window_noactivate_topmost,
)
from windows.desktop_detector import DesktopDetector, MDT_EFFECTIVE_DPI
from windows.window_tracker import WindowTracker
from core.particle_system import ParticleSystem, SnowfallModulator, WindField
from core.snow_accumulation import SnowAccumulation
from core.window_snow import WindowSnowManager
from core.config import ConfigManager

logger = logging.getLogger(__name__)


def get_monitor_physical_metrics(hwnd: int) -> tuple:
    """Возвращает (rc_left, rc_top, rc_right, rc_bottom, scale) для монитора окна hwnd."""
    if not hwnd:
        return (0, 0, 1920, 1080, 1.0)
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return (0, 0, 1920, 1080, 1.0)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
        return (0, 0, 1920, 1080, 1.0)
    dpi_x = wintypes.UINT()
    dpi_y = wintypes.UINT()
    scale = 1.0
    if shcore.GetDpiForMonitor(monitor, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
        if dpi_x.value > 0:
            scale = dpi_x.value / 96.0
    rc = mi.rcMonitor
    return (rc.left, rc.top, rc.right, rc.bottom, scale)


def map_physical_icons_to_monitor(
    phys_icons: List[QRect],
    hwnd: int,
    taskbar_top_y: int,
) -> List[QRect]:
    """Преобразует физические прямоугольники иконок Win32 в локальные поверхности шапок снега для монитора hwnd."""
    if not phys_icons or not hwnd:
        return []

    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return []

    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
        return []

    dpi_x = wintypes.UINT()
    dpi_y = wintypes.UINT()
    scale = 1.0
    if shcore.GetDpiForMonitor(monitor, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
        if dpi_x.value > 0:
            scale = dpi_x.value / 96.0

    rc = mi.rcMonitor
    caps: List[QRect] = []
    for pr in phys_icons:
        cx = pr.left() + pr.width() // 2
        cy = pr.top() + pr.height() // 2
        if not (rc.left <= cx < rc.right and rc.top <= cy < rc.bottom):
            continue

        lx = int(round((pr.left() - rc.left) / scale))
        ly = int(round((pr.top() - rc.top) / scale))
        lw = max(1, int(round(pr.width() / scale)))
        lh = max(1, int(round(pr.height() / scale)))

        # Ширина видимой иконки внутри ячейки LVIR_ICON обычно ~1.15x её высоты; центрируем шапку.
        max_w = lw - 6 if lw > 30 else lw
        cap_w = max(24, min(max_w, int(round(lh * 1.18))))
        cap_left = lx + max(0, (lw - cap_w) // 2)
        cap_y = ly + 2  # +2 DIP чтобы шапка плотно лежала на верхней кромке иконки

        if cap_y < 2 or cap_y >= taskbar_top_y - 4:
            continue

        caps.append(QRect(cap_left, cap_y - 1, cap_w, 1))

    return caps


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
        window_snow: Optional[WindowSnowManager] = None,
        shared_modulator: Optional[SnowfallModulator] = None,
        peer_hwnds_provider: Optional[Callable[[], Set[int]]] = None,
        debug: bool = False,
        parent=None,
    ):
        super().__init__(parent)

        self._screen = screen
        self._config = config
        self._shared_wind = shared_wind
        self._window_snow = window_snow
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
        self._mon_metrics = (0, 0, max(1, self._last_geom.width()), max(1, self._last_geom.height()), max(0.5, self._last_dpr))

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
            extra_collision_cb=self._check_window_collision,
            modulator=shared_modulator,
        )

        self._dpr_sync_timer = QTimer(self)
        self._dpr_sync_timer.setSingleShot(True)
        self._dpr_sync_timer.timeout.connect(lambda: self.sync_to_screen(force=True))

        self.winId()
        self._bind_to_screen()
        self._refresh_mon_metrics()

    def _refresh_mon_metrics(self):
        self._mon_metrics = get_monitor_physical_metrics(self.hwnd_int())

    def _check_window_collision(self, lx: float, prev_ly: float, new_ly: float, flake_size: float, mass: float) -> bool:
        if self._window_snow is None or not self._window_snow.is_active():
            return False
        rc_left, rc_top, _, _, scale = self._mon_metrics
        px = rc_left + lx * scale
        prev_py = rc_top + prev_ly * scale
        new_py = rc_top + new_ly * scale
        return self._window_snow.try_catch_falling_flake(px, prev_py, new_py, flake_size, mass)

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
        self._refresh_mon_metrics()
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
            self._refresh_mon_metrics()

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

    def update_icon_rects(self, phys_icons: List[QRect]):
        if not self._accumulation:
            return
        taskbar_top_y = compute_surface_rect_for_screen(self._screen).top() + 1
        caps = map_physical_icons_to_monitor(phys_icons, self.hwnd_int(), taskbar_top_y)
        self._accumulation.set_icon_rects(caps)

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


class WindowSnowOverlayWidget(QWidget):
    """Прозрачный клик-сквозь верхний слой для сугробов на границах открытых окон и осыпающихся частиц."""

    def __init__(self, screen: QScreen, window_snow: WindowSnowManager, parent=None):
        super().__init__(parent)
        self._screen = screen
        self._window_snow = window_snow
        self._last_geom = screen.geometry()
        self._last_dpr = screen.devicePixelRatio()
        self._syncing = False
        self._was_empty = True
        self._mon_metrics = (0, 0, max(1, self._last_geom.width()), max(1, self._last_geom.height()), max(0.5, self._last_dpr))

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowTransparentForInput |
            Qt.WindowType.WindowDoesNotAcceptFocus |
            Qt.WindowType.WindowStaysOnTopHint
        )

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        self._dpr_sync_timer = QTimer(self)
        self._dpr_sync_timer.setSingleShot(True)
        self._dpr_sync_timer.timeout.connect(lambda: self.sync_to_screen(force=True))

        self.winId()
        self._bind_to_screen()
        self._refresh_mon_metrics()

    def hwnd_int(self) -> int:
        return int(self.winId())

    def _bind_to_screen(self):
        wh = self.windowHandle()
        if wh is not None and wh.screen() != self._screen:
            wh.setScreen(self._screen)
        geom = self._screen.geometry()
        if self.geometry() != geom:
            self.setGeometry(geom)

    def _refresh_mon_metrics(self):
        self._mon_metrics = get_monitor_physical_metrics(self.hwnd_int())

    def _apply_win32_styles(self):
        hwnd = self.hwnd_int()
        set_window_ex_style(
            hwnd,
            add_flags=WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
            remove_flags=0,
        )
        set_window_noactivate_topmost(hwnd)

    def showEvent(self, event):
        super().showEvent(event)
        self._bind_to_screen()
        self._refresh_mon_metrics()
        self._apply_win32_styles()

    def event(self, e):
        res = super().event(e)
        if e.type() == QEvent.Type.DevicePixelRatioChange:
            if not self._syncing and hasattr(self, '_dpr_sync_timer'):
                self._dpr_sync_timer.start(0)
        return res

    def sync_to_screen(self, force: bool = False) -> bool:
        if self._syncing:
            return False
        self._syncing = True
        try:
            geom = self._screen.geometry()
            dpr = self._screen.devicePixelRatio()
            if not force and geom == self._last_geom and abs(dpr - self._last_dpr) <= 1e-3:
                return False
            self._last_geom = geom
            self._last_dpr = dpr
            self._bind_to_screen()
            self._refresh_mon_metrics()
            self._apply_win32_styles()
            self.update()
            return True
        finally:
            self._syncing = False

    def refresh_render(self):
        rc_left, rc_top, rc_right, rc_bottom, _ = self._mon_metrics
        has_content = self._window_snow.has_visible_content_on_monitor(rc_left, rc_top, rc_right, rc_bottom)
        if has_content or not self._was_empty:
            self.update()
            self._was_empty = not has_content

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rc_left, rc_top, rc_right, rc_bottom, scale = self._mon_metrics
        self._window_snow.render_on_monitor(
            painter, rc_left, rc_top, rc_right, rc_bottom, scale, self.width(), self.height()
        )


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
        self._window_overlays: Dict[QScreen, WindowSnowOverlayWidget] = {}
        self._screen_connections: Dict[QScreen, List] = {}

        self._detector = DesktopDetector()
        self._detector.initialize()

        vrect = self._compute_logical_virtual_rect()
        self._shared_wind = WindField(vrect.width(), vrect.height(), self._config)
        self._shared_modulator = SnowfallModulator(self._config)

        self._window_tracker = WindowTracker()
        self._window_snow = WindowSnowManager(self._config, wind=self._shared_wind)

        for screen in QGuiApplication.screens():
            self._add_screen(screen)
        self._sync_icons_to_monitors()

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

        # Таймер отслеживания положения иконок рабочего стола
        self._icons_timer = QTimer(self)
        self._icons_timer.timeout.connect(self._check_icons_changes)
        self._icons_timer.start(2000)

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

    def _all_own_hwnds(self) -> Set[int]:
        hwnds = {w.hwnd_int() for w in self._monitors.values()}
        hwnds.update(w.hwnd_int() for w in self._window_overlays.values())
        return hwnds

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
            window_snow=self._window_snow,
            shared_modulator=self._shared_modulator,
            peer_hwnds_provider=self._peer_hwnds,
            debug=self._debug_overlay,
        )
        self._monitors[screen] = widget

        win_overlay = WindowSnowOverlayWidget(screen=screen, window_snow=self._window_snow)
        self._window_overlays[screen] = win_overlay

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
            win_overlay.show()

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
        win_overlay = self._window_overlays.pop(screen, None)
        if win_overlay is not None:
            win_overlay.close()
            win_overlay.deleteLater()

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

        any_synced = False
        for screen, widget in list(self._monitors.items()):
            offset = self._wind_offset_for_screen(screen, vrect)
            should_force = force and (target_screen is None or target_screen == screen)
            if widget.sync_to_screen(wind_offset=offset, force=should_force):
                any_synced = True
            win_overlay = self._window_overlays.get(screen)
            if win_overlay is not None:
                win_overlay.sync_to_screen(force=should_force)
        if any_synced:
            self._sync_icons_to_monitors()

    def _sync_icons_to_monitors(self):
        if not self._config.get('accumulation.icons_enabled', True):
            for widget in list(self._monitors.values()):
                if widget._accumulation:
                    widget._accumulation.set_icon_rects([])
            return
        phys_icons = self._detector.get_physical_icons_rects() if self._detector else []
        for widget in list(self._monitors.values()):
            widget.update_icon_rects(phys_icons)

    def _check_icons_changes(self):
        if (
            not self._config.get('enabled', True)
            or not self._config.get('accumulation.enabled', True)
            or not self._config.get('accumulation.icons_enabled', True)
        ):
            return
        if self._detector and self._detector.update_icons_only():
            self._sync_icons_to_monitors()

    def _check_geometry_changes(self):
        # Сверяем набор экранов и геометрию каждого монитора
        current_screens = set(QGuiApplication.screens())
        for removed in [s for s in self._monitors if s not in current_screens]:
            self._remove_screen(removed)
        for added in [s for s in QGuiApplication.screens() if s not in self._monitors]:
            self._add_screen(added)
        self._sync_all_monitors(force=False)

    def _desktop_collision_from_physical(self, px: float, prev_py: float, new_bottom_py: float, mass: float) -> bool:
        """Передаёт столкновение осыпавшейся частицы в накопление на ярлыках/таскбаре нужного монитора."""
        for widget in list(self._monitors.values()):
            rc_left, rc_top, rc_right, rc_bottom, scale = widget._mon_metrics
            if rc_left <= px < rc_right and rc_top <= new_bottom_py < rc_bottom + 20:
                if widget._accumulation:
                    lx = (px - rc_left) / scale
                    prev_ly = (prev_py - rc_top) / scale
                    new_bottom_ly = (new_bottom_py - rc_top) / scale
                    return widget._accumulation.check_collision_and_add(lx, prev_ly, new_bottom_ly, mass)
        return False

    def _wind_coords_from_physical(self, px: float, py: float) -> tuple:
        """Возвращает (wind_x, wind_y, scale) в координатах общего WindField для физической точки (px, py)."""
        for widget in list(self._monitors.values()):
            rc_left, rc_top, rc_right, rc_bottom, scale = widget._mon_metrics
            if rc_left <= px < rc_right and rc_top <= py < rc_bottom:
                lx = (px - rc_left) / scale
                ly = (py - rc_top) / scale
                return (
                    lx + widget._particle_system._wind_offset_x,
                    ly + widget._particle_system._wind_offset_y,
                    scale,
                )
        # Fallback: ближайший монитор или масштаб 1.0
        for widget in list(self._monitors.values()):
            rc_left, rc_top, _, _, scale = widget._mon_metrics
            return (
                (px - rc_left) / scale + widget._particle_system._wind_offset_x,
                (py - rc_top) / scale + widget._particle_system._wind_offset_y,
                scale,
            )
        return (px, py, 1.0)

    def _on_animation_tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick_time))
        self._last_tick_time = now

        self._shared_wind.update(dt)
        self._shared_modulator.update(dt)

        if self._window_snow.is_active():
            tracked = self._window_tracker.update(self._all_own_hwnds())
            self._window_snow.sync_windows(tracked, dt)

        v_bottom_px = 0.0
        for widget in list(self._monitors.values()):
            widget.step(dt)
            v_bottom_px = max(v_bottom_px, float(widget._mon_metrics[3]))

        if self._window_snow.is_active():
            self._window_snow.step(
                dt,
                desktop_collision_cb=self._desktop_collision_from_physical,
                v_bottom_px=v_bottom_px if v_bottom_px > 0 else 2160.0,
                wind_coord_cb=self._wind_coords_from_physical,
            )

        for win_overlay in list(self._window_overlays.values()):
            win_overlay.refresh_render()

        self._frame_count += 1

    def show(self):
        self._shown = True
        for widget in list(self._monitors.values()):
            widget.show()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.show()
        self._sync_icons_to_monitors()

    def update(self):
        for widget in list(self._monitors.values()):
            widget.update()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.update()

    def close(self):
        self._shown = False
        self._anim_timer.stop()
        self._geometry_timer.stop()
        self._icons_timer.stop()
        if self._detector:
            self._detector.cleanup()
        for screen in list(self._monitors.keys()):
            self._remove_screen(screen)

    def clear_accumulation(self):
        for widget in list(self._monitors.values()):
            if widget._accumulation:
                widget._accumulation.clear()
            widget.update()
        self._window_snow.clear()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.refresh_render()

    def is_paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool):
        self._paused = bool(paused)
        if self._paused:
            self._anim_timer.stop()
            self._geometry_timer.stop()
            self._icons_timer.stop()
        else:
            self._last_tick_time = time.perf_counter()
            self._anim_timer.start(self._frame_interval_ms)
            self._geometry_timer.start(1000)
            self._icons_timer.start(2000)

    def _update_all_particles_config(self):
        for widget in list(self._monitors.values()):
            widget._particle_system.update_config()

    def _update_all_accumulation_config(self):
        for widget in list(self._monitors.values()):
            if widget._accumulation:
                widget._accumulation.update_config()
        self._window_snow.update_config()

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
        self._window_snow.update_config()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.refresh_render()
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
        self._window_snow.update_config()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.refresh_render()
        self._config.save()

    def set_icons_accumulation_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('accumulation.icons_enabled', enabled)
        for widget in list(self._monitors.values()):
            if widget._accumulation:
                widget._accumulation.icons_enabled = enabled
                if not enabled:
                    widget._accumulation.clear_icons()
            widget.update()
        if enabled and self._detector:
            self._detector.update_icons_only(force=True)
            self._sync_icons_to_monitors()
        self._config.save()

    def set_windows_accumulation_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('accumulation.windows_enabled', enabled)
        self._window_snow.update_config()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.refresh_render()
        self._config.save()

    def set_variable_intensity_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('effects.variable_intensity', enabled)
        self._shared_modulator.update_config()
        self._update_all_particles_config()
        self._config.save()

    def set_snow_dust_enabled(self, enabled: bool):
        enabled = bool(enabled)
        self._config.set('effects.snow_dust', enabled)
        self._update_all_particles_config()
        self._window_snow.update_config()
        for win_overlay in list(self._window_overlays.values()):
            win_overlay.refresh_render()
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