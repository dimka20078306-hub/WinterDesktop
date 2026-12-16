"""
Система частиц снегопада. Работает в логических (DPI-независимых) координатах экрана.
"""

import math
import random
from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional
from PySide6.QtGui import QPainterPath, QColor, QPen
from PySide6.QtCore import Qt, QRect

from core.config import ConfigManager
from core.snow_accumulation import SnowAccumulation
from core.snow_dust import SnowDustEmitter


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
                bx, by = half * 0.52 * ca, half * 0.52 * sa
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
                    bx, by = half * t * ca, half * t * sa
                    for side in (-1, 1):
                        ba = angle + side * 0.55
                        path.moveTo(bx, by)
                        path.lineTo(bx + half * branch_len * math.cos(ba), by + half * branch_len * math.sin(ba))

        elif flake_type == FlakeType.HEAVY:
            for i in range(6):
                angle = math.pi / 3 * i
                ca, sa = math.cos(angle), math.sin(angle)
                path.moveTo(0.0, 0.0)
                path.lineTo(half * 0.95 * ca, half * 0.95 * sa)
                for t in (0.35, 0.62, 0.82):
                    bx, by = half * t * ca, half * t * sa
                    for side in (-1, 1):
                        ba = angle + side * 0.55
                        path.moveTo(bx, by)
                        path.lineTo(bx + half * 0.24 * math.cos(ba), by + half * 0.24 * math.sin(ba))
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


class WindField:
    def __init__(self, width: int, height: int, config: ConfigManager):
        self.width, self.height = max(1, width), max(1, height)
        self.config = config
        self.direction_mode = str(config.get('snowfall.wind_direction', 'random'))

        initial_dir = 1.0 if self.direction_mode == 'right' else -1.0 if self.direction_mode == 'left' else random.choice((-1.0, 1.0))
        self.direction = initial_dir
        self.target_direction = initial_dir
        self.speed_factor = 1.0
        self.target_speed_factor = random.uniform(0.6, 1.25) if self.direction_mode == 'random' else 1.0
        self.change_timer = random.uniform(8.0, 18.0)
        self.base_strength = float(config.get('snowfall.wind_strength', 0.3))

        self.gust_active, self.gust_dir, self.gust_strength = False, initial_dir, 0.0
        self.gust_timer, self.gust_duration = 0.0, 0.0
        self.gust_cooldown = random.uniform(2.0, 6.0)
        self.gust_frequency = float(config.get('snowfall.gust_frequency', 0.02))
        self.gust_max_strength = float(config.get('snowfall.gust_strength', 1.5))
        self.time = 0.0

    def set_direction_mode(self, mode: str):
        if mode not in ('random', 'left', 'right'): mode = 'random'
        prev_mode = self.direction_mode
        self.direction_mode = mode
        if mode == 'right':
            self.target_direction, self.target_speed_factor = 1.0, 1.0
        elif mode == 'left':
            self.target_direction, self.target_speed_factor = -1.0, 1.0
        elif prev_mode != 'random':
            self.target_direction = random.choice((-1.0, 1.0))
            self.target_speed_factor = random.uniform(0.5, 1.35)
            self.change_timer = random.uniform(8.0, 18.0)

    def update(self, dt: float):
        self.time += dt
        if self.direction_mode == 'random':
            self.change_timer -= dt
            if self.change_timer <= 0.0:
                if random.random() < 0.75:
                    self.target_direction = -self.target_direction if self.target_direction != 0 else random.choice((-1.0, 1.0))
                else:
                    self.target_direction = random.choice((-1.0, 1.0))
                self.target_speed_factor = random.uniform(0.35, 1.45)
                self.change_timer = random.uniform(8.0, 20.0)
        elif self.direction_mode == 'right':
            self.target_direction, self.target_speed_factor = 1.0, 1.0
        else:
            self.target_direction, self.target_speed_factor = -1.0, 1.0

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
                    self.gust_active = True
                    base_dir = 1.0 if self.target_direction >= 0 else -1.0
                    self.gust_dir = base_dir if random.random() < 0.85 else -base_dir
                    self.gust_duration = random.uniform(2.5, 5.5)
                    self.gust_timer = self.gust_duration
                    self.gust_cooldown = 0.0

        if self.gust_active and self.gust_duration > 0:
            progress = 1.0 - max(0.0, self.gust_timer) / self.gust_duration
            envelope = progress / 0.3 if progress < 0.3 else 1.0 - (progress - 0.3) / 0.7
            self.gust_strength = self.gust_max_strength * (0.5 + self.base_strength) * envelope

    def get_wind_at(self, x: float, y: float) -> Tuple[float, float]:
        if self.base_strength <= 0.001 and not self.gust_active: return (0.0, 0.0)
        nx, ny = x / self.width, y / self.height
        flow_mod = 0.85 + 0.2 * math.sin(self.time * 0.35)
        bx = self.direction * self.base_strength * 7.5 * self.speed_factor * flow_mod
        by = 0.12 * self.base_strength * math.sin(self.time * 0.4 + nx * 2.0 * math.pi)
        spatial_x = (0.4 + self.base_strength * 0.8) * math.sin(nx * 3 * math.pi + self.time * 0.6) * math.cos(ny * 2 * math.pi + self.time * 0.3)
        spatial_y = (0.15 + self.base_strength * 0.25) * math.cos(nx * 3 * math.pi + self.time * 0.4) * math.sin(ny * 3 * math.pi + self.time * 0.5)

        gust_x, gust_y = 0.0, 0.0
        if self.gust_active:
            gcx, gcy = 0.5 + 0.3 * math.sin(self.time * 0.7), 0.5 + 0.3 * math.cos(self.time * 0.5)
            dist = math.hypot(nx - gcx, ny - gcy)
            falloff = max(0.0, 1.0 - dist / 0.75) ** 2
            gust_x = self.gust_dir * self.gust_strength * 2.5 * falloff
            gust_y = -0.25 * self.gust_strength * falloff

        return (bx + spatial_x + gust_x, by + spatial_y + gust_y)


