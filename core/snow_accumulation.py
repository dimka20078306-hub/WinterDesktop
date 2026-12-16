"""
Система накопления снега (1D профиль сугробов на верхнем крае панели задач / нижней границе экрана).
Работает в логических (DPI-независимых) координатах монитора:
- Накопление небольших сугробов на верхнем крае панели задач
- Массосохраняющая диффузия (плавное растекание в соседние ячейки)
- Плавное таяние со временем
- Сглаженный рендеринг через QPainterPath (квадратичные кривые Безье)
- Пропорциональное сохранение сугробов при изменении масштаба/размера экрана
"""

import math
import random
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Tuple
from PySide6.QtCore import QRect, QPointF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QColor, QBrush, QLinearGradient

from core.config import ConfigManager


@dataclass
class SurfaceAccumulation:
    """Данные накопления для одной поверхности (таскбара или ярлыка)."""
    left: float = 0.0
    width: float = 0.0
    y: float = 0.0
    heights: List[float] = field(default_factory=list)
    cols: int = 0
    is_icon: bool = False
    max_height_limit: Optional[float] = None
    has_snow: bool = False
    _cached_paths: List[QPainterPath] = field(default_factory=list)
    _cache_valid: bool = False


class SnowAccumulation:
    """Профиль высоты сугробов вдоль горизонтальных поверхностей (таскбары и ярлыки рабочего стола)."""

    BUCKET_SIZE = 64

    def __init__(
        self,
        screen_rect: QRect,
        config: ConfigManager,
        surface_rects: Optional[List[QRect]] = None,
        icon_rects: Optional[List[QRect]] = None,
    ):
        self.screen_rect = screen_rect
        self.config = config

        self.cell_size = 4
        self.max_height = float(config.get('accumulation.max_height', 24))
        self.build_speed = float(config.get('accumulation.build_speed', 0.5))
        self.melt_speed = float(config.get('accumulation.melt_speed', 0.15))
        self.diffusion = float(config.get('accumulation.diffusion', 0.12))
        self.enabled = bool(config.get('accumulation.enabled', True))
        self.icons_enabled = bool(config.get('accumulation.icons_enabled', True))

        self._ground_surfaces: List[SurfaceAccumulation] = []
        self._icon_surfaces: List[SurfaceAccumulation] = []
        self.surfaces: List[SurfaceAccumulation] = []
        self._icon_buckets: Dict[int, List[SurfaceAccumulation]] = {}

        # Инициализируем базовые поверхности (таскбар / низ экрана)
        if surface_rects:
            for rect in surface_rects:
                if not rect.isEmpty():
                    self._ground_surfaces.append(self._rect_to_surface(rect, is_icon=False))
        if not self._ground_surfaces:
            self._ground_surfaces.append(self._rect_to_surface(screen_rect, is_icon=False))

        if icon_rects:
            self.set_icon_rects(icon_rects)
        else:
            self._sync_surfaces_index()

    def _icon_max_height(self) -> float:
        return min(self.max_height, max(5.0, min(12.0, self.max_height * 0.45)))

    def _create_surface(
        self,
        left: float,
        width: float,
        y: float,
        is_icon: bool = False,
    ) -> SurfaceAccumulation:
        """Создает новую структуру поверхности с массивом высот."""
        cols = max(1, int((width + self.cell_size - 1) // self.cell_size))
        return SurfaceAccumulation(
            left=left,
            width=width,
            y=y,
            heights=[0.0] * cols,
            cols=cols,
            is_icon=is_icon,
            max_height_limit=self._icon_max_height() if is_icon else None,
        )

    def _rect_to_surface(self, rect: QRect, is_icon: bool = False) -> SurfaceAccumulation:
        return self._create_surface(
            left=float(rect.left()),
            width=float(max(1, rect.width())),
            y=float(rect.top() + 1),  # +1px чтобы сугроб плотно лежал на верхней кромке
            is_icon=is_icon,
        )

    def _sync_surfaces_index(self):
        self.surfaces = self._ground_surfaces + self._icon_surfaces
        buckets: Dict[int, List[SurfaceAccumulation]] = {}
        for surf in self._icon_surfaces:
            b0 = int(math.floor(surf.left / self.BUCKET_SIZE))
            b1 = int(math.floor((surf.left + surf.width) / self.BUCKET_SIZE))
            for b in range(b0, b1 + 1):
                buckets.setdefault(b, []).append(surf)
        self._icon_buckets = buckets

    def _find_surface_index(self, x: float) -> int:
        """Находит индекс базовой поверхности, содержащей координату X."""
        for i, surf in enumerate(self.surfaces):
            if not surf.is_icon and surf.left <= x < surf.left + surf.width:
                return i
        for i, surf in enumerate(self.surfaces):
            if surf.left <= x < surf.left + surf.width:
                return i
        return -1

    def _get_surface_at_x(self, x: float) -> Optional[SurfaceAccumulation]:
        """Возвращает базовую поверхность для заданной координаты X."""
        for surf in self._ground_surfaces:
            if surf.left <= x < surf.left + surf.width:
                return surf
        return None

    def update_config(self):
        self.max_height = float(self.config.get('accumulation.max_height', 24))
        self.build_speed = float(self.config.get('accumulation.build_speed', 0.5))
        self.melt_speed = float(self.config.get('accumulation.melt_speed', 0.15))
        self.diffusion = float(self.config.get('accumulation.diffusion', 0.12))
        self.enabled = bool(self.config.get('accumulation.enabled', True))
        self.icons_enabled = bool(self.config.get('accumulation.icons_enabled', True))

        icon_cap = self._icon_max_height()
        for surf in self.surfaces:
            if surf.is_icon:
                surf.max_height_limit = icon_cap
            limit = surf.max_height_limit if surf.max_height_limit is not None else self.max_height
            if limit > 0 and surf.has_snow:
                for i in range(surf.cols):
                    if surf.heights[i] > limit:
                        surf.heights[i] = limit
                surf._cache_valid = False

    def set_surface_rects(self, surface_rects: Optional[List[QRect]]):
        """Обновляет список базовых поверхностей накопления (таскбар / низ экрана)."""
        if surface_rects is None:
            surface_rects = []

        valid_rects = [r for r in surface_rects if not r.isEmpty()]

        if len(valid_rects) == len(self._ground_surfaces):
            same = True
            for rect, surf in zip(valid_rects, self._ground_surfaces):
                if abs(rect.left() - surf.left) > 0.5 or abs(rect.width() - surf.width) > 0.5 or abs(rect.top() + 1 - surf.y) > 0.5:
                    same = False
                    break
            if same:
                return

        old_surfaces = self._ground_surfaces
        self._ground_surfaces = []
        used_old = set()

        for rect in valid_rects:
            new_left = float(rect.left())
            new_width = float(max(1, rect.width()))
            new_y = float(rect.top() + 1)

            matched_surf = None
            if len(old_surfaces) == 1 and len(valid_rects) == 1 and 0 not in used_old:
                matched_surf = old_surfaces[0]
                used_old.add(0)
            else:
                best_score = float('inf')
                best_idx = -1
                for idx, old_surf in enumerate(old_surfaces):
                    if idx in used_old:
                        continue
                    score = abs(old_surf.left - new_left) + abs(old_surf.width - new_width)
                    if score < best_score:
                        best_score = score
                        best_idx = idx
                if best_idx >= 0:
                    matched_surf = old_surfaces[best_idx]
                    used_old.add(best_idx)

            new_surf = self._create_surface(new_left, new_width, new_y, is_icon=False)

            if matched_surf and matched_surf.cols > 0 and matched_surf.has_snow:
                if matched_surf.cols == new_surf.cols and abs(matched_surf.left - new_left) < 1.0:
                    new_surf.heights = matched_surf.heights[:]
                else:
                    for c in range(new_surf.cols):
                        u = (c + 0.5) / new_surf.cols
                        old_f = u * matched_surf.cols - 0.5
                        c0 = max(0, min(matched_surf.cols - 1, int(math.floor(old_f))))
                        c1 = max(0, min(matched_surf.cols - 1, c0 + 1))
                        frac = max(0.0, min(1.0, old_f - c0))
                        new_surf.heights[c] = (
                            matched_surf.heights[c0] * (1.0 - frac)
                            + matched_surf.heights[c1] * frac
                        )
                new_surf.has_snow = any(h > 0.0 for h in new_surf.heights)

            self._ground_surfaces.append(new_surf)

        if not self._ground_surfaces:
            self._ground_surfaces.append(self._rect_to_surface(self.screen_rect, is_icon=False))

        self._sync_surfaces_index()

    def set_icon_rects(self, icon_rects: Optional[List[QRect]]):
        """Обновляет список поверхностей накопления на ярлыках рабочего стола."""
        if icon_rects is None:
            icon_rects = []

        valid_rects = [r for r in icon_rects if not r.isEmpty()]

        if len(valid_rects) == len(self._icon_surfaces):
            same = True
            for rect, surf in zip(valid_rects, self._icon_surfaces):
                if abs(rect.left() - surf.left) > 0.5 or abs(rect.width() - surf.width) > 0.5 or abs(rect.top() + 1 - surf.y) > 0.5:
                    same = False
                    break
            if same:
                return

        old_icons = self._icon_surfaces
        self._icon_surfaces = []
        used_old = set()

        for rect in valid_rects:
            new_left = float(rect.left())
            new_width = float(max(1, rect.width()))
            new_y = float(rect.top() + 1)

            matched_surf = None
            best_dist = 24.0
            best_idx = -1
            for idx, old_surf in enumerate(old_icons):
                if idx in used_old:
                    continue
                dist = abs(old_surf.left - new_left) + abs(old_surf.y - new_y)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx
            if best_idx >= 0:
                matched_surf = old_icons[best_idx]
                used_old.add(best_idx)

            new_surf = self._create_surface(new_left, new_width, new_y, is_icon=True)
            if matched_surf and matched_surf.has_snow and matched_surf.cols > 0:
                if matched_surf.cols == new_surf.cols:
                    new_surf.heights = matched_surf.heights[:]
                else:
                    for c in range(new_surf.cols):
                        u = (c + 0.5) / new_surf.cols
                        old_f = u * matched_surf.cols - 0.5
                        c0 = max(0, min(matched_surf.cols - 1, int(math.floor(old_f))))
                        c1 = max(0, min(matched_surf.cols - 1, c0 + 1))
                        frac = max(0.0, min(1.0, old_f - c0))
                        new_surf.heights[c] = (
                            matched_surf.heights[c0] * (1.0 - frac)
                            + matched_surf.heights[c1] * frac
                        )
                new_surf.has_snow = any(h > 0.0 for h in new_surf.heights)

            self._icon_surfaces.append(new_surf)

        self._sync_surfaces_index()

    def sample_dust_point(self) -> Optional[Tuple[float, float]]:
        """Выбирает случайную точку на гребне сугроба (таскбар или ярлык) для эмиссии снежной пыли."""
        if not self.enabled:
            return None
        candidates = [
            s for s in self.surfaces
            if s.has_snow and s.cols > 0 and not (s.is_icon and not self.icons_enabled)
        ]
        if not candidates:
            return None

        # Предпочитаем поверхности с более высоким снегом (таскбар или пышные шапки)
        surf = random.choice(candidates)
        for _ in range(4):
            c = random.randrange(surf.cols)
            h = surf.heights[c]
            if h >= 1.2:
                x = surf.left + (c + random.uniform(0.1, 0.9)) * self.cell_size
                y = surf.y - h * random.uniform(0.55, 0.95)
                return (x, y)
        return None

    def clear_icons(self):
        for surf in self._icon_surfaces:
            if surf.has_snow:
                surf.heights = [0.0] * surf.cols
                surf.has_snow = False
                surf._cached_paths.clear()
                surf._cache_valid = True

    def on_screen_resize(
        self,
        new_rect: QRect,
        surface_rects: Optional[List[QRect]] = None,
        icon_rects: Optional[List[QRect]] = None,
    ):
        self.screen_rect = new_rect
        self.set_surface_rects(surface_rects)
        if icon_rects is not None:
            self.set_icon_rects(icon_rects)

    def get_surface_y_at(self, x: float) -> float:
        """Возвращает Y координату поверхности в точке X."""
        surf = self._get_surface_at_x(x)
        if surf:
            return surf.y
        # Fallback: низ экрана
        return float(self.screen_rect.bottom() + 1)

    def _add_snow_to_surface(self, surf: SurfaceAccumulation, x: float, amount: float):
        if not self.enabled or self.max_height <= 0:
            return
        limit = surf.max_height_limit if surf.max_height_limit is not None else self.max_height
        if limit <= 0:
            return

        center_col = int(math.floor((x - surf.left) / self.cell_size))
        if center_col < -2 or center_col >= surf.cols + 2:
            return

        if surf.is_icon:
            kernel = (0.08, 0.20, 0.44, 0.20, 0.08)
            start_offset = -2
            gain = amount * self.build_speed * 11.0
        else:
            kernel = (0.05, 0.11, 0.19, 0.30, 0.19, 0.11, 0.05)
            start_offset = -3
            gain = amount * self.build_speed * 14.0

        for offset, weight in enumerate(kernel, start=start_offset):
            col = center_col + offset
            if 0 <= col < surf.cols:
                surf.heights[col] = min(limit, surf.heights[col] + gain * weight)

        surf.has_snow = True
        surf._cache_valid = False

    def add_snow(self, x: float, y: float = 0.0, amount: float = 1.0):
        """Добавляет снег в окрестности координаты X (с плавным распределением по соседним колонкам)."""
        if not self.enabled or self.max_height <= 0:
            return

        surf = self._get_surface_at_x(x)
        if not surf:
            return
        self._add_snow_to_surface(surf, x, amount)

    @staticmethod
    def _height_in_surface(surf: SurfaceAccumulation, x: float) -> float:
        if not surf.has_snow:
            return 0.0
        col_f = (x - surf.left) / 4.0  # cell_size = 4
        if col_f < 0.0 or col_f >= surf.cols:
            return 0.0
        c0 = int(col_f)
        c1 = min(c0 + 1, surf.cols - 1)
        frac = col_f - c0
        return surf.heights[c0] * (1.0 - frac) + surf.heights[c1] * frac

    def check_collision_and_add(self, x: float, prev_bottom: float, new_bottom: float, mass: float) -> bool:
        """Проверяет столкновение снежинки с шапками ярлыков (по отрезку падения) и базовой поверхностью."""
        if self.enabled and self.icons_enabled and self._icon_buckets:
            bucket = self._icon_buckets.get(int(math.floor(x / self.BUCKET_SIZE)))
            if bucket:
                for surf in bucket:
                    if surf.left <= x < surf.left + surf.width:
                        h = self._height_in_surface(surf, x)
                        ground_y = surf.y - h
                        if prev_bottom <= ground_y + 2.5 and new_bottom >= ground_y:
                            # Часть снежинок пролетает мимо верхнего ярлыка, чтобы нижние ярлыки и таскбар тоже получали снег
                            if random.random() < 0.68:
                                self._add_snow_to_surface(surf, x, mass)
                                return True

        for surf in self._ground_surfaces:
            if surf.left <= x < surf.left + surf.width:
                h = self._height_in_surface(surf, x) if self.enabled else 0.0
                ground_y = surf.y - h
                if new_bottom >= ground_y:
                    if self.enabled and self.max_height > 0:
                        self._add_snow_to_surface(surf, x, mass)
                    return True

        return new_bottom >= float(self.screen_rect.bottom() + 1)

    def step(self, dt: float):
        if dt <= 0:
            return

        if not self.enabled:
            for surf in self.surfaces:
                if surf.has_snow:
                    surf.heights = [0.0] * surf.cols
                    surf.has_snow = False
                    surf._cache_valid = False
            return

        for surf in self.surfaces:
            if surf.is_icon and (not self.icons_enabled or not surf.has_snow):
                if not self.icons_enabled and surf.has_snow:
                    surf.heights = [0.0] * surf.cols
                    surf.has_snow = False
                    surf._cached_paths.clear()
                    surf._cache_valid = True
                continue
            if not surf.has_snow:
                continue

            surf_changed = False

            # 1. Диффузия с сохранением массы (включая растекание в пустые ячейки)
            if self.diffusion > 0:
                alpha = min(0.45, self.diffusion * dt * 24.0)
                if alpha > 0:
                    new_heights = surf.heights[:]
                    for i in range(surf.cols - 1):
                        diff = surf.heights[i] - surf.heights[i + 1]
                        if abs(diff) > 0.01:
                            flux = diff * alpha * 0.5
                            new_heights[i] -= flux
                            new_heights[i + 1] += flux
                            surf_changed = True
                    surf.heights = new_heights

            # 2. Таяние со временем
            if self.melt_speed > 0:
                melt_linear = self.melt_speed * 0.6 * dt
                any_left = False
                for i in range(surf.cols):
                    h = surf.heights[i]
                    if h > 0.0:
                        nh = h - melt_linear - h * (self.melt_speed * 0.04 * dt)
                        if nh > 0.02:
                            surf.heights[i] = nh
                            any_left = True
                        else:
                            surf.heights[i] = 0.0
                        surf_changed = True
                surf.has_snow = any_left

            if surf_changed:
                surf._cache_valid = False

    def get_height_at(self, x: float, y: float = 0.0) -> float:
        """Возвращает интерполированную высоту снега в точке X."""
        if not self.enabled:
            return 0.0

        surf = self._get_surface_at_x(x)
        if not surf:
            return 0.0

        col_f = (x - surf.left) / self.cell_size
        if col_f < 0.0 or col_f >= surf.cols:
            return 0.0
        c0 = int(col_f)
        c1 = min(c0 + 1, surf.cols - 1)
        frac = col_f - c0
        return surf.heights[c0] * (1.0 - frac) + surf.heights[c1] * frac

    def _rebuild_paths(self):
        threshold = 0.25
        for surf in self.surfaces:
            if surf._cache_valid:
                continue
            surf._cached_paths.clear()
            if not surf.has_snow:
                surf._cache_valid = True
                continue

            i = 0
            n = surf.cols
            base_y = surf.y

            while i < n:
                if surf.heights[i] <= threshold:
                    i += 1
                    continue

                start = i
                while i < n and surf.heights[i] > threshold:
                    i += 1
                end = i - 1

                # Собираем точки гребня сугроба с плавным выходом к 0 на краях
                pts: List[QPointF] = []
                left_x = surf.left + max(0, start - 1) * self.cell_size
                pts.append(QPointF(left_x, base_y))

                for c in range(start, end + 1):
                    cx = surf.left + (c + 0.5) * self.cell_size
                    cy = base_y - surf.heights[c]
                    pts.append(QPointF(cx, cy))

                right_x = min(surf.left + surf.width, surf.left + min(n, end + 2) * self.cell_size)
                pts.append(QPointF(right_x, base_y))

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
                surf._cached_paths.append(path)

            surf._cache_valid = True

    def render(self, painter: QPainter):
        if not self.enabled:
            return

        for surf in self.surfaces:
            if surf.is_icon and not self.icons_enabled:
                continue
            if not surf._cache_valid:
                self._rebuild_paths()
                break

        any_paths = any(
            surf._cached_paths
            for surf in self.surfaces
            if not (surf.is_icon and not self.icons_enabled)
        )
        if not any_paths:
            return

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        brushes_cache: Dict[tuple, QBrush] = {}
        for surf in self.surfaces:
            if (surf.is_icon and not self.icons_enabled) or not surf._cached_paths:
                continue

            limit = surf.max_height_limit if surf.max_height_limit is not None else self.max_height
            key = (round(surf.y, 1), round(limit, 1))
            brush = brushes_cache.get(key)
            if brush is None:
                top_y = surf.y - max(1.0, limit)
                grad = QLinearGradient(0.0, top_y, 0.0, surf.y)
                grad.setColorAt(0.0, QColor(255, 255, 255, 240))
                grad.setColorAt(0.65, QColor(240, 248, 255, 225))
                grad.setColorAt(1.0, QColor(215, 232, 250, 195))
                brush = QBrush(grad)
                brushes_cache[key] = brush

            painter.setBrush(brush)
            for path in surf._cached_paths:
                painter.drawPath(path)

        painter.restore()

    def clear(self):
        for surf in self.surfaces:
            surf.heights = [0.0] * surf.cols
            surf.has_snow = False
            surf._cached_paths.clear()
            surf._cache_valid = True

    def get_total_snow_volume(self) -> float:
        return sum(sum(surf.heights) for surf in self.surfaces)

    def get_stats(self) -> dict:
        total = self.get_total_snow_volume()
        total_cells = sum(surf.cols for surf in self.surfaces)
        return {
            'enabled': self.enabled,
            'surfaces': len(self.surfaces),
            'cells': total_cells,
            'max_height': self.max_height,
            'total_volume': total,
            'avg_height': total / max(1, total_cells),
        }
