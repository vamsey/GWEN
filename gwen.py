import sys, logging, threading, time
from PySide6.QtCore import Qt, QTimer, Signal, QLockFile
from PySide6.QtGui import QCursor, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QPushButton, QLineEdit
from core import ROOT, listen, speak
from tools_gwen import local
from brain import Brain
import windows_agent
import tool_bridge
import planner
from PySide6.QtWidgets import QMessageBox
from PySide6.QtWidgets import QSystemTrayIcon, QMenu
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
        progress=max(0.,min(1.,(w-150)/280))
        if not self.frost.isNull():
            painter.setOpacity(.34)
            painter.drawPixmap(self.rect(),self.frost)
        painter.setOpacity(1.)
        glass=QLinearGradient(0,0,0,h)
        glass.setColorAt(0,QColor(94,110,134,125))
        glass.setColorAt(.24,QColor(34,44,62,153))
        glass.setColorAt(.83,QColor(16,23,38,168))
        glass.setColorAt(1,QColor(42,54,72,161))
        painter.fillRect(self.rect(),glass)
        if progress:
            painter.fillRect(self.rect(),QColor(8,15,28,int(116*progress)))
        painter.setClipping(False)
        rim=QLinearGradient(0,0,w,h)
        for pos,alpha in [(0,176),(.32,53),(.75,66),(1,157)]:
            rim.setColorAt(pos,QColor(220,241,255,alpha))
        painter.setPen(QPen(rim,1))
        painter.drawPath(shape)
        painter.end()

def mic_icon(active):
    icon=QPixmap(48,48)
    icon.fill(Qt.transparent)
    pen=QPainter(icon)
    pen.setRenderHint(QPainter.Antialiasing)
    pen.scale(2,2)
    pen.setPen(QPen(QColor("#8df4e6" if active else "#ffadc7"),1.8,Qt.SolidLine,Qt.RoundCap))
    pen.drawRoundedRect(QRectF(9,2,6,12),3,3)
    pen.drawArc(QRectF(5,4,14,14),180*16,180*16)
    pen.drawLine(12,18,12,22)
    pen.drawLine(9,22,15,22)
    if not active:
        pen.drawLine(3,3,21,21)
    pen.end()
    return QIcon(icon)

class MicLight(QWidget):
    active=False

    def paintEvent(self,event):
        from PySide6.QtGui import QRadialGradient
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if self.active:
            glow=QRadialGradient(10,10,10)
            glow.setColorAt(0,QColor(58,255,159,145))
            glow.setColorAt(1,QColor(58,255,159,0))
            p.fillRect(self.rect(),glow)
        lens=QRadialGradient(9,8.5,5)
        colors=("#d5ffeb","#53f4ad","#11ae75") if self.active else ("#d3d8e1","#9da7b8","#677183")
        for pos,color in zip((0,.42,1),colors):
            lens.setColorAt(pos,QColor(color))
        p.setBrush(lens)
        p.drawEllipse(QRectF(6.5,6.5,7,7))
        p.end()

