"""Offline audio and Qt tests. No live microphone, network, or desktop actions."""
import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

import core


class InputTests(unittest.TestCase):
    def test_native_rate_downsampling_rejects_aliasing(self):
        for rate in (44100, 48000):
            t = np.arange(rate) / rate
            pcm = (12000 * np.sin(2 * np.pi * 12000 * t)).astype("<i2").tobytes()
            audio = core._prepare_audio(pcm, rate)
            self.assertEqual(len(audio), 16000)
            self.assertLess(np.max(np.abs(audio[100:-100])), .01)

    def test_wake_variants_are_contextual(self):
        for name in ("Greg", "Graham"):
            self.assertEqual(core._clean_transcript(f"Hey, {name}! Open Chrome", True), "Open Chrome")
            self.assertEqual(core._clean_transcript(f"{name} called", True), f"{name} called")
        self.assertEqual(core._clean_transcript("When is lunch?", True), "When is lunch?")

    def test_dictation_keeps_original_words(self):
        with patch("core.Session") as session:
            session.return_value.finish.return_value = "Hey Greg, call Graham."
            self.assertEqual(core.transcribe(b"audio", 16000, False, dictate=True), "Hey Greg, call Graham.")
            self.assertTrue(session.call_args.kwargs["dictate"])
            session.return_value.close.assert_called_once()

    def test_capture_respects_long_pause_and_limit(self):
        session = core.Dictation()
        with patch("core._input_settings", return_value=(None, 16000)), \
             patch("sounddevice.RawInputStream") as stream, patch("core.transcribe", return_value="ok") as stt:
            read = stream.return_value.__enter__.return_value.read
            read.return_value = (bytes(1600), False)
            self.assertEqual(session.record(Mock(), limit=2), "ok")
            self.assertEqual(read.call_count, 40)
            stt.assert_called_once_with(bytes(64000), 16000, False, dictate=True, cancelled=session.cancelled)

    def test_discard_before_finish_never_transcribes(self):
        session = core.Dictation()
        with patch("core._input_settings", return_value=(None, 16000)), \
             patch("sounddevice.RawInputStream"), patch("core.transcribe") as stt:
            self.assertEqual(session.record(lambda state: session.cancel()), "")
            stt.assert_not_called()


class ComposerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_review_edit_send_and_cancel(self):
        from desktop import Chat, QWidget, QVBoxLayout

        class Composer(Chat):
            def __init__(self):
                QWidget.__init__(self)
                self.n = Mock(worker=None, thinking=False, busy=threading.Event())
                self.recording = None
                self._spoken_draft = self._web_agent_mode = False
                self.dictation_status.connect(self._show_recording)
                self.dictation_result.connect(self._finish_recording)
                self._build_composer(QVBoxLayout(self))

            def sync_agent_mode(self):
                pass

        def wait_for(condition):
            deadline = time.monotonic() + 3
            while not condition() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.005)
            self.assertTrue(condition())

        def fake_record(session, status):
            status("Recording")
            session.done.wait(3)
            return "open paint"

        chat = Composer()
        with patch.object(core.Dictation, "record", fake_record):
            chat.input.setText("Please")
            chat.dictate.click()
            wait_for(lambda: chat.dictate.isEnabled())
            chat.submit()
            chat.dictate.click()
            wait_for(lambda: chat.recording is None)
            self.assertEqual(chat.input.text(), "Please open paint")
            chat.n.run_command.assert_not_called()
            chat.input.setText("Please open Notepad")
            chat.submit()
            chat.n.run_command.assert_called_once_with("Please open Notepad", True, chat_only=True)
            chat.input.setText("typed")
            chat.dictate.click()
            chat.discard.click()
            wait_for(lambda: chat.recording is None)
            self.assertEqual(chat.input.text(), "typed")
            chat.submit()
            chat.n.run_command.assert_called_with("typed", False, chat_only=True)
