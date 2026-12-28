"""Floating Obsidian Liquid-Glass Pearl V2 notch. All command and audio control remains in Notch."""
import math
import threading
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import QApplication

PINK = "#FF2A85"
CYAN = "#36E8F8"
INK = "#221831"
WIDTH = 442
SMALL = 178
CLOSED_H = 38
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
    parent = panel.parent()
    active = bool(getattr(parent, "pearl", False)) and panel.ui_state == "speaking" and panel.isVisible()
    meter = getattr(panel, "meter", None)
    if active and meter is None:
        panel.meter = OutputLevel()
    elif not active and meter is not None:
        meter.done.set()
        panel.meter = None


PEARL_STYLE = """
    QWidget { color: #F4F7FF; font-family: 'Segoe UI'; font-size: 13px; }
    QPushButton { border: none; color: #F3F7FF; font-size: 12px; border-radius: 14px; }
    QPushButton#logo { color: rgba(0,0,0,0); background: transparent; border: none; padding: 0; }
    QPushButton#logo:hover { color: rgba(0,0,0,0); background: transparent; }
    QLineEdit#entry {
        background-color: rgba(8, 10, 22, 198);
        border: 1px solid rgba(255, 255, 255, 62);
        border-radius: 21px;
        padding-left: 16px;
        padding-right: 46px;
        font-family: 'Segoe UI';
        font-size: 14px;
        color: #FFFFFF;
        selection-background-color: #FF2A85;
        selection-color: #FFFFFF;
    }
    QLineEdit#entry:focus {
        border: 1px solid rgba(255, 74, 158, 235);
        background-color: rgba(11, 13, 28, 224);
    }
    QLabel#reply {
        font-family: 'Segoe UI';
        font-size: 13px;
        font-weight: 500;
        color: #F4F7FF;
        background: transparent;
    }
    QPushButton#micpill {
        background-color: rgba(255, 255, 255, 20);
        border: 1px solid rgba(255, 255, 255, 62);
        border-radius: 14px;
        padding: 0 10px;
        font-family: 'Segoe UI';
        font-size: 11px;
        font-weight: 600;
        color: #F3F7FF;
    }
    QPushButton#micpill:hover {
        background-color: rgba(255, 42, 133, 52);
        border-color: rgba(255, 120, 185, 185);
        color: #FFFFFF;
    }
    QPushButton#iconbtn {
        background-color: rgba(255, 255, 255, 20);
        border: 1px solid rgba(255, 255, 255, 58);
        border-radius: 14px;
        padding: 0;
    }
    QPushButton#iconbtn:hover {
        background-color: rgba(54, 232, 248, 42);
        border-color: rgba(120, 242, 255, 185);
    }
    QPushButton#hidebtn {
        background-color: rgba(255, 255, 255, 20);
        border: 1px solid rgba(255, 255, 255, 58);
        border-radius: 14px;
        padding: 0;
    }
    QPushButton#hidebtn:hover {
        background-color: rgba(255, 42, 133, 52);
        border-color: rgba(255, 120, 185, 190);
    }
    QPushButton#send {
        border-radius: 15px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF3D92, stop:1 #D8146C);
        border: 1px solid rgba(255, 215, 235, 145);
        color: #FFFFFF;
    }
    QPushButton#send:hover {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF5CA5, stop:1 #F21E7E);
    }
    QPushButton#send:disabled {
        background: rgba(255, 42, 133, 72);
        border: 1px solid rgba(255, 255, 255, 40);
    }
"""


