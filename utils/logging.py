"""
Настройка логирования для GUI приложения (без консоли).
"""

import logging
import os
import sys
from pathlib import Path


def setup_logging(log_file: str = None, level: int = logging.DEBUG):
    """
    Настраивает логирование в файл и (опционально) в консоль.
    """

    if log_file is None:
        if getattr(sys, 'frozen', False):
            appdata = os.environ.get("APPDATA")
            if appdata:
                base_dir = Path(appdata) / "WinterDesktop"
            else:
                base_dir = Path.home() / "AppData" / "Roaming" / "WinterDesktop"
        else:
            base_dir = Path(__file__).parent.parent

        log_file = base_dir / "winter_desktop.log"

    log_file = Path(log_file)
    log_file.parent.mkdir(parents=True, exist_ok=True)

    handlers = []

    # Файловый обработчик
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(level)

    file_formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(file_formatter)
    handlers.append(file_handler)

    # Консольный обработчик (если доступна консоль)
    if sys.stdout and hasattr(sys.stdout, 'fileno'):
        try:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(logging.INFO)
            console_formatter = logging.Formatter('[%(levelname)s] %(message)s')
            console_handler.setFormatter(console_formatter)
            handlers.append(console_handler)
        except Exception:
            pass

    logging.basicConfig(
        level=level,
        handlers=handlers,
        force=True
    )

    # Уменьшаем шум от сторонних библиотек
    logging.getLogger('PySide6').setLevel(logging.WARNING)
    logging.getLogger('shiboken6').setLevel(logging.WARNING)

    return logging.getLogger(__name__)


def get_logger(name: str) -> logging.Logger:
    """Возвращает логгер с заданным именем."""
    return logging.getLogger(name)