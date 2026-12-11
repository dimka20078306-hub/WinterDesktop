"""
Система накопления снега (1D профиль сугробов на верхнем крае панели задач / нижней границе экрана).
- Накопление небольших сугробов на верхнем крае панели задач
- Массосохраняющая диффузия (плавное растекание в соседние ячейки)
- Плавное таяние со временем
- Сглаженный рендеринг через QPainterPath (квадратичные кривые Безье)
"""

import math
from typing import List, Optional
from PySide6.QtCore import QRect, QPointF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QColor, QBrush, QLinearGradient

from core.config import ConfigManager


class SnowAccumulation:
    """Профиль высоты сугробов вдоль горизонтальной поверхности (панель задач / низ экрана)."""

    def __init__(self, screen_rect: QRect, config: ConfigManager, surface_rect: Optional[QRect] = None):
        self.screen_rect = screen_rect
        self.config = config

        self.cell_size = 4
        self.surface_left = screen_rect.left()
        self.surface_width = max(1, screen_rect.width())
        self.surface_y = float(screen_rect.bottom() + 1)

        if surface_rect is not None and not surface_rect.isEmpty():
            self.surface_left = surface_rect.left()
            self.surface_width = max(1, surface_rect.width())
            # +1px чтобы сугроб плотно лежал на верхней кромке панели задач без зазора
            self.surface_y = float(surface_rect.top() + 1)

        self.cols = max(1, (self.surface_width + self.cell_size - 1) // self.cell_size)
        self.heights: List[float] = [0.0] * self.cols

        self.max_height = float(config.get('accumulation.max_height', 24))
        self.build_speed = float(config.get('accumulation.build_speed', 0.5))
        self.melt_speed = float(config.get('accumulation.melt_speed', 0.15))
        self.diffusion = float(config.get('accumulation.diffusion', 0.12))
        self.enabled = bool(config.get('accumulation.enabled', True))

        self._cached_paths: List[QPainterPath] = []
        self._cache_valid = False

    def update_config(self):
        self.max_height = float(self.config.get('accumulation.max_height', 24))
        self.build_speed = float(self.config.get('accumulation.build_speed', 0.5))
        self.melt_speed = float(self.config.get('accumulation.melt_speed', 0.15))
        self.diffusion = float(self.config.get('accumulation.diffusion', 0.12))
        self.enabled = bool(self.config.get('accumulation.enabled', True))
        if self.max_height > 0:
            for i in range(self.cols):
                if self.heights[i] > self.max_height:
                    self.heights[i] = self.max_height
        self._cache_valid = False

    def set_surface_rect(self, surface_rect: Optional[QRect]):
        """Обновляет поверхность накопления (например, при перемещении или скрытии панели задач)."""
        if surface_rect is not None and not surface_rect.isEmpty():
            new_left = surface_rect.left()
            new_width = max(1, surface_rect.width())
            new_y = float(surface_rect.top() + 1)
        else:
            new_left = self.screen_rect.left()
            new_width = max(1, self.screen_rect.width())
            new_y = float(self.screen_rect.bottom() + 1)

        if new_left == self.surface_left and new_width == self.surface_width and abs(new_y - self.surface_y) < 0.5:
            return

        old_cols = self.cols
        old_left = self.surface_left
        old_heights = self.heights

        self.surface_left = new_left
        self.surface_width = new_width
        self.surface_y = new_y
        self.cols = max(1, (self.surface_width + self.cell_size - 1) // self.cell_size)

        # Переносим накопленный снег при сдвиге/изменении ширины
        new_heights = [0.0] * self.cols
        for c in range(self.cols):
            world_x = self.surface_left + c * self.cell_size
            old_c = int((world_x - old_left) // self.cell_size)
            if 0 <= old_c < old_cols:
                new_heights[c] = old_heights[old_c]

        self.heights = new_heights
        self._cache_valid = False

    def on_screen_resize(self, new_rect: QRect, surface_rect: Optional[QRect] = None):
        self.screen_rect = new_rect
        self.set_surface_rect(surface_rect)

    def get_surface_y(self) -> float:
        return self.surface_y

    def add_snow(self, x: float, y: float = 0.0, amount: float = 1.0):
        """Добавляет снег в окрестности координаты X (с плавным распределением по соседним колонкам)."""
        if not self.enabled or self.max_height <= 0:
            return
        center_col = int(math.floor((x - self.surface_left) / self.cell_size))
        if center_col < -2 or center_col >= self.cols + 2:
            return

        # Гауссово-подобное ядро на 7 колонок (~28px), чтобы сугробы росли плавными холмиками
        kernel = (0.05, 0.11, 0.19, 0.30, 0.19, 0.11, 0.05)
        gain = amount * self.build_speed * 14.0
        for offset, weight in enumerate(kernel, start=-3):
            col = center_col + offset
            if 0 <= col < self.cols:
                self.heights[col] = min(self.max_height, self.heights[col] + gain * weight)

        self._cache_valid = False

    def step(self, dt: float):
        if dt <= 0:
            return

        if not self.enabled:
            if any(h > 0.0 for h in self.heights):
                self.heights = [0.0] * self.cols
                self._cache_valid = False
            return

        changed = False

        # 1. Диффузия с сохранением массы (включая растекание в пустые ячейки)
        if self.diffusion > 0:
            # Коэффициент устойчивости для явной 1D схемы <= 0.45
            alpha = min(0.45, self.diffusion * dt * 24.0)
            if alpha > 0:
                new_heights = self.heights[:]
                for i in range(self.cols - 1):
                    diff = self.heights[i] - self.heights[i + 1]
                    if abs(diff) > 0.01:
                        flux = diff * alpha * 0.5
                        new_heights[i] -= flux
                        new_heights[i + 1] += flux
                        changed = True
                self.heights = new_heights

        # 2. Таяние со временем (сугробы постепенно исчезают)
        if self.melt_speed > 0:
            melt_linear = self.melt_speed * 0.6 * dt
            for i in range(self.cols):
                h = self.heights[i]
                if h > 0.0:
                    # Плавная линейно-пропорциональная убыль до полного исчезновения
                    nh = h - melt_linear - h * (self.melt_speed * 0.04 * dt)
                    self.heights[i] = nh if nh > 0.02 else 0.0
                    changed = True

        if changed:
            self._cache_valid = False

    def get_height_at(self, x: float, y: float = 0.0) -> float:
        """Возвращает интерполированную высоту снега в точке X."""
        if not self.enabled:
            return 0.0
        col_f = (x - self.surface_left) / self.cell_size
        if col_f < 0.0 or col_f >= self.cols:
            return 0.0
        c0 = int(col_f)
        c1 = min(c0 + 1, self.cols - 1)
        frac = col_f - c0
        return self.heights[c0] * (1.0 - frac) + self.heights[c1] * frac

    def _rebuild_paths(self):
        self._cached_paths.clear()
        threshold = 0.25
        i = 0
        n = self.cols
        base_y = self.surface_y

        while i < n:
            if self.heights[i] <= threshold:
                i += 1
                continue

            start = i
            while i < n and self.heights[i] > threshold:
                i += 1
            end = i - 1

            # Собираем точки гребня сугроба с плавным выходом к 0 на краях
            pts: List[QPointF] = []
            left_x = self.surface_left + max(0, start - 1) * self.cell_size
            pts.append(QPointF(left_x, base_y))

            for c in range(start, end + 1):
                cx = self.surface_left + (c + 0.5) * self.cell_size
                cy = base_y - self.heights[c]
                pts.append(QPointF(cx, cy))

            right_x = self.surface_left + min(n, end + 2) * self.cell_size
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
            self._cached_paths.append(path)

        self._cache_valid = True

    def render(self, painter: QPainter):
        if not self.enabled:
            return
        if not self._cache_valid:
            self._rebuild_paths()
        if not self._cached_paths:
            return

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        top_y = self.surface_y - max(1.0, self.max_height)
        grad = QLinearGradient(0.0, top_y, 0.0, self.surface_y)
        grad.setColorAt(0.0, QColor(255, 255, 255, 240))
        grad.setColorAt(0.65, QColor(240, 248, 255, 225))
        grad.setColorAt(1.0, QColor(215, 232, 250, 195))
        painter.setBrush(QBrush(grad))

        for path in self._cached_paths:
            painter.drawPath(path)

        painter.restore()

    def clear(self):
        self.heights = [0.0] * self.cols
        self._cached_paths.clear()
        self._cache_valid = True

    def get_total_snow_volume(self) -> float:
        return sum(self.heights)

    def get_stats(self) -> dict:
        total = self.get_total_snow_volume()
        return {
            'enabled': self.enabled,
            'cells': self.cols,
            'max_height': self.max_height,
            'total_volume': total,
            'avg_height': total / max(1, self.cols),
        }
