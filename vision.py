"""Phase 4 opt-in, read-only single-window vision for GWEN.

Security & privacy contract:
- Disabled by default; requires explicit opt-in (.runtime/vision.enabled).
- Captures a single user-approved window in memory only (never written to disk).
- Blocks password managers, incognito/private browsers, auth/banking/secret windows, and GWEN itself.
- Discloses exact window title, question, and destination provider/model in ReviewDialog before capture.
- Never falls back silently from offline to a cloud provider.
- Strictly read-only: describes/explains visible content without clicking or typing.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
from approval import RequiredReview
import logging
import os
import re
import time
from typing import Callable

import requests

import ai_settings
from app_registry import APP_ALIASES, MANAGED_PROCESSES, PRODUCT_LABELS, ROOT, canonical_app
import display_manager
import screen_context
from tools_gwen import normalize

OPT_IN = ROOT / ".runtime/vision.enabled"
MAX_IMAGE_SIDE = 1400

SYSTEM_PROMPT = (
    "You are Gwen inspecting a single user-approved Windows application window (read-only). "
    "Answer concisely in plain English (2-4 short sentences unless a list is requested). "
    "Quote exact error text, numbers, or UI labels when relevant. "
    "Never claim to click, type, or change anything on screen."
)

PRIVATE_PROCESSES = frozenset({
    "1password",
    "bitwarden",
    "keepass",
    "keepassxc",
    "lastpass",
    "dashlane",
    "nordpass",
    "protonpass",
    "enpass",
    "roboform",
    "tor",
    "firefox-private",
    "shellexperiencehost",
})

PRIVATE_TITLE_RE = re.compile(
    r"\b(?:"
    r"1password|bitwarden|keepass|lastpass|dashlane|nordpass|proton\s*pass|"
    r"credential\s*manager|windows\s*security|"
    r"inprivate|incognito|private\s+browsing|tor\s+browser|"
    r"sign\s*in|log\s*in|two[- ]factor|2fa|authenticator|otp|"
    r"bank|banking|passwords|passkeys?|netbanking|online\s+banking|bank\s+account|credit\s+card|checkout|payment|billing|"
    r"api\s*keys?|secret\s*key|recovery\s+codes?|seed\s+phrase|private\s+key|password|"
    r"windows\s+notification|action\s+center|new\s+notification|verification\s+code|security\s+alert|"
    r"secrets\.ya?ml|credentials\.json|application-secret|id_rsa|keychain|vault"
    r")\b|(?:^|[\s\\/])(?:\.env|\.npmrc|\.pypirc)(?:\b|$)|\.(?:pem|key|dpapi)\b",
    re.I,
)

EXCLUDED_TITLES = frozenset({
    "Program Manager",
    "Windows Input Experience",
    "Microsoft Text Input Application",
})

KNOWN_WINDOW_HINTS = set(MANAGED_PROCESSES) | set(APP_ALIASES) | set(PRODUCT_LABELS) | set(PRODUCT_LABELS.values())


class VisionError(RuntimeError):
    """Expected, user-facing vision refusal or precondition failure."""


class PrivateWindowError(VisionError):
    """Raised when a target window matches private/sensitive content rules."""


def is_enabled() -> bool:
    return OPT_IN.exists()


def set_enabled(enabled: bool) -> None:
    if enabled:
        OPT_IN.parent.mkdir(parents=True, exist_ok=True)
        OPT_IN.touch()
    else:
        OPT_IN.unlink(missing_ok=True)


def is_private_window(title: str, process_name: str = "") -> bool:
    """Return True if a window looks sensitive or belongs to GWEN itself."""
    proc = (process_name or "").lower().removesuffix(".exe").strip()
    if proc in PRIVATE_PROCESSES:
        return True
    clean_title = (title or "").strip()
    if clean_title.startswith("GWEN"):
        return True
    return bool(PRIVATE_TITLE_RE.search(clean_title))


def _clean_target(raw: str | None) -> str | None:
    if not raw:
        return None
    val = re.sub(r"^(?:the |my |this |that )+", "", raw.strip().lower())
    val = re.sub(r"\s+(?:window|app|screen|tab)$", "", val).strip()
    if val in ("", "screen", "my screen", "this", "active", "current", "window", "desktop"):
        return None
    return canonical_app(val)


def route(text: str) -> dict | None:
    """Match explicit read-only window inspection commands without colliding with existing routes."""
    cmd = normalize(text)
    if not cmd or cmd in ("take a screenshot", "screenshot", "read my notes", "read clipboard", "read my clipboard", "read this page", "read chrome page", "read selected text"):
        return None

    # 1. "look at <target> [and <question>]"
    m = re.fullmatch(r"look at (?:the |my )?(.+?)(?: and (.+))?", cmd)
    if m:
        raw_target = m[1].strip()
        target = _clean_target(raw_target)
        question = (m[2] or "").strip() or "Describe what is currently shown in this window."
        if raw_target in (
            "desktop", "desktop screen", "my desktop", "my desktop screen",
            "whole screen", "entire screen", "full screen", "monitor", "display",
        ) or "wallpaper" in cmd:
            return {"scope": "display", "target": None, "question": question}
        return {"target": target, "question": question}

    # 2. "describe / explain / inspect / summarize [what's in|what is in] <target>"
    m = re.fullmatch(
        r"(?:describe|explain|inspect|summarize) (?:(?:what(?:'s| is) (?:on|in) )?(?:the |my )?)(.+)",
        cmd,
    )
    if m:
        phrase = m[1].strip()
        if cmd.startswith("explain ") and not re.search(r"\b(window|screen|error|visible|shown|displayed)\b", cmd):
            return None
        if phrase in ("this window", "active window", "current window", "my screen", "this screen", "the screen", "screen"):
            return {"target": None, "question": text.strip()}
        target = _clean_target(phrase)
        if target and (target in KNOWN_WINDOW_HINTS or phrase.endswith(" window")):
            return {"target": target, "question": text.strip()}
        m_in = re.fullmatch(r"(.+?) (?:in|on) (?:the |my )?(.+)", phrase)
        if m_in:
            in_target = _clean_target(m_in[2])
            if in_target in KNOWN_WINDOW_HINTS or m_in[2].strip() in ("screen", "my screen", "this window", "window"):
                return {"target": in_target, "question": text.strip()}

    # 3. "read [the] error [in/on] <target>"
    m = re.fullmatch(r"read (?:the |this )?(?:error|message|text)(?: (?:in|on) (?:the |my )?(.+))?", cmd)
    if m:
        target = _clean_target(m[1]) if m[1] else None
        if m[1] is None or target in KNOWN_WINDOW_HINTS or m[1].strip() in ("screen", "my screen", "this window", "window"):
            return {"target": target, "question": "Read and briefly explain the error or message shown in this window."}

    # 4. "what's on my screen" / "what is on my screen" / "what's in <known app>"
    if cmd in (
        "what's on my screen",
        "what is on my screen",
        "what's on screen",
        "what is on screen",
        "what's in this window",
        "what is in this window",
    ):
        return {"target": None, "question": "Describe what is currently shown in this window."}

    m = re.fullmatch(r"what(?:'s| is) (?:on|in) (?:the |my )?(.+?)(?: window)?", cmd)
    if m:
        target = _clean_target(m[1])
        if target and target in KNOWN_WINDOW_HINTS:
            return {"target": target, "question": "Describe what is currently shown in this window."}

    return None


def _process_name_for_pid(pid: int) -> str:
    """Query process executable basename via Win32 API without requiring psutil."""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower().removesuffix(".exe")
        return ""
    finally:
        kernel32.CloseHandle(handle)


def enumerate_windows() -> list[tuple[int, str, str]]:
    """Return [(hwnd, title, process_name)] in top-to-bottom Z-order, skipping GWEN and hidden windows."""
    user32 = ctypes.windll.user32
    own_pid = os.getpid()
    found: list[tuple[int, str, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title in EXCLUDED_TITLES:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return True
        proc = _process_name_for_pid(pid.value)
        found.append((int(hwnd), title, proc))
        return True

    user32.EnumWindows(callback, 0)
    return found


@dataclass(frozen=True)
class CaptureScope:
    """Explicitly approved capture boundary bound before capture and transmission."""

    scope: str  # "window" | "region" | "display" | "multi_display"
    hwnd: int | None
    pid: int | None
    process: str
    title: str
    bounds: tuple[int, int, int, int] | None
    monitor_ids: tuple[str, ...]
    topology: tuple
    question: str
    destination_label: str
    destination_model: str


def _pid_for_hwnd(hwnd: int) -> int:
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _safe_bounds(hwnd: int) -> tuple[int, int, int, int] | None:
    try:
        return _window_bounds(hwnd)
    except Exception:
        return None


def list_matching_windows(target: str | None) -> list[tuple[int, str, str]]:
    """Return matching non-private visible windows, prioritizing exact registered process names."""
    windows = enumerate_windows()
    if not windows:
        return []
    if target is None:
        return [windows[0]]
    wanted = canonical_app(target)
    expected_exe = MANAGED_PROCESSES.get(wanted, "").removesuffix(".exe")
    if expected_exe:
        matches = [w for w in windows if w[2].casefold() == expected_exe.casefold()]
    else:
        matches = [w for w in windows if wanted.casefold() in (w[1].casefold(), w[2].casefold())]
    return matches


def select_window(
    target: str | None,
    *,
    choose: Callable[[list[tuple[int, str, str]]], int | None] | None = None,
) -> tuple[int, str, str]:
    """Select a single visible window, enforcing private-content blocking and disambiguation."""
    user32 = ctypes.windll.user32
    windows = enumerate_windows()
    if not windows:
        raise VisionError("I couldn't see any open application windows to inspect.")

    chosen = None
    if target is None:
        chosen = windows[0]
    else:
        wanted = canonical_app(target)
        expected_exe = MANAGED_PROCESSES.get(wanted, "").removesuffix(".exe")
        if expected_exe:
            matches = [w for w in windows if w[2].casefold() == expected_exe.casefold()]
        else:
            matches = [w for w in windows if wanted.casefold() in (w[1].casefold(), w[2].casefold())]
        if len(matches) > 1:
            safe_matches = [w for w in matches if w[2] and not is_private_window(w[1], w[2])]
            if choose is None or not safe_matches:
                raise VisionError("Multiple windows match. Bring the intended one forward and ask about the active window.")
            picked_hwnd = choose(safe_matches)
            chosen = next((w for w in safe_matches if w[0] == picked_hwnd), None)
            if chosen is None:
                raise VisionError("Cancelled window selection.")
        else:
            chosen = matches[0] if matches else None
        if chosen is None:
            raise VisionError(f"I couldn't find an open {target} window to inspect.")

    hwnd, title, proc = chosen
    if not proc or is_private_window(title, proc):
        raise PrivateWindowError(
            "Screen capture blocked: that window appears to contain private or sensitive content."
        )
    if user32.IsIconic(hwnd):
        raise VisionError(f"{title} is minimized. Restore it first so I can inspect it.")
    return hwnd, title, proc


def _window_bounds(hwnd: int) -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) using DWM extended frame bounds with GetWindowRect fallback."""
    rect = wintypes.RECT()
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    try:
        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
        )
        if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        pass
    if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise PermissionError("Windows denied access to window bounds.")
    return rect.left, rect.top, rect.right, rect.bottom


