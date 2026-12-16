"""
Окно настроек Winter Desktop.
Позволяет настраивать интенсивность снега, размер снежинок, параметры сугробов и производительность.
"""

import copy
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QSlider,
    QSpinBox, QDoubleSpinBox, QCheckBox, QPushButton,
    QGroupBox, QTabWidget, QWidget, QComboBox
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont

from core.config import ConfigManager, DEFAULT_CONFIG


class SettingsWindow(QDialog):
    enabled_changed = Signal(bool)

    def __init__(self, overlay, config: Optional[ConfigManager] = None, parent=None, app_icon=None):
        super().__init__(parent)
        self._overlay = overlay
        self._config = config if config is not None else overlay._config
        if app_icon is not None and not app_icon.isNull():
            self.setWindowIcon(app_icon)
        else:
            icon_path = Path(__file__).resolve().parent.parent / "WinterDesktop.ico"
            if icon_path.exists():
                from PySide6.QtGui import QIcon
                self.setWindowIcon(QIcon(str(icon_path)))

        self.setWindowTitle("Winter Desktop — Настройки")
        self.setMinimumWidth(440)
        self.setMaximumWidth(500)
        self.setModal(False)
        self.setWindowFlags(
            Qt.WindowType.Dialog |
            Qt.WindowType.WindowCloseButtonHint |
            Qt.WindowType.WindowTitleHint |
            Qt.WindowType.WindowStaysOnTopHint
        )

        self._pending_changes = {}
        self._apply_timer = QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.timeout.connect(self._apply_pending)

        self._setup_ui()
        self._apply_winter_style()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(12)
        main_layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel("Winter Desktop")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        title.setStyleSheet("color: #E8F0FE; margin-bottom: 6px;")
        main_layout.addWidget(title)

        tabs = QTabWidget()
        tabs.setTabPosition(QTabWidget.TabPosition.North)
        tabs.setDocumentMode(True)
        tabs.addTab(self._create_snowfall_tab(), "Снегопад")
        tabs.addTab(self._create_accumulation_tab(), "Сугробы")
        tabs.addTab(self._create_performance_tab(), "Производительность")
        tabs.addTab(self._create_general_tab(), "Общие")
        main_layout.addWidget(tabs)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        btn_reset = QPushButton("Сбросить")
        btn_reset.clicked.connect(self._reset_to_defaults)
        btn_reset.setFixedWidth(120)
        btn_layout.addWidget(btn_reset)

        btn_close = QPushButton("Закрыть")
        btn_close.clicked.connect(self.close)
        btn_close.setFixedWidth(110)
        btn_layout.addWidget(btn_close)

        main_layout.addLayout(btn_layout)

    def _create_snowfall_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)

        self.chk_enabled = QCheckBox("Включить снегопад")
        self.chk_enabled.setChecked(bool(self._config.get("enabled", True)))
        self.chk_enabled.toggled.connect(lambda v: self._queue_change("enabled", v))
        layout.addWidget(self.chk_enabled)

        self.sld_intensity = self._create_slider(
            "Интенсивность снега", 0, 100,
            int(round(self._config.get("snowfall.intensity", 0.6) * 100)), "%",
            lambda v: self._queue_change("snowfall.intensity", v / 100.0)
        )
        layout.addWidget(self.sld_intensity["group"])

        self.chk_variable_intensity = QCheckBox("Переменная интенсивность снегопада")
        self.chk_variable_intensity.setChecked(bool(self._config.get("effects.variable_intensity", True)))
        self.chk_variable_intensity.toggled.connect(lambda v: self._queue_change("effects.variable_intensity", v))
        layout.addWidget(self.chk_variable_intensity)

        size_layout = QHBoxLayout()
        self.spn_size_min = self._create_spinbox(
            "Мин. размер снежинки", 1.0, 15.0, 0.5,
            float(self._config.get("snowfall.flake_size_min", 1.5)), "px",
            self._on_size_min_changed, is_float=True
        )
        self.spn_size_max = self._create_spinbox(
            "Макс. размер снежинки", 1.5, 24.0, 0.5,
            float(self._config.get("snowfall.flake_size_max", 6.0)), "px",
            self._on_size_max_changed, is_float=True
        )
        size_layout.addWidget(self.spn_size_min["group"])
        size_layout.addWidget(self.spn_size_max["group"])
        layout.addLayout(size_layout)

        self.sld_speed = self._create_slider(
            "Скорость падения", 20, 300,
            int(round(self._config.get("snowfall.fall_speed_multiplier", 1.0) * 100)), "%",
            lambda v: self._queue_change("snowfall.fall_speed_multiplier", v / 100.0)
        )
        layout.addWidget(self.sld_speed["group"])

        self.sld_wind = self._create_slider(
            "Сила ветра", 0, 100,
            int(round(self._config.get("snowfall.wind_strength", 0.3) * 100)), "%",
            lambda v: self._queue_change("snowfall.wind_strength", v / 100.0)
        )
        layout.addWidget(self.sld_wind["group"])

        wind_dir_group = QGroupBox("Направление ветра")
        wind_dir_group.setStyleSheet("QGroupBox { font-weight: bold; font-size: 12px; }")
        wind_dir_layout = QHBoxLayout(wind_dir_group)
        wind_dir_layout.setContentsMargins(8, 16, 8, 8)
        self.cmb_wind_dir = QComboBox()
        self.cmb_wind_dir.addItem("Случайно (меняет направление и скорость)", "random")
        self.cmb_wind_dir.addItem("Слева направо (→)", "right")
        self.cmb_wind_dir.addItem("Справа налево (←)", "left")
        cur_dir = str(self._config.get("snowfall.wind_direction", "random"))
        idx = self.cmb_wind_dir.findData(cur_dir)
        self.cmb_wind_dir.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_wind_dir.currentIndexChanged.connect(
            lambda _: self._queue_change("snowfall.wind_direction", self.cmb_wind_dir.currentData())
        )
        wind_dir_layout.addWidget(self.cmb_wind_dir)
        layout.addWidget(wind_dir_group)

        layout.addStretch()
        return w

    def _create_accumulation_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)

        self.chk_accum_enabled = QCheckBox("Сугробы на верхнем крае панели задач")
        self.chk_accum_enabled.setChecked(bool(self._config.get("accumulation.enabled", True)))
        self.chk_accum_enabled.toggled.connect(lambda v: self._queue_change("accumulation.enabled", v))
        layout.addWidget(self.chk_accum_enabled)

        self.chk_icons_accum_enabled = QCheckBox("Сугробы на ярлыках рабочего стола")
        self.chk_icons_accum_enabled.setChecked(bool(self._config.get("accumulation.icons_enabled", True)))
        self.chk_icons_accum_enabled.toggled.connect(lambda v: self._queue_change("accumulation.icons_enabled", v))
        layout.addWidget(self.chk_icons_accum_enabled)

        self.chk_windows_accum_enabled = QCheckBox("Сугробы на верхних границах открытых окон")
        self.chk_windows_accum_enabled.setChecked(bool(self._config.get("accumulation.windows_enabled", True)))
        self.chk_windows_accum_enabled.toggled.connect(lambda v: self._queue_change("accumulation.windows_enabled", v))
        layout.addWidget(self.chk_windows_accum_enabled)

        self.chk_snow_dust = QCheckBox("Снежная пыль с сугробов при сильном ветре")
        self.chk_snow_dust.setChecked(bool(self._config.get("effects.snow_dust", True)))
        self.chk_snow_dust.toggled.connect(lambda v: self._queue_change("effects.snow_dust", v))
        layout.addWidget(self.chk_snow_dust)

        self.spn_max_height = self._create_spinbox(
            "Макс. высота сугробов", 6, 80, 2,
            int(self._config.get("accumulation.max_height", 24)), "px",
            lambda v: self._queue_change("accumulation.max_height", int(v)),
            is_float=False
        )
        layout.addWidget(self.spn_max_height["group"])

        self.sld_build = self._create_slider(
            "Скорость накопления", 0, 100,
            int(round(self._config.get("accumulation.build_speed", 0.5) * 100)), "%",
            lambda v: self._queue_change("accumulation.build_speed", v / 100.0)
        )
        layout.addWidget(self.sld_build["group"])

        self.sld_melt = self._create_slider(
            "Скорость таяния", 0, 100,
            int(round(self._config.get("accumulation.melt_speed", 0.15) * 100)), "%",
            lambda v: self._queue_change("accumulation.melt_speed", v / 100.0)
        )
        layout.addWidget(self.sld_melt["group"])

        self.sld_diffusion = self._create_slider(
            "Сглаживание сугробов", 0, 100,
            int(round(self._config.get("accumulation.diffusion", 0.12) * 100)), "%",
            lambda v: self._queue_change("accumulation.diffusion", v / 100.0)
        )
        layout.addWidget(self.sld_diffusion["group"])

        btn_clear = QPushButton("Очистить сугробы")
        btn_clear.clicked.connect(self._clear_drifts)
        layout.addWidget(btn_clear)

        layout.addStretch()
        return w

    def _create_performance_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)

        self.spn_max_particles = self._create_spinbox(
            "Максимум снежинок", 50, 1000, 50,
            int(self._config.get("performance.max_particles", 400)), "",
            lambda v: self._queue_change("performance.max_particles", int(v)),
            is_float=False
        )
        layout.addWidget(self.spn_max_particles["group"])

        self.spn_fps = self._create_spinbox(
            "Целевой FPS", 20, 120, 5,
            int(self._config.get("performance.target_fps", 60)), "FPS",
            lambda v: self._queue_change("performance.target_fps", int(v)),
            is_float=False
        )
        layout.addWidget(self.spn_fps["group"])

        layout.addStretch()
        return w

    def _create_general_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)

        self.chk_autostart = QCheckBox("Запускать вместе с Windows")
        self.chk_autostart.setChecked(bool(self._config.get("general.autostart", False)))
        self.chk_autostart.toggled.connect(lambda v: self._queue_change("general.autostart", v))
        layout.addWidget(self.chk_autostart)

        self.chk_minimized = QCheckBox("Сворачивать в трей при запуске")
        self.chk_minimized.setChecked(bool(self._config.get("general.start_minimized", True)))
        self.chk_minimized.toggled.connect(lambda v: self._queue_change("general.start_minimized", v))
        layout.addWidget(self.chk_minimized)

        layout.addSpacing(12)
        info = QLabel(
            "Winter Desktop v1.4.0\n"
            "Снегопад и сугробы на панели задач Windows 11\n\n"
            "Подсказки:\n"
            "• Увеличьте «Скорость таяния», чтобы сугробы исчезали быстрее\n"
            "• «Сглаживание сугробов» делает переходы более плавными\n"
            "• Уменьшите «Максимум снежинок» для снижения нагрузки"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #88A0CC; font-size: 11px;")
        layout.addWidget(info)

        layout.addStretch()
        return w

    def _create_slider(self, label, min_val, max_val, default, suffix, callback):
        group = QGroupBox(label)
        group.setStyleSheet("QGroupBox { font-weight: bold; font-size: 12px; }")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(8, 16, 8, 8)
        layout.setSpacing(4)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(min_val, max_val)
        slider.setValue(max(min_val, min(max_val, default)))
        slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        slider.setTickInterval(max(1, (max_val - min_val) // 10))

        value_label = QLabel(f"{slider.value()}{suffix}")
        value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value_label.setStyleSheet("color: #A0C0E8; font-size: 12px;")

        def on_change(val):
            value_label.setText(f"{val}{suffix}")
            callback(val)

        slider.valueChanged.connect(on_change)
        layout.addWidget(slider)
        layout.addWidget(value_label)
        return {"group": group, "slider": slider, "label": value_label, "suffix": suffix}

    def _create_spinbox(self, label, min_val, max_val, step, default, suffix, callback, is_float: bool = False):
        group = QGroupBox(label)
        group.setStyleSheet("QGroupBox { font-weight: bold; font-size: 12px; }")
        layout = QHBoxLayout(group)
        layout.setContentsMargins(8, 16, 8, 8)

        if is_float:
            spin = QDoubleSpinBox()
            spin.setRange(float(min_val), float(max_val))
            spin.setSingleStep(float(step))
            spin.setDecimals(1)
            spin.setValue(float(default))
        else:
            spin = QSpinBox()
            spin.setRange(int(min_val), int(max_val))
            spin.setSingleStep(int(step))
            spin.setValue(int(default))

        if suffix:
            spin.setSuffix(f" {suffix}")
        spin.valueChanged.connect(callback)
        layout.addWidget(spin)
        return {"group": group, "spin": spin}

    def _on_size_min_changed(self, value: float):
        max_spin = self.spn_size_max["spin"]
        if value > max_spin.value():
            max_spin.blockSignals(True)
            max_spin.setValue(value)
            max_spin.blockSignals(False)
            self._queue_change("snowfall.flake_size_max", float(value))
        self._queue_change("snowfall.flake_size_min", float(value))

    def _on_size_max_changed(self, value: float):
        min_spin = self.spn_size_min["spin"]
        if value < min_spin.value():
            min_spin.blockSignals(True)
            min_spin.setValue(value)
            min_spin.blockSignals(False)
            self._queue_change("snowfall.flake_size_min", float(value))
        self._queue_change("snowfall.flake_size_max", float(value))

    def _clear_drifts(self):
        self._overlay.clear_accumulation()

    def _apply_winter_style(self):
        self.setStyleSheet("""
            QDialog { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1A2332, stop:1 #0D1421); color: #E8F0FE; border: 1px solid #2A3F5E; border-radius: 8px; }
            QGroupBox { border: 1px solid #3A4F6E; border-radius: 6px; margin-top: 12px; padding-top: 8px; color: #B0D0F0; }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #80C0FF; }
            QSlider::groove:horizontal { border: 1px solid #2A3F5E; height: 6px; background: #1A2A3A; border-radius: 3px; }
            QSlider::handle:horizontal { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #B0D0F0); border: 1px solid #4A6F8E; width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; }
            QSlider::handle:horizontal:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #E8F0FE, stop:1 #80C0FF); }
            QSpinBox, QDoubleSpinBox, QComboBox { background: #1A2A3A; border: 1px solid #3A4F6E; border-radius: 4px; padding: 4px 8px; color: #E8F0FE; }
            QComboBox QAbstractItemView { background: #141E2E; color: #E8F0FE; selection-background-color: #2A5A8A; border: 1px solid #3A4F6E; }
            QCheckBox { color: #D0E0F8; spacing: 8px; font-size: 12px; }
            QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #3A4F6E; border-radius: 3px; background: #1A2A3A; }
            QCheckBox::indicator:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4A8FCC, stop:1 #2A6FAA); border: 1px solid #4A8FCC; }
            QPushButton { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2A5A8A, stop:1 #1A3A5A); border: 1px solid #3A5F7E; border-radius: 5px; padding: 6px 16px; color: #E8F0FE; font-weight: bold; font-size: 12px; }
            QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3A7ACC, stop:1 #2A5A8A); border: 1px solid #4A8FCC; }
            QTabWidget::pane { border: 1px solid #2A3F5E; border-radius: 6px; background: #141E2E; margin-top: -1px; }
            QTabBar::tab { background: #1A2A3A; border: 1px solid #2A3F5E; border-bottom: none; border-top-left-radius: 5px; border-top-right-radius: 5px; padding: 8px 14px; margin-right: 2px; color: #90A8C8; }
            QTabBar::tab:selected { background: #1E3A5E; border: 1px solid #3A6F9E; border-bottom: 1px solid #1E3A5E; color: #E8F0FE; }
        """)

    def _queue_change(self, key, value):
        self._pending_changes[key] = value
        self._apply_timer.start(40)

    def _apply_pending(self):
        if not self._pending_changes:
            return
        pending = dict(self._pending_changes)
        self._pending_changes.clear()
        for key, value in pending.items():
            self._apply_change(key, value)
        self._config.save()

    def _apply_change(self, key, value):
        try:
            if key == "enabled":
                self._overlay.set_enabled(bool(value))
                self.enabled_changed.emit(bool(value))
            elif key == "snowfall.intensity":
                self._overlay.set_intensity(value)
            elif key == "snowfall.flake_size_min":
                self._overlay.set_size_range(value, self._config.get("snowfall.flake_size_max", 6.0))
            elif key == "snowfall.flake_size_max":
                self._overlay.set_size_range(self._config.get("snowfall.flake_size_min", 1.5), value)
            elif key == "snowfall.fall_speed_multiplier":
                self._overlay.set_speed_multiplier(value)
            elif key == "snowfall.wind_strength":
                self._overlay.set_wind_strength(value)
            elif key == "snowfall.wind_direction":
                self._overlay.set_wind_direction(value)
            elif key == "accumulation.enabled":
                self._overlay.set_accumulation_enabled(bool(value))
            elif key == "accumulation.icons_enabled":
                self._overlay.set_icons_accumulation_enabled(bool(value))
            elif key == "accumulation.windows_enabled":
                self._overlay.set_windows_accumulation_enabled(bool(value))
            elif key == "effects.variable_intensity":
                self._overlay.set_variable_intensity_enabled(bool(value))
            elif key == "effects.snow_dust":
                self._overlay.set_snow_dust_enabled(bool(value))
            elif key == "accumulation.max_height":
                self._overlay.set_max_height(int(value))
            elif key == "accumulation.build_speed":
                self._overlay.set_build_speed(value)
            elif key == "accumulation.melt_speed":
                self._overlay.set_melt_speed(value)
            elif key == "accumulation.diffusion":
                self._overlay.set_diffusion(value)
            elif key == "performance.max_particles":
                self._overlay.set_max_particles(int(value))
            elif key == "performance.target_fps":
                self._overlay.set_target_fps(int(value))
            elif key == "general.autostart":
                self._toggle_autostart(bool(value))
            elif key == "general.start_minimized":
                self._config.set(key, bool(value))
        except Exception as e:
            print(f"[Settings] Error applying {key}: {e}")

    def _toggle_autostart(self, enabled: bool):
        import winreg
        try:
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            app_name = "WinterDesktop"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    if getattr(sys, "frozen", False):
                        cmd = f'"{sys.executable}"'
                    else:
                        exe_path = Path(sys.executable)
                        pythonw = exe_path.with_name("pythonw.exe")
                        runner = str(pythonw if pythonw.exists() else exe_path)
                        script = str(Path(__file__).resolve().parent.parent / "main.py")
                        cmd = f'"{runner}" "{script}"'
                    winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, app_name)
                    except FileNotFoundError:
                        pass
            self._config.set("general.autostart", enabled)
        except Exception as e:
            print(f"[Settings] Autostart error: {e}")

    def sync_from_config(self):
        """Синхронизирует элементы интерфейса с текущим состоянием конфигурации."""
        def set_slider(sld_info, val):
            sld = sld_info["slider"]
            sld.blockSignals(True)
            sld.setValue(val)
            sld.blockSignals(False)
            sld_info["label"].setText(f"{sld.value()}{sld_info['suffix']}")

        def set_spin(spn_info, val):
            spn = spn_info["spin"]
            spn.blockSignals(True)
            spn.setValue(val)
            spn.blockSignals(False)

        def set_check(chk, val):
            chk.blockSignals(True)
            chk.setChecked(bool(val))
            chk.blockSignals(False)

        set_check(self.chk_enabled, self._config.get("enabled", True))
        set_slider(self.sld_intensity, int(round(self._config.get("snowfall.intensity", 0.6) * 100)))
        set_check(self.chk_variable_intensity, self._config.get("effects.variable_intensity", True))
        set_spin(self.spn_size_min, float(self._config.get("snowfall.flake_size_min", 1.5)))
        set_spin(self.spn_size_max, float(self._config.get("snowfall.flake_size_max", 6.0)))
        set_slider(self.sld_speed, int(round(self._config.get("snowfall.fall_speed_multiplier", 1.0) * 100)))
        set_slider(self.sld_wind, int(round(self._config.get("snowfall.wind_strength", 0.3) * 100)))

        self.cmb_wind_dir.blockSignals(True)
        idx = self.cmb_wind_dir.findData(str(self._config.get("snowfall.wind_direction", "random")))
        self.cmb_wind_dir.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_wind_dir.blockSignals(False)

        set_check(self.chk_accum_enabled, self._config.get("accumulation.enabled", True))
        set_check(self.chk_icons_accum_enabled, self._config.get("accumulation.icons_enabled", True))
        set_check(self.chk_windows_accum_enabled, self._config.get("accumulation.windows_enabled", True))
        set_check(self.chk_snow_dust, self._config.get("effects.snow_dust", True))
        set_spin(self.spn_max_height, int(self._config.get("accumulation.max_height", 24)))
        set_slider(self.sld_build, int(round(self._config.get("accumulation.build_speed", 0.5) * 100)))
        set_slider(self.sld_melt, int(round(self._config.get("accumulation.melt_speed", 0.15) * 100)))
        set_slider(self.sld_diffusion, int(round(self._config.get("accumulation.diffusion", 0.12) * 100)))

        set_spin(self.spn_max_particles, int(self._config.get("performance.max_particles", 400)))
        set_spin(self.spn_fps, int(self._config.get("performance.target_fps", 60)))

        set_check(self.chk_autostart, self._config.get("general.autostart", False))
        set_check(self.chk_minimized, self._config.get("general.start_minimized", True))

    def _reset_to_defaults(self):
        defaults = copy.deepcopy(DEFAULT_CONFIG)
        self._pending_changes.clear()
        for section, values in defaults.items():
            if isinstance(values, dict):
                for k, v in values.items():
                    self._config.set(f"{section}.{k}", v)
            else:
                self._config.set(section, values)
        self.sync_from_config()
        self._overlay.set_enabled(defaults["enabled"])
        self._overlay.set_intensity(defaults["snowfall"]["intensity"])
        self._overlay.set_size_range(defaults["snowfall"]["flake_size_min"], defaults["snowfall"]["flake_size_max"])
        self._overlay.set_speed_multiplier(defaults["snowfall"]["fall_speed_multiplier"])
        self._overlay.set_wind_strength(defaults["snowfall"]["wind_strength"])
        self._overlay.set_wind_direction(defaults["snowfall"]["wind_direction"])
        self._overlay.set_accumulation_enabled(defaults["accumulation"]["enabled"])
        self._overlay.set_icons_accumulation_enabled(defaults["accumulation"]["icons_enabled"])
        self._overlay.set_windows_accumulation_enabled(defaults["accumulation"]["windows_enabled"])
        self._overlay.set_variable_intensity_enabled(defaults["effects"]["variable_intensity"])
        self._overlay.set_snow_dust_enabled(defaults["effects"]["snow_dust"])
        self._overlay.set_max_height(defaults["accumulation"]["max_height"])
        self._overlay.set_build_speed(defaults["accumulation"]["build_speed"])
        self._overlay.set_melt_speed(defaults["accumulation"]["melt_speed"])
        self._overlay.set_diffusion(defaults["accumulation"]["diffusion"])
        self._overlay.set_max_particles(defaults["performance"]["max_particles"])
        self._overlay.set_target_fps(defaults["performance"]["target_fps"])
        self._toggle_autostart(defaults["general"]["autostart"])
        self.enabled_changed.emit(bool(defaults["enabled"]))
        self._config.save()

    def showEvent(self, event):
        self.sync_from_config()
        super().showEvent(event)

    def closeEvent(self, event):
        if self._pending_changes:
            self._apply_timer.stop()
            self._apply_pending()
        super().closeEvent(event)
