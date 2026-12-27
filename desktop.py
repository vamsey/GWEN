from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon, QLinearGradient
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QScrollArea, QGridLayout, QFrame, QApplication)
from tools_gwen import ROOT
from decimal import Decimal, DecimalException
import os, ctypes
import ai_settings

ASSETS = ROOT / "assets"
STYLE = """
QWidget {color:#faf8ff; font:15px 'Segoe UI';}
QPushButton {border:1px solid #50405d; background:#201a30; border-radius:14px; padding:9px 14px;}
QPushButton:hover {background:#49304e; border-color:#ff72ad;}
QPushButton#go {background:#ff579d; color:#190f23; font-weight:700; border:0;}
QPushButton#go:hover {background:#ff92c2;}
QLineEdit {background:rgba(48,23,49,239); border:1px solid #ae507c; padding:14px 19px; border-radius:25px; selection-background-color:#b9397b;}
QLineEdit:focus {border-color:#ff67ab;}
QScrollBar:vertical {width:5px;background:transparent;}
QScrollBar::handle:vertical {background:#644f77;border-radius:2px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
"""
def button(text,slot,name=""):
    b=QPushButton(text,objectName=name)
    b.clicked.connect(slot)
    b.setCursor(Qt.PointingHandCursor)
    return b

from PySide6.QtGui import QRadialGradient, QPainterPath, QPen, QPalette
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QMenu, QGraphicsDropShadowEffect

CHAT_STYLE = """
QWidget {color:#2c2133; font:15px 'Segoe UI';}
QPushButton {border:1px solid rgba(255,255,255,240); background:rgba(255,255,255,163);
    border-radius:18px; padding:0 15px; min-height:36px; font:600 13px 'Segoe UI';}
QPushButton:hover {background:white;color:#bf2267;}
QPushButton:pressed {background:#ffd6ea;}
QPushButton:disabled {color:#a69ba8;}
QPushButton#more {font:700 16px 'Segoe UI';padding:0;width:36px;}
QPushButton#more::menu-indicator {image:none;width:0;height:0;}
QMenu {background:#fffaff; border:1px solid #ecdfea; padding:6px;}
QMenu::item {padding:8px 24px;border-radius:7px;}
QMenu::item:selected {background:#ffe1ee;}
QFrame#bar {background:rgba(255,255,255,133);border-bottom:1px solid white;}
QFrame#composer {background:rgba(255,255,255,223);border:1px solid white;border-radius:31px;}
QLineEdit {background:transparent;border:none;selection-background-color:#c5256d;font-size:16px;}
QPushButton#go {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ff64a4,stop:1 #ce165f);
    color:white;border:0;border-radius:22px;font:600 24px 'Segoe UI'; padding:0;}
QPushButton#go:disabled {background:#e7c5d6;}
QPushButton#go:hover {background:#c81b62;}
QScrollBar:vertical {width:5px;background:transparent;}
QScrollBar::handle:vertical {background:#ce98b5;border-radius:2px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
"""

def lift(widget,blur,dy):
    shadow=QGraphicsDropShadowEffect(widget)
    shadow.setOffset(0,dy)
    shadow.setBlurRadius(blur)
    shadow.setColor(QColor(117,37,87,42))
    widget.setGraphicsEffect(shadow)