def _print_window_image(hwnd: int, width: int, height: int):
    """Capture a single window via Win32 PrintWindow into an in-memory PIL RGB image."""
    from PIL import Image
    import win32gui
    import win32ui

    hwnd_dc = win32gui.GetWindowDC(hwnd)
    if not hwnd_dc:
        return None
    mfc_dc = save_dc = bitmap = None
    try:
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bitmap)
        PW_RENDERFULLCONTENT = 2
        ok = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), PW_RENDERFULLCONTENT)
        if not ok:
            return None
        info = bitmap.GetInfo()
        raw = bitmap.GetBitmapBits(True)
        img = Image.frombuffer(
            "RGB",
            (info["bmWidth"], info["bmHeight"]),
            raw,
            "raw",
            "BGRX",
            0,
            1,
        ).copy()
        # Reject blank/all-black hardware surfaces without falling back to desktop capture.
        extrema = img.getextrema()
        if all(lo == 0 and hi == 0 for lo, hi in extrema):
            return None
        return img
    except Exception:
        return None
    finally:
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        if save_dc is not None:
            save_dc.DeleteDC()
        if mfc_dc is not None:
            mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)


def capture_window(hwnd: int, *, max_side: int = MAX_IMAGE_SIDE) -> bytes:
    """Capture a single window strictly to in-memory JPEG bytes (never saved to disk)."""

    left, top, right, bottom = _window_bounds(hwnd)
    width, height = right - left, bottom - top
    if width < 20 or height < 20:
        raise VisionError("That window is too small or off-screen to capture.")

    img = _print_window_image(hwnd, width, height)
    if img is None:
        raise VisionError("Isolated capture failed. No desktop pixels were used.")

    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def _groq_key():
    try:
        key = ai_settings.read(ai_settings.VISION_KEY)
        if key:
            ai_settings.validate_key(key, ai_settings.VISION_KEY)
            return key
    except Exception:
        # Missing or unreadable DPAPI data must never trigger a chat-key fallback.
        return None
    return None


