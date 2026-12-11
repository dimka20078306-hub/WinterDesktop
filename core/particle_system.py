"""
Система частиц снегопада.
4 типа снежинок, WindField, кэширование QPainterPath, корректный рендеринг с QPen.
"""

import math
import random
from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional
from PySide6.QtGui import QPainterPath, QColor, QPen
from PySide6.QtCore import Qt

from core.config import ConfigManager
from core.snow_accumulation import SnowAccumulation
from windows.desktop_detector import DesktopDetector


class FlakeType:
    LIGHT = 0
    CLASSIC = 1
    HEAVY = 2
    NEEDLE = 3


@dataclass
class Snowflake:
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    base_vy: float = 1.0
    flake_type: int = FlakeType.CLASSIC
    size: float = 4.0
    base_alpha: float = 0.7
    rotation: float = 0.0
    rotation_speed: float = 0.0
    sway_phase: float = 0.0
    sway_speed: float = 0.02
    sway_amplitude: float = 1.0
    wind_sensitivity: float = 1.0
    age: float = 0.0
    max_age: float = 30.0


class FlakeShapeGenerator:
    """Генерирует и кэширует QPainterPath для 4 типов снежинок."""

    BASE_SIZE = 16.0
    _cache: Dict[int, QPainterPath] = {}

    @classmethod
    def get_path(cls, flake_type: int, size: float = 0.0) -> QPainterPath:
        if flake_type in cls._cache:
            return cls._cache[flake_type]
        path = cls._create_path(flake_type)
        cls._cache[flake_type] = path
        return path

    @classmethod
    def _create_path(cls, flake_type: int) -> QPainterPath:
        path = QPainterPath()
        half = cls.BASE_SIZE / 2.0

        if flake_type == FlakeType.LIGHT:
            for i in range(6):
                angle = math.pi / 3 * i
                ca, sa = math.cos(angle), math.sin(angle)
                path.moveTo(0.0, 0.0)
                path.lineTo(half * 0.9 * ca, half * 0.9 * sa)
                bx = half * 0.52 * ca
                by = half * 0.52 * sa
                for side in (-1, 1):
                    ba = angle + side * 0.45
                    path.moveTo(bx, by)
                    path.lineTo(half * 0.82 * math.cos(ba), half * 0.82 * math.sin(ba))

        elif flake_type == FlakeType.CLASSIC:
            for i in range(6):
                angle = math.pi / 3 * i
                ca, sa = math.cos(angle), math.sin(angle)
                path.moveTo(0.0, 0.0)
                path.lineTo(half * 0.95 * ca, half * 0.95 * sa)
                for level in range(3):
                    t = 0.32 + level * 0.22
                    branch_len = 0.24 * (1.0 - level * 0.22)
                    bx = half * t * ca
                    by = half * t * sa
                    for side in (-1, 1):
                        ba = angle + side * 0.55
                        path.moveTo(bx, by)
                        path.lineTo(
                            bx + half * branch_len * math.cos(ba),
                            by + half * branch_len * math.sin(ba),
                        )

        elif flake_type == FlakeType.HEAVY:
            for i in range(6):
                angle = math.pi / 3 * i
                ca, sa = math.cos(angle), math.sin(angle)
                path.moveTo(0.0, 0.0)
                path.lineTo(half * 0.95 * ca, half * 0.95 * sa)
                for t in (0.35, 0.62, 0.82):
                    bx = half * t * ca
                    by = half * t * sa
                    for side in (-1, 1):
                        ba = angle + side * 0.55
                        path.moveTo(bx, by)
                        path.lineTo(
                            bx + half * 0.24 * math.cos(ba),
                            by + half * 0.24 * math.sin(ba),
                        )
            for i in range(6):
                angle = math.pi / 3 * i + math.pi / 6
                path.moveTo(0.0, 0.0)
                path.lineTo(half * 0.65 * math.cos(angle), half * 0.65 * math.sin(angle))

        elif flake_type == FlakeType.NEEDLE:
            path.moveTo(0.0, -half * 0.95)
            path.lineTo(0.0, half * 0.95)
            for t in (-0.55, 0.0, 0.55):
                y = half * t
                path.moveTo(-half * 0.22, y)
                path.lineTo(half * 0.22, y)

        return path

    @classmethod
    def clear_cache(cls):
        cls._cache.clear()


