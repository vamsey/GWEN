"""GWEN Antigravity-style 3-pane desktop workspace and Spider-Verse built-in fallback calculator."""
from decimal import Decimal, DecimalException
import os
import re
import threading
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPalette,
    QPixmap,
    QRadialGradient,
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


class Chat(QWidget):
    """Antigravity 3-pane Spider-Verse desktop workspace with live model usage & organized features."""

    usage_ready = Signal(object)

    def __init__(self, n):
        super().__init__()
        self.n = n
        self.setWindowTitle("GWEN")
        self.setMinimumSize(860, 560)
        self.resize(1180, 720)
        self.setStyleSheet(CHAT_STYLE)
        self.sky = self._load_skyline()
        self.gwen_icon = QIcon(str(ASSETS / "gwen.ico"))
        self._thinking_row = None
        self._thinking_bubble = None
        self._recent_conversations: list[tuple[str, str]] = []
        self._current_title = "New Conversation"
        self._usage_refreshing = False
        self.usage_ready.connect(self._render_usage_cards)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Shared actions/menus referenced across topbar, composer, and settings
        self._init_shared_actions()
        outer.addWidget(self._build_topbar())

        # 3-Pane Antigravity Body: Left Sidebar | Center Chat | Right Overview & Model Usage
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.left_sidebar = self._build_left_sidebar()
        body.addWidget(self.left_sidebar)

        self.center_host = QWidget()
        self.center_host.setAttribute(Qt.WA_TranslucentBackground)
        center_outer = QVBoxLayout(self.center_host)
        center_outer.setContentsMargins(0, 0, 0, 0)
        center_outer.setSpacing(0)

        center = QWidget()
        center.setMaximumWidth(828)
        center.setMinimumWidth(420)
        center_outer.addWidget(center, 1, Qt.AlignHCenter)
        layout = QVBoxLayout(center)
        layout.setContentsMargins(22, 8, 22, 14)
        layout.setSpacing(10)

        self._build_feed(layout)
        self._build_resume_banner(layout)
        self._build_composer(layout)

        self.status = QLabel()
        self.status.setStyleSheet("color:#C9BFE0; font:500 11.5px 'Segoe UI'; background:transparent;")
        layout.addWidget(self.status, 0, Qt.AlignCenter)
        self.center = center

        body.addWidget(self.center_host, 1)

        self.right_drawer = self._build_right_drawer()
        body.addWidget(self.right_drawer)

        outer.addLayout(body, 1)

        self.partial = None
        self.set_mic(n.mic.text())
        self.refresh_resume_banner()
        self.refresh_sidebar_context()
        self._render_usage_cards(model_usage.get_snapshots())
        # Quietly fetch free OpenRouter credits in background shortly after startup (zero tokens)
        QTimer.singleShot(800, lambda: self.refresh_usage_async(probe_groq=False))

    def _load_skyline(self):
        sky = QPixmap(str(ROOT / ".runtime" / "skyline.webp"))
        if sky.height() > sky.width():
            sky = sky.transformed(QTransform().rotate(-90))
        if sky.isNull():
            sky = QPixmap(str(ASSETS / "city.png"))
        return sky

    def _init_shared_actions(self):
        """Create menu actions once so checks.py, gwen.py, topbar, and Settings stay in sync."""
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
            ("agent", "Agent (approved plans)"),
        ):
            act = mode_menu.addAction(title)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, m=key: self.select_agent_mode(m))
            self._mode_actions[key] = act

        self.more_menu.addSeparator()
        self.more_menu.addAction("Hide chat", self.hide)
        self.more_menu.addAction("AI mode and models", self.choose_mode)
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

        self.more_menu.addAction("Revoke vision & stop", lambda: self.n.emergency_stop_and_revoke("menu_revoke"))
        self.more_menu.addAction("Check permissions", lambda: self.submit("check permissions"))
        self.more_menu.addAction("Connect Spotify", self.spotify_setup)
        self.more_menu.addAction("Disconnect Spotify", lambda: self.submit("disconnect spotify"))
        self.more_menu.addAction("Chrome setup", self.chrome_setup)
        self.more_menu.addAction("Saved memories", lambda: self.submit("list memories"))
        self.more_menu.addAction("Saved skills", lambda: self.submit("list my skills"))
        self.more_menu.addAction("Routines", lambda: self.submit("list routines"))
        self.more_menu.addAction("Show commands", lambda: self.submit("Help"))
        self.more_menu.addSeparator()
        self.more_menu.addAction("Quit GWEN", self.n.close)

    def _build_topbar(self):
        bar = QFrame(objectName="topbar")
        bar.setFixedHeight(48)
        nav = QHBoxLayout(bar)
        nav.setContentsMargins(14, 0, 14, 0)
        nav.setSpacing(8)

        mark = QLabel()
        mark.setPixmap(self.gwen_icon.pixmap(26, 26))
        nav.addWidget(mark)

        self.left_toggle = button("", self.toggle_left_sidebar, "iconbtn")
        self.left_toggle.setIcon(line_icon("M4 5h16v14H4ZM9 5v14", "#D8CEEC"))
        self.left_toggle.setToolTip("Toggle left sidebar")
        nav.addWidget(self.left_toggle)

        nav.addSpacing(4)
        self.breadcrumb = QLabel("GWEN  /  New Conversation")
        self.breadcrumb.setStyleSheet("color:#F2ECFF; font:600 13.5px 'Segoe UI'; background:transparent;")
        nav.addWidget(self.breadcrumb)
        nav.addStretch()

        self.open_ide_btn = button("Open IDE", lambda: self.submit("open my coding project in vs code"), "toppill")
        self.open_ide_btn.setIcon(line_icon("M8 9l-3 3 3 3M16 9l3 3-3 3M13 6l-2 12", "#7CEEFF"))
        self.open_ide_btn.setToolTip("Open saved coding project in IDE")
        nav.addWidget(self.open_ide_btn)

        self.right_toggle = button("", self.toggle_right_drawer, "iconbtn")
        self.right_toggle.setIcon(line_icon("M4 5h16v14H4ZM15 5v14", "#D8CEEC"))
        self.right_toggle.setToolTip("Toggle Overview & Model Usage panel")
        nav.addWidget(self.right_toggle)

        more = QPushButton(objectName="more")
        more.setIcon(line_icon("M5 12h.2M12 12h.2M19 12h.2", "#E2D8F4"))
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
        panel.setFixedWidth(232)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(10, 12, 10, 10)
        lay.setSpacing(6)

        self.new = button("New Conversation", self.reset, "new")
        self.new.setIcon(line_icon("M12 5v14M5 12h14", "#FF8FC2"))
        self.new.setShortcut("Ctrl+N")
        self.new.setToolTip("New Conversation (Ctrl+N)")
        lay.addWidget(self.new)

        # Primary organized feature shortcuts (Antigravity-style top links)
        for text, icon_path, color, slot in (
            ("Web Agent", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3a14 14 0 0 1 0 18", "#37DDE5", self.prefill_web_agent),
            ("Saved Skills", "M13 2L4 14h7l-1 8 9-12h-7Z", "#FFB86C", lambda: self.submit("list my skills")),
            ("Routines", "M4 7h16M4 12h11M4 17h14", "#FF8CC8", lambda: self.submit("list routines")),
            ("Memories", "M6 4h12v16l-6-4-6 4Z", "#B59BFF", lambda: self.submit("list memories")),
        ):
            b = button(text, slot, "navbtn")
            b.setIcon(line_icon(icon_path, color))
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
        s_lay.setContentsMargins(2, 6, 4, 6)
        s_lay.setSpacing(4)

        proj_head = QLabel("PROJECTS", objectName="sechead")
        s_lay.addWidget(proj_head)

        self.proj_label = QLabel("  GWEN Workspace", objectName="projhdr")
        s_lay.addWidget(self.proj_label)

        for label, cmd in (
            ("Inspect Project", "inspect my coding project"),
            ("Run Maven Tests", "run maven tests"),
            ("Git Status && Branch", "git status"),
            ("Open in VS Code", "open my coding project in vs code"),
        ):
            sb = button(label, lambda checked=False, c=cmd: self.submit(c), "navsub")
            s_lay.addWidget(sb)

        s_lay.addSpacing(10)
        conv_row = QHBoxLayout()
        conv_row.setContentsMargins(0, 0, 0, 0)
        conv_row.addWidget(QLabel("CONVERSATIONS", objectName="sechead"))
        conv_row.addStretch()
        plus_conv = button("+", self.reset, "mini_refresh")
        plus_conv.setToolTip("Start new conversation")
        conv_row.addWidget(plus_conv)
        s_lay.addLayout(conv_row)

        self.conv_list_layout = QVBoxLayout()
        self.conv_list_layout.setContentsMargins(0, 2, 0, 0)
        self.conv_list_layout.setSpacing(3)
        s_lay.addLayout(self.conv_list_layout)
        s_lay.addStretch(1)

        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        # Bottom Settings button (pinned just like Antigravity's left sidebar)
        settings_btn = button("Settings", lambda: None, "navbtn")
        settings_btn.setIcon(line_icon("M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z", "#C8BEDC"))
        settings_btn.clicked.connect(
            lambda: self.more_menu.popup(settings_btn.mapToGlobal(QPoint(0, -self.more_menu.sizeHint().height() - 4)))
        )
        lay.addWidget(settings_btn)
        return panel

    def _build_right_drawer(self):
        drawer = QFrame(objectName="rightdrawer")
        drawer.setFixedWidth(282)
        outer_lay = QVBoxLayout(drawer)
        outer_lay.setContentsMargins(10, 10, 10, 10)
        outer_lay.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(2, 2, 4, 6)
        lay.setSpacing(10)

        # 1. Overview Feature Card (Antigravity right-side Overview card)
        ov_card = QFrame(objectName="sidecard")
        ov_lay = QVBoxLayout(ov_card)
        ov_lay.setContentsMargins(10, 10, 10, 10)
        ov_lay.setSpacing(4)
        ov_lay.addWidget(QLabel("OVERVIEW", objectName="sechead"))

        self.notch_control = button("Close notch", self.toggle_notch, "navbtn")
        self.notch_control.setIcon(line_icon("M7 8h10a4 4 0 0 1 0 8H7a4 4 0 0 1 0-8Z", "#FF8FC2"))
        ov_lay.addWidget(self.notch_control)

        for label, icon_path, color, slot in (
            ("Browser / Web Agent", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18", "#37DDE5", self.prefill_web_agent),
            ("Screen Vision", "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z", "#FF80BE", self.prefill_vision),
            ("Spotify && Audio", "M9 18V5l12-2v13M6 18a3 3 0 1 1 0-6 3 3 0 0 1 0 6ZM18 16a3 3 0 1 1 0-6 3 3 0 0 1 0 6Z", "#7EE7C3", self.spotify_setup),
            ("Chrome Bridge", "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z", "#FFD07A", self.chrome_setup),
            ("Permissions && Health", "M12 3l7 4v5c0 5-3.5 7.5-7 9-3.5-1.5-7-4-7-9V7l7-4Z", "#B9A7FF", lambda: self.submit("check permissions")),
            ("All Commands", "M4 6l6 6-6 6M12 18h8", "#D0C6E6", lambda: self.submit("Help")),
        ):
            b = button(label, slot, "navbtn")
            b.setIcon(line_icon(icon_path, color))
            ov_lay.addWidget(b)
        lay.addWidget(ov_card)

        # 2. Model Usage Remaining Card (live per-model quotas + Refresh button)
        usage_hdr = QHBoxLayout()
        usage_hdr.setContentsMargins(2, 0, 2, 0)
        usage_hdr.addWidget(QLabel("MODEL USAGE & QUOTAS", objectName="sechead"))
        usage_hdr.addStretch()
        self.refresh_usage_btn = button("Refresh", lambda: self.refresh_usage_async(probe_groq=True), "mini_refresh")
        self.refresh_usage_btn.setToolTip("Fetch live OpenRouter credits and Groq rate limits")
        usage_hdr.addWidget(self.refresh_usage_btn)
        lay.addLayout(usage_hdr)

        self.usage_cards_layout = QVBoxLayout()
        self.usage_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.usage_cards_layout.setSpacing(6)
        lay.addLayout(self.usage_cards_layout)

        # 3. Compact Session Summary Footer
        self.session_meta_label = QLabel()
        self.session_meta_label.setStyleSheet("color:#9B91B4; font:500 11px 'Segoe UI'; background:transparent;")
        self.session_meta_label.setWordWrap(True)
        lay.addWidget(self.session_meta_label)
        lay.addStretch(1)

        scroll.setWidget(body)
        outer_lay.addWidget(scroll, 1)
        return drawer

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
        hello.setSpacing(8)
        welcome = QLabel("Hey, I’m Gwen.")
        welcome.setStyleSheet("font:700 32px 'Segoe UI';color:white;")
        lift(welcome, 16, 3, QColor(10, 6, 22, 185))
        hello.addWidget(welcome)

        self.hint = QLabel()
        self.hint.setStyleSheet("color:#F1EAF8; font:14px 'Segoe UI';")
        lift(self.hint, 10, 2, QColor(10, 6, 22, 160))
        hello.addWidget(self.hint)
        hello.addSpacing(8)

        suggestions = QHBoxLayout()
        suggestions.setSpacing(8)
        for text, icon_path, slot in (
            ("Web Agent", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18", self.prefill_web_agent),
            ("Inspect Project", "M8 9l-3 3 3 3M16 9l3 3-3 3", lambda: self.submit("inspect my coding project")),
            ("Saved Skills", "M13 2L4 14h7l-1 8 9-12h-7Z", lambda: self.submit("list my skills")),
            ("Commands", "M4 6l6 6-6 6M12 18h8", lambda: self.submit("Help")),
        ):
            chip = button(text, slot)
            chip.setIcon(line_icon(icon_path))
            suggestions.addWidget(chip)
        suggestions.addStretch()
        hello.addLayout(suggestions)

        self.feed.addWidget(self.intro, 0, Qt.AlignLeft)
        self.feed.addStretch(0)
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addWidget(self.scroll, 1)

        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _, m: bar.setValue(m))

    def _build_resume_banner(self, layout):
        """Sleek dismissible banner shown above the composer when an interrupted checkpoint exists."""
        self.resume_banner = QFrame()
        self.resume_banner.setObjectName("resumeBanner")
        self.resume_banner.setStyleSheet(
            "QFrame#resumeBanner { background: rgba(24, 20, 46, 225); "
            "border: 1px solid rgba(56, 224, 255, 140); border-radius: 14px; }"
        )
        brow = QHBoxLayout(self.resume_banner)
        brow.setContentsMargins(14, 7, 10, 7)
        brow.setSpacing(8)
        self.resume_label = QLabel()
        self.resume_label.setStyleSheet("color:#ECF6FF; font:600 12.5px 'Segoe UI'; background:transparent;")
        self.resume_label.setWordWrap(False)
        brow.addWidget(self.resume_label, 1)
        self.resume_btn = button("Resume", lambda: self.submit("resume interrupted task"))
        self.resume_btn.setStyleSheet(
            "QPushButton { background:#FF2A7A; color:white; border:none; border-radius:10px; "
            "padding:4px 12px; font:600 12px 'Segoe UI'; } QPushButton:hover { background:#FF4D91; }"
        )
        self.dismiss_resume_btn = button("Dismiss", self.dismiss_resume_banner)
        self.dismiss_resume_btn.setStyleSheet(
            "QPushButton { background:rgba(255,255,255,22); color:#D7CCDF; border:none; border-radius:10px; "
            "padding:4px 10px; font:500 12px 'Segoe UI'; } QPushButton:hover { background:rgba(255,255,255,40); }"
        )
        brow.addWidget(self.resume_btn)
        brow.addWidget(self.dismiss_resume_btn)
        self.resume_banner.hide()
        layout.addWidget(self.resume_banner)

    def _build_composer(self, layout):
        """Antigravity-style 2-row floating composer dock (input on top; + / model / mode / mic / send below)."""
        composer = QFrame(objectName="composer")
        lift(composer, 22, 6, QColor(0, 0, 0, 120))
        box = QVBoxLayout(composer)
        box.setContentsMargins(16, 10, 12, 10)
        box.setSpacing(8)

        self.input = HistoryLineEdit()
        self.input.setPlaceholderText("Ask GWEN anything, or try 'web agent: ...'")
        palette = self.input.palette()
        palette.setColor(QPalette.PlaceholderText, QColor("#B4ABC8"))
        self.input.setPalette(palette)
        self.input.setMaxLength(450)
        self.input.setMinimumHeight(28)
        self.input.returnPressed.connect(self.submit)
        box.addWidget(self.input)

        # Bottom toolbar inside composer (matches Antigravity UX)
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)

        plus_btn = button("+", self._show_quick_insert_menu, "dockicon")
        plus_btn.setToolTip("Quick actions (Web Agent, Vision, Save Skill)")
        controls.addWidget(plus_btn)

        self.mode = button("Offline  ▾", self.choose_mode, "dockpill")
        self.mode.setAccessibleName("AI mode and models")
        controls.addWidget(self.mode)

        self.quota_pill = QLabel()
        self.quota_pill.setStyleSheet("color:#9FE8F5; font:600 11px 'Segoe UI'; background:transparent; padding-left:4px;")
        controls.addWidget(self.quota_pill)

        controls.addStretch()

        self.agent_mode_btn = button("Agent  ▾", self._show_agent_mode_menu, "dockpill")
        self.agent_mode_btn.setIcon(line_icon("M12 3l7 4v5c0 5-3.5 7.5-7 9-3.5-1.5-7-4-7-9V7l7-4Z", "#7EE7C3"))
        self.agent_mode_btn.setToolTip("Execution safety mode (Observe / Assist / Agent)")
        controls.addWidget(self.agent_mode_btn)
        self.sync_agent_mode()

        self.stop_btn = button("Stop", self.n.stop_desktop_task, "stopbtn")
        self.stop_btn.setIcon(line_icon("M7 7h10v10H7Z", "#FF94A4"))
        self.stop_btn.setToolTip("Stop current desktop task")
        self.stop_btn.hide()
        controls.addWidget(self.stop_btn)

        self.mic = button("Mic off", self.n.toggle, "dockpill")
        controls.addWidget(self.mic)

        self.send = button("", lambda: self.submit(), "go")
        self.send.setIcon(send_chat_arrow_icon())
        self.send.setIconSize(QSize(16, 16))
        self.send.setAccessibleName("Send message")
        self.send.setFixedSize(34, 34)
        controls.addWidget(self.send)

        box.addLayout(controls)
        layout.addWidget(composer)

    def _show_quick_insert_menu(self):
        menu = QMenu(self)
        menu.addAction("Isolated Web Agent...", self.prefill_web_agent)
        menu.addAction("Look at my desktop screen (Vision)", self.prefill_vision)
        menu.addAction("Save last task as a skill...", self._prefill_save_skill)
        menu.addSeparator()
        menu.addAction("Inspect coding project", lambda: self.submit("inspect my coding project"))
        menu.addAction("Summarize active Chrome tab", lambda: self.submit("summarize this chrome tab"))
        menu.addAction("Check permissions", lambda: self.submit("check permissions"))
        btn = self.sender()
        pos = btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 4)) if btn else self.mapToGlobal(QPoint(40, self.height() - 120))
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

    def prefill_web_agent(self):
        self.input.setText("web agent: ")
        self.input.setFocus()
        self.input.setCursorPosition(len(self.input.text()))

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

    def toggle_right_drawer(self):
        self.right_drawer.setVisible(not self.right_drawer.isVisible())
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
            self.usage_ready.emit(snaps)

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
            self.quota_pill.setText(active_headline if active_headline and "click Refresh" not in active_headline else "")

    def refresh_sidebar_context(self):
        """Refresh active project, conversation history list, and right-drawer session metadata."""
        # Project name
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
            self.proj_label.setText(f"  📁  {proj_name[:22]}")

        # Conversation list
        if hasattr(self, "conv_list_layout"):
            while self.conv_list_layout.count():
                w = self.conv_list_layout.takeAt(0).widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            cur_btn = button(f"●  {self._current_title[:18]}", lambda: self.input.setFocus(), "convactive")
            cur_btn.setToolTip(self._current_title)
            self.conv_list_layout.addWidget(cur_btn)
            for title, ts in reversed(self._recent_conversations[-6:]):
                old_btn = button(f"○  {title[:15]} · {ts}", lambda: self.input.setFocus(), "navsub")
                old_btn.setToolTip(f"{title} ({ts})")
                self.conv_list_layout.addWidget(old_btn)

        # Breadcrumb
        if hasattr(self, "breadcrumb"):
            self.breadcrumb.setText(f"GWEN  /  {self._current_title[:42]}")

        # Session metadata footer
        if hasattr(self, "session_meta_label"):
            import autonomous_agent
            skills_n = 0
            mems_n = 0
            try:
                import skill_store
                skills_n = len(skill_store.SkillStore().list_skills(include_revoked=False))
            except Exception:
                pass
            try:
                mem = getattr(self.n.brain, "memory", None)
                if mem is not None:
                    mems_n = len(mem.inspect_memories(include_legacy=True))
            except Exception:
                pass
            mode_str = autonomous_agent.get_mode().value.title()
            self.session_meta_label.setText(f"Mode: {mode_str}  ·  Skills: {skills_n}  ·  Memories: {mems_n}")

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

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#110E21"))
        if not self.sky.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            w, h = self.width(), self.height()
            scale = max(w / self.sky.width(), h / self.sky.height())
            sw, sh = w / scale, h / scale
            source = QRectF((self.sky.width() - sw) * 0.5, (self.sky.height() - sh) * 0.18, sw, sh)
            p.drawPixmap(QRectF(self.rect()), self.sky, source)
        shade = QLinearGradient(0, 0, 0, self.height())
        for y, alpha in [(0, 212), (0.20, 62), (0.42, 26), (0.62, 85), (0.82, 205), (1, 250)]:
            shade.setColorAt(y, QColor(12, 10, 27, alpha))
        p.fillRect(self.rect(), shade)
        p.end()

    def set_task_active(self, active, cancellable=False):
        self.stop_task.setEnabled(active and cancellable)
        self.pause_task.setEnabled(active and cancellable)
        if not active:
            self.pause_task.setText("Pause task")
            # Passively reflect any updated headers recorded during the completed turn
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
            colors = {"observe": "#FFD07A", "assist": "#37DDE5", "agent": "#7EE7C3"}
            self.agent_mode_btn.setText(labels.get(current, "Agent  ▾"))
            self.agent_mode_btn.setIcon(
                line_icon("M12 3l7 4v5c0 5-3.5 7.5-7 9-3.5-1.5-7-4-7-9V7l7-4Z", colors.get(current, "#7EE7C3"))
            )
        self.refresh_sidebar_context()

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
        self.mic.setText("Mic on" if active else "Mic off")
        self.mic.setToolTip("Mute microphone" if active else "Enable microphone")
        self.mic.setIcon(
            line_icon(
                "M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4",
                "#71ECCA" if active else "#E2D8EE",
            )
        )
        self.mic.setStyleSheet("color:#71ECCA;" if active else "")
        self.hint.setText(
            "Say “Hey Gwen” or type a message." if active else "Type a message or turn on the mic to talk."
        )
        self.mic_status = text
        provider = os.getenv("GWEN_PROVIDER", "local")
        cloud = provider in ai_settings.PROVIDERS
        mode_prefix = "Online" if cloud else {"ollama": "Ollama", "remote": "Remote"}.get(provider, "Offline")
        models = ai_settings.PROVIDERS[provider][0] if cloud else "Qwen"
        self.mode.setIcon(line_icon("M12 9a3 3 0 1 1-.01 0", "#7EE7C3" if cloud else "#C7B5EF"))
        self.mode.setText(f"{mode_prefix} · {models}  ▾")
        import safety_guard
        badge = safety_guard.vision_activity_badge()
        status_text = models if text in ("Mic off", "Mic on") else models + "   ·   " + text
        if badge:
            status_text += "   ·   " + badge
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
                    "QInputDialog {background:#FFF9FC;} QLabel,QLineEdit,QPushButton {color:#20142E;} "
                    "QLineEdit,QPushButton {background:white;border:1.3px solid #20142E;border-radius:10px;padding:8px;}"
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
        # The notch owns the assistant's lifetime. Closing chat only hides chat.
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
            self.input.setPlaceholderText("Ask GWEN anything, or try 'web agent: ...'")
            self._render_usage_cards(model_usage.get_snapshots())
            return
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
        self.input.setPlaceholderText("Thinking…" if user else "Ask GWEN anything, or try 'web agent: ...'")
        if self.feed.count() > 104:
            self.feed.takeAt(3).widget().deleteLater()
        if not user:
            self._render_usage_cards(model_usage.get_snapshots())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        avail = self.center_host.width() if hasattr(self, "center_host") else (self.width() - 36)
        self.center.setFixedWidth(min(828, max(360, avail - 16)))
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
        if text and not self.n.thinking:
            if not command:
                self.input.record(text)
                self.input.clear()
            self.n.run_command(text, False, chat_only=True)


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
