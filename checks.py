from core import Wake, execute, recognizer, ROOT
from gwen import QApplication, Notch
import json, wave
wake = Wake()
assert wake.parse("open settings", 0) is None
assert wake.parse("hey gwen", 1) == ""
assert wake.parse("open spotify", 2) == "open spotify"
assert wake.parse("open settings", 3) is None
assert wake.parse("hey gwen", 4) == ""
assert wake.parse("open settings", 12) is None
calls = []
for text in ("hey gwen open settings","open spotify","play after hours","open notepad","open cmd"):
    execute(text, calls.append)
assert calls == ["ms-settings:", "spotify:", "spotify:search:after%20hours", "notepad.exe"]
app = QApplication([])
n = Notch(False)
n.show()
n.display(True)
assert n.entry.isVisible()
n.entry.setText("what time is it")
n.entry.returnPressed.emit()
assert n.reply.text().startswith("It's ") and not n.entry.text()
n.hide_panel()
assert not n.entry.isVisible()
n.close()
print("Command, wake and UI checks passed")
sample = ROOT / ".runtime/test.wav"
if sample.exists():
    with wave.open(str(sample)) as w:
        r = recognizer(w.getframerate())
        r.AcceptWaveform(w.readframes(w.getnframes()))
        assert json.loads(r.FinalResult())["text"] == "hey gwen open settings"
    print("Audio check passed")
