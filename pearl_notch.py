"""Optional floating notch. All command and audio control remains in Notch."""
import math
import threading
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import QApplication

PINK = "#F81976"
INK = "#221831"
WIDTH = 432
SMALL = 166
TOP = 6


class OutputLevel:
    """Read scalar Windows speaker peaks only while speaking. Never acquire samples."""
    def __init__(self):
        self.level = None
        self.done = threading.Event()
        threading.Thread(target=self.sample, daemon=True).start()

    def sample(self):
        try:
            from jarvis_tools.appvolume import _com
            from pycaw.pycaw import AudioUtilities
            from pycaw.api.endpointvolume import IAudioMeterInformation as Meter
            from comtypes import CLSCTX_ALL
            with _com():
                device = AudioUtilities.GetSpeakers()
                interface = device._dev.Activate(Meter._iid_, CLSCTX_ALL, None)
                meter = interface.QueryInterface(Meter)
                try:
                    while not self.done.wait(.045):
                        self.level = min(1., math.sqrt(max(0, meter.GetPeakValue())) * 1.6)
                finally:
                    del meter, interface, device
        except Exception:
            self.level = None


def sync_meter(panel):
    active = panel.parent().pearl and panel.ui_state == "speaking" and panel.isVisible()
    meter = getattr(panel, "meter", None)
    if active and meter is None:
        panel.meter = OutputLevel()
    elif not active and meter is not None:
        meter.done.set()
        panel.meter = None


def style(n):
    n.logo.setAccessibleName("GWEN – open chat")
    n.logo.setText("" if n.pearl else "GWEN")
    n.entry.setPlaceholderText("Ask Gwen anything…" if n.pearl else "Ask Gwen anything.")
    n.mic.setStyleSheet("QPushButton {background:transparent;border:none;padding:0;color:#75435E;} QPushButton:hover {color:#EF1B76;}" if n.pearl else "")
    n.setStyleSheet(n.classic_style + ("""
        #entry {background:#FFFAFD; border:1px solid #F3C3DB; border-radius:18px;
                padding-left:15px; padding-right:46px; font:14px 'Segoe UI';}
        #entry:focus {border:1.5px solid #FA3986; background:white;}
        #reply {font:500 14px 'Segoe UI'; color:#2B203A;}
        #micpill {background:transparent; border:none; font:600 11px 'Segoe UI'; color:#79566F;}
        #iconbtn, #hidebtn {background:#FFF4F9; border:1px solid #F3D5E6; border-radius:14px;}
        #iconbtn:hover, #hidebtn:hover {background:#FFDCEC; border-color:#FF83B6;}
        #send {border-radius:15px;}
    """ if n.pearl else ""))
    sync_meter(n.body)