class WindField:
    """Поле ветра с выбором направления, случайной сменой направления/скорости и порывами."""

    def __init__(self, width: int, height: int, config: ConfigManager):
        self.width = max(1, width)
        self.height = max(1, height)
        self.config = config

        self.direction_mode = str(config.get('snowfall.wind_direction', 'random'))
        if self.direction_mode == 'right':
            initial_dir = 1.0
        elif self.direction_mode == 'left':
            initial_dir = -1.0
        else:
            self.direction_mode = 'random'
            initial_dir = random.choice((-1.0, 1.0))

        self.direction = initial_dir
        self.target_direction = initial_dir
        self.speed_factor = 1.0
        self.target_speed_factor = random.uniform(0.6, 1.25) if self.direction_mode == 'random' else 1.0
        self.change_timer = random.uniform(8.0, 18.0)

        self.base_strength = float(config.get('snowfall.wind_strength', 0.3))

        self.gust_active = False
        self.gust_dir = initial_dir
        self.gust_strength = 0.0
        self.gust_timer = 0.0
        self.gust_duration = 0.0
        self.gust_cooldown = random.uniform(2.0, 6.0)

        self.gust_frequency = float(config.get('snowfall.gust_frequency', 0.02))
        self.gust_max_strength = float(config.get('snowfall.gust_strength', 1.5))
        self.gust_min_duration = 2.5
        self.gust_max_duration = 5.5

        self.time = 0.0

    def set_direction_mode(self, mode: str):
        mode = str(mode)
        if mode not in ('random', 'left', 'right'):
            mode = 'random'
        prev_mode = self.direction_mode
        self.direction_mode = mode
        if mode == 'right':
            self.target_direction = 1.0
            self.target_speed_factor = 1.0
        elif mode == 'left':
            self.target_direction = -1.0
            self.target_speed_factor = 1.0
        elif prev_mode != 'random':
            self.target_direction = random.choice((-1.0, 1.0))
            self.target_speed_factor = random.uniform(0.5, 1.35)
            self.change_timer = random.uniform(8.0, 18.0)

    def update(self, dt: float):
        self.time += dt

        if self.direction_mode == 'random':
            self.change_timer -= dt
            if self.change_timer <= 0.0:
                # Меняем направление и случайный множитель скорости ветра
                if random.random() < 0.75:
                    self.target_direction = -self.target_direction if self.target_direction != 0 else random.choice((-1.0, 1.0))
                else:
                    self.target_direction = random.choice((-1.0, 1.0))
                self.target_speed_factor = random.uniform(0.35, 1.45)
                self.change_timer = random.uniform(8.0, 20.0)
        elif self.direction_mode == 'right':
            self.target_direction = 1.0
            self.target_speed_factor = 1.0
        else:
            self.target_direction = -1.0
            self.target_speed_factor = 1.0

        # Плавный переход направления и скорости (без резких скачков)
        lerp_rate = min(1.0, dt * 1.2)
        self.direction += (self.target_direction - self.direction) * lerp_rate
        self.speed_factor += (self.target_speed_factor - self.speed_factor) * lerp_rate

        if self.gust_active:
            self.gust_timer -= dt
            if self.gust_timer <= 0:
                self.gust_active = False
                self.gust_strength = 0.0
                self.gust_cooldown = random.uniform(4.0, 10.0)
        else:
            self.gust_cooldown -= dt
            effective_freq = max(self.gust_frequency * 5.0, 0.12 * self.base_strength)
            if self.gust_cooldown <= 0 and self.base_strength > 0.02:
                if random.random() < effective_freq * dt:
                    self._start_gust()

        if self.gust_active and self.gust_duration > 0:
            progress = 1.0 - max(0.0, self.gust_timer) / self.gust_duration
            if progress < 0.3:
                envelope = progress / 0.3
            else:
                envelope = 1.0 - (progress - 0.3) / 0.7
            self.gust_strength = self.gust_max_strength * (0.5 + self.base_strength) * envelope

    def _start_gust(self):
        self.gust_active = True
        base_dir = 1.0 if self.target_direction >= 0 else -1.0
        self.gust_dir = base_dir if random.random() < 0.85 else -base_dir
        self.gust_duration = random.uniform(self.gust_min_duration, self.gust_max_duration)
        self.gust_timer = self.gust_duration
        self.gust_strength = 0.0
        self.gust_cooldown = 0.0

    def get_wind_at(self, x: float, y: float) -> Tuple[float, float]:
        if self.base_strength <= 0.001 and not self.gust_active:
            return (0.0, 0.0)

        nx = x / self.width
        ny = y / self.height

        wind_scale = 7.5
        flow_mod = 0.85 + 0.2 * math.sin(self.time * 0.35)
        bx = self.direction * self.base_strength * wind_scale * self.speed_factor * flow_mod
        by = 0.12 * self.base_strength * math.sin(self.time * 0.4 + nx * 2.0 * math.pi)

        spatial_x = (0.4 + self.base_strength * 0.8) * math.sin(nx * 3 * math.pi + self.time * 0.6) * math.cos(ny * 2 * math.pi + self.time * 0.3)
        spatial_y = (0.15 + self.base_strength * 0.25) * math.cos(nx * 3 * math.pi + self.time * 0.4) * math.sin(ny * 3 * math.pi + self.time * 0.5)

        gust_x = 0.0
        gust_y = 0.0
        if self.gust_active:
            gcx = 0.5 + 0.3 * math.sin(self.time * 0.7)
            gcy = 0.5 + 0.3 * math.cos(self.time * 0.5)
            dist = math.hypot(nx - gcx, ny - gcy)
            falloff = max(0.0, 1.0 - dist / 0.75)
            falloff = falloff * falloff
            gust_x = self.gust_dir * self.gust_strength * 2.5 * falloff
            gust_y = -0.25 * self.gust_strength * falloff

        return (bx + spatial_x + gust_x, by + spatial_y + gust_y)

    def get_debug_info(self) -> dict:
        return {
            'direction_mode': self.direction_mode,
            'direction': self.direction,
            'target_direction': self.target_direction,
            'speed_factor': self.speed_factor,
            'base_strength': self.base_strength,
            'gust_active': self.gust_active,
            'gust_strength': self.gust_strength,
            'gust_timer': self.gust_timer,
            'gust_cooldown': self.gust_cooldown,
        }


