"""GWEN Voice Core — Local Wake Word, Hybrid Fast Whisper STT, and Edge Neural TTS."""
from __future__ import annotations

import asyncio
from collections import deque
from functools import lru_cache
import io
import json
import logging
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import time
import wave

import requests

from tools_gwen import ROOT, clean, execute

MODEL = ROOT / ".runtime" / "vosk-model-small-en-us-0.15"
_VOICE_PREF_FILE = ROOT / ".runtime" / "tts-voice"
_STT_MODE_FILE = ROOT / ".runtime" / "stt-mode"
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

_WHISPER_REQUIRED_FILES = ("config.json", "tokenizer.json", "vocabulary.txt", "model.bin")
_SPEAK_STOP = threading.Event()
_WAKE_PREFIX_RE = re.compile(
    r"^(?:(?:hey|hi|okay|ok|yo|take|a|he|hay|haig|hake|hank)[, .-]+)?(?:gwen|gwenn|guen|wen|when|gwyn|glenn|glen|quinn|gwin|win|nguyen|greg|grant|grand|graham|grin|ben|jen|pen|ken|one|go in)\b[,.!? ]*",
    re.I,
)
_VOSK_WAKE_PHRASES = (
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
# Neutral proper-noun spelling guide ONLY (never example commands!)
_GROQ_NOUN_PROMPT = (
    "Gwen, Chrome, Spotify, YouTube, Netflix, LeetCode, Discord, IntelliJ, "
    "VS Code, Notepad, Calculator, GitHub, Maven, Gradle, Spring Boot."
)


# ---------------------------------------------------------------------------
# Voice & STT Preferences
# ---------------------------------------------------------------------------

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


def get_stt_mode() -> str:
    """'auto' uses Groq whisper-large-v3-turbo when online + local fallback; 'local' forces offline."""
    try:
        val = _STT_MODE_FILE.read_text(encoding="utf-8").strip().lower()
        if val in {"auto", "local"}:
            return val
    except OSError:
        pass
    return "auto"


def set_stt_mode(mode: str) -> str:
    val = (mode or "").strip().lower()
    if val not in {"auto", "local"}:
        raise ValueError(f"Unknown STT mode: {mode}")
    _STT_MODE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STT_MODE_FILE.write_text(val, encoding="utf-8")
    return val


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
        "hey gwen",
        "hi gwen",
        "okay gwen",
        "hey glenn",
        "hey quinn",
        "hey gwyn",
        "hey when",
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
# Audio Conditioning & Hybrid Whisper STT
# ---------------------------------------------------------------------------

def _whisper_model_ready(folder):
    try:
        return (
            all((folder / name).is_file() for name in _WHISPER_REQUIRED_FILES)
            and (folder / "model.bin").stat().st_size > 0
        )
    except OSError:
        return False


@lru_cache(maxsize=1)
def whisper():
    from faster_whisper import WhisperModel

    threads = min(6, max(3, (os.cpu_count() or 4) // 2))
    enhanced = ROOT / ".runtime/whisper-base.en"
    if _whisper_model_ready(enhanced):
        try:
            return WhisperModel(
                str(enhanced),
                device="cpu",
                compute_type="int8",
                cpu_threads=threads,
                local_files_only=True,
            )
        except Exception:
            logging.exception("Could not load Whisper base.en")
    return WhisperModel(
        str(ROOT / ".runtime/whisper"),
        device="cpu",
        compute_type="int8",
        cpu_threads=threads,
        local_files_only=True,
    )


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
        idx = np.arange(0, len(x), rate / 16000.0)
        x = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
    return x


def _pcm_float_to_wav_bytes(x) -> bytes:
    import numpy as np

    pcm16 = np.clip(x * 32767.0, -32768, 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _clean_transcript(line: str, has_wake: bool) -> str:
    text = (line or "").strip()
    if not text:
        return ""
    if has_wake:
        text = _WAKE_PREFIX_RE.sub("", text).strip()
    # Safe proper-noun & phonetic cleanup for frequent Whisper mishearings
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


def _transcribe_groq(x) -> str | None:
    """Fast cloud transcription via Groq whisper-large-v3-turbo (separate Whisper quota, ~0.3s)."""
    if get_stt_mode() == "local":
        return None
    if os.getenv("GWEN_PROVIDER", "local") == "local" or os.getenv("GWEN_TESTING") == "1":
        return None
    try:
        import ai_settings

        api_key = ai_settings.read("groq")
    except Exception:
        return None
    if not api_key:
        return None

    wav_bytes = _pcm_float_to_wav_bytes(x)
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": ("speech.wav", wav_bytes, "audio/wav")},
            data={
                "model": "whisper-large-v3-turbo",
                "language": "en",
                "temperature": "0",
                "prompt": _GROQ_NOUN_PROMPT,
                "response_format": "verbose_json",
            },
            timeout=(4, 10),
        )
        if resp.status_code != 200:
            logging.debug("Groq Whisper HTTP %s; falling back to local Whisper.", resp.status_code)
            return None
        payload = resp.json()
        segs = payload.get("segments") or []
        if segs and all(float(s.get("no_speech_prob", 0.0)) > 0.82 for s in segs):
            return ""
        text = str(payload.get("text") or "").strip()
        # Guard against rare prompt-echo hallucination on silent audio
        if text and text.lower() in _GROQ_NOUN_PROMPT.lower():
            return ""
        return text
    except Exception as exc:
        logging.debug("Groq Whisper unavailable (%s); using local Whisper.", type(exc).__name__)
        return None


def transcribe(data, rate, has_wake, *, prefer_cloud: bool | None = None):
    x = _prepare_audio(data, rate)
    if x is None:
        return ""

    # 1. Fast high-accuracy Groq whisper-large-v3-turbo when online (separate Whisper quota)
    if prefer_cloud is not False:
        cloud_text = _transcribe_groq(x)
        if cloud_text is not None:
            return _clean_transcript(cloud_text, has_wake)

    # 2. Local offline faster-whisper with Silero VAD filtering
    parts, _ = whisper().transcribe(
        x,
        language="en",
        beam_size=2,
        temperature=0,
        condition_on_previous_text=False,
        without_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 240, "threshold": 0.40},
    )
    segments = list(parts)
    if not segments or any(s.avg_logprob < -1.05 or s.no_speech_prob > 0.78 for s in segments):
        return ""
    line = " ".join(s.text.strip() for s in segments).strip()
    return _clean_transcript(line, has_wake)


# ---------------------------------------------------------------------------
# Instant Wake + Unclipped Adaptive-VAD Speech Capture Loop
# ---------------------------------------------------------------------------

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


def _partial_has_wake(partial_text: str) -> bool:
    cleaned = clean(partial_text)
    if not cleaned:
        return False
    return any(cleaned == p or cleaned.startswith(p + " ") or (" " + p) in cleaned for p in _VOSK_WAKE_PHRASES)


def listen(stop, busy, status, heard):
    for attempt in range(3):
        if stop.is_set():
            return
        try:
            import sounddevice as sd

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

            block = max(160, rate // 10)  # 100ms frames
            rec = recognizer(rate)
            wake = Wake()
            buf: queue.Queue[bytes | None] = queue.Queue(50)
            pre_roll: deque[bytes] = deque(maxlen=14)  # 1.4s pre-roll so first syllable is NEVER clipped

            # Pre-warm local Whisper only if offline/local mode; otherwise load lazily on demand
            loading: threading.Thread | None = None
            if get_stt_mode() == "local" or os.getenv("GWEN_PROVIDER", "local") == "local":
                loading = threading.Thread(target=whisper, daemon=True)
                loading.start()

            def feed(data, frames, timing, flags):
                if not buf.full():
                    buf.put(None if busy.is_set() else bytes(data))

            noise_rms = 0.0005
            ema_gain = 1.0
            capturing = False
            cap_has_wake = False
            cap_frames: list[bytes] = []
            cap_started = 0.0
            cap_heard_speech = False
            cap_last_voice = 0.0

            def _reset_capture():
                nonlocal capturing, cap_has_wake, cap_frames, cap_heard_speech
                capturing = False
                cap_has_wake = False
                cap_frames = []
                cap_heard_speech = False

            with sd.RawInputStream(
                device=dev_idx,
                samplerate=rate,
                channels=1,
                dtype="int16",
                blocksize=block,
                callback=feed,
            ):
                status("Listening for Hey Gwen")
                while not stop.is_set():
                    try:
                        data = buf.get(timeout=2.0)
                    except queue.Empty:
                        continue
                    if data is None or busy.is_set():
                        rec.Reset()
                        pre_roll.clear()
                        wake.until = 0
                        _reset_capture()
                        continue

                    now = time.monotonic()
                    rms = _frame_rms(data)
                    # Smooth EMA gain (zero frame-to-frame steps that would distort Vosk MFCCs!)
                    target_gain = min(3.0, max(1.0, 0.025 / max(rms, 0.008))) if rms > max(0.0012, noise_rms * 1.5) else ema_gain
                    ema_gain = 0.88 * ema_gain + 0.12 * target_gain
                    vosk_data = _boost_for_vosk(data, ema_gain)

                    # --- Active Unclipped Utterance Recording Mode ---
                    if capturing:
                        cap_frames.append(data)
                        speech_thresh = max(0.0022, noise_rms * 2.1)
                        if rms >= speech_thresh:
                            cap_heard_speech = True
                            cap_last_voice = now

                        elapsed = now - cap_started
                        silence_for = (now - cap_last_voice) if cap_heard_speech else elapsed
                        # Snappy 0.50s post-speech silence cutoff (350ms faster than before!)
                        done_speaking = (
                            (cap_heard_speech and silence_for >= 0.50 and elapsed >= 0.50)
                            or (not cap_heard_speech and elapsed >= 3.5)
                            or elapsed >= 12.0
                        )
                        if not done_speaking:
                            continue

                        audio = b"".join(cap_frames)
                        had_wake = cap_has_wake
                        _reset_capture()
                        rec.Reset()
                        pre_roll.clear()

                        status("Transcribing...")
                        phrase = None
                        try:
                            if loading is not None and loading.is_alive():
                                loading.join(timeout=15)
                            out = transcribe(audio, rate, had_wake)
                            phrase = out or None
                        except Exception:
                            logging.exception("Voice transcription")
                        status("Listening for Hey Gwen")

                        if not stop.is_set() and not busy.is_set():
                            if phrase is None:
                                # User probably said just "Hey Gwen" with a pause -> keep 7s follow-up window!
                                wake.until = time.monotonic() + 7.0
                                heard(None)
                            else:
                                wake.until = 0.0
                                heard(phrase)
                        continue

                    # --- Passive Offline Wake-Word Listening ---
                    pre_roll.append(data)
                    if rms < max(0.012, noise_rms * 2.0):
                        noise_rms = 0.92 * noise_rms + 0.08 * rms

                    # If inside the 7-second follow-up window after "Hey Gwen", start capture on first voice!
                    if now < wake.until:
                        if rms >= max(0.0024, noise_rms * 2.2):
                            capturing = True
                            cap_has_wake = False
                            cap_frames = list(pre_roll)
                            cap_started = now
                            cap_heard_speech = True
                            cap_last_voice = now
                            status("Listening...")
                        continue

                    # Instant wake detection via Vosk streaming partial OR final result (on soft-AGC audio!)
                    final_hit = rec.AcceptWaveform(vosk_data)
                    if final_hit:
                        raw = json.loads(rec.Result()).get("text", "")
                        if raw:
                            res = wake.parse(raw, now)
                            if res is not None:
                                if res == "":
                                    # Just "Hey Gwen" -> chime & open 7s capture window immediately
                                    rec.Reset()
                                    pre_roll.clear()
                                    if not stop.is_set() and not busy.is_set():
                                        heard(None)
                                else:
                                    # Complete one-shot utterance captured cleanly in pre_roll + current audio
                                    audio = b"".join(pre_roll)
                                    rec.Reset()
                                    pre_roll.clear()
                                    status("Transcribing...")
                                    phrase = None
                                    try:
                                        if loading is not None and loading.is_alive():
                                            loading.join(timeout=15)
                                        phrase = transcribe(audio, rate, True) or None
                                    except Exception:
                                        logging.exception("Voice transcription")
                                    status("Listening for Hey Gwen")
                                    if not stop.is_set() and not busy.is_set():
                                        if phrase is None:
                                            wake.until = time.monotonic() + 7.0
                                            heard(None)
                                        else:
                                            heard(phrase)
                    else:
                        partial = json.loads(rec.PartialResult()).get("partial", "")
                        if _partial_has_wake(partial):
                            # Triggered immediately mid-sentence! Switch to unclipped VAD capture
                            # keeping the full pre_roll (including "Hey Gwen ...") so ZERO words are lost.
                            capturing = True
                            cap_has_wake = True
                            cap_frames = list(pre_roll)
                            cap_started = now
                            cap_heard_speech = True
                            cap_last_voice = now
                            rec.Reset()
                            status("Listening...")
            return
        except Exception:
            logging.exception("Voice input")
            if attempt < 2:
                status("Reconnecting microphone...")
                stop.wait(1)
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


def _play_pcm_interruptible(pcm, sr: int) -> None:
    import sounddevice as sd

    if pcm is None or len(pcm) == 0 or _SPEAK_STOP.is_set():
        return
    step = max(256, sr // 10)  # 100ms interruptible slices
    with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as out:
        for pos in range(0, len(pcm), step):
            if _SPEAK_STOP.is_set():
                break
            out.write(pcm[pos : pos + step].reshape(-1, 1))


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

    def _emit_frames(packets):
        nonlocal out_stream, sr, played_any
        for pkt in packets:
            for frame in codec.decode(pkt):
                if _SPEAK_STOP.is_set():
                    return
                sr = int(frame.sample_rate or sr)
                arr = _frame_to_float32_mono(frame.to_ndarray())
                if len(arr) == 0:
                    continue
                if out_stream is None:
                    out_stream = sd.OutputStream(samplerate=sr, channels=1, dtype="float32")
                    out_stream.start()
                out_stream.write(arr.reshape(-1, 1))
                played_any = True
                if len(text) <= 160:
                    all_pcm.append(arr)

    try:
        comm = edge_tts.Communicate(text, voice=voice_id, rate="+8%")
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
                out_stream.stop()
                out_stream.close()
            except Exception:
                pass

    if played_any and all_pcm and not _SPEAK_STOP.is_set():
        _tts_cache_put(voice_id, text, np.concatenate(all_pcm), sr)
    return played_any or _SPEAK_STOP.is_set()


def _speak_edge_neural(text: str, voice_id: str) -> bool:
    """Play cached neural audio instantly (<20ms), or stream live from Edge Neural TTS."""
    cached = _tts_cache_get(voice_id, text)
    if cached is not None:
        pcm, sr = cached
        _play_pcm_interruptible(pcm, sr)
        return True
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(asyncio.wait_for(_edge_stream_play(text, voice_id), timeout=14.0))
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
    subprocess.run(
        [
            os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ],
        env=dict(os.environ, GWEN_RESPONSE=text),
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=True,
        timeout=20,
    )


def speak(text, busy, status):
    _SPEAK_STOP.clear()
    spoken_text = _clean_for_speech(text)
    if not spoken_text:
        busy.clear()
        return
    try:
        voice_key = get_tts_voice()
        _, voice_id = TTS_VOICES.get(voice_key, TTS_VOICES[DEFAULT_TTS_VOICE])
        spoke_ok = False
        if voice_id != "sapi":
            try:
                spoke_ok = _speak_edge_neural(spoken_text, voice_id)
            except Exception as exc:
                logging.debug("Edge Neural TTS unavailable (%s); falling back to Windows voice.", type(exc).__name__)
        if not spoke_ok and not _SPEAK_STOP.is_set():
            _speak_sapi_fallback(spoken_text)
        if not _SPEAK_STOP.is_set():
            time.sleep(0.20)
    except Exception:
        status("Speech output unavailable")
    finally:
        busy.clear()