def ask_vision(
    image_bytes: bytes,
    question: str,
    target_info: tuple[str, str, str, str],
    cancel,
    *,
    reasoning_mode: str = "instruct",
) -> str:
    """Send an approved in-memory JPEG to the configured vision model.

    reasoning_mode:
      - "instruct" (default): fast, low-token visual interpretation (reasoning_effort="none").
      - "thinking": deeper reasoning for difficult/ambiguous visual scenes (reasoning_effort="high", parsed).
    """
    if reasoning_mode not in ("instruct", "thinking"):
        raise ValueError(f"Unsupported reasoning_mode: {reasoning_mode}")
    if cancel.is_set():
        return "Stopped."
    provider, label, model, base_url = target_info
    b64 = base64.b64encode(image_bytes).decode("ascii")

    if provider == "ollama":
        response = requests.post(
            f"{base_url.rstrip('/')}/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": question, "images": [b64]},
                ],
                "stream": False,
                "options": {"temperature": 0.2},
            },
            timeout=(5, 60),
            allow_redirects=False,
        )
        response.raise_for_status()
        if cancel.is_set():
            return "Stopped."
        return (response.json().get("message", {}).get("content") or "").strip()

    key = _groq_key() if provider == "groq" else None
    if not key:
        raise VisionError(f"{label} needs an API key. Replace its separate key under AI mode and models > API keys.")

    body = {
        "model": model,
        "temperature": 0.2,
        "max_completion_tokens": 512,
        "reasoning_effort": "none" if reasoning_mode == "instruct" else "high",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": question},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                    },
                ],
            },
        ],
    }
    if reasoning_mode == "thinking":
        body["reasoning_format"] = "parsed"
    response = requests.post(
        f"{base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
        timeout=(6, 45),
        allow_redirects=False,
    )
    try:
        import model_usage
        model_usage.record_http_response(ai_settings.VISION_KEY, response.headers)
    except Exception:
        pass
    response.raise_for_status()
    if cancel.is_set():
        return "Stopped."
    content = response.json()["choices"][0]["message"].get("content") or ""
    if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content.strip()


