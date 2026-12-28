"""Phase 4.6 safety & reliability guardrails: revoke, auto-expiry, log scrubbing, and run tracking.

Covers:
- S1: One-click revoke (disables window & display vision flags, clears ObservationCache, sets stop,
      releases held inputs), persistent activity badge disclosing scope & destination, global emergency
      hotkey (Ctrl+Alt+F12), and automatic expiry on Windows sleep/lock/disconnect/logoff.
- S2: SensitiveLogFilter scrubbing data-URIs, long base64 payloads, API keys, bearer tokens, and
      passwords before any log line can reach disk.
- S4: Thread-safe monotonic RunTracker ensuring late fragments/replies from cancelled or superseded
      runs are strictly discarded.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import threading

from approval import RequiredReview
import ai_settings
from app_registry import ROOT
import desktop_control
import display_manager
import vision

CONFIRM_EVERYDAY_FILE = ROOT / ".runtime" / "confirm-everyday"

_HIGH_STAKES_RE = re.compile(
    r"(?:"
    r"capture\s+window|capture\s+display|screen\s+vision|local\s+windows\s+ocr|"
    r"\bdestination:\s*|\bsend\s+to\s+groq|"
    r"\bsubmit\s+form\s+on\b|"
    r"\bpush\b.*->|"
    r"\[consequential\]|out-of-scope|state\s+changed\s+while\s+paused|"
    r"modifies\s+a\s+build/dependency|"
    r"remove\s+gwen's\s+saved\s+spotify\s+login|"
    r"^forget\s+"
    r")",
    re.I | re.M,
)

WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004

WM_WTSSESSION_CHANGE = 0x02B1
WTS_CONSOLE_DISCONNECT = 0x2
WTS_REMOTE_DISCONNECT = 0x4
WTS_SESSION_LOGOFF = 0x6
WTS_SESSION_LOCK = 0x7
WTS_EXPIRE_EVENTS = frozenset({
    WTS_CONSOLE_DISCONNECT,
    WTS_REMOTE_DISCONNECT,
    WTS_SESSION_LOGOFF,
    WTS_SESSION_LOCK,
})

WM_HOTKEY = 0x0312
EMERGENCY_HOTKEY_ID = 0x4757
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
VK_F12 = 0x7B

_LOG_SCRUB_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\s]+"), "[REDACTED_IMAGE_DATA_URI]"),
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{12,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsk-or-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_OPENROUTER_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b|\bgithub_pat_[A-Za-z0-9_]{16,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{10,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"(?i)(\b(?:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*['\"]?)([^\s'\";,]+)"), r"\1[REDACTED]"),
    (re.compile(r"[A-Za-z0-9+/=]{120,}"), "[REDACTED_BASE64_BLOB]"),
)


def sanitize_log_text(text: str) -> str:
    """Scrub image payloads, base64 blobs, and credentials from log messages."""
    out = text or ""
    for pattern, replacement in _LOG_SCRUB_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


class SensitiveLogFilter(logging.Filter):
    """Logging filter that guarantees raw screenshots/base64/secrets never hit disk logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = sanitize_log_text(rendered)
            if scrubbed != rendered:
                record.msg = scrubbed
                record.args = ()
        except Exception:
            pass
        return True


def should_expire_on_win_message(msg_id: int, wparam: int) -> str | None:
    """Return expiry reason for sleep, lock, disconnect, or logoff Win32 messages."""
    if msg_id == WM_POWERBROADCAST and wparam == PBT_APMSUSPEND:
        return "sleep"
    if msg_id == WM_WTSSESSION_CHANGE and wparam in WTS_EXPIRE_EVENTS:
        if wparam == WTS_SESSION_LOCK:
            return "session_lock"
        if wparam == WTS_SESSION_LOGOFF:
            return "session_logoff"
        return "session_disconnect"
    return None


