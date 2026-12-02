"""Native Windows shell. Qt owns the window/tray; existing FastAPI owns agent work."""
import json
import logging
import math
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
PROGRAM_STARTED=time.perf_counter()

HOME = Path(__file__).resolve().parents[2]
os.environ.setdefault("VOIDAGENT_HOME", str(HOME))
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disk-cache-size=33554432")
# Keep Qt WebEngine's unstable GPU paint path opt-in. Ollama/model GPU use is separate.
if '--gpu-render' not in sys.argv:
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] += ' --disable-gpu'
from PySide6.QtCore import Qt, QTimer, QUrl, QLockFile, QEvent, qInstallMessageHandler
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient, QIcon, QPixmap, QAction, QKeySequence, QDesktopServices
from PySide6.QtWidgets import QApplication, QMainWindow, QSystemTrayIcon, QMenu, QWidget, QVBoxLayout, QSizeGrip
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage

from voidagent import preferences

DIAGNOSTIC_REVISION = "2026-11-27-stable-render-2"
diagnostics = logging.getLogger("voidagent.native")
qt_message_count = 0


def configure_diagnostics():
    if diagnostics.handlers:
        return
    handler = RotatingFileHandler(HOME / "logs" / "native-render.log", maxBytes=1_000_000,
                                  backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
                                           datefmt="%Y-%m-%dT%H:%M:%S"))
    diagnostics.addHandler(handler)
    diagnostics.setLevel(logging.INFO)
    diagnostics.propagate = False


def record_qt_message(kind, context, message):
    global qt_message_count
    category = str(context.category or "")
    if qt_message_count >= 120 or not any(word in (category + " " + message).lower()
                                            for word in ("webengine", "chromium", "gpu", "compositor", "d3d", "rhi")):
        return
    qt_message_count += 1
    diagnostics.warning("qt type=%s category=%s message=%s", kind.name, category[:60], message[:300])


class Orb(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(160, 160)
        self.phase = 0
        self.state = "idle"
        self.offset = None
        self.art=QPixmap(str(HOME/'frontend'/'assets'/'liquid-mascot.png'))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)

    def tick(self):
        self.phase += 0.05
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.art.isNull():
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            shift=math.sin(self.phase*1.8)*3
            painter.translate(self.width()/2,self.height()/2+shift)
            painter.rotate(math.sin(self.phase)*1.5 if self.state not in {'error','sleeping'} else 0)
            painter.translate(-self.width()/2,-self.height()/2)
            painter.drawPixmap(0,0,self.width(),self.height()-17,self.art)
            painter.setPen(QColor('#d1b4ff'))
            painter.drawText(0,self.height()-16,self.width(),14,Qt.AlignCenter,self.state.capitalize())
            return
        painter.scale(self.width()/160, self.height()/160)
        y = 74+math.sin(self.phase*1.8)*4
        color = QColor("#ff647c" if self.state == "error" else "#b979ff")
        glow = QRadialGradient(80, y, 65)
        glow.setColorAt(0, QColor(164, 75, 255, 110))
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(10, int(y)-65, 140, 140)
        painter.setBrush(QColor("#100b21"))
        painter.setPen(QPen(color, 2))
        painter.drawRoundedRect(42, int(y)-30, 76, 67, 30, 30)
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        height = 3 if self.state == "sleeping" else 14
        painter.drawRoundedRect(59, int(y)-8, 9, height, 4, 4)
        painter.drawRoundedRect(91, int(y)-8, 9, height, 4, 4)
        painter.setPen(QPen(color, 1))
        painter.drawEllipse(30, int(y)+17, 100, 21)
        painter.setPen(QColor("#e8dbff"))
        painter.drawText(0, 151, 160, 14, Qt.AlignCenter, self.state.capitalize())

    def mousePressEvent(self, event):
        self.offset = event.globalPosition().toPoint()-self.pos()

    def mouseMoveEvent(self, event):
        if self.offset is not None:
            self.move(event.globalPosition().toPoint()-self.offset)