def style(n):
    n.logo.setAccessibleName("GWEN – open chat")
    n.logo.setText("" if n.pearl else "GWEN")
    n.entry.setPlaceholderText("Ask Gwen anything…" if n.pearl else "Ask Gwen anything.")
    pal = n.entry.palette()
    pal.setColor(pal.ColorRole.PlaceholderText, QColor("#A6B3D1" if n.pearl else "#9C82A3"))
    n.entry.setPalette(pal)
    n.transcript.setStyleSheet(
        "color:#FFD4EA; font-family:'Segoe UI'; font-size:12px; font-weight:600; background:transparent;"
        if n.pearl
        else "color:#D81E6E; font-family:'Segoe UI'; font-size:12px; font-weight:600; background:transparent;"
    )
    n.mic.setStyleSheet("")
    sheet = PEARL_STYLE if n.pearl else n.classic_style
    n.setStyleSheet(sheet)
    n.body.setStyleSheet(sheet)
    import notch_visuals as nv
    n.closeButton.setIcon(nv.hide_notch_icon(light=n.pearl))
    n.symbol.setIcon(nv.mic_icon(n.body.mic_active, light=n.pearl))
    n.mini_crest.setPixmap(nv.crest_pixmap(28, light=n.pearl))
    sync_meter(n.body)


