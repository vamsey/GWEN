from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon, QLinearGradient
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QScrollArea, QGridLayout, QFrame, QApplication)
from tools_gwen import ROOT
from decimal import Decimal, DecimalException
import os, ctypes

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

class Chat(QWidget):
    def __init__(self,n):
        super().__init__()
        self.n=n
        self.setWindowTitle("GWEN")
        self.setMinimumSize(790,510)
        self.resize(1040,650)
        self.wall=QPixmap(str(ASSETS/"city.png"))
        self.setStyleSheet(STYLE)
        outer=QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        side=QFrame()
        side.setFixedWidth(192)
        side.setObjectName("side")
        side.setStyleSheet("#side{background:rgba(12,11,24,237);border-right:1px solid #30273e;}")
        nav=QVBoxLayout(side)
        nav.setContentsMargins(16,28,16,20)
        nav.setSpacing(12)
        logo=QLabel("  G W E N")
        logo.setStyleSheet("font:900 21px 'Segoe UI';")
        nav.addWidget(logo)
        nav.addSpacing(15)
        self.new=button("+   New chat",self.reset,"go")
        nav.addWidget(self.new)
        nav.addWidget(button("Calculator",lambda:self.submit("Open calculator")))
        nav.addWidget(button("Show commands",lambda:self.submit("Help")))
        nav.addStretch()
        self.mic=button("Starting mic",n.toggle)
        nav.addWidget(self.mic)
        self.notch_button=button("Hide chat",self.toggle_panel)
        nav.addWidget(self.notch_button)
        nav.addWidget(button("Quit GWEN",n.close))
        outer.addWidget(side)
        pane=QWidget()
        layout=QVBoxLayout(pane)
        layout.setContentsMargins(28,32,12,30)
        self.status=QLabel()
        self.status.setStyleSheet("color:#ffadcf;font:600 12px 'Segoe UI';")
        layout.addWidget(self.status)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea,QScrollArea > QWidget > QWidget {background:transparent;}")
        self.scroll.viewport().setAutoFillBackground(False)
        content=QWidget()
        self.feed=QVBoxLayout(content)
        self.feed.setContentsMargins(0,8,10,12)
        self.feed.setSpacing(12)
        self.feed.addStretch()
        self.intro=QLabel("Hey, I'm Gwen.")
        self.intro.setStyleSheet("color:#ffe4ef;font:700 36px 'Segoe UI';")
        self.feed.addWidget(self.intro)
        self.hint=QLabel("Say “Hey Gwen” or type a message below.")
        self.hint.setStyleSheet("color:#ffd4e5;")
        self.feed.addWidget(self.hint)
        self.feed.addSpacing(18)
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addWidget(self.scroll,1)
        bar=self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _,m:bar.setValue(m))
        row=QHBoxLayout()
        self.input=QLineEdit()
        self.input.setPlaceholderText("Message Gwen…")
        self.input.setMaxLength(450)
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input)
        self.send=button("Send",lambda:self.submit(),"go")
        self.send.setFixedSize(80,50)
        self.send.setStyleSheet("QPushButton#go{border-radius:25px;background:#ff91c4;} QPushButton#go:hover{background:#ffc1dc;}")
        row.addWidget(self.send)
        layout.addLayout(row)
        outer.addWidget(pane, 6)
        outer.addStretch(4)
        self.set_mic(n.mic.text())
        n.status.connect(self.set_mic)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#100e21"))
        if not self.wall.isNull():
            img=self.wall.scaled(self.size(),Qt.KeepAspectRatioByExpanding,Qt.SmoothTransformation)
            p.drawPixmap(self.width()-img.width(),(self.height()-img.height())//2,img)
        tint=QLinearGradient(0,0,self.width(),0)
        tint.setColorAt(0,QColor("#e00e0c1c"))
        tint.setColorAt(.55,QColor("#bc100e20"))
        tint.setColorAt(.83,QColor("#00100e20"))
        p.fillRect(self.rect(),tint)
        p.end()

    def set_mic(self,text):
        self.status.setText("ON DEVICE    /    "+text)
        self.mic.setText("Mute microphone" if text.startswith(("Listening","Transcribing")) else "Enable mic")

    def toggle_panel(self):
        if self.n.isHidden():
            self.n.restore_notch()
        else:
            self.hide()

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
        while self.feed.count()>4:
            self.feed.takeAt(4).widget().deleteLater()
        self.n.brain.history.clear()
        self.input.clear()
        self.n.hide_panel()
        self.intro.show()
        self.hint.show()

    def add(self,text,user=False):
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
            style="background:#ff9ccb;color:#310e25;border-bottom-right-radius:6px;"
        else:
            style="background:#382038;color:#fff3f9;border:1px solid #754362;border-bottom-left-radius:6px;"
        label.setStyleSheet("padding:11px 17px;border-radius:20px;"+style)
        # Reserve a small gutter opposite the author and fit short messages to content.
        if user:row.addStretch()
        row.addWidget(label)
        if not user:row.addStretch()
        self.feed.addWidget(bubble)
        self.fit_bubbles()
        self.send.setEnabled(not user)
        self.new.setEnabled(not user)
        self.input.setPlaceholderText("Thinking…" if user else "Message Gwen…")
        if self.feed.count()>104:self.feed.takeAt(4).widget().deleteLater()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_bubbles()

    def fit_bubbles(self):
        width=max(160,int(self.scroll.viewport().width()*.86))
        for i in range(4,self.feed.count()):
            label=self.feed.itemAt(i).widget().findChild(QLabel)
            natural=label.fontMetrics().horizontalAdvance(label.text())+40
            label.setFixedWidth(min(width,natural))

    def submit(self,command=None):
        text=command or self.input.text().strip()
        if text and not self.n.thinking:
            if not command:self.input.clear()
            self.n.run_command(text,False)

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

