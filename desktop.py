"""GWEN clean minimalist 2-pane desktop workspace (Spider-Gwen Earth-65 editorial theme) and fallback calculator."""
from decimal import Decimal, DecimalException
import os
import re
import threading
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPalette,
    QPixmap,
    QRadialGradient,
    QShortcut,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import ai_settings
from app_registry import ROOT
from chat_widgets import (
    CALC_STYLE as STYLE,
    CHAT_STYLE,
    SV_CYAN,
    SV_PINK,
    ComicAvatarSmall,
    ComicBubble,
    HistoryLineEdit,
    ModelUsageCard,
    ThinkingBubble,
    _sv_alpha,
    button,
    draw_radial_web,
    lift,
    line_icon,
    send_chat_arrow_icon,
)
import model_usage

ASSETS = ROOT / "assets"


class _EditorialCanvas(QWidget):
    """Main chat backdrop displaying the upright Spider-Gwen artwork with a clean editorial white wash."""

    def __init__(self, pixmap: QPixmap, parent=None):
        super().__init__(parent)
        self._pix = pixmap

    def set_pixmap(self, pixmap: QPixmap):
        self._pix = pixmap
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#FFFFFF"))
        if not self._pix.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            w, h = self.width(), self.height()
            scale = min(w / self._pix.width(), h / self._pix.height())
            dw, dh = self._pix.width() * scale, self._pix.height() * scale
            dx = (w - dw) * 0.5
            dy = (h - dh) * 0.48
            p.drawPixmap(QRectF(dx, dy, dw, dh), self._pix, QRectF(self._pix.rect()))
        # Soft editorial white veil: keeps Spider-Gwen crisp in the center while guaranteeing effortless readability
        veil = QLinearGradient(0, 0, 0, self.height())
        veil.setColorAt(0.0, QColor(255, 255, 255, 195))
        veil.setColorAt(0.18, QColor(255, 255, 255, 78))
        veil.setColorAt(0.68, QColor(255, 255, 255, 86))
        veil.setColorAt(0.86, QColor(255, 255, 255, 210))
        veil.setColorAt(1.0, QColor(255, 255, 255, 245))
        p.fillRect(self.rect(), veil)
        p.end()


