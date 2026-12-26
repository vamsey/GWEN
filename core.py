import os, re, time, json, queue, threading, logging
from collections import deque
from functools import lru_cache
from tools_gwen import ROOT, clean, execute
MODEL = ROOT / ".runtime" / "vosk-model-small-en-us-0.15"

def recognizer(rate):
    from vosk import Model, KaldiRecognizer, SetLogLevel
    SetLogLevel(-1)
    model = Model(str(MODEL))
    grammar = ["hey gwen", "open settings notepad note pad calculator spotify chrome file explorer",
               "open wallpaper themes you tube visual studio code paint", "change my wallpaper",
               "what time is it", "hello", "play after hours by the weekend", "[unk]"]
    rec = KaldiRecognizer(model,rate,json.dumps(grammar))
    rec.SetWords(True)
    return rec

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


@lru_cache(maxsize=1)
def whisper():
    from faster_whisper import WhisperModel
    return WhisperModel(str(ROOT/".runtime/whisper"), device="cpu", compute_type="int8",
                        cpu_threads=3, local_files_only=True)

def transcribe(data,rate,has_wake):
    import numpy as np
    x = np.frombuffer(data,dtype="<i2").astype(np.float32)/32768
    if rate != 16000:
        x = np.interp(np.arange(0,len(x),rate/16000),np.arange(len(x)),x).astype(np.float32)
    parts,_ = whisper().transcribe(x,language="en",beam_size=2,condition_on_previous_text=False,
                                   initial_prompt="Hey Gwen, open Spotify. Hey Gwen, open VS Code.")
    line = " ".join(s.text.strip() for s in parts).strip()
    if has_wake:
        line = re.sub(r"^(?:(?:hey|hi|okay|take|a|he|hay)[, ]+)?(?:gwen|guen|when|gwyn|glenn|quinn|gwin|win|one|go in)\b[,.!? ]*", "",line,flags=re.I)
    return re.sub(r"^you (?=open |launch |start )", "", line.strip(), flags=re.I)

def listen(stop,busy,status,heard):
    for attempt in range(3):
        if stop.is_set():
            return
        try:
            import sounddevice as sd
            rate = int(sd.query_devices(kind="input")["default_samplerate"])
            rec = recognizer(rate)
            wake = Wake()
            buf = queue.Queue(40)
            recent = deque(maxlen=120)
            def feed(data, frames, timing, flags):
                if not buf.full():
                    buf.put(None if busy.is_set() else bytes(data))
            with sd.RawInputStream(samplerate=rate,channels=1,dtype="int16",
                                   blocksize=rate//10,callback=feed):
                status("Listening for Hey Gwen")
                while not stop.is_set():
                    data = buf.get(timeout=5)
                    if data is None or busy.is_set():
                        rec.Reset()
                        recent.clear()
                        wake.until = 0
                        continue
                    recent.append(data)
                    if not rec.AcceptWaveform(data):
                        continue
                    info = json.loads(rec.Result())
                    raw = info["text"]
                    audio = b"".join(recent)
                    recent.clear()
                    if not raw:
                        continue
                    now = time.monotonic()
                    result = wake.parse(raw,now)
                    if result is None:
                        continue
                    if result:
                        status("Transcribing locally...")
                        try:
                            # Restrict Whisper to the current speech segment, excluding idle audio.
                            duration = info["result"][-1]["end"]-info["result"][0]["start"]
                            audio = audio[-int(rate*(duration+1.5))*2:]
                            phrase = transcribe(audio,rate,raw.startswith("hey gwen"))
                            if phrase:
                                result = phrase
                        except Exception:
                            logging.exception("Whisper transcription")
                        status("Listening for Hey Gwen")
                    if not stop.is_set():
                        heard(result)
            return
        except Exception:
            logging.exception("Voice input")
            if attempt < 2:
                status("Reconnecting microphone...")
                stop.wait(1)
    status("Mic unavailable - Click to retry")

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
