"""Custom Spider-Verse chat widgets, ReviewDialog, icons, and stylesheets for GWEN."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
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
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# Shared Spider-Verse palette (aligned with the pearl Spider-Gwen notch)
SV_BG = QColor("#FFF8FC")
SV_PINK = QColor("#FF287F")
SV_SOFT_PINK = QColor("#FFD6E8")
SV_CYAN = QColor("#37DDE5")
SV_MINT = QColor("#24DFA1")
SV_CORAL = QColor("#FF5C6C")
SV_INK = QColor("#20142E")
SV_MILES_BLACK = QColor("#15121D")
SV_MILES_PLUM = QColor("#241729")
SV_MILES_RED = QColor("#E81C3E")
SV_MILES_DARK_RED = QColor("#9C0D2A")

CALC_STYLE = """
QWidget {color:#FAF8FF; font:600 16px 'Segoe UI';}
QLabel#calc_expr {color:#B9AACB; font:500 12.5px 'Segoe UI'; background:transparent; padding-right:6px;}
QLineEdit#calc_out {
    background:rgba(28,22,45,215); border:1.3px solid rgba(255,140,192,95);
    border-radius:18px; padding:12px 16px; color:#FFFFFF;
    font:700 28px 'Segoe UI'; selection-background-color:#B9397B;
}
QPushButton {
    border:1px solid rgba(255,255,255,34); background:rgba(32,27,52,215);
    border-radius:15px; min-height:48px; min-width:56px; font:600 17px 'Segoe UI';
}
QPushButton:hover {background:rgba(68,48,88,235); border-color:#FF85BA;}
QPushButton:pressed {background:rgba(92,56,105,245);}
QPushButton#util {background:rgba(46,35,66,220); color:#E4D7F5; border-color:rgba(195,168,230,45);}
QPushButton#util:hover {background:rgba(76,52,96,240); border-color:#37DDE5; color:#FFFFFF;}
QPushButton#op {background:rgba(68,26,56,225); color:#FF9EC9; border-color:rgba(255,40,127,95); font:700 19px 'Segoe UI';}
QPushButton#op:hover {background:rgba(116,34,82,240); border-color:#FF287F; color:#FFFFFF;}
QPushButton#go {
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF3D8E,stop:1 #D91367);
    color:#FFFFFF; font:700 20px 'Segoe UI'; border:none;
}
QPushButton#go:hover {
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF5EA0,stop:1 #FF287F);
}
"""

CHAT_STYLE = """
QWidget {color:#FAF8FF; font:14.5px 'Segoe UI';}
QPushButton {background:rgba(24,22,41,196); border:1px solid rgba(255,255,255,44);
    border-radius:14px; padding:0 12px; min-height:32px; font:600 12.5px 'Segoe UI';}
QPushButton:hover, QPushButton:focus {background:#3A304C; border-color:#FFA6CB;}
QPushButton:pressed {background:#523755;}
QPushButton:disabled {color:#8E869E;}
QPushButton#new {background:rgba(255,255,255,14); color:#FAF8FF; border:1px solid rgba(255,255,255,34);
    border-radius:11px; padding:6px 12px; min-height:34px; text-align:left; font:600 13px 'Segoe UI';}
QPushButton#new:hover {background:rgba(255,61,142,46); border-color:rgba(255,130,185,170); color:#FFFFFF;}
QPushButton#navbtn {background:transparent; border:none; border-radius:9px; padding:6px 10px;
    min-height:30px; text-align:left; color:#DDD4EC; font:500 13px 'Segoe UI';}
QPushButton#navbtn:hover {background:rgba(255,255,255,16); color:#FFFFFF;}
QPushButton#navsub {background:transparent; border:none; border-radius:8px; padding:5px 10px 5px 22px;
    min-height:27px; text-align:left; color:#C6BCD9; font:500 12.5px 'Segoe UI';}
QPushButton#navsub:hover {background:rgba(55,221,229,22); color:#FFFFFF;}
QPushButton#convactive {background:rgba(255,40,127,32); border:1px solid rgba(255,120,180,95);
    border-radius:9px; padding:6px 10px; min-height:30px; text-align:left; color:#FFFFFF; font:600 12.5px 'Segoe UI';}
QPushButton#iconbtn {background:transparent; border:1px solid transparent; border-radius:9px;
    padding:0; min-height:30px; min-width:30px; max-width:30px; max-height:30px;}
QPushButton#iconbtn:hover {background:rgba(255,255,255,18); border-color:rgba(255,255,255,36);}
QPushButton#more {padding:0; width:30px; min-height:30px; border-radius:9px; background:transparent; border:1px solid transparent;}
QPushButton#more:hover {background:rgba(255,255,255,18); border-color:rgba(255,255,255,36);}
QPushButton#toppill {background:rgba(255,255,255,14); border:1px solid rgba(255,255,255,34);
    border-radius:10px; padding:0 11px; min-height:28px; color:#EFE8FA; font:600 12px 'Segoe UI';}
QPushButton#toppill:hover {background:rgba(55,221,229,34); border-color:rgba(55,221,229,150); color:#FFFFFF;}
QPushButton#dockpill {background:rgba(255,255,255,11); border:1px solid rgba(255,255,255,26);
    border-radius:11px; padding:0 10px; min-height:28px; color:#ECE4F8; font:600 12px 'Segoe UI';}
QPushButton#dockpill:hover {background:rgba(255,255,255,24); border-color:rgba(255,142,196,150); color:#FFFFFF;}
QPushButton#dockicon {background:rgba(255,255,255,10); border:1px solid rgba(255,255,255,22);
    border-radius:14px; padding:0; min-height:28px; min-width:28px; max-height:28px; color:#ECE4F8; font:700 14px 'Segoe UI';}
QPushButton#dockicon:hover {background:rgba(255,255,255,26); border-color:rgba(255,142,196,160); color:#FFFFFF;}
QPushButton#mini_refresh {background:rgba(255,255,255,12); border:1px solid rgba(255,255,255,26);
    border-radius:8px; padding:0 8px; min-height:22px; color:#D7CCEC; font:600 11px 'Segoe UI';}
QPushButton#mini_refresh:hover {background:rgba(55,221,229,32); border-color:#37DDE5; color:#FFFFFF;}
QPushButton#stopbtn {
    background:rgba(255,70,96,38); color:#FF94A4;
    border:1px solid rgba(255,92,108,160); border-radius:11px;
    padding:0 10px; min-height:28px; font:700 12px 'Segoe UI';
}
QPushButton#stopbtn:hover {background:rgba(255,70,96,95); color:#FFFFFF; border-color:#FF5C6C;}
QFrame#topbar {background:rgba(13,11,26,232); border-bottom:1px solid rgba(255,255,255,22);}
QFrame#sidebar {background:rgba(14,12,28,226); border-right:1px solid rgba(255,255,255,20);}
QFrame#rightdrawer {background:rgba(14,12,28,226); border-left:1px solid rgba(255,255,255,20);}
QFrame#sidecard {background:rgba(255,255,255,8); border:1px solid rgba(255,255,255,18); border-radius:12px;}
QLabel#sechead {color:#9B91B4; font:700 11px 'Segoe UI'; letter-spacing:0.8px; background:transparent;}
QLabel#projhdr {color:#E6DDF5; font:600 12.5px 'Segoe UI'; background:transparent;}
QMenu {background:#201E30; border:1px solid #49465A; padding:6px; border-radius:12px;}
QMenu::item {padding:8px 22px; border-radius:7px; font:500 13px 'Segoe UI';}
QMenu::item:selected {background:#443449; color:#FFC3DD;}
QMenu::item:disabled {color:#9892A9;}
QMenu::separator {height:1px;background:#433C50;margin:5px 10px;}
QDialog, QMessageBox, QInputDialog {background:#201E30;}
QFrame#bar {background:transparent;}
QFrame#composer {background:rgba(20,18,36,242); border:1.2px solid rgba(255,255,255,66); border-radius:20px;}
QFrame#composer[focused="true"] {border:1.5px solid rgba(255,80,152,210); background:rgba(24,20,42,248);}
QLineEdit {background:transparent; border:none; color:white; selection-background-color:#AF376A;
    selection-color:white; font:14.5px 'Segoe UI';}
QPushButton#go {
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF3D8E,stop:1 #DE156A);
    border:none; border-radius:16px; padding:0; min-height:32px;
}
QPushButton#go:disabled {background:#55415B;}
QPushButton#go:hover {
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF5CA0,stop:1 #FF287F);
}
QScrollBar:vertical {width:5px; background:transparent;}
QScrollBar::handle:vertical {background:rgba(255,255,255,95);border-radius:2px;min-height:22px;}
QScrollBar::handle:vertical:hover {background:rgba(255,132,188,185);}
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


class HistoryLineEdit(QLineEdit):
    """QLineEdit with in-memory Up/Down command history (never persisted to disk)."""

    def __init__(self, parent=None, *, objectName="", limit=50):
        super().__init__(parent)
        if objectName:
            self.setObjectName(objectName)
        self._history: list[str] = []
        self._limit = limit
        self._cursor = 0
        self._draft = ""

    def record(self, text: str):
        cleaned = text.strip()
        if not cleaned:
            return
        if not self._history or self._history[-1] != cleaned:
            self._history.append(cleaned)
            if len(self._history) > self._limit:
                self._history = self._history[-self._limit :]
        self._cursor = len(self._history)
        self._draft = ""

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Up and self._history:
            if self._cursor == len(self._history):
                self._draft = self.text()
            if self._cursor > 0:
                self._cursor -= 1
                self.setText(self._history[self._cursor])
                self.setCursorPosition(len(self.text()))
            return
        if event.key() == Qt.Key_Down and self._history:
            if self._cursor < len(self._history):
                self._cursor += 1
                if self._cursor == len(self._history):
                    self.setText(self._draft)
                else:
                    self.setText(self._history[self._cursor])
                self.setCursorPosition(len(self.text()))
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        parent = self.parentWidget()
        if parent and parent.objectName() == "composer":
            parent.setProperty("focused", True)
            parent.style().unpolish(parent)
            parent.style().polish(parent)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        parent = self.parentWidget()
        if parent and parent.objectName() == "composer":
            parent.setProperty("focused", False)
            parent.style().unpolish(parent)
            parent.style().polish(parent)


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
    """Angular Spider-Verse / Miles Morales suit chest crest."""
    from notch_visuals import draw_spider_crest
    draw_spider_crest(p, cx, cy, size, color, chromatic=False)


def draw_gwen_crest(p, cx, cy, size, color):
    """Sleek Spider-Verse / Spider-Gwen suit chest crest."""
    from notch_visuals import draw_spider_crest
    draw_spider_crest(p, cx, cy, size, color, chromatic=False)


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

    def __init__(self, text, user=False, parent=None, timestamp=None):
        super().__init__(parent)
        self.user = user
        self.pad_shadow_r = 4
        self.pad_shadow_b = 5
        self.tail_w = 8
        self.timestamp = timestamp if timestamp is not None else time.strftime("%#I:%M %p")
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.timeout.connect(self._reset_copy)

        layout = QVBoxLayout(self)
        if user:
            layout.setContentsMargins(18, 11, 42 + self.tail_w + self.pad_shadow_r, 8 + self.pad_shadow_b)
        else:
            layout.setContentsMargins(20 + self.tail_w, 11, 42 + self.tail_w + self.pad_shadow_r, 8 + self.pad_shadow_b)
        layout.setSpacing(4)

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

        meta = QHBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(8)
        self.time_label = QLabel(self.timestamp)
        self.time_label.setStyleSheet(
            "color:rgba(255,216,228,145); font:500 10.5px 'Segoe UI'; background:transparent;"
            if user
            else "color:rgba(92,70,112,155); font:500 10.5px 'Segoe UI'; background:transparent;"
        )
        meta.addWidget(self.time_label)
        meta.addStretch()

        self.copy_btn = QPushButton("Copy", self)
        self.copy_btn.setObjectName("copy_msg")
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setFixedHeight(20)
        self.copy_btn.setToolTip("Copy message")
        self.copy_btn.setStyleSheet(
            "QPushButton {background:rgba(255,255,255,24); color:#FFE3EC; border:1px solid rgba(255,140,165,90);"
            "border-radius:9px; padding:0 8px; min-height:18px; font:600 10px 'Segoe UI';}"
            "QPushButton:hover {background:rgba(232,28,62,150); color:#FFFFFF; border-color:#FF5873;}"
            if user
            else "QPushButton {background:rgba(255,40,127,16); color:#8B2A63; border:1px solid rgba(255,40,127,65);"
            "border-radius:9px; padding:0 8px; min-height:18px; font:600 10px 'Segoe UI';}"
            "QPushButton:hover {background:rgba(255,40,127,42); color:#20142E; border-color:#FF287F;}"
        )
        self.copy_btn.clicked.connect(self.copy_text)
        self.copy_btn.hide()
        meta.addWidget(self.copy_btn)
        layout.addLayout(meta)

    def copy_text(self):
        QApplication.clipboard().setText(self.label.text())
        self.copy_btn.setText("Copied ✓")
        self.copy_btn.show()
        self._copied_timer.start(1400)

    def _reset_copy(self):
        self.copy_btn.setText("Copy")
        if not self.underMouse():
            self.copy_btn.hide()

    def enterEvent(self, event):
        if self.label.text():
            self.copy_btn.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self._copied_timer.isActive():
            self.copy_btn.hide()
        super().leaveEvent(event)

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
        crest_size = min(35.0, max(24.0, rect.height() * 0.62))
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
        crest_size = min(32.0, max(22.0, rect.height() * 0.58))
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


class ThinkingBubble(QWidget):
    """Animated Spider-Gwen live thinking/progress bubble shown in chat while working."""

    def __init__(self, status="Thinking…", parent=None):
        super().__init__(parent)
        self.phase = 0.0
        self.setMinimumHeight(46)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 10, 56, 14)
        layout.setSpacing(8)
        self.label = QLabel(status)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setStyleSheet("color:#3D2652; font:600 13.5px 'Segoe UI'; background:transparent;")
        layout.addWidget(self.label)

        self.anim = QTimer(self)
        self.anim.setInterval(45)
        self.anim.timeout.connect(self._tick)
        self.anim.start()

    def set_status(self, text: str):
        self.label.setText(text)
        self.adjustSize()
        self.update()

    def _tick(self):
        self.phase = (self.phase + 0.22) % (math.tau * 20)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(8.0, 1.0, self.width() - 14.0, self.height() - 7.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)

        p.save()
        p.setPen(Qt.NoPen)
        p.translate(2.5, 3.0)
        p.setBrush(_sv_alpha(SV_CYAN, 0.30))
        p.drawPath(path)
        p.restore()

        bg = QLinearGradient(rect.topLeft(), rect.bottomRight())
        bg.setColorAt(0.0, QColor("#FFFFFF"))
        bg.setColorAt(1.0, QColor("#FFF0F7"))
        p.setBrush(bg)
        p.setPen(QPen(_sv_alpha(SV_PINK, 0.65), 1.3))
        p.drawPath(path)

        p.setPen(Qt.NoPen)
        p.setBrush(_sv_alpha(SV_CYAN, 0.85))
        p.drawRoundedRect(QRectF(rect.left() + 7, rect.top() + 9, 2.8, max(10, rect.height() - 18)), 1.4, 1.4)

        # Animated 3-dot pulse on the right side
        for i, col in enumerate((SV_PINK, SV_CYAN, SV_INK)):
            dy = math.sin(self.phase - i * 0.85) * 3.0
            p.setBrush(_sv_alpha(col, 0.85))
            p.drawEllipse(QPointF(rect.right() - 34 + i * 10, rect.center().y() + dy), 3.0, 3.0)
        p.end()


class _CountdownBar(QWidget):
    """Thin pink-to-cyan animated countdown strip for ReviewDialog."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fraction = 1.0
        self.setFixedHeight(4)

    def set_fraction(self, value: float):
        self.fraction = max(0.0, min(1.0, value))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        r = QRectF(0, 0, self.width(), self.height())
        p.setBrush(QColor(255, 255, 255, 28))
        p.drawRoundedRect(r, 2, 2)
        if self.fraction > 0:
            fw = r.width() * self.fraction
            grad = QLinearGradient(0, 0, r.width(), 0)
            grad.setColorAt(0.0, SV_PINK)
            grad.setColorAt(1.0, SV_CYAN)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(0, 0, fw, r.height()), 2, 2)
        p.end()


class ReviewDialog(QDialog):
    """Spider-Verse themed plan approval sheet with numbered step cards & 60s countdown."""

    def __init__(self, steps, icon=None, parent=None, *, timeout_sec=60, stop_event=None):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("GWEN — Approve actions")
        self.steps = list(steps)
        self._timeout = max(1, timeout_sec)
        self._deadline = time.monotonic() + self._timeout
        self._stop_event = stop_event
        self._drag_offset = None
        self.setMinimumWidth(440)
        self.setMaximumWidth(540)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)

        card = QFrame(self)
        card.setObjectName("review_card")
        card.setStyleSheet("""
            QFrame#review_card {
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #181326,stop:0.55 #201630,stop:1 #2A162B);
                border:1.5px solid rgba(255,70,148,185);
                border-radius:22px;
            }
            QLabel {background:transparent; color:#FAF8FF;}
            QFrame#step_row {
                background:rgba(255,255,255,14);
                border:1px solid rgba(255,255,255,28);
                border-radius:12px;
            }
            QLabel#step_num {
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF3D8E,stop:1 #D81468);
                color:#FFFFFF; border-radius:11px; font:700 11.5px 'Segoe UI';
            }
            QLabel#step_text {color:#F6EEFF; font:500 13.5px 'Segoe UI';}
            QPushButton#cancel_btn {
                background:rgba(255,255,255,18); color:#EFE6FA;
                border:1px solid rgba(255,255,255,55); border-radius:14px;
                padding:8px 20px; font:600 13.5px 'Segoe UI'; min-height:36px;
            }
            QPushButton#cancel_btn:hover, QPushButton#cancel_btn:focus {
                background:rgba(255,255,255,34); border-color:#37DDE5;
            }
            QPushButton#approve_btn {
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF3D8E,stop:1 #DB1468);
                color:#FFFFFF; border:none; border-radius:14px;
                padding:8px 22px; font:700 13.5px 'Segoe UI'; min-height:36px;
            }
            QPushButton#approve_btn:hover, QPushButton#approve_btn:focus {
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FF5EA0,stop:1 #FF287F);
            }
        """)
        lift(card, 28, 8, QColor(0, 0, 0, 150))
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header row
        header = QHBoxLayout()
        header.setSpacing(10)
        if icon is not None:
            badge = QLabel()
            badge.setPixmap(icon.pixmap(30, 30))
            header.addWidget(badge)
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title = QLabel("Approve these actions?")
        title.setStyleSheet("font:700 16px 'Segoe UI'; color:#FFFFFF;")
        subtitle = QLabel(f"{len(self.steps)} step{'s' if len(self.steps) != 1 else ''} ready to run — Cancel is default")
        subtitle.setStyleSheet("font:500 12px 'Segoe UI'; color:#C5B6DA;")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self.countdown_label = QLabel(f"{self._timeout}s")
        self.countdown_label.setAlignment(Qt.AlignCenter)
        self.countdown_label.setFixedSize(44, 24)
        self.countdown_label.setStyleSheet(
            "background:rgba(55,221,229,28); color:#82F2F7; border:1px solid rgba(55,221,229,95);"
            "border-radius:12px; font:700 11.5px 'Segoe UI';"
        )
        header.addWidget(self.countdown_label, 0, Qt.AlignTop)
        layout.addLayout(header)

        # Step cards (scrollable if many steps)
        steps_wrap = QScrollArea()
        steps_wrap.setWidgetResizable(True)
        steps_wrap.setFrameShape(QFrame.NoFrame)
        steps_wrap.setMaximumHeight(260)
        steps_wrap.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}")
        steps_host = QWidget()
        steps_layout = QVBoxLayout(steps_host)
        steps_layout.setContentsMargins(0, 2, 2, 2)
        steps_layout.setSpacing(7)
        for i, step in enumerate(self.steps, 1):
            row_frame = QFrame(objectName="step_row")
            row = QHBoxLayout(row_frame)
            row.setContentsMargins(10, 8, 12, 8)
            row.setSpacing(10)
            num = QLabel(str(i), objectName="step_num")
            num.setAlignment(Qt.AlignCenter)
            num.setFixedSize(22, 22)
            txt = QLabel(step, objectName="step_text")
            txt.setTextFormat(Qt.PlainText)
            txt.setWordWrap(True)
            row.addWidget(num, 0, Qt.AlignTop)
            row.addWidget(txt, 1)
            steps_layout.addWidget(row_frame)
        steps_wrap.setWidget(steps_host)
        layout.addWidget(steps_wrap)

        self.bar = _CountdownBar()
        layout.addWidget(self.bar)

        # Action buttons — Cancel is strictly default for safety
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch()
        self.cancel_btn = button("Cancel", self.reject, "cancel_btn")
        self.approve_btn = button("Approve && Run", self.accept, "approve_btn")
        self.cancel_btn.setDefault(True)
        self.cancel_btn.setAutoDefault(True)
        self.approve_btn.setDefault(False)
        self.approve_btn.setAutoDefault(False)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.approve_btn)
        layout.addLayout(actions)

        root.addWidget(card)
        self.cancel_btn.setFocus()

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(120)
        self._tick_timer.timeout.connect(self._tick)
        self._tick_timer.start()

    def _tick(self):
        if self._stop_event is not None and self._stop_event.is_set():
            self.reject()
            return
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            self.bar.set_fraction(0.0)
            self.reject()
            return
        self.countdown_label.setText(f"{max(1, int(math.ceil(remaining)))}s")
        self.bar.set_fraction(remaining / self._timeout)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class _QuotaMeterBar(QWidget):
    """Compact neon progress bar for per-model remaining usage."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pct = 0.0
        self._status = "ok"
        self.setFixedHeight(5)

    def set_value(self, pct, status="ok"):
        self._pct = 100.0 if pct is None else max(0.0, min(100.0, float(pct)))
        self._status = status
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 24))
        p.drawRoundedRect(QRectF(0, 0, w, h), 2.5, 2.5)
        if self._status == "unconfigured":
            p.end()
            return
        fill_w = max(4.0, w * (self._pct / 100.0)) if self._pct > 0 else 0.0
        if fill_w > 0:
            grad = QLinearGradient(0, 0, fill_w, 0)
            if self._status == "low":
                grad.setColorAt(0.0, SV_CORAL)
                grad.setColorAt(1.0, SV_PINK)
            elif self._status == "warn":
                grad.setColorAt(0.0, QColor("#FFB547"))
                grad.setColorAt(1.0, SV_PINK)
            elif self._status == "unlimited":
                grad.setColorAt(0.0, SV_MINT)
                grad.setColorAt(1.0, SV_CYAN)
            else:
                grad.setColorAt(0.0, SV_CYAN)
                grad.setColorAt(1.0, QColor("#7B7CFF"))
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(0, 0, fill_w, h), 2.5, 2.5)
        p.end()


