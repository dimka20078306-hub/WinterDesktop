#!/usr/bin/env python3
"""
Winter Desktop - Точка входа.
Прозрачный оверлей снегопада на рабочем столе Windows 11.
"""

import sys
import ctypes
from pathlib import Path

# Добавляем корень проекта в путь для импортов
sys.path.insert(0, str(Path(__file__).parent))

# ============================================================
# DPI Awareness - ДОЛЖНО БЫТЬ ПЕРЕД QApplication!
# ============================================================
try:
    # Windows 10 1703+ / Windows 11: Per-Monitor DPI Awareness V2
    ctypes.windll.shcore.SetProcessDpiAwareness(3)  # PROCESS_PER_MONITOR_DPI_AWARE_V2
except Exception:
    try:
        # Fallback: Per-Monitor DPI Aware
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            # Старый способ для совместимости
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_SINGLE_INSTANCE_MUTEX = None


def setup_single_instance() -> bool:
    """
    Проверяет, что только один экземпляр запущен.
    Использует именованный мьютекс.
    Возвращает True если это первый экземпляр, False если уже запущен.
    """
    global _SINGLE_INSTANCE_MUTEX
    mutex_name = "Global\\WinterDesktop_SingleInstance_Mutex"
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    last_error = ctypes.windll.kernel32.GetLastError()

    # ERROR_ALREADY_EXISTS = 183
    if last_error == 183:
        if mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)
        return False

    _SINGLE_INSTANCE_MUTEX = mutex
    return True


def main():
    # Проверка единственного экземпляра
    if not setup_single_instance():
        print("Winter Desktop already running!")
        return 1

    # Импорты после DPI awareness
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt

    # High DPI scaling policy
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # Не закрывать при закрытии настроек
    app.setApplicationName("Winter Desktop")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("WinterDesktop")

    # Настройка логирования
    from utils.logging import setup_logging
    logger = setup_logging()
    logger.info("=" * 50)
    logger.info("Winter Desktop starting...")
    logger.info(f"Python: {sys.version}")
    logger.info(f"Platform: {sys.platform}")

    # Загрузка конфигурации
    from core.config import ConfigManager
    config = ConfigManager()
    logger.info(f"Config loaded: {config.get_all()}")

    # Создание и показ оверлея
    from windows.desktop_overlay import DesktopOverlay

    overlay = DesktopOverlay(config=config)
    overlay.show()

    # App icon (готовый .ico из папки проекта)
    from PySide6.QtGui import QIcon
    icon_path = Path(__file__).resolve().parent / "WinterDesktop.ico"
    app_icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    # System Tray
    from ui.tray_icon import TrayIcon
    tray = TrayIcon(app_icon=app_icon)
    tray.show()

    # Settings Window (ленивая инициализация)
    settings_window = None

    def show_settings():
        nonlocal settings_window
        if settings_window is None:
            from ui.settings_window import SettingsWindow
            settings_window = SettingsWindow(overlay, config=config, app_icon=app_icon)
            settings_window.enabled_changed.connect(tray.update_snow_state)
        settings_window.show()
        settings_window.raise_()
        settings_window.activateWindow()

    def toggle_snow():
        new_state = not bool(config.get("enabled", True))
        overlay.set_enabled(new_state)
        tray.update_snow_state(new_state)
        if settings_window is not None and settings_window.isVisible():
            settings_window.sync_from_config()

    def pause_resume():
        new_paused = not overlay.is_paused()
        overlay.set_paused(new_paused)
        tray.update_pause_state(new_paused)

    def quit_app():
        if settings_window is not None:
            settings_window.close()
        overlay.close()
        tray.hide()
        app.quit()

    # Подключаем сигналы трея
    tray.show_settings_requested.connect(show_settings)
    tray.toggle_snow_requested.connect(toggle_snow)
    tray.pause_resume_requested.connect(pause_resume)
    tray.quit_requested.connect(quit_app)

    # Начальное состояние трея
    tray.update_snow_state(bool(config.get("enabled", True)))
    tray.update_pause_state(False)

    if not config.get("general.start_minimized", True):
        show_settings()

    logger.info("Overlay shown, entering event loop")

    # Запуск event loop
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())