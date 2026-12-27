"""Phase 4.1 structured-first screen understanding, local WinRT OCR, and observation cache.

Priority order (zero screenshots / zero cloud calls whenever possible):
  1. Microsoft UFO / Windows UI Automation read-only inspection (windows_agent.inspect_window).
  2. Native Windows built-in WinRT OCR on explicitly approved in-memory window/region images.
  3. Caller falls back to opt-in Groq Qwen Vision only when structured methods cannot answer.

Privacy guarantees:
- Zero temp image files written to disk (OCR pipes bytes via stdin in memory).
- Password/sensitive controls skipped in UFO UIA.
- ObservationCache stores metadata and safe text summaries only (never images), expires after TTL,
  and invalidates on title, bounds, foreground, or display-topology changes.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
import re
import subprocess
import time
from typing import Callable

import display_manager
import windows_agent

MAX_OBSERVATIONS = 4
OBSERVATION_TTL = 120.0

_OCR_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$b64 = [Console]::In.ReadToEnd().Trim()
if (-not $b64) { throw 'Empty image input' }
$bytes = [Convert]::FromBase64String($b64)

Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataWriter, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await-Op($op, $type) {
    $m = $asTaskGeneric.MakeGenericMethod($type)
    $t = $m.Invoke($null, @($op))
    $t.Wait() | Out-Null
    return $t.Result
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    @{ ok = $false; source = 'winrt_ocr'; error = 'Windows OCR language pack unavailable.'; uncertainty = 'high' } | ConvertTo-Json -Compress
    exit 0
}

$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($stream)
$writer.WriteBytes($bytes)
Await-Op ($writer.StoreAsync()) ([uint32]) | Out-Null
Await-Op ($writer.FlushAsync()) ([bool]) | Out-Null
$writer.DetachStream() | Out-Null
$stream.Seek(0)

$decoder = Await-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await-Op ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Await-Op ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

$lines = @()
foreach ($ln in $result.Lines) {
    $minX = [double]::MaxValue; $minY = [double]::MaxValue
    $maxX = 0.0; $maxY = 0.0
    foreach ($w in $ln.Words) {
        $br = $w.BoundingRect
        if ($br.X -lt $minX) { $minX = $br.X }
        if ($br.Y -lt $minY) { $minY = $br.Y }
        if (($br.X + $br.Width) -gt $maxX) { $maxX = $br.X + $br.Width }
        if (($br.Y + $br.Height) -gt $maxY) { $maxY = $br.Y + $br.Height }
    }
    if ($minX -eq [double]::MaxValue) { $minX = 0; $minY = 0 }
    $lines += @{
        text = $ln.Text
        bounds = @([int][Math]::Round($minX), [int][Math]::Round($minY), [int][Math]::Round($maxX - $minX), [int][Math]::Round($maxY - $minY))
    }
}

$out = @{
    ok = $true
    source = 'winrt_ocr'
    language = $engine.RecognizerLanguage.LanguageTag
    text = $result.Text
    lines = $lines
    uncertainty = if ($result.Text -and $result.Text.Trim().Length -gt 0) { 'low' } else { 'high' }
}
$out | ConvertTo-Json -Depth 5 -Compress
$stream.Dispose()
"""