class Chat(QWidget):
    """Minimalist 2-pane workspace: collapsible Left Sidebar + clean Spider-Gwen Main Chat."""

    usage_ready = Signal(object)
    dictation_status = Signal(object, str)
    dictation_result = Signal(object, str, str)

    def __init__(self, n):
        super().__init__()
        self.n = n
        self.setWindowTitle("GWEN")
        self.setMinimumSize(780, 540)
        self.resize(1060, 690)
        self.setStyleSheet(CHAT_STYLE)
        self.sky = self._load_skyline()
        self.gwen_icon = QIcon(str(ASSETS / "gwen.ico"))
        self._thinking_row = None
        self._thinking_bubble = None
        self._recent_conversations: list[tuple[str, str]] = []
        self._current_title = "New Conversation"
        self._web_agent_mode = False
        self._stick_to_bottom = True
        self._multi_bubbles: list[ComicBubble] = []
        self._drag_anchor_bubble: ComicBubble | None = None
        self._drag_multi_active = False
        self._copy_chat_timer = QTimer(self)
        self._copy_chat_timer.setSingleShot(True)
        self._copy_chat_timer.timeout.connect(self._reset_copy_chat_btn)
        self.recording = None
        self._spoken_draft = False
        self.dictation_status.connect(self._show_recording)
        self.dictation_result.connect(self._finish_recording)
        self._usage_refreshing = False
        self.usage_ready.connect(self._render_usage_cards)

        self._init_shared_actions()

        # Clean 2-Pane Layout: Left Sidebar | Main Chat Workspace (no right pane)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.left_sidebar = self._build_left_sidebar()
        root.addWidget(self.left_sidebar)

        self.center_host = _EditorialCanvas(self.sky)
        right_col = QVBoxLayout(self.center_host)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)
        right_col.addWidget(self._build_topbar())

        center = QWidget()
        center.setAttribute(Qt.WA_TranslucentBackground)
        center.setMaximumWidth(780)
        center.setMinimumWidth(420)
        right_col.addWidget(center, 1, Qt.AlignHCenter)

        layout = QVBoxLayout(center)
        layout.setContentsMargins(24, 10, 24, 14)
        layout.setSpacing(10)

        self._build_feed(layout)
        self._build_resume_banner(layout)
        self._build_composer(layout)

        self.status = QLabel()
        self.status.setStyleSheet("color:#756F88; font:500 11.5px 'Segoe UI'; background:transparent;")
        layout.addWidget(self.status, 0, Qt.AlignCenter)
        self.center = center

        root.addWidget(self.center_host, 1)

        self.partial = None
        self.set_mic(n.mic_status)
        self.refresh_resume_banner()
        self.refresh_sidebar_context()
        self._render_usage_cards(model_usage.get_snapshots())
        QTimer.singleShot(800, lambda: self.refresh_usage_async(probe_groq=False))

    def _load_skyline(self):
        sky = QPixmap(str(ROOT / ".runtime" / "skyline.webp"))
        if sky.height() > sky.width():
            sky = sky.transformed(QTransform().rotate(-90))
        if sky.isNull():
            sky = QPixmap(str(ASSETS / "city.png"))
        return sky

    def _init_shared_actions(self):
        self.more_menu = QMenu(self)
        self.notch_button = self.more_menu.addAction("Close notch", self.toggle_notch)
        self.pause_task = self.more_menu.addAction("Pause task", self.n.toggle_pause)
        self.pause_task.setEnabled(False)
        self.stop_task = self.more_menu.addAction("Stop desktop task", self.n.stop_desktop_task)
        self.stop_task.setEnabled(False)

        mode_menu = self.more_menu.addMenu("Execution mode")
        self._mode_actions = {}
        for key, title in (
            ("observe", "Observe (read-only)"),
            ("assist", "Assist (guided actions)"),
            ("agent", "Agent (autonomous plans)"),
        ):
            act = mode_menu.addAction(title)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, m=key: self.select_agent_mode(m))
            self._mode_actions[key] = act

        self.more_menu.addSeparator()
        self.more_menu.addAction("AI mode and models", self.choose_mode)

        voice_menu = self.more_menu.addMenu("Voice · Gemini Live")
        voice_menu.addAction("Voice for task results").setEnabled(False)
        self._voice_actions = {}
        import core as _core_voice
        cur_voice = _core_voice.get_tts_voice()
        for vkey, (vlabel, _vid) in _core_voice.TTS_VOICES.items():
            vact = voice_menu.addAction(vlabel)
            vact.setCheckable(True)
            vact.setChecked(vkey == cur_voice)
            vact.triggered.connect(lambda checked=False, k=vkey: self._select_tts_voice(k))
            self._voice_actions[vkey] = vact
        voice_menu.addSeparator()
        follow_action = voice_menu.addAction("Listen for follow-ups for 8 seconds")
        follow_action.setCheckable(True)
        follow_action.setChecked(self.n.follow_up_enabled)
        follow_action.triggered.connect(self.n.set_follow_up)
        voice_menu.addAction("Gemini Live · voice studio and key…", self.n.open_voice_studio)

        mic_menu = voice_menu.addMenu("Microphone input")
        self._mic_actions = {}
        cur_mic = _core_voice.get_mic_device()
        mic_choices = [("", "Windows Default")] + [(name, name) for _, name in _core_voice.list_input_devices()]
        for mval, mlabel in mic_choices:
            mact = mic_menu.addAction(mlabel)
            mact.setCheckable(True)
            mact.setChecked(mval == cur_mic)
            mact.triggered.connect(lambda checked=False, v=mval: self._select_mic_device(v))
            self._mic_actions[mval] = mact

        self.vision_action = self.more_menu.addAction("Screen vision (opt-in)")
        self.vision_action.setCheckable(True)
        import vision
        self.vision_action.setChecked(vision.is_enabled())
        self.vision_action.triggered.connect(self.toggle_vision)

        self.confirm_everyday_action = self.more_menu.addAction("Confirm everyday actions")
        self.confirm_everyday_action.setCheckable(True)
        import safety_guard
        self.confirm_everyday_action.setChecked(safety_guard.confirm_everyday_enabled())
        self.confirm_everyday_action.triggered.connect(self.toggle_confirm_everyday)

        self.more_menu.addAction("Revoke vision && stop", lambda: self.n.emergency_stop_and_revoke("menu_revoke"))
        self.more_menu.addSeparator()
        self.more_menu.addAction("Connect Spotify", self.spotify_setup)
        self.more_menu.addAction("Disconnect Spotify", lambda: self.submit("disconnect spotify"))
        self.more_menu.addAction("Chrome setup", self.chrome_setup)
        self.more_menu.addAction("Check permissions", lambda: self.submit("check permissions"))
        self.more_menu.addAction("Show commands", lambda: self.submit("Help"))
        self.more_menu.addSeparator()
        self.more_menu.addAction("Hide chat", self.hide)
        self.more_menu.addAction("Quit GWEN", self.n.close)

    def _build_topbar(self):
        bar = QFrame(objectName="topbar")
        bar.setFixedHeight(46)
        nav = QHBoxLayout(bar)
        nav.setContentsMargins(14, 0, 14, 0)
        nav.setSpacing(8)

        self.left_toggle = button("", self.toggle_left_sidebar, "iconbtn")
        self.left_toggle.setIcon(line_icon("M4 5h16v14H4ZM9 5v14", "#4A455C"))
        self.left_toggle.setToolTip("Toggle sidebar")
        nav.addWidget(self.left_toggle)

        self.breadcrumb = QLabel("GWEN  /  New Conversation")
        self.breadcrumb.setStyleSheet("color:#1D1A2B; font:600 13px 'Segoe UI'; background:transparent;")
        nav.addWidget(self.breadcrumb)
        nav.addStretch()

        self.copy_chat_btn = button("Copy chat", self.copy_conversation, "toppill")
        self.copy_chat_btn.setIcon(line_icon("M9 9h10v10H9ZM5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1", "#5A556C"))
        self.copy_chat_btn.setToolTip("Copy whole conversation (Ctrl+Shift+C)")
        nav.addWidget(self.copy_chat_btn)
        self._copy_chat_shortcut = QShortcut(QKeySequence("Ctrl+Shift+C"), self)
        self._copy_chat_shortcut.activated.connect(self.copy_conversation)

        self.notch_control = button("Close notch", self.toggle_notch, "toppill")
        self.notch_control.setIcon(line_icon("M7 8h10a4 4 0 0 1 0 8H7a4 4 0 0 1 0-8Z", "#F21E79"))
        nav.addWidget(self.notch_control)

        more = QPushButton(objectName="more")
        more.setIcon(line_icon("M5 12h.2M12 12h.2M19 12h.2", "#4A455C"))
        more.setAccessibleName("More options")
        more.setCursor(Qt.PointingHandCursor)
        more.clicked.connect(
            lambda: self.more_menu.popup(
                more.mapToGlobal(more.rect().bottomRight()) - QPoint(self.more_menu.sizeHint().width(), -6)
            )
        )
        nav.addWidget(more)
        return bar

    def _build_left_sidebar(self):
        panel = QFrame(objectName="sidebar")
        panel.setFixedWidth(228)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(10, 12, 10, 10)
        lay.setSpacing(6)

        # Clean brand row
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 4, 4)
        brand_row.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(self.gwen_icon.pixmap(24, 24))
        brand_row.addWidget(mark)
        brand_lbl = QLabel("GWEN")
        brand_lbl.setStyleSheet("color:#161420; font:800 14px 'Segoe UI'; letter-spacing:1.4px; background:transparent;")
        brand_row.addWidget(brand_lbl)
        brand_row.addStretch()
        lay.addLayout(brand_row)

        self.new = button("New Conversation", self.reset, "new")
        self.new.setIcon(line_icon("M12 5v14M5 12h14", "#F21E79"))
        self.new.setShortcut("Ctrl+N")
        self.new.setToolTip("New Conversation (Ctrl+N)")
        lay.addWidget(self.new)

        # Clean monochrome-icon feature links (zero clutter, zero emojis)
        self.web_agent_nav_btn = None
        for text, icon_path, slot in (
            ("Web Agent", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18", self.toggle_web_agent_mode),
            ("Screen Vision", "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z", self.prefill_vision),
            ("Skills && Routines", "M13 2L4 14h7l-1 8 9-12h-7Z", self._show_skills_routines_menu),
            ("Memories", "M6 4h12v16l-6-4-6 4Z", lambda: self.submit("list memories")),
        ):
            b = button(text, slot, "navbtn")
            b.setIcon(line_icon(icon_path, "#5A556C"))
            if text == "Web Agent":
                self.web_agent_nav_btn = b
            lay.addWidget(b)

        # Scrollable Projects + Conversations area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        s_lay = QVBoxLayout(inner)
        s_lay.setContentsMargins(2, 8, 2, 6)
        s_lay.setSpacing(3)

        s_lay.addWidget(QLabel("PROJECTS", objectName="sechead"))
        self.proj_label = QLabel("GWEN Workspace", objectName="projhdr")
        self.proj_label.setContentsMargins(8, 3, 4, 2)
        s_lay.addWidget(self.proj_label)

        for label, cmd in (
            ("Inspect Project", "inspect my coding project"),
            ("Run Tests", "run maven tests"),
            ("Open in IDE", "open my coding project in vs code"),
        ):
            sb = button(label, lambda checked=False, c=cmd: self.submit(c), "navsub")
            s_lay.addWidget(sb)

        s_lay.addSpacing(10)
        conv_row = QHBoxLayout()
        conv_row.setContentsMargins(0, 0, 0, 0)
        conv_row.addWidget(QLabel("CONVERSATIONS", objectName="sechead"))
        conv_row.addStretch()
        plus_conv = button("+", self.reset, "mini_refresh")
        plus_conv.setToolTip("New conversation")
        conv_row.addWidget(plus_conv)
        s_lay.addLayout(conv_row)

        self.conv_list_layout = QVBoxLayout()
        self.conv_list_layout.setContentsMargins(0, 2, 0, 0)
        self.conv_list_layout.setSpacing(2)
        s_lay.addLayout(self.conv_list_layout)
        s_lay.addStretch(1)

        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        # Hairline divider + Compact Model Usage Remaining section (neatly tucked in left sidebar!)
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background:#ECEAF2; border:none;")
        lay.addWidget(sep)

        u_hdr = QHBoxLayout()
        u_hdr.setContentsMargins(4, 2, 2, 0)
        u_hdr.addWidget(QLabel("MODEL USAGE", objectName="sechead"))
        u_hdr.addStretch()
        self.refresh_usage_btn = button("Refresh", lambda: self.refresh_usage_async(probe_groq=True), "mini_refresh")
        self.refresh_usage_btn.setToolTip("Fetch live OpenRouter credits and Groq remaining requests")
        u_hdr.addWidget(self.refresh_usage_btn)
        lay.addLayout(u_hdr)

        self.usage_cards_layout = QVBoxLayout()
        self.usage_cards_layout.setContentsMargins(0, 0, 0, 2)
        self.usage_cards_layout.setSpacing(2)
        lay.addLayout(self.usage_cards_layout)

        sep2 = QFrame()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet("background:#ECEAF2; border:none;")
        lay.addWidget(sep2)

        # Bottom pinned Settings (just like Antigravity!)
        settings_btn = button("Settings", lambda: None, "navbtn")
        settings_btn.setIcon(line_icon("M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z", "#5A556C"))
        settings_btn.clicked.connect(
            lambda: self.more_menu.popup(settings_btn.mapToGlobal(QPoint(0, -self.more_menu.sizeHint().height() - 4)))
        )
        lay.addWidget(settings_btn)
        return panel

    def _show_skills_routines_menu(self):
        menu = QMenu(self)
        menu.addAction("List saved skills", lambda: self.submit("list my skills"))
        menu.addAction("Save last task as a skill...", self._prefill_save_skill)
        menu.addSeparator()
        menu.addAction("List routines", lambda: self.submit("list routines"))
        menu.addAction("Connect Spotify", self.spotify_setup)
        menu.addAction("Chrome bridge setup", self.chrome_setup)
        btn = self.sender()
        pos = btn.mapToGlobal(QPoint(btn.width() + 4, 0)) if btn else self.mapToGlobal(QPoint(230, 160))
        menu.exec(pos)
        menu.deleteLater()

    def _build_feed(self, layout):
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea,QScrollArea > QWidget > QWidget {background:transparent;}")
        self.scroll.viewport().setAutoFillBackground(False)

        content = QWidget()
        self.feed = QVBoxLayout(content)
        self.feed.setContentsMargins(6, 12, 8, 12)
        self.feed.setSpacing(14)
        self.feed.addStretch(1)

        self.intro = QWidget()
        hello = QVBoxLayout(self.intro)
        hello.setContentsMargins(0, 0, 0, 0)
        hello.setSpacing(6)
        welcome = QLabel("Hey, I’m Gwen.")
        welcome.setStyleSheet("font:700 30px 'Segoe UI'; color:#161420; background:transparent;")
        hello.addWidget(welcome)

        self.hint = QLabel()
        self.hint.setStyleSheet("color:#4B465C; font:500 14px 'Segoe UI'; background:transparent;")
        hello.addWidget(self.hint)
        hello.addSpacing(8)

        suggestions = QHBoxLayout()
        suggestions.setSpacing(8)
        for text, slot in (
            ("Web Agent", self.prefill_web_agent),
            ("Inspect Project", lambda: self.submit("inspect my coding project")),
            ("Commands", lambda: self.submit("Help")),
        ):
            suggestions.addWidget(button(text, slot))
        suggestions.addStretch()
        hello.addLayout(suggestions)

        self.feed.addWidget(self.intro, 0, Qt.AlignLeft)
        self.feed.addStretch(0)
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        self.feed_content = content
        self.scroll.viewport().installEventFilter(self)
        content.installEventFilter(self)
        layout.addWidget(self.scroll, 1)

        # Floating jump-to-bottom pill button (shown only when scrolled up)
        self.scroll_bottom_btn = button("↓", self.scroll_to_bottom)
        self.scroll_bottom_btn.setParent(self.scroll.viewport())
        self.scroll_bottom_btn.setFixedSize(34, 34)
        self.scroll_bottom_btn.setToolTip("Scroll to bottom")
        self.scroll_bottom_btn.setStyleSheet(
            "QPushButton { background:rgba(255,255,255,245); color:#171522; border:1px solid #DFDCE9; "
            "border-radius:17px; font:700 15px 'Segoe UI'; padding:0; }"
            "QPushButton:hover { background:#FFF0F6; color:#F21E79; border-color:#F21E79; }"
        )
        self.scroll_bottom_btn.hide()

        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(self._on_scroll_value_changed)
        bar.rangeChanged.connect(self._on_scroll_range_changed)

    def _position_scroll_bottom_btn(self):
        if not hasattr(self, "scroll_bottom_btn"):
            return
        vp = self.scroll.viewport()
        x = max(8, (vp.width() - self.scroll_bottom_btn.width()) // 2)
        y = max(8, vp.height() - self.scroll_bottom_btn.height() - 10)
        self.scroll_bottom_btn.move(x, y)

    def _on_scroll_value_changed(self, value):
        bar = self.scroll.verticalScrollBar()
        near_bottom = value >= max(0, bar.maximum() - 28)
        self._stick_to_bottom = near_bottom
        if hasattr(self, "scroll_bottom_btn"):
            self._position_scroll_bottom_btn()
            self.scroll_bottom_btn.setVisible(bar.maximum() > 40 and not near_bottom)

    def _on_scroll_range_changed(self, _min, maximum):
        bar = self.scroll.verticalScrollBar()
        if self._stick_to_bottom:
            bar.setValue(maximum)
        if hasattr(self, "scroll_bottom_btn"):
            self._position_scroll_bottom_btn()
            self.scroll_bottom_btn.setVisible(maximum > 40 and bar.value() < maximum - 28)

    def scroll_to_bottom(self):
        self._stick_to_bottom = True
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        if hasattr(self, "scroll_bottom_btn"):
            self.scroll_bottom_btn.hide()

    def _all_bubbles(self) -> list[ComicBubble]:
        out: list[ComicBubble] = []
        for i in range(3, self.feed.count()):
            w = self.feed.itemAt(i).widget()
            if not w:
                continue
            b = w.findChild(ComicBubble)
            if b is not None:
                out.append(b)
        return out

    def _clear_multi_selection(self, keep=None):
        for b in self._all_bubbles():
            if b is not keep:
                b.label.setSelection(0, 0)
        self._multi_bubbles = []

    def _bubble_y_span(self, bubble: ComicBubble) -> tuple[int, int]:
        top_pt = bubble.mapTo(self.feed_content, QPoint(0, 0))
        return top_pt.y(), top_pt.y() + bubble.height()

    def _nearest_bubble_index(self, bubbles: list[ComicBubble], y: int) -> int:
        best_i, best_d = 0, 10**9
        for i, b in enumerate(bubbles):
            top, bot = self._bubble_y_span(b)
            if top <= y <= bot:
                return i
            d = min(abs(y - top), abs(y - bot))
            if d < best_d:
                best_d, best_i = d, i
        return best_i

    def _apply_multi_selection(self, gpos: QPoint):
        bubbles = self._all_bubbles()
        if not bubbles or self._drag_anchor_bubble not in bubbles:
            return
        y = self.feed_content.mapFromGlobal(gpos).y()
        start_i = bubbles.index(self._drag_anchor_bubble)
        end_i = self._nearest_bubble_index(bubbles, y)
        lo, hi = min(start_i, end_i), max(start_i, end_i)
        selected: list[ComicBubble] = []
        for i, b in enumerate(bubbles):
            if lo <= i <= hi:
                txt = b.label.text()
                b.label.setSelection(0, len(txt))
                selected.append(b)
            else:
                b.label.setSelection(0, 0)
        self._multi_bubbles = selected
        # Smooth edge auto-scroll while dragging near viewport top/bottom
        vp = self.scroll.viewport()
        vp_y = vp.mapFromGlobal(gpos).y()
        bar = self.scroll.verticalScrollBar()
        if vp_y < 28:
            bar.setValue(max(0, bar.value() - 22))
        elif vp_y > vp.height() - 28:
            bar.setValue(min(bar.maximum(), bar.value() + 22))

    def copy_selected_bubbles(self) -> bool:
        """Copy all currently highlighted bubbles (cross-bubble drag selection) to clipboard."""
        chosen = [b for b in self._multi_bubbles if b.label.selectedText()]
        if len(chosen) < 2:
            return False
        parts = []
        for b in chosen:
            txt = b.label.selectedText().strip() or b.label.text().strip()
            if txt:
                parts.append(f"{'You' if b.user else 'GWEN'}: {txt}")
        if not parts:
            return False
        QApplication.clipboard().setText("\n\n".join(parts))
        if hasattr(self, "copy_chat_btn"):
            self.copy_chat_btn.setText("Copied ✓")
            self._copy_chat_timer.start(1400)
        return True

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            gpos = event.globalPosition().toPoint()
            # Identify which bubble (if any) started this drag
            if isinstance(obj, ComicBubble):
                anchor = obj
            elif isinstance(obj, QLabel) and isinstance(obj.parent(), ComicBubble):
                anchor = obj.parent()
            else:
                anchor = None
            if anchor is None and obj in (self.scroll.viewport(), self.feed_content):
                bubbles = self._all_bubbles()
                if bubbles:
                    y = self.feed_content.mapFromGlobal(gpos).y()
                    anchor = bubbles[self._nearest_bubble_index(bubbles, y)]
            self._clear_multi_selection(keep=anchor)
            self._drag_anchor_bubble = anchor
            self._drag_multi_active = False
            return False

        if et == QEvent.MouseMove and (event.buttons() & Qt.LeftButton) and self._drag_anchor_bubble is not None:
            gpos = event.globalPosition().toPoint()
            y = self.feed_content.mapFromGlobal(gpos).y()
            top, bot = self._bubble_y_span(self._drag_anchor_bubble)
            if self._drag_multi_active or y < top - 4 or y > bot + 4:
                self._drag_multi_active = True
                self._apply_multi_selection(gpos)
                return True
            return False

        if et == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            was_multi = self._drag_multi_active
            self._drag_anchor_bubble = None
            self._drag_multi_active = False
            if was_multi:
                return True
            return False

        if et == QEvent.KeyPress and event.matches(QKeySequence.Copy):
            if self.copy_selected_bubbles():
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy) and self.copy_selected_bubbles():
            return
        super().keyPressEvent(event)

    def _collect_conversation_text(self, start_bubble=None) -> str:
        parts = []
        started = start_bubble is None
        for i in range(3, self.feed.count()):
            w = self.feed.itemAt(i).widget()
            if not w:
                continue
            bubble = w.findChild(ComicBubble)
            if not bubble:
                continue
            if not started:
                if bubble is start_bubble:
                    started = True
                else:
                    continue
            msg = bubble.label.text().strip()
            if msg:
                speaker = "You" if bubble.user else "GWEN"
                parts.append(f"{speaker}: {msg}")
        return "\n\n".join(parts)

    def copy_conversation(self, *, start_bubble=None):
        transcript = self._collect_conversation_text(start_bubble=start_bubble)
        if not transcript:
            return
        QApplication.clipboard().setText(transcript)
        if hasattr(self, "copy_chat_btn"):
            self.copy_chat_btn.setText("Copied ✓")
            self._copy_chat_timer.start(1500)

    def _reset_copy_chat_btn(self):
        if hasattr(self, "copy_chat_btn"):
            self.copy_chat_btn.setText("Copy chat")

    def _build_resume_banner(self, layout):
        self.resume_banner = QFrame()
        self.resume_banner.setObjectName("resumeBanner")
        self.resume_banner.setStyleSheet(
            "QFrame#resumeBanner { background: rgba(255, 255, 255, 244); "
            "border: 1px solid #F2A8C9; border-radius: 12px; }"
        )
        brow = QHBoxLayout(self.resume_banner)
        brow.setContentsMargins(14, 7, 10, 7)
        brow.setSpacing(8)
        self.resume_label = QLabel()
        self.resume_label.setStyleSheet("color:#1E1A2E; font:600 12.5px 'Segoe UI'; background:transparent;")
        self.resume_label.setWordWrap(False)
        brow.addWidget(self.resume_label, 1)
        self.resume_btn = button("Resume", lambda: self.submit("resume interrupted task"))
        self.resume_btn.setStyleSheet(
            "QPushButton { background:#F21E79; color:white; border:none; border-radius:9px; "
            "padding:4px 12px; min-height:24px; font:600 12px 'Segoe UI'; } QPushButton:hover { background:#D91367; }"
        )
        self.dismiss_resume_btn = button("Dismiss", self.dismiss_resume_banner)
        self.dismiss_resume_btn.setStyleSheet(
            "QPushButton { background:#F2EFF7; color:#524D64; border:none; border-radius:9px; "
            "padding:4px 10px; min-height:24px; font:500 12px 'Segoe UI'; } QPushButton:hover { background:#E6E2F0; }"
        )
        brow.addWidget(self.resume_btn)
        brow.addWidget(self.dismiss_resume_btn)
        self.resume_banner.hide()
        layout.addWidget(self.resume_banner)

    def _build_composer(self, layout):
        """Clean Antigravity-style floating white 2-row composer."""
        composer = QFrame(objectName="composer")
        lift(composer, 22, 5, QColor(20, 16, 40, 26))
        box = QVBoxLayout(composer)
        box.setContentsMargins(16, 11, 12, 9)
        box.setSpacing(8)

        self.input = HistoryLineEdit()
        self.input.setPlaceholderText("Ask GWEN anything...")
        palette = self.input.palette()
        palette.setColor(QPalette.PlaceholderText, QColor("#8F8AA3"))
        self.input.setPalette(palette)
        self.input.setMaxLength(32767)
        self.input.setMinimumHeight(26)
        self.input.returnPressed.connect(self.submit)
        draft = QHBoxLayout()
        draft.addWidget(self.input, 1)
        self.dictate = button("Dictate", self.toggle_dictation, "dockpill")
        self.dictate.setShortcut("Ctrl+Shift+D")
        self.dictate.setToolTip("Dictate an editable message (Ctrl+Shift+D). Finish sends audio to Google Gemini Live.")
        draft.addWidget(self.dictate)
        self.discard = button("Cancel", self.cancel_dictation, "dockpill")
        self.discard.setShortcut("Esc")
        self.discard.hide()
        draft.addWidget(self.discard)
        box.addLayout(draft)
        self.voice_note = QLabel()
        self.voice_note.setStyleSheet("color:#534767; font:500 12px 'Segoe UI';")
        self.voice_note.setWordWrap(True)
        self.voice_note.hide()
        box.addWidget(self.voice_note)
        self.input.textChanged.connect(self._draft_changed)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(5)

        plus_btn = button("+", self._show_quick_insert_menu, "dockicon")
        plus_btn.setToolTip("Quick actions")
        controls.addWidget(plus_btn)

        self.web_agent_chip = button("Web Agent ON  ×", lambda: self.toggle_web_agent_mode(enabled=False), "webagentchip")
        self.web_agent_chip.setIcon(line_icon("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18", "#FFFFFF"))
        self.web_agent_chip.setToolTip("Web Agent mode is ON — click to turn off")
        self.web_agent_chip.hide()
        controls.addWidget(self.web_agent_chip)

        self.mode = button("Offline · Qwen  ▾", self.choose_mode, "dockpill")
        self.mode.setAccessibleName("AI mode and models")
        controls.addWidget(self.mode)

        self.quota_pill = QLabel()
        self.quota_pill.setStyleSheet("color:#8A859D; font:500 11.5px 'Segoe UI'; background:transparent; padding-left:2px;")
        controls.addWidget(self.quota_pill)

        controls.addStretch()

        self.agent_mode_btn = button("Agent  ▾", self._show_agent_mode_menu, "dockpill")
        self.agent_mode_btn.setIcon(line_icon("M12 3l7 4v5c0 5-3.5 7.5-7 9-3.5-1.5-7-4-7-9V7l7-4Z", "#5A556C"))
        self.agent_mode_btn.setToolTip("Execution safety mode")
        controls.addWidget(self.agent_mode_btn)
        self.sync_agent_mode()

        self.stop_btn = button("Stop", self.n.stop_desktop_task, "stopbtn")
        self.stop_btn.setIcon(line_icon("M7 7h10v10H7Z", "#D91C47"))
        self.stop_btn.setToolTip("Stop current task")
        self.stop_btn.hide()
        controls.addWidget(self.stop_btn)

        self.mic = button("Mic off", self.n.toggle, "dockpill")
        controls.addWidget(self.mic)

        self.send = button("", lambda: self.submit(), "go")
        self.send.setIcon(send_chat_arrow_icon())
        self.send.setIconSize(QSize(15, 15))
        self.send.setAccessibleName("Send message")
        self.send.setFixedSize(32, 32)
        controls.addWidget(self.send)

        box.addLayout(controls)
        layout.addWidget(composer)

    def _draft_changed(self, text):
        if not text.strip():
            self._spoken_draft = False
        if not self.recording:
            self.voice_note.hide()

    def toggle_dictation(self):
        import core
        if self.recording:
            self.recording.done.set()
            self.dictate.setEnabled(False)
            return
        if self.n.thinking:
            self.voice_note.setText("Wait until GWEN finishes the task, then try again.")
            self.voice_note.show()
            return
        if self.n.busy.is_set():
            core.stop_speaking()
        session = self.recording = core.Dictation()
        self._show_recording(session, "Starting microphone...")
        self.discard.show()
        self.mic.setEnabled(False)
        self.send.setEnabled(False)
        previous = self.n.worker
        self._resume_wake = bool(previous and previous.is_alive() and not self.n.stop.is_set())
        if self._resume_wake:
            self.n.follow_up.cancel()
            self.n.stop.set()
            self.n.update_mic("Mic off")

        def capture():
            text = error = ""
            try:
                deadline = time.monotonic() + 3
                while self.n.busy.is_set() and not session.cancelled.wait(0.05):
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Audio playback is still active")
                if previous and previous.is_alive():
                    previous.join(3)
                    if previous.is_alive():
                        raise RuntimeError("Microphone busy")
                if not session.cancelled.is_set():
                    text = session.record(lambda state: self.dictation_status.emit(session, state))
            except Exception:
                error = "Dictation failed. Check microphone, Gemini key and connection."
            self.dictation_result.emit(session, text, error)

        threading.Thread(target=capture, daemon=True).start()

    def _show_recording(self, session, state):
        if self.recording is not session or session.cancelled.is_set():
            return
        live = state.startswith("Recording")
        self.dictate.setText("Finish" if live else state)
        self.dictate.setEnabled(live and not session.done.is_set())
        self.voice_note.setText(state + "  ·  Speak freely, then click Finish." if live else state)
        self.voice_note.show()

    def cancel_dictation(self):
        if self.recording:
            self.recording.cancel()
            self.voice_note.setText("Discarding recording...")
            self.dictate.setEnabled(False)

    def _finish_recording(self, session, text, error):
        if self.recording is not session:
            return
        self.recording = None
        self.dictate.setText("Dictate")
        self.dictate.setEnabled(True)
        self.discard.hide()
        self.mic.setEnabled(True)
        self.send.setEnabled(not self.n.thinking)
        if self._resume_wake and not self.n.closing:
            self.n.toggle()
        if session.cancelled.is_set():
            self.voice_note.hide()
            return
        if text:
            current = self.input.text()
            draft = current + (" " if current and not current[-1].isspace() else "") + text
            if len(draft.encode("utf-16-le")) // 2 > self.input.maxLength():
                QMessageBox.information(self, "Draft full", text)
                self.voice_note.hide()
                return
            self.input.setText(draft)
            self._spoken_draft = True
            self.input.setFocus()
            self.voice_note.setText("Gemini Live · Review your words, then press Enter for a spoken reply.")
        else:
            self.voice_note.setText(error or "No speech detected. Try again or check the selected microphone.")
        self.voice_note.show()

    def hideEvent(self, event):
        self.cancel_dictation()
        super().hideEvent(event)

    def _show_quick_insert_menu(self):
        menu = QMenu(self)
        menu.addAction("Isolated Web Agent...", self.prefill_web_agent)
        menu.addAction("Look at my desktop screen (Vision)", self.prefill_vision)
        menu.addAction("Save last task as a skill...", self._prefill_save_skill)
        menu.addSeparator()
        menu.addAction("Inspect coding project", lambda: self.submit("inspect my coding project"))
        menu.addAction("Summarize active Chrome tab", lambda: self.submit("summarize this chrome tab"))
        menu.addAction("Connect Spotify", self.spotify_setup)
        menu.addAction("Chrome bridge setup", self.chrome_setup)
        menu.addAction("Check permissions", lambda: self.submit("check permissions"))
        btn = self.sender()
        pos = btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 4)) if btn else self.mapToGlobal(QPoint(250, self.height() - 120))
        menu.exec(pos)
        menu.deleteLater()

    def _show_agent_mode_menu(self):
        menu = QMenu(self)
        import autonomous_agent
        cur = autonomous_agent.get_mode().value
        for key, title in (
            ("observe", "Observe  (read-only)"),
            ("assist", "Assist  (guided actions)"),
            ("agent", "Agent  (autonomous plans)"),
        ):
            act = menu.addAction(title)
            act.setCheckable(True)
            act.setChecked(cur == key)
            act.triggered.connect(lambda checked=False, m=key: self.select_agent_mode(m))
        pos = self.agent_mode_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 4))
        menu.exec(pos)
        menu.deleteLater()

    def toggle_web_agent_mode(self, _checked=False, *, enabled=None):
        self._web_agent_mode = (not self._web_agent_mode) if enabled is None else bool(enabled)
        on = self._web_agent_mode
        if hasattr(self, "web_agent_chip"):
            self.web_agent_chip.setVisible(on)
        btn = getattr(self, "web_agent_nav_btn", None)
        if btn is not None:
            btn.setText("Web Agent  ·  ON" if on else "Web Agent")
            btn.setIcon(
                line_icon("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18", "#D91367" if on else "#5A556C")
            )
            btn.setProperty("active", on)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()
        self.input.setPlaceholderText(
            "Web Agent ON — describe what to browse or open (e.g. LeetCode Two Sum)..." if on else "Ask GWEN anything..."
        )
        self.input.setFocus()

    def prefill_web_agent(self):
        self.toggle_web_agent_mode(enabled=True)

    def prefill_vision(self):
        if not ai_settings.key_path(ai_settings.VISION_KEY).exists():
            self.select_vision()
            return
        self.input.setText("look at my desktop screen and ")
        self.input.setFocus()
        self.input.setCursorPosition(len(self.input.text()))

    def _prefill_save_skill(self):
        self.input.setText("save that as a skill called ")
        self.input.setFocus()
        self.input.setCursorPosition(len(self.input.text()))

    def toggle_left_sidebar(self):
        self.left_sidebar.setVisible(not self.left_sidebar.isVisible())
        QTimer.singleShot(0, self.fit_bubbles)

    def refresh_usage_async(self, *, probe_groq: bool = False):
        if self._usage_refreshing:
            return
        self._usage_refreshing = True
        if hasattr(self, "refresh_usage_btn"):
            self.refresh_usage_btn.setText("...")
            self.refresh_usage_btn.setEnabled(False)

        def _worker():
            try:
                snaps = model_usage.refresh_all(probe_groq=probe_groq)
            except Exception:
                snaps = model_usage.get_snapshots()
            try:
                self.usage_ready.emit(snaps)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _render_usage_cards(self, snapshots):
        self._usage_refreshing = False
        if hasattr(self, "refresh_usage_btn"):
            self.refresh_usage_btn.setText("Refresh")
            self.refresh_usage_btn.setEnabled(True)
        if not hasattr(self, "usage_cards_layout"):
            return
        while self.usage_cards_layout.count():
            item = self.usage_cards_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        active_provider = os.getenv("GWEN_PROVIDER", "local")
        active_headline = ""
        for snap in snapshots or ():
            is_active = (snap.slot == active_provider)
            if is_active:
                active_headline = snap.headline
            on_click = None
            if snap.slot == ai_settings.VISION_KEY:
                on_click = lambda s=snap: self.select_vision()
            elif snap.slot == "local":
                on_click = lambda: self.switch_mode(False, provider="local")
            elif snap.slot in ai_settings.PROVIDERS:
                on_click = lambda p=snap.slot: self.switch_mode(True, provider=p)
            card = ModelUsageCard(snap, active=is_active, on_click=on_click)
            self.usage_cards_layout.addWidget(card)

        if hasattr(self, "quota_pill"):
            short = active_headline.replace("Unlimited · 100%", "Unlimited")
            self.quota_pill.setText(short if short and "click Refresh" not in short else "")

    def refresh_sidebar_context(self):
        proj_name = "GWEN Workspace"
        try:
            mem = getattr(self.n.brain, "memory", None)
            if mem is not None:
                ap = mem.project.get_active()
                if ap and ap.name:
                    proj_name = ap.name
        except Exception:
            pass
        if hasattr(self, "proj_label"):
            self.proj_label.setText(proj_name[:22])

        if hasattr(self, "conv_list_layout"):
            while self.conv_list_layout.count():
                w = self.conv_list_layout.takeAt(0).widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            cur_btn = button(f"•  {self._current_title[:20]}", lambda: self.input.setFocus(), "convactive")
            cur_btn.setToolTip(self._current_title)
            self.conv_list_layout.addWidget(cur_btn)
            for title, ts in reversed(self._recent_conversations[-6:]):
                old_btn = button(f"{title[:16]} · {ts}", lambda: self.input.setFocus(), "navsub")
                old_btn.setToolTip(f"{title} ({ts})")
                self.conv_list_layout.addWidget(old_btn)

        if hasattr(self, "breadcrumb"):
            self.breadcrumb.setText(f"GWEN  /  {self._current_title[:44]}")

    def refresh_resume_banner(self):
        try:
            import checkpoint_store
            resumable = checkpoint_store.CheckpointStore().list_resumable()
        except Exception:
            resumable = []
        if not resumable:
            self.resume_banner.hide()
            return
        rec = resumable[0]
        summary = (rec.user_text or "Interrupted task").strip()
        if len(summary) > 54:
            summary = summary[:51] + "..."
        left = len(rec.pending_steps)
        self.resume_label.setText(f"Interrupted task: {summary} ({left} step{'s' if left != 1 else ''} left)")
        self.resume_banner.show()

    def dismiss_resume_banner(self):
        try:
            import checkpoint_store
            store = checkpoint_store.CheckpointStore()
            for rec in store.list_resumable():
                store.delete(rec.checkpoint_id)
        except Exception:
            pass
        self.resume_banner.hide()

    def set_task_active(self, active, cancellable=False):
        self.stop_task.setEnabled(active and cancellable)
        self.pause_task.setEnabled(active and cancellable)
        if not active:
            self.pause_task.setText("Pause task")
            self._render_usage_cards(model_usage.get_snapshots())
            self.refresh_sidebar_context()
        self.stop_btn.setVisible(active and cancellable)

    def set_paused(self, paused):
        self.pause_task.setText("Resume task" if paused else "Pause task")

    def sync_agent_mode(self):
        import autonomous_agent
        current = autonomous_agent.get_mode().value
        for key, act in self._mode_actions.items():
            act.setChecked(key == current)
        if hasattr(self, "agent_mode_btn"):
            labels = {"observe": "Observe  ▾", "assist": "Assist  ▾", "agent": "Agent  ▾"}
            colors = {"observe": "#C47509", "assist": "#0D94B8", "agent": "#0F8E6E"}
            self.agent_mode_btn.setText(labels.get(current, "Agent  ▾"))
            self.agent_mode_btn.setIcon(
                line_icon("M12 3l7 4v5c0 5-3.5 7.5-7 9-3.5-1.5-7-4-7-9V7l7-4Z", colors.get(current, "#0F8E6E"))
            )

    def select_agent_mode(self, mode):
        import autonomous_agent
        try:
            if self.n.thinking:
                self.n.stop_desktop_task()
            autonomous_agent.set_mode(mode)
        except (ValueError, OSError):
            QMessageBox.warning(self, "GWEN", "Could not save the execution mode.")
        self.sync_agent_mode()

    def show_thinking(self, text="Thinking…"):
        if self.partial is not None:
            return
        if self._thinking_row is None:
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            avatar = ComicAvatarSmall(self.gwen_icon)
            bubble = ThinkingBubble(text)
            row.addWidget(avatar, 0, Qt.AlignBottom)
            row.addWidget(bubble)
            row.addStretch()
            self.feed.addWidget(row_widget)
            self._thinking_row = row_widget
            self._thinking_bubble = bubble
        else:
            self._thinking_bubble.set_status(text)

    def clear_thinking(self):
        if self._thinking_row is not None:
            if self._thinking_bubble is not None:
                self._thinking_bubble.anim.stop()
            self.feed.removeWidget(self._thinking_row)
            self._thinking_row.deleteLater()
            self._thinking_row = None
            self._thinking_bubble = None

    def set_mic(self, text):
        active = text.startswith(("Listening", "Transcribing"))
        self.mic.setText("Follow-up · 8s" if text == "Listening for follow-up" else
                         "Wake on" if active else "Wake off")
        tip = 'Say "hold on" to interrupt a reply. Click to mute.' if active else "Enable hands-free listening for Gwen"
        tip += "\nActivated voice and finished dictation use Google Gemini Live."
        if text.startswith("Gemini Live failed"):
            tip = text + ". Open Voice studio to update the Gemini key."
            self.mic.setText("Gemini error")
        self.mic.setToolTip(tip)
        self.mic.setIcon(
            line_icon(
                "M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4",
                "#0F8E6E" if active else "#544F66",
            )
        )
        self.mic.setStyleSheet("color:#0F8E6E;" if active else "")
        self.hint.setText(
            "Say “Gwen”, dictate, or type a message." if active else "Click Dictate to speak without a wake word."
        )
        self.mic_status = text
        provider = os.getenv("GWEN_PROVIDER", "local")
        cloud = provider in ai_settings.PROVIDERS
        mode_prefix = "Online" if cloud else {"ollama": "Ollama", "remote": "Remote"}.get(provider, "Offline")
        models = ai_settings.PROVIDERS[provider][0] if cloud else "Qwen"
        self.mode.setIcon(line_icon("M12 9a3 3 0 1 1-.01 0", "#0F9D76" if cloud else "#8F8AA3"))
        self.mode.setText(f"{mode_prefix} · {models}  ▾")
        import safety_guard
        badge = safety_guard.vision_activity_badge()
        status_text = models if text in ("Mic off", "Mic on") else models + "   ·   " + text
        if badge:
            status_text += "   ·   " + badge
        if active:
            status_text += "   ·   Gemini Live"
        self.status.setText(status_text)
        self._render_usage_cards(model_usage.get_snapshots())

    def toggle_confirm_everyday(self, enabled):
        import safety_guard
        try:
            safety_guard.set_confirm_everyday(enabled)
        except OSError:
            self.confirm_everyday_action.setChecked(safety_guard.confirm_everyday_enabled())
            QMessageBox.warning(self, "GWEN", "Could not save the confirmation preference.")

    def sync_vision_state(self):
        import vision
        self.vision_action.setChecked(vision.is_enabled())
        self.set_mic(getattr(self, "mic_status", "Mic off"))

    def _select_tts_voice(self, voice_key):
        import core as _core_voice
        try:
            chosen = _core_voice.set_tts_voice(voice_key)
        except (ValueError, OSError):
            return
        for k, act in getattr(self, "_voice_actions", {}).items():
            act.setChecked(k == chosen)

    def _select_mic_device(self, name):
        import core as _core_voice
        try:
            chosen = _core_voice.set_mic_device(name)
        except OSError:
            return
        for k, act in getattr(self, "_mic_actions", {}).items():
            act.setChecked(k == chosen)
        # Restart active mic stream cleanly so the new input device takes effect immediately
        if self.n.worker and self.n.worker.is_alive():
            self.n.toggle()
            QTimer.singleShot(350, self.n.toggle)

    def spotify_setup(self):
        import integrations

        path = integrations.DATA / "spotify.id"
        if not (integrations.DATA / "spotify.dpapi").exists():
            value, ok = QInputDialog.getText(
                self,
                "Spotify sign-in",
                "Create an app at developer.spotify.com/dashboard with redirect URI\n"
                "http://127.0.0.1:8888/callback\nEnter the public Client ID only. Never enter a secret.",
                text=path.read_text() if path.exists() else os.getenv("SPOTIFY_CLIENT_ID", ""),
            )
            if not ok:
                return
            if not re.fullmatch("[a-fA-F0-9]{32}", value.strip()):
                QMessageBox.warning(self, "Spotify", "Expected a 32-character Spotify Client ID.")
                return
            path.write_text(value.strip())
        self.submit("connect spotify")

    def chrome_setup(self):
        import integrations

        if not (integrations.EXTENSION / "manifest.json").is_file():
            QMessageBox.warning(self, "Chrome", "Run setup_jarvis.py first.")
            return
        if (
            QMessageBox.question(
                self,
                "Chrome setup",
                "Jarvis Control can read and change pages on all sites. Install only if you trust it.\n\n"
                "In chrome://extensions enable Developer mode, choose Load unpacked and paste the folder path.\n\n"
                "Copy the path to the clipboard and start the local bridge?",
            )
            == QMessageBox.Yes
        ):
            QApplication.clipboard().setText(str(integrations.EXTENSION.resolve()))
            (integrations.DATA / "chrome.enabled").touch()
            self.submit("chrome status")

    def select_vision(self, replace=False):
        if self.n.thinking:
            QMessageBox.information(self, "GWEN", "Wait for the current task to finish.")
            return
        slot = ai_settings.VISION_KEY
        label = ai_settings.VISION_MODELS["groq"][0]
        try:
            if not replace and ai_settings.key_path(slot).exists():
                ai_settings.validate_key(ai_settings.read(slot), slot)
                QMessageBox.information(self, label, "Vision key saved. Ask GWEN to inspect a window or screen anytime.")
                return
            key, accepted = QInputDialog.getText(
                self, label,
                "Enter a separate Groq API key for Qwen vision only.\n"
                "GWEN encrypts it for this Windows account. Your chat model and key stay unchanged.\n"
                "Approved images go to Groq in online mode. Charges may apply.\n"
                "Get a key at console.groq.com/keys",
                QLineEdit.Password,
            )
            if accepted and not self.n.thinking:
                ai_settings.save(key.strip(), slot)
                self._render_usage_cards(model_usage.get_snapshots())
        except ValueError as exc:
            QMessageBox.warning(self, label, str(exc))
        except Exception:
            QMessageBox.warning(self, label, "Cannot access the vision key. Try replacing it under API keys.")

    def toggle_vision(self, enabled):
        import vision

        if enabled:
            if (
                QMessageBox.question(
                    self,
                    "Enable Screen vision (opt-in)",
                    "Read-only window vision captures only the single window you approve.\n\n"
                    "• Images stay in memory and are never saved to disk.\n"
                    "• Password managers, incognito/private windows, and login/banking screens are blocked.\n"
                    "• GWEN always asks for approval and shows the exact window and destination model first.\n\n"
                    "Enable opt-in Screen vision?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                != QMessageBox.Yes
            ):
                self.vision_action.setChecked(False)
                return
        try:
            vision.set_enabled(enabled)
            if not enabled and getattr(self.n.brain.targets, "observations", None) is not None:
                self.n.brain.targets.observations.clear()
        except OSError:
            self.vision_action.setChecked(vision.is_enabled())
            QMessageBox.warning(self, "GWEN", "Could not save the Screen vision preference.")
        self.sync_vision_state()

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
        label = ai_settings.VISION_MODELS["groq"][0]
        configured = ai_settings.key_path(ai_settings.VISION_KEY).exists()
        menu.addAction(label + ("    (key saved)" if configured else ""), lambda: self.select_vision())
        menu.addSeparator()
        keys = menu.addMenu("API keys")
        if configured:
            keys.addAction("Replace " + label + " key...", lambda: self.select_vision(True))
            keys.addAction("Forget " + label + " key...", lambda: self.forget_key(ai_settings.VISION_KEY))
            keys.addSeparator()
        for key, (label, _, _, _) in ai_settings.PROVIDERS.items():
            exists = ai_settings.key_path(key).exists()
            keys.addAction(
                ("Replace " if exists else "Save ") + label + " and select...",
                lambda checked=False, p=key: self.switch_mode(True, True, p),
            )
            if exists:
                keys.addAction("Forget " + label + " key...", lambda checked=False, p=key: self.forget_key(p))
        pos = self.mode.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 4))
        menu.exec(pos)
        menu.deleteLater()

    def switch_mode(self, online, replace=False, provider="groq"):
        if self.n.thinking:
            QMessageBox.information(self, "GWEN", "Wait for the current task to finish.")
            return
        try:
            if online and (replace or not ai_settings.key_path(provider).exists()):
                label, _, _, site = ai_settings.PROVIDERS[provider]
                dialog = QInputDialog(self)
                dialog.setWindowTitle(label)
                dialog.setStyleSheet(
                    "QInputDialog {background:#FFFFFF;} QLabel,QLineEdit,QPushButton {color:#171522;} "
                    "QLineEdit,QPushButton {background:white;border:1.2px solid #D6D3E3;border-radius:10px;padding:8px;}"
                )
                dialog.setLabelText(
                    f"{label} receives up to four prior chat exchanges and planning text. Charges may apply.\n"
                    f"Get a key at {site}\nSave encrypted for this Windows account and select this model."
                )
                dialog.setTextEchoMode(QLineEdit.Password)
                dialog.setTextValue("")
                if not dialog.exec():
                    dialog.deleteLater()
                    return
                key = dialog.textValue().strip()
                dialog.setTextValue("")
                dialog.deleteLater()
                if self.n.thinking:
                    return
                ai_settings.save(key, provider)
            ai_settings.activate(online, provider=provider)
            self.n.brain.on_provider_change(provider if online else "local", reset_session=True)
            self.set_mic(self.mic_status)
        except ValueError as exc:
            QMessageBox.warning(self, "GWEN", str(exc))
        except Exception:
            QMessageBox.warning(self, "GWEN", "Could not access the saved settings. Try replacing the key.")

    def forget_key(self, provider="groq"):
        if self.n.thinking:
            return
        vision_key = provider == ai_settings.VISION_KEY
        active = not vision_key and os.getenv("GWEN_PROVIDER") == provider
        label = ai_settings.VISION_MODELS["groq"][0] if vision_key else ai_settings.PROVIDERS[provider][0]
        prompt = "Remove the saved " + label + " key"
        if (
            QMessageBox.question(
                self,
                "GWEN",
                prompt + (" and switch to Offline?" if active else "?"),
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            if self.n.thinking:
                return
            if active:
                ai_settings.activate(False)
                self.n.brain.on_provider_change("local", reset_session=True)
                self.set_mic(self.mic_status)
            ai_settings.key_path(provider).unlink(missing_ok=True)
            self._render_usage_cards(model_usage.get_snapshots())
        except Exception:
            QMessageBox.warning(self, "GWEN", "Could not remove the saved key.")

    def stream(self, fragment):
        self.clear_thinking()
        if self.partial is None:
            self.add("")
            self.partial = self.feed.itemAt(self.feed.count() - 1).widget().findChild(QLabel, "message")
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
        event.ignore()
        self.hide()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self.refresh_sidebar_context()
        self._render_usage_cards(model_usage.get_snapshots())

    def reset(self):
        self.cancel_dictation()
        if self.n.thinking:
            return
        if self._current_title != "New Conversation" and self.feed.count() > 3:
            self._recent_conversations.append((self._current_title, time.strftime("%#I:%M %p")))
        self._current_title = "New Conversation"
        self.clear_thinking()
        while self.feed.count() > 3:
            self.feed.takeAt(3).widget().deleteLater()
        self.n.brain.reset_session()
        self.input.clear()
        self.n.hide_panel()
        self.intro.show()
        self.hint.show()
        self.refresh_resume_banner()
        self.refresh_sidebar_context()

    def add(self, text, user=False):
        if not user:
            self.clear_thinking()
        if user and self._current_title == "New Conversation" and text.strip():
            self._current_title = text.strip()[:38]
            self.refresh_sidebar_context()
        if self.partial is not None and not user:
            self.partial.setText(text)
            self.partial = None
            self.fit_bubbles()
            self.send.setEnabled(True)
            self.new.setEnabled(True)
            self.input.setPlaceholderText("Ask GWEN anything...")
            self._render_usage_cards(model_usage.get_snapshots())
            return
        self.intro.hide()
        self.hint.hide()

        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        bubble = ComicBubble(
            text,
            user=user,
            on_copy_conversation=self.copy_conversation,
            on_copy_from_here=lambda b: self.copy_conversation(start_bubble=b),
            on_copy_selection=self.copy_selected_bubbles,
        )
        bubble.installEventFilter(self)
        bubble.label.installEventFilter(self)
        if user:
            self._stick_to_bottom = True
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
        self.input.setPlaceholderText("Thinking…" if user else "Ask GWEN anything...")
        if self.feed.count() > 104:
            self.feed.takeAt(3).widget().deleteLater()
        if not user:
            self._render_usage_cards(model_usage.get_snapshots())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        avail = self.center_host.width() if hasattr(self, "center_host") else (self.width() - 36)
        self.center.setFixedWidth(min(780, max(360, avail - 16)))
        self._position_scroll_bottom_btn()
        QTimer.singleShot(0, self.fit_bubbles)

    def fit_bubbles(self):
        viewport_w = self.scroll.viewport().width()
        max_label_w = max(180, int(viewport_w * 0.68))
        for i in range(3, self.feed.count()):
            item_widget = self.feed.itemAt(i).widget()
            if not item_widget:
                continue
            label = item_widget.findChild(QLabel, "message")
            if not label:
                continue
            fm = label.fontMetrics()
            lines = label.text().splitlines() or [""]
            natural = max(fm.horizontalAdvance(line) for line in lines) + 34
            label.setFixedWidth(min(max_label_w, max(128, natural)))
            bubble = item_widget.findChild(ComicBubble)
            if bubble:
                bubble.updateGeometry()
                bubble.update()

    def submit(self, command=None):
        text = command or self.input.text().strip()
        if not text or self.n.thinking or self.recording:
            return
        spoken = self._spoken_draft and not command
        if not command:
            # Never send an empty "web agent:" prefix as a wasted chat message; toggle mode instead.
            if re.fullmatch(r"(?:web|browser)\s+agent\s*:?", text, re.I):
                self.input.clear()
                self.toggle_web_agent_mode(enabled=True)
                return
            self.input.record(text)
            self.input.clear()
            if self._web_agent_mode:
                import web_agent
                if web_agent.route_request(text) is None:
                    text = f"web agent: {text}"
        self.n.run_command(text, spoken, chat_only=True)


class Calculator(QWidget):
    """Spider-Verse themed built-in decimal calculator fallback."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("GWEN Calculator")
        self.setMinimumSize(316, 444)
        self.setStyleSheet(STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)

        self.expr = QLabel("", objectName="calc_expr")
        self.expr.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.expr.setFixedHeight(20)
        layout.addWidget(self.expr)

        self.out = QLineEdit("0", objectName="calc_out")
        self.out.setReadOnly(True)
        self.out.setAlignment(Qt.AlignRight)
        layout.addWidget(self.out)

        grid = QGridLayout()
        grid.setSpacing(8)
        for i, k in enumerate("C±%÷789×456−123+0.⌫="):
            role = (
                "go"
                if k == "="
                else "op"
                if k in "÷×−+"
                else "util"
                if k in "C±%⌫"
                else ""
            )
            b = button(k, lambda _, x=k: self.key(x), role)
            grid.addWidget(b, i // 4, i % 4)
        layout.addLayout(grid)
        self.key("C")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#120E22"))
        bg.setColorAt(0.55, QColor("#1B132B"))
        bg.setColorAt(1.0, QColor("#251226"))
        p.fillRect(self.rect(), bg)

        pink_glow = QRadialGradient(QPointF(w * 0.92, h * 0.95), max(w, h) * 0.6)
        pink_glow.setColorAt(0.0, _sv_alpha(SV_PINK, 0.22))
        pink_glow.setColorAt(1.0, _sv_alpha(SV_PINK, 0.0))
        p.fillRect(self.rect(), pink_glow)

        cyan_glow = QRadialGradient(QPointF(w * 0.1, h * 0.08), max(w, h) * 0.45)
        cyan_glow.setColorAt(0.0, _sv_alpha(SV_CYAN, 0.12))
        cyan_glow.setColorAt(1.0, _sv_alpha(SV_CYAN, 0.0))
        p.fillRect(self.rect(), cyan_glow)

        draw_radial_web(
            p, QPointF(w + 6, -6), 130, 96, 178, 5, (0.3, 0.6, 0.9), _sv_alpha(SV_PINK, 0.14), 0.95
        )
        p.end()

    def keyPressEvent(self, e):
        k = {
            Qt.Key_Return: "=",
            Qt.Key_Enter: "=",
            Qt.Key_Backspace: "⌫",
            Qt.Key_Escape: "C",
        }.get(e.key(), e.text().translate(str.maketrans("*/-", "×÷−")))
        if k and k in "0123456789.+−×÷=C⌫%":
            self.key(k)

    def key(self, k):
        t = self.out.text()
        if k == "C" or t == "Error":
            self.acc = self.op = None
            self.fresh = True
            self.out.setText("0")
            self.expr.setText("")
            if k == "C":
                return
            t = "0"
        if k in "0123456789.":
            if self.fresh:
                t = "0"
            if k == "." and "." in t:
                return
            self.out.setText((("" if t == "0" and k != "." else t) + k)[:18])
            self.fresh = False
            return
        if k == "⌫":
            if not self.fresh:
                self.out.setText(t[:-1] if len(t) > 1 and t[:-1] != "-" else "0")
            return
        try:
            x = Decimal(t)
            if k == "±":
                x = -x
            elif k == "%":
                x /= 100
            else:
                if self.op and not self.fresh:
                    lhs = self.acc
                    op = self.op
                    x = {
                        "+": Decimal.__add__,
                        "−": Decimal.__sub__,
                        "×": Decimal.__mul__,
                        "÷": Decimal.__truediv__,
                    }[op](lhs, x)
                    self.expr.setText(f"{lhs} {op} {t} =" if k == "=" else f"{x} {k}")
                elif k != "=":
                    self.expr.setText(f"{x} {k}")
                self.acc = x
                self.op = None if k == "=" else k
                self.fresh = True
            self.out.setText(str(x))
        except DecimalException:
            self.out.setText("Error")
            self.expr.setText("")
