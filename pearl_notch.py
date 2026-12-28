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
    pal = n.entry.palette()
    pal.setColor(pal.ColorRole.PlaceholderText, QColor("#B9C4DF" if n.pearl else "#9C82A3"))
    n.entry.setPalette(pal)
    n.transcript.setStyleSheet(
        "color:#FFD4E8; font:600 11.5px 'Segoe UI'; background:transparent;"
        if n.pearl
        else "color:#D81E6E; font:600 11.5px 'Segoe UI'; background:transparent;"
    )
    n.mic.setStyleSheet(
        "QPushButton {background:rgba(16,20,36,112);border:1px solid rgba(255,255,255,115);"
        "border-radius:14px;padding:0 10px;color:#F3F6FF;font:600 11px 'Segoe UI';} "
        "QPushButton:hover {background:rgba(30,36,60,152);border-color:rgba(255,255,255,195);color:#FFFFFF;}"
        if n.pearl else ""
    )
    n.setStyleSheet(n.classic_style + ("""
        #logo {color:transparent; background:transparent; border:none;}
        #entry {background:rgba(14,18,34,142); border:1px solid rgba(255,255,255,115); border-radius:19px;
                padding-left:16px; padding-right:46px; font:14px 'Segoe UI'; color:#FFFFFF;
                selection-background-color:#FF3A90; selection-color:#FFFFFF;}
        #entry:focus {border:1.5px solid rgba(255,92,168,225); background:rgba(18,22,42,175);}
        #reply {font:500 13.5px 'Segoe UI'; color:#F5F8FF; background:transparent;}
        #micpill {background:rgba(16,20,36,112); border:1px solid rgba(255,255,255,115);
                  border-radius:14px; font:600 11px 'Segoe UI'; color:#F3F6FF;}
        #iconbtn, #hidebtn {background:rgba(16,20,36,105); border:1px solid rgba(255,255,255,115); border-radius:14px;}
        #iconbtn:hover, #hidebtn:hover {background:rgba(32,38,64,155); border-color:rgba(255,255,255,210);}
        #send {border-radius:15px;
               background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 rgba(255,58,144,238),stop:1 rgba(214,18,104,244));
               border:1px solid rgba(255,255,255,155);}
        #send:hover {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 rgba(255,88,162,248),stop:1 rgba(235,32,122,252));}
    """ if n.pearl else ""))
    sync_meter(n.body)


