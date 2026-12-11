#!/usr/bin/env python3
"""
Минимальный тест: рисуем QPainterPath напрямую vs через particle system
"""

import sys
import ctypes
from ctypes import wintypes
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QFont

sys.path.insert(0, r'h:\WinterDesktop')

from core.particle_system import FlakeShapeGenerator


class PathTestOverlay(QWidget):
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
        hwnd = int(self.winId())
        ctypes.windll.user32.SetWindowLongPtrW(hwnd, -20, 
            ctypes.windll.user32.GetWindowLongPtrW(hwnd, -20) | 
            0x00000020 | 0x08000000 | 0x00000080 | 0x00200000 | 0x02000000)
        
        # Win32 Z-order
        progman = ctypes.windll.user32.FindWindowW("Progman", None)
        if progman:
            ctypes.windll.user32.SendMessageTimeoutW(progman, 0x052C, 0, 0, 0, 1000, None)
            defview = ctypes.windll.user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
            if defview:
                listview = ctypes.windll.user32.FindWindowExW(defview, 0, "SysListView32", None)
                if listview:
                    ctypes.windll.user32.SetWindowPos(int(self.winId()), listview, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        
        # Тестовые пути
        self._paths = {}
        for ftype in range(4):
            self._paths[ftype] = FlakeShapeGenerator.get_path(ftype, 10.0)
            print(f"[Test] Path type {ftype}: elementCount={self._paths[ftype].elementCount()}, isEmpty={self._paths[ftype].isEmpty()}")
        
        self._anim_timer = QTimer()
        self._anim_timer.timeout.connect(self.update)
        self._anim_timer.start(16)
        
        print("[PathTest] Overlay created")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        center_x = self.width() // 2
        center_y = self.height() // 2
        
        # ТЕСТ 1: Красный круг (базовая видимость)
        painter.setBrush(QBrush(QColor(255, 0, 0, 255)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center_x - 30, center_y - 30, 60, 60)
        
        # ТЕСТ 2: QPainterPath прямо в центре (без transform)
        painter.setBrush(QBrush(QColor(0, 255, 0, 255)))
        painter.setPen(Qt.PenStyle.NoPen)
        path = self._paths[1]  # CLASSIC
        print(f"[Paint] Path elementCount={path.elementCount()}, isEmpty={path.isEmpty()}")
        painter.drawPath(path)  # Без transform - в (0,0) левый верхний угол
        
        # ТЕСТ 3: С translate в центр
        painter.save()
        painter.translate(self.width() // 2, self.height() // 2)
        painter.setBrush(QBrush(QColor(0, 0, 255, 255)))
        painter.drawPath(path)
        painter.restore()
        
        # ТЕСТ 4: С scale
        painter.save()
        painter.translate(100, 100)
        painter.scale(2.0, 2.0)
        painter.setBrush(QBrush(QColor(255, 255, 0, 255)))
        painter.drawPath(path)
        painter.restore()
        
        # Инфо
        painter.setPen(QPen(QColor(255, 255, 255, 255), 2))
        painter.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        painter.drawText(20, 30, "TEST 1: RED circle at center")
        painter.drawText(20, 55, "TEST 2: GREEN path at (0,0) - top-left")
        painter.drawText(20, 80, "TEST 3: BLUE path at center (translate)")
        painter.drawText(20, 105, "TEST 4: YELLOW path at (100,100) scale 2x")
        painter.drawText(20, 130, "Check which are visible!")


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
    
    overlay = PathTestOverlay()
    overlay.show()
    print("[PathTest] Overlay shown")
    return app.exec()


if __name__ == "__main__":
    import ctypes
    from ctypes import wintypes
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QFont
    
    # Импорты для теста
    sys.path.insert(0, r'h:\WinterDesktop')
    from core.particle_system import FlakeShapeGenerator
    
    # Win32 функции
    user32 = ctypes.windll.user32
    
    def get_virtual_screen_rect():
        rect = wintypes.RECT()
        rect.left = user32.GetSystemMetrics(76)
        rect.top = user32.GetSystemMetrics(77)
        rect.right = rect.left + user32.GetSystemMetrics(78)
        rect.bottom = rect.top + user32.GetSystemMetrics(79)
        return rect
    
    main()