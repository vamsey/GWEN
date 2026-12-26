import os, re, time, json, queue, threading
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / ".runtime" / "vosk-model-small-en-us-0.15"
APPS = {
    "settings":"ms-settings:", "notepad":"notepad.exe", "calculator":"calc.exe",
    "spotify":"spotify:", "chrome":"chrome.exe", "file explorer":"explorer.exe",
    "wallpaper":"ms-settings:personalization-background",
    "themes":"ms-settings:colors", "you tube":"https://www.youtube.com/",
    "vs code":"vscode://", "paint":"mspaint.exe"
}

def clean(text):
    return " ".join(text.lower().strip(" .?!").replace(",", " ").split())

def execute(text, launch=os.startfile):
    cmd = re.sub(r"^(?:hey )?gwen ", "", clean(text))
    if cmd in ("hello","hi","hey gwen","gwen"):
        return "Hi! How can I help?"
    if cmd in ("time","what time is it","what is the time"):
        return time.strftime("It's %#I:%M %p.")
    if cmd == "help":
        return "Try open Settings, Notepad, Spotify, Chrome or Calculator."
    if cmd in ("change wallpaper","change my wallpaper"):
        cmd = "open wallpaper"
    if cmd.startswith(("play ", "search spotify for ")):
        song = cmd.split(" ",1)[1] if cmd.startswith("play ") else cmd.removeprefix("search spotify for ")
        launch("spotify:search:" + quote(song, safe=""))
        return "Opening Spotify search. Choose a result to play."
    name = re.sub(r"^(open|start|launch) ", "", cmd)
    name = {"note pad":"notepad","youtube":"you tube","v s code":"vs code",
            "visual studio code":"vs code","spot if i":"spotify","spot a fly":"spotify",
            "spot i fy":"spotify","spot a fi":"spotify"}.get(name,name)
    if name in APPS:
        launch(APPS[name])
        return "Opening " + name.title() + "."
    return "I don't know that command yet. Type help for examples."

def recognizer(rate):
    from vosk import Model, KaldiRecognizer, SetLogLevel
    SetLogLevel(-1)
    model = Model(str(MODEL))
    grammar = ["hey gwen", "open settings notepad note pad calculator spotify chrome file explorer",
               "open wallpaper themes you tube visual studio code paint", "change my wallpaper",
               "what time is it", "hello", "play after hours by the weekend", "[unk]"]
    return KaldiRecognizer(model,rate,json.dumps(grammar))

class Wake:
    until = 0
    def parse(self, text, now):
        text = clean(text)
        if text.startswith("hey gwen ") or text == "hey gwen":
            text = text[8:].strip()
            if not text:
                self.until = now + 7
                return ""
        elif now >= self.until:
            return None
        self.until = 0
        return text

def listen(stop, busy, status, heard):
    try:
        import sounddevice as sd
        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        rec = recognizer(rate)
        wake = Wake()
        buf = queue.Queue(30)
        def feed(data, frames, timing, flags):
            if not buf.full():
                buf.put(None if busy.is_set() else bytes(data))
        with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16",
                               blocksize=rate//10, callback=feed):
            status("Listening for Hey Gwen")
            while not stop.is_set():
                data = buf.get(timeout=3)
                if data is None or busy.is_set():
                    rec.Reset()
                    wake.until = 0
                elif rec.AcceptWaveform(data):
                    result = wake.parse(json.loads(rec.Result())["text"],time.monotonic())
                    if result is not None:
                        heard(result)
    except Exception as e:
        status("Mic unavailable · Click to retry")
        import logging
        logging.exception("Voice input")

def speak(text, busy, status):
    import subprocess
    script = """
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Speech
    $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female)
    $s.Speak($env:GWEN_RESPONSE)
    $s.Dispose()
    """
    try:
        subprocess.run([os.path.join(os.environ["SystemRoot"],"System32","WindowsPowerShell",
                        "v1.0","powershell.exe"),"-NoProfile","-NonInteractive","-Command",script],
                       env=dict(os.environ,GWEN_RESPONSE=text),creationflags=subprocess.CREATE_NO_WINDOW,
                       check=True,timeout=20)
        time.sleep(.25)
    except Exception:
        status("Speech output unavailable")
    finally:
        busy.clear()