class LocalPage(QWebEnginePage):
    def __init__(self, profile, parent, port):
        super().__init__(profile, parent)
        self.port = port

    def javaScriptConsoleMessage(self, level, message, line, source):
        if message.startswith('[native-diag] '):
            diagnostics.info("renderer %s", message[len('[native-diag] '):][:400])
        elif level != QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel:
            diagnostics.warning("js level=%s source=%s line=%s message=%s", level.name,
                                str(source).split('/')[-1][:50], line, message[:250])

    def acceptNavigationRequest(self, url, kind, main):
        if main:
            diagnostics.info("navigation kind=%s url=%s", kind.name, url.toDisplayString()[:160])
        # Agent web research uses Playwright. The desktop shell only hosts our UI.
        if kind==QWebEnginePage.NavigationTypeLinkClicked and url.scheme() in {'http','https'} and url.host() not in {'127.0.0.1','localhost'} and not url.userName():
            QDesktopServices.openUrl(url)
            return False
        return url.host() in {"127.0.0.1", "localhost"} and url.port() == self.port

    def createWindow(self, kind):
        popup=QWebEnginePage(self.profile(),self)
        def open_public(url):
            if url.scheme() in {'http','https'} and url.host() not in {'127.0.0.1','localhost'} and not url.userName():
                QDesktopServices.openUrl(url)
            popup.deleteLater()
        popup.urlChanged.connect(open_public)
        return popup