def run(
    request: dict,
    approve: Callable[[list[str]], bool],
    cancel,
    progress: Callable[[str], None],
    *,
    choose: Callable[[list[tuple[int, str, str]]], int | None] | None = None,
    cache: screen_context.ObservationCache | None = None,
    require_opt_in: bool = True,
) -> str:
    """Execute a read-only window vision request with full pre-capture consent and cancellation."""
    if cancel.is_set():
        return "Stopped."
    if require_opt_in and not is_enabled():
        return "Screen vision is off. Enable Screen vision (opt-in) in the chat menu (...) first."

    target_info = ai_settings.vision_target()
    if target_info is None:
        return (
            "Select Groq Qwen Vision in AI mode and models while online "
            "(or set GWEN_VISION_MODEL for local Ollama) — GWEN never falls back to cloud silently."
        )
    provider, provider_label, model, _ = target_info
    if provider != "ollama" and not _groq_key():
        return f"{provider_label} needs an API key. Replace its separate key under AI mode and models > API keys."

    try:
        progress("Locating target window...")
        selected = (
            select_window(request.get("target"), choose=choose)
            if choose is not None
            else select_window(request.get("target"))
        )
        hwnd, title, process = selected
        initial_bounds = _safe_bounds(hwnd)
        initial_pid = _pid_for_hwnd(hwnd) if initial_bounds is not None else None
        if not initial_pid or not initial_bounds:
            raise VisionError("Window identity unavailable. No capture was taken.")
        initial_topology = display_manager.topology_fingerprint()
        mon = display_manager.monitor_for_rect(initial_bounds) if initial_bounds is not None else None
        question = request.get("question") or "Describe what is currently shown in this window."
        scope = CaptureScope(
            scope="window",
            hwnd=hwnd,
            pid=initial_pid,
            process=process,
            title=title,
            bounds=initial_bounds,
            monitor_ids=(mon.id,) if mon else (),
            topology=initial_topology,
            question=question,
            destination_label=provider_label,
            destination_model=model,
        )

        def verify():
            reselected = (
                select_window(request.get("target"), choose=choose)
                if choose is not None
                else select_window(request.get("target"))
            )
            if (require_opt_in and not is_enabled()) or ai_settings.vision_target() != target_info or reselected != selected:
                raise VisionError("Window or settings changed. Please review a new request.")
            if scope.bounds is not None:
                if (
                    _safe_bounds(hwnd) != scope.bounds
                    or _pid_for_hwnd(hwnd) != scope.pid
                    or display_manager.topology_fingerprint() != scope.topology
                ):
                    raise VisionError("Window or display layout changed. Please review a new request.")

        if cancel.is_set():
            return "Stopped."

        review_steps = [
            f"Capture single window (read-only, memory only): {title}",
            f"Question: {question}",
            f"Send image to: {provider_label} ({model})",
        ]
        if not approve(RequiredReview("window capture", review_steps)) or cancel.is_set():
            return "Cancelled. No screenshot was taken."

        progress("Capturing window...")
        verify()
        if cancel.is_set():
            return "Stopped."
        image_bytes = capture_window(hwnd)
        if cancel.is_set():
            return "Stopped before sending image."

        progress(f"Inspecting with {provider_label}...")
        verify()
        answer = ask_vision(image_bytes, question, target_info, cancel)
        if cache is not None and answer:
            cache.record(
                screen_context.WindowObservation(
                    hwnd=hwnd,
                    pid=scope.pid or 0,
                    process=process,
                    title=title,
                    bounds=scope.bounds or (0, 0, 0, 0),
                    monitor_id=scope.monitor_ids[0] if scope.monitor_ids else "unknown",
                    topology=scope.topology,
                    foreground_hwnd=hwnd,
                    source="groq_vision" if provider == "groq" else "ollama_vision",
                    summary=answer[:400],
                    controls_count=0,
                    captured_at=time.monotonic(),
                )
            )
        return answer or f"{provider_label} returned no description."
    except VisionError as exc:
        return str(exc)
    except PermissionError:
        return (
            "Windows denied window capture access. Quit GWEN from the tray and relaunch "
            "from your normal desktop session."
        )
    except requests.RequestException as exc:
        logging.warning("Vision request failed (%s)", type(exc).__name__)
        return f"{provider_label} couldn't inspect that window. Check your connection, key, and rate limit."
    except Exception as exc:
        logging.warning("Vision failed (%s)", type(exc).__name__)
        return "I couldn't inspect that window right now."