class SnowfallModulator:
    """Плавная модуляция интенсивности снегопада (периодические волны + редкие снежные заряды)."""

    def __init__(self, config: ConfigManager):
        self.config = config
        self.enabled = bool(config.get('effects.variable_intensity', True))
        self.time = random.uniform(0.0, 50.0)
        self.current_factor = 1.0

        self.flurry_active = False
        self.flurry_timer = 0.0
        self.flurry_duration = 0.0
        self.flurry_peak = 0.0
        self.flurry_cooldown = random.uniform(22.0, 48.0)

    def update_config(self):
        self.enabled = bool(self.config.get('effects.variable_intensity', True))
        if not self.enabled:
            self.flurry_active = False
            self.flurry_timer = 0.0

    def update(self, dt: float):
        if dt <= 0:
            return
        self.time += dt

        if not self.enabled:
            self.current_factor += (1.0 - self.current_factor) * min(1.0, dt * 1.2)
            return

        # Плавные периодические колебания (гуще / слабее)
        wave = 0.24 * math.sin(self.time * 0.14) + 0.12 * math.sin(self.time * 0.061 + 1.3)

        flurry_boost = 0.0
        if self.flurry_active:
            self.flurry_timer -= dt
            if self.flurry_timer <= 0.0:
                self.flurry_active = False
                self.flurry_cooldown = random.uniform(28.0, 60.0)
            elif self.flurry_duration > 0.0:
                progress = 1.0 - max(0.0, self.flurry_timer) / self.flurry_duration
                envelope = 0.5 * (1.0 - math.cos(2.0 * math.pi * progress))
                flurry_boost = self.flurry_peak * envelope
        else:
            self.flurry_cooldown -= dt
            if self.flurry_cooldown <= 0.0:
                if random.random() < 0.35 * dt:
                    self.flurry_active = True
                    self.flurry_duration = random.uniform(8.0, 15.0)
                    self.flurry_timer = self.flurry_duration
                    self.flurry_peak = random.uniform(0.45, 0.85)

        target = max(0.35, min(1.95, 1.0 + wave + flurry_boost))
        self.current_factor += (target - self.current_factor) * min(1.0, dt * 0.75)

    def get_factor(self) -> float:
        return self.current_factor if self.enabled else 1.0


