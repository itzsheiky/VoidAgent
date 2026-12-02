"""Native chrome with Windows 11 effects and an opaque fallback."""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QSizeGrip


class TitleBar(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setFixedHeight(42)
        self.setObjectName('nativeTitleBar')
        layout = QHBoxLayout(self)
        layout.setContentsMargins(17,0,0,0)
        label = QLabel('◈   VoidAgent')
        label.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(label)
        layout.addStretch()
        for text, tip, handler in [('◇','Compact window',self.compact),('⌖','Always on top',self.on_top),
                                   ('—','Minimize',window.showMinimized),('□','Maximize / restore',self.maximize),
                                   ('×','Close to tray',window.close)]:
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setFixedSize(46,40)
            button.clicked.connect(handler)
            button.setObjectName('closeButton' if text=='×' else 'titleButton')
            layout.addWidget(button)
        self.setStyleSheet('''#nativeTitleBar{background:#111114;border-bottom:1px solid #252529;}
          QLabel{color:#d4d4dc;font:12px "Segoe UI";background:transparent;}
          QPushButton{background:transparent;border:0;color:#c8c8d2;font:17px "Segoe UI";border-radius:0;}
          QPushButton:hover{background:rgba(255,255,255,15);}#closeButton:hover{background:#b84048;color:white;}''')

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.window.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self,event):
        self.maximize()

    def maximize(self):
        self.window.showNormal() if self.window.isMaximized() else self.window.showMaximized()

    def compact(self):
        self.window.showNormal()
        self.window.resize(940,680)

    def on_top(self):
        from voidagent import preferences
        from voidagent.desktop_app import HOME
        value = not bool(self.window.windowFlags() & Qt.WindowStaysOnTopHint)
        self.window.setWindowFlag(Qt.WindowStaysOnTopHint,value)
        self.window.show()
        preferences.save(HOME,{'always_on_top':value})


def windows_material(window):
    result = {'rounded_corners':False,'mica_requested':False,'fallback':'opaque charcoal surfaces'}
    try:
        hwnd = int(window.winId())
        for name, attribute, value in [('rounded_corners',33,2),('mica_requested',38,2),('dark_frame',20,1)]:
            data = ctypes.c_int(value)
            status = ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attribute, ctypes.byref(data), ctypes.sizeof(data))
            result[name] = status == 0
    except Exception as exc:
        result['error']=str(exc)
    return result


def hit_test(message, window):
    """Return native edge hit tests so resizing remains available without a stock titlebar."""
    if window.isMaximized() or window.isFullScreen():
        return None
    msg = wintypes.MSG.from_address(int(message))
    if msg.message != 0x84:
        return None
    x = ctypes.c_short(msg.lParam & 0xffff).value
    y = ctypes.c_short((msg.lParam >> 16) & 0xffff).value
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(wintypes.HWND(int(window.winId())),ctypes.byref(rect))
    margin = round(7*window.devicePixelRatioF())
    left,right,top,bottom = x<rect.left+margin,x>=rect.right-margin,y<rect.top+margin,y>=rect.bottom-margin
    return 13 if left and top else 14 if right and top else 16 if left and bottom else 17 if right and bottom else 10 if left else 11 if right else 12 if top else 15 if bottom else None
