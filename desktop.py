"""GWEN desktop chat window and Spider-Verse built-in fallback calculator."""
from decimal import Decimal, DecimalException
import os
import re

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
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
    ThinkingBubble,
    _sv_alpha,
    button,
    draw_radial_web,
    lift,
    line_icon,
    send_chat_arrow_icon,
)

ASSETS = ROOT / "assets"


class Chat(QWidget):
    """Skyline desktop chat window with model selector, setup dialogs, and Spider-Verse bubbles."""

    def __init__(self, n):
        super().__init__()
        self.n = n
        self.setWindowTitle("GWEN")
        self.setMinimumSize(720, 510)
        self.resize(960, 660)
        self.setStyleSheet(CHAT_STYLE)
        self.sky = self._load_skyline()
        self.gwen_icon = QIcon(str(ASSETS / "gwen.ico"))
        self._thinking_row = None
        self._thinking_bubble = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())

        center = QWidget()
        center.setMaximumWidth(828)
        center.setMinimumWidth(660)
        outer.addWidget(center, 1, Qt.AlignHCenter)
        layout = QVBoxLayout(center)
        layout.setContentsMargins(24, 10, 24, 20)
        layout.setSpacing(10)

        self._build_feed(layout)
        self._build_resume_banner(layout)
        self._build_composer(layout)

        self.status = QLabel()
        self.status.setStyleSheet("color:#D7CCDF; font:500 12px 'Segoe UI';")
        layout.addWidget(self.status, 0, Qt.AlignCenter)
        self.partial = None
        self.set_mic(n.mic.text())
        self.center = center
        self.refresh_resume_banner()

    def _load_skyline(self):
        sky = QPixmap(str(ROOT / ".runtime" / "skyline.webp"))
        if sky.height() > sky.width():
            sky = sky.transformed(QTransform().rotate(-90))
        if sky.isNull():
            sky = QPixmap(str(ASSETS / "city.png"))
        return sky

    def _build_header(self):
        header = QFrame(objectName="bar")
        header.setFixedHeight(70)
        nav = QHBoxLayout(header)
        nav.setContentsMargins(24, 0, 22, 0)
        nav.setSpacing(10)

        mark = QLabel()
        mark.setPixmap(self.gwen_icon.pixmap(34, 34))
        nav.addWidget(mark)

        logo = QLabel("G W E N")
        logo.setStyleSheet("font: 800 16px 'Segoe UI'; letter-spacing: 2px;")
        nav.addWidget(logo)
        nav.addStretch()

        self.mode = button("Offline", self.choose_mode)
        self.mode.setAccessibleName("AI mode and models")
        nav.addWidget(self.mode)

        self.mic = button("Mic off", self.n.toggle)
        self.new = button("New chat", self.reset, "new")
        self.new.setIcon(line_icon("M12 5v14M5 12h14", "#24162D"))
        self.new.setShortcut("Ctrl+N")
        self.new.setToolTip("New chat (Ctrl+N)")
        nav.addWidget(self.new)

        more = QPushButton(objectName="more")
        more.setIcon(line_icon("M5 12h.2M12 12h.2M19 12h.2"))
        more.setAccessibleName("More options")
        more.setCursor(Qt.PointingHandCursor)
        menu = QMenu(more)
        self.notch_button = menu.addAction("Close notch", self.toggle_notch)
        self.pause_task = menu.addAction("Pause task", self.n.toggle_pause)
        self.pause_task.setEnabled(False)
        self.stop_task = menu.addAction("Stop desktop task", self.n.stop_desktop_task)
        self.stop_task.setEnabled(False)
        mode_menu = menu.addMenu("Execution mode")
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
        self.sync_agent_mode()
        menu.addAction("Hide chat", self.hide)
        menu.addAction("AI mode and models", self.choose_mode)
        self.vision_action = menu.addAction("Screen vision (opt-in)")
        self.vision_action.setCheckable(True)
        import vision
        self.vision_action.setChecked(vision.is_enabled())
        self.vision_action.triggered.connect(self.toggle_vision)
        self.confirm_everyday_action = menu.addAction("Confirm everyday actions")
        self.confirm_everyday_action.setCheckable(True)
        import safety_guard
        self.confirm_everyday_action.setChecked(safety_guard.confirm_everyday_enabled())
        self.confirm_everyday_action.triggered.connect(self.toggle_confirm_everyday)
        menu.addAction("Revoke vision & stop", lambda: self.n.emergency_stop_and_revoke("menu_revoke"))
        menu.addAction("Check permissions", lambda: self.submit("check permissions"))
        menu.addAction("Connect Spotify", self.spotify_setup)
        menu.addAction("Disconnect Spotify", lambda: self.submit("disconnect spotify"))
        menu.addAction("Chrome setup", self.chrome_setup)
        menu.addAction("Saved memories", lambda: self.submit("list memories"))
        menu.addAction("Saved skills", lambda: self.submit("list my skills"))
        menu.addAction("Routines", lambda: self.submit("list routines"))
        menu.addAction("Show commands", lambda: self.submit("Help"))
        menu.addSeparator()
        menu.addAction("Quit GWEN", self.n.close)
        more.clicked.connect(
            lambda: menu.popup(
                more.mapToGlobal(more.rect().bottomRight()) - QPoint(menu.sizeHint().width(), -6)
            )
        )
        nav.addWidget(more)
        return header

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
        welcome.setStyleSheet("font:700 34px 'Segoe UI';color:white;")
        lift(welcome, 16, 3, QColor(10, 6, 22, 185))
        hello.addWidget(welcome)

        self.hint = QLabel()
        self.hint.setStyleSheet("color:#F1EAF8; font:14.5px 'Segoe UI';")
        lift(self.hint, 10, 2, QColor(10, 6, 22, 160))
        hello.addWidget(self.hint)
        hello.addSpacing(10)

        suggestions = QHBoxLayout()
        suggestions.setSpacing(8)
        self.notch_control = button("Close notch", self.toggle_notch)
        self.notch_control.setIcon(line_icon("M7 8h10a4 4 0 0 1 0 8H7a4 4 0 0 1 0-8Z"))
        memories = button("Memories", lambda: self.submit("list memories"))
        memories.setIcon(line_icon("M6 4h12v16l-6-4-6 4Z"))
        routines_btn = button("Routines", lambda: self.submit("list routines"))
        routines_btn.setIcon(line_icon("M4 7h16M4 12h10M4 17h13"))
        cmd_btn = button("Commands", lambda: self.submit("Help"))
        cmd_btn.setIcon(line_icon("M4 6l6 6-6 6M12 18h8"))
        suggestions.addWidget(self.notch_control)
        suggestions.addWidget(memories)
        suggestions.addWidget(routines_btn)
        suggestions.addWidget(cmd_btn)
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
            "QFrame#resumeBanner { background: rgba(24, 20, 46, 220); "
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

    def _build_composer(self, layout):
        composer = QFrame(objectName="composer")
        composer.setFixedHeight(62)
        lift(composer, 20, 6, QColor(0, 0, 0, 110))
        row = QHBoxLayout(composer)
        row.setContentsMargins(22, 0, 9, 0)
        row.setSpacing(8)

        self.input = HistoryLineEdit()
        self.input.setPlaceholderText("Message Gwen…")
        palette = self.input.palette()
        palette.setColor(QPalette.PlaceholderText, QColor("#BDB6CD"))
        self.input.setPalette(palette)
        self.input.setMaxLength(450)
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input, 1)

        self.stop_btn = button("Stop", self.n.stop_desktop_task, "stopbtn")
        self.stop_btn.setIcon(line_icon("M7 7h10v10H7Z", "#FF94A4"))
        self.stop_btn.setToolTip("Stop current desktop task")
        self.stop_btn.hide()
        row.addWidget(self.stop_btn)

        row.addWidget(self.mic)

        self.send = button("", lambda: self.submit(), "go")
        self.send.setIcon(send_chat_arrow_icon())
        self.send.setIconSize(QSize(18, 18))
        self.send.setAccessibleName("Send message")
        self.send.setFixedSize(42, 42)
        row.addWidget(self.send)
        layout.addWidget(composer)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#151328"))
        if not self.sky.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            w, h = self.width(), self.height()
            scale = max(w / self.sky.width(), h / self.sky.height())
            sw, sh = w / scale, h / scale
            source = QRectF((self.sky.width() - sw) * 0.5, (self.sky.height() - sh) * 0.18, sw, sh)
            p.drawPixmap(QRectF(self.rect()), self.sky, source)
        shade = QLinearGradient(0, 0, 0, self.height())
        for y, alpha in [(0, 210), (0.19, 48), (0.39, 12), (0.56, 65), (0.76, 200), (1, 251)]:
            shade.setColorAt(y, QColor(12, 10, 27, alpha))
        p.fillRect(self.rect(), shade)
        p.end()

    def set_task_active(self, active, cancellable=False):
        self.stop_task.setEnabled(active and cancellable)
        self.pause_task.setEnabled(active and cancellable)
        if not active:
            self.pause_task.setText("Pause task")
        self.stop_btn.setVisible(active and cancellable)

    def set_paused(self, paused):
        self.pause_task.setText("Resume task" if paused else "Pause task")

    def sync_agent_mode(self):
        import autonomous_agent
        current = autonomous_agent.get_mode().value
        for key, act in self._mode_actions.items():
            act.setChecked(key == current)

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
        label = "Online" if cloud else {"ollama": "Ollama", "remote": "Remote"}.get(provider, "Offline")
        self.mode.setIcon(line_icon("M12 9a3 3 0 1 1-.01 0", "#7EE7C3" if cloud else "#C7B5EF"))
        self.mode.setText(label + "  ▾")
        models = ai_settings.PROVIDERS[provider][0] if cloud else "Qwen 0.5B"
        import safety_guard
        badge = safety_guard.vision_activity_badge()
        status_text = models if text in ("Mic off", "Mic on") else models + "   ·   " + text
        if badge:
            status_text += "   ·   " + badge
        self.status.setText(status_text)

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
                QMessageBox.information(self, label, "Vision key saved. Use Screen vision (opt-in) in online mode.")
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
        menu.exec(self.mode.mapToGlobal(self.mode.rect().bottomLeft()))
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

    def reset(self):
        if self.n.thinking:
            return
        self.clear_thinking()
        while self.feed.count() > 3:
            self.feed.takeAt(3).widget().deleteLater()
        self.n.brain.reset_session()
        self.input.clear()
        self.n.hide_panel()
        self.intro.show()
        self.hint.show()
        self.refresh_resume_banner()

    def add(self, text, user=False):
        if not user:
            self.clear_thinking()
        if self.partial is not None and not user:
            self.partial.setText(text)
            self.partial = None
            self.fit_bubbles()
            self.send.setEnabled(True)
            self.new.setEnabled(True)
            self.input.setPlaceholderText("Message Gwen…")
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