class Chat(QWidget):
    def __init__(self,n):
        super().__init__()
        self.n=n
        self.setWindowTitle("GWEN")
        self.setMinimumSize(720,510)
        self.resize(960,660)
        self.setStyleSheet(CHAT_STYLE)
        self.gwen_icon=QIcon(str(ASSETS/"gwen.ico"))
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        header=QFrame(objectName="bar")
        header.setFixedHeight(72)
        nav=QHBoxLayout(header)
        nav.setContentsMargins(26,0,24,0)
        nav.setSpacing(10)
        mark=QLabel()
        mark.setPixmap(self.gwen_icon.pixmap(34,34))
        nav.addWidget(mark)
        logo=QLabel("GWEN")
        logo.setStyleSheet("font:800 17px 'Segoe UI';letter-spacing:3px;")
        nav.addWidget(logo)
        nav.addStretch()
        self.mode=button("Offline",self.choose_mode)
        self.mode.setAccessibleName("AI mode and models")
        nav.addWidget(self.mode)
        self.mic=button("Mic off",n.toggle)
        nav.addWidget(self.mic)
        self.new=button("+  New chat",self.reset)
        nav.addWidget(self.new)
        more=QPushButton("•••",objectName="more")
        more.setAccessibleName("More options")
        more.setCursor(Qt.PointingHandCursor)
        menu=QMenu(more)
        self.notch_button=menu.addAction("Close notch",self.toggle_notch)
        self.stop_task=menu.addAction("Stop desktop task",n.desktop_stop.set)
        self.stop_task.setEnabled(False)
        menu.addAction("Hide chat",self.hide)
        menu.addAction("AI mode and models",self.choose_mode)
        menu.addAction("Check permissions",lambda:self.submit("check permissions"))
        menu.addAction("Connect Spotify",self.spotify_setup)
        menu.addAction("Disconnect Spotify",lambda:self.submit("disconnect spotify"))
        menu.addAction("Chrome setup",self.chrome_setup)
        menu.addAction("Saved memories",lambda:self.submit("list memories"))
        menu.addAction("Routines",lambda:self.submit("list routines"))
        menu.addAction("Show commands",lambda:self.submit("Help"))
        menu.addSeparator()
        menu.addAction("Quit GWEN",n.close)
        more.clicked.connect(lambda:menu.popup(more.mapToGlobal(more.rect().bottomLeft())))
        nav.addWidget(more)
        outer.addWidget(header)
        center=QWidget()
        center.setMaximumWidth(812)
        outer.addWidget(center,1,Qt.AlignHCenter)
        center.setMinimumWidth(660)
        layout=QVBoxLayout(center)
        layout.setContentsMargins(24,10,24,22)
        layout.setSpacing(12)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea,QScrollArea > QWidget > QWidget {background:transparent;}")
        self.scroll.viewport().setAutoFillBackground(False)
        content=QWidget()
        self.feed=QVBoxLayout(content)
        self.feed.setContentsMargins(4,10,8,12)
        self.feed.setSpacing(13)
        self.feed.addStretch()
        self.intro=QWidget()
        hello=QVBoxLayout(self.intro)
        hello.setContentsMargins(0,0,0,0)
        hello.setSpacing(9)
        hero=QLabel()
        hero.setPixmap(self.gwen_icon.pixmap(94,94))
        lift(hero,24,6)
        hello.addWidget(hero,0,Qt.AlignCenter)
        welcome=QLabel("Hey, I'm Gwen.")
        welcome.setStyleSheet("font:700 38px 'Segoe UI';letter-spacing:-1px;")
        hello.addWidget(welcome,0,Qt.AlignCenter)
        self.hint=QLabel()
        self.hint.setStyleSheet("color:#755e75;font-size:16px;")
        hello.addWidget(self.hint,0,Qt.AlignCenter)
        hello.addSpacing(12)
        suggestions=QHBoxLayout()
        suggestions.setSpacing(10)
        self.notch_control=button("Close notch",self.toggle_notch)
        self.mic_control=button("Mute mic",n.toggle)
        suggestions.addWidget(self.notch_control)
        suggestions.addWidget(self.mic_control)
        suggestions.addWidget(button("Show commands",lambda:self.submit("Help")))
        hello.addLayout(suggestions)
        self.feed.addWidget(self.intro,0,Qt.AlignCenter)
        self.feed.addStretch()
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addWidget(self.scroll,1)
        bar=self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _,m:bar.setValue(m))
        composer=QFrame(objectName="composer")
        composer.setFixedHeight(64)
        lift(composer,26,6)
        row=QHBoxLayout(composer)
        row.setContentsMargins(23,0,10,0)
        self.input=QLineEdit()
        self.input.setPlaceholderText("Message Gwen…")
        palette=self.input.palette()
        palette.setColor(QPalette.PlaceholderText,QColor("#917b90"))
        self.input.setPalette(palette)
        self.input.setMaxLength(450)
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input)
        self.send=button("↑",lambda:self.submit(),"go")
        self.send.setAccessibleName("Send message")
        self.send.setFixedSize(44,44)
        row.addWidget(self.send)
        layout.addWidget(composer)
        self.status=QLabel()
        self.status.setStyleSheet("color:#755e75;font:12px 'Segoe UI';")
        layout.addWidget(self.status,0,Qt.AlignCenter)
        self.partial=None
        self.set_mic(n.mic.text())
        self.center=center

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w,h=self.width(),self.height()
        p.fillRect(self.rect(),QColor("#fff8fc"))
        for x,y,size,color in [(.02,.23,.55,"#ffc7e0"),(.99,.86,.6,"#ffb7d9"),(.03,1,.36,"#e2defc"),(.88,.04,.35,"#ebe6ff")]:
            g=QRadialGradient(QPointF(x*w,y*h),size*w)
            c=QColor(color)
            g.setColorAt(0,c)
            c.setAlpha(0)
            g.setColorAt(1,c)
            p.fillRect(self.rect(),g)
        # Fine curved highlights at the edges leave the conversation clear.
        for flip in (False,True):
            p.save()
            if flip:
                p.translate(w,h)
                p.rotate(180)
            for i in range(6):
                curve=QPainterPath(QPointF(-10,h*(.49+i*.05)))
                curve.cubicTo(w*.17,h*.43,w*.05,h*.13,w*(.29+i*.025),-10)
                p.setPen(QPen(QColor(255,255,255,130-i*14),1.1))
                p.drawPath(curve)
            p.restore()
        p.end()

    def set_mic(self,text):
        active=text.startswith(("Listening","Transcribing"))
        self.mic.setText("Mic on" if active else "Mic off")
        self.mic_control.setText("Mute mic" if active else "Enable mic")
        self.mic.setToolTip("Mute microphone" if active else "Enable microphone")
        self.mic.setStyleSheet("color:#147455;" if active else "color:#9d3061;")
        self.hint.setText("Say “Hey Gwen” or type a message." if active else "Type a message or turn on the mic to talk.")
        self.mic_status=text
        cloud=os.getenv("GWEN_PROVIDER") in ai_settings.PROVIDERS
        provider=os.getenv("GWEN_PROVIDER","local")
        label="Online" if cloud else {"ollama":"Ollama","remote":"Remote"}.get(provider,"Offline")
        self.mode.setText(label+"  ▾")
        self.mode.setStyleSheet("background:#ffe2ef;color:#a71758;" if cloud else "")
        models=ai_settings.PROVIDERS[provider][0] if cloud else "Qwen 0.5B"
        self.status.setText(models+"   ·   "+text)

    def spotify_setup(self):
        import re, integrations
        from PySide6.QtWidgets import QInputDialog,QMessageBox
        path=integrations.DATA/"spotify.id"
        if not (integrations.DATA/"spotify.dpapi").exists():
            value,ok=QInputDialog.getText(self,"Spotify sign-in",
                "Create an app at developer.spotify.com/dashboard with redirect URI\n"
                "http://127.0.0.1:8888/callback\nEnter the public Client ID only. Never enter a secret.",
                text=path.read_text() if path.exists() else os.getenv("SPOTIFY_CLIENT_ID",""))
            if not ok:return
            if not re.fullmatch("[a-fA-F0-9]{32}",value.strip()):
                QMessageBox.warning(self,"Spotify","Expected a 32-character Spotify Client ID.")
                return
            path.write_text(value.strip())
        self.submit("connect spotify")

    def chrome_setup(self):
        import integrations
        from PySide6.QtWidgets import QMessageBox
        if not (integrations.EXTENSION/"manifest.json").is_file():
            QMessageBox.warning(self,"Chrome","Run setup_jarvis.py first.")
            return
        if QMessageBox.question(self,"Chrome setup",
                "Jarvis Control can read and change pages on all sites. Install only if you trust it.\n\n"
                "In chrome://extensions enable Developer mode, choose Load unpacked and paste the folder path.\n\n"
                "Copy the path to the clipboard and start the local bridge?") == QMessageBox.Yes:
            QApplication.clipboard().setText(str(integrations.EXTENSION.resolve()))
            (integrations.DATA/"chrome.enabled").touch()
            self.submit("chrome status")

    def choose_mode(self):
        menu=QMenu(self)
        provider=os.getenv("GWEN_PROVIDER","local")
        modes={"local":"Offline    Qwen",**{k:v[0] for k,v in ai_settings.PROVIDERS.items()}}
        for key,label in modes.items():
            action=menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(provider==key)
            action.triggered.connect(lambda checked=False,p=key:self.switch_mode(p!="local",provider=p))
        menu.addSeparator()
        keys=menu.addMenu("API keys")
        for key,(label,_,_,_) in ai_settings.PROVIDERS.items():
            exists=ai_settings.key_path(key).exists()
            keys.addAction(("Replace " if exists else "Save ")+label+" and select...",
                           lambda checked=False,p=key:self.switch_mode(True,True,p))
            if exists:
                keys.addAction("Forget "+label+" key...",lambda checked=False,p=key:self.forget_key(p))
        menu.exec(self.mode.mapToGlobal(self.mode.rect().bottomLeft()))
        menu.deleteLater()

    def switch_mode(self,online,replace=False,provider="groq"):
        from PySide6.QtWidgets import QInputDialog,QMessageBox
        if self.n.thinking:
            QMessageBox.information(self,"GWEN","Wait for the current task to finish.")
            return
        try:
            if online and (replace or not ai_settings.key_path(provider).exists()):
                label,_,_,site=ai_settings.PROVIDERS[provider]
                dialog=QInputDialog(self)
                dialog.setWindowTitle(label)
                dialog.setStyleSheet("QInputDialog {background:#fff5fa;} QLabel,QLineEdit,QPushButton {color:#241a30;} QLineEdit,QPushButton {background:white;padding:8px;}")
                dialog.setLabelText(f"{label} receives up to four prior chat exchanges and planning text. Charges may apply.\n"
                    f"Get a key at {site}\nSave encrypted for this Windows account and select this model.")
                dialog.setTextEchoMode(QLineEdit.Password)
                dialog.setTextValue("")
                if not dialog.exec():
                    dialog.deleteLater()
                    return
                key=dialog.textValue().strip()
                dialog.setTextValue("")
                dialog.deleteLater()
                if self.n.thinking:return
                ai_settings.save(key,provider)
            ai_settings.activate(online,provider=provider)
            self.n.brain.targets.clear()
            self.n.brain.history.clear()
            self.set_mic(self.mic_status)
        except ValueError as exc:
            QMessageBox.warning(self,"GWEN",str(exc))
        except Exception:
            QMessageBox.warning(self,"GWEN","Could not access the saved settings. Try replacing the key.")

    def forget_key(self,provider="groq"):
        from PySide6.QtWidgets import QMessageBox
        if self.n.thinking:return
        active=os.getenv("GWEN_PROVIDER")==provider
        prompt="Remove the saved "+ai_settings.PROVIDERS[provider][0]+" key"
        if QMessageBox.question(self,"GWEN",prompt+(" and switch to Offline?" if active else "?"),
            QMessageBox.Yes|QMessageBox.Cancel,QMessageBox.Cancel)!=QMessageBox.Yes:return
        try:
            if self.n.thinking:return
            if active:
                ai_settings.activate(False)
                self.n.brain.targets.clear()
                self.n.brain.history.clear()
                self.set_mic(self.mic_status)
            ai_settings.key_path(provider).unlink(missing_ok=True)
        except Exception:
            QMessageBox.warning(self,"GWEN","Could not remove the saved key.")

    def stream(self,fragment):
        if self.partial is None:
            self.add("")
            self.partial=self.feed.itemAt(self.feed.count()-1).widget().findChild(QLabel,"message")
            self.send.setEnabled(False)
            self.new.setEnabled(False)
        self.partial.setText(self.partial.text()+fragment)
        self.fit_bubbles()

    def set_notch_visible(self,visible):
        title="Close notch" if visible else "Activate notch"
        self.notch_button.setText(title)
        self.notch_control.setText(title)

    def toggle_notch(self):
        if self.n.isHidden():
            self.n.restore_notch()
        else:
            self.n.turn_off_notch()

    def closeEvent(self,event):
        # The notch owns the assistant's lifetime. Closing chat only hides chat.
        event.ignore()
        self.hide()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def reset(self):
        if self.n.thinking:return
        while self.feed.count()>3:
            self.feed.takeAt(3).widget().deleteLater()
        self.n.brain.targets.clear()
        self.n.brain.history.clear()
        self.input.clear()
        self.n.hide_panel()
        self.feed.setStretch(2,1)
        self.intro.show()
        self.hint.show()

    def add(self,text,user=False):
        if self.partial is not None:
            self.partial.setText(text)
            self.partial=None
            self.fit_bubbles()
            self.send.setEnabled(True)
            self.new.setEnabled(True)
            self.input.setPlaceholderText("Message Gwen.")
            return
        self.feed.setStretch(2,0)
        self.intro.hide()
        self.hint.hide()
        label=QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bubble=QWidget()
        row=QHBoxLayout(bubble)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(0)
        if user:
            style="background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #e73582,stop:1 #c81d67);color:white;border-bottom-right-radius:6px;"
        else:
            style="background:rgba(255,255,255,225);color:#332338;border:1px solid #f1dce9;border-bottom-left-radius:6px;"
        label.setStyleSheet("padding:11px 17px;border-radius:20px;"+style)
        # Reserve a small gutter opposite the author and fit short messages to content.
        if user:row.addStretch()
        if not user:
            avatar=QLabel()
            avatar.setPixmap(self.gwen_icon.pixmap(29,29))
            row.addWidget(avatar,0,Qt.AlignBottom)
            row.addSpacing(9)
        label.setObjectName("message")
        row.addWidget(label)
        if not user:row.addStretch()
        self.feed.addWidget(bubble)
        self.fit_bubbles()
        self.send.setEnabled(not user)
        self.new.setEnabled(not user)
        self.input.setPlaceholderText("Thinking…" if user else "Message Gwen…")
        if self.feed.count()>104:self.feed.takeAt(3).widget().deleteLater()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.center.setFixedWidth(min(812,self.width()-36))
        QTimer.singleShot(0,self.fit_bubbles)

    def fit_bubbles(self):
        width=max(160,int(self.scroll.viewport().width()*.78))
        for i in range(3,self.feed.count()):
            label=self.feed.itemAt(i).widget().findChild(QLabel,"message")
            natural=label.fontMetrics().horizontalAdvance(label.text())+40
            label.setFixedWidth(min(width,natural))

    def submit(self,command=None):
        text=command or self.input.text().strip()
        if text and not self.n.thinking:
            if not command:self.input.clear()
            self.n.run_command(text,False,chat_only=True)

