"""Custom Spider-Verse chat widgets, icons, and stylesheets for GWEN's desktop UI."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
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
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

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

CALC_STYLE = """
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

CHAT_STYLE = """
QWidget {color:#FAF8FF; font:15px 'Segoe UI';}
QPushButton {background:rgba(24,22,41,186); border:1px solid rgba(255,255,255,48);
    border-radius:16px; padding:0 14px; min-height:34px; font:600 13px 'Segoe UI';}
QPushButton:hover, QPushButton:focus {background:#40354E; border-color:#FFA6CB;}
QPushButton:pressed {background:#563B55;}
QPushButton:disabled {color:#9C94A9;}
QPushButton#new {background:#FFF3F8;color:#231729;border:none;}
QPushButton#new:hover {background:#FFBED9;}
QPushButton#more {padding:0; width:34px; border-radius:17px;}
QMenu {background:#201E30; border:1px solid #49465A; padding:6px;}
QMenu::item {padding:8px 24px; border-radius:7px; font:500 13px 'Segoe UI';}
QMenu::item:selected {background:#443449; color:#FFC3DD;}
QMenu::item:disabled {color:#9892A9;}
QMenu::separator {height:1px;background:#433C50;margin:5px 10px;}
QDialog, QMessageBox, QInputDialog {background:#201E30;}
QFrame#bar {background:transparent;}
QFrame#composer {background:rgba(28,26,44,238); border:1px solid rgba(255,255,255,77); border-radius:29px;}
QLineEdit {background:transparent; border:none; color:white; selection-background-color:#AF376A;
    selection-color:white; font:15px 'Segoe UI';}
QPushButton#go {background:#EA307D; border:none; border-radius:21px; padding:0;}
QPushButton#go:disabled {background:#55415B;}
QPushButton#go:hover {background:#FF5299;}
QScrollBar:vertical {width:5px; background:transparent;}
QScrollBar::handle:vertical {background:rgba(255,255,255,110);border-radius:2px;min-height:22px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}
"""


def _sv_alpha(color, a):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def button(text, slot, name=""):
    b = QPushButton(text, objectName=name)
    b.clicked.connect(slot)
    b.setCursor(Qt.PointingHandCursor)
    return b


def line_icon(path, color="#FFF5FC"):
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{path}" stroke="{color}" stroke-width="1.8" fill="none" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    pix = QPixmap(48, 48)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pix)


def lift(widget, blur, dy, color=None):
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setOffset(3 if blur <= 2 else 0, dy)
    shadow.setBlurRadius(blur)
    shadow.setColor(color or QColor(32, 20, 46, 48))
    widget.setGraphicsEffect(shadow)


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