def layout(n, progress):
    t = max(0., min(1., progress))
    b = n.body
    b.progress = t
    full = n.expanded
    screen = QApplication.primaryScreen().geometry()
    w = max(SMALL, round(SMALL + (WIDTH - SMALL) * progress))
    row = 51
    if n.transcript.text():
        n.transcript.setGeometry(21, row, WIDTH - 42, 18)
        row += 21
    text_w = WIDTH - 42
    reply_h = max(23, n.reply.heightForWidth(text_w) + 3)
    n.reply.setGeometry(21, row, text_w, reply_h)
    composer = row + reply_h + 10
    h = max(36, round(36 + (composer + 54 - 36) * progress))
    n.setGeometry(screen.x() + (screen.width() - w - 24)//2, screen.y(), w + 24, h + TOP + 13)
    b.setGeometry(12, TOP, w, h)
    y = 4 + round(4 * t)
    n.wave.setGeometry(9, y, 28, 28)
    icon = 25 + round(3*t)
    n.wave.setIconSize(QSize(icon, icon))
    n.logo.setGeometry(38, y, 65, 28)
    n.logo.setText("GWEN" if t == 0 else "")
    n.mini_crest.setGeometry(w - 47, y + 7, 14, 14)
    n.mini_crest.setVisible(not full and t == 0)
    n.dot.setGeometry(w - 28, y + 4, 20, 20)
    n.dot.setVisible(not full)
    n.symbol.setGeometry(WIDTH - 75, 8, 28, 28)
    n.closeButton.setGeometry(WIDTH - 40, 8, 28, 28)
    label_w = min(135, n.mic.fontMetrics().horizontalAdvance(n.mic.text()) + 28)
    n.mic.setGeometry(WIDTH - 77 - label_w, 8, label_w, 28)
    n.entry.setGeometry(12, composer, WIDTH - 24, 42)
    n.send.setGeometry(WIDTH - 48, composer + 6, 30, 30)
    for widget in (n.symbol, n.closeButton, n.mic, n.entry, n.send, n.reply):
        widget.setVisible(full)
    n.transcript.setVisible(full and bool(n.transcript.text()))
    b.update()
    n.update()


def shadow(n):
    p = QPainter(n)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    r = QRectF(n.body.geometry())
    for i in range(10, 0, -1):
        p.setBrush(QColor(52, 11, 49, 2 + (10-i)//2))
        p.drawRoundedRect(r.adjusted(-i*.7, 2-i*.45, i*.7, 3+i*.7), 19+i*.7, 19+i*.7)
    p.end()


def paint(b, crest, flash):
    p = QPainter(b)
    p.setRenderHint(QPainter.Antialiasing)
    w, h, t, phase = b.width(), b.height(), b.progress, b.phase
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(.85, .85, w-1.7, h-1.7), 18+5*t, 18+5*t)
    p.save()
    p.setClipPath(shape)
    bg = QLinearGradient(0, 0, w, h)
    for at, shade in [(0, "#FFE8F3"), (.18, "#FFFFFF"), (.64, "#FFFEFF"), (1, "#FFF0F8")]:
        bg.setColorAt(at, QColor(shade))
    p.fillPath(shape, bg)
    p.setPen(Qt.NoPen)
    for col in range(10):
        for row in range(6):
            radius = 1.5 - .14*col - .16*row
            if radius > .22:
                p.setBrush(QColor(242, 28, 116, 65))
                p.drawEllipse(QPointF(3+5*col+row%2*2.5, h-3-5*row), radius, radius)
    # Web strands anchored just above the right corner.
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(252, 62, 147, 45), .85))
    def point(angle, r):
        return QPointF(w+4-r*math.cos(angle), -5+r*math.sin(angle))
    for i in range(6):
        a = i*math.pi/12
        p.drawLine(point(a,0), point(a,54+20*t))
        for r in (16,32,51,70):
            web = QPainterPath(point(a,r))
            web.quadTo(point(a+.131,r*.84), point(a+.262,r))
            p.drawPath(web)
    # Offset print shadow under the slanted ink lettering.
    p.save()
    p.translate(41, 24+4*t)
    p.shear(-.17, 0)
    font = QFont("Arial Black")
    font.setPixelSize(15)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 1.25)
    letters = QPainterPath()
    letters.addText(0, 0, font, "GWEN")
    p.fillPath(letters.translated(.7, 1.15), QColor("#FF80B5"))
    p.fillPath(letters, QColor(PINK if b.parent().logo.underMouse() else INK))
    p.restore()
    cx, cy = 119 + (WIDTH/2-119)*t, 18+4*t
    if b.ui_state == "thinking":
        p.setPen(Qt.NoPen)
        for i in range(3):
            a = phase + i*math.tau/3
            p.setBrush(QColor("#20CADA" if i == 0 else PINK))
            p.drawEllipse(QPointF(cx+15*math.cos(a), cy+13*math.sin(a)), 1.85, 1.85)
    crest(p, cx, cy, 17+4*t, QColor(PINK), 1.9)
    if t > .75:
        p.setPen(Qt.NoPen)
        if b.mic_active:
            center = QPointF(WIDTH-61, 22)
            glow = QRadialGradient(center, 20+2*math.sin(phase))
            glow.setColorAt(.62, QColor("#94FF338C"))
            glow.setColorAt(1, QColor("#00FF338C"))
            p.fillRect(QRectF(center.x()-23, -1, 46, 46), glow)
        active = b.ui_state in ("speaking","listening")
        meter = getattr(b, "meter", None)
        peak = meter.level if meter else None
        strength = .2 + .8*peak if peak is not None else .8
        count = max(0, min(10, int((b.parent().mic.x()-cx-20)/4.4)))
        for side in (-1,1):
            for i in range(count):
                x = cx + side*(22 + i*4.4)
                height = 2 + (14-i)*strength*(.52+.48*math.sin(phase*2-i*.95)) if active else 2
                p.setBrush(QColor("#31CED9" if active and i>=count-2 else "#FA368A" if active else "#F8B0CF"))
                p.drawRoundedRect(QRectF(x-1.2, cy-height/2, 2.4, height), 1.2, 1.2)
        step_prog = getattr(b, "step_progress", None)
        if step_prog and step_prog[1] > 0:
            bar_w = WIDTH - 42
            ratio = max(0.05, min(1.0, step_prog[0] / step_prog[1]))
            bar_y = 43.0
            p.setBrush(QColor(248, 176, 207, 110))
            p.drawRoundedRect(QRectF(21, bar_y, bar_w, 3.0), 1.5, 1.5)
            prog_grad = QLinearGradient(21, bar_y, 21 + bar_w, bar_y)
            prog_grad.setColorAt(0.0, QColor(PINK))
            prog_grad.setColorAt(1.0, QColor("#31CED9"))
            p.setBrush(prog_grad)
            p.drawRoundedRect(QRectF(21, bar_y, bar_w * ratio, 3.0), 1.5, 1.5)
    p.restore()
    rim = QLinearGradient(0,0,w,h)
    for at, color in [(0,PINK),(.42,"#FF91BC"),(.83,PINK),(1,"#FF78B0")]:
        rim.setColorAt(at,QColor(color))
    p.setPen(QPen(b.flash_color if flash else rim, 1.45))
    p.setBrush(Qt.NoBrush)
    p.drawPath(shape)
    p.end()