class Calculator(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GWEN Calculator")
        self.setStyleSheet(STYLE+" Calculator{background:#100e20;}")
        grid=QGridLayout(self)
        self.out=QLineEdit("0")
        self.out.setReadOnly(True)
        self.out.setAlignment(Qt.AlignRight)
        self.out.setStyleSheet("font-size:25px;")
        grid.addWidget(self.out,0,0,1,4)
        for i,k in enumerate("C±%÷789×456−123+0.⌫="):
            b=button(k,lambda _,x=k:self.key(x),"go" if k=="=" else "")
            grid.addWidget(b,1+i//4,i%4)
        self.key("C")

    def keyPressEvent(self,e):
        k={Qt.Key_Return:"=",Qt.Key_Enter:"=",Qt.Key_Backspace:"⌫",Qt.Key_Escape:"C"}.get(e.key(),e.text().translate(str.maketrans("*/-","×÷−")))
        if k and k in "0123456789.+−×÷=C⌫%":self.key(k)

    def key(self,k):
        t=self.out.text()
        if k=="C" or t=="Error":
            self.acc=self.op=None
            self.fresh=True
            self.out.setText("0")
            if k=="C":return
            t="0"
        if k in "0123456789.":
            if self.fresh:t="0"
            if k=="." and "." in t:return
            self.out.setText((("" if t=="0" and k!="." else t)+k)[:18])
            self.fresh=False
            return
        if k=="⌫":
            if not self.fresh:self.out.setText(t[:-1] if len(t)>1 and t[:-1]!="-" else "0")
            return
        try:
            x=Decimal(t)
            if k=="±":x=-x
            elif k=="%":x/=100
            else:
                if self.op and not self.fresh:
                    x={"+":Decimal.__add__,"−":Decimal.__sub__,"×":Decimal.__mul__,"÷":Decimal.__truediv__}[self.op](self.acc,x)
                self.acc=x
                self.op=None if k=="=" else k
                self.fresh=True
            self.out.setText(str(x))
        except DecimalException:self.out.setText("Error")