def local_ocr(image_bytes: bytes, cancel=None, timeout: float = 15.0) -> dict:
    """Run built-in Windows WinRT OCR purely in memory (stdin pipe, zero temp files)."""
    if cancel is not None and cancel.is_set():
        return {"ok": False, "source": "winrt_ocr", "error": "Stopped.", "uncertainty": "high"}
    if not image_bytes:
        return {"ok": False, "source": "winrt_ocr", "error": "Empty image.", "uncertainty": "high"}

    b64 = base64.b64encode(image_bytes)
    ps_exe = os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"),
        "System32",
        "WindowsPowerShell",
        "v1.0",
        "powershell.exe",
    )
    try:
        proc = subprocess.Popen(
            [ps_exe, "-NoProfile", "-NonInteractive", "-Command", _OCR_PS_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            proc.stdin.write(b64)
            proc.stdin.close()
        except OSError:
            pass
        deadline = time.monotonic() + timeout
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                proc.kill()
                proc.wait()
                return {"ok": False, "source": "winrt_ocr", "error": "Stopped.", "uncertainty": "high"}
            if time.monotonic() >= deadline:
                proc.kill()
                proc.wait()
                return {"ok": False, "source": "winrt_ocr", "error": "Local OCR timed out.", "uncertainty": "high"}
            time.sleep(0.05)
        raw_out = proc.stdout.read().decode("utf-8", errors="replace").strip()
        proc.stdout.close()
        proc.stderr.close()
        if proc.returncode != 0 or not raw_out:
            return {"ok": False, "source": "winrt_ocr", "error": "Local OCR failed.", "uncertainty": "high"}
        data = json.loads(raw_out)
        if not isinstance(data.get("lines"), list):
            data["lines"] = []
        return data
    except (OSError, ValueError, json.JSONDecodeError):
        return {"ok": False, "source": "winrt_ocr", "error": "Local OCR unavailable.", "uncertainty": "high"}


@dataclass(frozen=True)
class WindowObservation:
    hwnd: int
    pid: int
    process: str
    title: str
    bounds: tuple[int, int, int, int]
    monitor_id: str
    topology: tuple
    foreground_hwnd: int
    source: str
    summary: str
    controls_count: int
    captured_at: float


class ObservationCache:
    """In-memory, metadata-only cache of individually authorized windows with staleness checks."""

    def __init__(self, *, max_items: int = MAX_OBSERVATIONS, ttl: float = OBSERVATION_TTL):
        self._items: dict[int, WindowObservation] = {}
        self._max_items = max_items
        self._ttl = ttl

    def record(self, obs: WindowObservation) -> None:
        self._items.pop(obs.hwnd, None)
        self._items[obs.hwnd] = obs
        while len(self._items) > self._max_items:
            oldest = min(self._items, key=lambda k: self._items[k].captured_at)
            del self._items[oldest]

    def get(
        self,
        hwnd: int,
        *,
        current_title: str,
        current_bounds: tuple[int, int, int, int],
        current_topology: tuple,
        current_foreground: int | None = None,
        require_foreground: bool = False,
        now: float | None = None,
    ) -> WindowObservation | None:
        obs = self._items.get(hwnd)
        if obs is None:
            return None
        ts = time.monotonic() if now is None else now
        stale = (
            (ts - obs.captured_at) > self._ttl
            or obs.title != current_title
            or obs.bounds != current_bounds
            or obs.topology != current_topology
            or (require_foreground and current_foreground is not None and obs.foreground_hwnd != current_foreground)
        )
        if stale:
            self._items.pop(hwnd, None)
            return None
        return obs

    def active_summary(self, *, now: float | None = None) -> list[dict]:
        ts = time.monotonic() if now is None else now
        expired = [k for k, v in self._items.items() if (ts - v.captured_at) > self._ttl]
        for k in expired:
            del self._items[k]
        return [
            {
                "hwnd": v.hwnd,
                "process": v.process,
                "title": v.title,
                "source": v.source,
                "monitor_id": v.monitor_id,
                "controls_count": v.controls_count,
                "summary": v.summary,
            }
            for v in self._items.values()
        ]

    def clear(self) -> None:
        self._items.clear()


_VISUAL_ONLY_RE = re.compile(r"\b(?:color|colour|icon|image|photo|picture|chart|graph|logo|design|layout|screenshot|look\s+like)\b", re.I)
_CONTROLS_RE = re.compile(r"\b(?:button|buttons|menu|menus|control|controls|tab|tabs|ui|fields?|options?)\b", re.I)


def summarize_structured(obs: dict, question: str) -> str:
    """Format a concise plain-English reply from UFO UIA or WinRT OCR observations."""
    source_label = "UI Automation (zero screenshots)" if obs.get("source") == "ufo_uia" else "Local Windows OCR (zero cloud calls)"
    controls = obs.get("controls") or []
    text_blocks = obs.get("text_blocks") or []
    raw_text = (obs.get("text") or "").strip()

    parts = []
    if text_blocks:
        snippet = " | ".join(text_blocks[:5])
        parts.append(f"Visible text: {snippet[:600]}")
    elif raw_text:
        parts.append(f"Visible text: {raw_text[:600]}")

    if controls and (_CONTROLS_RE.search(question) or not parts):
        labels = []
        for c in controls:
            entry = f"{c['label']} ({c['role']})"
            if entry not in labels:
                labels.append(entry)
            if len(labels) >= 12:
                break
        if labels:
            parts.append("Controls: " + ", ".join(labels))

    if not parts:
        return ""
    return f"[{source_label}]\n" + "\n".join(parts)


def structured_sufficient(obs: dict, question: str) -> bool:
    """Decide whether a structured UIA observation can answer the request without vision."""
    if not obs.get("ok") or obs.get("uncertainty") != "low":
        return False
    if _VISUAL_ONLY_RE.search(question or ""):
        return False
    controls = obs.get("controls") or []
    text_blocks = obs.get("text_blocks") or []
    if _CONTROLS_RE.search(question or ""):
        return len(controls) >= 1
    return bool(text_blocks) or len(controls) >= 2


def observe_window(
    hwnd: int,
    title: str,
    process: str,
    question: str,
    *,
    cancel,
    approve_ocr: Callable[[list[str]], bool] | None = None,
    capture_fn: Callable[[int], bytes] | None = None,
    ocr_fn: Callable[[bytes, object], dict] | None = None,
    region: tuple[int, int, int, int] | None = None,
    cache: ObservationCache | None = None,
    bounds: tuple[int, int, int, int] | None = None,
    foreground_hwnd: int = 0,
) -> dict:
    """Structured-first window inspection: UFO UIA -> optional approved local WinRT OCR -> unresolved."""
    if cancel.is_set():
        return {"resolved": False, "source": "cancelled", "answer": "Stopped.", "observation": {}}

    # Step 1: Microsoft UFO UI Automation (zero screenshots, zero cloud calls)
    obs = windows_agent.inspect_window(hwnd, cancel)
    if cancel.is_set():
        return {"resolved": False, "source": "cancelled", "answer": "Stopped.", "observation": obs}

    if structured_sufficient(obs, question):
        answer = summarize_structured(obs, question)
        if answer:
            if cache is not None:
                b = tuple(obs.get("bounds") or bounds or (0, 0, 0, 0))
                topo = display_manager.topology_fingerprint()
                mon = display_manager.monitor_for_rect(b)
                cache.record(
                    WindowObservation(
                        hwnd=hwnd,
                        pid=int(obs.get("pid") or 0),
                        process=process,
                        title=title,
                        bounds=b,
                        monitor_id=mon.id if mon else "unknown",
                        topology=topo,
                        foreground_hwnd=foreground_hwnd or hwnd,
                        source="ufo_uia",
                        summary=answer[:400],
                        controls_count=len(obs.get("controls") or []),
                        captured_at=time.monotonic(),
                    )
                )
            return {"resolved": True, "source": "ufo_uia", "answer": answer, "observation": obs}

    # Step 2: Optional approved local Windows WinRT OCR (zero cloud calls, memory only)
    if approve_ocr is not None and capture_fn is not None and not _VISUAL_ONLY_RE.search(question or ""):
        scope_desc = f"region {region} of {title}" if region else f"window {title}"
        if approve_ocr([
            f"Run local Windows OCR (read-only, memory only): {scope_desc}",
            f"Question: {question}",
            "Destination: Local Windows OCR only (zero cloud transmission)",
        ]):
            if cancel.is_set():
                return {"resolved": False, "source": "cancelled", "answer": "Stopped.", "observation": obs}
            img_bytes = capture_fn(hwnd)
            if region is not None:
                import io
                from PIL import Image
                with Image.open(io.BytesIO(img_bytes)) as im:
                    x, y, w, h = region
                    crop = im.crop((max(0, x), max(0, y), min(im.width, x + w), min(im.height, y + h)))
                    buf = io.BytesIO()
                    crop.save(buf, format="JPEG", quality=85)
                    img_bytes = buf.getvalue()
            run_ocr = ocr_fn or local_ocr
            ocr_obs = run_ocr(img_bytes, cancel)
            if ocr_obs.get("ok") and ocr_obs.get("uncertainty") == "low":
                answer = summarize_structured(ocr_obs, question)
                if answer:
                    if cache is not None:
                        b = tuple(obs.get("bounds") or bounds or (0, 0, 0, 0))
                        topo = display_manager.topology_fingerprint()
                        mon = display_manager.monitor_for_rect(b)
                        cache.record(
                            WindowObservation(
                                hwnd=hwnd,
                                pid=int(obs.get("pid") or 0),
                                process=process,
                                title=title,
                                bounds=b,
                                monitor_id=mon.id if mon else "unknown",
                                topology=topo,
                                foreground_hwnd=foreground_hwnd or hwnd,
                                source="winrt_ocr",
                                summary=answer[:400],
                                controls_count=len(ocr_obs.get("lines") or []),
                                captured_at=time.monotonic(),
                            )
                        )
                    return {"resolved": True, "source": "winrt_ocr", "answer": answer, "observation": ocr_obs}
            return {"resolved": False, "source": "winrt_ocr", "answer": "", "observation": ocr_obs}

    return {"resolved": False, "source": obs.get("source", "none"), "answer": "", "observation": obs}