class Window(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.server = None
        self.owned_server = False
        self.closing = False
        self.diagnostic_instance = '--diagnostic-instance' in sys.argv
        self.port = 8766 if self.diagnostic_instance else 8765
        self.setWindowTitle("VoidAgent Diagnostics" if self.diagnostic_instance else "VoidAgent")
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.resize(1320, 900)
        self.setMinimumSize(760, 540)
        self.setStyleSheet("background:#08060e;color:#f2edff")
        self.view = QWebEngineView()
        self.view.loadFinished.connect(self.loaded)
        self.view.loadStarted.connect(lambda: diagnostics.info("load started"))
        self.view.loadProgress.connect(lambda percent: diagnostics.info("load progress=%s", percent)
                                       if percent in (0, 100) else None)
        self.view.urlChanged.connect(lambda url: diagnostics.info("url %s", url.toDisplayString()[:160]))
        self.profile = QWebEngineProfile("VoidAgentDesktop", self.view)
        suffix = "-diagnostic" if self.diagnostic_instance else ""
        self.profile.setPersistentStoragePath(str(HOME / "data" / ("webview" + suffix)))
        self.profile.setCachePath(str(HOME / "data" / ("webview-cache" + suffix)))
        self.profile.setHttpCacheMaximumSize(32*1024*1024)
        self.page = LocalPage(self.profile, self.view, self.port)
        self.page.renderProcessTerminated.connect(
            lambda status, code: diagnostics.error("renderer terminated status=%s exit_code=%s",
                                                   status.name, code))
        self.page.setBackgroundColor(QColor("#0b0913"))
        self.view.setPage(self.page)
        from voidagent.premium_window import TitleBar
        self.chrome = QWidget()
        layout = QVBoxLayout(self.chrome)
        layout.setContentsMargins(1,1,1,1)
        layout.setSpacing(0)
        self.titlebar = TitleBar(self)
        layout.addWidget(self.titlebar)
        layout.addWidget(self.view, 1)
        self.setCentralWidget(self.chrome)
        self.grip = QSizeGrip(self)
        self.grip.setFixedSize(14,14)
        self.view.setHtml('<html style="background:#0b0913;color:#bc85ff;font-family:Segoe UI"><body><h2 style="margin:20%">VoidAgent · Connecting local brain…</h2></body></html>')
        pixmap = QPixmap(64, 64)
        pixmap.fill(QColor("#160b2a"))
        p = QPainter(pixmap)
        p.setPen(QPen(QColor("#b97aff"), 4))
        p.drawEllipse(8, 8, 48, 48)
        p.drawText(pixmap.rect(), Qt.AlignCenter, "V")
        p.end()
        self.setWindowIcon(QIcon(pixmap))
        icon_path = HOME / "frontend" / "voidagent.ico"
        pixmap.save(str(icon_path), "ICO")
        self.tray = QSystemTrayIcon(QIcon(pixmap), self)
        self.tray.setToolTip("VoidAgent — local Windows agent")
        menu = QMenu()
        menu.addAction("Open VoidAgent", self.restore)
        menu.addAction("Desktop companion", self.toggle_companion)
        menu.addAction("Quit VoidAgent", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.restore() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        self.orb = Orb()
        self.orb.move(app.primaryScreen().availableGeometry().right()-200, 150)
        for shortcut, handler in (("F11", self.fullscreen), ("Ctrl+Q", self.quit), ("Ctrl+L", self.focus_input)):
            action = QAction(self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(handler)
            self.addAction(action)
        self.connection = QTimer(self)
        self.connection.timeout.connect(self.check_ready)
        self.connection.start(400)
        self.backend_error = None
        self.backend_thread = threading.Thread(target=self.start_backend, daemon=True)
        self.backend_thread.start()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.update_companion)
        self.poll.start(500)
        self.protection_alerts_seen = set()
        self.protection_poll = QTimer(self)
        self.protection_poll.timeout.connect(self.check_protection_alerts)
        self.protection_poll.start(8000)
        self.health = QTimer(self)
        self.health.timeout.connect(self.check_page_health)
        self.health.start(2000)
        diagnostics.info("start revision=%s pid=%s port=%s software=%s", DIAGNOSTIC_REVISION,
                         os.getpid(), self.port, '--gpu-render' not in sys.argv)
        from voidagent.premium_window import windows_material
        self.material = windows_material(self)
        material_name = 'window-material-diagnostic.json' if self.diagnostic_instance else 'window-material.json'
        (HOME/'builds'/material_name).write_text(json.dumps(self.material,indent=2),encoding='utf-8')
        if preferences.load(HOME).get('always_on_top'):
            self.setWindowFlag(Qt.WindowStaysOnTopHint,True)

    def nativeEvent(self, event_type, message):
        try:
            from voidagent.premium_window import hit_test
            hit = hit_test(message,self)
            if hit is not None:
                return True,hit
        except Exception:
            pass
        return super().nativeEvent(event_type,message)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if diagnostics.handlers:
            diagnostics.info("resize width=%s height=%s visible=%s", self.width(), self.height(),
                             self.isVisible())
        if hasattr(self,'grip'):
            self.grip.move(self.width()-15,self.height()-15)
            self.grip.raise_()

    def loaded(self, ok):
        diagnostics.info("load finished ok=%s url=%s", ok, self.view.url().toDisplayString()[:160])
        if '--flash-check' in sys.argv and ok and self.diagnostic_instance and self.view.url().port() == self.port:
            QTimer.singleShot(1800, self.start_flash_check)
        if '--window-state-test' in sys.argv and ok and self.diagnostic_instance and self.view.url().port() == self.port:
            QTimer.singleShot(3600, self.start_window_state_test)
        if ok and self.view.url().port() == self.port:
            QTimer.singleShot(15000, self.capture_native_evidence)
        if '--liquid-acceptance' in sys.argv and ok and self.view.url().port()==8765:
            self.restore()
            self.premium_dir=HOME/'builds'/'liquid-native-screens'
            self.premium_dir.mkdir(parents=True,exist_ok=True)
            self.premium_report={'device_pixel_ratio':self.devicePixelRatioF(),'material':self.material,'screens':[],
                                 'window_size':[self.width(),self.height()]}
            QTimer.singleShot(900,lambda:self.view.grab().save(str(self.premium_dir/'00-intro.png')))
            QTimer.singleShot(5000,self.liquid_capture_start)
            return
        if ok and self.view.url().port()==8765:
            self.page.runJavaScript('Boolean(window.premiumReady)',self.record_startup)
        if '--premium-lifecycle' in sys.argv and ok and self.view.url().port()==8765:
            self.restore()
            QTimer.singleShot(4500,self.premium_lifecycle)
            return
        if '--premium-acceptance' in sys.argv and ok and self.view.url().port()==8765:
            self.restore()
            self.premium_dir=HOME/'builds'/'premium-screens'
            self.premium_dir.mkdir(parents=True,exist_ok=True)
            self.premium_report={'device_pixel_ratio':self.devicePixelRatioF(),'material':self.material,'screens':[],
                                 'window_size':[self.width(),self.height()]}
            QTimer.singleShot(1200,lambda:self.view.grab().save(str(self.premium_dir/'00-intro.png')))
            QTimer.singleShot(5500,self.premium_capture_start)
            return
        if '--lifecycle-test' in sys.argv and ok and self.view.url().port() == 8765:
            QTimer.singleShot(1500, self.lifecycle_test)
            return
        if '--acceptance' not in sys.argv or not ok or self.view.url().port() != 8765:
            return
        self.native_test = {"native_window": self.isVisible(), "tray": self.tray.isVisible(),
                            "backend_owned": self.owned_server}
        QTimer.singleShot(700, lambda: self.page.runJavaScript("!!document.querySelector('#intro')", lambda value: self.native_test.update(intro_present=value)))
        QTimer.singleShot(5500, self.acceptance_action)

    def record_startup(self, ready):
        import psutil
        current=psutil.Process()
        children=[]
        for child in current.children(recursive=True):
            try:
                children.append(child.memory_info().rss)
            except psutil.Error:
                pass
        data={'native_page_ready':bool(ready),'entry_to_page_ready_seconds':round(time.perf_counter()-PROGRAM_STARTED,3),
              'window_visible':self.isVisible(),'device_pixel_ratio':self.devicePixelRatioF(),
              'native_process_rss_mib':round(current.memory_info().rss/2**20,1),
              'child_process_rss_mib':round(sum(children)/2**20,1)}
        (HOME/'builds'/'premium-startup.json').write_text(json.dumps(data,indent=2),encoding='utf-8')

    def capture_native_evidence(self):
        if self.isVisible() and not self.isMinimized():
            name = 'native-render-diagnostic.png' if self.diagnostic_instance else 'native-render-after.png'
            path = HOME / 'builds' / name
            if self.view.grab().save(str(path)):
                diagnostics.info("native capture saved=%s", name)

    def start_flash_check(self):
        self.flash_samples = []
        self.flash_timer = QTimer(self)
        self.flash_timer.timeout.connect(self.sample_flash_check)
        self.page.runJavaScript("document.querySelector('#skip-intro')?.click()")
        self.flash_timer.start(250)

    def sample_flash_check(self):
        index = len(self.flash_samples)
        if index == 12:
            self.page.runJavaScript("showView('Cyber Protection')")
        if index == 28:
            self.page.runJavaScript("showView('Browser')")
        pixmap = self.view.grab()
        if index in (0, 16, 32, 47):
            pixmap.save(str(HOME / 'builds' / f'voice-native-{index:02d}.png'))
        frame = pixmap.toImage()
        total = white = 0
        for x in range(10, max(11, frame.width()-10), max(1, frame.width()//12)):
            for y in range(10, max(11, frame.height()-10), max(1, frame.height()//8)):
                color = frame.pixelColor(x, y)
                total += 1
                white += color.red() > 238 and color.green() > 238 and color.blue() > 238
        self.flash_samples.append({'frame': index, 'white_fraction': round(white/max(total, 1), 3),
                                   'size': [frame.width(), frame.height()]})
        if len(self.flash_samples) >= 48:
            self.flash_timer.stop()
            report = {'samples': self.flash_samples, 'white_flash_frames': [s['frame'] for s in self.flash_samples if s['white_fraction'] > .7],
                      'native_view': True, 'pages': ['Home', 'Cyber Protection', 'Browser']}
            (HOME / 'builds' / 'voice-native-flash-check.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
            self.quit()

    def premium_lifecycle(self):
        from PySide6.QtWidgets import QPushButton
        record={'device_pixel_ratio':self.devicePixelRatioF()}
        buttons=self.titlebar.findChildren(QPushButton)
        buttons[3].click()
        record['maximize_button']=self.isMaximized()
        buttons[3].click()
        record['restore_button']=not self.isMaximized()
        buttons[0].click()
        record['compact_button']=self.width()==940 and self.height()==680
        initial_top=bool(self.windowFlags() & Qt.WindowStaysOnTopHint)
        buttons[1].click()
        record['on_top_button']=bool(self.windowFlags() & Qt.WindowStaysOnTopHint)!=initial_top
        buttons[1].click()
        self.premium_lifecycle_record=record
        buttons[2].click()
        QTimer.singleShot(500,self.premium_lifecycle_restore)

    def premium_lifecycle_restore(self):
        self.premium_lifecycle_record['minimize_to_tray']=not self.isVisible()
        self.restore()
        self.resize(1320,900)
        self.titlebar.findChildren(__import__('PySide6.QtWidgets',fromlist=['QPushButton']).QPushButton)[4].click()
        self.premium_lifecycle_record['close_to_tray']=not self.isVisible()
        self.restore()
        self.premium_lifecycle_record['restored_visible']=self.isVisible()
        (HOME/'builds'/'premium-lifecycle.json').write_text(json.dumps(self.premium_lifecycle_record,indent=2),encoding='utf-8')

    def premium_capture_start(self):
        self.capture_views=['Command Center','AI Chat','Live Mascot','Browser Agent','Coding Studio','Cyber Protection',
                            'Gaming Center','File Manager','Task Manager','System Monitor','Memory Center','Brain Center','Activity Logs','Settings']
        self.capture_index=0
        self.premium_next_view()

    def liquid_capture_start(self):
        self.capture_views=['Home','Chat','Browser','Research','Cyber Protection','Gaming Center','Coding Studio','File Manager',
                            'Memory Center','Brain Center','Task Manager','System Monitor','Activity Logs','Settings']
        self.capture_index=0
        self.premium_next_view()

    def premium_next_view(self):
        if self.capture_index>=len(self.capture_views):
            self.resize(940,680)
            self.page.runJavaScript("showView('Command Center');")
            QTimer.singleShot(700,self.premium_compact)
            return
        name=self.capture_views[self.capture_index]
        self.page.runJavaScript("window.__captureReady=''; Promise.resolve(showView("+json.dumps(name)+")).then(()=>window.__captureReady="+json.dumps(name)+")")
        self.capture_waits=0
        QTimer.singleShot(700,self.premium_view_ready)

    def premium_view_ready(self):
        self.page.runJavaScript('window.__captureReady',self.premium_view_result)

    def premium_view_result(self,value):
        name=self.capture_views[self.capture_index]
        if value != name and self.capture_waits<10:
            self.capture_waits+=1
            QTimer.singleShot(500,self.premium_view_ready)
            return
        filename=f'{self.capture_index+1:02d}-{name.lower().replace(" ","-")}.png'
        self.view.grab().save(str(self.premium_dir/filename))
        self.premium_report['screens'].append({'view':name,'ready':value==name,'file':filename})
        self.capture_index+=1
        self.premium_next_view()

    def premium_compact(self):
        if '--liquid-acceptance' in sys.argv:
            self.view.grab().save(str(self.premium_dir/'15-compact.png'))
            self.resize(1320,900)
            self.page.runJavaScript("showView('Home'); JSON.stringify({ready:window.liquidReady,fps:LV.fps,mascot_loaded:document.querySelector('.lv-mascot-stage img')?.naturalWidth||0})",self.liquid_save_report)
            return
        self.view.grab().save(str(self.premium_dir/'15-compact.png'))
        self.resize(1320,900)
        self.page.runJavaScript("newConversation();task('Use calculator_evaluate to calculate 29 * 31.');")
        QTimer.singleShot(10000,self.premium_final_capture)

    def liquid_save_report(self,value):
        self.premium_report['runtime']=json.loads(value) if isinstance(value,str) else value
        (HOME/'builds'/'liquid-native-acceptance.json').write_text(json.dumps(self.premium_report,indent=2),encoding='utf-8')

    def premium_final_capture(self):
        self.view.grab().save(str(self.premium_dir/'16-verified-task.png'))
        self.premium_report['visible']=self.isVisible()
        self.premium_report['minimized']=self.isMinimized()
        self.page.runJavaScript("JSON.stringify({text:document.querySelector('#messages').textContent,state:window.agentState,ready:window.premiumReady,activity:document.querySelector('#tools').textContent})",self.premium_save_report)

    def premium_save_report(self,value):
        self.premium_report['task']=json.loads(value) if isinstance(value,str) else value
        (HOME/'builds'/'premium-native-acceptance.json').write_text(json.dumps(self.premium_report,indent=2),encoding='utf-8')

    def lifecycle_test(self):
        self.toggle_companion()
        self.lifecycle = {'companion_visible':self.orb.isVisible(), 'tray_visible':self.tray.isVisible()}
        self.showMinimized()
        QTimer.singleShot(800, self.lifecycle_restore)

    def start_window_state_test(self):
        self.restore()
        self.window_state_report = {'initial_visible': self.isVisible(),
                                    'initial_size': [self.width(), self.height()]}
        self.fullscreen()
        QTimer.singleShot(500, self.window_state_fullscreen)

    def window_state_fullscreen(self):
        self.window_state_report['fullscreen'] = self.isFullScreen()
        self.window_state_report['fullscreen_size'] = [self.width(), self.height()]
        self.view.grab().save(str(HOME / 'builds' / 'native-fullscreen.png'))
        self.fullscreen()
        self.resize(940, 680)
        QTimer.singleShot(500, self.window_state_windowed)

    def window_state_windowed(self):
        self.window_state_report['windowed'] = not self.isFullScreen()
        self.window_state_report['windowed_size'] = [self.width(), self.height()]
        self.view.grab().save(str(HOME / 'builds' / 'native-windowed-resize.png'))
        (HOME / 'builds' / 'native-window-state.json').write_text(
            json.dumps(self.window_state_report, indent=2), encoding='utf-8')
        QTimer.singleShot(300, self.quit)

    def lifecycle_restore(self):
        self.lifecycle['minimized_to_tray'] = not self.isVisible()
        self.restore()
        self.lifecycle['restored'] = self.isVisible()
        (HOME/'builds'/'lifecycle-acceptance.json').write_text(json.dumps(self.lifecycle,indent=2),encoding='utf-8')
        QTimer.singleShot(500, self.quit)

    def acceptance_action(self):
        self.view.grab().save(str(HOME / 'builds' / 'desktop-acceptance.png'))
        self.page.runJavaScript("task('Use calculator_evaluate to compute 13 * 17.');")
        QTimer.singleShot(12000, self.acceptance_result)

    def acceptance_result(self):
        self.page.runJavaScript("JSON.stringify({title:document.title,text:document.querySelector('#messages').textContent,tools:document.querySelector('#tools').textContent,mascot:window.agentState,sections:document.querySelectorAll('.nav button').length})", self.save_acceptance)

    def save_acceptance(self, value):
        self.native_test.update(json.loads(value) if isinstance(value, str) else value or {})
        self.native_test['verified_calculation'] = '221' in str(value)
        (HOME / 'builds' / 'native-acceptance.json').write_text(json.dumps(self.native_test, indent=2), encoding='utf-8')
        self.view.grab().save(str(HOME / 'builds' / 'desktop-task.png'))

    def start_backend(self):
        import httpx
        import uvicorn
        try:
            try:
                response = httpx.get(f"http://127.0.0.1:{self.port}/api/status", timeout=2)
                if response.is_success and "ollama" in response.json():
                    return
            except Exception:
                pass
            config = uvicorn.Config("voidagent.api.app:app", host="127.0.0.1", port=self.port, log_level="warning")
            self.server = uvicorn.Server(config)
            self.owned_server = True
            self.server.run()
        except Exception as exc:
            self.backend_error = str(exc)
            import traceback
            with (HOME / "logs" / "startup.log").open("a", encoding="utf-8") as log:
                log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Backend startup failed:\n{traceback.format_exc()}\n")

    def check_ready(self):
        import socket
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=.1):
                self.connection.stop()
                self.view.load(QUrl(f"http://127.0.0.1:{self.port}/?native=1"))
        except OSError:
            if self.backend_error:
                self.connection.stop()
                self.view.setHtml("<body style='background:#08060e;color:white'>Backend startup failed. See D:/VoidAgent/logs/startup.log</body>")

    def update_companion(self):
        if self.orb.isVisible():
            self.page.runJavaScript("window.agentState || 'idle'", lambda value: setattr(self.orb, "state", str(value)))

    def check_protection_alerts(self):
        try:
            import httpx
            response = httpx.get(f'http://127.0.0.1:{self.port}/api/protection/monitor', timeout=.4)
            for alert in response.json().get('alerts', []):
                key = (alert.get('sha256'), alert.get('time'))
                if key not in self.protection_alerts_seen:
                    self.protection_alerts_seen.add(key)
                    self.tray.showMessage('VoidAgent · suspicious download',
                        str(alert.get('name', 'File')) + ': ' + '; '.join(alert.get('findings', []))[:200],
                        QSystemTrayIcon.Warning, 10000)
        except Exception:
            pass

    def check_page_health(self):
        if not self.isVisible() or self.view.url().port() != self.port:
            return
        self.page.runJavaScript("JSON.stringify({ready:document.readyState,app:!!document.querySelector('.app'),shown:!!document.querySelector('.app')&&getComputedStyle(document.querySelector('.app')).display!=='none',width:document.querySelector('.app')?.getBoundingClientRect().width||0,children:document.querySelector('.app')?.children.length||0})",
                                lambda value: diagnostics.warning("page health=%s", str(value)[:200])
                                if value and ('\"app\":false' in value or '\"shown\":false' in value or '\"width\":0' in value) else None)

    def toggle_companion(self):
        config = preferences.load(HOME)
        self.orb.resize(config.get("mascot_size", 160), config.get("mascot_size", 160))
        self.orb.setWindowOpacity(config.get("mascot_opacity", .9))
        self.orb.timer.setInterval(200 if config.get("reduced_motion") else 50)
        self.orb.setVisible(not self.orb.isVisible())

    def restore(self):
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized | Qt.WindowActive)
        self.show()
        self.showNormal()
        self.activateWindow()
        self.raise_()
        if os.name == "nt":
            try:
                import ctypes
                hwnd = int(self.winId())
                ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    def focus_input(self):
        self.page.runJavaScript("document.querySelector('#prompt')?.focus()")

    def fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def closeEvent(self, event):
        if not self.closing and preferences.load(HOME).get("minimize_to_tray", True):
            event.ignore()
            self.hide()
        else:
            event.accept()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange:
            diagnostics.info("window state minimized=%s visible=%s", self.isMinimized(), self.isVisible())
        if event.type() == QEvent.WindowStateChange and self.isMinimized() and preferences.load(HOME).get('minimize_to_tray', True):
            QTimer.singleShot(0, self.hide)
        super().changeEvent(event)

    def quit(self):
        diagnostics.info("graceful quit")
        self.closing = True
        if self.owned_server and self.server:
            self.server.should_exit = True
            self.backend_thread.join(timeout=3)
        self.orb.close()
        self.tray.hide()
        self.close()
        # QLockFile owns its lock and releases it via app.aboutToQuit. Removing
        # another instance's live lock breaks single-instance startup.
        if not self.diagnostic_instance:
            for fname in ("window-ready.json", "show-window.request", "show-window.ack"):
                try:
                    (HOME / "data" / fname).unlink(missing_ok=True)
                except OSError:
                    diagnostics.warning("Could not remove launcher signal %s", fname)
        self.app.quit()


def main():
    (HOME / "data").mkdir(exist_ok=True)
    (HOME / "logs").mkdir(exist_ok=True)
    configure_diagnostics()
    qInstallMessageHandler(record_qt_message)
    if sys.stdout is None:
        sys.stdout = (HOME / "logs" / "desktop-stdout.log").open("a", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = (HOME / "logs" / "desktop-stderr.log").open("a", encoding="utf-8")
    app = QApplication(sys.argv)
    app.setApplicationName("VoidAgent")
    app.setQuitOnLastWindowClosed(False)
    lock_name = "desktop-diagnostic.lock" if '--diagnostic-instance' in sys.argv else "desktop.lock"
    lock_file_path = HOME / "data" / lock_name
    if lock_file_path.exists():
        try:
            lines = lock_file_path.read_text(encoding="utf-8").splitlines()
            if lines and lines[0].strip().isdigit():
                owner_pid = int(lines[0].strip())
                import psutil
                if not psutil.pid_exists(owner_pid):
                    lock_file_path.unlink(missing_ok=True)
                    diagnostics.info("Removed stale lockfile for dead process pid=%s", owner_pid)
                else:
                    try:
                        p = psutil.Process(owner_pid)
                        if not p.is_running() or "python" not in (p.name() or "").lower():
                            lock_file_path.unlink(missing_ok=True)
                            diagnostics.info("Removed stale lockfile from non-python process pid=%s", owner_pid)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        lock_file_path.unlink(missing_ok=True)
            else:
                lock_file_path.unlink(missing_ok=True)
        except Exception:
            pass
    lock = QLockFile(str(HOME / "data" / lock_name))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        # Acknowledge running instance and signal window restoration
        token = str(time.time())
        req_path = HOME / "data" / "show-window.request"
        ack_path = HOME / "data" / "show-window.ack"
        try:
            ack_path.unlink(missing_ok=True)
            req_path.write_text(token, encoding="ascii")
        except Exception:
            pass
        for _ in range(25):
            time.sleep(0.1)
            if ack_path.exists():
                try:
                    if ack_path.read_text(encoding="ascii").strip() == token:
                        break
                except Exception:
                    pass
        return
    window = Window(app)
    window.show()
    def service_launcher_requests():
        (HOME / "data" / "window-ready.json").write_text(
            json.dumps({"pid": os.getpid(), "time": time.time(), "visible": window.isVisible()}),
            encoding="utf-8")
        request = HOME / "data" / "show-window.request"
        if request.exists():
            try:
                token = request.read_text(encoding="ascii")
                request.unlink(missing_ok=True)
                window.restore()
                (HOME / "data" / "show-window.ack").write_text(token, encoding="ascii")
                (HOME / "data" / "window-ready.json").write_text(
                    json.dumps({"pid": os.getpid(), "time": time.time(), "visible": window.isVisible()}),
                    encoding="utf-8")
            except OSError:
                diagnostics.exception("Could not restore existing window")
    if not window.diagnostic_instance:
        launcher_timer = QTimer(window)
        launcher_timer.timeout.connect(service_launcher_requests)
        launcher_timer.start(250)
        service_launcher_requests()
    app.aboutToQuit.connect(lock.unlock)
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        message = traceback.format_exc()
        with (HOME / "logs" / "startup.log").open("a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Native startup failed:\n{message}\n")
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message[-1500:], "VoidAgent startup failed", 0x10)
        raise
