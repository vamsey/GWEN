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
            for control in (n.entry, n.send, n.symbol, n.closeButton, n.mic):
                self.assertTrue(control.isVisible())
                self.assertTrue(n.body.rect().contains(control.geometry()))
            self.assertFalse(n.reply.geometry().intersects(n.entry.geometry()))
        n.hide_panel()
        QTest.qWait(260)
        self.assertTrue(n.dot.isVisible())
        self.assertFalse(n.entry.isVisible())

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
