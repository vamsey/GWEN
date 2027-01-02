"""Exclusive microphone dialog for opt-in voice features."""
import threading
from PySide6.QtCore import Signal, Qt, QEvent
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QLineEdit

import personal_wake
from tools_gwen import ROOT
from live_voice import Live


class VoicePanel(QDialog):
    status = Signal(str)
    words = Signal(str)
    finished_job = Signal(object, str)

    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("GWEN · Voice studio")
        self.setMinimumWidth(430)
        self.muted = getattr(owner, "silent", None)
        self.live = Live(self.muted, self.words.emit)
        self.restore_mic = True
        self.samples = []
        self.running = self.leaving = False
        layout = QVBoxLayout(self)
        def note(text):
            label = QLabel(text)
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            layout.addWidget(label)
            return label

        def button(text, fn):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            layout.addWidget(b)
            return b

        note("Personal wake · experimental\nRecord ‘Gwen’ three times, one click per sample. "
             "Encrypted acoustic features stay on this PC. Matches can trigger your usual "
             "command transcription, including cloud audio if enabled.")
        self.record = button("Record Gwen · 1 of 3", self.enroll)
        self.erase = button("Forget personal wake profile", self.forget)
        self.erase.setEnabled(personal_wake.PROFILE.exists())
        note("Gemini Live · conversation only\nHold to send microphone audio to Google. "
             "API charges may apply. No desktop tools. Session ends after five minutes.")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.saved_key = ROOT / ".runtime" / "gemini.dpapi"
        self.key.setPlaceholderText("Blank uses your saved Gemini key" if self.saved_key.is_file()
                                    else "Gemini API key · this session only")
        layout.addWidget(self.key)
        self.save_btn = button("Save Gemini key for hands-free and dictation", self.save_key)
        self.connect_btn = button("Connect to Gemini Live", self.start_live)
        self.talk = button("Hold to talk", lambda: None)
        self.talk.setEnabled(False)
        self.talk.pressed.connect(lambda: self.live.press())
        self.talk.released.connect(lambda: self.live.held.clear())
        self.message = note("Regular hands-free input is paused.")
        self.caption = note("")
        self.caption.setMaximumWidth(420)
        self.words.connect(self.add_words)
        self.talk.pressed.connect(self.caption.clear)
        self.status.connect(self.update_status)
        self.finished_job.connect(self.complete)
        button("Close and restore normal input", self.reject)

    def add_words(self, text):
        self.caption.setText((self.caption.text() + text)[-1200:])

    def event(self, event):
        if event.type() == QEvent.WindowDeactivate and hasattr(self, "live"):
            self.live.held.clear()
        return super().event(event)

    def forget(self):
        personal_wake.PROFILE.unlink(missing_ok=True)
        self.samples.clear()
        self.record.setText("Record Gwen · 1 of 3")
        self.erase.setEnabled(False)
        self.message.setText("Profile removed. Vosk remains active when hands-free is on.")

    def update_status(self, text):
        self.message.setText(text)
        self.talk.setEnabled(self.live.ready.is_set() and not self.leaving)

    def start(self, fn):
        self.running = True
        for b in (self.connect_btn, self.record, self.erase, self.key):
            b.setEnabled(False)
        def work():
            try:
                self.finished_job.emit(fn(), "")
            except Exception as exc:
                self.finished_job.emit(None, type(exc).__name__)
        threading.Thread(target=work, daemon=True).start()

    def enroll(self):
        def capture():
            import sounddevice as sd
            from core import _input_settings
            device, rate = _input_settings(sd)
            with sd.RawInputStream(device=device, samplerate=rate, channels=1, dtype="int16") as mic:
                self.status.emit("Say Gwen now.")
                data, overflow = mic.read(rate * 2)
            if overflow:
                return None
            return personal_wake.features(bytes(data), rate)
        self.message.setText("Starting microphone…")
        self.start(capture)

    def save_key(self):
        from gemini_turn import save_key
        try:
            save_key(self.key.text().strip())
        except Exception:
            self.message.setText("Could not save the key. Check the value and retry.")
            return
        self.key.clear()
        self.key.setPlaceholderText("Blank uses your saved Gemini key")
        self.message.setText("Gemini key saved with Windows encryption.")

    def start_live(self):
        key = self.key.text().strip()
        if not key and self.saved_key.is_file():
            import win32crypt
            try:
                key = win32crypt.CryptUnprotectData(self.saved_key.read_bytes(), None, None, None, 1)[1].decode()
            except Exception:
                self.message.setText("Could not read saved Gemini key. Enter a key for this session.")
                return
        if not key:
            self.message.setText("Enter a Gemini key first.")
            return
        self.key.clear()
        self.live = Live(self.muted, self.words.emit)
        self.message.setText("Connecting…")
        self.start(lambda: self.live.run(key, self.status.emit))

    def complete(self, sample, error):
        self.running = False
        if self.leaving:
            super().reject()
            return
        self.talk.setEnabled(False)
        for b in (self.connect_btn, self.record, self.key):
            b.setEnabled(True)
        if error:
            self.live = Live(self.muted, self.words.emit)
            msg = f"Session stopped ({error}). Check audio devices, connection and key."
        elif self.live.stop.is_set():
            msg = "Live session ended."
            self.live = Live(self.muted, self.words.emit)
        elif sample is None:
            msg = "No clear sample. Try again."
        else:
            self.samples.append(sample)
            msg = "Sample captured. Record the next one."
            if len(self.samples) == 3:
                try:
                    personal_wake.save(self.samples)
                    msg = "Profile saved. Close this window to use it."
                except Exception:
                    msg = "Could not save a consistent profile. Repeat all three samples."
                self.samples.clear()
        self.erase.setEnabled(personal_wake.PROFILE.exists())
        self.record.setText(f"Record Gwen · {len(self.samples)+1} of 3")
        self.message.setText(msg)

    def reject(self):
        self.leaving = True
        self.live.stop.set()
        self.live.held.clear()
        self.live.ready.clear()
        if self.running:
            self.setEnabled(False)
            self.message.setText("Stopping audio…")
        else:
            super().reject()
