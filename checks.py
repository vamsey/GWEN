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

from core import transcribe
from tools_gwen import local,shortcuts
from brain import Brain
import time
for i, expected in enumerate(["discord","spotify","time","notepad","capital"]):
    sample = ROOT / (".runtime/voice%d.wav"%i)
    if not sample.exists():
        continue
    with wave.open(str(sample)) as w:
        data=w.readframes(w.getnframes())
        text=transcribe(data,w.getframerate(),True)
        print(text)
        assert expected in text.lower()
        if i<4:
            assert local(text,calls.append)
assert local("Could you please open VS Code for me?",calls.append)
assert local("Hey Gwen, search YouTube for Java concurrency",calls.append)
assert calls[-1].endswith("java%20concurrency")
print("Speech and shortcut tests passed")
n=Notch(False)
n.show()
for query, expected in [("What is the capital of France?", "Paris"),("I need something to do calculations", "calculator")]:
    n.run_command(query,False)
    until=time.monotonic()+60
    while n.thinking and time.monotonic()<until:
        app.processEvents()
        time.sleep(.03)
    print(n.reply.text())
    assert expected in n.reply.text()
assert n.entry.text()=="open calculator"
n.grab().save(str(ROOT/".runtime/upgrade.png"))
n.hide_panel()
assert not n.entry.text()
n.close()
print("AI and confirmation checks passed")
