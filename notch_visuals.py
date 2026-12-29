"""Spider-Gwen Pearl UI painting primitives, icons, and notch surface panel."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

import pearl_notch as pearl

# Spider-Gwen Pearl UI Palette (75% minimalist Apple / 25% Spider-Verse)
GWEN_BG = QColor("#FFF9FC")
GWEN_PINK = QColor("#FF287F")
GWEN_SOFT_PINK = QColor("#FFD6E8")
GWEN_INK = QColor("#20142E")
GWEN_CYAN = QColor("#37DDE5")
GWEN_MINT = QColor("#24DFA1")
GWEN_CORAL = QColor("#FF5C6C")

PAD_X = 12
PAD_B = 14
CLOSED_W = 178
CLOSED_H = 38
EXPANDED_W = 436

NOTCH_STYLE = """
    QWidget {color:#20142E; font: 13px 'Segoe UI';}
    #logo {font: italic 800 12px 'Segoe UI'; letter-spacing:2.4px; color:#20142E;
           background:transparent; border:none; padding:0;}
    #logo:hover {color:#FF287F;}
    QPushButton {border:none; color:#4A3458; font-size:12px; border-radius:12px;}
    QPushButton:hover {background:rgba(255,40,127,22);}
    #entry {background:#FFFFFF; border:1.4px solid #FFC4DE; color:#20142E;
            border-radius:17px; padding-left:15px; padding-right:46px; font-size:14px;
            selection-background-color:#FFD6E8; selection-color:#20142E;}
    #entry:focus {border:1.6px solid #FF287F;}
    #send {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF3D8E,stop:1 #E0146A);
           color:#FFFFFF; border-radius:15px; font:700 17px 'Segoe UI'; border:none;}
    #send:hover {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF569E,stop:1 #FF287F);}
    #send:disabled {background:#F1C5D8; color:#FFF9FC;}
    #reply {color:#20142E; font: 13px 'Segoe UI'; background:transparent;}
    #micpill {background:#FFF0F7; color:#6D4D76; border:1px solid #FFD6E8;
              border-radius:11px; padding:0 9px; font:600 11px 'Segoe UI';}
    #micpill:hover {background:#FFE2EF; color:#C81663; border-color:#FFAAD0;}
    #iconbtn {background:#F7EFF5; border:1px solid #EBDCE8; border-radius:13px; padding:0;}
    #iconbtn:hover {background:#FFE3F0; border-color:#FF9DC8;}
    #hidebtn {background:#F7EFF5; border:1px solid #EBDCE8; border-radius:13px; padding:0;}
    #hidebtn:hover {background:#FFE4E9; border-color:#FF8C9C;}
