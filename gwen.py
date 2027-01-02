"""GWEN desktop shell: Qt event loop, floating notch controller, tray, and voice/UI wiring."""
import ctypes
import logging
import os
import re
import sys
import threading
import time

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

from PySide6.QtCore import QEasingCurve, QLockFile, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QKeySequence, QPainter, QPainterPath, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QWidget,
)

from brain import Brain
from chat_widgets import HistoryLineEdit, ReviewDialog
import command_router
from core import ROOT, FollowUp, listen, speak, stop_speaking
from desktop import ASSETS, Calculator, Chat
from notch_visuals import (
    CLOSED_H,
    CLOSED_W,
    EXPANDED_W,
    GWEN_INK,
    GWEN_PINK,
    NOTCH_STYLE,
    PAD_B,
    PAD_X,
    GlassPanel,
    MicLight,
    circular_avatar_icon,
    crest_pixmap,
    draw_spider_crest,
    hide_notch_icon,
    mic_icon,
    send_arrow_icon,
)
import pearl_notch as pearl


class Notch(QWidget):
    """Floating top-center GWEN overlay owning tray lifecycle, voice input, and dispatch."""

    status = Signal(str)
    ui_state_changed = Signal(str)
    review_requested = Signal(object, object)
    timer_notice = Signal(str)
    task_progress = Signal(int, str)
    fragment = Signal(int, str)
    heard = Signal(object)
    answered = Signal(int, str, str, bool)

    def __init__(self, audio=True):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("GWEN 0.3.1")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(NOTCH_STYLE)
        self.classic_style = self.styleSheet()
        self.classic_flag = ROOT / ".runtime/notch-classic"
        self.pearl = not self.classic_flag.exists()

        self.body = GlassPanel(self)
        self._build_controls()
        self._build_state()
        self._build_tray(audio)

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

        self.mute_file = ROOT / ".runtime/muted"
        if audio and not self.mute_file.exists():
            self.toggle()
        else:
            self.update_mic("Mic off")

    def _build_controls(self):
        self.wave = QPushButton(self.body)
        self.wave.setIcon(circular_avatar_icon(ASSETS / "gwen.ico", 64))
        self.wave.setIconSize(QSize(26, 26))
        self.wave.setToolTip("Open GWEN chat")
        self.wave.clicked.connect(lambda: self.chat.reveal())
        self.wave.setCursor(Qt.PointingHandCursor)
        self.wave.setStyleSheet(
            "QPushButton {background:transparent; border:0; padding:0; border-radius:13px;}"
            "QPushButton:hover {background:rgba(255,40,127,20);}"
        )

        self.logo = QPushButton("GWEN", self.body, objectName="logo")
        self.logo.clicked.connect(lambda: self.chat.reveal())
        self.logo.setCursor(Qt.PointingHandCursor)

        self.mini_crest = QLabel(self.body)
        self._crest_pix = crest_pixmap(28, light=False)
        self.mini_crest.setPixmap(self._crest_pix)
        self.mini_crest.setScaledContents(True)
        self.mini_crest.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.dot = MicLight(self.body)
        self.dot.setGeometry(148, 9, 20, 20)

        self.mic = QPushButton(self.body, objectName="iconbtn")
        self.mic.setIconSize(QSize(16, 16))
        self.mic.clicked.connect(self.toggle)
        self.mic_status = "Starting mic"
        self.speaker = QPushButton(self.body, objectName="iconbtn")
        self.speaker.setIconSize(QSize(17, 17))
        self.speaker.setCheckable(True)
        self.speaker.setCursor(Qt.PointingHandCursor)
        self.speaker.clicked.connect(self.toggle_speaker)
        self.silent_file = ROOT / ".runtime" / "mute-replies"
        self.silent = threading.Event()
        if self.silent_file.exists():
            self.silent.set()
        self.sync_speaker()

        self.closeButton = QPushButton(self.body, objectName="hidebtn")
        self.closeButton.setIcon(hide_notch_icon())
        self.closeButton.setIconSize(QSize(15, 15))
        self.closeButton.setToolTip("Hide notch (keeps GWEN running)")
        self.closeButton.setAccessibleName("Hide notch")
        self.closeButton.clicked.connect(self.turn_off_notch)

        self.entry = HistoryLineEdit(self.body, objectName="entry")
        self.entry.setPlaceholderText("Ask Gwen anything…")
        pal = self.entry.palette()
        pal.setColor(pal.ColorRole.PlaceholderText, QColor("#9C82A3"))
        self.entry.setPalette(pal)
        self.entry.setMaxLength(450)
        self.entry.returnPressed.connect(self.submit)

        self.send = QPushButton(self.body, objectName="send")
        self.send.setIcon(send_arrow_icon())
        self.send.setIconSize(QSize(16, 16))
        self.send.setAccessibleName("Send")
        self.send.clicked.connect(self.submit)

        self.reply = QLabel("Try “open settings” or “what time is it?”", self.body, objectName="reply")
        self.reply.setWordWrap(True)
        self.reply.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.reply.setTextFormat(Qt.PlainText)
        self.reply.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.transcript = QLabel("", self.body)
        self.transcript.setStyleSheet("color:#D81E6E; font:600 11.5px 'Segoe UI'; background:transparent;")
        self.transcript.setTextFormat(Qt.PlainText)

        for btn in (self.mic, self.send, self.closeButton):
            btn.setCursor(Qt.PointingHandCursor)

    def _build_state(self):
        import safety_guard
        self.desktop_stop = threading.Event()
        self.agent_pause = threading.Event()
        self._run_tracker = safety_guard.RunTracker()
        self._active_run_id = 0
        self._active_turn_id = None
        self.brain = Brain()
        self.suggestion = None
        self.thinking = False
        self.worker = None
        self.voice_panel = None
        self.research_panel = None
        self.follow_up = FollowUp()
        self.follow_up_file = ROOT / ".runtime/no-follow-ups"
        self.follow_up_enabled = not self.follow_up_file.exists()
        self._hands_free_token = None
        self.closing = False
        self.busy = threading.Event()
        self.hold = 0
        self.ignore_hover = False
        self.chat_only = False

        self.review_requested.connect(self.review)
        self.task_progress.connect(self._progress_if_current)
        self.answered.connect(self._finish_if_current)
        self.status.connect(self.update_mic)
        self.ui_state_changed.connect(self.body.set_state)
        self.heard.connect(self.voice)
        self.fragment.connect(self._stream_if_current)
        self.timer_notice.connect(lambda text: self.tray.showMessage("GWEN", text))

        self.chat = Chat(self)
        self._revoke_shortcut = QShortcut(QKeySequence("Ctrl+Shift+X"), self)
        self._revoke_shortcut.activated.connect(lambda: self.emergency_stop_and_revoke("hotkey"))
        self._safety_registered = safety_guard.register_session_and_hotkey(int(self.winId()))

    def _reset_after_cancel(self, message):
        if self.thinking:
            self.finish(message, "", False)
        elif self.body.ui_state == "thinking":
            self.body.set_state("idle")

    def emergency_stop_and_revoke(self, reason="user_revoke"):
        self.stop_extras()
        self.follow_up.cancel()
        self.chat.cancel_dictation()
        import safety_guard
        self._run_tracker.cancel()
        if self._active_turn_id:
            self.brain.memory.cancel_turn(self._active_turn_id, reason=f"Stopped ({reason}).")
            self._active_turn_id = None
        safety_guard.revoke_all_capture(
            stop_event=self.desktop_stop,
            pause_event=self.agent_pause,
            cache=getattr(self.brain.targets, "observations", None),
            reason=reason,
        )
        if hasattr(self, "chat"):
            self.chat.sync_vision_state()
        self._reset_after_cancel(f"Stopped and revoked screen vision ({reason}).")
        if hasattr(self, "tray"):
            self.tray.showMessage("GWEN", f"Stopped and revoked screen vision ({reason}).")

    def nativeEvent(self, eventType, message):
        try:
            if eventType == b"windows_generic_MSG" and message:
                from ctypes import wintypes
                import safety_guard
                msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
                if msg.message == safety_guard.WM_HOTKEY and msg.wParam == safety_guard.EMERGENCY_HOTKEY_ID:
                    self.emergency_stop_and_revoke("global_hotkey")
                    return True, 0
                reason = safety_guard.should_expire_on_win_message(int(msg.message), int(msg.wParam))
                if reason:
                    self.emergency_stop_and_revoke(reason)
        except Exception:
            pass
        return super().nativeEvent(eventType, message)

    def toggle_pause(self):
        if not self.thinking:
            return
        if self.agent_pause.is_set():
            self.agent_pause.clear()
            self.chat.set_paused(False)
            self.show_progress("Resuming task...")
        else:
            self.agent_pause.set()
            self.chat.set_paused(True)
            self.show_progress("Paused. Choose Resume in menu to continue.")

    def stop_desktop_task(self):
        self.follow_up.cancel()
        self.chat.cancel_dictation()
        stop_speaking()
        self._run_tracker.cancel()
        if self._active_turn_id:
            self.brain.memory.cancel_turn(self._active_turn_id, reason="Stopped.")
            self._active_turn_id = None
        self.desktop_stop.set()
        self.agent_pause.clear()
        try:
            import desktop_control
            desktop_control.release_held_inputs()
        except Exception:
            pass
        self._reset_after_cancel("Stopped.")

    def _build_tray(self, show_tray):
        self.tray = QSystemTrayIcon(QIcon(str(ASSETS / "gwen.ico")), self)
        self.menu = QMenu(self)
        self.menu.addAction("Open chat", self.chat.reveal)
        self.menu.addAction("Stop desktop task", self.stop_desktop_task)
        self.menu.addAction("Revoke vision & stop (Ctrl+Alt+F12)", lambda: self.emergency_stop_and_revoke("tray_revoke"))
        self.menu.addAction("Show notch", self.restore_notch)
        self.tray_mic = self.menu.addAction("Microphone", self.toggle)
        self.menu.addAction("Voice studio…", self.open_voice_studio)
        self.menu.addAction("Background research…", self.open_research)
        self.theme = self.menu.addAction("Use Pearl notch V2")
        self.theme.setCheckable(True)
        self.theme.setChecked(self.pearl)
        self.theme.triggered.connect(self.change_theme)
        self.menu.addSeparator()
        self.menu.addAction("Quit GWEN", self.close)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_clicked)
        if show_tray:
            self.tray.show()

    def paintEvent(self, event):
        if self.pearl:
            return pearl.shadow(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        br = self.body.geometry()
        t = max(0.0, min(1.0, self.progress))
        radius = 19.0 + 5.0 * t
        active = self.body.ui_state in ("listening", "thinking", "speaking")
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
            curve.setOvershoot(1.08 if self.pearl else 0.85)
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

        y = 6 + round(4 * ct)
        self.wave.setGeometry(13, y, 26, 26)
        self.wave.setIconSize(QSize(24 + round(3 * ct), 24 + round(3 * ct)))
        self.logo.setGeometry(43, y, 60, 26)
        self.mini_crest.setGeometry(pw - 44, y + 6, 14, 14)
        self.mini_crest.setVisible(not self.expanded)
        self.dot.setGeometry(pw - 26, y + 3, 20, 20)
        self.dot.setVisible(not self.expanded)

        self.mic.setGeometry(EXPANDED_W - 104, y, 26, 26)
        self.speaker.setGeometry(EXPANDED_W - 72, y, 26, 26)
        self.closeButton.setGeometry(EXPANDED_W - 40, y, 26, 26)

        self.entry.setGeometry(14, 48, EXPANDED_W - 28, 44)
        self.send.setGeometry(EXPANDED_W - 52, 54, 32, 32)

        self.transcript.setGeometry(20, 99 + wave_pad, EXPANDED_W - 40, 18)
        self.body.bubble_rect = QRectF(14, bubble_top, EXPANDED_W - 28, bubble_h)
        self.body.show_tail = bool(self.transcript.text()) or self.reply.text() != ""
        self.reply.setGeometry(30, bubble_top + 9, inner_w, reply_h)

        for widget in (self.mic, self.speaker, self.closeButton, self.entry, self.send, self.reply, self.transcript):
            widget.setVisible(self.expanded)
        self.body.update()
        self.update()

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.chat.reveal()

    def turn_off_notch(self):
        self.timer.stop()
        self.motion.stop()
        self.body.anim.stop()
        self.expanded = False
        self.shape(0.0)
        self.hide()
        self.chat.set_notch_visible(False)

    def restore_notch(self):
        self.show()
        self.raise_()
        self.body.wake_anim()
        self.timer.start()
        self.chat.set_notch_visible(True)

    def hide_panel(self):
        if self.chat.input.text() == self.suggestion:
            self.chat.input.clear()
        if self.entry.text() == self.suggestion:
            self.entry.clear()
        self.suggestion = None
        self.ignore_hover = True
        self.entry.clearFocus()
        self.display(False)

    def check(self):
        pill_rect = self.body.geometry().translated(self.pos())
        if pill_rect.contains(QCursor.pos()):
            if not self.expanded and not self.ignore_hover:
                self.display(True)
            self.hold = max(self.hold, time.monotonic() + 0.45)
        else:
            self.ignore_hover = False
            if (
                self.expanded
                and not self.thinking
                and time.monotonic() > self.hold
                and not (self.entry.hasFocus() and self.isActiveWindow())
            ):
                self.display(False)

    def sync_speaker(self):
        from chat_widgets import line_icon
        enabled = not self.silent.is_set()
        self.speaker.setChecked(enabled)
        cone = "M2 9H6L11 5V19L6 15H2Z "
        mark = "M15 9Q18 12 15 15M18 5Q25 12 18 19" if enabled else "M15 9L21 15M21 9L15 15"
        self.speaker.setIcon(line_icon(cone + mark, "#F21E79" if enabled else "#544F66"))
        tip = "Mute GWEN's replies" if enabled else "Enable spoken replies"
        self.speaker.setToolTip(tip)
        self.speaker.setAccessibleName(tip)

    def toggle_speaker(self, enabled):
        if enabled:
            self.silent.clear()
        else:
            self.silent.set()
            stop_speaking()
        self.sync_speaker()
        try:
            if enabled:
                self.silent_file.unlink(missing_ok=True)
            else:
                self.silent_file.parent.mkdir(exist_ok=True)
                self.silent_file.touch()
        except OSError:
            self.tray.showMessage("GWEN", "Speaker setting changed for this session only.")

    def update_mic(self, text):
        logging.info("Voice status %s", text)
        active = text.startswith(("Listening", "Transcribing"))
        label = "Mic off" if text.startswith("Mic off") else text
        if "unavailable" in label:
            label = "Mic unavailable"
        if label == "Listening for Gwen":
            label = "Mic on"
        elif label == "Listening for follow-up":
            label = "Follow-up · 8s"
            self.hold = time.monotonic() + 8
        elif label == "Listening...":
            label = "Listening…"
        elif label.startswith("Transcribing"):
            label = "Transcribing…"
        self.mic_status = text
        if hasattr(self, "progress"):
            self.shape(self.progress)
        self.chat.set_mic(text)

        tip = "Mute microphone" if active else "Enable microphone"
        self.dot.active = active
        self.body.mic_active = active
        if active:
            self.body.wake_anim()
        self.dot.update()
        self.dot.setToolTip(text)
        self.tray.setToolTip("GWEN - " + label)
        self.tray_mic.setText(tip)
        self.mic.setIcon(mic_icon(active, light=False))
        self.mic.setAccessibleName(tip)
        self.mic.setStyleSheet(
            (
                "QPushButton{background:#FFF0F6;border:1px solid #F21E79;border-radius:14px;padding:0;}"
                "QPushButton:hover{background:#FFE2EE;border-color:#D8156B;}"
                if self.pearl
                else "QPushButton{background:#FFE3F0;border:1px solid #FF8CBD;border-radius:13px;padding:0;}"
                     "QPushButton:hover{background:#FFD1E6;border-color:#FF287F;}"
            )
            if active
            else ""
        )
        self.mic.setToolTip(label + " - " + tip)
        if text.startswith("Transcribing"):
            self.body.set_state("thinking")
        elif text in ("Listening...", "Listening for follow-up"):
            self.body.set_state("listening")
        elif text == "Listening for Gwen" and not self.thinking and self.body.ui_state in ("listening", "thinking"):
            self.body.set_state("idle")
        elif not active and self.body.ui_state == "listening":
            self.body.set_state("idle")

    def set_follow_up(self, enabled):
        self.follow_up.cancel()
        self.follow_up_enabled = enabled
        if enabled:
            self.follow_up_file.unlink(missing_ok=True)
        else:
            self.follow_up_file.parent.mkdir(exist_ok=True)
            self.follow_up_file.touch()

    def stop_extras(self):
        if self.voice_panel:
            self.voice_panel.restore_mic = False
            self.voice_panel.reject()
        if self.research_panel:
            self.research_panel.pause()

    def open_research(self):
        from source_worker import ResearchPanel
        if self.research_panel is None:
            self.research_panel = ResearchPanel(self)
        self.research_panel.show()
        self.research_panel.raise_()
        self.research_panel.activateWindow()

    def open_voice_studio(self):
        if self.voice_panel or self.chat.recording or self.busy.is_set() or self.thinking:
            self.tray.showMessage("GWEN", "Finish the current task or recording first.")
            return
        from voice_panel import VoicePanel
        restore = self.worker and self.worker.is_alive() and not self.stop.is_set()
        if self.worker and self.worker.is_alive():
            self.follow_up.cancel()
            self.stop.set()
            self.worker.join(.45)
            if self.worker.is_alive():
                self.tray.showMessage("GWEN", "Microphone is busy. Try again after transcription.")
                if restore:
                    QTimer.singleShot(250, self.retry_mic)
                return
        self.update_mic("Mic off")
        self.voice_panel = VoicePanel(self)
        try:
            self.voice_panel.exec()
        finally:
            restore = restore and self.voice_panel.restore_mic
            self.voice_panel.deleteLater()
            self.voice_panel = None
            if restore and not self.closing:
                self.toggle()

    def toggle(self):
        if self.voice_panel:
            return
        if self.closing or self.chat.recording:
            return
        self.follow_up.cancel()
        if self.worker and self.worker.is_alive():
            if self.stop.is_set():
                QTimer.singleShot(180, self.retry_mic)
                return
            self.stop.set()
            self.mute_file.touch()
            self.update_mic("Mic off")
            return
        self.mute_file.unlink(missing_ok=True)
        self.update_mic("Starting mic...")
        self.stop = threading.Event()
        stop = self.stop
        self.worker = threading.Thread(
            target=listen,
            args=(
                stop,
                self.busy,
                lambda text: None if stop.is_set() else self.status.emit(text),
                self.heard.emit,
                self.follow_up,
            ),
            daemon=True,
        )
        self.worker.start()

    def retry_mic(self):
        if self.stop.is_set():
            self.toggle()

    def submit(self):
        text = self.entry.text().strip()
        if text and not self.thinking:
            self.entry.record(text)
            self.entry.clear()
            self.run_command(text, False)

    def voice(self, text):
        if self.stop.is_set() or self.busy.is_set() or self.thinking:
            return
        in_chat = self.chat.isActiveWindow() and not self.chat.isMinimized()
        from gemini_turn import Reply
        if isinstance(text, Reply):
            self.follow_up.cancel()
            self._hands_free_token = self.follow_up.token if self.follow_up_enabled else None
            self.chat_only = in_chat or self.isHidden()
            self.chat.add(text.heard, True)
            if not self.chat_only:
                self.display(True)
                self.transcript.setText(text.heard)
            self.finish(text.text or "Voice reply", "", True, native_audio=text.pcm)
            return
        if text is None:
            retry = "I didn't catch that. Please repeat your command."
            if in_chat:
                self.chat.add(retry)
            else:
                self.display(True)
                self.body.set_state("listening")
                self.hold = time.monotonic() + 7
                self.transcript.setText("Listening again")
                self.reply.setText(retry)
                self.shape(self.progress)
            return
        if not text:
            if in_chat:
                return
            self.display(True)
            self.body.set_state("listening")
            self.hold = time.monotonic() + 7
            self.transcript.setText("Gwen")
            QTimer.singleShot(7100, self.timeout)
            self.reply.setText("Listening…")
            self.shape(self.progress)
        else:
            self.run_command(text, True, chat_only=in_chat or self.isHidden(), hands_free=True)

    def timeout(self):
        if self.transcript.text() == "Gwen" and time.monotonic() >= self.hold - 0.5:
            self.body.set_state("idle")
            self.reply.setText("Say Gwen to start again.")
            self.shape(self.progress)

    def _progress_if_current(self, token, text):
        if self._run_tracker.is_current(token):
            self.show_progress(text)

    def _stream_if_current(self, token, text):
        if self._run_tracker.is_current(token):
            self.stream_reply(text)

    def _finish_if_current(self, token, message, action, spoken):
        if self._run_tracker.is_current(token):
            self.finish(message, action, spoken)

    def stream_reply(self, fragment):
        self.chat.stream(fragment)
        if not self.chat_only:
            self.reply.setText(self.chat.partial.text())
            self.shape(self.progress)

    def show_progress(self, text):
        if self.thinking:
            match = re.match(r"^(\d+)/(\d+)\s+", text)
            self.body.step_progress = (int(match[1]), int(match[2])) if match else None
            self.body.set_state("thinking")
            self.chat.input.setPlaceholderText(text)
            self.chat.show_thinking(text)
            if not self.chat_only:
                self.reply.setText(text)
                self.shape(self.progress)

    def review(self, steps, result):
        if result.get("stop", self.desktop_stop) is not self.desktop_stop or self.desktop_stop.is_set():
            result["done"].set()
            return
        parent = self.chat if self.chat_only else self
        dialog = ReviewDialog(
            steps,
            icon=self.chat.gwen_icon,
            parent=parent,
            timeout_sec=60,
            stop_event=self.desktop_stop,
        )
        result["approved"] = dialog.exec() == QDialog.Accepted
        result["done"].set()
        dialog.deleteLater()

    def approve_plan(self, steps, stop=None):
        import safety_guard
        stop = stop or self.desktop_stop
        if stop is not self.desktop_stop or stop.is_set():
            return False
        if not safety_guard.requires_confirmation(steps):
            return True
        answer = {"stop": stop, "done": threading.Event(), "approved": False}
        self.review_requested.emit(steps, answer)
        while not answer["done"].wait(0.1):
            if stop is not self.desktop_stop or stop.is_set():
                return False
        return answer["approved"] and not stop.is_set()

    def run_command(self, text, spoken, *, chat_only=False, hands_free=False):
        if self.thinking:
            return
        self.follow_up.cancel()
        self._hands_free_token = self.follow_up.token if hands_free and self.follow_up_enabled else None
        stop_speaking()
        if self.chat.input.text() == self.suggestion:
            self.chat.input.clear()
        if self.entry.text() == self.suggestion:
            self.entry.clear()
        self.suggestion = None
        self.chat.add(text, True)
        # Only one command runs at a time. Keep its destination through async completion.
        self.chat_only = chat_only
        if chat_only:
            self.display(False)
        else:
            self.display(True)
            self.transcript.setText(
                self.transcript.fontMetrics().elidedText(
                    ("Heard: " if spoken else "You: ") + text, Qt.ElideRight, 385
                )
            )
            self.transcript.setToolTip(text)
            self.shape(self.progress)

        self.desktop_stop.set()
        stop = self.desktop_stop = threading.Event()
        pause = self.agent_pause = threading.Event()
        targets = self.brain.targets
        route = command_router.classify(text, targets)
        provider = os.getenv("GWEN_PROVIDER", "local")
        turn = self.brain.memory.begin_turn(
            text,
            route_kind=route.kind,
            provider=provider if route.kind in ("local_or_brain", "brain") else "direct",
            resolved_text=route.text,
        )
        self._active_turn_id = turn.turn_id

        if route.kind == "agent_mode":
            import autonomous_agent
            req = route.payload or {}
            if req.get("action") == "set":
                try:
                    mode = autonomous_agent.set_mode(req["mode"])
                    self.chat.sync_agent_mode()
                    msg = f"Execution mode set to {mode.value.upper()}."
                except (ValueError, OSError):
                    msg = "Could not change execution mode."
            else:
                mode = autonomous_agent.get_mode()
                msg = f"Execution mode is {mode.value.upper()}."
            self.brain.memory.complete_turn(turn.turn_id, msg, route_kind="agent_mode", provider="direct")
            self._active_turn_id = None
            self.finish(msg, "", spoken)
            return

        if route.kind == "calculator":
            self.thinking = True
            if not chat_only:
                self.reply.setText(route.status_text)
            try:
                os.startfile("calc.exe")
            except OSError:
                pass
            QTimer.singleShot(1250, lambda tid=turn.turn_id: not stop.is_set() and self.verify_calc(spoken, tid))
            return

        if route.kind == "clarify":
            self.brain.memory.complete_turn(turn.turn_id, route.payload, route_kind="clarify", provider="direct")
            self._active_turn_id = None
            self.finish(route.payload, "", spoken)
            return

        if route.kind == "memory_answer":
            self.brain.memory.complete_turn(
                turn.turn_id, route.payload, route_kind="memory_answer", provider="direct", local_only=True
            )
            self._active_turn_id = None
            self.finish(route.payload, "", spoken)
            return

        if route.kind == "local_or_brain":
            message = command_router.try_local(route.text)
            if message:
                self.brain.memory.complete_turn(turn.turn_id, message, route_kind="local", provider="direct")
                self._active_turn_id = None
                self.finish(message, "", spoken)
                return
            route = command_router.Route(
                kind="brain",
                text=route.text,
                status_text="Thinking...",
                cancellable=True,
                use_progress_signal=False,
            )

        self.thinking = True
        self.body.step_progress = None
        self.body.set_state("thinking")
        self.chat.set_task_active(True, route.cancellable)
        if route.kind == "brain":
            self.entry.setReadOnly(True)
            self.send.setEnabled(False)
            self.chat.show_thinking(route.status_text)
            if not chat_only:
                self.reply.setText(route.status_text)
                self.shape(self.progress)
        elif route.use_progress_signal:
            self.show_progress(route.status_text)
        else:
            if route.kind == "desktop":
                self.chat.input.setPlaceholderText(route.status_text)
            self.chat.show_thinking(route.status_text)
            if not chat_only:
                self.reply.setText(route.status_text)

        run_id = self._run_tracker.start()
        self._active_run_id = run_id
        turn_id = turn.turn_id

        def worker():
            try:
                reply, action = command_router.execute_async(
                    route, brain=self.brain, targets=targets, cancel=stop, pause=pause,
                    progress=lambda msg: self.task_progress.emit(run_id, msg),
                    approve=lambda steps: self.approve_plan(steps, stop),
                    notify=self.timer_notice.emit,
                    on_fragment=lambda frag: self.fragment.emit(run_id, frag),
                    memory=self.brain.memory,
                    turn_id=turn_id,
                )
            except Exception as exc:
                reply, action = f"Task interrupted ({type(exc).__name__}). Check the result before retrying.", ""
                self.brain.memory.cancel_turn(turn_id, reason=reply)
            if not stop.is_set():
                self.answered.emit(run_id, reply, action, spoken)

        threading.Thread(target=worker, daemon=True).start()

    def verify_calc(self, spoken, turn_id=None):
        u = ctypes.windll.user32
        h = u.FindWindowW(None, "Calculator")
        if h and u.IsWindowVisible(h):
            u.ShowWindow(h, 9)
            u.SetForegroundWindow(h)
            message = "Calculator is open."
            self.brain.targets.record("calculator")
        else:
            self.calc.showNormal()
            self.calc.raise_()
            self.calc.activateWindow()
            message = "GWEN Calculator is open." if self.calc.isVisible() else "Calculator couldn't open."
            if self.calc.isVisible():
                self.brain.targets.record("calculator")
        if turn_id:
            self.brain.memory.complete_turn(turn_id, message, route_kind="calculator", provider="direct", verified_outcomes=[message])
        self._active_turn_id = None
        self.finish(message, "", spoken)

    def finish(self, message, action, spoken, *, native_audio=None):
        self._run_tracker.cancel(self._active_run_id)
        self.thinking = False
        self.agent_pause.clear()
        self.body.step_progress = None
        self.chat.set_task_active(False)
        self.chat.set_paused(False)
        self.chat.refresh_resume_banner()
        self.entry.setReadOnly(False)
        self.send.setEnabled(True)
        if action:
            field = self.chat.input if self.chat_only else self.entry
            if not field.text():
                self.suggestion = action
                field.setText(action)
                field.selectAll()
            else:
                message = "Try typing " + action + "."
        self.chat.add(message)
        if spoken and self.silent.is_set():
            spoken = False
            token, self._hands_free_token = self._hands_free_token, None
            if token is not None and not self.stop.is_set():
                self.follow_up.arm(token)
        lowered = message.lower()
        is_error = any(
            k in lowered
            for k in ("couldn't", "unavailable", "denied", "timed out", "failed", "error", "stopped", "cancelled")
        )
        if spoken:
            self.body.set_state("speaking")
        else:
            self.body.set_state("error" if is_error else "success")
        if not self.chat_only:
            self.reply.setText(message)
            self.reply.setToolTip(message)
            self.hold = time.monotonic() + max(5, len(message) / 14)
            if self.expanded:
                self.shape(self.progress)
        if spoken:
            self.busy.set()
            token = self._hands_free_token
            self._hands_free_token = None

            def speak_and_reset():
                completed = speak(message, self.busy, self.status.emit, native_audio=native_audio,
                                  muted=self.silent)
                self.ui_state_changed.emit("error" if is_error else "idle")
                if completed and token is not None and not self.stop.is_set():
                    self.follow_up.arm(token)

            threading.Thread(target=speak_and_reset, daemon=True).start()

    def closeEvent(self, event):
        self.closing = True
        self.stop_extras()
        self.chat.cancel_dictation()
        import safety_guard
        stop_speaking()
        safety_guard.unregister_session_and_hotkey(int(self.winId()))
        self.body.anim.stop()
        self.stop_desktop_task()
        if self.worker:
            self.stop.set()
            self.worker.join(1)
        self.tray.hide()
        self.chat.hide()
        self.calc.hide()
        super().closeEvent(event)
        QApplication.quit()


if __name__ == "__main__":
    import safety_guard
    logging.basicConfig(filename=str(ROOT / ".runtime" / "gwen.log"), level=logging.INFO)
    logging.getLogger().addFilter(safety_guard.SensitiveLogFilter())
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GWEN.Desktop")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(ASSETS / "gwen.ico")))
    lock = QLockFile(str(ROOT / ".runtime" / "gwen.lock"))
    if lock.tryLock(0):
        import ai_settings

        restored = ai_settings.restore()
        widget = Notch()
        if not restored:
            widget.tray.showMessage(
                "GWEN is offline",
                "Could not read your saved model key. Replace it in AI mode.",
            )
        widget.show()
        if "--notch-only" not in sys.argv:
            widget.chat.reveal()
        request = ROOT / ".runtime/show"

        def restore():
            if request.exists():
                request.unlink(missing_ok=True)
                widget.chat.reveal()

        timer = QTimer()
        timer.timeout.connect(restore)
        timer.start(400)
        app.exec()
        lock.unlock()
    else:
        (ROOT / ".runtime/show").touch()