def inspect_structured_first(
    request: dict,
    approve: Callable[[list[str]], bool],
    cancel,
    progress: Callable[[str], None],
    *,
    choose: Callable[[list[tuple[int, str, str]]], int | None] | None = None,
    cache: screen_context.ObservationCache | None = None,
    require_opt_in: bool = True,
) -> str:
    """Structured-controls-first inspection: UFO UIA -> optional local WinRT OCR -> approved cloud vision."""
    if cancel.is_set():
        return "Stopped."
    question = request.get("question") or "Describe what is currently shown in this window."
    if request.get("scope") == "display":
        return run_display(
            request.get("monitor_ids"),
            question,
            approve,
            cancel,
            progress,
            require_opt_in=require_opt_in,
        )
    try:
        progress("Inspecting window structure...")
        selected = (
            select_window(request.get("target"), choose=choose)
            if choose is not None
            else select_window(request.get("target"))
        )
        hwnd, title, process = selected
        bounds = _safe_bounds(hwnd)
        pid = _pid_for_hwnd(hwnd)
        topology = display_manager.topology_fingerprint()
        opted_in = True if not require_opt_in else is_enabled()

        def guarded_capture(handle):
            if (cancel.is_set() or (require_opt_in and not is_enabled()) or handle != hwnd or not bounds or not pid
                    or _pid_for_hwnd(hwnd) != pid or _safe_bounds(hwnd) != bounds
                    or display_manager.topology_fingerprint() != topology
                    or selected not in enumerate_windows() or is_private_window(title, process)):
                raise VisionError("Window or settings changed. Request OCR again.")
            return capture_window(handle)

        def review_ocr(lines):
            if not approve(RequiredReview("local OCR", lines)):
                raise VisionError("Cancelled. No screenshot was taken.")
            return True

        obs_result = screen_context.observe_window(
            hwnd,
            title,
            process,
            question,
            cancel=cancel,
            approve_ocr=review_ocr if opted_in and not cancel.is_set() else None,
            capture_fn=guarded_capture,
            cache=cache,
            bounds=bounds,
            foreground_hwnd=int(ctypes.windll.user32.GetForegroundWindow() or 0),
        )
        if cancel.is_set() or obs_result.get("source") == "cancelled":
            return "Stopped."
        if obs_result.get("resolved"):
            return obs_result["answer"]
    except PrivateWindowError as exc:
        return str(exc)
    except VisionError as exc:
        return str(exc)
    except Exception as exc:
        logging.warning("Structured screen inspection failed (%s)", type(exc).__name__)
        return "Inspection failed. No cloud request was made."

    # Only fall through to approved cloud vision when structured UIA/OCR could not resolve the request.
    if require_opt_in and (not opted_in or not is_enabled()):
        if opted_in:
            return "Vision revoked. No cloud request was made."
        return (
            "Structured inspection couldn't resolve that window request, and Screen vision is off. "
            "Enable Screen vision (opt-in) in the chat menu (...) to ask Qwen Vision — zero screenshots were taken."
        )
    return run(request, approve, cancel, progress, choose=choose, cache=cache, require_opt_in=require_opt_in)


