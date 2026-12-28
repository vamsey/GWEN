"""Floating Obsidian Liquid-Glass Pearl V2 notch. All command and audio control remains in Notch."""
import math
import threading
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import QApplication

PINK = "#FF127C"
CYAN = "#00F0FF"
ACID = "#3BFF6F"
VIOLET = "#6C42FF"
YELLOW = "#FFE838"
INK = "#221831"
WIDTH = 442
SMALL = 182
CLOSED_H = 38
TOP = 6


def _glitch_pulse(phase, active=False):
    """Periodic Spider-Verse dimensional glitch burst (0.0 calm -> 1.0 peak tear)."""
    cycle = phase % (5.2 if active else 8.4)
    if cycle < 0.42:
        # Sharp double-beat dimensional flicker
        beat = math.sin(cycle / 0.42 * math.pi)
        stutter = 0.65 + 0.35 * abs(math.sin(cycle * 34.0))
        return max(0.0, min(1.0, beat * stutter * (1.0 if active else 0.72)))
    if active and 2.55 < cycle < 2.74:
        return 0.58 * math.sin((cycle - 2.55) / 0.19 * math.pi)
    return 0.0


def _draw_halftone_corner(p, ox, oy, cols, rows, spacing, dx, dy, colors, base_alpha=110, max_r=1.6):
    """Crisp Spider-Verse Ben-Day comic halftone cluster fading smoothly into the obsidian void."""
    p.save()
    p.setPen(Qt.NoPen)
    for r in range(rows):
        for c in range(cols):
            falloff = max(0.0, 1.0 - math.hypot(c / max(cols, 1), r / max(rows, 1)))
            if falloff <= 0.12:
                continue
            x = ox + dx * (c * spacing + (spacing * 0.5 if r % 2 else 0.0))
            y = oy + dy * (r * spacing)
            col = QColor(colors[(c + r) % len(colors)])
            col.setAlpha(int(base_alpha * falloff))
            p.setBrush(col)
            rad = 0.55 + (max_r - 0.55) * falloff
            p.drawEllipse(QPointF(x, y), rad, rad)
    p.restore()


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
    QWidget { color: #F5F8FF; font-family: 'Segoe UI'; font-size: 13px; }
    QPushButton { border: none; color: #F5F8FF; font-size: 12px; border-radius: 14px; }
    QPushButton#logo { color: rgba(0,0,0,0); background: transparent; border: none; padding: 0; }
    QPushButton#logo:hover { color: rgba(0,0,0,0); background: transparent; }
    QLineEdit#entry {
        background-color: rgba(5, 6, 14, 218);
        border: 1px solid rgba(0, 240, 255, 78);
        border-radius: 21px;
        padding-left: 16px;
        padding-right: 46px;
        font-family: 'Segoe UI';
        font-size: 14px;
        color: #FFFFFF;
        selection-background-color: #FF127C;
        selection-color: #FFFFFF;
    }
    QLineEdit#entry:focus {
        border: 1px solid rgba(255, 18, 124, 238);
        background-color: rgba(7, 7, 18, 238);
    }
    QLabel#reply {
        font-family: 'Segoe UI';
        font-size: 13px;
        font-weight: 500;
        color: #F6F8FF;
        background: transparent;
    }
    QPushButton#micpill {
        background-color: rgba(14, 13, 30, 185);
        border: 1px solid rgba(0, 240, 255, 92);
        border-radius: 14px;
        padding: 0 10px;
        font-family: 'Segoe UI';
        font-size: 11px;
        font-weight: 700;
        color: #F5F8FF;
    }
    QPushButton#micpill:hover {
        background-color: rgba(255, 18, 124, 62);
        border-color: rgba(255, 92, 168, 215);
        color: #FFFFFF;
    }
    QPushButton#iconbtn {
        background-color: rgba(14, 13, 30, 185);
        border: 1px solid rgba(108, 66, 255, 115);
        border-radius: 14px;
        padding: 0;
    }
    QPushButton#iconbtn:hover {
        background-color: rgba(0, 240, 255, 42);
        border-color: rgba(0, 240, 255, 215);
    }
    QPushButton#hidebtn {
        background-color: rgba(14, 13, 30, 185);
        border: 1px solid rgba(255, 18, 124, 92);
        border-radius: 14px;
        padding: 0;
    }
    QPushButton#hidebtn:hover {
        background-color: rgba(255, 18, 124, 62);
        border-color: rgba(255, 92, 168, 215);
    }
    QPushButton#send {
        border-radius: 15px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF127C, stop:0.65 #9B28FF, stop:1 #00D8FF);
        border: 1px solid rgba(255, 255, 255, 155);
        color: #FFFFFF;
    }
    QPushButton#send:hover {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF3D96, stop:0.6 #B145FF, stop:1 #2DF4FF);
    }
    QPushButton#send:disabled {
        background: rgba(255, 18, 124, 64);
        border: 1px solid rgba(255, 255, 255, 36);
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
    win_w = w + 24
    win_h = h + TOP + 14
    ox, oy = n.window_origin(win_w, win_h) if hasattr(n, "window_origin") else (
        screen.x() + (screen.width() - win_w) // 2,
        screen.y(),
    )
    n.setGeometry(ox, oy, win_w, win_h)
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
    active_fx = b.ui_state in ("listening", "thinking", "speaking")
    g = _glitch_pulse(phase, active=active_fx or b.mic_active)
    radius = (h / 2.0 - 0.9) * (1.0 - t) + 21.0 * t
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(.9, .9, w - 1.8, h - 1.8), radius, radius)

    p.save()
    p.setClipPath(shape)

    # 1. Pitch-Obsidian Spider-Verse Void (deep comic noir so neon glitches pop)
    base = QLinearGradient(0, 0, w, h)
    base.setColorAt(0.0, QColor(8, 8, 20, 238))
    base.setColorAt(0.48, QColor(5, 5, 14, 245))
    base.setColorAt(1.0, QColor(11, 6, 20, 244))
    p.fillPath(shape, base)

    # 2. Multiverse Neon Nebula Pools (electric cyan, hot magenta, hyper-violet, acid-green)
    caustic_l = QRadialGradient(QPointF(w * 0.12, h * 0.85), max(w * 0.42, 74))
    caustic_l.setColorAt(0.0, QColor(0, 240, 255, 54 if t < 0.2 else 44))
    caustic_l.setColorAt(0.55, QColor(90, 68, 255, 20))
    caustic_l.setColorAt(1.0, QColor(0, 240, 255, 0))
    p.fillPath(shape, caustic_l)

    caustic_r = QRadialGradient(QPointF(w * 0.88, h * 0.88), max(w * 0.46, 78))
    caustic_r.setColorAt(0.0, QColor(255, 18, 124, 62 if t < 0.2 else 48))
    caustic_r.setColorAt(0.55, QColor(255, 18, 124, 18))
    caustic_r.setColorAt(1.0, QColor(255, 18, 124, 0))
    p.fillPath(shape, caustic_r)

    # Subtle acid-green multiverse energy pocket top-right
    caustic_g = QRadialGradient(QPointF(w * 0.72, h * 0.12), max(w * 0.22, 46))
    caustic_g.setColorAt(0.0, QColor(59, 255, 111, int(24 + 28 * g)))
    caustic_g.setColorAt(1.0, QColor(59, 255, 111, 0))
    p.fillPath(shape, caustic_g)

    # 3. Spider-Verse Ben-Day Comic Halftone Dot Clusters
    if t < 0.25:
        _draw_halftone_corner(
            p, 8, h - 6, 6, 3, 5.2, 1, -1, [CYAN, VIOLET], base_alpha=90, max_r=1.25
        )
        _draw_halftone_corner(
            p, w - 8, 6, 6, 3, 5.2, -1, 1, [PINK, ACID], base_alpha=95, max_r=1.25
        )
    else:
        _draw_halftone_corner(
            p, 10, h - 10, 11, 4, 6.2, 1, -1, [CYAN, VIOLET], base_alpha=88, max_r=1.55
        )
        _draw_halftone_corner(
            p, w - 10, 10, 11, 4, 6.2, -1, 1, [PINK, VIOLET, ACID], base_alpha=92, max_r=1.55
        )

    # 4. Ultra-subtle CRT / Dimensional Scanlines
    p.setPen(QPen(QColor(255, 255, 255, 7), 1.0))
    for sy in range(3, h, 3):
        p.drawLine(0, sy, w, sy)

    # 5. Curved specular Liquid Glass top meniscus sheen + sweeping lens glint
    sheen_h = max(13.0, h * (0.42 - 0.17 * t))
    sheen = QLinearGradient(0, 0, 0, sheen_h)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 44))
    sheen.setColorAt(0.42, QColor(210, 235, 255, 12))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    sheen_path = QPainterPath()
    sheen_path.addRoundedRect(QRectF(2.2, 1.4, w - 4.4, sheen_h), max(8.0, radius - 1.8), max(8.0, radius - 1.8))
    p.fillPath(sheen_path, sheen)

    gx = (w * 0.22) + (w * 0.56) * (0.5 + 0.5 * math.sin(phase * 0.25))
    glint = QRadialGradient(QPointF(gx, h * 0.08), max(w * 0.22, 46))
    glint.setColorAt(0.0, QColor(0, 240, 255, 34))
    glint.setColorAt(1.0, QColor(0, 240, 255, 0))
    p.fillPath(shape, glint)

    # 6. Static micro-glitch chromatic ticks + dynamic dimensional tear-bars on glitch beats
    p.setPen(Qt.NoPen)
    if t < 0.2:
        # Subtle resting-pill chromatic glitch micro-bars along top/bottom rim
        p.setBrush(QColor(0, 240, 255, 130))
        p.drawRect(QRectF(w * 0.28, 2.0, 14.0, 1.4))
        p.setBrush(QColor(255, 18, 124, 145))
        p.drawRect(QRectF(w * 0.62, h - 3.4, 16.0, 1.4))
        p.setBrush(QColor(59, 255, 111, 135))
        p.drawRect(QRectF(w * 0.68, h - 5.2, 7.0, 1.2))
    else:
        # Expanded Spider-Verse corner micro-glitch slivers
        p.setBrush(QColor(0, 240, 255, 150))
        p.drawRect(QRectF(24, 2.0, 22, 1.5))
        p.setBrush(QColor(59, 255, 111, 135))
        p.drawRect(QRectF(49, 4.0, 9, 1.2))
        p.setBrush(QColor(255, 18, 124, 155))
        p.drawRect(QRectF(w - 58, h - 3.5, 28, 1.5))
        p.setBrush(QColor(255, 232, 56, 125))
        p.drawRect(QRectF(w - 26, h - 5.6, 8, 1.2))

    if g > 0.08:
        # Live dimensional glitch scan-slice flashes
        tear_specs = [
            (0.06, 0.22, 0.24, CYAN),
            (0.64, 0.18, 0.42, PINK),
            (0.32, 0.14, 0.78, ACID),
            (0.76, 0.09, 0.16, YELLOW),
        ]
        for idx, (xf, wf, yf, hex_c) in enumerate(tear_specs):
            jitter = math.sin(phase * 19.0 + idx * 2.1) * 14.0 * g
            bar_x = xf * w + jitter
            bar_y = max(4.0, min(h - 6.0, yf * h + math.cos(phase * 13.0 + idx) * 5.0))
            col = QColor(hex_c)
            col.setAlpha(int((155 if idx < 3 else 120) * g))
            p.setBrush(col)
            p.drawRect(QRectF(bar_x, bar_y, max(8.0, wf * w * g), 1.6 if idx % 2 == 0 else 2.2))

    # Resting pill chromatic avatar ring & neon vertical micro-divider
    if t < 0.15:
        fade = 1.0 - t / 0.15
        # Split RGB ring framing Spider-Gwen's avatar
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 240, 255, int(155 * fade)), 1.15))
        p.drawArc(QRectF(9.6, 5.2, 27.6, 27.6), 95 * 16, 170 * 16)
        p.setPen(QPen(QColor(255, 18, 124, int(165 * fade)), 1.15))
        p.drawArc(QRectF(11.4, 5.8, 27.6, 27.6), -85 * 16, 170 * 16)

        # Neon multiverse vertical micro-divider separating GWEN from crest+dot
        sep_x = w - 60.5
        sep_grad = QLinearGradient(sep_x, 8, sep_x, h - 8)
        sep_grad.setColorAt(0.0, QColor(0, 240, 255, 0))
        sep_grad.setColorAt(0.35, QColor(0, 240, 255, int(145 * fade)))
        sep_grad.setColorAt(0.68, QColor(255, 18, 124, int(155 * fade)))
        sep_grad.setColorAt(1.0, QColor(59, 255, 111, 0))
        p.setPen(QPen(sep_grad, 1.1))
        p.drawLine(QPointF(sep_x, 8.0), QPointF(sep_x, h - 8.0))

    # 7. Expanded Spider-Verse Noir message UI (glitch divider, transcript pill, reply card)
    if t > 0.72:
        # Multiverse chromatic hairline under header
        div = QLinearGradient(16, 47, w - 16, 47)
        div.setColorAt(0.0, QColor(0, 240, 255, 0))
        div.setColorAt(0.22, QColor(0, 240, 255, 155))
        div.setColorAt(0.48, QColor(255, 255, 255, 125))
        div.setColorAt(0.72, QColor(255, 18, 124, 165))
        div.setColorAt(0.90, QColor(59, 255, 111, 130))
        div.setColorAt(1.0, QColor(59, 255, 111, 0))
        p.setPen(QPen(div, 1.1))
        p.drawLine(QPointF(16, 47.5), QPointF(w - 16, 47.5))

        # Sleek user transcript pill with chromatic split accent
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
            rose.setColorAt(0.0, QColor(255, 18, 124, 72))
            rose.setColorAt(0.6, QColor(88, 28, 126, 62))
            rose.setColorAt(1.0, QColor(0, 185, 225, 42))
            p.setBrush(rose)
            p.setPen(QPen(QColor(255, 86, 166, 155), 1.0))
            p.drawPath(user_path)

        # Elevated Spider-Verse comic-noir GWEN reply card
        rg = b.parent().reply.geometry()
        card = QRectF(12, rg.y() - 9, w - 24, rg.height() + 18)
        card_path = QPainterPath()
        card_path.addRoundedRect(card, 14, 14)
        card_bg = QLinearGradient(card.left(), card.top(), card.right(), card.bottom())
        card_bg.setColorAt(0.0, QColor(16, 16, 36, 212))
        card_bg.setColorAt(0.55, QColor(10, 11, 24, 218))
        card_bg.setColorAt(1.0, QColor(18, 10, 30, 212))
        p.setBrush(card_bg)
        p.setPen(Qt.NoPen)
        p.drawPath(card_path)

        # Subtle halftone dots inside card right edge
        p.save()
        p.setClipPath(card_path)
        _draw_halftone_corner(
            p, card.right() - 8, card.bottom() - 6, 7, 3, 5.4, -1, -1, [PINK, CYAN], base_alpha=72, max_r=1.2
        )
        card_sheen = QLinearGradient(card.left(), card.top(), card.left(), card.top() + 14)
        card_sheen.setColorAt(0.0, QColor(255, 255, 255, 24))
        card_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(card.left(), card.top(), card.width(), 14), card_sheen)
        p.restore()

        # Chromatic reply card border (cyan top-left -> magenta bottom-right)
        card_rim = QLinearGradient(card.left(), card.top(), card.right(), card.bottom())
        card_rim.setColorAt(0.0, QColor(0, 240, 255, 115))
        card_rim.setColorAt(0.5, QColor(255, 255, 255, 48))
        card_rim.setColorAt(1.0, QColor(255, 18, 124, 125))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(card_rim, 1.0))
        p.drawPath(card_path)

        # RGB-glitched Spider-Verse vertical accent bar
        bar_h = max(12.0, card.height() - 18)
        bar_x, bar_y = card.left() + 10.5, card.top() + 9.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 240, 255, 175))
        p.drawRoundedRect(QRectF(bar_x - 1.5 - g * 1.2, bar_y - 1.0, 2.6, bar_h * 0.65), 1.3, 1.3)
        p.setBrush(QColor(59, 255, 111, 165))
        p.drawRoundedRect(QRectF(bar_x + 1.6 + g * 1.2, bar_y + bar_h * 0.35, 2.4, bar_h * 0.65), 1.2, 1.2)
        accent = QLinearGradient(bar_x, bar_y, bar_x, bar_y + bar_h)
        accent.setColorAt(0.0, QColor(PINK))
        accent.setColorAt(0.55, QColor("#FFFFFF"))
        accent.setColorAt(1.0, QColor(CYAN))
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(bar_x, bar_y, 3.0, bar_h), 1.5, 1.5)

    # 8. Slanted Spider-Verse Glitch GWEN wordmark (RGB chromatic split + burst shear)
    p.save()
    p.translate(45, 25 + 4 * t)
    p.shear(-.17, 0)
    font = QFont("Segoe UI")
    font.setPixelSize(14)
    font.setWeight(QFont.Black)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 2.2)
    letters = QPainterPath()
    letters.addText(0, 0, font, "GWEN")
    split = 1.05 + 1.85 * g
    p.fillPath(letters.translated(-split, -0.35), QColor(0, 240, 255, 190))
    p.fillPath(letters.translated(split, 0.55), QColor(255, 18, 124, 195))
    if g > 0.15:
        p.fillPath(letters.translated(split * 0.6, -0.95), QColor(59, 255, 111, int(175 * g)))
    p.fillPath(letters, QColor(255, 78, 164, 252) if b.parent().logo.underMouse() else QColor(252, 254, 255, 252))
    if g > 0.25:
        # Razor horizontal glitch slice through the top half of GWEN
        p.setClipRect(QRectF(-6, -12, 80, 5.5))
        p.fillPath(letters.translated(2.4 * g, 0.0), QColor(0, 240, 255, int(215 * g)))
    p.restore()

    # 9. Hero Multiverse Prismatic Spider-Verse chest crest in expanded header
    cx, cy = (w - 42) + (WIDTH / 2.0 - (w - 42)) * t, 19 + 4 * t
    if b.ui_state == "thinking":
        p.setPen(Qt.NoPen)
        for i in range(3):
            a = phase + i * math.tau / 3
            p.setBrush(QColor(CYAN if i == 0 else PINK if i == 1 else ACID))
            p.drawEllipse(QPointF(cx + 15.5 * math.cos(a), cy + 12.5 * math.sin(a)), 2.0, 2.0)

    if t > 0.05:
        # Multiverse chromatic aura behind the hero chest crest
        aura = QRadialGradient(QPointF(cx, cy), 19.5)
        aura.setColorAt(0.0, QColor(255, 18, 124, int((68 + 30 * g) * t)))
        aura.setColorAt(0.45, QColor(0, 240, 255, int((38 + 20 * g) * t)))
        aura.setColorAt(0.8, QColor(59, 255, 111, int(22 * t)))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.fillRect(QRectF(cx - 20, cy - 20, 40, 40), aura)
        crest(
            p,
            cx,
            cy,
            20 + 5 * t,
            QColor(255, 255, 255, 252),
            chromatic=True,
            prismatic=True,
            glitch=g,
        )

    # 10. Symmetrical Spider-Verse Spectrum Equalizer + Glitch Step Progress Bar
    if t > .75:
        p.setPen(Qt.NoPen)
        if b.mic_active:
            center = QPointF(WIDTH - 61, 23)
            glow = QRadialGradient(center, 19 + 2 * math.sin(phase))
            glow.setColorAt(.50, QColor(255, 18, 124, 115))
            glow.setColorAt(1, QColor(255, 18, 124, 0))
            p.fillRect(QRectF(center.x() - 22, 1, 44, 44), glow)
        active = b.ui_state in ("speaking", "listening")
        meter = getattr(b, "meter", None)
        peak = meter.level if meter else None
        strength = .22 + .78 * peak if peak is not None else .82
        count = max(0, min(9, int((b.parent().mic.x() - cx - 22) / 4.6)))
        spectrum = (PINK, "#B83BFF", VIOLET, CYAN, ACID)
        for side in (-1, 1):
            for i in range(count):
                x = cx + side * (20 + i * 4.6)
                height = 2.4 + (13.5 - i * 1.1) * strength * (.52 + .48 * math.sin(phase * 2 - i * .95)) if active else 2.2
                if active:
                    idx = min(len(spectrum) - 1, int((i / max(1, count - 1)) * (len(spectrum) - 1) + 0.35))
                    col = QColor(spectrum[idx])
                    col.setAlpha(242)
                    # Subtle chromatic ghost bar on glitch pulse
                    if g > 0.2 and i % 2 == 0:
                        ghost = QColor(CYAN if side < 0 else PINK)
                        ghost.setAlpha(int(120 * g))
                        p.setBrush(ghost)
                        p.drawRoundedRect(QRectF(x - 1.15 + side * 1.8 * g, cy - height / 2, 2.2, height), 1.1, 1.1)
                else:
                    col = QColor(140, 165, 225, 88)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(x - 1.15, cy - height / 2, 2.3, height), 1.15, 1.15)
        step_prog = getattr(b, "step_progress", None)
        if step_prog and step_prog[1] > 0:
            bar_w = WIDTH - 42
            ratio = max(0.05, min(1.0, step_prog[0] / step_prog[1]))
            bar_y = 45.0
            p.setBrush(QColor(255, 255, 255, 34))
            p.drawRoundedRect(QRectF(21, bar_y, bar_w, 3.0), 1.5, 1.5)
            prog_grad = QLinearGradient(21, bar_y, 21 + bar_w, bar_y)
            prog_grad.setColorAt(0.0, QColor(PINK))
            prog_grad.setColorAt(0.55, QColor(CYAN))
            prog_grad.setColorAt(1.0, QColor(ACID))
            p.setBrush(prog_grad)
            p.drawRoundedRect(QRectF(21, bar_y, bar_w * ratio, 3.0), 1.5, 1.5)

    p.restore()

    # 11. Spider-Verse Chromatic Glitch Outer Rim (dark frame + electric cyan/magenta/acid split)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(2, 3, 10, 185), 2.2))
    p.drawPath(shape)

    # Chromatic split halo on glitch beats
    if g > 0.12:
        p.setPen(QPen(QColor(0, 240, 255, int(135 * g)), 1.1))
        p.drawPath(shape.translated(-1.4 * g, -0.4 * g))
        p.setPen(QPen(QColor(255, 18, 124, int(145 * g)), 1.1))
        p.drawPath(shape.translated(1.4 * g, 0.4 * g))

    rim = QLinearGradient(0, 0, w, h)
    rim.setColorAt(0.00, QColor(0, 240, 255, 235))
    rim.setColorAt(0.32, QColor(120, 92, 255, 205))
    rim.setColorAt(0.68, QColor(255, 18, 124, 235))
    rim.setColorAt(0.88, QColor(59, 255, 111, 210))
    rim.setColorAt(1.00, QColor(0, 240, 255, 215))
    p.setPen(QPen(b.flash_color if flash else rim, 1.4))
    p.drawPath(shape)

    # Fine inner specular bevel
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(2.1, 2.1, w - 4.2, h - 4.2), max(6.0, radius - 1.2), max(6.0, radius - 1.2))
    bevel = QLinearGradient(0, 0, 0, h)
    bevel.setColorAt(0.0, QColor(255, 255, 255, 76))
    bevel.setColorAt(0.45, QColor(255, 255, 255, 10))
    bevel.setColorAt(1.0, QColor(255, 255, 255, 36))
    p.setPen(QPen(bevel, 0.75))
    p.drawPath(inner)
    p.end()
