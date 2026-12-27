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

from PySide6.QtGui import (QPainter, QPainterPath, QPixmap, QColor, QPen,
                           QLinearGradient, QRadialGradient, QFont, QBrush)
from PySide6.QtCore import QRectF, QPointF
import math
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


def _alpha(color, a):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def draw_spider_crest(painter, cx, cy, size, color, stroke_width=1.35):
    """Minimal geometric Spider-Woman crest rendered crisply at any DPI."""
    s = size / 24.0
    painter.save()
    painter.translate(cx, cy)
    painter.scale(s, s)
    painter.setPen(QPen(color, stroke_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(color)

    # Sleek diamond abdomen + tiny head
    abdomen = QPainterPath()
    abdomen.moveTo(0, -2.5)
    abdomen.lineTo(3.1, 2.2)
    abdomen.lineTo(0, 8.6)
    abdomen.lineTo(-3.1, 2.2)
    abdomen.closeSubpath()
    painter.drawPath(abdomen)

    head = QPainterPath()
    head.moveTo(0, -7.8)
    head.lineTo(2.1, -4.2)
    head.lineTo(0, -2.3)
    head.lineTo(-2.1, -4.2)
    head.closeSubpath()
    painter.drawPath(head)

    # Symmetric angular legs (Spider-Gwen silhouette)
    painter.setBrush(Qt.NoBrush)
    legs = [
        [(-1.8, -4.8), (-6.2, -9.2), (-9.2, -6.4)],
        [(-2.4, -2.4), (-8.4, -4.6), (-11.0, -0.6)],
        [(-2.6, 0.8), (-8.6, 1.8), (-10.4, 7.2)],
        [(-2.0, 3.8), (-5.8, 6.8), (-6.8, 10.6)],
    ]
    for side in (-1, 1):
        for pts in legs:
            path = QPainterPath(QPointF(pts[0][0] * side, pts[0][1]))
            for x, y in pts[1:]:
                path.lineTo(x * side, y)
            painter.drawPath(path)
    painter.restore()


def mic_icon(active):
    icon = QPixmap(48, 48)
    icon.fill(Qt.transparent)
    pen = QPainter(icon)
    pen.setRenderHint(QPainter.Antialiasing)
    pen.scale(2, 2)
    color = QColor("#FF287F") if active else QColor("#8D7A96")
    pen.setPen(QPen(color, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    pen.drawRoundedRect(QRectF(9, 2.5, 6, 11.5), 3, 3)
    pen.drawArc(QRectF(5.5, 4.5, 13, 13), 180 * 16, 180 * 16)
    pen.drawLine(12, 17.5, 12, 21.5)
    pen.drawLine(9, 21.5, 15, 21.5)
    if not active:
        pen.setPen(QPen(QColor("#A38CA8"), 1.9, Qt.SolidLine, Qt.RoundCap))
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


def hide_notch_icon():
    """Minimal power-chevron icon for hiding the notch (keeps GWEN running)."""
    icon = QPixmap(48, 48)
    icon.fill(Qt.transparent)
    p = QPainter(icon)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    p.setPen(QPen(QColor("#785E80"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    # Clean open power arc + stem (signals toggling off the overlay)
    p.drawArc(QRectF(5.5, 6.0, 13, 13), 125 * 16, 290 * 16)
    p.drawLine(QPointF(12, 4.2), QPointF(12, 11.2))
    p.end()
    return QIcon(icon)


class MicLight(QWidget):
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
        if self.parent().pearl and hasattr(self.parent(), "progress"):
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
            # No idle motion needed when muted & closed.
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

        if self.parent().pearl and t > 0:
            return pearl.paint(self, draw_spider_crest, flash_t)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

        # Panel bounds sit flush at y=0 (attached to top edge of screen).
        rect = QRectF(0.6, -24, w - 1.2, h + 23.4)
        radius = 19.0 + 5.0 * t
        if self.parent().pearl:
            rect = QRectF(.8, .8, w-1.6, h-1.6)
            radius = h/2 - .8
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)

        # Base pearl-white surface with whisper-soft pink gradient.
        painter.save()
        painter.setClipPath(shape)
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#FFFFFF"))
        bg.setColorAt(0.55, GWEN_BG)
        bg.setColorAt(1.0, QColor("#FFF1F7"))
        painter.fillRect(self.rect(), bg)

        # Delicate top-left cyan pearl sheen (Spider-Gwen suit nod).
        cyan_glow = QRadialGradient(QPointF(w * 0.14, h * 0.08), max(w * 0.48, 80))
        cyan_glow.setColorAt(0.0, _alpha(GWEN_CYAN, 0.045 + 0.025 * t))
        cyan_glow.setColorAt(1.0, _alpha(GWEN_CYAN, 0.0))
        painter.fillRect(self.rect(), cyan_glow)

        # Soft pink blush from bottom-right.
        pink_glow = QRadialGradient(QPointF(w * 0.90, h * 0.96), max(w * 0.54, 90))
        pink_glow.setColorAt(0.0, _alpha(GWEN_SOFT_PINK, 0.30))
        pink_glow.setColorAt(1.0, _alpha(GWEN_SOFT_PINK, 0.0))
        painter.fillRect(self.rect(), pink_glow)

        if self.mic_active and t > 0.8:
            pulse = (1 + math.sin(self.phase)) / 2
            center = QPointF(EXPANDED_W - 59, 19 + round(4 * t))
            glow = QRadialGradient(center, 19 + 4 * pulse)
            glow.setColorAt(0.55, _alpha(GWEN_PINK, .20 + .22 * pulse))
            glow.setColorAt(1, _alpha(GWEN_PINK, 0))
            painter.fillRect(self.rect(), glow)

        # Halftone dots: whisper-quiet corner accent, gently animated when thinking.
        self._draw_halftones(painter, w, h, t)

        # Closed notch: ultra-faint spiderweb corner curves (barely there, 75/25).
        if t < 0.75:
            self._draw_web_corner(painter, w, h, (1.0 - t / 0.75))

        # Expanded notch: subtle diagonal speed lines near right edge only.
        if t > 0.15:
            self._draw_speed_lines(painter, w, h, (t - 0.15) / 0.85)

        # Expanded notch: refined Spider-Woman crest sitting in open header space.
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

        # Listening waveform strip inside expanded notch.
        if t > 0.55 and self.ui_state == "listening":
            self._draw_waveform(painter, w, (t - 0.55) / 0.45)

        # Inner top specular rim (Apple glass polish).
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1.0))
        painter.drawLine(QPointF(radius * 0.6, 1.0), QPointF(w - radius * 0.6, 1.0))

        # Speech-bubble reply card when expanded.
        if t > 0.35 and not self.bubble_rect.isEmpty():
            self._draw_speech_bubble(painter, (t - 0.35) / 0.65, flash_t)

        # Subtle brief flash wash on success/error.
        if flash_t > 0.0:
            wash = QLinearGradient(0, h, 0, 0)
            wash.setColorAt(0.0, _alpha(self.flash_color, 0.14 * flash_t))
            wash.setColorAt(1.0, _alpha(self.flash_color, 0.0))
            painter.fillRect(self.rect(), wash)

        painter.restore()

        # Crisp outer outline (soft pink idle, hot-pink/cyan gradient when active).
        if flash_t > 0.0:
            border_pen = QPen(_alpha(self.flash_color, 0.35 + 0.58 * flash_t), 1.45)
        elif self.ui_state == "listening":
            rim = QLinearGradient(0, 0, w, h)
            rim.setColorAt(0.0, _alpha(GWEN_CYAN, 0.85))
            rim.setColorAt(0.5, _alpha(GWEN_PINK, 0.82))
            rim.setColorAt(1.0, _alpha(GWEN_CYAN, 0.72))
            border_pen = QPen(rim, 1.4)
        elif self.ui_state == "thinking":
            rim = QLinearGradient(0, 0, w, h)
            shift = 0.5 + 0.5 * math.sin(self.phase)
            rim.setColorAt(0.0, _alpha(GWEN_PINK, 0.45 + 0.35 * shift))
            rim.setColorAt(0.55, _alpha(GWEN_CYAN, 0.35 + 0.35 * (1 - shift)))
            rim.setColorAt(1.0, _alpha(GWEN_PINK, 0.58))
            border_pen = QPen(rim, 1.3)
        elif t > 0.1:
            rim = QLinearGradient(0, 0, w, h)
            rim.setColorAt(0.0, _alpha(GWEN_PINK, 0.42))
            rim.setColorAt(0.6, _alpha(GWEN_SOFT_PINK, 0.95))
            rim.setColorAt(1.0, _alpha(GWEN_CYAN, 0.50))
            border_pen = QPen(rim, 1.2)
        else:
            rim = QLinearGradient(0, 0, w, h)
            rim.setColorAt(0.0, _alpha(GWEN_PINK, 0.46))
            rim.setColorAt(0.7, _alpha(GWEN_PINK, 0.30))
            rim.setColorAt(1.0, _alpha(GWEN_CYAN, 0.36))
            border_pen = QPen(rim, 1.15)
        painter.setPen(border_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(shape)
        painter.end()

    def _draw_halftones(self, painter, w, h, t):
        spacing = 7.5 if t < 0.3 else 9.0
        thinking = self.ui_state == "thinking"
        painter.save()
        painter.setPen(Qt.NoPen)
        # Top-right subtle halftone fade (kept strictly away from text center)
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
                    color = _alpha(GWEN_CYAN if (col + row) % 4 == 0 else GWEN_PINK,
                                   (0.09 + 0.22 * wave) * falloff)
                else:
                    r = 0.75 + 1.15 * falloff
                    color = _alpha(GWEN_PINK, (0.075 + 0.055 * t) * falloff)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(x, y), r, r)

        # Expanded bottom-left whisper cluster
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

        # Tiny subtle speech-bubble pointer on the top-left toward Gwen's mask
        if self.show_tail:
            tail = QPainterPath()
            tail.moveTo(r.left() + 18, r.top() + 0.6)
            tail.lineTo(r.left() + 24, r.top() - 5.2)
            tail.lineTo(r.left() + 31, r.top() + 0.6)
            tail.closeSubpath()
            bubble = bubble.united(tail)

        painter.setOpacity(alpha)
        # Soft inner shadow lift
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

        # Minimal cyan or mint left vertical whisper accent inside the bubble
        accent = self.flash_color if flash_t > 0.05 else (GWEN_CYAN if self.ui_state in ("thinking", "speaking") else GWEN_PINK)
        painter.setPen(Qt.NoPen)
        painter.setBrush(_alpha(accent, 0.68))
        painter.drawRoundedRect(QRectF(r.left() + 7, r.top() + 9, 2.6, max(10, r.height() - 18)), 1.3, 1.3)

        # Three animated thinking dots when busy
        if self.ui_state == "thinking":
            for i in range(3):
                dy = math.sin(self.phase * 2.0 - i * 0.7) * 2.4
                dot_c = [GWEN_PINK, GWEN_CYAN, GWEN_INK][i]
                painter.setBrush(_alpha(dot_c, 0.78))
                painter.drawEllipse(QPointF(r.right() - 28 + i * 8, r.center().y() + dy), 2.4, 2.4)
        painter.restore()


class Notch(QWidget):
    status = Signal(str)
    ui_state_changed = Signal(str)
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
        """)
        self.classic_style = self.styleSheet()
        self.classic_flag = ROOT / ".runtime/notch-classic"
        self.pearl = not self.classic_flag.exists()
        self.body = GlassPanel(self)
        self.wave = QPushButton(self.body)
        self.wave.setIcon(QIcon(str(ASSETS/"gwen.ico")))
        self.wave.setIconSize(QSize(26, 26))
        self.wave.setToolTip("Open GWEN chat")
        self.wave.clicked.connect(lambda: self.chat.reveal())
        self.wave.setCursor(Qt.PointingHandCursor)
        self.wave.setStyleSheet("""
            QPushButton {background:transparent; border:0; padding:0; border-radius:13px;}
            QPushButton:hover {background:rgba(255,40,127,20);}
        """)
        self.logo = QPushButton("GWEN", self.body, objectName="logo")
        self.logo.clicked.connect(lambda: self.chat.reveal())
        self.logo.setCursor(Qt.PointingHandCursor)
        self.mini_crest = QLabel(self.body)
        self._crest_pix = QPixmap(28, 28)
        self._crest_pix.fill(Qt.transparent)
        _cp = QPainter(self._crest_pix)
        _cp.setRenderHint(QPainter.Antialiasing)
        draw_spider_crest(_cp, 14, 14, 19, _alpha(GWEN_PINK, 0.72), 1.6)
        _cp.end()
        self.mini_crest.setPixmap(self._crest_pix)
        self.mini_crest.setScaledContents(True)
        self.mini_crest.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.dot = MicLight(self.body)
        self.dot.setGeometry(148, 9, 20, 20)
        self.symbol = QPushButton(self.body, objectName="iconbtn")
        self.symbol.setIconSize(QSize(15, 15))
        self.symbol.setCursor(Qt.PointingHandCursor)
        self.symbol.clicked.connect(self.toggle)
        self.mic = QPushButton("Starting mic…", self.body, objectName="micpill")
        self.mic.clicked.connect(self.toggle)
        self.mic.setToolTip("Turn local voice activation on or off")
        self.closeButton = QPushButton(self.body, objectName="hidebtn")
        self.closeButton.setIcon(hide_notch_icon())
        self.closeButton.setIconSize(QSize(15, 15))
        self.closeButton.setToolTip("Hide notch (keeps GWEN running)")
        self.closeButton.setAccessibleName("Hide notch")
        self.closeButton.clicked.connect(self.turn_off_notch)
        self.entry = QLineEdit(self.body, objectName="entry")
        self.entry.setPlaceholderText("Ask Gwen anything…")
        pal = self.entry.palette()
        pal.setColor(pal.ColorRole.PlaceholderText, QColor("#9C82A3"))
        self.entry.setPalette(pal)
        self.entry.returnPressed.connect(self.submit)
        self.send = QPushButton(self.body, objectName="send")
        self.send.setIcon(send_arrow_icon())
        self.send.setIconSize(QSize(16, 16))
        self.send.setAccessibleName("Send")
        self.send.clicked.connect(self.submit)
        self.reply = QLabel("Try “open settings” or “what time is it?”", self.body, objectName="reply")
        self.transcript = QLabel("", self.body)
        self.transcript.setStyleSheet("color:#D81E6E; font:600 11.5px 'Segoe UI'; background:transparent;")
        self.transcript.setTextFormat(Qt.PlainText)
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
        for button in (self.mic, self.send, self.closeButton):
            button.setCursor(Qt.PointingHandCursor)
        self.worker = None
        self.busy = threading.Event()
        self.hold = 0
        self.ignore_hover = False
        self.status.connect(self.update_mic)
        self.ui_state_changed.connect(self.body.set_state)
        self.heard.connect(self.voice)
        self.chat = Chat(self)
        self.fragment.connect(self.stream_reply)
        self.timer_notice.connect(lambda text: self.tray.showMessage('GWEN', text))
        self.tray = QSystemTrayIcon(QIcon(str(ASSETS/"gwen.ico")), self)
        self.menu = QMenu(self)
        self.menu.addAction("Open chat", self.chat.reveal)
        self.menu.addAction("Stop desktop task", self.desktop_stop.set)
        self.menu.addAction("Show notch", self.restore_notch)
        self.tray_mic = self.menu.addAction("Microphone", self.toggle)
        self.theme = self.menu.addAction("Use Pearl notch V2")
        self.theme.setCheckable(True)
        self.theme.setChecked(self.pearl)
        self.theme.triggered.connect(self.change_theme)
        self.menu.addSeparator()
        self.menu.addAction("Quit GWEN", self.close)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_clicked)
        if audio:
            self.tray.show()
        self.calc = Calculator()
        self.motion = QVariantAnimation(self)
        self.motion.valueChanged.connect(self.shape)
        self.expanded = False
        self.progress = 0.0
        pearl.style(self)
        self.shape(0.0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(90)
        self.esc = QShortcut(QKeySequence("Escape"), self)
        self.esc.activated.connect(self.hide_panel)
        self.mute_file = ROOT/".runtime/muted"
        if audio and not self.mute_file.exists():
            self.toggle()
        else:
            self.update_mic("Mic off")

    def paintEvent(self, event):
        if self.pearl:
            return pearl.shadow(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        br = self.body.geometry()
        t = max(0.0, min(1.0, self.progress))
        radius = 19.0 + 5.0 * t
        active = self.body.ui_state in ("listening", "thinking", "speaking")
        # Layered soft shadow (cool comic ink + hint of pink when active)
        layers = [(9, 5, 11, GWEN_INK), (5, 3, 13, GWEN_INK), (2, 1, 16, GWEN_INK)]
        if active:
            layers.append((7, 3, 28, GWEN_PINK))
        for spread, dy, alpha, col in layers:
            path = QPainterPath()
            r = QRectF(br.x() - spread * 0.55, -24, br.width() + spread * 1.1, br.height() + 24 + dy)
            path.addRoundedRect(r, radius + spread * 0.4, radius + spread * 0.4)
            c = QColor(col)
            c.setAlpha(alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawPath(path)
        p.end()

    def change_theme(self, enabled):
        try:
            if enabled:
                self.classic_flag.unlink(missing_ok=True)
            else:
                self.classic_flag.touch()
        except OSError:
            self.theme.setChecked(self.pearl)
            self.tray.showMessage("GWEN", "Could not save the notch preference.")
            return
        self.pearl = enabled
        pearl.style(self)
        self.shape(self.progress)

    def display(self, expanded):
        if self.expanded == expanded or (expanded and self.isHidden()):
            return
        self.expanded = expanded
        self.motion.stop()
        self.motion.setStartValue(self.progress)
        self.motion.setEndValue(float(expanded))
        if expanded:
            curve = QEasingCurve(QEasingCurve.OutBack)
            curve.setOvershoot(1.08 if self.pearl else .85)
            self.motion.setEasingCurve(curve)
            self.motion.setDuration(290)
        else:
            self.motion.setEasingCurve(QEasingCurve.InOutCubic if self.pearl else QEasingCurve.OutCubic)
            self.motion.setDuration(200)
        self.body.wake_anim()
        self.motion.start()
        self.shape(self.progress)

    def shape(self, t):
        self.progress = t
        if self.pearl:
            return pearl.layout(self, t)
        ct = max(0.0, min(1.0, t))
        self.body.progress = ct
        area = QApplication.primaryScreen().geometry()
        # Allow a tiny elastic overshoot on the outer dimensions while clamping child layout.
        pw = max(CLOSED_W, round(CLOSED_W + (EXPANDED_W - CLOSED_W) * t))
        wave_pad = 22 if self.body.ui_state == "listening" else 0
        bubble_right_pad = 36 if self.body.ui_state == "thinking" else 16
        inner_w = EXPANDED_W - 46 - bubble_right_pad
        lines = self.reply.fontMetrics().boundingRect(0, 0, inner_w, 1000, Qt.TextWordWrap, self.reply.text()).height()
        reply_h = max(22, lines + 4)
        bubble_top = 124 + wave_pad if self.transcript.text() else 107 + wave_pad
        bubble_h = reply_h + 18
        expanded_h = bubble_top + bubble_h + 14
        ph = max(CLOSED_H, round(CLOSED_H + (expanded_h - CLOSED_H) * t))

        win_w = pw + PAD_X * 2
        win_h = ph + PAD_B
        self.setGeometry(area.x() + (area.width() - win_w) // 2, area.y(), win_w, win_h)
        self.body.setGeometry(PAD_X, 0, pw, ph)

        # Header items
        y = 6 + round(4 * ct)
        self.wave.setGeometry(13, y, 26, 26)
        self.wave.setIconSize(QSize(24 + round(3 * ct), 24 + round(3 * ct)))
        self.logo.setGeometry(43, y, 60, 26)
        self.mini_crest.setGeometry(pw - 44, y + 6, 14, 14)
        self.mini_crest.setVisible(not self.expanded)
        self.dot.setGeometry(pw - 26, y + 3, 20, 20)
        self.dot.setVisible(not self.expanded)

        # Expanded header controls (compact, balanced right cluster)
        mic_label = self.mic.text()
        mic_w = min(184, max(72, self.mic.fontMetrics().horizontalAdvance(mic_label) + 26))
        self.mic.setGeometry(EXPANDED_W - 80 - mic_w, y + 1, mic_w, 24)
        self.symbol.setGeometry(EXPANDED_W - 72, y, 26, 26)
        self.closeButton.setGeometry(EXPANDED_W - 40, y, 26, 26)

        # Composer row
        self.entry.setGeometry(14, 48, EXPANDED_W - 28, 44)
        self.send.setGeometry(EXPANDED_W - 52, 54, 32, 32)

        # Transcript + Speech bubble reply
        self.transcript.setGeometry(20, 99 + wave_pad, EXPANDED_W - 40, 18)
        self.body.bubble_rect = QRectF(14, bubble_top, EXPANDED_W - 28, bubble_h)
        self.body.show_tail = bool(self.transcript.text()) or self.reply.text() != ""
        self.reply.setGeometry(30, bubble_top + 9, inner_w, reply_h)

        for widget in (self.mic, self.symbol, self.closeButton, self.entry, self.send, self.reply, self.transcript):
            widget.setVisible(self.expanded)
        self.body.update()
        self.update()

    def tray_clicked(self,reason):
        if reason==QSystemTrayIcon.Trigger:
            self.chat.reveal()

    def turn_off_notch(self):
        self.timer.stop()
        self.motion.stop()
        self.body.anim.stop()
        self.expanded = False
        self.shape(0.)
        self.hide()
        self.chat.set_notch_visible(False)

    def restore_notch(self):
        self.show()
        self.raise_()
        self.body.wake_anim()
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
        # Match hover against the visible pill rect rather than the transparent shadow margin.
        pill_rect = self.body.geometry().translated(self.pos())
        if pill_rect.contains(QCursor.pos()):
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
        if label=="Listening for Hey Gwen":label="Mic on"
        elif label.startswith("Transcribing"):label="Transcribing…"
        self.mic.setText(label)
        if hasattr(self, "progress"):
            self.shape(self.progress)
        self.chat.set_mic(text)
        tip="Mute microphone" if active else "Enable microphone"
        self.dot.active=active
        self.body.mic_active=active
        if active:
            self.body.wake_anim()
        self.dot.update()
        self.dot.setToolTip(text)
        self.tray.setToolTip("GWEN - "+label)
        self.tray_mic.setText(tip)
        self.symbol.setIcon(mic_icon(active))
        self.symbol.setToolTip(tip)
        self.symbol.setAccessibleName(tip)
        self.symbol.setStyleSheet(
            "QPushButton{background:#FFE3F0;border:1px solid #FF8CBD;border-radius:13px;padding:0;}"
            "QPushButton:hover{background:#FFD1E6;border-color:#FF287F;}"
            if active else ""
        )
        self.mic.setToolTip(tip)
        if text.startswith("Transcribing"):
            self.body.set_state("thinking")
        elif not active and self.body.ui_state == "listening":
            self.body.set_state("idle")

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
                self.body.set_state("listening")
                self.hold=time.monotonic()+7
                self.transcript.setText("Listening again")
                self.reply.setText(retry)
                self.shape(self.progress)
            return
        if not text:
            if in_chat:return
            self.display(True)
            self.body.set_state("listening")
            self.hold = time.monotonic()+7
            self.transcript.setText('Hey Gwen')
            QTimer.singleShot(7100,self.timeout)
            self.reply.setText("Listening…")
            self.shape(self.progress)
        else:
            self.run_command(text,True,chat_only=in_chat or self.isHidden())

    def timeout(self):
        if self.transcript.text()=="Hey Gwen" and time.monotonic() >= self.hold-.5:
            self.body.set_state("idle")
            self.reply.setText("Say Hey Gwen to start again.")
            self.shape(self.progress)

    def stream_reply(self,fragment):
        self.chat.stream(fragment)
        if not self.chat_only:
            self.reply.setText(self.chat.partial.text())
            self.shape(self.progress)

    def show_progress(self,text):
        if self.thinking:
            self.body.set_state("thinking")
            self.chat.input.setPlaceholderText(text)
            if not self.chat_only:
                self.reply.setText(text)
                self.shape(self.progress)

    def review(self,steps,result):
        if self.desktop_stop.is_set():
            result["done"].set()
            return
        parent = self.chat if self.chat_only else self
        box = QMessageBox(parent)
        box.setWindowTitle("GWEN")
        box.setTextFormat(Qt.PlainText)
        box.setText("Approve these actions?")
        box.setStyleSheet("QMessageBox {background:#FFF9FC;} QLabel {color:#20142E;} QPushButton {background:#FFE4F0;color:#20142E;border:1px solid #FFC4DE;padding:7px 18px;border-radius:12px;font-weight:600;} QPushButton:hover {background:#FFD0E5;border-color:#FF287F;}")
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
        if not chat_only:
            self.body.set_state("thinking")
            self.reply.setText("Thinking...")
            self.shape(self.progress)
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
        lowered = message.lower()
        is_error = any(k in lowered for k in (
            "couldn't", "unavailable", "denied", "timed out", "failed", "error", "stopped", "cancelled"
        ))
        if not self.chat_only:
            self.reply.setText(message)
            self.reply.setToolTip(message)
            self.hold = time.monotonic()+max(5,len(message)/14)
            if spoken:
                self.body.set_state("speaking")
            else:
                self.body.set_state("error" if is_error else "success")
            if self.expanded:
                self.shape(self.progress)
        if spoken:
            self.busy.set()
            def speak_and_reset():
                speak(message, self.busy, self.status.emit)
                self.ui_state_changed.emit("error" if is_error else "idle")
            threading.Thread(target=speak_and_reset,daemon=True).start()

    def closeEvent(self,event):
        self.body.anim.stop()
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


