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
import io
import logging
import os
import re
from typing import Callable

import requests

import ai_settings
from app_registry import APP_ALIASES, MANAGED_PROCESSES, PRODUCT_LABELS, ROOT, canonical_app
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
})

PRIVATE_TITLE_RE = re.compile(
    r"\b(?:"
    r"1password|bitwarden|keepass|lastpass|dashlane|nordpass|proton\s*pass|"
    r"credential\s*manager|windows\s*security|"
    r"inprivate|incognito|private\s+browsing|tor\s+browser|"
    r"sign\s*in|log\s*in|two[- ]factor|2fa|authenticator|otp|"
    r"bank|banking|passwords|passkeys?|netbanking|online\s+banking|bank\s+account|credit\s+card|checkout|payment|billing|"
    r"api\s*keys?|secret\s*key|recovery\s+codes?|seed\s+phrase|private\s+key|password"
    r")\b|(?:^|[\s\\/])\.env(?:\b|$)",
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
        target = _clean_target(m[1])
        question = (m[2] or "").strip() or "Describe what is currently shown in this window."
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


def select_window(target: str | None) -> tuple[int, str, str]:
    """Select a single visible window, enforcing private-content blocking and non-minimized checks."""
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
            raise VisionError("Multiple windows match. Bring the intended one forward and ask about the active window.")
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
) -> str:
    """Send an approved in-memory JPEG to the configured vision model."""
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
        "reasoning_effort": "none",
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
    response = requests.post(
        f"{base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
        timeout=(6, 45),
        allow_redirects=False,
    )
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
) -> str:
    """Execute a read-only opt-in window vision request with full consent and cancellation."""
    if cancel.is_set():
        return "Stopped."
    if not is_enabled():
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
        selected = select_window(request.get("target"))
        hwnd, title, process = selected

        def verify():
            if (not is_enabled() or ai_settings.vision_target() != target_info
                    or select_window(request.get("target")) != selected):
                raise VisionError("Window or settings changed. Please review a new request.")
        if cancel.is_set():
            return "Stopped."

        question = request.get("question") or "Describe what is currently shown in this window."
        review_steps = [
            f"Capture single window (read-only, memory only): {title}",
            f"Question: {question}",
            f"Send image to: {provider_label} ({model})",
        ]
        if not approve(review_steps) or cancel.is_set():
            return "Cancelled. No screenshot was taken."

        progress("Capturing window...")
        verify()
        if cancel.is_set():return "Stopped."
        image_bytes = capture_window(hwnd)
        if cancel.is_set():
            return "Stopped before sending image."

        progress(f"Inspecting with {provider_label}...")
        verify()
        answer = ask_vision(image_bytes, question, target_info, cancel)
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