class Notch(QWidget):
    status = Signal(str)
    review_requested = Signal(object, object)
    timer_notice = Signal(str)
    task_progress = Signal(str)
    fragment = Signal(str)
    heard = Signal(object)
    answered = Signal(str,str,bool)

    def __init__(self, audio=True):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("GWEN 0.3.1")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("""
            QWidget {color:#f6f5ff; font: 14px 'Segoe UI';}
            #logo {font: 700 12px 'Segoe UI'; letter-spacing:3px;}
            QPushButton {border:none; color:#f6f8ff; font-size:12px; border-radius:12px;}
            QPushButton:hover {background:rgba(255,255,255,30);}
            #entry {background:rgba(5,12,24,95);border:1px solid rgba(237,245,255,57);
                    border-radius:16px;padding-left:14px;padding-right:52px;font-size:15px;}
            #entry:focus {border-color:rgba(164,228,242,170);}
            #send {background:#ffadd3;color:#182536;border-radius:16px;font:bold 19px 'Segoe UI';}
            #send:hover {background:#ffd4e9;}
            #reply {color:#f1f6fc;font-size:14px;}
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
        self.dot=MicLight(self.body)
        self.dot.setGeometry(115,9,20,20)
        self.symbol=QPushButton(self.body)
        self.symbol.setIconSize(QSize(17,17))
        self.symbol.setCursor(Qt.PointingHandCursor)
        self.symbol.clicked.connect(self.toggle)
        self.mic = QPushButton("Starting mic…",self.body)
        self.mic.setGeometry(120,9,157,28)
        self.mic.setStyleSheet("text-align:right;padding-right:5px;color:#e0eaf4;")
        self.mic.clicked.connect(self.toggle)
        self.mic.setToolTip("Turn local voice activation on or off")
        self.closeButton=QPushButton("Turn off notch",self.body)
        self.closeButton.setGeometry(318,9,101,28)
        self.closeButton.setStyleSheet("QPushButton{background:rgba(255,255,255,20);color:#f5dbea;border-radius:14px;} QPushButton:hover{background:rgba(255,130,190,60);}")
        self.closeButton.setToolTip("Hide only the notch. Voice settings stay unchanged.")
        self.closeButton.clicked.connect(self.turn_off_notch)
        self.entry = QLineEdit(self.body,objectName="entry")
        self.entry.setGeometry(14,48,402,46)
        self.entry.setPlaceholderText("Ask Gwen anything…")
        self.entry.returnPressed.connect(self.submit)
        self.send = QPushButton("↑",self.body,objectName="send")
        self.send.setGeometry(377,55,32,32)
        self.send.clicked.connect(self.submit)
        self.reply = QLabel("Try “open settings” or “what time is it?”",self.body,objectName="reply")
        self.transcript = QLabel("",self.body)
        self.transcript.setGeometry(22,100,386,21)
        self.transcript.setStyleSheet("color:#ffc0dc;font-size:12px;")
        self.transcript.setTextFormat(Qt.PlainText)
        self.reply.setGeometry(22,124,386,78)
        self.reply.setWordWrap(True)
        self.reply.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.desktop_stop = threading.Event()
        self.review_requested.connect(self.review)
        self.task_progress.connect(self.show_progress)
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
        self.fragment.connect(self.stream_reply)
        self.timer_notice.connect(lambda text:self.tray.showMessage('GWEN',text))
        self.tray=QSystemTrayIcon(QIcon(str(ASSETS/"gwen.ico")),self)
        self.menu=QMenu(self)
        self.menu.addAction("Open chat",self.chat.reveal)
        self.menu.addAction("Stop desktop task",self.desktop_stop.set)
        self.menu.addAction("Show notch",self.restore_notch)
        self.tray_mic=self.menu.addAction("Microphone",self.toggle)
        self.menu.addSeparator()
        self.menu.addAction("Quit GWEN",self.close)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_clicked)
        if audio:self.tray.show()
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
        self.mute_file=ROOT/".runtime/muted"
        if audio and not self.mute_file.exists():
            self.toggle()
        else:
            self.update_mic("Mic off")

    def display(self,expanded):
        if self.expanded==expanded or (expanded and self.isHidden()):return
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
        lines=self.reply.fontMetrics().boundingRect(0,0,386,1000,Qt.TextWordWrap,self.reply.text()).height()
        top=124 if self.transcript.text() else 109
        self.reply.setGeometry(22,top,386,max(23,lines+3))
        w,h=round(150+280*t),round(38+(top+max(23,lines+3)+15-38)*t)
        self.setGeometry(area.x()+(area.width()-w)//2,area.y(),w,h)
        self.body.setGeometry(0,0,w,h)
        y=3+round(4*t)
        self.wave.setGeometry(13,y,32,32)
        self.logo.setGeometry(49,y,66,32)
        self.symbol.setGeometry(280,y+2,28,28)
        self.symbol.setVisible(self.expanded)
        self.dot.setVisible(not self.expanded)
        for widget in (self.mic,self.closeButton,self.entry,self.send,self.reply,self.transcript):
            widget.setVisible(self.expanded)

    def tray_clicked(self,reason):
        if reason==QSystemTrayIcon.Trigger:
            self.chat.reveal()

    def turn_off_notch(self):
        self.timer.stop()
        self.motion.stop()
        self.expanded=False
        self.shape(0.)
        self.hide()
        self.chat.set_notch_visible(False)

    def restore_notch(self):
        self.show()
        self.raise_()
        self.timer.start()
        self.chat.set_notch_visible(True)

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
        active=text.startswith(("Listening","Transcribing"))
        label="Mic off" if text.startswith("Mic off") else text
        if "unavailable" in label:label="Mic unavailable"
        self.mic.setText(label)
        self.chat.set_mic(text)
        tip="Mute microphone" if active else "Enable microphone"
        self.dot.active=active
        self.dot.update()
        self.dot.setToolTip(text)
        self.tray.setToolTip("GWEN - "+label)
        self.tray_mic.setText(tip)
        self.symbol.setIcon(mic_icon(active))
        self.symbol.setToolTip(tip)
        self.symbol.setAccessibleName(tip)
        self.mic.setToolTip(tip)

    def toggle(self):
        if self.worker and self.worker.is_alive():
            if self.stop.is_set():
                QTimer.singleShot(180,self.retry_mic)
                return
            self.stop.set()
            self.mute_file.touch()
            self.update_mic("Mic off")
            return
        self.mute_file.unlink(missing_ok=True)
        self.update_mic("Starting mic...")
        self.stop=threading.Event()
        stop=self.stop
        self.worker=threading.Thread(target=listen,args=(stop,self.busy,
            lambda text: None if stop.is_set() else self.status.emit(text),
            self.heard.emit),daemon=True)
        self.worker.start()

    def retry_mic(self):
        if self.stop.is_set():
            self.toggle()

    def submit(self):
        text = self.entry.text().strip()
        if text and not self.thinking:
            self.entry.clear()
            self.run_command(text,False)

    def voice(self,text):
        if self.stop.is_set() or self.busy.is_set() or self.thinking:
            return
        in_chat = self.chat.isActiveWindow() and not self.chat.isMinimized()
        if text is None:
            retry="I didn't catch that. Please repeat your command."
            if in_chat:
                self.chat.add(retry)
            else:
                self.display(True)
                self.hold=time.monotonic()+7
                self.transcript.setText("Listening again")
                self.reply.setText(retry)
            return
        if not text:
            if in_chat:return
            self.display(True)
            self.hold = time.monotonic()+7
            self.transcript.setText('Hey Gwen')
            QTimer.singleShot(7100,self.timeout)
            self.reply.setText("Listening…")
        else:
            self.run_command(text,True,chat_only=in_chat or self.isHidden())

    def timeout(self):
        if self.transcript.text()=="Hey Gwen" and time.monotonic() >= self.hold-.5:
            self.reply.setText("Say Hey Gwen to start again.")

    def stream_reply(self,fragment):
        self.chat.stream(fragment)
        if not self.chat_only:
            self.reply.setText(self.chat.partial.text())

    def show_progress(self,text):
        if self.thinking:
            self.chat.input.setPlaceholderText(text)
            if not self.chat_only:
                self.reply.setText(text)

    def review(self,steps,result):
        if self.desktop_stop.is_set():
            result["done"].set()
            return
        parent = self.chat if self.chat_only else self
        box = QMessageBox(parent)
        box.setWindowTitle("GWEN")
        box.setTextFormat(Qt.PlainText)
        box.setText("Approve these actions?")
        box.setStyleSheet("QMessageBox {background:#fff5fa;} QLabel {color:#241a30;} QPushButton {background:#ffe2ef;color:#241a30;padding:8px 18px;border-radius:12px;}")
        box.setInformativeText("\n".join(f"{i}. {step}" for i,step in enumerate(steps,1)))
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        tick=QTimer(box)
        tick.timeout.connect(lambda: box.reject() if self.desktop_stop.is_set() else None)
        tick.start(150)
        expiry=QTimer(box)
        expiry.setSingleShot(True)
        expiry.timeout.connect(box.reject)
        expiry.start(60000)
        result["approved"] = box.exec() == QMessageBox.Yes
        result["done"].set()
        box.deleteLater()

    def approve_plan(self,steps):
        answer={"done":threading.Event(),"approved":False}
        self.review_requested.emit(steps,answer)
        while not answer["done"].wait(.1):
            if self.desktop_stop.is_set():
                return False
        return answer["approved"] and not self.desktop_stop.is_set()

    def run_command(self,text,spoken,*,chat_only=False):
        if self.thinking:
            return
        if self.chat.input.text()==self.suggestion:
            self.chat.input.clear()
        if self.entry.text() == self.suggestion:
            self.entry.clear()
        self.suggestion = None
        self.chat.add(text,True)
        # Only one command runs at a time. Keep its destination through async completion.
        self.chat_only=chat_only
        if chat_only:
            self.display(False)
        else:
            self.display(True)
            self.transcript.setText(self.transcript.fontMetrics().elidedText(
                ("Heard: " if spoken else "You: ")+text,Qt.ElideRight,385))
            self.transcript.setToolTip(text)
            self.shape(self.progress)
        if re.fullmatch(r"(?:(?:open(?: up)?|launch|start|run|bring up|show me) )?(?:the |my )?(?:windows )?(?:calculator|calc)(?: app)?",normalize(text)):
            self.thinking=True
            if not chat_only:self.reply.setText("Checking Calculator...")
            try:os.startfile("calc.exe")
            except OSError:pass
            QTimer.singleShot(1250,lambda:self.verify_calc(spoken))
            return
        self.desktop_stop.clear()
        import agent_tasks
        from task_context import Clarify
        targets=self.brain.targets
        try:
            text=targets.resolve(text)
        except Clarify as exc:
            self.finish(str(exc),"",spoken)
            return
        if agent_tasks.requested(text):
            self.thinking=True
            self.chat.stop_task.setEnabled(True)
            self.show_progress("Planning actions...")
            def run_agent():
                reply=agent_tasks.run(text,self.desktop_stop,self.task_progress.emit,
                                      self.approve_plan,self.timer_notice.emit,targets=targets)
                self.answered.emit(reply,"",spoken)
            threading.Thread(target=run_agent,daemon=True).start()
            return
        import integrations
        box=tool_bridge.registry()
        task=integrations.route(text,box) if box else None
        if task:
            self.thinking=True
            self.show_progress("Working...")
            self.chat.stop_task.setEnabled(task[0]=="routine")
            def run_integration():
                reply=integrations.run(task,box,self.approve_plan,self.timer_notice.emit,
                                       self.desktop_stop,self.task_progress.emit)
                targets.observed(task[0],task[1],report=reply)
                self.answered.emit(reply,"",spoken)
            threading.Thread(target=run_integration,daemon=True).start()
            return
        diagnostic = normalize(text) in ("check permissions","windows diagnostics")
        command = None if planner.requested(text) else tool_bridge.route(text)
        if command or diagnostic:
            self.thinking=True
            self.show_progress("Checking Windows...")
            def run_tool():
                reply=(tool_bridge.diagnostics() if diagnostic else tool_bridge.run(
                    *command,self.approve_plan,self.timer_notice.emit,text))
                if command and command[0]=="window_action" and reply=="Window updated.":
                    targets.observed(*command,report=reply)
                self.answered.emit(reply,"",spoken)
            threading.Thread(target=run_tool,daemon=True).start()
            return
        from jarvis_tools.router import route
        media_plan=route(normalize(text),{"media_control":True,"app_volume":True})
        if media_plan and not planner.requested(text):
            self.thinking=True
            if not chat_only:self.reply.setText("Checking audio...")
            def audio_command():
                from jarvis_tools import media,appvolume
                tool,params=media_plan[0]
                try:
                    handler=media.control if tool=="media_control" else appvolume.control
                    ok,reply=handler(**params)
                    if ok:targets.observed(tool,params,report=reply)
                except Exception as exc:
                    if isinstance(exc,PermissionError) or getattr(exc,"hresult",0)==-2147024891:
                        reply="Windows denied audio access. Quit GWEN from the tray, then try your desktop shortcut."
                    else:
                        reply="I couldn't access the Windows audio session."
                self.answered.emit(reply,"",spoken)
            threading.Thread(target=audio_command,daemon=True).start()
            return
        task = windows_agent.parse(text)
        planning = planner.requested(text)
        if task or planning:
            self.thinking = True
            self.desktop_stop.clear()
            self.chat.stop_task.setEnabled(True)
            self.chat.input.setPlaceholderText("Checking Windows...")
            if not chat_only:self.reply.setText("Checking Windows...")
            def check_windows():
                message = (planner.run(text, self.desktop_stop, self.task_progress.emit, self.approve_plan)
                           if planning else windows_agent.execute(task,self.desktop_stop))
                if not planning and windows_agent.verified(task,message):
                    targets.observed("desktop",{}," ".join(task),message)
                self.answered.emit(message,"",spoken)
            threading.Thread(target=check_windows,daemon=True).start()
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
        self.chat.stop_task.setEnabled(True)
        if not chat_only:self.reply.setText("Thinking...")
        def process():
            try:
                answer,action = self.brain.answer(text,self.fragment.emit,self.approve_plan,self.timer_notice.emit,self.desktop_stop,self.task_progress.emit)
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
        self.chat.stop_task.setEnabled(False)
        self.entry.setReadOnly(False)
        self.send.setEnabled(True)
        if action:
            field=self.chat.input if self.chat_only else self.entry
            if not field.text():
                self.suggestion=action
                field.setText(action)
                field.selectAll()
            else:
                message="Try typing " + action + "."
        self.chat.add(message)
        if not self.chat_only:
            self.reply.setText(message)
            if self.expanded:self.shape(self.progress)
            self.reply.setToolTip(message)
            self.hold = time.monotonic()+max(5,len(message)/14)
        if spoken:
            self.busy.set()
            threading.Thread(target=speak,args=(message,self.busy,self.status.emit),daemon=True).start()

    def closeEvent(self,event):
        self.desktop_stop.set()
        if self.worker:
            self.stop.set()
            self.worker.join(1)
        self.tray.hide()
        self.chat.hide()
        self.calc.hide()
        super().closeEvent(event)
        QApplication.quit()

if __name__ == "__main__":
    logging.basicConfig(filename=str(ROOT/".runtime"/"gwen.log"), level=logging.INFO)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GWEN.Desktop")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(ASSETS/"gwen.ico")))
    lock = QLockFile(str(ROOT/".runtime"/"gwen.lock"))
    if lock.tryLock(0):
        import ai_settings
        restored=ai_settings.restore()
        widget = Notch()
        if not restored:
            widget.tray.showMessage("GWEN is offline","Could not read your saved model key. Replace it in AI mode.")
        widget.show()
        if "--notch-only" not in sys.argv:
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