def layout(n, progress):
    t = max(0., min(1., progress))
    b = n.body
    b.progress = t
    full = n.expanded
    screen = QApplication.primaryScreen().geometry()
    w = max(SMALL, round(SMALL + (WIDTH - SMALL) * t))
    row = 56
    if n.transcript.text():
        n.transcript.setGeometry(24, row + 3, WIDTH - 48, 20)
        row += 34
    reply_x = 34
    text_w = WIDTH - reply_x - 24
    reply_h = max(24, n.reply.heightForWidth(text_w) + 4)
    n.reply.setGeometry(reply_x, row + 9, text_w, reply_h)
    composer = row + reply_h + 28
    h = max(CLOSED_H, round(CLOSED_H + (composer + 54 - CLOSED_H) * t))
    n.setGeometry(screen.x() + (screen.width() - w - 24) // 2, screen.y(), w + 24, h + TOP + 14)
    b.setGeometry(12, TOP, w, h)

    # Header controls (balanced proportions in both resting pill and expanded notch)
    y = 5 + round(4 * t)
    n.wave.setGeometry(10, y, 28, 28)
    icon = 25 + round(3 * t)
    n.wave.setIconSize(QSize(icon, icon))
    n.logo.setGeometry(42, y, 66, 28)
    n.logo.setText("GWEN" if t == 0 else "")
    # Crisp 20x20 Spider-Verse chest crest in the resting pill
    n.mini_crest.setGeometry(w - 52, y + 4, 20, 20)
    n.mini_crest.setVisible(not full and t == 0)
    n.dot.setGeometry(w - 28, y + 4, 20, 20)
    n.dot.setVisible(not full)

    n.symbol.setGeometry(WIDTH - 75, 9, 28, 28)
    n.closeButton.setGeometry(WIDTH - 40, 9, 28, 28)
    label_w = min(132, n.mic.fontMetrics().horizontalAdvance(n.mic.text()) + 28)
    n.mic.setGeometry(WIDTH - 79 - label_w, 9, label_w, 28)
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
    t = n.body.progress
    base_rad = (r.height() / 2.0) * (1.0 - t) + 23.0 * t
    for i in range(10, 0, -1):
        alpha = 3 + (10 - i) // 2
        p.setBrush(QColor(4, 6, 16, alpha))
        p.drawRoundedRect(
            r.adjusted(-i * .62, 1.5 - i * .22, i * .62, 4.5 + i * .78),
            base_rad + i * .55,
            base_rad + i * .55,
        )
    p.end()


def paint(b, crest, flash):
    p = QPainter(b)
    p.setRenderHint(QPainter.Antialiasing)
    w, h, t, phase = b.width(), b.height(), b.progress, b.phase
    radius = (h / 2.0 - 0.9) * (1.0 - t) + 23.0 * t
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(.9, .9, w - 1.8, h - 1.8), radius, radius)

    p.save()
    p.setClipPath(shape)

    # 1. Smoked Obsidian Liquid-Glass core (crystal contrast on both light & dark desktops)
    base = QLinearGradient(0, 0, 0, h)
    base.setColorAt(0.0, QColor(20, 22, 38, 226))
    base.setColorAt(0.45, QColor(12, 14, 27, 234))
    base.setColorAt(1.0, QColor(9, 10, 21, 240))
    p.fillPath(shape, base)

    # 2. Tasteful Spider-Verse chromatic nebula pools (electric cyan left, neon magenta right)
    caustic_l = QRadialGradient(QPointF(w * 0.14, h * 0.85), max(w * 0.44, 72))
    caustic_l.setColorAt(0.0, QColor(54, 232, 248, 48 if t < 0.2 else 36))
    caustic_l.setColorAt(0.55, QColor(54, 232, 248, 14))
    caustic_l.setColorAt(1.0, QColor(54, 232, 248, 0))
    p.fillPath(shape, caustic_l)

    caustic_r = QRadialGradient(QPointF(w * 0.86, h * 0.92), max(w * 0.48, 76))
    caustic_r.setColorAt(0.0, QColor(255, 42, 133, 54 if t < 0.2 else 42))
    caustic_r.setColorAt(0.55, QColor(255, 42, 133, 15))
    caustic_r.setColorAt(1.0, QColor(255, 42, 133, 0))
    p.fillPath(shape, caustic_r)

    # 3. Curved specular Liquid Glass top meniscus sheen
    sheen_h = max(14.0, h * (0.46 - 0.18 * t))
    sheen = QLinearGradient(0, 0, 0, sheen_h)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 58))
    sheen.setColorAt(0.42, QColor(235, 244, 255, 18))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    sheen_path = QPainterPath()
    sheen_path.addRoundedRect(QRectF(2.2, 1.4, w - 4.4, sheen_h), max(8.0, radius - 1.8), max(8.0, radius - 1.8))
    p.fillPath(sheen_path, sheen)

    # 4. Subtle animated optical lens glint sweeping along the upper crown
    gx = (w * 0.24) + (w * 0.52) * (0.5 + 0.5 * math.sin(phase * 0.25))
    glint = QRadialGradient(QPointF(gx, h * 0.08), max(w * 0.24, 48))
    glint.setColorAt(0.0, QColor(255, 255, 255, 42))
    glint.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(shape, glint)

    # 5. Soft prismatic lower inner reflection along the bottom curve
    bottom_glow = QLinearGradient(0, 0, w, 0)
    bottom_glow.setColorAt(0.0, QColor(54, 232, 248, 0))
    bottom_glow.setColorAt(0.28, QColor(54, 232, 248, 34))
    bottom_glow.setColorAt(0.72, QColor(255, 42, 133, 38))
    bottom_glow.setColorAt(1.0, QColor(255, 42, 133, 0))
    p.fillRect(QRectF(0, h - 3.5, w, 3.5), bottom_glow)

    # Resting pill subtle glass ring framing the left avatar & soft divider before crest
    if t < 0.15:
        fade = 1.0 - t / 0.15
        p.setPen(QPen(QColor(255, 255, 255, int(68 * fade)), 1.0))
        p.setBrush(QColor(255, 255, 255, int(14 * fade)))
        p.drawEllipse(QRectF(10.5, 5.5, 27.0, 27.0))

        # Minimal luminous vertical micro-divider separating GWEN wordmark from crest+dot
        sep_x = w - 60.5
        sep_grad = QLinearGradient(sep_x, 9, sep_x, h - 9)
        sep_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        sep_grad.setColorAt(0.5, QColor(255, 255, 255, int(52 * fade)))
        sep_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(sep_grad, 1.0))
        p.drawLine(QPointF(sep_x, 9.0), QPointF(sep_x, h - 9.0))

    # 6. Expanded Liquid Glass message UI (prismatic divider, user pill, reply card)
    if t > 0.72:
        # Prismatic luminous hairline under header
        div = QLinearGradient(16, 47, w - 16, 47)
        div.setColorAt(0.0, QColor(255, 255, 255, 0))
        div.setColorAt(0.25, QColor(54, 232, 248, 95))
        div.setColorAt(0.5, QColor(255, 255, 255, 110))
        div.setColorAt(0.75, QColor(255, 42, 133, 105))
        div.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(div, 1.0))
        p.drawLine(QPointF(16, 47.5), QPointF(w - 16, 47.5))

        # Sleek user transcript glass pill
        if b.parent().transcript.text():
            tr = b.parent().transcript.geometry()
            pill_w = min(
                w - 28,
                max(104, b.parent().transcript.fontMetrics().horizontalAdvance(b.parent().transcript.text()) + 34),
            )
            user_rect = QRectF(14, tr.y() - 3, pill_w, 26)
            user_path = QPainterPath()
            user_path.addRoundedRect(user_rect, 13, 13)
            rose = QLinearGradient(user_rect.left(), user_rect.top(), user_rect.right(), user_rect.bottom())
            rose.setColorAt(0.0, QColor(255, 42, 133, 68))
            rose.setColorAt(1.0, QColor(124, 28, 86, 52))
            p.setBrush(rose)
            p.setPen(QPen(QColor(255, 140, 198, 128), 0.95))
            p.drawPath(user_path)

        # Elevated dark glass GWEN reply card with glowing magenta -> cyan accent bar
        rg = b.parent().reply.geometry()
        card = QRectF(12, rg.y() - 9, w - 24, rg.height() + 18)
        card_path = QPainterPath()
        card_path.addRoundedRect(card, 15, 15)
        card_bg = QLinearGradient(card.left(), card.top(), card.left(), card.bottom())
        card_bg.setColorAt(0.0, QColor(28, 32, 54, 178))
        card_bg.setColorAt(1.0, QColor(16, 19, 36, 168))
        p.setBrush(card_bg)
        p.setPen(Qt.NoPen)
        p.drawPath(card_path)

        # Card inner top gloss
        card_sheen = QLinearGradient(card.left(), card.top(), card.left(), card.top() + 16)
        card_sheen.setColorAt(0.0, QColor(255, 255, 255, 28))
        card_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.save()
        p.setClipPath(card_path)
        p.fillRect(QRectF(card.left(), card.top(), card.width(), 16), card_sheen)
        p.restore()

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 62), 0.95))
        p.drawPath(card_path)

        # Glowing Spider-Gwen vertical magenta -> cyan accent bar
        accent = QLinearGradient(card.left() + 10, card.top() + 9, card.left() + 10, card.bottom() - 9)
        accent.setColorAt(0.0, QColor(PINK))
        accent.setColorAt(1.0, QColor(CYAN))
        p.setPen(Qt.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(card.left() + 10, card.top() + 9, 3.2, max(12.0, card.height() - 18)), 1.6, 1.6)

    # 7. Crisp slanted Spider-Verse GWEN wordmark
    p.save()
    p.translate(45, 25 + 4 * t)
    p.shear(-.15, 0)
    font = QFont("Segoe UI")
    font.setPixelSize(14)
    font.setWeight(QFont.Black)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 2.2)
    letters = QPainterPath()
    letters.addText(0, 0, font, "GWEN")
    # Subtle Spider-Verse chromatic offset shadow
    p.fillPath(letters.translated(-0.55, 0.0), QColor(54, 232, 248, 85))
    p.fillPath(letters.translated(0.65, 0.55), QColor(255, 42, 133, 95))
    p.fillPath(letters, QColor(255, 92, 168, 250) if b.parent().logo.underMouse() else QColor(248, 251, 255, 248))
    p.restore()

    # 8. Hero Spider-Verse suit chest crest in expanded header (smoothly transitions from pill)
    cx, cy = (w - 42) + (WIDTH / 2.0 - (w - 42)) * t, 19 + 4 * t
    if b.ui_state == "thinking":
        p.setPen(Qt.NoPen)
        for i in range(3):
            a = phase + i * math.tau / 3
            p.setBrush(QColor(CYAN if i == 0 else PINK if i == 1 else "#FFFFFF"))
            p.drawEllipse(QPointF(cx + 15.5 * math.cos(a), cy + 12.5 * math.sin(a)), 1.9, 1.9)

    if t > 0.05:
        # Subtle aura behind the chest crest when expanded
        aura = QRadialGradient(QPointF(cx, cy), 17.0)
        aura.setColorAt(0.0, QColor(255, 42, 133, int(52 * t)))
        aura.setColorAt(0.55, QColor(54, 232, 248, int(24 * t)))
        aura.setColorAt(1.0, QColor(54, 232, 248, 0))
        p.setPen(Qt.NoPen)
        p.fillRect(QRectF(cx - 18, cy - 18, 36, 36), aura)
        crest(p, cx, cy, 19 + 5 * t, QColor(252, 253, 255, 248), chromatic=True)

    # 9. Symmetrical reactive equalizer + step progress bar
    if t > .75:
        p.setPen(Qt.NoPen)
        if b.mic_active:
            center = QPointF(WIDTH - 61, 23)
            glow = QRadialGradient(center, 19 + 2 * math.sin(phase))
            glow.setColorAt(.52, QColor(255, 42, 133, 95))
            glow.setColorAt(1, QColor(255, 42, 133, 0))
            p.fillRect(QRectF(center.x() - 22, 1, 44, 44), glow)
        active = b.ui_state in ("speaking", "listening")
        meter = getattr(b, "meter", None)
        peak = meter.level if meter else None
        strength = .22 + .78 * peak if peak is not None else .82
        count = max(0, min(9, int((b.parent().mic.x() - cx - 22) / 4.6)))
        for side in (-1, 1):
            for i in range(count):
                x = cx + side * (20 + i * 4.6)
                height = 2.4 + (13 - i * 1.1) * strength * (.52 + .48 * math.sin(phase * 2 - i * .95)) if active else 2.2
                if active:
                    mix = i / max(1, count - 1)
                    col = QColor(
                        round(255 * (1 - mix) + 54 * mix),
                        round(42 * (1 - mix) + 232 * mix),
                        round(133 * (1 - mix) + 248 * mix),
                        240,
                    )
                else:
                    col = QColor(215, 224, 248, 92)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(x - 1.15, cy - height / 2, 2.3, height), 1.15, 1.15)
        step_prog = getattr(b, "step_progress", None)
        if step_prog and step_prog[1] > 0:
            bar_w = WIDTH - 42
            ratio = max(0.05, min(1.0, step_prog[0] / step_prog[1]))
            bar_y = 45.0
            p.setBrush(QColor(255, 255, 255, 46))
            p.drawRoundedRect(QRectF(21, bar_y, bar_w, 3.0), 1.5, 1.5)
            prog_grad = QLinearGradient(21, bar_y, 21 + bar_w, bar_y)
            prog_grad.setColorAt(0.0, QColor(PINK))
            prog_grad.setColorAt(1.0, QColor(CYAN))
            p.setBrush(prog_grad)
            p.drawRoundedRect(QRectF(21, bar_y, bar_w * ratio, 3.0), 1.5, 1.5)

    p.restore()

    # 10. Dual Fresnel prismatic rim (dark contrast edge + cyan-white-magenta specular glass edge)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(4, 6, 16, 130), 2.0))
    p.drawPath(shape)

    rim = QLinearGradient(0, 0, w, h)
    rim.setColorAt(0.0, QColor(255, 255, 255, 195))
    rim.setColorAt(0.28, QColor(112, 238, 255, 185))
    rim.setColorAt(0.68, QColor(255, 112, 186, 175))
    rim.setColorAt(1.0, QColor(255, 255, 255, 180))
    p.setPen(QPen(b.flash_color if flash else rim, 1.25))
    p.drawPath(shape)

    # Fine inner specular bevel
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(2.0, 2.0, w - 4.0, h - 4.0), max(6.0, radius - 1.1), max(6.0, radius - 1.1))
    bevel = QLinearGradient(0, 0, 0, h)
    bevel.setColorAt(0.0, QColor(255, 255, 255, 88))
    bevel.setColorAt(0.45, QColor(255, 255, 255, 12))
    bevel.setColorAt(1.0, QColor(255, 255, 255, 42))
    p.setPen(QPen(bevel, 0.75))
    p.drawPath(inner)
    p.end()
