"""Exercise both notch themes without microphone access or real preferences."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtTest import QTest
from gwen import QApplication, Notch
import pearl_notch


class NotchThemes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / ".runtime").mkdir()
        mocked = patch("gwen.ROOT", root)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.n = Notch(False)
        self.addCleanup(self.n.close)
        self.n.show()
        self.n.timer.stop()

    def test_skyline_chat_and_closed_brand(self):
        n=self.n
        n.shape(0.)
        self.assertEqual("GWEN", n.logo.text())
        self.assertTrue(n.mini_crest.isVisible())
        chat=n.chat
        chat.show()
        for size in [(720,510),(960,660),(1366,660)]:
            chat.resize(*size)
            QTest.qWait(40)
            self.assertTrue(chat.intro.isVisible())
            self.assertTrue(chat.input.parentWidget().rect().contains(chat.mic.geometry()))
            self.assertFalse(chat.input.geometry().intersects(chat.mic.geometry()))
            self.assertFalse(chat.send.geometry().intersects(chat.mic.geometry()))
        chat.add("hi", True)
        chat.add("Hello!")
        self.assertFalse(chat.intro.isVisible())
        chat.new.click()
        self.assertTrue(chat.intro.isVisible())
        chat.hide()

    def test_theme_and_controls(self):
        n = self.n
        self.assertTrue(n.pearl)
        n.display(True)
        n.entry.setText("draft")
        for v2 in (False, True):
            n.theme.trigger()
            self.assertEqual(n.classic_flag.exists(), not v2)
            self.assertEqual(n.pearl, v2)
            self.assertEqual(n.entry.text(), "draft")
            n.motion.stop()
            n.shape(1.)
            for control in (n.entry, n.send, n.speaker, n.closeButton, n.mic):
                self.assertTrue(control.isVisible())
                self.assertTrue(n.body.rect().contains(control.geometry()))
            self.assertFalse(n.reply.geometry().intersects(n.entry.geometry()))
        n.hide_panel()
        QTest.qWait(260)
        self.assertTrue(n.dot.isVisible())
        self.assertFalse(n.entry.isVisible())

    def test_speaker_mutes_only_gwen_and_preserves_text(self):
        n = self.n
        n.display(True)
        n.motion.stop()
        n.shape(1.)
        self.assertFalse(n.mic.geometry().intersects(n.speaker.geometry()))
        self.assertTrue(n.speaker.isChecked())
        mic_status = n.mic_status
        with patch("gwen.stop_speaking") as stop, patch("gwen.speak") as speak:
            n.speaker.click()
            stop.assert_called_once()
            self.assertTrue(n.silent_file.exists())
            self.assertEqual(n.mic_status, mic_status)
            n.finish("Silent reply", "", True, native_audio=b"audio")
            speak.assert_not_called()
            self.assertFalse(n.busy.is_set())
            self.assertEqual(n.reply.text(), "Silent reply")
            n.theme.trigger()
            n.update_mic("Listening for Gwen")
            self.assertFalse(n.speaker.isChecked())
            n.speaker.click()
            self.assertFalse(n.silent_file.exists())
            self.assertFalse(n.silent.is_set())

    def test_classic_listening_clears_waveform(self):
        n = self.n
        n.theme.trigger()
        self.assertFalse(n.pearl)
        n.display(True)
        n.motion.stop()
        n.shape(1.0)
        n.transcript.setText("Heard: open chrome")
        n.body.set_state("listening")
        # Classic equalizer paints centered at y=104 (±9px); transcript must sit below it.
        self.assertGreaterEqual(n.transcript.y(), 115)

    def test_ui_ux_upgrades(self):
        import threading
        from PySide6.QtCore import Qt
        from chat_widgets import ComicBubble, ReviewDialog

        n = self.n
        chat = n.chat
        chat.show()
        chat.resize(960, 660)
        QTest.qWait(40)

        # Command history Up/Down + draft restoration
        chat.input.record("open chrome")
        chat.input.record("what time is it")
        chat.input.setText("draft text")
        QTest.keyClick(chat.input, Qt.Key_Up)
        self.assertEqual(chat.input.text(), "what time is it")
        QTest.keyClick(chat.input, Qt.Key_Up)
        self.assertEqual(chat.input.text(), "open chrome")
        QTest.keyClick(chat.input, Qt.Key_Down)
        self.assertEqual(chat.input.text(), "what time is it")
        QTest.keyClick(chat.input, Qt.Key_Down)
        self.assertEqual(chat.input.text(), "draft text")

        # Thinking bubble lifecycle & inline Stop button
        chat.add("open chrome and notepad", True)
        chat.set_task_active(True, cancellable=True)
        self.assertTrue(chat.stop_btn.isVisible())
        chat.show_thinking("1/2  open chrome")
        self.assertIsNotNone(chat._thinking_row)
        chat.add("Chrome is open.\nNotepad is open.")
        chat.set_task_active(False)
        self.assertIsNone(chat._thinking_row)
        self.assertFalse(chat.stop_btn.isVisible())
        self.assertEqual(chat.feed.count(), 5)

        # Bubble copy & tight per-line width sizing
        bubble = chat.feed.itemAt(4).widget().findChild(ComicBubble)
        self.assertIsNotNone(bubble)
        bubble.copy_text()
        self.assertEqual(self.app.clipboard().text(), "Chrome is open.\nNotepad is open.")
        self.assertIn("Copied", bubble.copy_btn.text())
        self.assertLess(bubble.label.width(), 320)

        # ReviewDialog: Cancel is default & renders cleanly
        stop = threading.Event()
        dlg = ReviewDialog(["open chrome", "open notepad"], icon=chat.gwen_icon, stop_event=stop)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.cancel_btn.isDefault())
        self.assertFalse(dlg.approve_btn.isDefault())
        dlg.show()
        QTest.qWait(30)
        self.assertFalse(dlg.grab().isNull())
        dlg.reject()

        # Calculator expression preview
        n.calc.key("C")
        for ch in "128×4=":
            n.calc.key(ch)
        self.assertEqual(n.calc.out.text(), "512")
        self.assertEqual(n.calc.expr.text(), "128 × 4 =")

        # Step progress parsing in Notch
        n.thinking = True
        n.show_progress("2/5  open notepad")
        self.assertEqual(n.body.step_progress, (2, 5))
        n.finish("Done.", "", False)
        self.assertIsNone(n.body.step_progress)
        chat.hide()

    def test_meter_lifetime_and_layout(self):
        n = self.n
        n.display(True)
        n.motion.stop()
        n.shape(1.)
        n.reply.setText("A longer answer for checking text layout. " * 6)
        with patch.object(pearl_notch, "OutputLevel") as meter:
            meter.return_value.level = .42
            for state in ("listening", "thinking", "speaking", "idle"):
                n.body.set_state(state)
                self.assertFalse(n.grab().isNull())
                self.assertLess(n.reply.geometry().bottom(), n.entry.y())
            meter.assert_called_once()
            meter.return_value.done.set.assert_called_once()