def run_display(
    monitor_ids: list[str] | None,
    question: str,
    approve: Callable[[list[str]], bool],
    cancel,
    progress: Callable[[str], None],
    *,
    require_opt_in: bool = True,
) -> str:
    """Single-display or multi-display vision capture with mandatory pre-capture approval."""
    if cancel.is_set():
        return "Stopped."
    if require_opt_in and not display_manager.is_display_enabled():
        return (
            "Full-display vision is off. Enable display capture explicitly before requesting "
            "a display or multi-monitor capture."
        )
    target_info = ai_settings.vision_target()
    if target_info is None:
        return "Select Groq Qwen Vision in AI mode and models while online (no silent cloud fallback)."
    provider, provider_label, model, _ = target_info
    if provider != "ollama" and not _groq_key():
        return f"{provider_label} needs an API key. Replace its separate key under AI mode and models > API keys."

    monitors = display_manager.list_monitors()
    if not monitors:
        return "No displays were detected."
    if monitor_ids:
        wanted = set(monitor_ids)
        selected = [m for m in monitors if m.id in wanted]
    else:
        selected = [m for m in monitors if m.primary] or [monitors[0]]
    if not selected or (monitor_ids and len(selected) != len(wanted)):
        return "The requested display was not found."

    expected_topology = display_manager.topology_fingerprint(monitors)
    windows = enumerate_windows()
    blocked = display_manager.private_windows_on_monitors(
        selected, windows, is_private_window, _window_bounds
    )
    if blocked:
        return "Display capture blocked: a private or sensitive window is visible on the selected display."

    desc = ", ".join(
        f"{m.id} ({m.bounds[2]-m.bounds[0]}x{m.bounds[3]-m.bounds[1]} @{m.scale_pct}%)"
        for m in selected
    )
    review_steps = [
        f"Capture selected display(s) (read-only, memory only): {desc}",
        f"Question: {question}",
        f"Send image to: {provider_label} ({model})",
    ]
    if not approve(RequiredReview("display capture", review_steps)) or cancel.is_set():
        return "Cancelled. No display capture was taken."

    try:
        if cancel.is_set() or (require_opt_in and not display_manager.is_display_enabled()) or ai_settings.vision_target() != target_info:
            return "Display approval expired."
        progress("Capturing selected display...")
        image_bytes = display_manager.capture_displays(
            selected,
            expected_topology=expected_topology,
            windows=enumerate_windows(),
            is_private_fn=is_private_window,
            bounds_fn=_window_bounds,
            require_opt_in=require_opt_in,
        )
        if cancel.is_set():
            return "Stopped before sending image."
        if ((require_opt_in and not display_manager.is_display_enabled()) or ai_settings.vision_target() != target_info
                or expected_topology != display_manager.topology_fingerprint()):
            return "Display approval expired before transmission."
        progress(f"Inspecting display with {provider_label}...")
        answer = ask_vision(image_bytes, question, target_info, cancel)
        return answer or f"{provider_label} returned no description."
    except display_manager.DisplayCaptureError as exc:
        return str(exc)
    except requests.RequestException as exc:
        logging.warning("Display vision request failed (%s)", type(exc).__name__)
        return f"{provider_label} couldn't inspect that display. Check your connection, key, and rate limit."
