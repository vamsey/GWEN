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

from PySide6.QtGui import QRadialGradient, QPainterPath, QPen, QPalette, QFont
from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtWidgets import QMenu, QGraphicsDropShadowEffect
import math

# Shared Spider-Verse palette (aligned with the pearl Spider-Gwen notch)
SV_BG = QColor("#FFF8FC")
SV_PINK = QColor("#FF287F")
SV_SOFT_PINK = QColor("#FFD6E8")
SV_CYAN = QColor("#37DDE5")
SV_INK = QColor("#20142E")
SV_MILES_BLACK = QColor("#15121D")
SV_MILES_PLUM = QColor("#241729")
SV_MILES_RED = QColor("#E81C3E")
SV_MILES_DARK_RED = QColor("#9C0D2A")


def _sv_alpha(color, a):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def draw_radial_web(p, origin, radius, start_deg, end_deg, spokes, rings, color, width=1.0):
    """Crisp Spider-Verse concave radial webbing."""
    p.save()
    p.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    angles = [
        math.radians(start_deg + (end_deg - start_deg) * i / max(spokes - 1, 1))
        for i in range(spokes)
    ]
    for a in angles:
        end = QPointF(origin.x() + math.cos(a) * radius, origin.y() + math.sin(a) * radius)
        p.drawLine(origin, end)
    for r_frac in rings:
        r = radius * r_frac
        for i in range(len(angles) - 1):
            a1, a2 = angles[i], angles[i + 1]
            p1 = QPointF(origin.x() + math.cos(a1) * r, origin.y() + math.sin(a1) * r)
            p2 = QPointF(origin.x() + math.cos(a2) * r, origin.y() + math.sin(a2) * r)
            mid_a = (a1 + a2) * 0.5
            ctrl_r = r * 0.80
            ctrl = QPointF(origin.x() + math.cos(mid_a) * ctrl_r, origin.y() + math.sin(mid_a) * ctrl_r)
            arc = QPainterPath(p1)
            arc.quadTo(ctrl, p2)
            p.drawPath(arc)
    p.restore()


def draw_miles_crest(p, cx, cy, size, color):
    """Angular spray-inspired Miles Morales spider crest."""
    s = size / 32.0
    p.save()
    p.translate(cx, cy)
    p.scale(s, s)
    p.setBrush(color)
    p.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.MiterJoin))

    # Sharp elongated torso
    body = QPainterPath()
    body.moveTo(0, -10.5)
    body.lineTo(2.7, -5.2)
    body.lineTo(1.7, -2.0)
    body.lineTo(4.2, 2.2)
    body.lineTo(0, 12.2)
    body.lineTo(-4.2, 2.2)
    body.lineTo(-1.7, -2.0)
    body.lineTo(-2.7, -5.2)
    body.closeSubpath()
    p.drawPath(body)

    # Long sleek Miles-style V-legs sweeping up and down
    p.setBrush(Qt.NoBrush)
    legs = [
        [(-2.2, -5.0), (-6.8, -10.6), (-9.8, -15.2)],
        [(-2.8, -2.4), (-9.8, -6.2), (-14.8, -3.2)],
        [(-3.2, 0.8), (-10.8, 2.4), (-13.6, 11.4)],
        [(-2.2, 3.8), (-6.4, 8.6), (-7.2, 16.4)],
    ]
    for side in (-1, 1):
        for pts in legs:
            path = QPainterPath(QPointF(pts[0][0] * side, pts[0][1]))
            for x, y in pts[1:]:
                path.lineTo(x * side, y)
            p.drawPath(path)
    p.restore()


