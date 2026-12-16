"""
Накопление и физика осыпания снега на верхних границах открытых окон.
- Профили снежных шапок привязаны к HWND окна и сохраняются при перетаскивании (в т.ч. между мониторами).
- Медленное перемещение: почти весь снег движется вместе с окном.
- Быстрое перемещение: снег срывается пропорционально скорости (с учётом пиков и краёв) и осыпается вниз.
- Разворачивание на весь экран (Maximize): весь снег с окна осыпается каскадом частиц.
- Осыпавшиеся частицы падают с гравитацией/сопротивлением воздуха и могут оседать на нижних окнах, ярлыках и таскбаре.
"""

import ctypes
import math
import random
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRegion

from core.config import ConfigManager
from core.particle_system import FlakeShapeGenerator, FlakeType, WindField
from core.snow_dust import SnowDustEmitter
from windows.desktop_detector import MDT_EFFECTIVE_DPI
from windows.win32_api import MONITORINFO, MONITOR_DEFAULTTONEAREST, shcore, user32
from windows.window_tracker import TrackedWindow


@dataclass
class ShedSnowParticle:
    px: float
    py: float
    vx: float  # DIP / sec
    vy: float  # DIP / sec
    size: float
    alpha: float
    mass: float
    source_hwnd: int
    flake_type: int = FlakeType.LIGHT
    rotation: float = 0.0
    rot_speed: float = 0.0
    sway_phase: float = 0.0
    sway_freq: float = 3.5
    sway_amp: float = 12.0
    wind_sensitivity: float = 1.0
    age: float = 0.0


@dataclass
class WindowSnowProfile:
    hwnd: int
    left: int
    top: int
    right: int
    bottom: int
    scale: float
    cols: int
    heights: List[float] = field(default_factory=list)
    has_snow: bool = False
    smooth_vx: float = 0.0
    smooth_vy: float = 0.0
    occluders_above: List[Tuple[int, int, int, int]] = field(default_factory=list)
    _cached_paths: List[QPainterPath] = field(default_factory=list)
    _cache_valid: bool = False

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)


