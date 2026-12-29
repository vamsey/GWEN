"""Minimalist Editorial Spider-Gwen Pearl V2 notch. All command and audio control remains in Notch."""
import math
import threading
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication

PINK = "#F21E79"
CYAN = "#24C6DC"
MINT = "#17A884"
INK = "#171522"
MUTED = "#6E6980"
WIDTH = 442
SMALL = 182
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
    QWidget { color: #171522; font-family: 'Segoe UI'; font-size: 13px; }
    QPushButton { border: none; color: #2E2A3D; font-size: 12px; border-radius: 13px; }
    QPushButton#logo { color: rgba(0,0,0,0); background: transparent; border: none; padding: 0; }
    QPushButton#logo:hover { color: rgba(0,0,0,0); background: transparent; }
    QLineEdit#entry {
        background-color: #FFFFFF;
        border: 1px solid #DFDCE9;
        border-radius: 20px;
        padding-left: 16px;
        padding-right: 46px;
        font-family: 'Segoe UI';
        font-size: 13.5px;
        color: #161420;
        selection-background-color: #F21E79;
        selection-color: #FFFFFF;
    }
    QLineEdit#entry:focus {
        border: 1.5px solid #F21E79;
        background-color: #FFFFFF;
    }
    QLabel#reply {
        font-family: 'Segoe UI';
        font-size: 13px;
        font-weight: 500;
        color: #1D1A2B;
        background: transparent;
    }
    QPushButton#micpill {
        background-color: #F5F3FA;
        border: 1px solid #E6E3F0;
        border-radius: 13px;
        padding: 0 10px;
        font-family: 'Segoe UI';
        font-size: 11px;
        font-weight: 600;
        color: #363247;
    }
    QPushButton#micpill:hover {
        background-color: #FFF2F7;
        border-color: #F21E79;
        color: #171522;
    }
    QPushButton#iconbtn {
        background-color: #F5F3FA;
        border: 1px solid #E6E3F0;
        border-radius: 14px;
        padding: 0;
    }
    QPushButton#iconbtn:hover {
        background-color: #FFF2F7;
        border-color: #F21E79;
    }
    QPushButton#hidebtn {
        background-color: #F5F3FA;
        border: 1px solid #E6E3F0;
        border-radius: 14px;
        padding: 0;
    }
    QPushButton#hidebtn:hover {
        background-color: #FFF0F3;
        border-color: #E52452;
    }
    QPushButton#send {
        border-radius: 15px;
        background: #171522;
        border: none;
        color: #FFFFFF;
    }
    QPushButton#send:hover {
        background: #F21E79;
    }
    QPushButton#send:disabled {
        background: #CFCBD9;
        color: #FFFFFF;
    }
