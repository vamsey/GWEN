"""GWEN Voice Core — Local Wake Word, Gemini Live audio, and Edge Neural TTS."""
from __future__ import annotations

import asyncio
from collections import deque
import json
import logging
import os
import queue
import re
import subprocess
import threading
import time


from gemini_turn import Session, Reply
from tools_gwen import ROOT, clean, execute

MODEL = ROOT / ".runtime" / "vosk-model-small-en-us-0.15"
_VOICE_PREF_FILE = ROOT / ".runtime" / "tts-voice"
_MIC_DEV_FILE = ROOT / ".runtime" / "mic-device"
_TTS_CACHE_MAX = 64
_TTS_CACHE: dict[tuple[str, str], tuple[object, int]] = {}
_TTS_CACHE_LOCK = threading.Lock()

TTS_VOICES: dict[str, tuple[str, str]] = {
    "ava": ("Ava Neural (Default)", "en-US-AvaNeural"),
    "emma": ("Emma Neural", "en-US-EmmaNeural"),
    "jenny": ("Jenny Neural", "en-US-JennyNeural"),
    "aria": ("Aria Neural", "en-US-AriaNeural"),
    "sapi": ("Offline Windows Voice", "sapi"),
}
DEFAULT_TTS_VOICE = "ava"

_SPEAK_STOP = threading.Event()
_SPOKEN_REPLY = ""
_INTERRUPTS = ("gwen", "hey gwen", "hey glenn", "hey quinn", "hey gwyn", "hold on", "stop talking")
_WAKE_PREFIX_RE = re.compile(
    r"^(?:gwen|(?:hey|hi|okay|ok|yo|take|a|he|hay|haig|hake|hank)[, .!?-]+"
    r"(?:gwen|gwenn|guen|wen|when|gwyn|glenn|glen|quinn|gwin|win|nguyen|greg|grant|grand|graham|grin|grim|ben|jen|pen|ken|one|go in))\b[,.!? ]*",
    re.I,
)
_VOSK_WAKE_PHRASES = (
    "gwen",
    "hey gwen",
    "hi gwen",
    "okay gwen",
    "hey guen",
    "hey gwyn",
    "hey glenn",
    "hey quinn",
    "hey when",
    "hey wen",
    "hay gwen",
)


def get_tts_voice() -> str:
    try:
        val = _VOICE_PREF_FILE.read_text(encoding="utf-8").strip().lower()
        if val in TTS_VOICES:
            return val
    except OSError:
        pass
    return DEFAULT_TTS_VOICE


def set_tts_voice(voice_key: str) -> str:
    key = (voice_key or "").strip().lower()
    if key not in TTS_VOICES:
        raise ValueError(f"Unknown voice: {voice_key}")
    _VOICE_PREF_FILE.parent.mkdir(parents=True, exist_ok=True)
    _VOICE_PREF_FILE.write_text(key, encoding="utf-8")
    return key