class ModelUsageCard(QFrame):
    """Per-model remaining quota & usage card displayed in the right Overview drawer."""

    def __init__(self, snapshot, active=False, on_click=None, parent=None):
        super().__init__(parent)
        self.setObjectName("sidecard")
        if active:
            self.setStyleSheet(
                "QFrame#sidecard { background: rgba(55, 221, 229, 20); "
                "border: 1px solid rgba(55, 221, 229, 115); border-radius: 11px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame#sidecard { background: rgba(255, 255, 255, 8); "
                "border: 1px solid rgba(255, 255, 255, 18); border-radius: 11px; }"
            )
        self._on_click = on_click
        if on_click is not None:
            self.setCursor(Qt.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        name_lbl = QLabel(snapshot.label)
        name_lbl.setStyleSheet(
            "color:#FFFFFF; font:600 12px 'Segoe UI'; background:transparent;"
            if active else "color:#E4DBF2; font:600 12px 'Segoe UI'; background:transparent;"
        )
        top.addWidget(name_lbl, 1)
        if active:
            pill = QLabel("ACTIVE")
            pill.setStyleSheet(
                "color:#37DDE5; background:rgba(55,221,229,26); border-radius:6px; "
                "padding:1px 5px; font:700 9.5px 'Segoe UI';"
            )
            top.addWidget(pill)
        lay.addLayout(top)

        head_color = {
            "low": "#FF8FA3",
            "warn": "#FFD07A",
            "unlimited": "#7EE7C3",
            "unconfigured": "#9288A8",
        }.get(snapshot.status, "#D4F5FF")
        head_lbl = QLabel(snapshot.headline)
        head_lbl.setStyleSheet(f"color:{head_color}; font:600 11.5px 'Segoe UI'; background:transparent;")
        lay.addWidget(head_lbl)

        bar = _QuotaMeterBar()
        bar.set_value(snapshot.percent_remaining, snapshot.status)
        lay.addWidget(bar)

        det_lbl = QLabel(snapshot.detail)
        det_lbl.setStyleSheet("color:#9F95B8; font:500 10.5px 'Segoe UI'; background:transparent;")
        det_lbl.setWordWrap(True)
        lay.addWidget(det_lbl)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_click is not None:
            self._on_click()
        super().mousePressEvent(event)
