import sys, logging, threading, time
from PySide6.QtCore import Qt, QTimer, Signal, QLockFile
from PySide6.QtGui import QCursor, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QPushButton, QLineEdit
from core import ROOT, listen, speak
from tools_gwen import local
from brain import Brain
from desktop import Chat, Calculator, ASSETS
from PySide6.QtCore import QVariantAnimation, QEasingCurve, QSize
from PySide6.QtGui import QIcon
from tools_gwen import normalize
import ctypes, re
import os
if sys.stdout is None:
    sys.stdout = open(os.devnull,"w")
if sys.stderr is None:
    sys.stderr = open(os.devnull,"w")

from PySide6.QtGui import QPainter, QPainterPath, QPixmap, QColor, QPen, QLinearGradient
from PySide6.QtCore import QRectF

class GlassPanel(QWidget):
    def __init__(self,parent):
        super().__init__(parent)
        self.art=QPixmap(str(ASSETS/"city.png"))

        self.frost=QPixmap()
        self.wall_key=None
        self.refresh_wallpaper()
        self.wall_timer=QTimer(self)
        self.wall_timer.timeout.connect(self.refresh_wallpaper)
        self.wall_timer.start(15000)

    def refresh_wallpaper(self):
        # Read only the wallpaper. Never capture open windows or save the image.
        path=ctypes.create_unicode_buffer(32768)
        screen=QApplication.primaryScreen().size()
        try:
            if not ctypes.windll.user32.SystemParametersInfoW(115,len(path),path,0):
                raise OSError
            key=(path.value,os.stat(path.value).st_mtime_ns,screen)
        except OSError:
            key=None
        if key==self.wall_key:
            return
        self.wall_key=key
        self.frost=QPixmap()
        if key:
            wall=QPixmap(path.value)
            if not wall.isNull():
                # Map the screen's top center to the corresponding Windows Fill crop.
                scale=max(screen.width()/wall.width(),screen.height()/wall.height())
                crop=QRectF((wall.width()-150/scale)/2,
                            (wall.height()-screen.height()/scale)/2,150/scale,38/scale)
                self.frost=QPixmap(16,4)
                painter=QPainter(self.frost)
                painter.setRenderHint(QPainter.SmoothPixmapTransform)
                painter.drawPixmap(QRectF(0,0,16,4),wall,crop)
                painter.end()
        self.update()

    def paintEvent(self,event):
        w,h=self.width(),self.height()
        painter=QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        shape=QPainterPath()
        shape.addRoundedRect(QRectF(.5,-22,w-1,h+21.5),20,20)
        painter.setClipPath(shape)
        progress=max(0.,min(1.,(h-38)/163))
        if progress<1:
            if not self.frost.isNull():
                painter.setOpacity(.34)
                painter.drawPixmap(self.rect(),self.frost)
            painter.setOpacity(1.)
            glass=QLinearGradient(0,0,0,h)
            glass.setColorAt(0,QColor(125,138,163,89))
            glass.setColorAt(.16,QColor(53,62,79,105))
            glass.setColorAt(.72,QColor(17,21,35,128))
            glass.setColorAt(1,QColor(66,71,95,111))
            painter.fillRect(self.rect(),glass)
        if progress>0:
            painter.setOpacity(progress)
            painter.fillRect(self.rect(),QColor("#100d28"))
            if not self.art.isNull():
                height=w*self.art.height()/self.art.width()
                painter.drawPixmap(QRectF(0,(h-height)*.29,w,height),self.art,QRectF(self.art.rect()))
            shade=QLinearGradient(0,0,w,0)
            for x,color in [(0,"#c5111028"),(.54,"#b5181231"),(.73,"#6a180e33"),(1,"#36180534")]:
                shade.setColorAt(x,QColor(color))
            painter.fillRect(self.rect(),shade)
            sheen=QLinearGradient(0,0,0,h)
            for x,color in [(0,"#93140c28"),(.36,"#262b2045"),(.7,"#00120d24"),(1,"#63160a29")]:
                sheen.setColorAt(x,QColor(color))
            painter.fillRect(self.rect(),sheen)
            painter.setOpacity(1.)
        rim=QLinearGradient(0,0,w,h)
        rim.setColorAt(0,QColor("#65e7f7"))
        rim.setColorAt(.55,QColor("#9676ca"))
        rim.setColorAt(1,QColor("#ff73ac"))
        if progress<1:
            # A neutral specular edge for the compact glass, tinting as it expands.
            edge=QLinearGradient(0,0,w,h)
            for pos,alpha in [(0,220),(.22,85),(.53,48),(.85,125),(1,215)]:
                edge.setColorAt(pos,QColor(239,248,255,alpha))
            painter.setOpacity(1-progress)
            painter.setPen(QPen(edge,1.6))
            painter.drawPath(shape)
        painter.setClipping(False)
        painter.setOpacity(.16+.84*progress)
        painter.setPen(QPen(rim,1))
        painter.drawPath(shape)
        painter.end()

