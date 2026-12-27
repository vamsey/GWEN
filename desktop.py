"""GWEN desktop chat window and built-in fallback calculator."""
from decimal import Decimal, DecimalException
import os
import re

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPalette, QPixmap, QTransform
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
    ComicAvatarSmall,
    ComicBubble,
    button,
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
        self._build_composer(layout)

        self.status = QLabel()
        self.status.setStyleSheet("color:#D7CCDF; font:500 12px 'Segoe UI';")
        layout.addWidget(self.status, 0, Qt.AlignCenter)
        self.partial = None
        self.set_mic(n.mic.text())
        self.center = center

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
        logo.setStyleSheet("font: 800 16px 'Segoe UI';")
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
        self.stop_task = menu.addAction("Stop desktop task", self.n.desktop_stop.set)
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
        welcome.setStyleSheet("font:600 32px 'Segoe UI';color:white;")
        hello.addWidget(welcome)

        self.hint = QLabel()
        self.hint.setStyleSheet("color:#EBE4F2; font:14px 'Segoe UI';")
        hello.addWidget(self.hint)
        hello.addSpacing(8)

        suggestions = QHBoxLayout()
        suggestions.setSpacing(8)
        self.notch_control = button("Close notch", self.toggle_notch)
        self.notch_control.setIcon(line_icon("M7 8h10a4 4 0 0 1 0 8H7a4 4 0 0 1 0-8Z"))
        memories = button("Memories", lambda: self.submit("list memories"))
        memories.setIcon(line_icon("M6 4h12v16l-6-4-6 4Z"))
        cmd_btn = button("Commands", lambda: self.submit("Help"))
        cmd_btn.setIcon(line_icon("M4 6l6 6-6 6M12 18h8"))
        suggestions.addWidget(self.notch_control)
        suggestions.addWidget(memories)
        suggestions.addWidget(cmd_btn)
        hello.addLayout(suggestions)

        self.feed.addWidget(self.intro, 0, Qt.AlignLeft)
        self.feed.addStretch(0)
        self.scroll.setWidget(content)
        content.setAutoFillBackground(False)
        layout.addWidget(self.scroll, 1)

        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _, m: bar.setValue(m))

    def _build_composer(self, layout):
        composer = QFrame(objectName="composer")
        composer.setFixedHeight(62)
        lift(composer, 18, 5, QColor(0, 0, 0, 95))
        row = QHBoxLayout(composer)
        row.setContentsMargins(22, 0, 9, 0)

        self.input = QLineEdit()
        self.input.setPlaceholderText("Message Gwen…")
        palette = self.input.palette()
        palette.setColor(QPalette.PlaceholderText, QColor("#BDB6CD"))
        self.input.setPalette(palette)
        self.input.setMaxLength(450)
        self.input.returnPressed.connect(self.submit)
        row.addWidget(self.input, 1)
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
        self.status.setText(models if text in ("Mic off", "Mic on") else models + "   ·   " + text)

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
            self.n.brain.targets.clear()
            self.n.brain.history.clear()
            self.set_mic(self.mic_status)
        except ValueError as exc:
            QMessageBox.warning(self, "GWEN", str(exc))
        except Exception:
            QMessageBox.warning(self, "GWEN", "Could not access the saved settings. Try replacing the key.")

    def forget_key(self, provider="groq"):
        if self.n.thinking:
            return
        active = os.getenv("GWEN_PROVIDER") == provider
        prompt = "Remove the saved " + ai_settings.PROVIDERS[provider][0] + " key"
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
                self.n.brain.targets.clear()
                self.n.brain.history.clear()
                self.set_mic(self.mic_status)
            ai_settings.key_path(provider).unlink(missing_ok=True)
        except Exception:
            QMessageBox.warning(self, "GWEN", "Could not remove the saved key.")

    def stream(self, fragment):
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
        while self.feed.count() > 3:
            self.feed.takeAt(3).widget().deleteLater()
        self.n.brain.targets.clear()
        self.n.brain.history.clear()
        self.input.clear()
        self.n.hide_panel()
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
            label.setFixedWidth(min(max_label_w, max(110, natural)))
            bubble = item_widget.findChild(ComicBubble)
            if bubble:
                bubble.updateGeometry()
                bubble.update()

    def submit(self, command=None):
        text = command or self.input.text().strip()
        if text and not self.n.thinking:
            if not command:
                self.input.clear()
            self.n.run_command(text, False, chat_only=True)


class Calculator(QWidget):
    """Built-in decimal calculator fallback when Windows Calculator is unavailable."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("GWEN Calculator")
        self.setStyleSheet(STYLE + " Calculator{background:#100e20;}")
        grid = QGridLayout(self)
        self.out = QLineEdit("0")
        self.out.setReadOnly(True)
        self.out.setAlignment(Qt.AlignRight)
        self.out.setStyleSheet("font-size:25px;")
        grid.addWidget(self.out, 0, 0, 1, 4)
        for i, k in enumerate("C±%÷789×456−123+0.⌫="):
            b = button(k, lambda _, x=k: self.key(x), "go" if k == "=" else "")
            grid.addWidget(b, 1 + i // 4, i % 4)
        self.key("C")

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
                    x = {
                        "+": Decimal.__add__,
                        "−": Decimal.__sub__,
                        "×": Decimal.__mul__,
                        "÷": Decimal.__truediv__,
                    }[self.op](self.acc, x)
                self.acc = x
                self.op = None if k == "=" else k
                self.fresh = True
            self.out.setText(str(x))
        except DecimalException:
            self.out.setText("Error")
