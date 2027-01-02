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
n.chat.show()
n.chat.close()
app.processEvents()
assert n.chat.isHidden() and n.isVisible()
n.update_mic("Listening for Hey Gwen")
assert n.dot.isVisible() and n.dot.active
n.display(True)
n.shape(1.)
assert n.speaker.isVisible() and n.mic.isVisible() and not n.dot.isVisible()
n.closeButton.click()
assert n.isHidden() and not n.timer.isActive()
n.chat.reveal()
assert n.chat.notch_control.text()=="Activate notch"
n.chat.notch_control.click()
assert n.isVisible() and n.chat.notch_control.text()=="Close notch"
n.chat.notch_control.click()
assert n.isHidden() and n.chat.isVisible()
n.chat.notch_button.trigger()
assert n.isVisible() and n.timer.isActive()
n.chat.reset()
assert n.chat.feed.count()==3
before=n.reply.text(),n.transcript.text()
n.chat.submit("what time is it")
assert n.chat.feed.count()==5 and not n.expanded
assert (n.reply.text(),n.transcript.text())==before
n.chat.reset()
n.close()
print("Command, wake and UI checks passed")
sample = ROOT / ".runtime/test.wav"
if sample.exists():
    with wave.open(str(sample)) as w:
        r = recognizer(w.getframerate())
        r.AcceptWaveform(w.readframes(w.getnframes()))
        assert json.loads(r.FinalResult())["text"] == "hey gwen open settings"
    print("Audio check passed")

from core import UnaddressedSpeech, transcribe
from gemini_turn import Reply
from tools_gwen import local,shortcuts
from brain import Brain
import time
for i, expected in enumerate(["discord","spotify","time","notepad","capital"]):
    sample = ROOT / (".runtime/voice%d.wav"%i)
    if not sample.exists():
        continue
    with wave.open(str(sample)) as w:
        data=w.readframes(w.getnframes())
        result=transcribe(data,w.getframerate(),True)
        text=result.heard if isinstance(result,Reply) else result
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
n.chat.submit("I need something to do calculations")
until=time.monotonic()+60
while n.thinking and time.monotonic()<until:
    app.processEvents()
    time.sleep(.03)
assert not n.expanded and not n.entry.text() and n.chat.input.text()=="open calculator"
n.close()
print("AI and confirmation checks passed")

import windows_agent as desktop
import threading
assert desktop.parse("Hey Gwen, switch to VS Code") == ("focus", "vs code")
assert desktop.parse("is notepad open?") == ("check", "notepad")
assert desktop.identify("Chrome_WidgetWin_1", None, "Private tab - Google Chrome") == "chrome"
assert desktop.identify("Chrome_WidgetWin_1", None, "ChatGPT") == "chatgpt"
assert desktop.identify("Notepad", None, "Private file") == "notepad"
assert desktop.identify("Progman", "explorer.exe", "Program Manager") is None
assert desktop.identify("Chrome_WidgetWin_1", None, "Private title") is None
assert desktop.parse("delete files") is None
assert desktop.parse("open calculator") is None
try:
    assert transcribe(bytes(32000),16000,True) == ""
except UnaddressedSpeech:
    pass
if desktop.PYTHON.exists() and desktop.INSPECTOR.exists():
    n = Notch(False)
    n.show()
    n.timer.stop()
    n.chat.show()
    n.chat.submit("what apps are open")
    assert n.thinking and n.chat.stop_task.isEnabled()
    until = time.monotonic()+15
    while n.thinking and time.monotonic()<until:
        app.processEvents()
        time.sleep(.03)
    from PySide6.QtWidgets import QLabel
    answer=n.chat.feed.itemAt(4).widget().findChild(QLabel,"message").text()
    assert answer.startswith(("Open apps I recognize", "I don't see any supported")), answer
    assert not n.expanded and not n.chat.stop_task.isEnabled()
    stop=threading.Event()
    stop.set()
    assert desktop.execute(("list",""),stop).startswith("Stopped")
    assert "timed out" in desktop.execute(("list",""),threading.Event(),timeout=.01)
    n.close()
    print("UFO desktop checks passed")
