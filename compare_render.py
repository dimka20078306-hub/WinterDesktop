#!/usr/bin/env python3
"""
Прямое сравнение отрисовки: тестовый круг vs реальная снежинка в одной точке.
"""

import sys
import ctypes
import random
import math
from ctypes import wintypes
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QFont, QPainterPath

sys.path.insert(0, r'h:\WinterDesktop')

from core.particle_system import ParticleSystem, FlakeType, FlakeShapeGenerator, Snowflake
from core.config import ConfigManager

class CompareOverlay(QWidget):
    def __init__(self):
        super().__init__()
        
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowTransparentForInput |
            Qt.WindowType.WindowDoesNotAcceptFocus |
            Qt.WindowType.WindowStaysOnTopHint
        )
        
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        
        vrect = get_virtual_screen_rect()
        self.setGeometry(vrect.left, vrect.top, vrect.right - vrect.left, vrect.bottom - vrect.top)
        
        self.winId()
        
        # Win32 стили
        hwnd = int(self.winId())
        ctypes.windll.user32.SetWindowLongPtrW(hwnd, -20, 
            ctypes.windll.user32.GetWindowLongPtrW(hwnd, -20) | 
            0x00000020 | 0x08000000 | 0x00000080 | 0x00200000 | 0x02000000)
        
        # Z-order
        progman = ctypes.windll.user32.FindWindowW("Progman", None)
        if progman:
            ctypes.windll.user32.SendMessageTimeoutW(progman, 0x052C, 0, 0, 0, 1000, None)
            defview = ctypes.windll.user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
            if defview:
                listview = ctypes.windll.user32.FindWindowExW(defview, 0, "SysListView32", None)
                if listview:
                    ctypes.windll.user32.SetWindowPos(int(self.winId()), listview, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        
        # ParticleSystem
        self._config = ConfigManager()
        vrect = get_virtual_screen_rect()
        self._particle_system = ParticleSystem(
            QRect(vrect.left, vrect.top, vrect.right - vrect.left, vrect.bottom - vrect.top),
            self._config
        )
        
        self._target_flake = self._particle_system.particles[0] if self._particle_system.particles else None
        
        self._anim_timer = QTimer()
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start(16)
        
        print(f"[Compare] Target flake: type={self._target_flake.flake_type if self._target_flake else 'N/A'}, "
              f"pos=({self._target_flake.x:.1f},{self._target_flake.y:.1f})" if self._target_flake else "[Compare] NO FLAKES!")

    def _on_tick(self):
        if self._target_flake:
            saved_x, saved_y = self._target_flake.x, self._target_flake.y
            self._particle_system.update(0.016)
            self._target_flake.x, self._target_flake.y = saved_x, saved_y
        else:
            self._particle_system.update(0.016)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        if not self._target_flake:
            painter.setPen(QPen(QColor(255, 0, 0, 255), 2))
            painter.drawText(20, 40, "ERROR: No target flake!")
            return
        
        f = self._target_flake
        x, y = f.x, f.y
        size = f.size
        
        # ТЕСТ 1: Яркий тестовый круг в ТОЧКЕ снежинки
        painter.setBrush(QBrush(QColor(255, 0, 0, 255)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(int(x - 20), int(y - 20), 40, 40)
        
        # ТЕСТ 2: Реальная снежинка через ParticleSystem.render()
        self._draw_single_flake(painter, f)
        
        # ТЕСТ 3: Ручная отрисовка через QPainterPath
        path = FlakeShapeGenerator.get_path(f.flake_type, f.size)
        painter.save()
        painter.translate(f.x, f.y)
        painter.rotate(f.rotation)
        scale = f.size / FlakeShapeGenerator.BASE_SIZE
        painter.scale(scale, scale)
        alpha = int(f.base_alpha * 255)
        color = QColor(0, 255, 0, alpha)
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(path)
        painter.restore()
        
        # Информация
        painter.setPen(QPen(QColor(255, 255, 255, 255), 2))
        painter.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        painter.drawText(20, 30, f"TARGET FLAKE: type={f.flake_type}, pos=({f.x:.1f},{f.y:.1f})")
        painter.drawText(20, 55, f"size={f.size:.1f}, alpha={f.base_alpha:.2f}, rotation={f.rotation:.2f}")
        painter.drawText(20, 80, "RED circle = test (should be visible)")
        painter.drawText(20, 100, "GREEN path = manual draw (should be visible)")
        painter.drawText(20, 120, "ParticleSystem.render() = should draw snowflake too")
        painter.drawText(20, 140, "IF RED/GREEN visible but no snowflake -> render() issue")
        painter.drawText(20, 160, "IF nothing visible -> coordinate/overlay issue")
        
        self._particle_system.render(painter)

    def closeEvent(self, event):
        super().closeEvent(event)

    def _draw_single_flake(self, painter, flake):
        """Рисует одну снежинку так же как в ParticleSystem.render()"""
        margin = flake.size + 10
        screen_rect = QRect(0, 0, 1920, 1080)  # приблизительно
        if (flake.x < -margin or flake.x > screen_rect.width() + margin or
            flake.y < -margin or flake.y > screen_rect.height() + margin):
            return
        
        painter.save()
        painter.translate(flake.x, flake.y)
        painter.rotate(flake.rotation)
        
        scale = flake.size / FlakeShapeGenerator.BASE_SIZE
        painter.scale(scale, scale)
        
        alpha = int(flake.base_alpha * 255)
        color = QColor(255, 255, 255, alpha)
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        
        path = FlakeShapeGenerator.get_path(flake.flake_type, flake.size)
        painter.drawPath(path)
        painter.restore()

    def closeEvent(self, event):
        super().closeEvent(event)


def get_virtual_screen_rect():
    rect = wintypes.RECT()
    rect.left = ctypes.windll.user32.GetSystemMetrics(76)
    rect.top = ctypes.windll.user32.GetSystemMetrics(77)
    rect.right = rect.left + ctypes.windll.user32.GetSystemMetrics(78)
    rect.bottom = rect.top + ctypes.windll.user32.GetSystemMetrics(79)
    return rect


def main():
    import ctypes
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    
    app = QApplication(sys.argv)
    app.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    
    overlay = CompareOverlay()
    overlay.show()
    
    print("[Compare] Overlay shown. Check for RED circle and GREEN path!")
    return app.exec()


if __name__ == "__main__":
    import ctypes
    from ctypes import wintypes
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QTimer, QRect
    from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QFont
    
    main()
