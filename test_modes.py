"""Test a dummy key across processes without touching personal settings."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import ai_settings as settings
import planner
from gwen import QApplication, Notch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox, QInputDialog, QLineEdit
from unittest.mock import patch


if __name__ == "__main__":
    app = QApplication([])
    with tempfile.TemporaryDirectory() as folder:
        settings.KEY = Path(folder)/"test.dpapi"
        settings.MODE = Path(folder)/"test.mode"
        dummy = "gsk_"+"fake"*10
        settings.save(dummy)
        assert dummy.encode() not in settings.KEY.read_bytes()
        settings.activate(True)
        subprocess.run([sys.executable, "-c", """
from pathlib import Path
import ai_settings as a, planner,sys,os
a.KEY=Path(sys.argv[1])
a.MODE=Path(sys.argv[2])
assert a.restore() and planner.session_key=='gsk_'+'fake'*10
assert os.environ['GWEN_PROVIDER']=='groq'
""", str(settings.KEY), str(settings.MODE)], check=True)
        n = Notch(False)
        n.timer.stop()
        n.chat.show()
        app.processEvents()
        assert n.chat.mode.text().startswith("Online")
        n.chat.switch_mode(False)
        assert settings.read()==dummy and n.chat.mode.text().startswith("Offline")
        assert planner.session_key is None
        n.chat.switch_mode(True)
        assert n.chat.mode.text().startswith("Online")
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
            n.chat.forget_key()
        assert not settings.KEY.exists() and planner.session_key is None
        assert os.environ["GWEN_PROVIDER"]=="local"
        settings.save(dummy)
        settings.activate(True)
        other = "gsk_" + "vision" * 7

        def choose_vision():
            def pick():
                menu = app.activePopupWidget()
                action = next(a for a in menu.actions() if a.text().startswith("Groq Qwen 3.8 27B Vision"))
                menu.close()
                action.trigger()
            QTimer.singleShot(50, pick)
            n.chat.choose_mode()

        with patch.object(QInputDialog, "getText", return_value=("", False)):
            choose_vision()
        assert not settings.key_path(settings.VISION_KEY).exists()
        with patch.object(QInputDialog, "getText", return_value=(other, True)) as prompt:
            choose_vision()
        assert prompt.call_args.args[3] == QLineEdit.Password
        assert "separate Groq API key" in prompt.call_args.args[2]
        assert settings.read(settings.VISION_KEY) == other
        assert other.encode() not in settings.key_path(settings.VISION_KEY).read_bytes()
        assert settings.vision_target()[2] == "qwen/qwen3.8-27b"
        with patch.object(QInputDialog, "getText") as ask, patch.object(QMessageBox, "information"):
            choose_vision()
            ask.assert_not_called()
        assert settings.read() == planner.session_key == dummy
        with patch.object(QInputDialog, "getText", return_value=(other+"2", True)):
            n.chat.select_vision(True)
        assert settings.read(settings.VISION_KEY) == other+"2"
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            n.chat.forget_key(settings.VISION_KEY)
        assert settings.read(settings.VISION_KEY) is None
        assert settings.read() == planner.session_key == dummy
        assert os.environ["GWEN_PROVIDER"] == "groq"
        n.close()
        print("Save, restart, offline, online and forget passed")
