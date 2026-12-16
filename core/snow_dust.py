"""
Эффект снежной пыли (позёмки): при сильном ветре с гребней сугробов поднимаются
облачка мелких снежных частиц, несутся по ветру и постепенно растворяются в воздухе.
"""

import math
import random
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QPointF
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtCore import Qt


@dataclass
class SnowDustParticle:
    x: float
    y: float
    vx: float  # DIP / sec
    vy: float  # DIP / sec
    size: float
    base_alpha: float
    age: float = 0.0
    max_age: float = 1.2
    sway_phase: float = 0.0
    sway_freq: float = 5.0
    sway_amp: float = 10.0


class SnowDustEmitter:
    """Общий эмиттер и симулятор снежной пыли для сугробов (таскбар, ярлыки, окна)."""

    # Порог горизонтальной компоненты ветра (|wx|), ниже которого пыль почти не поднимается
    WIND_THRESHOLD = 2.0

    def __init__(self, max_particles: int = 110):
        self.max_particles = max(10, int(max_particles))
        self.particles: List[SnowDustParticle] = []
        self._spawn_accum = 0.0

    def clear(self):
        self.particles.clear()
        self._spawn_accum = 0.0

    def emit_puff(
        self,
        x: float,
        y: float,
        wx: float,
        wy: float,
        scale: float = 1.0,
        count: Optional[int] = None,
    ):
        """Создаёт облачко снежной пыли в точке (x, y) с учётом текущего ветра."""
        if abs(wx) <= self.WIND_THRESHOLD:
            return
        n = count if count is not None else random.randint(2, 5)
        excess = abs(wx) - self.WIND_THRESHOLD
        strength_factor = min(1.8, 0.55 + excess * 0.22)

        for _ in range(n):
            if len(self.particles) >= self.max_particles:
                self.particles.pop(0)
            px = x + random.uniform(-8.0, 8.0) * scale
            py = y + random.uniform(-3.0, 1.0) * scale
            vx = wx * random.uniform(34.0, 62.0) + random.uniform(-12.0, 12.0)
            vy = -random.uniform(14.0, 38.0) * strength_factor + wy * 6.0
            self.particles.append(
                SnowDustParticle(
                    x=px,
                    y=py,
                    vx=vx,
                    vy=vy,
                    size=random.uniform(0.75, 1.9),
                    base_alpha=random.uniform(0.28, 0.58),
                    max_age=random.uniform(0.75, 1.75),
                    sway_phase=random.uniform(0.0, 2.0 * math.pi),
                    sway_freq=random.uniform(4.0, 7.5),
                    sway_amp=random.uniform(6.0, 16.0),
                )
            )

    def update(
        self,
        dt: float,
        enabled: bool,
        sample_provider: Callable[[], Optional[Tuple[float, float, float, float, float]]],
        wind_provider: Callable[[float, float], Tuple[float, float, float]],
    ):
        """
        Обновляет генерацию облачков и движение/растворение пыли.
        sample_provider() -> (x, y, wx, wy, scale) или None
        wind_provider(x, y) -> (wx, wy, scale)
        """
        if dt <= 0:
            return

        if enabled and len(self.particles) < self.max_particles:
            sample = sample_provider()
            if sample is not None:
                sx, sy, wx, wy, scale = sample
                excess = max(0.0, abs(wx) - self.WIND_THRESHOLD)
                if excess > 0.0:
                    puff_rate = min(14.0, (excess ** 1.3) * 1.55)
                    self._spawn_accum += puff_rate * dt
                    while self._spawn_accum >= 1.0 and len(self.particles) < self.max_particles:
                        self._spawn_accum -= 1.0
                        self.emit_puff(sx, sy, wx, wy, scale=scale)
                        sample = sample_provider()
                        if sample is None:
                            break
                        sx, sy, wx, wy, scale = sample
                else:
                    self._spawn_accum = 0.0
        elif not enabled:
            self._spawn_accum = 0.0

        if not self.particles:
            return

        to_remove = []
        for idx, p in enumerate(self.particles):
            p.age += dt
            if p.age >= p.max_age:
                to_remove.append(idx)
                continue

            wx, wy, scale = wind_provider(p.x, p.y)
            p.sway_phase += p.sway_freq * dt
            sway_vx = p.sway_amp * math.sin(p.sway_phase)

            target_vx = wx * 50.0
            p.vx += (target_vx - p.vx) * min(1.0, 3.2 * dt)
            # Подъём вверх постепенно переходит в плавный горизонтальный снос и лёгкое оседание
            target_vy = wy * 8.0 + 6.0
            p.vy += (target_vy - p.vy) * min(1.0, 2.0 * dt)

            p.x += (p.vx + sway_vx) * scale * dt
            p.y += p.vy * scale * dt

        for idx in reversed(to_remove):
            self.particles.pop(idx)

    def render(
        self,
        painter: QPainter,
        to_local_cb: Optional[Callable[[float, float], Optional[Tuple[float, float]]]] = None,
    ):
        if not self.particles:
            return

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        for p in self.particles:
            if to_local_cb is not None:
                pos = to_local_cb(p.x, p.y)
                if pos is None:
                    continue
                lx, ly = pos
            else:
                lx, ly = p.x, p.y

            fade_in = min(1.0, p.age / 0.12)
            life_t = max(0.0, min(1.0, p.age / p.max_age))
            fade_out = (1.0 - life_t) ** 1.5
            alpha = max(0, min(255, int(255 * p.base_alpha * fade_in * fade_out)))
            if alpha <= 2:
                continue

            painter.setBrush(QBrush(QColor(245, 250, 255, alpha)))
            painter.drawEllipse(QPointF(lx, ly), p.size, p.size)

        painter.restore()