def layout(n, progress):
    t = max(0., min(1., progress))
    b = n.body
    b.progress = t
    full = n.expanded
    screen = QApplication.primaryScreen().geometry()
    w = max(SMALL, round(SMALL + (WIDTH - SMALL) * progress))
    row = 54
    if n.transcript.text():
        n.transcript.setGeometry(24, row + 3, WIDTH - 48, 20)
        row += 34
    reply_x = 34
    text_w = WIDTH - reply_x - 24
    reply_h = max(23, n.reply.heightForWidth(text_w) + 4)
    n.reply.setGeometry(reply_x, row + 9, text_w, reply_h)
    composer = row + reply_h + 29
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
        p.setBrush(QColor(8, 14, 28, 2 + (10 - i) // 3))
        p.drawRoundedRect(r.adjusted(-i * .65, 2 - i * .35, i * .65, 4 + i * .72), 19 + i * .65, 19 + i * .65)
    p.end()


def paint(b, crest, flash):
    p = QPainter(b)
    p.setRenderHint(QPainter.Antialiasing)
    w, h, t, phase = b.width(), b.height(), b.progress, b.phase
    radius = (h / 2 - 0.9) * (1.0 - t) + 23.0 * t
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(.9, .9, w - 1.8, h - 1.8), radius, radius)

    p.save()
    p.setClipPath(shape)

    # 1. Crystal-clear iOS Liquid Glass base fill (high transparency, subtle cool refraction)
    glass = QLinearGradient(0, 0, 0, h)
    glass.setColorAt(0.0, QColor(255, 255, 255, 48))
    glass.setColorAt(0.32, QColor(235, 246, 255, 18))
    glass.setColorAt(0.72, QColor(220, 236, 255, 12))
    glass.setColorAt(1.0, QColor(255, 255, 255, 34))
    p.fillPath(shape, glass)

    # 2. Subtle chromatic caustic dispersion pools (cyan left, lavender/pink right)
    caustic_l = QRadialGradient(QPointF(w * 0.16, h * 0.92), w * 0.42)
    caustic_l.setColorAt(0.0, QColor(145, 232, 255, 32))
    caustic_l.setColorAt(1.0, QColor(145, 232, 255, 0))
    p.fillPath(shape, caustic_l)

    caustic_r = QRadialGradient(QPointF(w * 0.86, h * 0.95), w * 0.44)
    caustic_r.setColorAt(0.0, QColor(255, 188, 224, 28))
    caustic_r.setColorAt(1.0, QColor(255, 188, 224, 0))
    p.fillPath(shape, caustic_r)

    # 3. Upper curved specular meniscus sheen (the signature Liquid Glass top gloss)
    sheen_h = max(14.0, h * (0.48 - 0.16 * t))
    sheen = QLinearGradient(0, 0, 0, sheen_h)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 118))
    sheen.setColorAt(0.45, QColor(255, 255, 255, 34))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    sheen_path = QPainterPath()
    sheen_path.addRoundedRect(QRectF(2.5, 1.5, w - 5.0, sheen_h), max(8.0, radius - 2), max(8.0, radius - 2))
    p.fillPath(sheen_path, sheen)

    # 4. Soft diagonal lens glint sweeping slowly across the glass
    gx = (w * 0.28) + (w * 0.44) * (0.5 + 0.5 * math.sin(phase * 0.28))
    glint = QRadialGradient(QPointF(gx, h * 0.12), w * 0.28)
    glint.setColorAt(0.0, QColor(255, 255, 255, 62))
    glint.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(shape, glint)

    # 5. Subtle lower inner caustic bounce hugging the bottom edge
    bounce = QLinearGradient(0, h - 10, 0, h)
    bounce.setColorAt(0.0, QColor(255, 255, 255, 0))
    bounce.setColorAt(1.0, QColor(255, 255, 255, 84))
    p.fillRect(QRectF(0, h - 10, w, 10), bounce)

    # 6. Expanded Liquid Glass message UI (header divider, user pill, reply card w/ pink->cyan bar)
    if t > 0.72:
        # Subtle luminous glass hairline under header
        div = QLinearGradient(16, 45, w - 16, 45)
        div.setColorAt(0.0, QColor(255, 255, 255, 0))
        div.setColorAt(0.5, QColor(255, 255, 255, 115))
        div.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(div, 1.0))
        p.drawLine(QPointF(16, 45.5), QPointF(w - 16, 45.5))

        # Sleek user transcript glass pill
        if b.parent().transcript.text():
            tr = b.parent().transcript.geometry()
            pill_w = min(w - 28, max(96, b.parent().transcript.fontMetrics().horizontalAdvance(b.parent().transcript.text()) + 26))
            user_rect = QRectF(14, tr.y() - 3, pill_w, 26)
            user_path = QPainterPath()
            user_path.addRoundedRect(user_rect, 13, 13)
            p.setBrush(QColor(18, 16, 32, 138))
            p.setPen(Qt.NoPen)
            p.drawPath(user_path)
            rose = QLinearGradient(user_rect.left(), user_rect.top(), user_rect.right(), user_rect.bottom())
            rose.setColorAt(0.0, QColor(248, 25, 118, 76))
            rose.setColorAt(1.0, QColor(248, 25, 118, 28))
            p.setBrush(rose)
            p.setPen(QPen(QColor(255, 178, 216, 135), 0.9))
            p.drawPath(user_path)

        # Smoked Liquid Glass GWEN reply card with glowing pink->cyan accent bar
        rg = b.parent().reply.geometry()
        card = QRectF(12, rg.y() - 9, w - 24, rg.height() + 18)
        card_path = QPainterPath()
        card_path.addRoundedRect(card, 15, 15)
        card_bg = QLinearGradient(card.left(), card.top(), card.left(), card.bottom())
        card_bg.setColorAt(0.0, QColor(20, 24, 44, 154))
        card_bg.setColorAt(1.0, QColor(12, 15, 30, 138))
        p.setBrush(card_bg)
        p.setPen(Qt.NoPen)
        p.drawPath(card_path)

        # Card inner top sheen
        card_sheen = QLinearGradient(card.left(), card.top(), card.left(), card.top() + 18)
        card_sheen.setColorAt(0.0, QColor(255, 255, 255, 42))
        card_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.save()
        p.setClipPath(card_path)
        p.fillRect(QRectF(card.left(), card.top(), card.width(), 18), card_sheen)
        p.restore()

        # Card outer glass rim
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 102), 1.0))
        p.drawPath(card_path)

        # Glowing Spider-Gwen vertical pink -> cyan accent bar inside reply card
        accent = QLinearGradient(card.left() + 10, card.top() + 9, card.left() + 10, card.bottom() - 9)
        accent.setColorAt(0.0, QColor("#FF3A90"))
        accent.setColorAt(1.0, QColor("#4EE8F7"))
        p.setPen(Qt.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(card.left() + 10, card.top() + 9, 3.2, max(12.0, card.height() - 18)), 1.6, 1.6)

    # 7. Engraved frosted-glass GWEN wordmark
    p.save()
    p.translate(41, 24 + 4 * t)
    p.shear(-.17, 0)
    font = QFont("Arial Black")
    font.setPixelSize(15)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 1.25)
    letters = QPainterPath()
    letters.addText(0, 0, font, "GWEN")
    p.fillPath(letters.translated(.8, 1.1), QColor(12, 18, 34, 95))
    p.fillPath(letters, QColor(255, 72, 152, 235) if b.parent().logo.underMouse() else QColor(255, 255, 255, 242))
    p.restore()

    cx, cy = 118 + (WIDTH / 2 - 118) * t, 18 + 4 * t
    if b.ui_state == "thinking":
        p.setPen(Qt.NoPen)
        for i in range(3):
            a = phase + i * math.tau / 3
            p.setBrush(QColor("#5EEAF6" if i == 0 else "#FFFFFF"))
            p.drawEllipse(QPointF(cx + 15 * math.cos(a), cy + 13 * math.sin(a)), 1.9, 1.9)

    if t > 0.05:
        crest(p, cx, cy, 18 + 5 * t, QColor(255, 255, 255, 240))

    if t > .75:
        p.setPen(Qt.NoPen)
        if b.mic_active:
            center = QPointF(WIDTH - 61, 22)
            glow = QRadialGradient(center, 20 + 2 * math.sin(phase))
            glow.setColorAt(.58, QColor(255, 255, 255, 130))
            glow.setColorAt(1, QColor(255, 255, 255, 0))
            p.fillRect(QRectF(center.x() - 23, -1, 46, 46), glow)
        active = b.ui_state in ("speaking", "listening")
        meter = getattr(b, "meter", None)
        peak = meter.level if meter else None
        strength = .2 + .8 * peak if peak is not None else .8
        count = max(0, min(10, int((b.parent().mic.x() - cx - 20) / 4.4)))
        for side in (-1, 1):
            for i in range(count):
                x = cx + side * (22 + i * 4.4)
                height = 2 + (14 - i) * strength * (.52 + .48 * math.sin(phase * 2 - i * .95)) if active else 2
                col = QColor("#67ECFA") if active and i >= count - 2 else QColor(255, 255, 255, 235 if active else 145)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(x - 1.2, cy - height / 2, 2.4, height), 1.2, 1.2)
        step_prog = getattr(b, "step_progress", None)
        if step_prog and step_prog[1] > 0:
            bar_w = WIDTH - 42
            ratio = max(0.05, min(1.0, step_prog[0] / step_prog[1]))
            bar_y = 43.0
            p.setBrush(QColor(255, 255, 255, 70))
            p.drawRoundedRect(QRectF(21, bar_y, bar_w, 3.0), 1.5, 1.5)
            prog_grad = QLinearGradient(21, bar_y, 21 + bar_w, bar_y)
            prog_grad.setColorAt(0.0, QColor(255, 255, 255, 235))
            prog_grad.setColorAt(1.0, QColor("#67ECFA"))
            p.setBrush(prog_grad)
            p.drawRoundedRect(QRectF(21, bar_y, bar_w * ratio, 3.0), 1.5, 1.5)

    p.restore()

    # 8. Dual Fresnel prismatic glass edge (subtle dark contrast + luminous specular rim)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(15, 22, 40, 52), 2.1))
    p.drawPath(shape)

    rim = QLinearGradient(0, 0, w, h)
    rim.setColorAt(0.0, QColor(255, 255, 255, 235))
    rim.setColorAt(0.32, QColor(175, 238, 255, 170))
    rim.setColorAt(0.68, QColor(255, 200, 232, 155))
    rim.setColorAt(1.0, QColor(255, 255, 255, 225))
    p.setPen(QPen(b.flash_color if flash else rim, 1.35))
    p.drawPath(shape)

    # Fine inner top-left specular bevel
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(2.1, 2.1, w - 4.2, h - 4.2), max(6.0, radius - 1.2), max(6.0, radius - 1.2))
    bevel = QLinearGradient(0, 0, 0, h)
    bevel.setColorAt(0.0, QColor(255, 255, 255, 155))
    bevel.setColorAt(0.45, QColor(255, 255, 255, 22))
    bevel.setColorAt(1.0, QColor(255, 255, 255, 88))
    p.setPen(QPen(bevel, 0.85))
    p.drawPath(inner)
    p.end()
