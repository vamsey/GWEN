import sys, logging, threading, time
from PySide6.QtCore import Qt, QTimer, Signal, QLockFile
from PySide6.QtGui import QCursor, QShortcut, QKeySequence
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QPushButton, QLineEdit
from core import ROOT, listen, speak
from tools_gwen import local
from brain import Brain
import os
if sys.stdout is None:
    sys.stdout = open(os.devnull,"w")
if sys.stderr is None:
    sys.stderr = open(os.devnull,"w")

class Notch(QWidget):
    status = Signal(str)
    heard = Signal(str)
    answered = Signal(str,str,bool)

    def __init__(self, audio=True):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("GWEN 0.2")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("""
            QWidget {color:#f6f5ff; font: 14px 'Segoe UI';}
            #body {background:#0c0c11; border-bottom-left-radius:20px; border-bottom-right-radius:20px;}
            #logo {font: 700 12px 'Segoe UI'; letter-spacing:3px;}
            #wave {color:#bda6ff; font:15px 'Segoe UI Symbol';}
            QPushButton {border:none; color:#bfbccb; font-size:12px; border-radius:10px;}
            QPushButton:hover {background:#302d3d; color:white;}
            #entry {background:#21212b; border:1px solid #393844; border-radius:14px;
                    padding-left:13px; padding-right:50px; font-size:15px;}
            #entry:focus {border-color:#a88af9;}
            #send {background:#c9b4ff; color:#181223; font: bold 20px 'Segoe UI';}
            #send:hover {background:#eadfff;}
            #reply {color:#c6c2d4; font-size:13px;}
        """)
        self.body = QWidget(self,objectName="body")
        self.wave = QLabel("▂▅█▃", self.body,objectName="wave")
        self.logo = QLabel("GWEN",self.body,objectName="logo")
        self.mic = QPushButton("Starting mic…",self.body)
        self.mic.setGeometry(130,7,244,26)
        self.mic.clicked.connect(self.toggle)
        self.mic.setToolTip("Turn local voice activation on or off")
        self.closeButton = QPushButton("✕",self.body)
        self.closeButton.setGeometry(389,6,30,28)
        self.closeButton.setToolTip("Quit GWEN")
        self.closeButton.clicked.connect(self.close)
        self.entry = QLineEdit(self.body,objectName="entry")
        self.entry.setGeometry(14,42,402,46)
        self.entry.setPlaceholderText("Type a command…")
        self.entry.returnPressed.connect(self.submit)
        self.send = QPushButton("↑",self.body,objectName="send")
        self.send.setGeometry(375,49,32,32)
        self.send.clicked.connect(self.submit)
        self.reply = QLabel("Try “open settings” or “what time is it?”",self.body,objectName="reply")
        self.transcript = QLabel("",self.body)
        self.transcript.setGeometry(22,92,388,23)
        self.transcript.setStyleSheet("color:#bda6ff;font-size:12px;")
        self.transcript.setTextFormat(Qt.PlainText)
        self.reply.setGeometry(22,116,386,78)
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
        self.display(False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(90)
        self.esc = QShortcut(QKeySequence("Escape"),self)
        self.esc.activated.connect(self.hide_panel)
        if audio:
            self.toggle()

    def display(self, expanded):
        self.expanded = expanded
        area = QApplication.primaryScreen().geometry()
        w,h = (430,201) if expanded else (142,31)
        self.setGeometry(area.x()+(area.width()-w)//2,area.y(),w,h)
        self.body.setGeometry(0,0,w,h)
        self.logo.setGeometry(70,5 if expanded else 0,60,30)
        self.wave.setGeometry(19,5 if expanded else 0,50,30)
        for widget in (self.mic,self.closeButton,self.entry,self.send,self.reply,self.transcript):
            widget.setVisible(expanded)

    def hide_panel(self):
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
        self.wave.setStyleSheet("color:" + ("#bda6ff" if text.startswith("Listening") else "#85838e"))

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
        if self.entry.text() == self.suggestion:
            self.entry.clear()
        self.suggestion = None
        self.display(True)
        self.transcript.setText(self.transcript.fontMetrics().elidedText(
            ("Heard: " if spoken else "You: ")+text,Qt.ElideRight,384))
        self.transcript.setToolTip(text)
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
        super().closeEvent(event)

if __name__ == "__main__":
    logging.basicConfig(filename=str(ROOT/".runtime"/"gwen.log"), level=logging.INFO)
    app = QApplication(sys.argv)
    lock = QLockFile(str(ROOT/".runtime"/"gwen.lock"))
    if lock.tryLock(0):
        widget = Notch()
        widget.show()
        app.exec()
        lock.unlock()

