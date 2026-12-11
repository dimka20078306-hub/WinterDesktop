#!/usr/bin/env python3
"""
Тест порядка отрисовки: fillRect vs drawPath
"""

import sys
import ctypes
from ctypes import wintypes
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QFont

sys.path.insert(0, r'h:\WinterDesktop')

from core.particle_system import FlakeShapeGenerator


class RenderOrderTest(QWidget):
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
        
        progman = ctypes.windll.user32.FindWindowW("Progman", None)
        if progman:
            ctypes.windll.user32.SendMessageTimeoutW(progman, 0x052C, 0, 0, 0, 1000, None)
            defview = ctypes.windll.user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
            if defview:
                listview = ctypes.windll.user32.FindWindowExW(defview, 0, "SysListView32", None)
                if listview:
                    ctypes.windll.user32.SetWindowPos(int(self.winId()), listview, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        
        self._test_path = FlakeShapeGenerator.get_path(1, 10.0)
        
        self._anim_timer = QTimer()
        self._anim_timer.timeout.connect(self.update)
        self._anim_timer.start(16)
        
        print("[Test] RenderOrderTest started")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        center_x = self.width() // 2
        center_y = self.height() // 2
        
        # ТЕСТ 1: drawPath БЕЗ fillRect
        painter.setBrush(QBrush(QColor(0, 255, 0, 255)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.save()
        painter.translate(center_x, center_y)
        painter.drawPath(self._test_path)
        painter.restore()
        
        # ТЕСТ 2: fillRect ПЕРЕД drawPath
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(QColor(0, 0, 255, 255)))
        painter.save()
        painter.translate(center_x + 100, center_y)
        painter.drawPath(self._test_path)
        painter.restore()
        
        # ТЕСТ 3: drawPath ПОСЛЕ fillRect
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(QColor(255, 255, 0, 255)))
        painter.save()
        painter.translate(center_x - 100, center_y)
        painter.drawPath(self._test_path)
        painter.restore()
        
        # ТЕСТ 4: Без fillRect
        painter.setBrush(QBrush(QColor(255, 0, 255, 255)))
        painter.save()
        painter.translate(center_x, center_y + 100)
        painter.drawPath(self._test_path)
        painter.restore()
        
        # Легенда
        painter.setPen(QPen(QColor(255, 255, 255, 255), 2))
        painter.setFont(QFont("Arial", 12, QFont.Weight.Bold))
        painter.drawText(20, 30, "GREEN  = NO fillRect (should work)")
        painter.drawText(20, 55, "BLUE   = AFTER fillRect (like main)")
        painter.drawText(20, 80, "YELLOW = AFTER 2nd fillRect")
        painter.drawText(20, 105, "MAGENTA = NO fillRect at all")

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
    
    overlay = RenderOrderTest()
    overlay.show()
    
    print("[Test] RenderOrderTest shown")
    return app.exec()


if __name__ == "__main__":
    import ctypes
    from ctypes import wintypes
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QFont
    
    sys.path.insert(0, r'h:\WinterDesktop')
    from core.particle_system import FlakeShapeGenerator
    
    user32 = ctypes.windll.user32
    
    def get_virtual_screen_rect():
        rect = wintypes.RECT()
        rect.left = user32.GetSystemMetrics(76)
        rect.top = user32.GetSystemMetrics(77)
        rect.right = rect.left + user32.GetSystemMetrics(78)
        rect.bottom = rect.top + user32.GetSystemMetrics(79)
        return rect
    
    main()