"""


def style(n):
    n.logo.setAccessibleName("GWEN – open chat")
    n.logo.setText("" if n.pearl else "GWEN")
    n.entry.setPlaceholderText("Ask Gwen anything..." if n.pearl else "Ask Gwen anything.")
    pal = n.entry.palette()
    pal.setColor(pal.ColorRole.PlaceholderText, QColor("#8F8AA3" if n.pearl else "#9C82A3"))
    n.entry.setPalette(pal)
    n.transcript.setStyleSheet(
        "color:#C91562; font-family:'Segoe UI'; font-size:12px; font-weight:600; background:transparent;"
        if n.pearl
        else "color:#D81E6E; font-family:'Segoe UI'; font-size:12px; font-weight:600; background:transparent;"
    )
    n.mic.setStyleSheet("")
    sheet = PEARL_STYLE if n.pearl else n.classic_style
    n.setStyleSheet(sheet)
    n.body.setStyleSheet(sheet)
    import notch_visuals as nv
    # Minimalist white surface uses crisp dark-ink icons and clean hot-pink Spider-Gwen crest
    n.closeButton.setIcon(nv.hide_notch_icon(light=False))
    n.symbol.setIcon(nv.mic_icon(n.body.mic_active, light=False))
    n.mini_crest.setPixmap(nv.crest_pixmap(28, light=False))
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
    reply_x = 32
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
    icon = 24 + round(3 * t)
    n.wave.setIconSize(QSize(icon, icon))
    n.logo.setGeometry(42, y, 66, 28)
    n.logo.setText("GWEN" if t == 0 else "")
    n.mini_crest.setGeometry(w - 50, y + 4, 19, 19)
    n.mini_crest.setVisible(not full and t == 0)
    n.dot.setGeometry(w - 27, y + 4, 20, 20)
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
    """Soft architectural drop shadow matching the white Antigravity composer card."""
    p = QPainter(n)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    r = QRectF(n.body.geometry())
    t = n.body.progress
    base_rad = (r.height() / 2.0) * (1.0 - t) + 20.0 * t
    for i in range(8, 0, -1):
        alpha = 2 + (8 - i) // 2
        p.setBrush(QColor(22, 18, 42, alpha))
        p.drawRoundedRect(
            r.adjusted(-i * 0.55, 1.5 - i * 0.15, i * 0.55, 4.0 + i * 0.72),
            base_rad + i * 0.5,
            base_rad + i * 0.5,
        )
    p.end()


def _comet_gradient(cx, cy, phase, alpha=255):
    """Rotating Earth-65 liquid-prism comet gradient (pearl -> orchid -> magenta -> cyan -> white)."""
    angle = -(phase * 46.0) % 360.0
    grad = QConicalGradient(QPointF(cx, cy), angle)
    grad.setColorAt(0.00, QColor(224, 220, 236, alpha))
    grad.setColorAt(0.56, QColor(224, 220, 236, alpha))
    grad.setColorAt(0.70, QColor(186, 104, 248, alpha))
    grad.setColorAt(0.82, QColor(242, 30, 121, alpha))
    grad.setColorAt(0.91, QColor(36, 198, 220, alpha))
    grad.setColorAt(0.965, QColor(255, 255, 255, alpha))
    grad.setColorAt(1.00, QColor(224, 220, 236, alpha))
    return grad


def paint(b, crest, flash):
    p = QPainter(b)
    p.setRenderHint(QPainter.Antialiasing)
    w, h, t, phase = b.width(), b.height(), b.progress, b.phase
    is_thinking = b.ui_state == "thinking" and bool(getattr(b.parent(), "thinking", False))
    active_fx = is_thinking or b.ui_state in ("listening", "speaking")
    radius = (h / 2.0 - 0.8) * (1.0 - t) + 20.0 * t
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0.8, 0.8, w - 1.6, h - 1.6), radius, radius)

    p.save()
    p.setClipPath(shape)

    # 1. Pure Matte Pearl-White Surface (matches Antigravity minimalist Chat UI)
    base = QLinearGradient(0, 0, 0, h)
    base.setColorAt(0.0, QColor(255, 255, 255, 250))
    base.setColorAt(1.0, QColor(250, 249, 253, 250))
    p.fillPath(shape, base)

    # 2. Luminous Inner Atmospheric Prism Bloom ONLY while actively working/listening/speaking
    if is_thinking:
        # Soft translucent inner prism glow hugging the pill edge in sync with the outer comet
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_comet_gradient(w * 0.5, h * 0.5, phase, alpha=58), 5.5))
        p.drawPath(shape)
        # Subtle silk light sheen gliding horizontally inside the matte surface
        sweep_x = ((phase * 28.0) % (w + 140.0)) - 70.0
        sheen = QLinearGradient(sweep_x - 54.0, 0, sweep_x + 54.0, h * 0.4)
        sheen.setColorAt(0.0, QColor(242, 30, 121, 0))
        sheen.setColorAt(0.42, QColor(242, 30, 121, 20))
        sheen.setColorAt(0.58, QColor(36, 198, 220, 22))
        sheen.setColorAt(1.0, QColor(36, 198, 220, 0))
        p.fillPath(shape, sheen)
    elif active_fx:
        pulse = 0.5 + 0.5 * math.sin(phase * 1.4)
        glow = QRadialGradient(QPointF(w * 0.5, 0.0), max(w * 0.55, 90))
        glow.setColorAt(0.0, QColor(242, 30, 121, int(18 + 14 * pulse)))
        glow.setColorAt(1.0, QColor(242, 30, 121, 0))
        p.fillPath(shape, glow)

    # 3. Resting Pill Minimal Hairline Divider
    if t < 0.15:
        fade = 1.0 - t / 0.15
        sep_x = w - 58.0
        p.setPen(QPen(QColor(234, 232, 242, int(230 * fade)), 1.0))
        p.drawLine(QPointF(sep_x, 9.0), QPointF(sep_x, h - 9.0))

    # 4. Expanded Clean Editorial Layout (hairline header divider, transcript pill, inset reply card)
    if t > 0.72:
        p.setPen(QPen(QColor("#ECEAF2"), 1.0))
        p.drawLine(QPointF(14, 46.5), QPointF(w - 14, 46.5))

        if b.parent().transcript.text():
            tr = b.parent().transcript.geometry()
            pill_w = min(
                w - 28,
                max(100, b.parent().transcript.fontMetrics().horizontalAdvance(b.parent().transcript.text()) + 30),
            )
            user_rect = QRectF(14, tr.y() - 3, pill_w, 26)
            user_path = QPainterPath()
            user_path.addRoundedRect(user_rect, 13, 13)
            p.setBrush(QColor("#FFF3F8"))
            p.setPen(QPen(QColor("#F7C2DA"), 1.0))
            p.drawPath(user_path)

        # Clean soft-pearl reply card with crisp Spider-Gwen pink accent bar
        rg = b.parent().reply.geometry()
        card = QRectF(12, rg.y() - 9, w - 24, rg.height() + 18)
        card_path = QPainterPath()
        card_path.addRoundedRect(card, 13, 13)
        p.setBrush(QColor("#F8F7FC"))
        p.setPen(QPen(QColor("#EAE8F2"), 1.0))
        p.drawPath(card_path)

        bar_h = max(12.0, card.height() - 18)
        bar_x, bar_y = card.left() + 9.5, card.top() + 9.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(PINK))
        p.drawRoundedRect(QRectF(bar_x, bar_y, 2.5, bar_h), 1.25, 1.25)

    # 5. Crisp Minimalist GWEN Wordmark (live silk shimmer sweep while actively thinking)
    p.save()
    p.translate(45, 24.5 + 4 * t)
    font = QFont("Segoe UI")
    font.setPixelSize(13)
    font.setWeight(QFont.ExtraBold)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 2.0)
    letters = QPainterPath()
    letters.addText(0, 0, font, "GWEN")
    if is_thinking:
        sw = ((phase * 24.0) % 130.0) - 35.0
        txt_grad = QLinearGradient(sw - 26.0, 0, sw + 26.0, 0)
        txt_grad.setColorAt(0.0, QColor(INK))
        txt_grad.setColorAt(0.38, QColor(PINK))
        txt_grad.setColorAt(0.62, QColor(CYAN))
        txt_grad.setColorAt(1.0, QColor(INK))
        p.fillPath(letters, txt_grad)
    else:
        p.fillPath(letters, QColor(PINK) if b.parent().logo.underMouse() else QColor(INK))
    p.restore()

    # 6. Clean Hot-Pink Spider-Gwen Crest + Precision Dual-Arc Orbital Halo (ONLY while thinking)
    cx = (w - 40.5) + (WIDTH / 2.0 - (w - 40.5)) * t
    cy = 18.5 + 4.5 * t
    if is_thinking:
        halo_r = 12.2 + 2.4 * t
        halo_rect = QRectF(cx - halo_r, cy - halo_r, halo_r * 2, halo_r * 2)
        # Whisper-soft breathing radial aura behind the Spider-Gwen crest
        aura_p = 0.5 + 0.5 * math.sin(phase * 1.8)
        aura = QRadialGradient(QPointF(cx, cy), halo_r + 3.0)
        aura.setColorAt(0.0, QColor(242, 30, 121, int(26 + 18 * aura_p)))
        aura.setColorAt(1.0, QColor(242, 30, 121, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(aura)
        p.drawEllipse(QPointF(cx, cy), halo_r + 3.0, halo_r + 3.0)
        # Razor-thin precision counter-phased orbital arcs (magenta & cyan, zero clunky balls)
        start_deg = -(phase * 64.0) % 360.0
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(PINK), 1.45, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(halo_rect, int(start_deg * 16), int(84 * 16))
        p.setPen(QPen(QColor(CYAN), 1.35, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(halo_rect, int(((start_deg + 180.0) % 360.0) * 16), int(62 * 16))

    if t > 0.05:
        crest(
            p,
            cx,
            cy,
            18 + 4 * t,
            QColor(PINK),
            chromatic=False,
            prismatic=False,
            glitch=0.0,
        )

    # 7. Minimalist Audio Equalizer + Thinking Prism Wave + Step Progress Bar
    if t > 0.75:
        p.setPen(Qt.NoPen)
        if b.mic_active:
            center = QPointF(WIDTH - 61, 23)
            glow = QRadialGradient(center, 16 + 1.5 * math.sin(phase))
            glow.setColorAt(0.45, QColor(242, 30, 121, 52))
            glow.setColorAt(1.0, QColor(242, 30, 121, 0))
            p.fillRect(QRectF(center.x() - 18, 3, 36, 36), glow)
        active = b.ui_state in ("speaking", "listening")
        meter = getattr(b, "meter", None)
        peak = meter.level if meter else None
        strength = 0.22 + 0.78 * peak if peak is not None else 0.78
        count = max(0, min(8, int((b.parent().mic.x() - cx - 22) / 4.6)))
        for side in (-1, 1):
            for i in range(count):
                x = cx + side * (19 + i * 4.6)
                if is_thinking:
                    wave = 0.5 + 0.5 * math.sin(phase * 1.9 - i * 0.65)
                    height = 2.4 + 9.2 * (wave ** 1.6)
                    col = QColor(PINK if i < count // 2 else (CYAN if i > count // 2 else "#B35AF6"))
                    col.setAlpha(int(120 + 130 * wave))
                elif active:
                    height = 2.2 + (12.0 - i * 1.0) * strength * (0.52 + 0.48 * math.sin(phase * 2 - i * 0.95))
                    col = QColor(PINK if i < count // 2 else CYAN)
                    col.setAlpha(220)
                else:
                    height = 2.0
                    col = QColor("#DDD9E8")
                p.setBrush(col)
                p.drawRoundedRect(QRectF(x - 1.05, cy - height / 2, 2.1, height), 1.05, 1.05)

        step_prog = getattr(b, "step_progress", None)
        if step_prog and step_prog[1] > 0:
            bar_w = WIDTH - 36
            ratio = max(0.05, min(1.0, step_prog[0] / step_prog[1]))
            bar_y = 45.0
            p.setBrush(QColor("#ECEAF2"))
            p.drawRoundedRect(QRectF(18, bar_y, bar_w, 2.5), 1.25, 1.25)
            p.setBrush(QColor(PINK))
            p.drawRoundedRect(QRectF(18, bar_y, bar_w * ratio, 2.5), 1.25, 1.25)

    p.restore()

    # 8. Outer Rim: Liquid Prism Comet while thinking, crisp minimal hairline at rest
    p.setBrush(Qt.NoBrush)
    if is_thinking:
        p.setPen(QPen(_comet_gradient(w * 0.5, h * 0.5, phase, alpha=255), 1.85))
    elif flash:
        p.setPen(QPen(b.flash_color, 1.45))
    elif active_fx or b.mic_active:
        p.setPen(QPen(QColor(242, 30, 121, 175), 1.2))
    else:
        p.setPen(QPen(QColor("#DFDCE9"), 1.05))
    p.drawPath(shape)
    p.end()