class ParticleSystem:
    def __init__(self, screen_rect, config: ConfigManager,
                 detector: Optional[DesktopDetector] = None,
                 accumulation: Optional[SnowAccumulation] = None):
        self.screen_rect = screen_rect
        self.config = config
        self.detector = detector
        self.accumulation = accumulation

        self.enabled = bool(config.get('enabled', True))
        self.max_particles = int(config.get('performance.max_particles', 400))
        self.intensity = float(config.get('snowfall.intensity', 0.6))
        self.size_min = float(config.get('snowfall.flake_size_min', 1.5))
        self.size_max = float(config.get('snowfall.flake_size_max', 6.0))
        self.speed_mult = float(config.get('snowfall.fall_speed_multiplier', 1.0))

        self.particles: List[Snowflake] = []
        self.particles_by_type: Dict[int, List[Snowflake]] = {
            FlakeType.LIGHT: [],
            FlakeType.CLASSIC: [],
            FlakeType.HEAVY: [],
            FlakeType.NEEDLE: [],
        }

        self.wind = WindField(screen_rect.width(), screen_rect.height(), config)

        self.spawn_timer = 0.0
        self.target_spawn_rate = 0.0
        self.effective_max_particles = self.max_particles
        self._recalc_spawn_rate()

        if self.enabled and self.intensity > 0:
            self._warm_up()

    def _recalc_spawn_rate(self):
        self.target_spawn_rate = 80.0 * max(0.0, self.intensity)
        if self.intensity <= 0.0:
            self.effective_max_particles = 0
        else:
            self.effective_max_particles = max(1, int(self.max_particles * min(1.0, self.intensity * 1.25)))

    def _warm_up(self):
        target = int(self.effective_max_particles * 0.65)
        for _ in range(target):
            self._spawn_particle(random_y=True)

    def update_config(self):
        old_min = self.size_min
        old_max = self.size_max

        self.enabled = bool(self.config.get('enabled', True))
        self.max_particles = int(self.config.get('performance.max_particles', 400))
        self.intensity = float(self.config.get('snowfall.intensity', 0.6))
        s_min = float(self.config.get('snowfall.flake_size_min', 1.5))
        s_max = float(self.config.get('snowfall.flake_size_max', 6.0))
        self.size_min = max(0.5, min(s_min, s_max))
        self.size_max = max(self.size_min, s_max)
        self.speed_mult = float(self.config.get('snowfall.fall_speed_multiplier', 1.0))

        self.wind.base_strength = float(self.config.get('snowfall.wind_strength', 0.3))
        self.wind.set_direction_mode(self.config.get('snowfall.wind_direction', 'random'))
        self.wind.gust_frequency = float(self.config.get('snowfall.gust_frequency', 0.02))
        self.wind.gust_max_strength = float(self.config.get('snowfall.gust_strength', 1.5))

        self._recalc_spawn_rate()

        # Немедленно масштабируем размеры существующих снежинок при смене настроек размера
        if old_min != self.size_min or old_max != self.size_max:
            old_span = max(0.01, old_max - old_min)
            new_span = self.size_max - self.size_min
            for flake in self.particles:
                t = max(0.0, min(1.0, (flake.size - old_min) / old_span))
                flake.size = self.size_min + t * new_span

        while len(self.particles) > self.effective_max_particles:
            self._remove_oldest()

    def _remove_oldest(self):
        if not self.particles:
            return
        oldest = max(self.particles, key=lambda p: p.age)
        self.particles.remove(oldest)
        self.particles_by_type[oldest.flake_type].remove(oldest)

    def update(self, dt: float):
        if dt <= 0:
            return

        self.wind.update(dt)

        if self.accumulation:
            self.accumulation.step(dt)

        if self.detector:
            self.detector.update()
            if self.accumulation:
                self.accumulation.set_surface_rect(self.detector.get_taskbar_rect())

        if self.enabled and self.target_spawn_rate > 0 and self.effective_max_particles > 0:
            self.spawn_timer += dt
            spawn_interval = 1.0 / self.target_spawn_rate
            while self.spawn_timer >= spawn_interval and len(self.particles) < self.effective_max_particles:
                self._spawn_particle(random_y=False)
                self.spawn_timer -= spawn_interval
            # Не копим бесконечный таймер спавна, если достигнут лимит частиц
            if self.spawn_timer > spawn_interval:
                self.spawn_timer = spawn_interval

        vleft = self.screen_rect.left()
        vtop = self.screen_rect.top()
        vright = self.screen_rect.right()
        vbottom = self.screen_rect.bottom()

        to_remove = []
        for i, flake in enumerate(self.particles):
            if self._update_particle(flake, dt, vleft, vtop, vright, vbottom):
                to_remove.append(i)

        for i in reversed(to_remove):
            self._remove_particle_at(i)

    def _update_particle(self, flake: Snowflake, dt: float,
                         vleft: float, vtop: float, vright: float, vbottom: float) -> bool:
        flake.age += dt

        wx, wy = self.wind.get_wind_at(flake.x, flake.y)

        flake.sway_phase += flake.sway_speed * dt * 60.0
        sway = flake.sway_amplitude * math.sin(flake.sway_phase)

        flake.vx = wx * flake.wind_sensitivity + sway * 0.5
        effective_vy = max(0.2, flake.base_vy + wy * flake.wind_sensitivity * 0.2)
        flake.vy = effective_vy * self.speed_mult

        flake.x += flake.vx * dt * 60.0
        flake.y += flake.vy * dt * 60.0

        flake.rotation = (flake.rotation + flake.rotation_speed * dt) % 360.0

        if self._check_collision(flake, vbottom):
            return True

        margin = 60
        # Бесшовный горизонтальный перенос, чтобы при сильном ветре экран оставался равномерно заполненным
        if flake.x < vleft - margin:
            flake.x = vright + margin - 1
        elif flake.x > vright + margin:
            flake.x = vleft - margin + 1

        if (flake.y > vbottom + margin or
            flake.y < vtop - margin or
            flake.age > flake.max_age):
            return True

        return False

    def _check_collision(self, flake: Snowflake, vbottom: float) -> bool:
        """Проверяет столкновение с верхним краем панели задач / поверхностью сугробов."""
        flake_bottom = flake.y + flake.size

        surface_y = float(vbottom + 1)
        on_taskbar = False

        if self.detector:
            taskbar_rect = self.detector.get_taskbar_rect()
            if not taskbar_rect.isEmpty() and taskbar_rect.left() <= flake.x <= taskbar_rect.right():
                surface_y = float(taskbar_rect.top() + 1)
                on_taskbar = True

        snow_height = self.accumulation.get_height_at(flake.x) if self.accumulation else 0.0
        ground_y = surface_y - snow_height

        if flake_bottom >= ground_y:
            if self.accumulation and (on_taskbar or not self.detector or self.detector.get_taskbar_rect().isEmpty()):
                mass = flake.size * flake.base_alpha * 0.45
                self.accumulation.add_snow(flake.x, surface_y, mass)
            return True

        return False

    def _remove_particle_at(self, index: int):
        if 0 <= index < len(self.particles):
            flake = self.particles.pop(index)
            lst = self.particles_by_type.get(flake.flake_type)
            if lst is not None:
                try:
                    lst.remove(flake)
                except ValueError:
                    pass

    def _spawn_particle(self, random_y: bool = False):
        vleft = self.screen_rect.left()
        vtop = self.screen_rect.top()
        vright = self.screen_rect.right()
        vbottom = self.screen_rect.bottom()

        flake = self._create_particle(vleft, vtop, vright, vbottom, random_y)
        self.particles.append(flake)
        self.particles_by_type[flake.flake_type].append(flake)

    def _create_particle(self, vleft: float, vtop: float, vright: float, vbottom: float,
                         random_y: bool) -> Snowflake:
        flake = Snowflake()
        flake.x = random.uniform(vleft - 20, vright + 20)
        if random_y:
            flake.y = random.uniform(vtop, vbottom)
        else:
            flake.y = vtop - random.uniform(10, 50)

        r = random.random()
        if r < 0.4:
            flake.flake_type = FlakeType.LIGHT
        elif r < 0.7:
            flake.flake_type = FlakeType.CLASSIC
        elif r < 0.9:
            flake.flake_type = FlakeType.HEAVY
        else:
            flake.flake_type = FlakeType.NEEDLE

        self._randomize_flake_properties(flake)
        flake.max_age = random.uniform(25.0, 45.0)
        return flake

    def _randomize_flake_properties(self, flake: Snowflake):
        t = flake.flake_type
        s_min = max(0.5, min(self.size_min, self.size_max))
        s_max = max(s_min, self.size_max)
        span = s_max - s_min

        if t == FlakeType.LIGHT:
            flake.size = random.uniform(s_min, s_min + span * 0.35)
            flake.base_alpha = random.uniform(0.35, 0.65)
            flake.base_vy = random.uniform(0.6, 1.3)
            flake.sway_amplitude = random.uniform(0.8, 2.2)
            flake.sway_speed = random.uniform(0.015, 0.04)
            flake.rotation_speed = random.uniform(-35.0, 35.0)
            flake.wind_sensitivity = random.uniform(1.2, 1.9)

        elif t == FlakeType.CLASSIC:
            flake.size = random.uniform(s_min + span * 0.25, s_min + span * 0.75)
            flake.base_alpha = random.uniform(0.55, 0.85)
            flake.base_vy = random.uniform(1.0, 2.0)
            flake.sway_amplitude = random.uniform(0.5, 1.6)
            flake.sway_speed = random.uniform(0.01, 0.03)
            flake.rotation_speed = random.uniform(-45.0, 45.0)
            flake.wind_sensitivity = random.uniform(0.8, 1.3)

        elif t == FlakeType.HEAVY:
            flake.size = random.uniform(s_min + span * 0.65, s_max)
            flake.base_alpha = random.uniform(0.7, 0.95)
            flake.base_vy = random.uniform(1.5, 2.8)
            flake.sway_amplitude = random.uniform(0.2, 0.9)
            flake.sway_speed = random.uniform(0.005, 0.02)
            flake.rotation_speed = random.uniform(-25.0, 25.0)
            flake.wind_sensitivity = random.uniform(0.4, 0.8)

        else:  # NEEDLE
            flake.size = random.uniform(s_min + span * 0.1, s_min + span * 0.5)
            flake.base_alpha = random.uniform(0.4, 0.7)
            flake.base_vy = random.uniform(1.8, 3.2)
            flake.sway_amplitude = random.uniform(0.1, 0.6)
            flake.sway_speed = random.uniform(0.02, 0.05)
            flake.rotation_speed = random.uniform(-20.0, 20.0)
            flake.wind_sensitivity = random.uniform(0.6, 1.0)

        flake.vy = flake.base_vy * self.speed_mult
        flake.sway_phase = random.uniform(0.0, 2.0 * math.pi)
        flake.rotation = random.uniform(0.0, 360.0)

    def render(self, painter):
        if not self.particles:
            return

        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor(255, 255, 255, 220))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        vleft = self.screen_rect.left()
        vright = self.screen_rect.right()
        vtop = self.screen_rect.top()
        vbottom = self.screen_rect.bottom()

        for flake_type in (FlakeType.LIGHT, FlakeType.CLASSIC, FlakeType.HEAVY, FlakeType.NEEDLE):
            type_particles = self.particles_by_type[flake_type]
            if not type_particles:
                continue

            path = FlakeShapeGenerator.get_path(flake_type)
            base_stroke = 2.4 if flake_type in (FlakeType.LIGHT, FlakeType.NEEDLE) else 1.8

            for flake in type_particles:
                margin = flake.size * 2.0 + 10.0
                if (flake.x < vleft - margin or
                    flake.x > vright + margin or
                    flake.y < vtop - margin or
                    flake.y > vbottom + margin):
                    continue

                painter.save()
                painter.translate(flake.x, flake.y)
                painter.rotate(flake.rotation)

                # size — радиус; диаметр = size * 2
                scale = (flake.size * 2.0) / FlakeShapeGenerator.BASE_SIZE
                painter.scale(scale, scale)

                alpha = max(10, min(255, int(flake.base_alpha * 255)))
                pen.setColor(QColor(255, 255, 255, alpha))
                # Сохраняем достаточную толщину линий даже для мелких снежинок
                pen.setWidthF(max(base_stroke, 1.1 / max(scale, 0.1)))
                painter.setPen(pen)

                painter.drawPath(path)
                painter.restore()

        painter.restore()

    def get_stats(self) -> dict:
        return {
            'total': len(self.particles),
            'by_type': {k: len(v) for k, v in self.particles_by_type.items()},
            'wind': self.wind.get_debug_info(),
            'spawn_rate': self.target_spawn_rate,
        }

    def on_screen_resize(self, new_rect):
        self.screen_rect = new_rect
        self.wind.width = max(1, new_rect.width())
        self.wind.height = max(1, new_rect.height())
        if self.accumulation:
            surface_rect = self.detector.get_taskbar_rect() if self.detector else None
            self.accumulation.on_screen_resize(new_rect, surface_rect)
        vleft = new_rect.left()
        vtop = new_rect.top()
        vright = new_rect.right()
        vbottom = new_rect.bottom()
        for flake in self.particles:
            flake.x = random.uniform(vleft, vright)
            flake.y = random.uniform(vtop, vbottom)

    def set_detector(self, detector: DesktopDetector):
        self.detector = detector

    def set_accumulation(self, accumulation: SnowAccumulation):
        self.accumulation = accumulation

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.particles.clear()
            for lst in self.particles_by_type.values():
                lst.clear()
        elif not self.particles and self.intensity > 0:
            self._warm_up()