class WindowSnowManager:
    """Управляет профилями снега на окнах и физикой осыпавшихся частиц."""

    CELL_SIZE = 4.0
    MAX_SHED_PARTICLES = 600

    def __init__(self, config: ConfigManager, wind: Optional[WindField] = None):
        self.config = config
        self.wind = wind
        self.enabled = bool(config.get("enabled", True))
        self.accum_enabled = bool(config.get("accumulation.enabled", True))
        self.windows_enabled = bool(config.get("accumulation.windows_enabled", True))
        self.max_height = float(config.get("accumulation.max_height", 24))
        self.build_speed = float(config.get("accumulation.build_speed", 0.5))
        self.melt_speed = float(config.get("accumulation.melt_speed", 0.15))
        self.diffusion = float(config.get("accumulation.diffusion", 0.12))
        self.snow_dust_enabled = bool(config.get("effects.snow_dust", True))

        self.profiles: Dict[int, WindowSnowProfile] = {}
        self.shed_particles: List[ShedSnowParticle] = []
        self.dust_emitter = SnowDustEmitter(max_particles=90)

    def is_active(self) -> bool:
        return self.enabled and self.accum_enabled and self.windows_enabled and self.max_height > 0

    def _window_cap_limit(self) -> float:
        return min(self.max_height, max(6.0, min(14.0, self.max_height * 0.5)))

    def update_config(self):
        self.enabled = bool(self.config.get("enabled", True))
        self.accum_enabled = bool(self.config.get("accumulation.enabled", True))
        self.windows_enabled = bool(self.config.get("accumulation.windows_enabled", True))
        self.max_height = float(self.config.get("accumulation.max_height", 24))
        self.build_speed = float(self.config.get("accumulation.build_speed", 0.5))
        self.melt_speed = float(self.config.get("accumulation.melt_speed", 0.15))
        self.diffusion = float(self.config.get("accumulation.diffusion", 0.12))
        self.snow_dust_enabled = bool(self.config.get("effects.snow_dust", True))
        if not self.snow_dust_enabled:
            self.dust_emitter.clear()

        if not self.is_active():
            self.clear()
            return

        cap = self._window_cap_limit()
        for prof in self.profiles.values():
            if prof.has_snow:
                for i in range(prof.cols):
                    if prof.heights[i] > cap:
                        prof.heights[i] = cap
                prof._cache_valid = False

    def clear(self):
        for prof in self.profiles.values():
            prof.heights = [0.0] * prof.cols
            prof.has_snow = False
            prof._cached_paths.clear()
            prof._cache_valid = True
        self.shed_particles.clear()
        self.dust_emitter.clear()

    @staticmethod
    def _monitor_scale_at_point(px: int, py: int) -> float:
        pt = wintypes.POINT(px, py)
        mon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        if not mon:
            return 1.0
        dpi_x = wintypes.UINT()
        dpi_y = wintypes.UINT()
        if shcore.GetDpiForMonitor(mon, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
            if dpi_x.value > 0:
                return dpi_x.value / 96.0
        return 1.0

    def _cols_for_width(self, phys_w: int, scale: float) -> int:
        logical_w = max(1.0, phys_w / max(0.5, scale))
        return max(1, int(math.ceil(logical_w / self.CELL_SIZE)))

    def _spawn_shed_particle(
        self,
        px: float,
        py: float,
        vx_dip: float,
        vy_dip: float,
        mass: float,
        source_hwnd: int,
    ):
        if len(self.shed_particles) >= self.MAX_SHED_PARTICLES:
            # Заменяем самую старую частицу при переполнении
            self.shed_particles.pop(0)

        size = max(1.3, min(4.2, 1.4 + mass * 1.1))
        alpha = max(0.55, min(0.92, 0.58 + mass * 0.18))
        r = random.random()
        if r < 0.55:
            ftype = FlakeType.LIGHT
            wind_sens = random.uniform(1.15, 1.65)
        elif r < 0.85:
            ftype = FlakeType.CLASSIC
            wind_sens = random.uniform(0.85, 1.25)
        else:
            ftype = FlakeType.HEAVY
            wind_sens = random.uniform(0.55, 0.85)
        self.shed_particles.append(
            ShedSnowParticle(
                px=px,
                py=py,
                vx=vx_dip,
                vy=vy_dip,
                size=size,
                alpha=alpha,
                mass=mass,
                source_hwnd=source_hwnd,
                flake_type=ftype,
                rotation=random.uniform(0.0, 360.0),
                rot_speed=random.uniform(-90.0, 90.0),
                sway_phase=random.uniform(0.0, 2.0 * math.pi),
                sway_freq=random.uniform(2.5, 5.0),
                sway_amp=random.uniform(6.0, 18.0),
                wind_sensitivity=wind_sens,
            )
        )

    def _shed_cells_range(
        self,
        prof: WindowSnowProfile,
        start_col: int,
        end_col: int,
        vx_dip: float,
        vy_dip: float,
        fraction: float = 1.0,
    ):
        """Осыпает снег из диапазона колонок профиля в падающие частицы."""
        if not prof.has_snow:
            return
        pending_mass = 0.0
        scale = max(0.5, prof.scale)
        base_x = float(prof.left)
        base_y = float(prof.top)
        cell_px = self.CELL_SIZE * scale
        n = prof.cols

        for c in range(max(0, start_col), min(n, end_col)):
            h = prof.heights[c]
            if h <= 0.05:
                continue

            if fraction >= 0.999:
                dm = h
                prof.heights[c] = 0.0
            else:
                # На краях и верхушках сугроба снег срывается чуть легче
                edge_dist = min(c, n - 1 - c)
                edge_boost = 1.35 if edge_dist < 4 else 1.0
                local_frac = min(1.0, fraction * edge_boost * random.uniform(0.55, 1.45))
                if h < 0.35 and fraction < 0.35:
                    continue
                dm = h * local_frac
                prof.heights[c] = max(0.0, h - dm)

            pending_mass += dm * 0.45
            if pending_mass >= 0.65:
                px = base_x + (c + random.uniform(0.1, 0.9)) * cell_px
                py = base_y - min(h, 6.0) * scale * 0.35 + random.uniform(0.0, 3.0 * scale)
                p_vx = vx_dip * random.uniform(0.15, 0.42) + random.uniform(-38.0, 38.0)
                p_vy = max(12.0, vy_dip * 0.22 + random.uniform(14.0, 68.0))
                self._spawn_shed_particle(px, py, p_vx, p_vy, pending_mass * 0.65, prof.hwnd)
                pending_mass = 0.0

        if pending_mass > 0.12:
            c_mid = max(0, min(n - 1, (start_col + end_col) // 2))
            px = base_x + (c_mid + 0.5) * cell_px
            py = base_y + random.uniform(0.0, 2.0 * scale)
            p_vx = vx_dip * random.uniform(0.15, 0.35) + random.uniform(-30.0, 30.0)
            p_vy = max(15.0, vy_dip * 0.2 + random.uniform(18.0, 60.0))
            self._spawn_shed_particle(px, py, p_vx, p_vy, pending_mass * 0.65, prof.hwnd)

        prof.has_snow = any(val > 0.02 for val in prof.heights)
        if not prof.has_snow:
            prof.heights = [0.0] * prof.cols
        prof._cache_valid = False

    def sync_windows(self, tracked_windows: List[TrackedWindow], dt: float):
        """Синхронизирует профили с текущими позициями окон и обрабатывает осыпание от движения/разворачивания."""
        if not self.is_active():
            if self.profiles:
                self.profiles.clear()
            return

        by_hwnd: Dict[int, TrackedWindow] = {w.hwnd: w for w in tracked_windows}

        # 1. Окна, которые закрылись, свернулись или исчезли -> сбрасываем оставшийся снег вниз
        for hwnd in list(self.profiles.keys()):
            win = by_hwnd.get(hwnd)
            if win is None or not win.is_target:
                prof = self.profiles.pop(hwnd)
                if prof.has_snow:
                    self._shed_cells_range(prof, 0, prof.cols, prof.smooth_vx * 0.3, 25.0, fraction=1.0)

        # 2. Обновляем и создаём профили для открытых неразвёрнутых окон
        for win in tracked_windows:
            if not win.is_target:
                continue

            scale = self._monitor_scale_at_point((win.left + win.right) // 2, win.top)
            new_cols = self._cols_for_width(win.width, scale)
            prof = self.profiles.get(win.hwnd)

            if prof is None:
                self.profiles[win.hwnd] = WindowSnowProfile(
                    hwnd=win.hwnd,
                    left=win.left,
                    top=win.top,
                    right=win.right,
                    bottom=win.bottom,
                    scale=scale,
                    cols=new_cols,
                    heights=[0.0] * new_cols,
                    occluders_above=list(win.occluders_above),
                )
                continue

            prev_left, prev_top, prev_right = prof.left, prof.top, prof.right
            prev_scale = prof.scale
            dx_dip = (win.left - prev_left) / max(0.5, scale)
            dy_dip = (win.top - prev_top) / max(0.5, scale)

            # Определяем скорость перемещения окна (DIP/сек) с лёгким сглаживанием
            safe_dt = max(0.004, dt)
            inst_vx = dx_dip / safe_dt
            inst_vy = dy_dip / safe_dt
            blend = min(1.0, dt * 18.0)
            prof.smooth_vx += (inst_vx - prof.smooth_vx) * blend
            prof.smooth_vy += (inst_vy - prof.smooth_vy) * blend

            # Обрабатываем изменение ширины/масштаба (ресайз окна или перенос на монитор с другим DPI)
            if new_cols != prof.cols or abs(scale - prev_scale) > 0.05:
                if abs(scale - prev_scale) > 0.05 and prof.has_snow:
                    # Перенос окна на монитор с другим DPI — ресемплируем сугроб
                    new_h = [0.0] * new_cols
                    for c in range(new_cols):
                        u = (c + 0.5) / new_cols
                        old_c = max(0, min(prof.cols - 1, int(u * prof.cols)))
                        new_h[c] = prof.heights[old_c]
                    prof.heights = new_h
                elif new_cols < prof.cols and prof.has_snow:
                    # Окно сузили — обрезанная часть осыпается
                    self._shed_cells_range(prof, new_cols, prof.cols, prof.smooth_vx, prof.smooth_vy, fraction=1.0)
                    prof.heights = prof.heights[:new_cols]
                elif new_cols > prof.cols:
                    prof.heights = prof.heights + [0.0] * (new_cols - prof.cols)
                else:
                    prof.heights = [0.0] * new_cols
                prof.cols = new_cols
                prof.scale = scale
                prof._cache_valid = False

            prof.left = win.left
            prof.top = win.top
            prof.right = win.right
            prof.bottom = win.bottom
            prof.occluders_above = list(win.occluders_above)

            # Физика осыпания при перемещении:
            # - медленное движение (< 45 DIP/с): снег почти не осыпается и движется вместе с окном
            # - быстрое движение: чем быстрее, тем сильнее срывается снег
            if prof.has_snow and (abs(dx_dip) > 0.1 or abs(dy_dip) > 0.1):
                down_boost = max(0.0, prof.smooth_vy) * 1.35 + max(0.0, -prof.smooth_vy) * 0.65
                eff_speed = math.hypot(prof.smooth_vx, down_boost)
                if eff_speed > 42.0:
                    excess = (eff_speed - 42.0) / 420.0
                    shed_frac = min(0.88, (excess ** 1.35) * dt * 2.4)
                    if shed_frac > 0.002:
                        self._shed_cells_range(prof, 0, prof.cols, prof.smooth_vx, prof.smooth_vy, fraction=shed_frac)

            # Если правая граница резко ушла при перетаскивании влево/вправо, сохраняем сглаживание
            _ = prev_right

    @staticmethod
    def _is_occluded_at(prof: WindowSnowProfile, px: float) -> bool:
        y = prof.top
        for ol, ot, oright, ob in prof.occluders_above:
            if ol <= px <= oright and ot <= y <= ob:
                return True
        return False

    def _add_snow_at_physical_x(self, prof: WindowSnowProfile, px: float, amount: float):
        limit = self._window_cap_limit()
        if limit <= 0:
            return
        scale = max(0.5, prof.scale)
        lx = (px - prof.left) / scale
        center_col = int(math.floor(lx / self.CELL_SIZE))
        if center_col < -2 or center_col >= prof.cols + 2:
            return

        kernel = (0.06, 0.14, 0.24, 0.32, 0.24, 0.14, 0.06)
        gain = amount * self.build_speed * 11.5
        for offset, weight in enumerate(kernel, start=-3):
            col = center_col + offset
            if 0 <= col < prof.cols:
                prof.heights[col] = min(limit, prof.heights[col] + gain * weight)

        prof.has_snow = True
        prof._cache_valid = False

    def _height_at_physical_x(self, prof: WindowSnowProfile, px: float) -> float:
        if not prof.has_snow:
            return 0.0
        lx = (px - prof.left) / max(0.5, prof.scale)
        col_f = lx / self.CELL_SIZE
        if col_f < 0.0 or col_f >= prof.cols:
            return 0.0
        c0 = int(col_f)
        c1 = min(c0 + 1, prof.cols - 1)
        frac = col_f - c0
        return prof.heights[c0] * (1.0 - frac) + prof.heights[c1] * frac

    def try_catch_falling_flake(
        self,
        px: float,
        prev_py: float,
        new_py: float,
        flake_size_dip: float,
        mass: float,
        ignore_hwnd: int = 0,
        catch_prob: float = 0.65,
    ) -> bool:
        """Проверяет, попадает ли падающая снежинка на верхнюю границу видимого неразвёрнутого окна."""
        if not self.is_active() or not self.profiles:
            return False

        for prof in self.profiles.values():
            if prof.hwnd == ignore_hwnd:
                continue
            if not (prof.left <= px < prof.right):
                continue
            if self._is_occluded_at(prof, px):
                continue

            scale = max(0.5, prof.scale)
            h_px = self._height_at_physical_x(prof, px) * scale
            surface_py = float(prof.top) - h_px
            size_px = flake_size_dip * scale

            prev_bottom = prev_py + size_px
            new_bottom = new_py + size_px
            if prev_bottom <= surface_py + 3.0 * scale and new_bottom >= surface_py:
                if catch_prob >= 1.0 or random.random() < catch_prob:
                    self._add_snow_at_physical_x(prof, px, mass)
                    return True

        return False

    def step(
        self,
        dt: float,
        desktop_collision_cb: Optional[Callable[[float, float, float, float], bool]] = None,
        v_bottom_px: float = 4000.0,
        wind_coord_cb: Optional[Callable[[float, float], Tuple[float, float, float]]] = None,
    ):
        """Обновляет диффузию/таяние на окнах и физику падения осыпавшихся частиц."""
        if dt <= 0:
            return

        if not self.is_active():
            if self.profiles or self.shed_particles:
                self.clear()
            return

        # 1. Диффузия и таяние снега на окнах
        for prof in self.profiles.values():
            if not prof.has_snow:
                continue
            changed = False

            if self.diffusion > 0:
                alpha = min(0.45, self.diffusion * dt * 24.0)
                if alpha > 0:
                    new_heights = prof.heights[:]
                    for i in range(prof.cols - 1):
                        diff = prof.heights[i] - prof.heights[i + 1]
                        if abs(diff) > 0.01:
                            flux = diff * alpha * 0.5
                            new_heights[i] -= flux
                            new_heights[i + 1] += flux
                            changed = True
                    prof.heights = new_heights

            if self.melt_speed > 0:
                melt_linear = self.melt_speed * 0.55 * dt
                any_left = False
                for i in range(prof.cols):
                    h = prof.heights[i]
                    if h > 0.0:
                        nh = h - melt_linear - h * (self.melt_speed * 0.04 * dt)
                        if nh > 0.02:
                            prof.heights[i] = nh
                            any_left = True
                        else:
                            prof.heights[i] = 0.0
                        changed = True
                prof.has_snow = any_left

            if changed:
                prof._cache_valid = False

        # 2. Снежная пыль (позёмка) с шапок открытых окон при сильном ветре
        def _wind_at_phys(px: float, py: float):
            if wind_coord_cb is not None:
                wx_c, wy_c, s = wind_coord_cb(px, py)
            else:
                s = self._monitor_scale_at_point(int(px), int(py))
                wx_c, wy_c = px / max(0.5, s), py / max(0.5, s)
            if self.wind is not None:
                wx, wy = self.wind.get_wind_at(wx_c, wy_c)
            else:
                wx, wy = 0.0, 0.0
            return (wx, wy, s)

        def _sample_window_dust():
            if self.wind is None:
                return None
            active = [p for p in self.profiles.values() if p.has_snow and p.cols > 0]
            if not active:
                return None
            prof = random.choice(active)
            s = max(0.5, prof.scale)
            for _ in range(4):
                c = random.randrange(prof.cols)
                h = prof.heights[c]
                if h >= 1.2:
                    px = prof.left + (c + random.uniform(0.1, 0.9)) * self.CELL_SIZE * s
                    if self._is_occluded_at(prof, px):
                        continue
                    py = prof.top - h * s * random.uniform(0.5, 0.95)
                    wx, wy, mon_s = _wind_at_phys(px, py)
                    return (px, py, wx, wy, mon_s)
            return None

        self.dust_emitter.update(
            dt,
            enabled=self.is_active() and self.snow_dust_enabled,
            sample_provider=_sample_window_dust,
            wind_provider=_wind_at_phys,
        )

        # 3. Обновление осыпавшихся частиц
        if not self.shed_particles:
            return

        gravity = 195.0  # DIP/s^2
        to_remove = []
        for idx, p in enumerate(self.shed_particles):
            p.age += dt
            if wind_coord_cb is not None:
                wx_coord, wy_coord, scale = wind_coord_cb(p.px, p.py)
            else:
                scale = self._monitor_scale_at_point(int(p.px), int(p.py))
                wx_coord = p.px / max(0.5, scale)
                wy_coord = p.py / max(0.5, scale)

            p.sway_phase += p.sway_freq * dt
            sway_vx = p.sway_amp * math.sin(p.sway_phase)

            if self.wind is not None:
                wx, wy = self.wind.get_wind_at(wx_coord, wy_coord)
                target_vx = wx * p.wind_sensitivity * 60.0
                wind_vy_delta = wy * p.wind_sensitivity * 12.0
                air_coupling = max(1.4, 3.6 - p.size * 0.45)
                p.vx += (target_vx - p.vx) * min(1.0, air_coupling * dt)
            else:
                wind_vy_delta = 0.0
                p.vx *= max(0.0, 1.0 - 2.4 * dt)

            terminal_vy = max(30.0, 115.0 + p.size * 22.0 + wind_vy_delta)
            p.vy = min(terminal_vy, p.vy + gravity * dt)

            prev_py = p.py
            p.px += (p.vx + sway_vx) * scale * dt
            p.py += p.vy * scale * dt
            p.rotation = (p.rotation + p.rot_speed * dt) % 360.0

            ignore = p.source_hwnd if p.age < 0.20 else 0
            if self.try_catch_falling_flake(
                p.px, prev_py, p.py, p.size, p.mass, ignore_hwnd=ignore, catch_prob=0.85
            ):
                to_remove.append(idx)
                continue

            if desktop_collision_cb is not None:
                if desktop_collision_cb(p.px, prev_py, p.py + p.size * scale, p.mass):
                    to_remove.append(idx)
                    continue

            if p.py > v_bottom_px + 60.0 or p.age > 12.0:
                to_remove.append(idx)

        for idx in reversed(to_remove):
            self.shed_particles.pop(idx)

    def _rebuild_profile_paths(self, prof: WindowSnowProfile):
        prof._cached_paths.clear()
        if not prof.has_snow:
            prof._cache_valid = True
            return

        threshold = 0.25
        i = 0
        n = prof.cols
        max_logical_w = prof.cols * self.CELL_SIZE

        while i < n:
            if prof.heights[i] <= threshold:
                i += 1
                continue

            start = i
            while i < n and prof.heights[i] > threshold:
                i += 1
            end = i - 1

            pts: List[QPointF] = []
            left_x = max(0, start - 1) * self.CELL_SIZE
            pts.append(QPointF(left_x, 0.0))

            for c in range(start, end + 1):
                cx = (c + 0.5) * self.CELL_SIZE
                cy = -prof.heights[c]
                pts.append(QPointF(cx, cy))

            right_x = min(max_logical_w, min(n, end + 2) * self.CELL_SIZE)
            pts.append(QPointF(right_x, 0.0))

            path = QPainterPath()
            path.moveTo(pts[0])
            if len(pts) == 2:
                path.lineTo(pts[1])
            else:
                for k in range(1, len(pts) - 1):
                    mid_x = (pts[k].x() + pts[k + 1].x()) * 0.5
                    mid_y = (pts[k].y() + pts[k + 1].y()) * 0.5
                    path.quadTo(pts[k], QPointF(mid_x, mid_y))
                path.lineTo(pts[-1])
            path.closeSubpath()
            prof._cached_paths.append(path)

        prof._cache_valid = True

    def has_visible_content_on_monitor(self, rc_left: int, rc_top: int, rc_right: int, rc_bottom: int) -> bool:
        if not self.is_active():
            return False
        for prof in self.profiles.values():
            if prof.has_snow and prof.right > rc_left and prof.left < rc_right and prof.bottom > rc_top and prof.top < rc_bottom + 20:
                return True
        for p in self.shed_particles:
            if rc_left - 20 <= p.px <= rc_right + 20 and rc_top - 20 <= p.py <= rc_bottom + 20:
                return True
        for d in self.dust_emitter.particles:
            if rc_left - 20 <= d.x <= rc_right + 20 and rc_top - 20 <= d.y <= rc_bottom + 20:
                return True
        return False

    def render_on_monitor(
        self,
        painter: QPainter,
        rc_left: int,
        rc_top: int,
        rc_right: int,
        rc_bottom: int,
        scale: float,
        mon_w: int,
        mon_h: int,
    ):
        """Отрисовывает сугробы окон и осыпающиеся частицы в локальных логических координатах монитора."""
        if not self.is_active():
            return

        safe_scale = max(0.5, scale)
        cap_limit = self._window_cap_limit()

        grad = QLinearGradient(0.0, -max(1.0, cap_limit), 0.0, 0.0)
        grad.setColorAt(0.0, QColor(255, 255, 255, 242))
        grad.setColorAt(0.65, QColor(240, 248, 255, 228))
        grad.setColorAt(1.0, QColor(215, 232, 250, 200))
        snow_brush = QBrush(grad)

        # 1. Снежные шапки на видимых участках верхних границ окон
        for prof in self.profiles.values():
            if not prof.has_snow:
                continue
            if prof.right <= rc_left or prof.left >= rc_right or prof.top < rc_top - 20 or prof.top > rc_bottom + 20:
                continue

            if not prof._cache_valid:
                self._rebuild_profile_paths(prof)
            if not prof._cached_paths:
                continue

            wx = (prof.left - rc_left) / safe_scale
            wy = (prof.top - rc_top) / safe_scale
            # Если окно вплотную к верхнему краю монитора (top <= 2), показываем аккуратную кромку внутри y=0..4
            base_y = max(wy + 1.0, 3.5) if wy < 2.5 else wy + 1.0

            painter.save()

            if prof.occluders_above:
                clip = QRegion(0, 0, mon_w, mon_h)
                for ol, ot, oright, ob in prof.occluders_above:
                    if oright <= rc_left or ol >= rc_right or ob <= rc_top or ot >= rc_bottom:
                        continue
                    ox = int(math.floor((ol - rc_left) / safe_scale))
                    oy = int(math.floor((ot - rc_top) / safe_scale))
                    orx = int(math.ceil((oright - rc_left) / safe_scale))
                    oby = int(math.ceil((ob - rc_top) / safe_scale))
                    if orx > ox and oby > oy:
                        clip = clip.subtracted(QRegion(ox, oy, orx - ox, oby - oy))
                painter.setClipRegion(clip)

            painter.translate(wx, base_y)
            if abs(prof.scale - safe_scale) > 1e-2:
                painter.scale(prof.scale / safe_scale, 1.0)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(snow_brush)
            for path in prof._cached_paths:
                painter.drawPath(path)

            painter.restore()

        # 2. Снежная пыль с окон
        if self.dust_emitter.particles:
            def _to_local_dust(px: float, py: float):
                if not (rc_left - 24 <= px <= rc_right + 24 and rc_top - 24 <= py <= rc_bottom + 24):
                    return None
                return ((px - rc_left) / safe_scale, (py - rc_top) / safe_scale)

            self.dust_emitter.render(painter, to_local_cb=_to_local_dust)

        # 3. Осыпающиеся частицы
        if self.shed_particles:
            painter.save()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pen = QPen(QColor(255, 255, 255, 220))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

            for p in self.shed_particles:
                if not (rc_left - 24 <= p.px <= rc_right + 24 and rc_top - 24 <= p.py <= rc_bottom + 24):
                    continue
                lx = (p.px - rc_left) / safe_scale
                ly = (p.py - rc_top) / safe_scale
                path = FlakeShapeGenerator.get_path(p.flake_type)

                painter.save()
                painter.translate(lx, ly)
                painter.rotate(p.rotation)
                s = (p.size * 2.0) / FlakeShapeGenerator.BASE_SIZE
                painter.scale(s, s)
                alpha = max(15, min(255, int(p.alpha * 255)))
                pen.setColor(QColor(255, 255, 255, alpha))
                pen.setWidthF(max(2.0, 1.1 / max(s, 0.1)))
                painter.setPen(pen)
                painter.drawPath(path)
                painter.restore()

            painter.restore()
