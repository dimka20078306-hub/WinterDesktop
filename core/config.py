"""
Конфигурация приложения - загрузка/сохранение JSON настроек.
"""

import copy
import json
import os
import sys
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

from utils.logging import get_logger

log = get_logger(__name__)


DEFAULT_CONFIG = {
    "version": 1,
    "enabled": True,
    "general": {
        "autostart": False,
        "start_minimized": True,
    },
    "snowfall": {
        "intensity": 0.6,
        "flake_size_min": 1.5,
        "flake_size_max": 6.0,
        "fall_speed_multiplier": 1.0,
        "wind_strength": 0.3,
        "wind_direction": "random",
        "gust_frequency": 0.02,
        "gust_strength": 1.5,
    },
    "accumulation": {
        "enabled": True,
        "icons_enabled": True,
        "windows_enabled": True,
        "max_height": 24,
        "build_speed": 0.5,
        "melt_speed": 0.15,
        "diffusion": 0.12,
    },
    "effects": {
        "turbulence": True,
        "melting": True,
        "drift_formation": True,
        "variable_intensity": True,
        "snow_dust": True,
    },
    "performance": {
        "max_particles": 400,
        "target_fps": 60,
        "collision_check_rate": 30,
    },
}


class ConfigManager:
    """Управление конфигурацией приложения."""

    def __init__(self, config_path: Optional[str] = None):
        if config_path is None:
            if getattr(sys, 'frozen', False):
                appdata = os.environ.get("APPDATA")
                if appdata:
                    base_dir = Path(appdata) / "WinterDesktop"
                else:
                    base_dir = Path.home() / "AppData" / "Roaming" / "WinterDesktop"

                config_path = base_dir / "config.json"

                # Однократно переносим старые настройки из папки EXE.
                legacy_config = Path(sys.executable).parent / "config.json"
                if not Path(config_path).exists() and legacy_config.is_file():
                    try:
                        Path(config_path).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(legacy_config, config_path)
                    except Exception as e:
                        log.warning(f"Could not migrate legacy config: {e}")
            else:
                config_path = Path(__file__).parent.parent / "config.json"

        self._config_path = Path(config_path)
        self._config = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> Dict[str, Any]:
        """Загружает конфигурацию из файла."""
        if self._config_path.exists():
            try:
                with open(self._config_path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                self._config = self._merge_dicts(copy.deepcopy(DEFAULT_CONFIG), loaded)
                log.info(f"Config loaded from {self._config_path}")
            except Exception as e:
                log.error(f"Failed to load config: {e}, using defaults")
                self._config = copy.deepcopy(DEFAULT_CONFIG)
        else:
            log.info("Config file not found, using defaults")
            self.save()

        return self._config

    def save(self) -> bool:
        """Сохраняет конфигурацию в файл."""
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._config_path, 'w', encoding='utf-8') as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)
            log.info(f"Config saved to {self._config_path}")
            return True
        except Exception as e:
            log.error(f"Failed to save config: {e}")
            return False

    def get(self, key: str, default: Any = None) -> Any:
        """Получает значение по точечному ключу."""
        keys = key.split('.')
        value = self._config

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default

        return value

    def set(self, key: str, value: Any) -> bool:
        """Устанавливает значение по точечному ключу."""
        keys = key.split('.')
        target = self._config

        for k in keys[:-1]:
            if k not in target:
                target[k] = {}
            target = target[k]

        target[keys[-1]] = value
        return True

    def update_section(self, section: str, values: Dict[str, Any]) -> bool:
        """Обновляет целую секцию конфигурации."""
        if section not in self._config:
            self._config[section] = {}

        self._config[section].update(values)
        return True

    def get_all(self) -> Dict[str, Any]:
        """Возвращает полную конфигурацию (копию)."""
        return copy.deepcopy(self._config)

    @staticmethod
    def _merge_dicts(base: Dict, override: Dict) -> Dict:
        """Рекурсивно сливает словари."""
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                base[key] = ConfigManager._merge_dicts(base[key], value)
            else:
                base[key] = value

        return base