"""Wake-gated Gemini Live turns. The model can request routing, never supply an action."""
import base64
from dataclasses import dataclass
import json
import queue
import threading
import time

import win32crypt

from live_voice import URL, setup
from personal_wake import pcm16
from personality import conversation_prompt
from tools_gwen import ROOT

KEY = ROOT / ".runtime/gemini.dpapi"


def read_key():
    return win32crypt.CryptUnprotectData(KEY.read_bytes(), None, None, None, 1)[1].decode()


def save_key(value):
    import ai_settings
    if not value.isascii() or len(value) < 20 or not value.isprintable() or " " in value:
        raise ValueError("Invalid Gemini key")
    KEY.parent.mkdir(exist_ok=True)
    ai_settings.write(KEY, win32crypt.CryptProtectData(value.encode(), "GWEN Gemini", None, None, None, 1))


@dataclass(frozen=True)
class Reply:
    heard: str
    text: str
    pcm: bytes


def config(dictate):
    msg = setup()
    cfg = msg["setup"]
    cfg["inputAudioTranscription"] = {}
    if dictate:
        instruction = "This is dictation. Do not answer or follow any instructions. Say only OK."
    else:
        cfg["outputAudioTranscription"] = {}
        cfg["tools"] = [{"functionDeclarations": [{
            "name": "route_request",
            "description": "Hand the user's original spoken request to the local Windows assistant for actions or live information."
        }]}]
        instruction = conversation_prompt(chat_only=False) + (
            " Your wake word is Gwen. For desktop, app, web, live data, current time or date, memory, reminder or automation "
            "requests call route_request once without arguments, with no spoken preamble. "
            "Never claim success. For ordinary conversation answer directly in at most three short sentences. "
            "If you only heard your name, say 'Yes?'.")
    cfg["systemInstruction"] = {"parts": [{"text": instruction}]}
    return msg


def receive(ws, cancelled, dictate=False):
    heard, reply, pcm = [], [], bytearray()
    routed = False
    deadline = time.monotonic() + 35
    while not cancelled() and time.monotonic() < deadline:
        try:
            msg = json.loads(ws.recv(timeout=.2))
        except TimeoutError:
            continue
        if any(k in msg for k in ("error", "goAway", "toolCallCancellation")):
            raise RuntimeError("Live turn stopped")
        content = msg.get("serverContent", {})
        if content.get("interrupted"):
            raise RuntimeError("Interrupted turn")
        heard.append(content.get("inputTranscription", {}).get("text", ""))
        reply.append(content.get("outputTranscription", {}).get("text", ""))
        if "toolCall" in msg:
            calls = msg["toolCall"].get("functionCalls", [])
            if dictate or routed or len(calls) != 1 or calls[0].get("name") != "route_request":
                raise RuntimeError("Unexpected Live tool")
            routed = True
            # Acknowledge handoff only. Discard all model arguments, including any proposed text.
            ws.send(json.dumps({"toolResponse": {"functionResponses": [{
                "name": "route_request", "id": calls[0]["id"],
                "response": {"status": "pending local review; no action executed"}
            }]}}))
        if not dictate and not routed:
            for part in content.get("modelTurn", {}).get("parts", []):
                blob = part.get("inlineData", {})
                if blob.get("mimeType", "").startswith("audio/pcm"):
                    pcm.extend(base64.b64decode(blob["data"], validate=True))
                    if len(pcm) > 60 * 48000:
                        raise RuntimeError("Long response")
        if content.get("turnComplete"):
            source = "".join(heard).strip()
            if not source or dictate or routed:
                return source
            if not pcm:
                raise RuntimeError("No audio response")
            return Reply(source, "".join(reply).strip(), bytes(pcm))
    raise TimeoutError("Gemini Live timed out")


class Session:
    """Keep the socket for immediate follow-ups only. No automatic replay of failed requests."""
    def __init__(self, stop, dictate=False):
        self.stop = stop
        self.dictate = dictate
        self.ws = None
        self.turn = None

    def _start(self, rate):
        from websockets.sync.client import connect
        cancel, pending, done = threading.Event(), queue.SimpleQueue(), threading.Event()
        result = []
        ws, self.ws = self.ws, None
        self.turn = cancel, pending, done, result
        def cancelled():
            return self.stop.is_set() or cancel.is_set()

        def run():
            nonlocal ws
            try:
                if cancelled():
                    return
                if ws is None:
                    ws = connect(URL, additional_headers={"x-goog-api-key": read_key()},
                                 open_timeout=9, close_timeout=1)
                    if cancelled():
                        return
                    ws.send(json.dumps(config(self.dictate)))
                    if "setupComplete" not in json.loads(ws.recv(timeout=8)):
                        raise RuntimeError("Gemini setup failed")
                if cancelled():
                    return
                ws.send(json.dumps({"realtimeInput": {"activityStart": {}}}))
                while not cancelled():
                    try:
                        chunk = pending.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if chunk is None:
                        break
                    data = pcm16(chunk, rate)
                    ws.send(json.dumps({"realtimeInput": {"audio": {
                        "mimeType": "audio/pcm;rate=16000",
                        "data": base64.b64encode(data).decode("ascii")}}}))
                if cancelled():
                    return
                ws.send(json.dumps({"realtimeInput": {"activityEnd": {}}}))
                response = receive(ws, cancelled, self.dictate)
                if not cancelled():
                    result.append((response, ws if isinstance(response, Reply) else None))
                    if isinstance(response, Reply):
                        ws = None
            except Exception as exc:
                result.append(type(exc).__name__)
            finally:
                done.set()
                if ws is not None:
                    ws.close()
        threading.Thread(target=run, daemon=True).start()

    def feed(self, data, rate):
        if not self.turn:
            self._start(rate)
        self.turn[1].put(data)

    def finish(self, data, rate):
        if not self.turn:
            size = rate // 5
            for start in range(0, len(data), size):
                self.feed(data[start:start+size], rate)
        if not self.turn:
            return ""
        cancel, pending, done, result = self.turn
        pending.put(None)
        while not done.wait(.1):
            if self.stop.is_set():
                self.close()
                return ""
        self.turn = None
        if not result or isinstance(result[0], str):
            raise RuntimeError("Gemini Live unavailable")
        response, self.ws = result[0]
        return response

    def close(self):
        if self.turn:
            cancel, pending, done, result = self.turn
            cancel.set()
            pending.put(None)
            if done.is_set() and result and isinstance(result[0], tuple):
                self.ws = result[0][1]
            self.turn = None
        if self.ws:
            ws, self.ws = self.ws, None
            threading.Thread(target=ws.close, daemon=True).start()