class ParticleSystem:
    def __init__(
        self,
        screen_rect,
        config: ConfigManager,
        detector=None,
        accumulation=None,
        wind: Optional[WindField] = None,
        wind_offset: Tuple[float, float] = (0.0, 0.0),
        extra_collision_cb=None,
        modulator: Optional[SnowfallModulator] = None,
    ):
        self.screen_rect = screen_rect
        self.config = config
        self.detector = detector
        self.accumulation = accumulation
        self._extra_collision_cb = extra_collision_cb

        self.enabled = bool(config.get('enabled', True))
        self.max_particles = int(config.get('performance.max_particles', 400))
        self.intensity = float(config.get('snowfall.intensity', 0.6))
        self.size_min = float(config.get('snowfall.flake_size_min', 1.5))
        self.size_max = float(config.get('snowfall.flake_size_max', 6.0))
        self.speed_mult = float(config.get('snowfall.fall_speed_multiplier', 1.0))
        self.snow_dust_enabled = bool(config.get('effects.snow_dust', True))

        self.particles: List[Snowflake] = []
        self.particles_by_type: Dict[int, List[Snowflake]] = {FlakeType.LIGHT: [], FlakeType.CLASSIC: [], FlakeType.HEAVY: [], FlakeType.NEEDLE: []}
        self._owns_wind = wind is None
        self.wind = wind if wind is not None else WindField(screen_rect.width(), screen_rect.height(), config)
        self._wind_offset_x, self._wind_offset_y = float(wind_offset[0]), float(wind_offset[1])

        self._owns_modulator = modulator is None
        self.modulator = modulator if modulator is not None else SnowfallModulator(config)
        self.dust_emitter = SnowDustEmitter(max_particles=110)

        self.spawn_timer, self.target_spawn_rate = 0.0, 0.0
        self.effective_max_particles = self.max_particles
        self._width_scale = 1.0
        self._scaled_max = self.max_particles
        self._recalc_spawn_rate()
        if self.enabled and self.intensity > 0: self._warm_up()

    def set_wind_offset(self, offset_x: float, offset_y: float):
        self._wind_offset_x = float(offset_x)
        self._wind_offset_y = float(offset_y)

    def _recalc_spawn_rate(self):
        w = max(1.0, float(self.screen_rect.width()))
        h = max(1.0, float(self.screen_rect.height()))
        # Нормируем поток и плотность снега под логический размер монитора (база: 1920x1080 DIP),
        # чтобы при любом DPI-масштабе скорость накопления и плотность на единицу площади совпадали.
        self._width_scale = max(0.25, w / 1920.0)
        area_scale = max(0.25, min(4.0, (w * h) / (1920.0 * 1080.0)))
        self._scaled_max = max(1, int(round(self.max_particles * area_scale)))
        self.target_spawn_rate = 80.0 * max(0.0, self.intensity) * self._width_scale
        self.effective_max_particles = 0 if self.intensity <= 0 else max(1, int(self._scaled_max * min(1.0, self.intensity * 1.25)))

    def _warm_up(self):
        for _ in range(int(self.effective_max_particles * 0.65)):
            self._spawn_particle(random_y=True)

    def update_config(self):
        old_min, old_max = self.size_min, self.size_max
        self.enabled = bool(self.config.get('enabled', True))
        self.max_particles = int(self.config.get('performance.max_particles', 400))
        self.intensity = float(self.config.get('snowfall.intensity', 0.6))
        s_min, s_max = float(self.config.get('snowfall.flake_size_min', 1.5)), float(self.config.get('snowfall.flake_size_max', 6.0))
        new_min = max(0.5, min(s_min, s_max))
        new_max = max(new_min, s_max)
        self.size_min, self.size_max = new_min, new_max
        self.speed_mult = float(self.config.get('snowfall.fall_speed_multiplier', 1.0))
        self.snow_dust_enabled = bool(self.config.get('effects.snow_dust', True))
        if not self.snow_dust_enabled:
            self.dust_emitter.clear()
        if self._owns_modulator:
            self.modulator.update_config()

        if self._owns_wind:
            self.wind.base_strength = float(self.config.get('snowfall.wind_strength', 0.3))
            self.wind.set_direction_mode(self.config.get('snowfall.wind_direction', 'random'))
            self.wind.gust_frequency = float(self.config.get('snowfall.gust_frequency', 0.02))
            self.wind.gust_max_strength = float(self.config.get('snowfall.gust_strength', 1.5))
        self._recalc_spawn_rate()

        if old_min != self.size_min or old_max != self.size_max:
            old_span = max(0.01, old_max - old_min)
            new_span = self.size_max - self.size_min
            for flake in self.particles:
                t = max(0.0, min(1.0, (flake.size - old_min) / old_span))
                flake.size = self.size_min + t * new_span

        while len(self.particles) > self.effective_max_particles:
            oldest = max(self.particles, key=lambda p: p.age)
            self.particles.remove(oldest)
            self.particles_by_type[oldest.flake_type].remove(oldest)

    def update(self, dt: float):
        if dt <= 0: return
        if self._owns_wind:
            self.wind.update(dt)
        if self._owns_modulator:
            self.modulator.update(dt)
        if self.accumulation: self.accumulation.step(dt)

        mod_factor = self.modulator.get_factor() if self.modulator else 1.0
        eff_intensity = max(0.0, self.intensity * mod_factor)
        current_spawn_rate = 80.0 * eff_intensity * self._width_scale
        burst_cap = max(1, int(round(self._scaled_max * max(1.0, min(1.5, mod_factor)))))
        current_max = 0 if eff_intensity <= 0 else min(burst_cap, max(1, int(self._scaled_max * min(1.5, eff_intensity * 1.25))))

        if self.enabled and current_spawn_rate > 0 and current_max > 0:
            self.spawn_timer += dt
            spawn_interval = 1.0 / current_spawn_rate
            while self.spawn_timer >= spawn_interval and len(self.particles) < current_max:
                self._spawn_particle(random_y=False)
                self.spawn_timer -= spawn_interval
            if self.spawn_timer > spawn_interval: self.spawn_timer = spawn_interval

        # Снежная пыль (позёмка) с сугробов при сильном ветре
        def _sample_dust():
            if not self.accumulation:
                return None
            pt = self.accumulation.sample_dust_point()
            if pt is None:
                return None
            wx, wy = self.wind.get_wind_at(pt[0] + self._wind_offset_x, pt[1] + self._wind_offset_y)
            return (pt[0], pt[1], wx, wy, 1.0)

        def _wind_at(x: float, y: float):
            wx, wy = self.wind.get_wind_at(x + self._wind_offset_x, y + self._wind_offset_y)
            return (wx, wy, 1.0)

        self.dust_emitter.update(
            dt,
            enabled=self.enabled and self.snow_dust_enabled,
            sample_provider=_sample_dust,
            wind_provider=_wind_at,
        )

        vleft, vtop, vright, vbottom = self.screen_rect.left(), self.screen_rect.top(), self.screen_rect.right(), self.screen_rect.bottom()
        to_remove = []
        for i, flake in enumerate(self.particles):
            if self._update_particle(flake, dt, vleft, vtop, vright, vbottom):
                to_remove.append(i)

        for i in reversed(to_remove):
            flake = self.particles.pop(i)
            lst = self.particles_by_type.get(flake.flake_type)
            if lst is not None:
                try: lst.remove(flake)
                except ValueError: pass

    def _update_particle(self, flake: Snowflake, dt: float, vleft: float, vtop: float, vright: float, vbottom: float) -> bool:
        flake.age += dt
        wx, wy = self.wind.get_wind_at(flake.x + self._wind_offset_x, flake.y + self._wind_offset_y)
        flake.sway_phase += flake.sway_speed * dt * 60.0
        sway = flake.sway_amplitude * math.sin(flake.sway_phase)

        flake.vx = wx * flake.wind_sensitivity + sway * 0.5
        flake.vy = max(0.2, flake.base_vy + wy * flake.wind_sensitivity * 0.2) * self.speed_mult

        prev_y = flake.y
        flake.x += flake.vx * dt * 60.0
        flake.y += flake.vy * dt * 60.0
        flake.rotation = (flake.rotation + flake.rotation_speed * dt) % 360.0

        # Проверка столкновения (в логических координатах)
        if self._check_collision(flake, vbottom, prev_y=prev_y):
            return True

        margin = 60
        if flake.x < vleft - margin: flake.x = vright + margin - 1
        elif flake.x > vright + margin: flake.x = vleft - margin + 1

        return flake.y > vbottom + margin or flake.y < vtop - margin or flake.age > flake.max_age

    def _check_collision(self, flake: Snowflake, vbottom: float, prev_y: Optional[float] = None) -> bool:
        """Проверяет столкновение с поверхностью сугробов (окна + ярлыки + таскбар) в логических координатах."""
        if prev_y is None:
            prev_y = flake.y
        new_bottom = flake.y + flake.size
        prev_bottom = prev_y + flake.size
        mass = flake.size * flake.base_alpha * 0.45

        if self._extra_collision_cb is not None:
            if self._extra_collision_cb(flake.x, prev_y, flake.y, flake.size, mass):
                return True

        if self.accumulation:
            return self.accumulation.check_collision_and_add(flake.x, prev_bottom, new_bottom, mass)

        return new_bottom >= float(vbottom + 1)

    def _spawn_particle(self, random_y: bool = False):
        vleft, vtop, vright, vbottom = self.screen_rect.left(), self.screen_rect.top(), self.screen_rect.right(), self.screen_rect.bottom()
        flake = Snowflake()
        flake.x = random.uniform(vleft - 20, vright + 20)
        flake.y = random.uniform(vtop, vbottom) if random_y else vtop - random.uniform(10, 50)

        r = random.random()
        flake.flake_type = FlakeType.LIGHT if r < 0.4 else FlakeType.CLASSIC if r < 0.7 else FlakeType.HEAVY if r < 0.9 else FlakeType.NEEDLE

        t = flake.flake_type
        s_min, s_max = max(0.5, min(self.size_min, self.size_max)), max(max(0.5, min(self.size_min, self.size_max)), self.size_max)
        span = s_max - s_min

        if t == FlakeType.LIGHT:
            flake.size = random.uniform(s_min, s_min + span * 0.35)
            flake.base_alpha, flake.base_vy = random.uniform(0.35, 0.65), random.uniform(0.6, 1.3)
            flake.sway_amplitude, flake.sway_speed = random.uniform(0.8, 2.2), random.uniform(0.015, 0.04)
            flake.wind_sensitivity = random.uniform(1.2, 1.9)
        elif t == FlakeType.CLASSIC:
            flake.size = random.uniform(s_min + span * 0.25, s_min + span * 0.75)
            flake.base_alpha, flake.base_vy = random.uniform(0.55, 0.85), random.uniform(1.0, 2.0)
            flake.sway_amplitude, flake.sway_speed = random.uniform(0.5, 1.6), random.uniform(0.01, 0.03)
            flake.wind_sensitivity = random.uniform(0.8, 1.3)
        elif t == FlakeType.HEAVY:
            flake.size = random.uniform(s_min + span * 0.65, s_max)
            flake.base_alpha, flake.base_vy = random.uniform(0.7, 0.95), random.uniform(1.5, 2.8)
            flake.sway_amplitude, flake.sway_speed = random.uniform(0.2, 0.9), random.uniform(0.005, 0.02)
            flake.wind_sensitivity = random.uniform(0.4, 0.8)
        else:
            flake.size = random.uniform(s_min + span * 0.1, s_min + span * 0.5)
            flake.base_alpha, flake.base_vy = random.uniform(0.4, 0.7), random.uniform(1.8, 3.2)
            flake.sway_amplitude, flake.sway_speed = random.uniform(0.1, 0.6), random.uniform(0.02, 0.05)
            flake.wind_sensitivity = random.uniform(0.6, 1.0)

        flake.rotation_speed = random.uniform(-35.0, 35.0)
        flake.vy = flake.base_vy * self.speed_mult
        flake.sway_phase, flake.rotation = random.uniform(0.0, 2.0 * math.pi), random.uniform(0.0, 360.0)
        flake.max_age = random.uniform(25.0, 45.0)

        self.particles.append(flake)
        self.particles_by_type[flake.flake_type].append(flake)

    def render(self, painter):
        self.dust_emitter.render(painter)
        if not self.particles: return
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor(255, 255, 255, 220))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        vleft, vright, vtop, vbottom = self.screen_rect.left(), self.screen_rect.right(), self.screen_rect.top(), self.screen_rect.bottom()

        for flake_type in (FlakeType.LIGHT, FlakeType.CLASSIC, FlakeType.HEAVY, FlakeType.NEEDLE):
            type_particles = self.particles_by_type[flake_type]
            if not type_particles: continue
            path = FlakeShapeGenerator.get_path(flake_type)
            base_stroke = 2.4 if flake_type in (FlakeType.LIGHT, FlakeType.NEEDLE) else 1.8

            for flake in type_particles:
                margin = flake.size * 2.0 + 10.0
                if (flake.x < vleft - margin or flake.x > vright + margin or flake.y < vtop - margin or flake.y > vbottom + margin):
                    continue

                painter.save()
                painter.translate(flake.x, flake.y)
                painter.rotate(flake.rotation)
                scale = (flake.size * 2.0) / FlakeShapeGenerator.BASE_SIZE
                painter.scale(scale, scale)
                alpha = max(10, min(255, int(flake.base_alpha * 255)))
                pen.setColor(QColor(255, 255, 255, alpha))
                pen.setWidthF(max(base_stroke, 1.1 / max(scale, 0.1)))
                painter.setPen(pen)
                painter.drawPath(path)
                painter.restore()

        painter.restore()

    def get_stats(self) -> dict:
        return {'total': len(self.particles), 'by_type': {k: len(v) for k, v in self.particles_by_type.items()}}

    def on_screen_resize(self, new_rect, taskbar_rects=None):
        old_rect = self.screen_rect
        self.screen_rect = new_rect
        if self._owns_wind:
            self.wind.width, self.wind.height = max(1, new_rect.width()), max(1, new_rect.height())
        if self.accumulation:
            self.accumulation.on_screen_resize(new_rect, taskbar_rects)
        self._recalc_spawn_rate()

        old_w = max(1.0, float(old_rect.width()))
        old_h = max(1.0, float(old_rect.height()))
        new_w = max(1.0, float(new_rect.width()))
        new_h = max(1.0, float(new_rect.height()))
        vleft, vtop = float(new_rect.left()), float(new_rect.top())
        old_left, old_top = float(old_rect.left()), float(old_rect.top())

        for flake in self.particles:
            flake.x = vleft + ((flake.x - old_left) / old_w) * new_w
            flake.y = vtop + ((flake.y - old_top) / old_h) * new_h

        while len(self.particles) > self.effective_max_particles:
            oldest = max(self.particles, key=lambda p: p.age)
            self.particles.remove(oldest)
            self.particles_by_type[oldest.flake_type].remove(oldest)

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.particles.clear()
            for lst in self.particles_by_type.values(): lst.clear()
            self.dust_emitter.clear()
        elif not self.particles and self.intensity > 0:
            self._warm_up()