def list_input_devices() -> list[tuple[int, str]]:
    """Return deduplicated (device_index, clean_name) for real Windows microphones."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        # Prefer MME/DirectSound/WASAPI user-friendly entries (skip WDM-KS raw driver names)
        seen: set[str] = set()
        out: list[tuple[int, str]] = []
        for idx, d in enumerate(devices):
            if d.get("max_input_channels", 0) <= 0:
                continue
            api_name = str(hostapis[d["hostapi"]].get("name", "")) if d.get("hostapi") is not None else ""
            if "WDM-KS" in api_name:
                continue
            name = re.sub(r"\s+", " ", str(d.get("name", ""))).strip()
            if not name or name.startswith(("Microsoft Sound Mapper", "Primary Sound Capture", "Stereo Mix")):
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            out.append((idx, name))
        return out
    except Exception:
        return []


def get_mic_device() -> str:
    """Return preferred mic device name, or '' for Windows default."""
    try:
        return _MIC_DEV_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def set_mic_device(name: str) -> str:
    val = (name or "").strip()
    _MIC_DEV_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not val:
        _MIC_DEV_FILE.unlink(missing_ok=True)
    else:
        _MIC_DEV_FILE.write_text(val, encoding="utf-8")
    return val


def _resolve_input_device_index() -> int | None:
    pref = get_mic_device()
    if not pref:
        return None
    low = pref.casefold()
    for idx, name in list_input_devices():
        if name.casefold() == low or low in name.casefold():
            return idx
    return None


# ---------------------------------------------------------------------------
# Local Wake-Word Recognizer (100% Offline Vosk)
# ---------------------------------------------------------------------------

def recognizer(rate):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(MODEL))
    grammar = [
        "gwen",
        "hey gwen",
        "hi gwen",
        "okay gwen",
        "hey glenn",
        "hey quinn",
        "hey gwyn",
        "hey when",
        "hold on",
        "stop talking",
        "open settings notepad note pad calculator spotify chrome file explorer",
        "open wallpaper themes you tube visual studio code paint",
        "change my wallpaper",
        "what time is it",
        "what apps are open",
        "switch to chrome",
        "is file explorer open",
        "hello",
        "play after hours by the weekend",
        "[unk]",
    ]
    rec = KaldiRecognizer(model, rate, json.dumps(grammar))
    rec.SetWords(True)
    return rec


def _strip_vosk_wake(text: str) -> tuple[bool, str]:
    cleaned = clean(text)
    for phrase in _VOSK_WAKE_PHRASES:
        if cleaned == phrase:
            return True, ""
        if cleaned.startswith(phrase + " "):
            return True, cleaned[len(phrase):].strip()
    return False, cleaned


class Wake:
    until = 0.0

    def parse(self, text, now):
        has_wake, rest = _strip_vosk_wake(text)
        if has_wake:
            if not rest:
                self.until = now + 7
                return ""
            self.until = 0
            return rest
        if now >= self.until:
            return None
        self.until = 0
        return rest


# ---------------------------------------------------------------------------
# Audio conditioning

def _prepare_audio(data: bytes, rate: int):
    """Convert raw int16 mono PCM -> conditioned 16kHz float32 audio (DC removal + safe gain)."""
    import numpy as np

    x = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
    if x.size < int(0.25 * rate):
        return None
    # Remove DC bias from laptop microphones
    x = x - float(np.mean(x))
    peak = float(np.max(np.abs(x)))
    rms = float(np.sqrt(np.mean(x * x)))
    if peak < 0.002 or rms < 0.0003:
        return None
    # Gently normalize quiet laptop/earphone mic speech without amplifying pure room hiss
    if peak < 0.72:
        gain = min(14.0, 0.82 / peak)
        x = np.clip(x * gain, -1.0, 1.0)
    if rate != 16000:
        # Filter before downsampling so high-frequency noise cannot fold into speech.
        import av
        frame = av.AudioFrame.from_ndarray(x.reshape(1, -1), format="flt", layout="mono")
        frame.sample_rate = rate
        converter = av.AudioResampler(format="flt", layout="mono", rate=16000)
        frames = converter.resample(frame) + converter.resample(None)
        x = np.concatenate([part.to_ndarray().ravel() for part in frames])
    return x


def _clean_transcript(line: str, has_wake: bool) -> str:
    text = (line or "").strip()
    if not text:
        return ""
    if has_wake:
        # The headset can render a confirmed "Gwen" as "When," or "Go and".
        # Restrict these ambiguous forms to a following command or question.
        text = re.sub(
            r"^(?:when[,!.?]\s+|go and[, ]+)(?=(?:what|who|where|why|how|open|launch|"
            r"start|set|play|pause|close|search|show|turn|check|minimize|switch)\b)",
            "", text, flags=re.I,
        )
        # Only strip aliases after a greeting. "When is ..." and "Greg" can be real content.
        text = _WAKE_PREFIX_RE.sub("", text).strip()
    # Normalize common app names in commands only.
    replacements = (
        (r"\b(?:spatifia|spotifiy|spotty\s*fi|patifi)\b", "Spotify"),
        (r"\bopens\s+Spotify\b", "open Spotify"),
        (r"\b(?:krome|crome)\b", "Chrome"),
        (r"\bleet\s+code\b", "LeetCode"),
        (r"\byou\s+tube\b", "YouTube"),
        (r"\bnet\s+flicks\b", "Netflix"),
        (r"\bintelli\s*j\b", "IntelliJ"),
        (r"\bv\s*s\s*code\b", "VS Code"),
        (r"\bnote\s+pad\b", "Notepad"),
        (r"\bdis\s+cord\b", "Discord"),
    )
    for pat, repl in replacements:
        text = re.sub(pat, repl, text, flags=re.I)
    text = re.sub(r"^you (?=open |launch |start )", "", text.strip(), flags=re.I)
    return text.strip(" ,.-")


class UnaddressedSpeech(Exception):
    """Local detector fired, but the independent transcript did not address GWEN."""


def transcribe(data, rate, has_wake, *, dictate=False, session=None, cancelled=None):
    live = session or Session(cancelled or threading.Event(), dictate=dictate)
    try:
        response = live.finish(data, rate)
        if dictate:
            return response
        source = response.heard if isinstance(response, Reply) else response
        if has_wake and not re.match(
            r"^(?:(?:hey|hi|okay|ok|yo)[, .!?-]+)?(?:gwen|gwenn|guen|gwyn|gwin)\b",
            source.strip(), re.I,
        ):
            # No reply, action or follow-up for unrelated speech or an empty transcript.
            raise UnaddressedSpeech
        if isinstance(response, Reply):
            user = _clean_transcript(response.heard, has_wake)
            return Reply(user, response.text, response.pcm) if user else ""
        return _clean_transcript(response, has_wake)
    finally:
        if session is None:
            live.close()


def _frame_rms(chunk: bytes) -> float:
    import numpy as np

    if not chunk:
        return 0.0
    arr = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768.0
    if arr.size == 0:
        return 0.0
    arr = arr - float(np.mean(arr))
    return float(np.sqrt(np.mean(arr * arr)))


def _boost_for_vosk(chunk: bytes, gain: float) -> bytes:
    """Apply soft AGC gain (1.0..4.5x) to quiet mic frames so Vosk hears normal speaking volume."""
    if gain <= 1.05 or not chunk:
        return chunk
    import numpy as np

    arr = np.frombuffer(chunk, dtype="<i2").astype(np.float32)
    arr = arr - float(np.mean(arr))
    boosted = np.clip(arr * gain, -32767.0, 32767.0).astype("<i2")
    return boosted.tobytes()


class _LiveSileroVAD:
    """Stateful streaming neural Silero VAD via a standalone ONNX model (zero PyTorch).

    Distinguishes real human speech from keyboard clicks, fan noise, and quiet syllable dips.
    Gracefully falls back to adaptive RMS energy if ONNX Silero VAD cannot be loaded.
    """

    def __init__(self) -> None:
        self._session = None
        self.kind = "energy"
        try:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.inter_op_num_threads = opts.intra_op_num_threads = 1
            self._session = ort.InferenceSession(str(ROOT / ".runtime/silero_vad_v6.onnx"),
                                                 opts, providers=["CPUExecutionProvider"])
            self.kind = "silero"
        except Exception as exc:
            logging.debug("Live Silero VAD unavailable (%s); using adaptive RMS.", type(exc).__name__)
        self.reset()

    def reset(self) -> None:
        import numpy as np

        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, 64), dtype=np.float32)
        self._buf = np.empty(0, dtype=np.float32)

    def prob(self, chunk: bytes, rate: int, *, rms: float = 0.0, noise_rms: float = 0.001) -> float:
        """Return max speech probability in [0.0, 1.0] for one raw int16 PCM chunk."""
        if not chunk:
            return 0.0
        if self._session is None:
            return 1.0 if rms >= max(0.0022, noise_rms * 2.1) else 0.0
        import numpy as np

        x = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768.0
        if x.size == 0:
            return 0.0
        x = x - float(np.mean(x))
        if rate != 16000:
            idx = np.arange(0, len(x), rate / 16000.0)
            x = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
        self._buf = np.concatenate([self._buf, x])
        best = 0.0
        while len(self._buf) >= 512:
            win = self._buf[:512]
            self._buf = self._buf[512:]
            inp = np.concatenate([self._ctx[0], win]).reshape(1, 576)
            self._ctx = win[-64:].reshape(1, 64)
            out, self._h, self._c = self._session.run(
                None, {"input": inp, "h": self._h, "c": self._c}
            )
            p = float(out.ravel()[0])
            if p > best:
                best = p
        return best


def _trim_trailing_silence(frames: list[bytes], silence_frames: int, *, pad_frames: int = 2) -> bytes:
    """Keep a short pause at the end of a captured phrase."""
    if not frames:
        return b""
    drop = max(0, int(silence_frames) - max(0, int(pad_frames)))
    keep = len(frames) - drop
    return b"".join(frames[:keep] if keep > 0 else frames)


def _partial_has_wake(partial_text: str) -> bool:
    cleaned = clean(partial_text)
    if not cleaned:
        return False
    return _strip_vosk_wake(cleaned)[0]


def _input_settings(sd):
    dev_idx = _resolve_input_device_index()
    # Always prefer the mic's native default_samplerate (44100/48000Hz):
    # Bluetooth headsets (like realme Buds T310) often deliver near-zero silence
    # when forced to 16000Hz through Windows MME, while native rate delivers full audio.
    dev_info = sd.query_devices(dev_idx if dev_idx is not None else sd.default.device[0], kind="input")
    native_rate = int(dev_info.get("default_samplerate") or 16000)
    rate = native_rate
    try:
        sd.check_input_settings(device=dev_idx, samplerate=rate, channels=1, dtype="int16")
    except sd.PortAudioError:
        rate = 16000
        sd.check_input_settings(device=dev_idx, samplerate=rate, channels=1, dtype="int16")

    return dev_idx, rate


class Dictation:
    """One user-delimited recording. Never routes a command or saves microphone audio."""
    def __init__(self):
        self.done = threading.Event()
        self.cancelled = threading.Event()

    def cancel(self):
        self.cancelled.set()
        self.done.set()

    def record(self, status, limit=120):
        import sounddevice as sd

        device, rate = _input_settings(sd)
        block = rate // 20
        frames = []
        with sd.RawInputStream(device=device, samplerate=rate, channels=1,
                               dtype="int16", blocksize=block) as stream:
            status("Recording")
            while not self.done.is_set() and len(frames) < 20 * limit:
                data, overflow = stream.read(block)
                if overflow:
                    raise RuntimeError("Audio dropped. Please dictate again.")
                frames.append(bytes(data))
                if len(frames) % 20 == 0:
                    status(f"Recording {len(frames)//20}s / {limit}s")
        if self.cancelled.is_set():
            return ""
        status("Transcribing")
        if self.cancelled.is_set():
            return ""
        text = transcribe(b"".join(frames), rate, False, dictate=True, cancelled=self.cancelled)
        return "" if self.cancelled.is_set() else text


class FollowUp:
    """One opportunity to speak after a hands-free reply, tied to the initiating turn."""
    def __init__(self):
        self._lock = threading.Lock()
        self.token = object()
        self.until = 0.0

    def cancel(self, expected=None):
        with self._lock:
            if expected is not None and self.token is not expected:
                return False
            self.token = object()
            self.until = 0.0
            return True

    def arm(self, token):
        with self._lock:
            if token is self.token:
                self.until = time.monotonic() + 8.0

    def pending(self, now):
        with self._lock:
            return self.token if now < self.until else None


def _follow_up_text(text):
    # Repeating the wake word is optional. Never treat a dismissal as a desktop task.
    text = re.sub(r"^(?:gwen|(?:hey|hi|okay|ok)[, .!?-]+(?:gwen|greg|graham|glenn|quinn))\b[,.!? ]*",
                  "", text or "", flags=re.I).strip()
    if re.fullmatch(r"(?:stop listening|go to sleep gwen|thanks|thank you|that's all|that is all|"
                    r"ok(?:ay+)?|never mind|nevermind|bye|goodbye)(?:[, ]+gwen)?[.!?]*", text, re.I):
        return ""
    return text


def _interrupt_requested(rec, data, reply):
    """Local-only playback control. Never route overlapping speech as a command."""
    if rec.AcceptWaveform(data):
        words = json.loads(rec.Result()).get("text", "")
    else:
        words = json.loads(rec.PartialResult()).get("partial", "")
    if not words:
        return False
    heard = " " + clean(words) + " "
    spoken = " " + re.sub(r"[^a-z]+", " ", reply.lower()).strip() + " "
    for phrase in _INTERRUPTS:
        if f" {phrase} " not in heard:
            continue
        if phrase == "gwen" and not heard.startswith(" gwen "):
            continue
        if phrase.startswith("hey ") and any(f" {p} " in spoken for p in _VOSK_WAKE_PHRASES):
            continue
        if f" {phrase} " not in spoken:
            return True
    return False


def listen(stop, busy, status, heard, follow_up=None):
    for attempt in range(3):
        if stop.is_set():
            return
        session = Session(stop)
        try:
            import sounddevice as sd

            dev_idx, rate = _input_settings(sd)
            block = max(160, rate // 10)  # 100ms frames
            rec = recognizer(rate)
            import personal_wake
            personal = personal_wake.load()
            vad = _LiveSileroVAD()
            wake = Wake()
            buf = queue.Queue(50)
            pre_roll: deque[bytes] = deque(maxlen=14)  # 1.4s pre-roll so first syllable is NEVER clipped

            # Keep only this Vosk utterance for delayed final detections.
            utterance = deque(maxlen=300)

            def feed(data, frames, timing, flags):
                if not buf.full():
                    buf.put((busy.is_set(), bytes(data)))

            playback = interrupted = False
            noise_rms = 0.0005
            ema_gain = 1.0
            capturing = False
            cap_has_wake = False
            cap_frames: list[bytes] = []
            cap_started = 0.0
            cap_heard_speech = False
            cap_last_voice = 0.0
            cap_voiced = 0
            cap_silence_frames = 0
            conversation = None
            voice_frames = 0
            awaiting_playback = 0.0

            def _reset_capture():
                nonlocal capturing, cap_has_wake, cap_frames, cap_heard_speech
                nonlocal cap_voiced, cap_silence_frames
                capturing = False
                cap_has_wake = False
                cap_frames = []
                cap_heard_speech = False
                cap_voiced = 0
                cap_silence_frames = 0
                if session.turn:
                    session.close()
                vad.reset()

            with sd.RawInputStream(
                device=dev_idx,
                samplerate=rate,
                channels=1,
                dtype="int16",
                blocksize=block,
                callback=feed,
            ):
                status("Listening for Gwen")
                while not stop.is_set():
                    try:
                        during_reply, data = buf.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if during_reply or busy.is_set():
                        awaiting_playback = 0.0
                        if not playback:
                            playback = True
                            interrupted = False
                            conversation = None
                            rec.Reset()
                            utterance.clear()
                            pre_roll.clear()
                            wake.until = 0
                            _reset_capture()
                        if (during_reply and busy.is_set() and not _SPEAK_STOP.is_set()
                                and _interrupt_requested(rec, _boost_for_vosk(data, ema_gain), _SPOKEN_REPLY)):
                            interrupted = True
                            stop_speaking()
                        continue
                    if playback:
                        playback = False
                        rec.Reset()
                        if interrupted:
                            if follow_up is not None:
                                follow_up.cancel()
                            wake.until = time.monotonic() + 7.0
                            status("Listening...")
                            heard("")

                    now = time.monotonic()
                    if wake.until and now >= wake.until and not capturing:
                        wake.until = 0
                        status("Listening for Gwen")
                    if follow_up is not None:
                        pending = follow_up.pending(now)
                        if conversation is not None and (
                            conversation is not follow_up.token or (not capturing and pending is None)
                        ):
                            conversation = None
                            _reset_capture()
                            pre_roll.clear()
                            rec.Reset()
                            status("Listening for Gwen")
                        if conversation is None and pending is not None:
                            conversation = pending
                            voice_frames = 0
                            wake.until = 0
                            _reset_capture()
                            pre_roll.clear()
                            utterance.clear()
                            rec.Reset()
                            status("Listening for follow-up")
                    rms = _frame_rms(data)
                    # Smooth EMA gain (zero frame-to-frame steps that would distort Vosk MFCCs!)
                    target_gain = min(3.0, max(1.0, 0.025 / max(rms, 0.008))) if rms > max(0.0012, noise_rms * 1.5) else ema_gain
                    ema_gain = 0.88 * ema_gain + 0.12 * target_gain
                    vosk_data = _boost_for_vosk(data, ema_gain)

                    # Stream only an activated utterance. Passive frames stay local.
                    if capturing:
                        if not session.turn:
                            session.feed(b"".join(cap_frames), rate)
                        session.feed(data, rate)
                        cap_frames.append(data)
                        speech_prob = vad.prob(vosk_data, rate, rms=rms, noise_rms=noise_rms)
                        strong_energy = rms >= max(0.018, noise_rms * 5.0)
                        is_voiced = (
                            (speech_prob >= 0.34 or strong_energy)
                            if vad.kind == "silero"
                            else (rms >= max(0.0022, noise_rms * 2.1))
                        )
                        if is_voiced:
                            cap_heard_speech = True
                            cap_last_voice = now
                            cap_voiced += 1
                            cap_silence_frames = 0
                        else:
                            cap_silence_frames += 1

                        elapsed = now - cap_started
                        silence_for = (now - cap_last_voice) if cap_heard_speech else elapsed
                        # Short-utterance grace: brief phrases (<1.2s voiced) get 1.05s pause tolerance;
                        # complete commands (>1.2s voiced) finish crisply at 0.80s of neural silence.
                        silence_limit = 1.05 if cap_voiced < 12 else 0.80

                        done_speaking = (
                            # A floating point boundary (e.g. 3.0 - 2.2) must not cost another 100 ms frame.
                            (cap_heard_speech and silence_for + 1e-6 >= silence_limit and elapsed >= 0.50)
                            or (not cap_heard_speech and elapsed >= 3.5)
                            or elapsed >= 30.0
                        )
                        if not done_speaking:
                            continue

                        audio = _trim_trailing_silence(cap_frames, cap_silence_frames, pad_frames=2)
                        had_wake = cap_has_wake
                        capturing = False
                        cap_has_wake = False
                        cap_frames = []
                        cap_heard_speech = False
                        cap_voiced = 0
                        cap_silence_frames = 0
                        vad.reset()
                        rec.Reset()
                        utterance.clear()
                        pre_roll.clear()

                        status("Transcribing...")
                        phrase = None
                        if conversation is not None and (
                            stop.is_set() or conversation is not follow_up.token
                        ):
                            session.close()
                            continue
                        try:
                            phrase = transcribe(audio, rate, had_wake, session=session) or None
                            if isinstance(phrase, Reply):
                                awaiting_playback = time.monotonic() + 1
                        except UnaddressedSpeech:
                            session.close()
                            wake.until = 0
                            status("Listening for Gwen")
                            continue
                        except Exception:
                            session.close()
                            if conversation is not None:
                                follow_up.cancel(conversation)
                                conversation = None
                            status("Gemini Live failed - check key or connection")
                            continue
                        status("Listening for Gwen")

                        if conversation is not None:
                            current = follow_up.cancel(conversation)
                            conversation = None
                            if current:
                                if isinstance(phrase, Reply):
                                    if not _follow_up_text(phrase.heard):
                                        session.close()
                                        continue
                                else:
                                    phrase = _follow_up_text(phrase)
                                if phrase and not stop.is_set() and not busy.is_set():
                                    heard(phrase)
                            continue
                        if not stop.is_set() and not busy.is_set():
                            if phrase is None:
                                # User probably said just "Gwen" with a pause -> keep 7s follow-up window!
                                wake.until = time.monotonic() + 7.0
                                heard("" if had_wake else None)
                            else:
                                wake.until = 0.0
                                heard(phrase)
                        continue

                    # Retain conversational context only during the explicit follow-up window.
                    if conversation is None and session.ws is not None and now >= awaiting_playback:
                        session.close()
                    # --- Passive Offline Wake-Word Listening ---
                    pre_roll.append(data)
                    if conversation is not None:
                        # Neural Silero VAD rejects keyboard clicks & coughs during the 8s follow-up window;
                        # sustained strong energy (2+ frames) acts as a safety net for muffled Bluetooth HFP mics.
                        p_fu = vad.prob(vosk_data, rate, rms=rms, noise_rms=noise_rms)
                        voiced_now = (
                            (p_fu >= 0.42 or rms >= max(0.018, noise_rms * 5.0))
                            if vad.kind == "silero"
                            else (rms >= max(0.0024, noise_rms * 2.2))
                        )
                        voice_frames = voice_frames + 1 if voiced_now else 0
                        if voice_frames >= 2:
                            capturing = True
                            cap_has_wake = False
                            cap_frames = list(pre_roll)
                            cap_started = cap_last_voice = now
                            cap_heard_speech = True
                            cap_voiced = 2
                            cap_silence_frames = 0
                            status("Listening...")
                        continue
                    if rms < max(0.012, noise_rms * 2.0):
                        noise_rms = 0.92 * noise_rms + 0.08 * rms

                    # If inside the 7-second follow-up window after "Gwen", start capture on neural speech!
                    if now < wake.until:
                        p_wk = vad.prob(vosk_data, rate, rms=rms, noise_rms=noise_rms)
                        if (
                            (p_wk >= 0.42 or rms >= max(0.018, noise_rms * 5.0))
                            if vad.kind == "silero"
                            else (rms >= max(0.0024, noise_rms * 2.2))
                        ):
                            capturing = True
                            cap_has_wake = False
                            cap_frames = list(pre_roll)
                            cap_started = now
                            cap_heard_speech = True
                            cap_last_voice = now
                            cap_voiced = 1
                            cap_silence_frames = 0
                            status("Listening...")
                        continue

                    # Instant wake detection via Vosk streaming partial OR final result (on soft-AGC audio!)
                    if utterance or rms >= max(0.0012, noise_rms * 1.5):
                        if not utterance:
                            utterance.extend(pre_roll)
                        else:
                            utterance.append(data)
                    final_hit = rec.AcceptWaveform(vosk_data)
                    if final_hit:
                        result = json.loads(rec.Result())
                        raw = result.get("text", "")
                        words = result.get("result") or []
                        # Exclude unrelated background audio before the detected wake phrase.
                        duration = words[-1]["end"] - words[0]["start"] if words else 0
                        keep = int(duration * 10) + 14
                        final_audio = list(utterance or pre_roll)[-keep:]
                        utterance.clear()
                        pre_roll.clear()
                        if raw:
                            res = wake.parse(raw, now)
                            if res is not None:
                                # Verify even a standalone wake word before opening the next turn.
                                rec.Reset()
                                wake.until = 0
                                status("Transcribing...")
                                try:
                                    phrase = transcribe(b"".join(final_audio), rate, True, session=session)
                                except UnaddressedSpeech:
                                    session.close()
                                    status("Listening for Gwen")
                                    continue
                                except Exception:
                                    session.close()
                                    status("Gemini Live failed - check key or connection")
                                    continue
                                status("Listening for Gwen")
                                if not stop.is_set() and not busy.is_set():
                                    if isinstance(phrase, Reply):
                                        awaiting_playback = time.monotonic() + 1
                                    if not phrase:
                                        wake.until = time.monotonic() + 7.0
                                    heard(phrase)
                    else:
                        partial = json.loads(rec.PartialResult()).get("partial", "")
                        if _partial_has_wake(partial) or (
                            personal is not None and len(pre_roll) >= 4
                            and rms >= max(.0015, noise_rms * 1.6)
                            and personal.heard(pre_roll, rate)
                        ):
                            # Keep the beginning of the wake phrase for command cleanup.
                            capturing = True
                            cap_has_wake = True
                            cap_frames = list(pre_roll)
                            cap_started = now
                            cap_heard_speech = True
                            cap_last_voice = now
                            cap_voiced = 1
                            cap_silence_frames = 0
                            vad.reset()
                            rec.Reset()
                            status("Listening...")
            return
        except Exception:
            logging.exception("Voice input")
            if attempt < 2:
                status("Reconnecting microphone...")
                stop.wait(1)
        finally:
            session.close()
    status("Mic unavailable - Click to retry")


# ---------------------------------------------------------------------------
# Neural Female TTS (Microsoft Edge Neural TTS -> In-Memory PyAV -> Sounddevice)
# with Instant Interrupt + Offline Windows SAPI Fallback
# ---------------------------------------------------------------------------

def stop_speaking() -> None:
    """Immediately interrupt active neural TTS playback."""
    _SPEAK_STOP.set()


def _clean_for_speech(text: str) -> str:
    """Turn chat/tool replies into crisp, natural spoken text (no raw URLs or markdown)."""
    t = (text or "").strip()
    if not t:
        return ""
    # Drop raw "Visited (N): https://..." footer lines when speaking
    lines = [ln for ln in t.splitlines() if not re.match(r"^\s*(?:Visited|Opened in browser)\b", ln, re.I)]
    t = " ".join(lines).strip() or t
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[`*_#>\[\]]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 420:
        cut = t[:420].rsplit(".", 1)[0].strip()
        t = (cut + ".") if len(cut) > 60 else (t[:400].rsplit(" ", 1)[0] + "...")
    return t


def _tts_cache_get(voice_id: str, text: str):
    key = (voice_id, text)
    with _TTS_CACHE_LOCK:
        return _TTS_CACHE.get(key)


def _tts_cache_put(voice_id: str, text: str, pcm, sr: int) -> None:
    if len(text) > 160 or pcm is None or len(pcm) == 0:
        return
    key = (voice_id, text)
    with _TTS_CACHE_LOCK:
        if len(_TTS_CACHE) >= _TTS_CACHE_MAX and key not in _TTS_CACHE:
            _TTS_CACHE.pop(next(iter(_TTS_CACHE)))
        _TTS_CACHE[key] = (pcm, sr)


def _fade_out_tail(chunk, sr: int):
    """Apply a smooth 50ms linear fade-out ramp so interrupting TTS never pops or clicks."""
    import numpy as np

    if chunk is None or len(chunk) == 0:
        return None
    fade_n = min(len(chunk), max(64, int(sr * 0.05)))
    ramp = np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    return (np.asarray(chunk[:fade_n], dtype=np.float32) * ramp).reshape(-1, 1)


def _play_pcm_interruptible(pcm, sr: int) -> None:
    import sounddevice as sd

    if pcm is None or len(pcm) == 0 or _SPEAK_STOP.is_set():
        return
    step = max(256, sr // 20)  # 50ms interruptible slices for snappy fade-out barge-in
    with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as out:
        for pos in range(0, len(pcm), step):
            chunk = pcm[pos : pos + step]
            if _SPEAK_STOP.is_set():
                tail = _fade_out_tail(chunk, sr)
                if tail is not None:
                    out.write(tail)
                break
            out.write(chunk.reshape(-1, 1))


def _frame_to_float32_mono(arr):
    """Safely convert any PyAV audio frame ndarray (s16p/s32p/fltp) into normalized [-0.95, 0.95] float32 mono."""
    import numpy as np

    a = np.asarray(arr)
    # Normalize integer PCM BEFORE any floating-point mean() promotion!
    if np.issubdtype(a.dtype, np.integer):
        info = np.iinfo(a.dtype)
        scale = float(max(abs(info.min), info.max)) or 32768.0
        a = a.astype(np.float32) / scale
    else:
        a = a.astype(np.float32)
    if a.ndim == 2:
        a = a.mean(axis=0) if a.shape[0] <= 8 else a.mean(axis=1)
    return np.clip(a.astype(np.float32), -0.95, 0.95)


async def _edge_stream_play(text: str, voice_id: str) -> bool:
    """Stream MP3 chunks from Edge Neural TTS and begin playing on the very first audio frame."""
    import av
    import edge_tts
    import numpy as np
    import sounddevice as sd

    codec = av.CodecContext.create("mp3", "r")
    out_stream = None
    sr = 24000
    all_pcm = []
    played_any = False

    faded_out = False

    def _emit_frames(packets):
        nonlocal out_stream, sr, played_any, faded_out
        for pkt in packets:
            for frame in codec.decode(pkt):
                sr = int(frame.sample_rate or sr)
                arr = _frame_to_float32_mono(frame.to_ndarray())
                if len(arr) == 0:
                    continue
                if _SPEAK_STOP.is_set():
                    if out_stream is not None and not faded_out:
                        tail = _fade_out_tail(arr, sr)
                        if tail is not None:
                            out_stream.write(tail)
                        faded_out = True
                    return
                if out_stream is None:
                    out_stream = sd.OutputStream(samplerate=sr, channels=1, dtype="float32")
                    out_stream.start()
                step = max(256, sr // 20)  # 50ms sub-chunks for smooth <=50ms fade-out on interrupt
                for pos in range(0, len(arr), step):
                    sub = arr[pos : pos + step]
                    if _SPEAK_STOP.is_set():
                        if not faded_out:
                            tail = _fade_out_tail(sub, sr)
                            if tail is not None:
                                out_stream.write(tail)
                            faded_out = True
                        return
                    out_stream.write(sub.reshape(-1, 1))
                played_any = True
                if len(text) <= 160:
                    all_pcm.append(arr)

    try:
        # Bound stalled network reads without timing out healthy audio playback.
        comm = edge_tts.Communicate(text, voice=voice_id, rate="+8%",
                                    connect_timeout=8, receive_timeout=14)
        async for chunk in comm.stream():
            if _SPEAK_STOP.is_set():
                return True
            if chunk.get("type") == "audio":
                _emit_frames(codec.parse(chunk["data"]))
        if not _SPEAK_STOP.is_set():
            _emit_frames(codec.parse(None))
    finally:
        if out_stream is not None:
            try:
                if _SPEAK_STOP.is_set() and not faded_out:
                    out_stream.abort()
                else:
                    out_stream.stop()
                out_stream.close()
            except Exception:
                pass

    if played_any and all_pcm and not _SPEAK_STOP.is_set():
        _tts_cache_put(voice_id, text, np.concatenate(all_pcm), sr)
    return played_any or _SPEAK_STOP.is_set()


async def _interruptible_edge(text, voice_id):
    # A network stream may be waiting for its next chunk when the user interrupts.
    task = asyncio.create_task(_edge_stream_play(text, voice_id))
    try:
        while not task.done():
            if _SPEAK_STOP.is_set():
                return True
            await asyncio.wait([task], timeout=0.05)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _speak_edge_neural(text: str, voice_id: str) -> bool:
    """Play cached neural audio instantly (<20ms), or stream live from Edge Neural TTS."""
    cached = _tts_cache_get(voice_id, text)
    if cached is not None:
        pcm, sr = cached
        _play_pcm_interruptible(pcm, sr)
        return True
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_interruptible_edge(text, voice_id))
    finally:
        loop.close()


def _speak_sapi_fallback(text: str) -> None:
    script = """
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Speech
    $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female)
    $s.Speak($env:GWEN_RESPONSE)
    $s.Dispose()
    """
    with subprocess.Popen(
        [
            os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ],
        env=dict(os.environ, GWEN_RESPONSE=text),
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as player:
        deadline = time.monotonic() + 20
        while player.poll() is None:
            if _SPEAK_STOP.wait(0.05):
                player.terminate()
                return
            if time.monotonic() >= deadline:
                player.terminate()
                raise TimeoutError("SAPI playback timed out")
        if player.returncode:
            raise RuntimeError("SAPI playback failed")


def speak(text, busy, status, *, native_audio=None, muted=None):
    global _SPOKEN_REPLY
    _SPEAK_STOP.clear()
    if muted is not None and muted.is_set():
        busy.clear()
        return False
    spoken_text = text if native_audio else _clean_for_speech(text)
    _SPOKEN_REPLY = spoken_text
    if not spoken_text:
        busy.clear()
        return False
    try:
        if native_audio:
            import numpy as np
            pcm = np.frombuffer(native_audio, dtype="<i2").astype(np.float32) / 32768
            _play_pcm_interruptible(pcm, 24000)
            return not _SPEAK_STOP.is_set()
        voice_key = get_tts_voice()
        _, voice_id = TTS_VOICES.get(voice_key, TTS_VOICES[DEFAULT_TTS_VOICE])
        # A stream failure may follow audible playback. Never repeat it with another voice.
        if voice_id == "sapi":
            _speak_sapi_fallback(spoken_text)
        elif not _speak_edge_neural(spoken_text, voice_id):
            return False
        if not _SPEAK_STOP.is_set():
            time.sleep(0.20)
        return not _SPEAK_STOP.is_set()
    except Exception as exc:
        logging.warning("Speech output stopped (%s). Text retained.", type(exc).__name__)
        return False
    finally:
        _SPOKEN_REPLY = ""
        busy.clear()