class Notch(QWidget):
    status = Signal(str)
    heard = Signal(str)
    answered = Signal(str,str,bool)

    def __init__(self, audio=True):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("GWEN 0.3.1")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("""
            QWidget {color:#f6f5ff; font: 14px 'Segoe UI';}
            #logo {font: 700 12px 'Segoe UI'; letter-spacing:3px;}
            #wave {color:#65ebe6; font:15px 'Segoe UI Symbol';}
            QPushButton {border:none; color:#f6f0ff; font-size:12px; border-radius:10px;}
            QPushButton:hover {background:rgba(255,255,255,34); color:white;}
            #entry {background:rgba(90,89,120,81); border:1px solid rgba(245,247,255,103); border-radius:14px;
                    padding-left:13px; padding-right:50px; font-size:15px;}
            #entry:focus {border-color:#fa65ae;}
            #send {background:#ff72ac; color:#181223; font: bold 20px 'Segoe UI';}
            #send:hover {background:#ffb4d3;}
            #reply {color:#faf6ff; font-size:13px;}
        """)
        self.body = GlassPanel(self)
        self.wave=QPushButton(self.body)
        self.wave.setIcon(QIcon(str(ASSETS/"gwen.ico")))
        self.wave.setIconSize(QSize(30,30))
        self.wave.setToolTip("Open GWEN chat")
        self.wave.clicked.connect(lambda:self.chat.reveal())
        self.wave.setCursor(Qt.PointingHandCursor)
        self.wave.setStyleSheet("""
            QPushButton {background:transparent; border:0; padding:0; border-radius:16px;}
            QPushButton:hover {background:rgba(255,255,255,42);}
        """)
        self.logo = QPushButton("GWEN",self.body,objectName="logo")
        self.logo.clicked.connect(lambda:self.chat.reveal())
        self.logo.setCursor(Qt.PointingHandCursor)
        self.dot=QLabel("●",self.body)
        self.dot.setStyleSheet("color:#ff559e;")
        self.mic = QPushButton("Starting mic…",self.body)
        self.mic.setGeometry(132,7,172,26)
        self.mic.clicked.connect(self.toggle)
        self.mic.setToolTip("Turn local voice activation on or off")
        self.closeButton = QPushButton("✕",self.body)
        self.closeButton.setGeometry(389,6,30,28)
        self.closeButton.setStyleSheet("background:rgba(14,10,34,150);border-radius:13px;")
        self.closeButton.setToolTip("Quit GWEN")
        self.closeButton.clicked.connect(self.close)
        self.entry = QLineEdit(self.body,objectName="entry")
        self.entry.setGeometry(14,42,273,46)
        self.entry.setPlaceholderText("Type a command…")
        self.entry.returnPressed.connect(self.submit)
        self.send = QPushButton("↑",self.body,objectName="send")
        self.send.setGeometry(246,49,32,32)
        self.send.clicked.connect(self.submit)
        self.reply = QLabel("Try “open settings” or “what time is it?”",self.body,objectName="reply")
        self.transcript = QLabel("",self.body)
        self.transcript.setGeometry(22,92,246,23)
        self.transcript.setStyleSheet("color:#65ebe6;font-size:12px;")
        self.transcript.setTextFormat(Qt.PlainText)
        self.reply.setGeometry(22,116,246,78)
        self.reply.setWordWrap(True)
        self.reply.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.brain = Brain()
        self.suggestion = None
        self.thinking = False
        self.answered.connect(self.finish)
        self.entry.setMaxLength(450)
        self.reply.setTextFormat(Qt.PlainText)
        for button in (self.mic,self.send,self.closeButton):
            button.setCursor(Qt.PointingHandCursor)
        self.worker = None
        self.busy = threading.Event()
        self.hold = 0
        self.ignore_hover = False
        self.status.connect(self.update_mic)
        self.heard.connect(self.voice)
        self.chat=Chat(self)
        self.calc=Calculator()
        self.motion=QVariantAnimation(self)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.shape)
        self.expanded=False
        self.shape(0.)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(90)
        self.esc = QShortcut(QKeySequence("Escape"),self)
        self.esc.activated.connect(self.hide_panel)
        if audio:
            self.toggle()

    def display(self,expanded):
        if self.expanded==expanded:return
        self.expanded=expanded
        self.motion.stop()
        self.motion.setStartValue(self.progress)
        self.motion.setEndValue(float(expanded))
        self.motion.setDuration(265 if expanded else 215)
        self.motion.start()
        self.shape(self.progress)

    def shape(self,t):
        self.progress=t
        area=QApplication.primaryScreen().geometry()
        w,h=round(150+280*t),round(38+163*t)
        self.setGeometry(area.x()+(area.width()-w)//2,area.y(),w,h)
        self.body.setGeometry(0,0,w,h)
        self.wave.setGeometry(13,3,32,32)
        self.logo.setGeometry(49,3,66,32)
        self.dot.setGeometry(119,3,16,32)
        for widget in (self.mic,self.closeButton,self.entry,self.send,self.reply,self.transcript):
            widget.setVisible(self.expanded)

    def hide_panel(self):
        if self.chat.input.text()==self.suggestion:
            self.chat.input.clear()
        if self.entry.text() == self.suggestion:
            self.entry.clear()
        self.suggestion = None
        self.ignore_hover = True
        self.entry.clearFocus()
        self.display(False)

    def check(self):
        if self.geometry().contains(QCursor.pos()):
            if not self.expanded and not self.ignore_hover:
                self.display(True)
            self.hold = max(self.hold,time.monotonic()+.45)
        else:
            self.ignore_hover = False
            if self.expanded and not self.thinking and time.monotonic()>self.hold and not (
                self.entry.hasFocus() and self.isActiveWindow()):
                self.display(False)

    def update_mic(self, text):
        logging.info("Voice status %s",text)
        self.mic.setText(text)
        self.chat.set_mic(text)
        self.dot.setStyleSheet("color:" + ("#65ebe6" if text.startswith("Listening") else "#85838e"))

    def toggle(self):
        if self.worker and self.worker.is_alive():
            self.stop.set()
            self.update_mic("Mic off · Click to enable")
            return
        self.update_mic("Starting mic…")
        self.stop = threading.Event()
        self.worker = threading.Thread(target=listen, args=(self.stop,self.busy,
            self.status.emit,self.heard.emit),daemon=True)
        self.worker.start()

    def submit(self):
        text = self.entry.text().strip()
        if text and not self.thinking:
            self.entry.clear()
            self.run_command(text,False)

    def voice(self,text):
        if self.stop.is_set() or self.busy.is_set() or self.thinking:
            return
        if not text:
            self.display(True)
            self.hold = time.monotonic()+7
            self.transcript.setText('Hey Gwen')
            QTimer.singleShot(7100,self.timeout)
            self.reply.setText("Listening…")
        else:
            self.run_command(text,True)

    def timeout(self):
        if self.transcript.text()=="Hey Gwen" and time.monotonic() >= self.hold-.5:
            self.reply.setText("Say Hey Gwen to start again.")

    def run_command(self,text,spoken):
        if self.thinking:
            return
        if self.chat.input.text()==self.suggestion:
            self.chat.input.clear()
        if self.entry.text() == self.suggestion:
            self.entry.clear()
        self.suggestion = None
        self.chat.add(text,True)
        self.display(True)
        self.transcript.setText(self.transcript.fontMetrics().elidedText(
            ("Heard: " if spoken else "You: ")+text,Qt.ElideRight,244))
        self.transcript.setToolTip(text)
        if re.fullmatch(r"(?:(?:open(?: up)?|launch|start|run|bring up|show me) )?(?:the |my )?(?:windows )?(?:calculator|calc)(?: app)?",normalize(text)):
            self.thinking=True
            self.reply.setText("Checking Calculator...")
            try:os.startfile("calc.exe")
            except OSError:pass
            QTimer.singleShot(1250,lambda:self.verify_calc(spoken))
            return
        try:
            message = local(text)
        except OSError:
            message = "Couldn't open that app. Check that it's installed."
        if message:
            self.finish(message,"",spoken)
            return
        self.thinking = True
        self.entry.setReadOnly(True)
        self.send.setEnabled(False)
        self.reply.setText("Thinking locally...")
        def process():
            try:
                answer,action = self.brain.answer(text)
            except Exception:
                logging.exception("Local model failure")
                answer,action = "Local AI unavailable. Type help for offline shortcuts.",""
            self.answered.emit(answer,action,spoken)
        threading.Thread(target=process,daemon=True).start()

    def verify_calc(self,spoken):
        u=ctypes.windll.user32
        h=u.FindWindowW(None,"Calculator")
        if h and u.IsWindowVisible(h):
            u.ShowWindow(h,9)
            u.SetForegroundWindow(h)
            message="Calculator is open."
        else:
            self.calc.showNormal()
            self.calc.raise_()
            self.calc.activateWindow()
            message="GWEN Calculator is open." if self.calc.isVisible() else "Calculator couldn't open."
        self.finish(message,"",spoken)

    def finish(self,message,action,spoken):
        self.thinking = False
        self.entry.setReadOnly(False)
        self.send.setEnabled(True)
        if action and not self.entry.text():
            self.suggestion = action
            self.entry.setText(action)
            self.entry.selectAll()
        elif action:
            message = "Try typing " + action + "."
        if action and not self.chat.input.text():
            self.chat.input.setText(action)
            self.chat.input.selectAll()
        self.chat.add(message)
        longer=self.reply.fontMetrics().boundingRect(0,0,246,1000,Qt.TextWordWrap,message).height()>76
        self.reply.setGeometry(16,115,398 if longer else 256,80)
        self.reply.setStyleSheet("background:rgba(15,11,35,207);border-radius:10px;padding:3px 6px;" if longer else "padding-left:6px;")
        self.reply.setText(message)
        self.reply.setToolTip(message)
        self.hold = time.monotonic()+max(5,len(message)/14)
        if spoken:
            self.busy.set()
            threading.Thread(target=speak,args=(message,self.busy,self.status.emit),daemon=True).start()

    def closeEvent(self,event):
        if self.worker:
            self.stop.set()
            self.worker.join(1)
        self.chat.hide()
        self.calc.hide()
        super().closeEvent(event)
        QApplication.quit()

if __name__ == "__main__":
    logging.basicConfig(filename=str(ROOT/".runtime"/"gwen.log"), level=logging.INFO)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GWEN.Desktop")
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(ASSETS/"gwen.ico")))
    lock = QLockFile(str(ROOT/".runtime"/"gwen.lock"))
    if lock.tryLock(0):
        widget = Notch()
        widget.show()
        widget.chat.reveal()
        request=ROOT/".runtime/show"
        def restore():
            if request.exists():
                request.unlink(missing_ok=True)
                widget.chat.reveal()
        timer=QTimer()
        timer.timeout.connect(restore)
        timer.start(400)
        app.exec()
        lock.unlock()
    else:
        (ROOT/".runtime/show").touch()


