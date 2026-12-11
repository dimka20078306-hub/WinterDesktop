"""
Настройка логирования для GUI приложения (без консоли).
"""

import logging
import sys
from pathlib import Path


def setup_logging(log_file: str = None, level: int = logging.DEBUG):
    """
    Настраивает логирование в файл и (опционально) в консоль.
    Для GUI приложения (pythonw.exe) консоль может отсутствовать.
    """
    if log_file is None:
        # Рядом с исполняемым файлом
        base_dir = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent.parent
        log_file = base_dir / "winter_desktop.log"

    handlers = []

    # Файловый обработчик (всегда)
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(level)
    file_formatter = logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(file_formatter)
    handlers.append(file_handler)

    # Консольный обработчик (только если есть консоль)
    if sys.stdout and hasattr(sys.stdout, 'fileno'):
        try:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(logging.INFO)
            console_formatter = logging.Formatter('[%(levelname)s] %(message)s')
            console_handler.setFormatter(console_formatter)
            handlers.append(console_handler)
        except Exception:
            pass

    # Настройка root logger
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