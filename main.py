#!/usr/bin/env python3
"""
Winter Desktop - Точка входа.
Прозрачный оверлей снегопада на рабочем столе Windows 11.
"""

import sys
import os
from pathlib import Path

# ============================================================
# DPI Awareness - MUST BE SET BEFORE QApplication CREATION!
# This is critical for correct DPI handling on Windows.
# ============================================================
# Set Per-Monitor DPI Awareness V2 using the modern API.
# DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
# This must be called BEFORE QApplication creation.
try:
    import ctypes
    # Windows 10 1703+ / Windows 11: Per-Monitor DPI Awareness V2
    # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
    user32 = ctypes.windll.user32
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
    result = user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    if not result:
        # Fallback to Per-Monitor V1 context (-3)
        DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE = ctypes.c_void_p(-3)
        user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE)
except Exception:
    try:
        # Legacy fallback for older Windows (SetProcessDpiAwareness)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            # Legacy fallback for older Windows
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

_SINGLE_INSTANCE_MUTEX = None


def setup_single_instance() -> bool:
    """Проверяет, что только один экземпляр запущен."""
    global _SINGLE_INSTANCE_MUTEX
    mutex_name = "Global\\WinterDesktop_SingleInstance_Mutex"
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    last_error = ctypes.windll.kernel32.GetLastError()

    if last_error == 183:  # ERROR_ALREADY_EXISTS
        if mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)
        return False

    _SINGLE_INSTANCE_MUTEX = mutex
    return True


def main():
    if not setup_single_instance():
        print("Winter Desktop already running!")
        return 1

    # Импорты Qt - DPI awareness already set above
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt

    # High DPI scaling policy - PassThrough preserves fractional scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Winter Desktop")
    app.setApplicationVersion("1.1.0")
    app.setOrganizationName("WinterDesktop")

    # Настройка логирования
    from utils.logging import setup_logging
    logger = setup_logging()
    logger.info("=" * 50)
    logger.info("Winter Desktop starting...")
    logger.info(f"Python: {sys.version}")
    logger.info(f"Platform: {sys.platform}")

    # Log DPI awareness info using modern context API
    try:
        import ctypes
        u32 = ctypes.windll.user32
        u32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        u32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u32.GetAwarenessFromDpiAwarenessContext.restype = ctypes.c_int
        u32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u32.AreDpiAwarenessContextsEqual.restype = ctypes.c_bool

        ctx = u32.GetThreadDpiAwarenessContext()
        awareness = u32.GetAwarenessFromDpiAwarenessContext(ctx)
        if u32.AreDpiAwarenessContextsEqual(ctx, ctypes.c_void_p(-4)):
            ctx_label = "Per-Monitor V2"
        elif u32.AreDpiAwarenessContextsEqual(ctx, ctypes.c_void_p(-3)):
            ctx_label = "Per-Monitor V1"
        elif u32.AreDpiAwarenessContextsEqual(ctx, ctypes.c_void_p(-2)):
            ctx_label = "System"
        elif u32.AreDpiAwarenessContextsEqual(ctx, ctypes.c_void_p(-1)):
            ctx_label = "Unaware"
        else:
            awareness_names = {0: "Unaware", 1: "System", 2: "Per-Monitor"}
            ctx_label = awareness_names.get(awareness, "Unknown")
        logger.info(f"Process DPI Awareness (modern): {ctx_label} ({awareness}), Thread Context: 0x{ctx:X}")
    except Exception as e:
        logger.warning(f"Could not determine DPI awareness: {e}")
        # Fallback to legacy API
        try:
            awareness = ctypes.c_int()
            ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(awareness))
            awareness_names = {0: "Unaware", 1: "System", 2: "Per-Monitor V1", 3: "Per-Monitor V2"}
            logger.info(f"Process DPI Awareness (legacy): {awareness_names.get(awareness.value, 'Unknown')} ({awareness.value})")
        except Exception:
            pass

    # Log screen info
    from PySide6.QtGui import QGuiApplication
    for i, screen in enumerate(QGuiApplication.screens()):
        geom = screen.geometry()
        avail = screen.availableGeometry()
        logger.info(f"Screen {i}: {screen.name()}, geometry={geom.width()}x{geom.height()}@{geom.x()},{geom.y()}, "
                   f"available={avail.width()}x{avail.height()}@{avail.x()},{avail.y()}, "
                   f"logicalDPI={screen.logicalDotsPerInchX():.0f}, devicePixelRatio={screen.devicePixelRatio():.2f}")

    # Загрузка конфигурации
    from core.config import ConfigManager
    config = ConfigManager()
    logger.info(f"Config loaded: {config.get_all()}")

    # Создание и показ оверлея
    from windows.desktop_overlay import DesktopOverlay

    overlay = DesktopOverlay(config=config)
    overlay.show()

    # App icon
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

    tray.show_settings_requested.connect(show_settings)
    tray.toggle_snow_requested.connect(toggle_snow)
    tray.pause_resume_requested.connect(pause_resume)
    tray.quit_requested.connect(quit_app)

    tray.update_snow_state(bool(config.get("enabled", True)))
    tray.update_pause_state(False)

    if not config.get("general.start_minimized", True):
        show_settings()

    logger.info("Overlay shown, entering event loop")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())