def _draw_halftone_cluster(
    p, origin_x, origin_y, cols, rows, spacing, dx_sign, dy_sign,
    color, base_alpha, max_r=2.1, cyan_accent=False,
):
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

        tail = QPainterPath()
        base_y = rect.bottom() - 16
        if self.user:
            tail.moveTo(rect.right() - 1.5, base_y - 5)
            tail.lineTo(rect.right() + tw - 1.0, rect.bottom() - 5)
            tail.lineTo(rect.right() - 2.5, rect.bottom() - 9)
        else:
            tail.moveTo(rect.left() + 1.5, base_y - 5)
            tail.lineTo(rect.left() - tw + 1.0, rect.bottom() - 5)
            tail.lineTo(rect.left() + 2.5, rect.bottom() - 9)
        tail.closeSubpath()
        bubble = bubble.united(tail)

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

        p.save()
        p.setClipPath(bubble)
        if self.user:
            self._paint_miles_suit(p, rect)
        else:
            self._paint_gwen_suit(p, rect)
        p.restore()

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
        bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
        bg.setColorAt(0.0, QColor("#12101A"))
        bg.setColorAt(0.58, QColor("#1C1422"))
        bg.setColorAt(1.0, QColor("#29101C"))
        p.fillRect(rect.adjusted(-10, -2, 12, 4), bg)

        glow = QRadialGradient(QPointF(rect.right() - 18, rect.top() + 14), max(rect.width() * 0.55, 90))
        glow.setColorAt(0.0, _sv_alpha(SV_MILES_RED, 0.24))
        glow.setColorAt(1.0, _sv_alpha(SV_MILES_RED, 0.0))
        p.fillRect(rect.adjusted(-10, -2, 12, 4), glow)

        web_r = max(72.0, min(155.0, rect.width() * 0.68))
        draw_radial_web(
            p, QPointF(rect.right() + 4, rect.top() - 4), web_r,
            96, 178, 6, (0.28, 0.52, 0.76, 1.0),
            _sv_alpha(SV_MILES_RED, 0.34), 1.15,
        )
        draw_radial_web(
            p, QPointF(rect.left() - 6, rect.bottom() + 6), 54,
            -84, -8, 4, (0.42, 0.75),
            _sv_alpha(SV_MILES_RED, 0.18), 0.95,
        )
        _draw_halftone_cluster(
            p, rect.left() + 8, rect.bottom() - 6,
            6, 3, 7.5, 1, -1, SV_MILES_RED, 0.22, max_r=1.7,
        )
        crest_size = min(35.0, max(24.0, rect.height() * 0.74))
        draw_miles_crest(
            p, rect.right() - 22, rect.center().y() + 1,
            crest_size, _sv_alpha(SV_MILES_RED, 0.50),
        )
        scrim = QLinearGradient(rect.left(), 0, rect.right(), 0)
        scrim.setColorAt(0.0, QColor(16, 13, 24, 90))
        scrim.setColorAt(0.68, QColor(16, 13, 24, 55))
        scrim.setColorAt(1.0, QColor(16, 13, 24, 0))
        p.fillRect(rect, scrim)

        p.setPen(QPen(_sv_alpha(QColor("#FF5873"), 0.50), 1.0))
        p.drawLine(QPointF(rect.left() + 16, rect.top() + 1.2), QPointF(rect.right() - 16, rect.top() + 1.2))

    def _paint_gwen_suit(self, p, rect):
        bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
        bg.setColorAt(0.0, QColor("#FFFFFF"))
        bg.setColorAt(0.65, QColor("#FFF9FC"))
        bg.setColorAt(1.0, QColor("#FFF0F7"))
        p.fillRect(rect.adjusted(-12, -2, 10, 4), bg)

        lapel = QPainterPath()
        lapel.moveTo(rect.right() - 34, rect.top() - 2)
        lapel.lineTo(rect.right() + 4, rect.top() - 2)
        lapel.lineTo(rect.right() + 4, rect.top() + 26)
        lapel.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(_sv_alpha(SV_INK, 0.085))
        p.drawPath(lapel)

        p.setPen(QPen(_sv_alpha(SV_PINK, 0.52), 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(rect.right() - 32, rect.top() - 1), QPointF(rect.right() + 2, rect.top() + 25))
        p.setPen(QPen(_sv_alpha(SV_CYAN, 0.62), 1.3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(rect.right() - 25, rect.top() - 1), QPointF(rect.right() + 2, rect.top() + 20))

        web_r = max(62.0, min(128.0, rect.width() * 0.52))
        draw_radial_web(
            p, QPointF(rect.left() - 4, rect.top() - 4), web_r,
            4, 82, 5, (0.30, 0.55, 0.80, 1.0),
            _sv_alpha(SV_PINK, 0.14), 0.95,
        )
        _draw_halftone_cluster(
            p, rect.right() - 8, rect.bottom() - 7,
            7, 3, 7.8, -1, -1, SV_PINK, 0.13, max_r=1.8, cyan_accent=True,
        )
        crest_size = min(32.0, max(22.0, rect.height() * 0.70))
        draw_gwen_crest(
            p, rect.right() - 23, rect.center().y() + 1,
            crest_size, _sv_alpha(SV_CYAN, 0.16),
        )
        draw_gwen_crest(
            p, rect.right() - 21.5, rect.center().y(),
            crest_size, _sv_alpha(SV_PINK, 0.22),
        )
        p.setPen(Qt.NoPen)
        p.setBrush(_sv_alpha(SV_CYAN, 0.78))
        p.drawRoundedRect(QRectF(rect.left() + 8, rect.top() + 11, 2.8, max(12.0, rect.height() - 22)), 1.4, 1.4)

        scrim = QLinearGradient(rect.left(), 0, rect.right(), 0)
        scrim.setColorAt(0.0, QColor(255, 255, 255, 115))
        scrim.setColorAt(0.75, QColor(255, 255, 255, 85))
        scrim.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(rect, scrim)