def draw_gwen_crest(p, cx, cy, size, color):
    """Sleek Spider-Gwen chest emblem."""
    s = size / 28.0
    p.save()
    p.translate(cx, cy)
    p.scale(s, s)
    p.setPen(QPen(color, 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(color)

    abdomen = QPainterPath()
    abdomen.moveTo(0, -2.8)
    abdomen.lineTo(3.6, 2.6)
    abdomen.lineTo(0, 10.2)
    abdomen.lineTo(-3.6, 2.6)
    abdomen.closeSubpath()
    p.drawPath(abdomen)

    head = QPainterPath()
    head.moveTo(0, -9.2)
    head.lineTo(2.4, -4.8)
    head.lineTo(0, -2.5)
    head.lineTo(-2.4, -4.8)
    head.closeSubpath()
    p.drawPath(head)

    p.setBrush(Qt.NoBrush)
    legs = [
        [(-2.0, -5.6), (-7.2, -10.8), (-10.8, -7.4)],
        [(-2.8, -2.8), (-9.8, -5.2), (-12.8, -0.6)],
        [(-3.0, 1.0), (-10.0, 2.0), (-12.0, 8.4)],
        [(-2.3, 4.4), (-6.8, 7.8), (-7.8, 12.2)],
    ]
    for side in (-1, 1):
        for pts in legs:
            path = QPainterPath(QPointF(pts[0][0] * side, pts[0][1]))
            for x, y in pts[1:]:
                path.lineTo(x * side, y)
            p.drawPath(path)
    p.restore()


def send_chat_arrow_icon():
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


def _draw_halftone_cluster(p, origin_x, origin_y, cols, rows, spacing, dx_sign, dy_sign, color, base_alpha, max_r=2.1, cyan_accent=False):
    p.save()
    p.setPen(Qt.NoPen)
    for r in range(rows):
        for c in range(cols):
            x = origin_x + dx_sign * (c * spacing + (spacing * 0.5 if r % 2 else 0))
            y = origin_y + dy_sign * (r * spacing)
            falloff = max(0.0, 1.0 - math.hypot(c / max(cols, 1), r / max(rows, 1)))
            if falloff <= 0.06:
                continue
            rad = 0.7 + (max_r - 0.7) * falloff
            col = SV_CYAN if (cyan_accent and (c + r) % 5 == 0) else color
            p.setBrush(_sv_alpha(col, base_alpha * falloff))
            p.drawEllipse(QPointF(x, y), rad, rad)
    p.restore()


class ComicLogo(QWidget):
    """Bold slightly italic GWEN header lettering with subtle Spider-Verse split."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(92, 32)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.TextAntialiasing)
        f = QFont("Segoe UI", 14, QFont.Black)
        f.setItalic(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 3.0)
        p.setFont(f)
        rect = self.rect()
        # Subtle cyan/pink Spider-Verse chromatic offset
        p.setPen(_sv_alpha(SV_CYAN, 0.72))
        p.drawText(rect.translated(-1, 1), Qt.AlignVCenter | Qt.AlignLeft, "GWEN")
        p.setPen(_sv_alpha(SV_PINK, 0.72))
        p.drawText(rect.translated(1, -1), Qt.AlignVCenter | Qt.AlignLeft, "GWEN")
        p.setPen(SV_INK)
        p.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, "GWEN")
        p.end()


class ComicHeroTitle(QWidget):
    """Graphic-novel hero title with clean ink + pink/cyan pop."""
    def __init__(self, text="Hey, I'm Gwen.", parent=None):
        super().__init__(parent)
        self.text = text
        self.setFixedSize(420, 58)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.TextAntialiasing)
        f = QFont("Segoe UI", 30, QFont.Black)
        f.setItalic(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, -0.5)
        p.setFont(f)
        r = self.rect()
        p.setPen(_sv_alpha(SV_CYAN, 0.55))
        p.drawText(r.translated(-2, 2), Qt.AlignCenter, self.text)
        p.setPen(_sv_alpha(SV_PINK, 0.75))
        p.drawText(r.translated(2, 2), Qt.AlignCenter, self.text)
        p.setPen(SV_INK)
        p.drawText(r, Qt.AlignCenter, self.text)
        p.end()


class ComicAvatarBadge(QWidget):
    """Hero Gwen mask inside a crisp comic halftone double-ring badge."""
    def __init__(self, icon, parent=None):
        super().__init__(parent)
        self.icon = icon
        self.setFixedSize(134, 134)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        # Faint halftone burst ring
        p.setPen(Qt.NoPen)
        for i in range(16):
            a = math.tau * i / 16.0
            rx = cx + math.cos(a) * 57
            ry = cy + math.sin(a) * 57
            col = SV_CYAN if i % 4 == 0 else SV_PINK
            p.setBrush(_sv_alpha(col, 0.28 if i % 2 else 0.16))
            p.drawEllipse(QPointF(rx, ry), 2.8 if i % 2 else 1.9, 2.8 if i % 2 else 1.9)

        # Comic offset disc shadow
        p.setBrush(_sv_alpha(SV_CYAN, 0.38))
        p.drawEllipse(QPointF(cx - 3, cy + 4), 48, 48)
        p.setBrush(_sv_alpha(SV_PINK, 0.30))
        p.drawEllipse(QPointF(cx + 3, cy + 3), 48, 48)

        # Crisp pearl disc + ink ring
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(SV_INK, 2.0))
        p.drawEllipse(QPointF(cx, cy), 47, 47)

        # Delicate pink hood-web whisper inside badge
        p.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), 45.5, 45.5)
        p.setClipPath(clip)
        draw_radial_web(p, QPointF(cx - 38, cy - 38), 64, 10, 82, 5, (0.35, 0.62, 0.88), _sv_alpha(SV_PINK, 0.18), 1.0)
        p.restore()

        # Draw Gwen mask centered with breathing room inside the crisp ring
        pm = self.icon.pixmap(70, 70)
        p.drawPixmap(int(cx - 35), int(cy - 34), pm)
        p.end()


class ComicAvatarSmall(QWidget):
    """Compact framed Gwen avatar beside assistant speech bubbles."""
    def __init__(self, icon, parent=None):
        super().__init__(parent)
        self.icon = icon
        self.setFixedSize(36, 36)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        p.setPen(Qt.NoPen)
        p.setBrush(_sv_alpha(SV_CYAN, 0.45))
        p.drawEllipse(QPointF(cx + 1.5, cy + 2.0), 15.5, 15.5)
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(SV_INK, 1.4))
        p.drawEllipse(QPointF(cx, cy), 15.2, 15.2)
        p.drawPixmap(int(cx - 12), int(cy - 12), self.icon.pixmap(24, 24))
        p.end()


class ComicBubble(QWidget):
    """Themed speech bubble: Miles Morales suit (user) or Spider-Gwen suit (assistant)."""
    def __init__(self, text, user=False, parent=None):
        super().__init__(parent)
        self.user = user
        self.pad_shadow_r = 4
        self.pad_shadow_b = 5
        self.tail_w = 8

        layout = QHBoxLayout(self)
        if user:
            layout.setContentsMargins(18, 12, 42 + self.tail_w + self.pad_shadow_r, 12 + self.pad_shadow_b)
        else:
            layout.setContentsMargins(20 + self.tail_w, 12, 42 + self.pad_shadow_r, 12 + self.pad_shadow_b)
        layout.setSpacing(0)

        self.label = QLabel(text)
        self.label.setObjectName("message")
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if user:
            self.label.setStyleSheet("color:#FFF9FB; font:600 14.5px 'Segoe UI'; background:transparent;")
        else:
            self.label.setStyleSheet("color:#20142E; font:500 14.5px 'Segoe UI'; background:transparent;")
        layout.addWidget(self.label)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        sr = self.pad_shadow_r
        sb = self.pad_shadow_b
        tw = self.tail_w
        if self.user:
            rect = QRectF(1.0, 1.0, self.width() - tw - sr - 2.0, self.height() - sb - 2.0)
        else:
            rect = QRectF(tw + 1.0, 1.0, self.width() - tw - sr - 2.0, self.height() - sb - 2.0)

        bubble = QPainterPath()
        bubble.addRoundedRect(rect, 17, 17)

        # Comic speech-bubble pointer tail
        tail = QPainterPath()
        if self.user:
            base_y = rect.bottom() - 16
            tail.moveTo(rect.right() - 1.5, base_y - 5)
            tail.lineTo(rect.right() + tw - 1.0, rect.bottom() - 5)
            tail.lineTo(rect.right() - 2.5, rect.bottom() - 9)
        else:
            base_y = rect.bottom() - 16
            tail.moveTo(rect.left() + 1.5, base_y - 5)
            tail.lineTo(rect.left() - tw + 1.0, rect.bottom() - 5)
            tail.lineTo(rect.left() + 2.5, rect.bottom() - 9)
        tail.closeSubpath()
        bubble = bubble.united(tail)

        # Crisp Spider-Verse hard offset shadow
        p.save()
        p.setPen(Qt.NoPen)
        if self.user:
            p.translate(3.2, 3.6)
            p.setBrush(_sv_alpha(SV_MILES_RED, 0.42))
        else:
            p.translate(3.0, 3.5)
            p.setBrush(_sv_alpha(SV_CYAN, 0.34))
        p.drawPath(bubble)
        p.restore()

        # Suit surface fill & artwork clipped strictly inside the speech bubble
        p.save()
        p.setClipPath(bubble)
        if self.user:
            self._paint_miles_suit(p, rect)
        else:
            self._paint_gwen_suit(p, rect)
        p.restore()

        # Crisp comic-ink outline
        if self.user:
            stroke = QLinearGradient(rect.topLeft(), rect.bottomRight())
            stroke.setColorAt(0.0, _sv_alpha(SV_MILES_RED, 0.90))
            stroke.setColorAt(0.55, _sv_alpha(QColor("#A3112D"), 0.85))
            stroke.setColorAt(1.0, _sv_alpha(SV_MILES_RED, 0.95))
            p.setPen(QPen(stroke, 1.5))
        else:
            p.setPen(QPen(SV_INK, 1.35))
        p.setBrush(Qt.NoBrush)
        p.drawPath(bubble)
        p.end()

    def _paint_miles_suit(self, p, rect):
        # Matte obsidian-black Miles Morales suit gradient
        bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
        bg.setColorAt(0.0, QColor("#12101A"))
        bg.setColorAt(0.58, QColor("#1C1422"))
        bg.setColorAt(1.0, QColor("#29101C"))
        p.fillRect(rect.adjusted(-10, -2, 12, 4), bg)

        # Subtle crimson ambient glow around crest side
        glow = QRadialGradient(QPointF(rect.right() - 18, rect.top() + 14), max(rect.width() * 0.55, 90))
        glow.setColorAt(0.0, _sv_alpha(SV_MILES_RED, 0.24))
        glow.setColorAt(1.0, _sv_alpha(SV_MILES_RED, 0.0))
        p.fillRect(rect.adjusted(-10, -2, 12, 4), glow)

        # Signature Miles red radial spiderweb fanning from top-right
        web_r = max(72.0, min(155.0, rect.width() * 0.68))
        draw_radial_web(
            p, QPointF(rect.right() + 4, rect.top() - 4), web_r,
            96, 178, 6, (0.28, 0.52, 0.76, 1.0),
            _sv_alpha(SV_MILES_RED, 0.34), 1.15
        )

        # Secondary subtle web echo bottom-left
        draw_radial_web(
            p, QPointF(rect.left() - 6, rect.bottom() + 6), 54,
            -84, -8, 4, (0.42, 0.75),
            _sv_alpha(SV_MILES_RED, 0.18), 0.95
        )

        # Micro crimson halftone fade bottom-left
        _draw_halftone_cluster(
            p, rect.left() + 8, rect.bottom() - 6,
            6, 3, 7.5, 1, -1, SV_MILES_RED, 0.22, max_r=1.7
        )

        # Iconic Miles Morales spray-style spider crest watermark (far right)
        crest_size = min(35.0, max(24.0, rect.height() * 0.74))
        draw_miles_crest(
            p, rect.right() - 22, rect.center().y() + 1,
            crest_size, _sv_alpha(SV_MILES_RED, 0.50)
        )

        # Subtle dark scrim across text zone for effortless legibility
        scrim = QLinearGradient(rect.left(), 0, rect.right(), 0)
        scrim.setColorAt(0.0, QColor(16, 13, 24, 90))
        scrim.setColorAt(0.68, QColor(16, 13, 24, 55))
        scrim.setColorAt(1.0, QColor(16, 13, 24, 0))
        p.fillRect(rect, scrim)

        # Razor-thin crimson top highlight line
        p.setPen(QPen(_sv_alpha(QColor("#FF5873"), 0.50), 1.0))
        p.drawLine(QPointF(rect.left() + 16, rect.top() + 1.2), QPointF(rect.right() - 16, rect.top() + 1.2))

    def _paint_gwen_suit(self, p, rect):
        # Crisp Spider-Gwen pearl-white suit base with soft pink hood blush
        bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
        bg.setColorAt(0.0, QColor("#FFFFFF"))
        bg.setColorAt(0.65, QColor("#FFF9FC"))
        bg.setColorAt(1.0, QColor("#FFF0F7"))
        p.fillRect(rect.adjusted(-12, -2, 10, 4), bg)

        # Signature dark-ink angled side-shoulder suit sliver at far top-right
        lapel = QPainterPath()
        lapel.moveTo(rect.right() - 34, rect.top() - 2)
        lapel.lineTo(rect.right() + 4, rect.top() - 2)
        lapel.lineTo(rect.right() + 4, rect.top() + 26)
        lapel.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(_sv_alpha(SV_INK, 0.085))
        p.drawPath(lapel)

        # Thin pink + cyan suit seam stripes along the top-right lapel edge
        p.setPen(QPen(_sv_alpha(SV_PINK, 0.52), 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(rect.right() - 32, rect.top() - 1), QPointF(rect.right() + 2, rect.top() + 25))
        p.setPen(QPen(_sv_alpha(SV_CYAN, 0.62), 1.3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(rect.right() - 25, rect.top() - 1), QPointF(rect.right() + 2, rect.top() + 20))

        # Gwen's iconic pink hood web fanning from top-left
        web_r = max(62.0, min(128.0, rect.width() * 0.52))
        draw_radial_web(
            p, QPointF(rect.left() - 4, rect.top() - 4), web_r,
            4, 82, 5, (0.30, 0.55, 0.80, 1.0),
            _sv_alpha(SV_PINK, 0.14), 0.95
        )

        # Whisper halftone dots fading from bottom-right
        _draw_halftone_cluster(
            p, rect.right() - 8, rect.bottom() - 7,
            7, 3, 7.8, -1, -1, SV_PINK, 0.13, max_r=1.8, cyan_accent=True
        )

        # Gwen's Spider-Woman crest watermark on the right (with subtle cyan split)
        crest_size = min(32.0, max(22.0, rect.height() * 0.70))
        draw_gwen_crest(
            p, rect.right() - 23, rect.center().y() + 1,
            crest_size, _sv_alpha(SV_CYAN, 0.16)
        )
        draw_gwen_crest(
            p, rect.right() - 21.5, rect.center().y(),
            crest_size, _sv_alpha(SV_PINK, 0.22)
        )

        # Left vertical cyan suit accent pip
        p.setPen(Qt.NoPen)
        p.setBrush(_sv_alpha(SV_CYAN, 0.78))
        p.drawRoundedRect(QRectF(rect.left() + 8, rect.top() + 11, 2.8, max(12.0, rect.height() - 22)), 1.4, 1.4)

        # Soft white readability scrim behind message text
        scrim = QLinearGradient(rect.left(), 0, rect.right(), 0)
        scrim.setColorAt(0.0, QColor(255, 255, 255, 115))
        scrim.setColorAt(0.75, QColor(255, 255, 255, 85))
        scrim.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(rect, scrim)


CHAT_STYLE = """
QWidget {color:#20142E; font:15px 'Segoe UI';}
QPushButton {border:1.4px solid #20142E; background:#FFFFFF; color:#20142E;
    border-radius:16px; padding:0 14px; min-height:34px; font:700 12.5px 'Segoe UI';}
QPushButton:hover {background:#FFE4F0; color:#C8105C; border-color:#FF287F;}
QPushButton:pressed {background:#FFD0E6;}
QPushButton:disabled {color:#A491AB; border-color:#D8C9DE; background:#FBF6FA;}
QPushButton#more {font:800 15px 'Segoe UI'; padding:0; width:36px; border-radius:16px;}
QPushButton#more::menu-indicator {image:none; width:0; height:0;}
QMenu {background:#FFF9FC; border:1.5px solid #20142E; padding:6px;}
QMenu::item {padding:8px 24px; border-radius:7px; font:600 13px 'Segoe UI'; color:#20142E;}
QMenu::item:selected {background:#FFE0EE; color:#C8105C;}
QFrame#bar {background:rgba(255,249,252,238); border-bottom:1.6px solid #20142E;}
QFrame#composer {background:#FFFFFF; border:1.8px solid #20142E; border-radius:30px;}
QLineEdit {background:transparent; border:none; color:#20142E; selection-background-color:#FFD6E8;
    selection-color:#20142E; font:500 15px 'Segoe UI';}
QPushButton#go {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF3D8E,stop:1 #D91464);
    color:white; border:1.5px solid #20142E; border-radius:22px; font:700 20px 'Segoe UI'; padding:0;}
QPushButton#go:disabled {background:#ECC9DA; border-color:#C7ADC0;}
QPushButton#go:hover {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF5BA0,stop:1 #FF287F);}
QScrollBar:vertical {width:5px; background:transparent;}
QScrollBar::handle:vertical {background:rgba(255,40,127,95); border-radius:2.5px;}
QScrollBar::handle:vertical:hover {background:#FF287F;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
"""

def lift(widget, blur, dy, color=None):
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setOffset(3 if blur <= 2 else 0, dy)
    shadow.setBlurRadius(blur)
    shadow.setColor(color or QColor(32, 20, 46, 48))
    widget.setGraphicsEffect(shadow)

class Chat(QWidget):
    def __init__(self, n):
        super().__init__()
        self.n = n
        self.setWindowTitle("GWEN")
        self.setMinimumSize(720, 510)
        self.resize(960, 660)
        self.setStyleSheet(CHAT_STYLE)
        self.gwen_icon = QIcon(str(ASSETS/"gwen.ico"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame(objectName="bar")
        header.setFixedHeight(70)
        nav = QHBoxLayout(header)
        nav.setContentsMargins(24, 0, 22, 0)
        nav.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(self.gwen_icon.pixmap(34, 34))
        nav.addWidget(mark)
        logo = ComicLogo()
        nav.addWidget(logo)
        nav.addStretch()
        self.mode = button("Offline", self.choose_mode)
        self.mode.setAccessibleName("AI mode and models")
        nav.addWidget(self.mode)
        self.mic = button("Mic off", n.toggle)
        nav.addWidget(self.mic)
        self.new = button("+  New chat", self.reset)
        nav.addWidget(self.new)
        more = QPushButton("•••", objectName="more")
        more.setAccessibleName("More options")
        more.setCursor(Qt.PointingHandCursor)
        menu = QMenu(more)
        self.notch_button = menu.addAction("Close notch", self.toggle_notch)
        self.stop_task = menu.addAction("Stop desktop task", n.desktop_stop.set)
        self.stop_task.setEnabled(False)
        menu.addAction("Hide chat", self.hide)
        menu.addAction("AI mode and models", self.choose_mode)
        menu.addAction("Check permissions", lambda: self.submit("check permissions"))
        menu.addAction("Connect Spotify", self.spotify_setup)
        menu.addAction("Disconnect Spotify", lambda: self.submit("disconnect spotify"))
        menu.addAction("Chrome setup", self.chrome_setup)
        menu.addAction("Saved memories", lambda: self.submit("list memories"))
        menu.addAction("Routines", lambda: self.submit("list routines"))
        menu.addAction("Show commands", lambda: self.submit("Help"))
        menu.addSeparator()
        menu.addAction("Quit GWEN", n.close)
        more.clicked.connect(lambda: menu.popup(more.mapToGlobal(more.rect().bottomLeft())))
        nav.addWidget(more)
        outer.addWidget(header)

        center = QWidget()
        center.setMaximumWidth(828)
        outer.addWidget(center, 1, Qt.AlignHCenter)
        center.setMinimumWidth(660)
        layout = QVBoxLayout(center)
        layout.setContentsMargins(24, 10, 24, 20)
        layout.setSpacing(10)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea,QScrollArea > QWidget > QWidget {background:transparent;}")
        self.scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        self.feed = QVBoxLayout(content)
        self.feed.setContentsMargins(6, 12, 8, 12)
        self.feed.setSpacing(14)
        self.feed.addStretch()

        self.intro = QWidget()
        hello = QVBoxLayout(self.intro)
        hello.setContentsMargins(0, 0, 0, 0)
        hello.setSpacing(8)
        hero = ComicAvatarBadge(self.gwen_icon)
        hello.addWidget(hero, 0, Qt.AlignCenter)
        welcome = ComicHeroTitle("Hey, I'm Gwen.")
        hello.addWidget(welcome, 0, Qt.AlignCenter)
        self.hint = QLabel()
        self.hint.setStyleSheet("color:#6A4E74; font:600 15px 'Segoe UI';")
        hello.addWidget(self.hint, 0, Qt.AlignCenter)
        hello.addSpacing(12)
        suggestions = QHBoxLayout()
        suggestions.setSpacing(10)
        self.notch_control = button("Close notch", self.toggle_notch)
        self.mic_control = button("Mute mic", n.toggle)
        for btn in (self.notch_control, self.mic_control):
            lift(btn, 0, 3, QColor(255, 40, 127, 72))
        cmd_btn = button("Show commands", lambda: self.submit("Help"))
        lift(cmd_btn, 0, 3, QColor(55, 221, 229, 95))
        suggestions.addWidget(self.notch_control)
        suggestions.addWidget(self.mic_control)
        suggestions.addWidget(cmd_btn)
        hello.addLayout(suggestions)
        self.feed.addWidget(self.intro, 0, Qt.AlignCenter)
        self.feed.addStretch()
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addWidget(self.scroll, 1)
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _, m: bar.setValue(m))

        composer = QFrame(objectName="composer")
        composer.setFixedHeight(62)
        lift(composer, 0, 4, QColor(255, 40, 127, 68))
        row = QHBoxLayout(composer)
        row.setContentsMargins(22, 0, 9, 0)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Message Gwen…")
        palette = self.input.palette()
        palette.setColor(QPalette.PlaceholderText, QColor("#8F7396"))
        self.input.setPalette(palette)
        self.input.setMaxLength(450)
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input)
        self.send = button("", lambda: self.submit(), "go")
        self.send.setIcon(send_chat_arrow_icon())
        self.send.setIconSize(QSize(18, 18))
        self.send.setAccessibleName("Send message")
        self.send.setFixedSize(44, 44)
        row.addWidget(self.send)
        layout.addWidget(composer)

        self.status = QLabel()
        self.status.setStyleSheet("color:#6F5577; font:600 11.5px 'Segoe UI';")
        layout.addWidget(self.status, 0, Qt.AlignCenter)
        self.partial = None
        self.set_mic(n.mic.text())
        self.center = center

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # Pearl comic paper base
        base = QLinearGradient(0, 0, w, h)
        base.setColorAt(0.0, QColor("#FFF9FC"))
        base.setColorAt(0.5, QColor("#FFF5FA"))
        base.setColorAt(1.0, QColor("#FBF4FC"))
        p.fillRect(self.rect(), base)

        # Soft Spider-Verse ambient corner washes (Gwen pink/cyan vs. subtle Miles crimson corner)
        washes = [
            (0.06, 0.22, 0.48, SV_SOFT_PINK, 0.56),
            (0.95, 0.14, 0.40, SV_CYAN, 0.11),
            (0.96, 0.90, 0.42, SV_MILES_RED, 0.10),
            (0.04, 0.94, 0.36, QColor("#E2DCFF"), 0.42),
        ]
        for rx, ry, rad, col, alpha in washes:
            g = QRadialGradient(QPointF(rx * w, ry * h), rad * w)
            g.setColorAt(0.0, _sv_alpha(col, alpha))
            g.setColorAt(1.0, _sv_alpha(col, 0.0))
            p.fillRect(self.rect(), g)

        # Ben-Day halftone comic dot matrices tucked cleanly into corners
        _draw_halftone_cluster(p, w - 12, 82, 16, 12, 11.0, -1, 1, SV_PINK, 0.13, max_r=2.5, cyan_accent=True)
        _draw_halftone_cluster(p, 12, h - 12, 16, 11, 11.0, 1, -1, SV_PINK, 0.12, max_r=2.4, cyan_accent=True)
        _draw_halftone_cluster(p, w - 12, h - 12, 11, 8, 10.5, -1, -1, SV_MILES_RED, 0.11, max_r=2.2)

        # Subtle comic-book diagonal speed lines along outer side margins (never behind central text)
        p.save()
        for side in (0, 1):
            for i in range(6):
                y0 = 110 + i * 74
                length = 42 + (i % 3) * 20
                col = SV_CYAN if i % 3 == 1 else (SV_MILES_RED if (side == 1 and i > 3) else SV_PINK)
                p.setPen(QPen(_sv_alpha(col, 0.13), 1.2, Qt.SolidLine, Qt.RoundCap))
                if side == 0:
                    p.drawLine(QPointF(-6, y0), QPointF(length, y0 - length * 0.44))
                else:
                    p.drawLine(QPointF(w + 6, y0 + 20), QPointF(w - length, y0 + 20 + length * 0.44))
        p.restore()

        # Subtle opposing corner spiderwebs (Gwen top-left, Miles bottom-right)
        draw_radial_web(p, QPointF(0, 68), 118, 6, 84, 6, (0.28, 0.52, 0.76, 1.0), _sv_alpha(SV_PINK, 0.15), 1.05)
        draw_radial_web(p, QPointF(w, h), 132, 186, 264, 6, (0.28, 0.52, 0.76, 1.0), _sv_alpha(SV_MILES_RED, 0.15), 1.05)

        # Faint graphic-novel angled comic panel divider lines in background
        p.save()
        p.setPen(QPen(_sv_alpha(SV_INK, 0.055), 1.2))
        p.drawLine(QPointF(w * 0.04, 86), QPointF(w * 0.96, 86))
        p.drawLine(QPointF(18, 92), QPointF(18, h - 18))
        p.drawLine(QPointF(w - 18, 92), QPointF(w - 18, h - 18))
        p.drawLine(QPointF(18, h - 18), QPointF(w - 18, h - 18))
        # Subtle Spider-Verse corner registration ticks
        p.setPen(QPen(_sv_alpha(SV_CYAN, 0.55), 2.0))
        p.drawLine(QPointF(18, 92), QPointF(42, 92))
        p.drawLine(QPointF(18, 92), QPointF(18, 116))
        p.setPen(QPen(_sv_alpha(SV_MILES_RED, 0.50), 2.0))
        p.drawLine(QPointF(w - 18, h - 18), QPointF(w - 42, h - 18))
        p.drawLine(QPointF(w - 18, h - 18), QPointF(w - 18, h - 42))
        p.restore()

        # Thin pink -> cyan comic accent stripe right beneath the header bar
        stripe = QLinearGradient(0, 70, w, 70)
        stripe.setColorAt(0.0, _sv_alpha(SV_PINK, 0.85))
        stripe.setColorAt(0.5, _sv_alpha(SV_SOFT_PINK, 0.70))
        stripe.setColorAt(1.0, _sv_alpha(SV_CYAN, 0.85))
        p.fillRect(QRectF(0, 70, w, 3), stripe)
        p.end()

    def set_mic(self, text):
        active = text.startswith(("Listening", "Transcribing"))
        self.mic.setText("Mic on" if active else "Mic off")
        self.mic_control.setText("Mute mic" if active else "Enable mic")
        self.mic.setToolTip("Mute microphone" if active else "Enable microphone")
        self.mic.setStyleSheet(
            "background:#E8FFF5; color:#0B7A56; border:1.4px solid #1BBF88;"
            if active else
            "background:#FFF0F7; color:#A81A58; border:1.4px solid #20142E;"
        )
        self.hint.setText("Say “Hey Gwen” or type a message." if active else "Type a message or turn on the mic to talk.")
        self.mic_status = text
        cloud = os.getenv("GWEN_PROVIDER") in ai_settings.PROVIDERS
        provider = os.getenv("GWEN_PROVIDER", "local")
        label = "Online" if cloud else {"ollama": "Ollama", "remote": "Remote"}.get(provider, "Offline")
        self.mode.setText(label + "  ▾")
        self.mode.setStyleSheet("background:#FFE2EF; color:#A71758; border:1.4px solid #FF287F;" if cloud else "")
        models = ai_settings.PROVIDERS[provider][0] if cloud else "Qwen 0.5B"
        self.status.setText(models + "   ·   " + text)

    def spotify_setup(self):
        import re, integrations
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        path = integrations.DATA/"spotify.id"
        if not (integrations.DATA/"spotify.dpapi").exists():
            value, ok = QInputDialog.getText(self, "Spotify sign-in",
                "Create an app at developer.spotify.com/dashboard with redirect URI\n"
                "http://127.0.0.1:8888/callback\nEnter the public Client ID only. Never enter a secret.",
                text=path.read_text() if path.exists() else os.getenv("SPOTIFY_CLIENT_ID", ""))
            if not ok: return
            if not re.fullmatch("[a-fA-F0-9]{32}", value.strip()):
                QMessageBox.warning(self, "Spotify", "Expected a 32-character Spotify Client ID.")
                return
            path.write_text(value.strip())
        self.submit("connect spotify")

    def chrome_setup(self):
        import integrations
        from PySide6.QtWidgets import QMessageBox
        if not (integrations.EXTENSION/"manifest.json").is_file():
            QMessageBox.warning(self, "Chrome", "Run setup_jarvis.py first.")
            return
        if QMessageBox.question(self, "Chrome setup",
                "Jarvis Control can read and change pages on all sites. Install only if you trust it.\n\n"
                "In chrome://extensions enable Developer mode, choose Load unpacked and paste the folder path.\n\n"
                "Copy the path to the clipboard and start the local bridge?") == QMessageBox.Yes:
            QApplication.clipboard().setText(str(integrations.EXTENSION.resolve()))
            (integrations.DATA/"chrome.enabled").touch()
            self.submit("chrome status")

    def choose_mode(self):
        menu = QMenu(self)
        provider = os.getenv("GWEN_PROVIDER", "local")
        modes = {"local": "Offline    Qwen", **{k: v[0] for k, v in ai_settings.PROVIDERS.items()}}
        for key, label in modes.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(provider == key)
            action.triggered.connect(lambda checked=False, p=key: self.switch_mode(p != "local", provider=p))
        menu.addSeparator()
        keys = menu.addMenu("API keys")
        for key, (label, _, _, _) in ai_settings.PROVIDERS.items():
            exists = ai_settings.key_path(key).exists()
            keys.addAction(("Replace " if exists else "Save ") + label + " and select...",
                           lambda checked=False, p=key: self.switch_mode(True, True, p))
            if exists:
                keys.addAction("Forget " + label + " key...", lambda checked=False, p=key: self.forget_key(p))
        menu.exec(self.mode.mapToGlobal(self.mode.rect().bottomLeft()))
        menu.deleteLater()

    def switch_mode(self, online, replace=False, provider="groq"):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        if self.n.thinking:
            QMessageBox.information(self, "GWEN", "Wait for the current task to finish.")
            return
        try:
            if online and (replace or not ai_settings.key_path(provider).exists()):
                label, _, _, site = ai_settings.PROVIDERS[provider]
                dialog = QInputDialog(self)
                dialog.setWindowTitle(label)
                dialog.setStyleSheet("QInputDialog {background:#FFF9FC;} QLabel,QLineEdit,QPushButton {color:#20142E;} QLineEdit,QPushButton {background:white;border:1.3px solid #20142E;border-radius:10px;padding:8px;}")
                dialog.setLabelText(f"{label} receives up to four prior chat exchanges and planning text. Charges may apply.\n"
                    f"Get a key at {site}\nSave encrypted for this Windows account and select this model.")
                dialog.setTextEchoMode(QLineEdit.Password)
                dialog.setTextValue("")
                if not dialog.exec():
                    dialog.deleteLater()
                    return
                key = dialog.textValue().strip()
                dialog.setTextValue("")
                dialog.deleteLater()
                if self.n.thinking: return
                ai_settings.save(key, provider)
            ai_settings.activate(online, provider=provider)
            self.n.brain.targets.clear()
            self.n.brain.history.clear()
            self.set_mic(self.mic_status)
        except ValueError as exc:
            QMessageBox.warning(self, "GWEN", str(exc))
        except Exception:
            QMessageBox.warning(self, "GWEN", "Could not access the saved settings. Try replacing the key.")

    def forget_key(self, provider="groq"):
        from PySide6.QtWidgets import QMessageBox
        if self.n.thinking: return
        active = os.getenv("GWEN_PROVIDER") == provider
        prompt = "Remove the saved " + ai_settings.PROVIDERS[provider][0] + " key"
        if QMessageBox.question(self, "GWEN", prompt + (" and switch to Offline?" if active else "?"),
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes: return
        try:
            if self.n.thinking: return
            if active:
                ai_settings.activate(False)
                self.n.brain.targets.clear()
                self.n.brain.history.clear()
                self.set_mic(self.mic_status)
            ai_settings.key_path(provider).unlink(missing_ok=True)
        except Exception:
            QMessageBox.warning(self, "GWEN", "Could not remove the saved key.")

    def stream(self, fragment):
        if self.partial is None:
            self.add("")
            self.partial = self.feed.itemAt(self.feed.count()-1).widget().findChild(QLabel, "message")
            self.send.setEnabled(False)
            self.new.setEnabled(False)
        self.partial.setText(self.partial.text() + fragment)
        self.fit_bubbles()

    def set_notch_visible(self, visible):
        title = "Close notch" if visible else "Activate notch"
        self.notch_button.setText(title)
        self.notch_control.setText(title)

    def toggle_notch(self):
        if self.n.isHidden():
            self.n.restore_notch()
        else:
            self.n.turn_off_notch()

    def closeEvent(self, event):
        # The notch owns the assistant's lifetime. Closing chat only hides chat.
        event.ignore()
        self.hide()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def reset(self):
        if self.n.thinking: return
        while self.feed.count() > 3:
            self.feed.takeAt(3).widget().deleteLater()
        self.n.brain.targets.clear()
        self.n.brain.history.clear()
        self.input.clear()
        self.n.hide_panel()
        self.feed.setStretch(2, 1)
        self.intro.show()
        self.hint.show()

    def add(self, text, user=False):
        if self.partial is not None:
            self.partial.setText(text)
            self.partial = None
            self.fit_bubbles()
            self.send.setEnabled(True)
            self.new.setEnabled(True)
            self.input.setPlaceholderText("Message Gwen…")
            return
        self.feed.setStretch(2, 0)
        self.intro.hide()
        self.hint.hide()

        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        bubble = ComicBubble(text, user=user)
        if user:
            row.addStretch()
            row.addWidget(bubble)
        else:
            avatar = ComicAvatarSmall(self.gwen_icon)
            row.addWidget(avatar, 0, Qt.AlignBottom)
            row.addWidget(bubble)
            row.addStretch()
        self.feed.addWidget(row_widget)
        self.fit_bubbles()
        self.send.setEnabled(not user)
        self.new.setEnabled(not user)
        self.input.setPlaceholderText("Thinking…" if user else "Message Gwen…")
        if self.feed.count() > 104:
            self.feed.takeAt(3).widget().deleteLater()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.center.setFixedWidth(min(828, self.width() - 36))
        QTimer.singleShot(0, self.fit_bubbles)

    def fit_bubbles(self):
        viewport_w = self.scroll.viewport().width()
        max_label_w = max(180, int(viewport_w * 0.64))
        for i in range(3, self.feed.count()):
            item_widget = self.feed.itemAt(i).widget()
            if not item_widget:
                continue
            label = item_widget.findChild(QLabel, "message")
            if not label:
                continue
            natural = label.fontMetrics().horizontalAdvance(label.text()) + 26
            # Guarantee enough width so Miles/Gwen suit crests & webs breathe gracefully
            label.setFixedWidth(min(max_label_w, max(110, natural)))
            bubble = item_widget.findChild(ComicBubble)
            if bubble:
                bubble.updateGeometry()
                bubble.update()

    def submit(self, command=None):
        text = command or self.input.text().strip()
        if text and not self.n.thinking:
            if not command: self.input.clear()
            self.n.run_command(text, False, chat_only=True)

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

