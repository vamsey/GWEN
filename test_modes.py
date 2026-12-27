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
from PySide6.QtGui import QAction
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
        setup = next(a for a in n.chat.findChildren(QAction)
                     if a.text() == "Groq Qwen 3.8 27B Vision setup...")
        checks = []

        def enter_key():
            dialog = app.activeModalWidget()
            if isinstance(dialog, QInputDialog):
                checks.append(dialog.textEchoMode() == QLineEdit.Password and
                              "Qwen 3.8 27B Vision" in dialog.labelText())
                dialog.setTextValue(dummy)
                dialog.accept()
            elif dialog:
                dialog.reject()

        QTimer.singleShot(0, enter_key)
        setup.trigger()
        assert checks == [True] and settings.read() == dummy
        assert settings.vision_target()[2] == "qwen/qwen3.8-27b"
        n.chat.switch_mode(False)
        QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
        setup.trigger()
        assert planner.session_key is None
        def reuse_key():
            box = app.activeModalWidget()
            for button in box.buttons():
                if button.text() == "Use saved key":
                    button.click()
                    return
            box.reject()
        QTimer.singleShot(0, reuse_key)
        setup.trigger()
        assert planner.session_key == dummy
        n.close()
        print("Save, restart, offline, online and forget passed")
