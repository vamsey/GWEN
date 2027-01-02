"""Explicit hold-to-talk Gemini Live session. No history or desktop tools."""
import base64
from contextlib import nullcontext
import json
import queue
import threading
import time

from personal_wake import pcm16
from personality import conversation_prompt

URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
MODEL = "models/gemini-3.1-flash-live-preview"


def setup():
    return {"setup": {
        "model": MODEL,
        "outputAudioTranscription": {},
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}},
        "systemInstruction": {"parts": [{"text": conversation_prompt(chat_only=True)}]},
        "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}},
    }}


class Live:
    def __init__(self, muted=None, transcript=None):
        self.muted = muted or threading.Event()
        self.transcript = transcript
        self.stop = threading.Event()
        self.held = threading.Event()
        self.ready = threading.Event()
        self.audio = queue.Queue(maxsize=48)
        self.play = bytearray()
        self.lock = threading.Lock()

    def press(self):
        if self.ready.is_set() and not self.stop.is_set():
            with self.lock:
                self.held.set()
                self.play.clear()

    def capture(self, data, *_):
        if self.held.is_set() and not self.stop.is_set():
            try:
                self.audio.put_nowait(bytes(data))
            except queue.Full:
                self.stop.set()

    def output(self, data, *_):
        with self.lock:
            if self.stop.is_set() or self.muted.is_set():
                self.play.clear()
            size = min(len(data), len(self.play))
            data[:] = bytes(self.play[:size]) + bytes(len(data)-size)
            del self.play[:size]

    def receive(self, obj):
        if "error" in obj or "goAway" in obj:
            raise RuntimeError("Live session ended")
        content = obj.get("serverContent", {})
        with self.lock:
            if content.get("interrupted") or self.stop.is_set():
                self.play.clear()
                return
            if self.held.is_set():
                return
            text = content.get("outputTranscription", {}).get("text", "")
            if text and self.transcript:
                self.transcript(text)
            if self.muted.is_set():
                self.play.clear()
                return
            for part in content.get("modelTurn", {}).get("parts", []):
                blob = part.get("inlineData", {})
                if blob.get("mimeType", "").startswith("audio/pcm"):
                    self.play.extend(base64.b64decode(blob["data"], validate=True))
                    if len(self.play) > 24000 * 2 * 60:
                        raise RuntimeError("Audio playback is too far behind")

    def pump(self, ws, rate, status):
        ws.send(json.dumps(setup()))
        if "setupComplete" not in json.loads(ws.recv(timeout=8)):
            raise RuntimeError("Live setup failed")
        deadline = time.monotonic() + 300
        talking = False
        self.ready.set()
        status("Connected. Hold to speak, release for a reply.")
        while not self.stop.is_set() and time.monotonic() < deadline:
            if not talking and (self.held.is_set() or not self.audio.empty()):
                ws.send(json.dumps({"realtimeInput": {"activityStart": {}}}))
                talking = True
            if talking:
                while not self.stop.is_set():
                    try:
                        data = self.audio.get_nowait()
                    except queue.Empty:
                        break
                    ws.send(json.dumps({"realtimeInput": {"audio": {
                        "mimeType": "audio/pcm;rate=16000",
                        "data": base64.b64encode(pcm16(data, rate)).decode("ascii")}}}))
                if not self.held.is_set() and self.audio.empty():
                    ws.send(json.dumps({"realtimeInput": {"activityEnd": {}}}))
                    talking = False
            try:
                self.receive(json.loads(ws.recv(timeout=.02)))
            except TimeoutError:
                continue

    def run(self, key, status):
        from websockets.sync.client import connect
        from core import _input_settings
        import sounddevice as sd
        device, rate = _input_settings(sd)
        try:
            with connect(URL, additional_headers={"x-goog-api-key": key},
                         open_timeout=8, close_timeout=1) as ws:
                if self.stop.is_set():
                    return
                with (sd.RawInputStream(device=device, samplerate=rate, channels=1,
                                        blocksize=rate//25, dtype="int16", callback=self.capture),
                      nullcontext() if self.muted.is_set() else sd.RawOutputStream(
                          samplerate=24000, channels=1, dtype="int16", blocksize=960, callback=self.output)):
                    self.pump(ws, rate, status)
        finally:
            self.ready.clear()
            self.held.clear()
            self.stop.set()