"""


def _alpha(color, a):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _build_spider_crest_path():
    """Normalized (-13..13) Spider-Verse / Spider-Man suit chest crest vector path."""
    path = QPainterPath()
    # Compact angular Spider-Verse central shield core (head + thorax + sharp waist point)
    path.moveTo(0.0, -4.1)
    path.lineTo(1.25, -2.45)
    path.lineTo(1.9, -0.45)
    path.lineTo(1.45, 1.5)
    path.lineTo(0.0, 3.7)
    path.lineTo(-1.45, 1.5)
    path.lineTo(-1.9, -0.45)
    path.lineTo(-1.25, -2.45)
    path.closeSubpath()

    def add_blade(outer_pts, inner_pts):
        for side in (-1, 1):
            poly = QPainterPath(QPointF(outer_pts[0][0] * side, outer_pts[0][1]))
            for x, y in outer_pts[1:]:
                poly.lineTo(x * side, y)
            for x, y in reversed(inner_pts):
                poly.lineTo(x * side, y)
            poly.closeSubpath()
            path.addPath(poly)

    # Upper Inner Blade (Pair 1): sharp elbow out, then tall razor spire sweeping up-inward
    add_blade(
        [(1.15, -1.85), (4.65, -3.75), (3.4, -8.9), (1.7, -12.4)],
        [(1.05, -0.95), (3.65, -3.15), (2.65, -8.25)],
    )
    # Upper Outer Blade (Pair 2): crisp angular Spider-Verse shoulder framing Pair 1
    add_blade(
        [(1.6, -0.85), (8.15, -3.55), (6.75, -8.4), (3.95, -12.0)],
        [(1.6, 0.05), (6.85, -2.85), (5.8, -7.75)],
    )
    # Lower Outer Blade (Pair 3): bold Spider-Verse downward wing tapering to needle point
    add_blade(
        [(1.65, 0.35), (8.35, 1.75), (6.95, 8.2), (3.85, 12.2)],
        [(1.5, 1.25), (6.95, 2.45), (5.8, 7.65)],
    )
    # Lower Inner Blade (Pair 4): sleek inner dagger sweeping straight down to close the oval
    add_blade(
        [(1.2, 1.4), (5.0, 3.55), (3.65, 9.2), (1.7, 12.6)],
        [(0.95, 2.3), (3.95, 4.05), (2.75, 8.75)],
    )
    return path


_SPIDER_CREST_PATH = None


def draw_spider_crest(
    painter,
    cx,
    cy,
    size,
    color,
    stroke_width=1.35,
    *,
    chromatic=False,
    prismatic=False,
    glitch=0.0,
):
    """Iconic tall angular Spider-Verse / Spider-Man suit chest crest (never a round bug).

    Supports:
    - chromatic=True: crisp Spider-Verse cyan/magenta/acid-green RGB split layers.
    - prismatic=True: multiverse neon-glitch fill (magenta, cobalt, cyan, acid-green,
      Ben-Day halftone core dots, and dimensional chromatic edge highlights).
    - glitch (0..1): horizontal dimensional shear-slice bursts.
    """
    global _SPIDER_CREST_PATH
    if _SPIDER_CREST_PATH is None:
        _SPIDER_CREST_PATH = _build_spider_crest_path()
    emblem = _SPIDER_CREST_PATH
    s = size / 26.0
    g = max(0.0, min(1.0, float(glitch)))

    def _paint_emblem(brush, dx=0.0, dy=0.0, pen=Qt.NoPen, clip_band=None):
        painter.save()
        if clip_band is not None:
            y0, bh = clip_band
            painter.setClipRect(QRectF(cx - size * 0.9, cy + y0 * s, size * 1.8, bh * s))
        painter.translate(cx + dx, cy + dy)
        painter.scale(s, s)
        painter.setPen(pen)
        painter.setBrush(brush)
        painter.drawPath(emblem)
        painter.restore()

    if chromatic or prismatic:
        base_off = max(0.45, size * (0.021 if prismatic else 0.017))
        extra = size * 0.030 * g
        # Electric cyan left-up ghost
        _paint_emblem(QColor(0, 240, 255, 210), -(base_off + extra), -base_off * 0.22)
        # Hot Spider-magenta right-down ghost
        _paint_emblem(QColor(255, 18, 124, 215), base_off + extra * 0.85, base_off * 0.22)
        # Acid-venom green micro-split (subtle at rest, crisp accent on glitch beats)
        green_a = int(115 + 95 * g) if prismatic else int(170 * g)
        if green_a > 20:
            _paint_emblem(
                QColor(59, 255, 111, min(225, green_a)),
                (base_off * 0.45 + extra * 0.68),
                -(base_off * 0.52),
            )

    if prismatic:
        # Multiverse neon-prism blade fill matching the Spider-Verse glitch reference
        grad = QLinearGradient(-10.0, -12.5, 10.5, 12.5)
        grad.setColorAt(0.00, QColor("#FF187C"))
        grad.setColorAt(0.24, QColor("#FF3B5C"))
        grad.setColorAt(0.46, QColor("#F8FBFF"))
        grad.setColorAt(0.66, QColor("#00F0FF"))
        grad.setColorAt(0.84, QColor("#5B5CFF"))
        grad.setColorAt(1.00, QColor("#3BFF6F"))
        _paint_emblem(grad)

        # Bright luminous center core & subtle comic halftone dots on larger crests
        painter.save()
        painter.translate(cx, cy)
        painter.scale(s, s)
        painter.setClipPath(emblem)
        # Deep noir comic core shadow (gives that painted dark-core + glowing-blade look)
        core_glow = QRadialGradient(QPointF(0.0, 0.2), 6.5)
        core_glow.setColorAt(0.0, QColor(8, 6, 22, 165 if size >= 34 else 95))
        core_glow.setColorAt(0.65, QColor(28, 12, 56, 75 if size >= 34 else 35))
        core_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.NoPen)
        painter.fillRect(QRectF(-12, -14, 24, 28), core_glow)

        # Comic Ben-Day halftone dots inside the core & shoulders
        if size >= 22:
            step = 1.65 if size >= 48 else 2.2
            dot_r = 0.42 if size >= 48 else 0.46
            y_pos = -9.5
            row = 0
            while y_pos <= 9.5:
                x_pos = -7.5 + (step * 0.5 if row % 2 else 0.0)
                while x_pos <= 7.5:
                    if abs(x_pos) < 2.2 and -3.6 <= y_pos <= 3.2:
                        dot_col = QColor(0, 240, 255, 225) if (row % 2 == 0) else QColor(255, 255, 255, 210)
                    elif x_pos < 0:
                        dot_col = QColor(255, 36, 140, 175)
                    else:
                        dot_col = QColor(59, 255, 111, 165) if y_pos > 1.5 else QColor(0, 240, 255, 175)
                    painter.setBrush(dot_col)
                    painter.drawEllipse(QPointF(x_pos, y_pos), dot_r, dot_r)
                    x_pos += step
                y_pos += step
                row += 1

        # Crisp luminous specular edge outline around the blades
        edge_grad = QLinearGradient(-9, -12, 9, 12)
        edge_grad.setColorAt(0.0, QColor(255, 255, 255, 215))
        edge_grad.setColorAt(0.5, QColor(0, 240, 255, 185))
        edge_grad.setColorAt(1.0, QColor(255, 24, 124, 215))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(edge_grad, 0.55 if size >= 40 else 0.72))
        painter.drawPath(emblem)
        painter.restore()
    else:
        _paint_emblem(color)

    # Dimensional horizontal shear-slices during glitch bursts
    if g > 0.12:
        shift1 = size * (0.065 + 0.045 * g)
        shift2 = -size * (0.055 + 0.04 * g)
        _paint_emblem(QColor(0, 240, 255, int(230 * g)), shift1, 0.0, clip_band=(-7.5, 3.2))
        _paint_emblem(QColor(255, 18, 124, int(230 * g)), shift2, 0.0, clip_band=(1.4, 3.4))
        _paint_emblem(QColor(59, 255, 111, int(210 * g)), shift1 * 0.7, 0.0, clip_band=(6.8, 2.2))


def mic_icon(active, light=False):
    icon = QPixmap(48, 48)
    icon.fill(Qt.transparent)
    pen = QPainter(icon)
    pen.setRenderHint(QPainter.Antialiasing)
    pen.scale(2, 2)
    color = QColor("#F21E79") if active else QColor("#544F66" if not light else "#D5DFF5")
    pen.setPen(QPen(color, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    pen.drawRoundedRect(QRectF(9, 2.5, 6, 11.5), 3, 3)
    pen.drawArc(QRectF(5.5, 4.5, 13, 13), 180 * 16, 180 * 16)
    pen.drawLine(12, 17.5, 12, 21.5)
    pen.drawLine(9, 21.5, 15, 21.5)
    if not active:
        pen.setPen(QPen(QColor("#8E89A1" if not light else "#A9B6D4"), 1.9, Qt.SolidLine, Qt.RoundCap))
        pen.drawLine(4, 4, 20, 20)
    pen.end()
    return QIcon(icon)


def send_arrow_icon():
    """Crisp rounded upward arrow icon for the pink send button."""
    icon = QPixmap(48, 48)
    icon.fill(Qt.transparent)
    p = QPainter(icon)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    p.setPen(QPen(QColor("#FFFFFF"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawLine(QPointF(12, 18.2), QPointF(12, 6.2))
    p.drawLine(QPointF(6.8, 11.2), QPointF(12, 5.8))
    p.drawLine(QPointF(17.2, 11.2), QPointF(12, 5.8))
    p.end()
    return QIcon(icon)


def hide_notch_icon(light=False):
    """Minimal power-chevron icon for hiding the notch (keeps GWEN running)."""
    icon = QPixmap(48, 48)
    icon.fill(Qt.transparent)
    p = QPainter(icon)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    p.setPen(QPen(QColor("#DCE5FA" if light else "#544F66"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawArc(QRectF(5.5, 6.0, 13, 13), 125 * 16, 290 * 16)
    p.drawLine(QPointF(12, 4.2), QPointF(12, 11.2))
    p.end()
    return QIcon(icon)


def circular_avatar_icon(path, size=64):
    """Smooth circular-clipped avatar icon with zero square corner bleed on light surfaces."""
    src = QIcon(str(path)).pixmap(size, size)
    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addEllipse(QRectF(1.0, 1.0, size - 2.0, size - 2.0))
    p.setClipPath(clip)
    p.drawPixmap(0, 0, size, size, src)
    p.setClipping(False)
    p.setPen(QPen(QColor("#E3DFEE"), 1.6))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(1.0, 1.0, size - 2.0, size - 2.0))
    p.end()
    return QIcon(out)


def crest_pixmap(size=36, light=True):
    """High-DPI Spider-Verse prismatic glitch chest crest pixmap for the resting pill."""
    scale = 2
    px = size * scale
    pix = QPixmap(px, px)
    pix.fill(Qt.transparent)
    pix.setDevicePixelRatio(scale)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    col = QColor(255, 255, 255, 252) if light else _alpha(GWEN_PINK, 0.88)
    draw_spider_crest(
        painter,
        size / 2,
        size / 2,
        size * 0.88,
        col,
        chromatic=light,
        prismatic=light,
    )
    painter.end()
    return pix


class MicLight(QWidget):
    """Animated mint/gray microphone status indicator dot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.active = False
        self.phase = 0.0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self.active:
            pulse = 0.5 + 0.5 * math.sin(self.phase)
            glow_r = 6.2 + 2.8 * pulse
            glow = QRadialGradient(cx, cy, glow_r)
            glow.setColorAt(0, _alpha(GWEN_MINT, 0.55 + 0.25 * pulse))
            glow.setColorAt(0.55, _alpha(GWEN_MINT, 0.18 + 0.12 * pulse))
            glow.setColorAt(1, _alpha(GWEN_MINT, 0.0))
            p.fillRect(self.rect(), glow)
            lens = QRadialGradient(cx - 0.8, cy - 1.0, 4.2)
            lens.setColorAt(0, QColor("#C8FFEC"))
            lens.setColorAt(0.45, GWEN_MINT)
            lens.setColorAt(1, QColor("#0EA977"))
        else:
            lens = QRadialGradient(cx - 0.7, cy - 0.9, 4.0)
            lens.setColorAt(0, QColor("#DDD5E2"))
            lens.setColorAt(0.5, QColor("#B7ACC0"))
            lens.setColorAt(1, QColor("#8E8099"))
        p.setBrush(lens)
        r = 3.55 if self.active else 3.2
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        p.end()