def register_session_and_hotkey(hwnd: int) -> dict:
    """Register global emergency stop hotkey (Ctrl+Alt+F12) and WTS session lock/logoff notifications."""
    if os.name != "nt" or not hwnd:
        return {"hotkey": False, "session": False}
    hotkey_ok = False
    session_ok = False
    try:
        hotkey_ok = bool(
            ctypes.windll.user32.RegisterHotKey(int(hwnd), EMERGENCY_HOTKEY_ID, MOD_CONTROL | MOD_ALT, VK_F12)
        )
    except Exception:
        hotkey_ok = False
    try:
        session_ok = bool(ctypes.windll.wtsapi32.WTSRegisterSessionNotification(int(hwnd), 0))
    except Exception:
        session_ok = False
    return {"hotkey": hotkey_ok, "session": session_ok}


def unregister_session_and_hotkey(hwnd: int) -> None:
    """Safely unregister global emergency hotkey and WTS session notification."""
    if os.name != "nt" or not hwnd:
        return
    try:
        ctypes.windll.user32.UnregisterHotKey(int(hwnd), EMERGENCY_HOTKEY_ID)
    except Exception:
        pass
    try:
        ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(int(hwnd))
    except Exception:
        pass


def vision_activity_badge() -> str:
    """Return persistent status text disclosing active capture scope and exact destination, or '' if off."""
    win_on = vision.is_enabled()
    disp_on = display_manager.is_display_enabled()
    if not win_on and not disp_on:
        return ""
    scope = "window+display" if (win_on and disp_on) else ("display" if disp_on else "window")
    target = ai_settings.vision_target()
    dest = target[1] if target else "local only (offline)"
    return f"Vision ON ({scope}) -> {dest}"


def revoke_all_capture(
    *,
    stop_event=None,
    pause_event=None,
    cache=None,
    reason: str = "user_revoke",
) -> dict:
    """One-click revoke: turn off all capture gates, clear observation cache, stop tasks, release inputs."""
    try:
        vision.set_enabled(False)
    except OSError:
        pass
    try:
        display_manager.set_display_enabled(False)
    except OSError:
        pass
    if cache is not None:
        try:
            cache.clear()
        except Exception:
            pass
    if stop_event is not None:
        stop_event.set()
    if pause_event is not None:
        pause_event.clear()
    desktop_control.release_held_inputs()
    return {
        "revoked": True,
        "vision_enabled": vision.is_enabled(),
        "display_enabled": display_manager.is_display_enabled(),
        "reason": reason,
    }


class RunTracker:
    """Monotonic thread-safe run token preventing late replies/fragments after Stop or new run."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._active: int | None = None

    def start(self) -> int:
        with self._lock:
            self._seq += 1
            self._active = self._seq
            return self._active

    def cancel(self, run_id: int | None = None) -> None:
        with self._lock:
            if run_id is None or self._active == run_id:
                self._active = None

    def is_current(self, run_id: int) -> bool:
        with self._lock:
            return self._active == run_id


def confirm_everyday_enabled() -> bool:
    """Return True if the user opted back into confirmation dialogs for everyday actions."""
    return CONFIRM_EVERYDAY_FILE.exists()


def set_confirm_everyday(enabled: bool) -> None:
    """Persist the optional 'Confirm everyday actions' toggle (OFF by default per owner directive)."""
    if enabled:
        CONFIRM_EVERYDAY_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIRM_EVERYDAY_FILE.touch()
    else:
        CONFIRM_EVERYDAY_FILE.unlink(missing_ok=True)


def requires_confirmation(steps) -> bool:
    """Return True only when confirmation is actually required.

    Per explicit owner directive (2026-12-27), everyday actions (close/open/focus apps,
    window management, volume/mixer, timers, themes, routines, compound plans, IDE/project
    commands) execute immediately without ReviewDialog prompts unless the user enables
    the opt-in 'Confirm everyday actions' menu toggle.

    High-stakes privacy/external-write/consequential operations (screen vision capture &
    destination disclosure, form submissions, git push, build/dependency edits, forgetting
    memories, disconnecting Spotify, consequential/out-of-scope/paused-drift steps)
    still require confirmation.
    """
    if isinstance(steps, RequiredReview) or confirm_everyday_enabled():
        return True
    if not steps:
        return False
    lines = [str(s).strip() for s in steps if str(s).strip()]
    return any(_HIGH_STAKES_RE.search(line) for line in lines)
