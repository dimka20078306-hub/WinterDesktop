"""
System Tray Icon для Winter Desktop.
"""

from pathlib import Path

from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from PySide6.QtGui import QIcon, QAction, QPixmap, QPainter, QColor
from PySide6.QtCore import QObject, Signal, Qt


class TrayIcon(QObject):
    """Системный трей с меню управления."""
    
    show_settings_requested = Signal()
    toggle_snow_requested = Signal()
    pause_resume_requested = Signal()
    quit_requested = Signal()
    
    def __init__(self, parent=None, app_icon: QIcon = None):
        super().__init__(parent)
        self._tray = QSystemTrayIcon()
        self._tray.activated.connect(self._on_activated)
        self._setup_menu()
        self._setup_icon(app_icon)

    def _on_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.show_settings_requested.emit()
        
    def _setup_icon(self, app_icon: QIcon = None):
        """????????????? ?????? ????."""
        icon = app_icon if isinstance(app_icon, QIcon) and not app_icon.isNull() else None
        if icon is None:
            icon_path = Path(__file__).resolve().parent.parent / "WinterDesktop.ico"
            if icon_path.exists():
                icon = QIcon(str(icon_path))
        if icon is None or icon.isNull():
            # Fallback: ??????? ???????????, ???? .ico ???????????.
            pixmap = QPixmap(32, 32)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor(255, 255, 255, 220))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(8, 8, 16, 16)
            painter.drawEllipse(14, 2, 4, 4)
            painter.drawEllipse(2, 14, 4, 4)
            painter.drawEllipse(24, 14, 4, 4)
            painter.drawEllipse(8, 2, 4, 4)
            painter.drawEllipse(20, 8, 4, 4)
            painter.end()
            icon = QIcon(pixmap)
        self._tray.setIcon(icon)
        self._tray.setToolTip("Winter Desktop")

    def _setup_menu(self):
        """Создаёт контекстное меню."""
        self._menu = QMenu()
        
        # Открыть настройки
        action_settings = QAction("⚙ Настройки", self._tray)
        action_settings.triggered.connect(self.show_settings_requested.emit)
        self._menu.addAction(action_settings)
        
        self._menu.addSeparator()
        
        # Вкл/Выкл снег
        self._action_toggle = QAction("❄ Выключить снег", self._tray)
        self._action_toggle.triggered.connect(self.toggle_snow_requested.emit)
        self._menu.addAction(self._action_toggle)
        
        # Пауза/Возобновить
        self._action_pause = QAction("⏸ Пауза", self._tray)
        self._action_pause.triggered.connect(self.pause_resume_requested.emit)
        self._menu.addAction(self._action_pause)
        
        self._menu.addSeparator()
        
        # Выход
        action_quit = QAction("❌ Выход", self._tray)
        action_quit.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(action_quit)
        
        self._tray.setContextMenu(self._menu)
        
    def show(self):
        """Показывает иконку в трее."""
        self._tray.show()
        
    def hide(self):
        """Скрывает иконку из трея."""
        self._tray.hide()
        
    def update_snow_state(self, enabled: bool):
        """Обновляет текст действия вкл/выкл снега."""
        self._action_toggle.setText("❄ Выключить снег" if enabled else "❄ Включить снег")
        
    def update_pause_state(self, paused: bool):
        """Обновляет текст действия паузы."""
        self._action_pause.setText("▶ Возобновить" if paused else "⏸ Пауза")
        
    def show_message(self, title: str, message: str, icon=QSystemTrayIcon.MessageIcon.Information, msecs=3000):
        """Показывает всплывающее уведомление."""
        self._tray.showMessage(title, message, icon, msecs)