class GlassPanel(QWidget):
    """Pearl-white Spider-Gwen notch surface with subtle comic-minimal accents."""

    def __init__(self, parent):
        super().__init__(parent)
        self.progress = 0.0
        self.ui_state = "idle"
        self.mic_active = False
        self.phase = 0.0
        self.flash_color = None
        self.flash_until = 0.0
        self.bubble_rect = QRectF()
        self.show_tail = False
        self.wall_key = None
        self.step_progress = None

        self.anim = QTimer(self)
        self.anim.setInterval(40)
        self.anim.timeout.connect(self._tick)
        self.anim.start()

    def set_state(self, state):
        if state in ("success", "error"):
            self.flash_color = GWEN_MINT if state == "success" else GWEN_CORAL
            self.flash_until = time.monotonic() + 1.15
            self.ui_state = "idle"
        else:
            self.ui_state = state
        if not self.anim.isActive() and self.isVisible():
            self.anim.start()
        self.update()

        pearl.sync_meter(self)
        if hasattr(self.parent(), "progress"):
            self.parent().shape(self.parent().progress)

    def hideEvent(self, event):
        pearl.sync_meter(self)
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        pearl.sync_meter(self)
        self.wake_anim()

    def _tick(self):
        if not self.isVisible():
            self.anim.stop()
            return
        now = time.monotonic()
        flashing = now < self.flash_until
        active_fx = self.ui_state in ("listening", "thinking", "speaking") or flashing
        self.phase += 0.16 if active_fx else 0.075
        if self.phase > math.tau * 100:
            self.phase = 0.0
        dot = getattr(self.parent(), "dot", None)
        if dot is not None and dot.isVisible() and dot.active:
            dot.phase = self.phase
            dot.update()
        if not active_fx and not self.mic_active and self.progress < 0.02:
            self.anim.stop()
        self.update()

    def wake_anim(self):
        if not self.anim.isActive() and self.isVisible():
            self.anim.start()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        t = max(0.0, min(1.0, self.progress))
        now = time.monotonic()
        flash_t = max(0.0, min(1.0, (self.flash_until - now) / 1.15)) if self.flash_color else 0.0

        if self.parent().pearl:
            return pearl.paint(self, draw_spider_crest, flash_t)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

        rect = QRectF(0.6, -24, w - 1.2, h + 23.4)
        radius = 19.0 + 5.0 * t
        if self.parent().pearl:
            rect = QRectF(0.8, 0.8, w - 1.6, h - 1.6)
            radius = h / 2 - 0.8
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)

        painter.save()
        painter.setClipPath(shape)
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#FFFFFF"))
        bg.setColorAt(0.55, GWEN_BG)
        bg.setColorAt(1.0, QColor("#FFF1F7"))
        painter.fillRect(self.rect(), bg)

        cyan_glow = QRadialGradient(QPointF(w * 0.14, h * 0.08), max(w * 0.48, 80))
        cyan_glow.setColorAt(0.0, _alpha(GWEN_CYAN, 0.045 + 0.025 * t))
        cyan_glow.setColorAt(1.0, _alpha(GWEN_CYAN, 0.0))
        painter.fillRect(self.rect(), cyan_glow)

        pink_glow = QRadialGradient(QPointF(w * 0.90, h * 0.96), max(w * 0.54, 90))
        pink_glow.setColorAt(0.0, _alpha(GWEN_SOFT_PINK, 0.30))
        pink_glow.setColorAt(1.0, _alpha(GWEN_SOFT_PINK, 0.0))
        painter.fillRect(self.rect(), pink_glow)

        if self.mic_active and t > 0.8:
            pulse = (1 + math.sin(self.phase)) / 2
            center = QPointF(EXPANDED_W - 59, 19 + round(4 * t))
            glow = QRadialGradient(center, 19 + 4 * pulse)
            glow.setColorAt(0.55, _alpha(GWEN_PINK, 0.20 + 0.22 * pulse))
            glow.setColorAt(1, _alpha(GWEN_PINK, 0))
            painter.fillRect(self.rect(), glow)

        self._draw_halftones(painter, w, h, t)
        if t < 0.75:
            self._draw_web_corner(painter, w, h, 1.0 - t / 0.75)
        if t > 0.15:
            self._draw_speed_lines(painter, w, h, (t - 0.15) / 0.85)
        if t > 0.35:
            fade_in = (t - 0.35) / 0.65
            crest_x, crest_y = 122.0, 23.0
            if self.ui_state == "speaking":
                pulse = 1.0 + 0.16 * math.sin(self.phase * 1.5)
                halo = QRadialGradient(QPointF(crest_x, crest_y), 20.0 * pulse)
                halo.setColorAt(0.0, _alpha(GWEN_PINK, 0.28))
                halo.setColorAt(0.55, _alpha(GWEN_CYAN, 0.14))
                halo.setColorAt(1.0, _alpha(GWEN_CYAN, 0.0))
                painter.fillRect(QRectF(crest_x - 24, crest_y - 24, 48, 48), halo)
                draw_spider_crest(painter, crest_x, crest_y, 16.5 * pulse, _alpha(GWEN_PINK, 0.92 * fade_in), 1.6)
            else:
                draw_spider_crest(painter, crest_x, crest_y, 14.5, _alpha(GWEN_PINK, 0.42 * fade_in), 1.45)

        if t > 0.55 and self.ui_state == "listening":
            self._draw_waveform(painter, w, (t - 0.55) / 0.45)

        painter.setPen(QPen(QColor(255, 255, 255, 230), 1.0))
        painter.drawLine(QPointF(radius * 0.6, 1.0), QPointF(w - radius * 0.6, 1.0))

        if t > 0.35 and not self.bubble_rect.isEmpty():
            self._draw_speech_bubble(painter, (t - 0.35) / 0.65, flash_t)

        if flash_t > 0.0:
            wash = QLinearGradient(0, h, 0, 0)
            wash.setColorAt(0.0, _alpha(self.flash_color, 0.14 * flash_t))
            wash.setColorAt(1.0, _alpha(self.flash_color, 0.0))
            painter.fillRect(self.rect(), wash)

        painter.restore()

        border_pen = self._border_pen(w, h, t, flash_t)
        painter.setPen(border_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(shape)
        painter.end()

    def _border_pen(self, w, h, t, flash_t):
        if flash_t > 0.0:
            return QPen(_alpha(self.flash_color, 0.35 + 0.58 * flash_t), 1.45)
        rim = QLinearGradient(0, 0, w, h)
        if self.ui_state == "listening":
            rim.setColorAt(0.0, _alpha(GWEN_CYAN, 0.85))
            rim.setColorAt(0.5, _alpha(GWEN_PINK, 0.82))
            rim.setColorAt(1.0, _alpha(GWEN_CYAN, 0.72))
            return QPen(rim, 1.4)
        if self.ui_state == "thinking":
            shift = 0.5 + 0.5 * math.sin(self.phase)
            rim.setColorAt(0.0, _alpha(GWEN_PINK, 0.45 + 0.35 * shift))
            rim.setColorAt(0.55, _alpha(GWEN_CYAN, 0.35 + 0.35 * (1 - shift)))
            rim.setColorAt(1.0, _alpha(GWEN_PINK, 0.58))
            return QPen(rim, 1.3)
        if t > 0.1:
            rim.setColorAt(0.0, _alpha(GWEN_PINK, 0.42))
            rim.setColorAt(0.6, _alpha(GWEN_SOFT_PINK, 0.95))
            rim.setColorAt(1.0, _alpha(GWEN_CYAN, 0.50))
            return QPen(rim, 1.2)
        rim.setColorAt(0.0, _alpha(GWEN_PINK, 0.46))
        rim.setColorAt(0.7, _alpha(GWEN_PINK, 0.30))
        rim.setColorAt(1.0, _alpha(GWEN_CYAN, 0.36))
        return QPen(rim, 1.15)

    def _draw_halftones(self, painter, w, h, t):
        spacing = 7.5 if t < 0.3 else 9.0
        thinking = self.ui_state == "thinking"
        painter.save()
        painter.setPen(Qt.NoPen)
        max_cols = 8 if t < 0.3 else 12
        max_rows = 4 if t < 0.3 else 7
        for row in range(max_rows):
            y = 5.0 + row * spacing
            if y > h - 4:
                break
            for col in range(max_cols):
                x = w - 8.0 - col * spacing + (spacing * 0.5 if row % 2 else 0)
                dx = col / max(max_cols, 1)
                dy = row / max(max_rows, 1)
                falloff = max(0.0, 1.0 - math.hypot(dx * 1.15, dy * 1.15))
                if falloff <= 0.05:
                    continue
                if thinking:
                    wave = 0.5 + 0.5 * math.sin(self.phase * 1.6 - (col + row) * 0.55)
                    r = 1.0 + 1.45 * falloff * (0.45 + 0.65 * wave)
                    color = _alpha(
                        GWEN_CYAN if (col + row) % 4 == 0 else GWEN_PINK,
                        (0.09 + 0.22 * wave) * falloff,
                    )
                else:
                    r = 0.75 + 1.15 * falloff
                    color = _alpha(GWEN_PINK, (0.075 + 0.055 * t) * falloff)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(x, y), r, r)

        if t > 0.4:
            fade_t = (t - 0.4) / 0.6
            for row in range(5):
                y = h - 7.0 - row * 9.0
                for col in range(7):
                    x = 9.0 + col * 9.0 + (4.5 if row % 2 else 0)
                    falloff = max(0.0, 1.0 - math.hypot(col / 7.0, row / 5.0))
                    if falloff <= 0.08:
                        continue
                    r = 0.7 + 1.05 * falloff
                    painter.setBrush(_alpha(GWEN_PINK, 0.08 * falloff * fade_t))
                    painter.drawEllipse(QPointF(x, y), r, r)
        painter.restore()

    def _draw_web_corner(self, painter, w, h, alpha):
        """Ultra-delicate geometric spiderweb arcs in the closed pill right edge."""
        painter.save()
        origin = QPointF(w - 2, -2)
        painter.setPen(QPen(_alpha(GWEN_PINK, 0.11 * alpha), 0.75))
        for ang_deg in (112, 134, 156):
            rad = math.radians(ang_deg)
            painter.drawLine(origin, QPointF(origin.x() + math.cos(rad) * 34, origin.y() + math.sin(rad) * 34))
        for r in (13, 23):
            painter.drawArc(QRectF(origin.x() - r, origin.y() - r, r * 2, r * 2), 192 * 16, 68 * 16)
        painter.restore()

    def _draw_speed_lines(self, painter, w, h, alpha):
        """Minimal diagonal comic speed lines tucked cleanly into the far right edge."""
        painter.save()
        shift = (math.sin(self.phase * 0.7) * 2.5) if self.ui_state == "listening" else 0.0
        for i, (offset, length, is_cyan) in enumerate([(18, 34, False), (32, 26, True), (48, 22, False), (66, 18, False)]):
            y1 = offset + shift
            x1 = w + 4
            color = GWEN_CYAN if is_cyan else GWEN_PINK
            painter.setPen(QPen(_alpha(color, (0.055 if i else 0.075) * alpha), 1.0, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(x1, y1), QPointF(x1 - length, y1 + length * 0.42))
        painter.restore()

    def _draw_waveform(self, painter, w, alpha):
        """Smooth pink + cyan animated equalizer bars while listening."""
        painter.save()
        bars = 15
        bar_w = 3.0
        gap = 4.2
        total_w = bars * bar_w + (bars - 1) * gap
        start_x = (w - total_w) / 2.0
        cy = 104.0
        painter.setPen(Qt.NoPen)
        for i in range(bars):
            dist = abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
            envelope = 1.0 - 0.55 * dist
            amp = 0.25 + 0.75 * abs(math.sin(self.phase * 1.85 + i * 0.52) * math.cos(self.phase * 0.65 - i * 0.22))
            bh = 4.0 + 13.0 * amp * envelope
            mix = i / max(bars - 1, 1)
            color = QColor(
                round(GWEN_PINK.red() * (1 - mix) + GWEN_CYAN.red() * mix),
                round(GWEN_PINK.green() * (1 - mix) + GWEN_CYAN.green() * mix),
                round(GWEN_PINK.blue() * (1 - mix) + GWEN_CYAN.blue() * mix),
            )
            color.setAlphaF(0.88 * alpha)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(start_x + i * (bar_w + gap), cy - bh / 2.0, bar_w, bh), 1.5, 1.5)
        painter.restore()

    def _draw_speech_bubble(self, painter, alpha, flash_t):
        r = self.bubble_rect
        painter.save()
        bubble = QPainterPath()
        bubble.addRoundedRect(r, 14, 14)

        if self.show_tail:
            tail = QPainterPath()
            tail.moveTo(r.left() + 18, r.top() + 0.6)
            tail.lineTo(r.left() + 24, r.top() - 5.2)
            tail.lineTo(r.left() + 31, r.top() + 0.6)
            tail.closeSubpath()
            bubble = bubble.united(tail)

        painter.setOpacity(alpha)
        painter.setPen(Qt.NoPen)
        painter.setBrush(_alpha(GWEN_INK, 0.04))
        painter.save()
        painter.translate(0, 1.5)
        painter.drawPath(bubble)
        painter.restore()

        painter.setBrush(QColor(255, 255, 255, 240))
        if flash_t > 0.0:
            stroke = _alpha(self.flash_color, 0.25 + 0.55 * flash_t)
        elif self.ui_state == "thinking":
            stroke = _alpha(GWEN_CYAN, 0.62)
        else:
            stroke = _alpha(GWEN_SOFT_PINK, 0.95)
        painter.setPen(QPen(stroke, 1.1))
        painter.drawPath(bubble)

        accent = self.flash_color if flash_t > 0.05 else (GWEN_CYAN if self.ui_state in ("thinking", "speaking") else GWEN_PINK)
        painter.setPen(Qt.NoPen)
        painter.setBrush(_alpha(accent, 0.68))
        painter.drawRoundedRect(QRectF(r.left() + 7, r.top() + 9, 2.6, max(10, r.height() - 18)), 1.3, 1.3)

        if self.ui_state == "thinking":
            for i in range(3):
                dy = math.sin(self.phase * 2.0 - i * 0.7) * 2.4
                dot_c = [GWEN_PINK, GWEN_CYAN, GWEN_INK][i]
                painter.setBrush(_alpha(dot_c, 0.78))
                painter.drawEllipse(QPointF(r.right() - 28 + i * 8, r.center().y() + dy), 2.4, 2.4)
        if self.step_progress and self.step_progress[1] > 0:
            ratio = max(0.05, min(1.0, self.step_progress[0] / self.step_progress[1]))
            track = QRectF(r.left() + 14, r.bottom() - 4.5, max(20.0, r.width() - 28), 2.6)
            painter.setPen(Qt.NoPen)
            painter.setBrush(_alpha(GWEN_SOFT_PINK, 0.9))
            painter.drawRoundedRect(track, 1.3, 1.3)
            grad = QLinearGradient(track.topLeft(), track.topRight())
            grad.setColorAt(0.0, GWEN_PINK)
            grad.setColorAt(1.0, GWEN_CYAN)
            painter.setBrush(grad)
            painter.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * ratio, track.height()), 1.3, 1.3)
        painter.restore()
