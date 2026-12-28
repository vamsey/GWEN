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

    def test_double_click_hold_drag_and_persist_position(self):
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        n = self.n
        n.shape(0.0)
        default_x, default_y = n.x(), n.y()
        scr = QApplication.primaryScreen().geometry()

        # Double-click & hold on the resting pill body starts drag without opening chat
        start_global = QPoint(n.x() + n.width() // 2, n.y() + 18)
        dbl = QMouseEvent(
            QEvent.MouseButtonDblClick,
            QPointF(n.body.mapFromGlobal(start_global)),
            QPointF(start_global),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        self.assertTrue(n.eventFilter(n.body, dbl))
        self.assertTrue(n._dragging)
        self.assertFalse(n.chat.isVisible())

        # Drag to a desired custom spot (e.g. lower-right area of screen)
        dest_global = QPoint(scr.x() + scr.width() - 160, scr.y() + scr.height() - 120)
        move = QMouseEvent(
            QEvent.MouseMove,
            QPointF(n.mapFromGlobal(dest_global)),
            QPointF(dest_global),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        self.assertTrue(n.eventFilter(n, move))
        self.assertGreater(n.y(), default_y + 100)

        # Release saves the position and keeps the pill calm
        rel = QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(n.mapFromGlobal(dest_global)),
            QPointF(dest_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        self.assertTrue(n.eventFilter(n, rel))
        self.assertFalse(n._dragging)
        self.assertTrue(n.pos_file.exists())
        saved_x, saved_y = n.x(), n.y()

        # Expanding near bottom-right clamps cleanly inside screen geometry
        n.display(True)
        n.motion.stop()
        n.shape(1.0)
        self.assertTrue(scr.contains(n.geometry()))

        # Collapsing returns to the exact saved resting pill spot
        n.display(False)
        n.motion.stop()
        n.shape(0.0)
        self.assertEqual((n.x(), n.y()), (saved_x, saved_y))

        # Reloading Notch preserves persisted custom position
        n2 = Notch(False)
        self.addCleanup(n2.close)
        n2.show()
        n2.timer.stop()
        n2.shape(0.0)
        self.assertEqual((n2.x(), n2.y()), (saved_x, saved_y))

        # Double-tapping anywhere on the EXPANDED notch (e.g. reply area) collapses to pill under cursor & drags!
        n2.display(True)
        n2.motion.stop()
        n2.shape(1.0)
        self.assertTrue(n2.expanded)
        reply_global = n2.reply.mapToGlobal(QPoint(20, 10))
        dbl_exp = QMouseEvent(
            QEvent.MouseButtonDblClick,
            QPointF(20, 10),
            QPointF(reply_global),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        self.assertTrue(n2.eventFilter(n2.reply, dbl_exp))
        self.assertTrue(n2._dragging)
        self.assertFalse(n2.expanded)
        self.assertTrue(n2.geometry().contains(reply_global))
        drag_pt = QPoint(scr.x() + 260, scr.y() + 180)
        n2.eventFilter(n2, QMouseEvent(QEvent.MouseMove, QPointF(0, 0), QPointF(drag_pt), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        n2.eventFilter(n2, QMouseEvent(QEvent.MouseButtonRelease, QPointF(0, 0), QPointF(drag_pt), Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
        self.assertFalse(n2._dragging)
        self.assertGreater(n2.y(), default_y + 80)

        # Reset notch position snaps back to top-center & deletes pos file
        n2.reset_position()
        self.assertEqual((n2.x(), n2.y()), (default_x, default_y))
        self.assertFalse(n2.pos_file.exists())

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
