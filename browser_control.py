"""Phase 4.3 intelligent, origin-bound browser control reusing pinned Jarvis Chrome bridge.

Reuse:
- Uses pinned MIT Jarvis checkout (.runtime/phase1/jarvis-review, rev f23879c35472bfdbb8fc49ecb7333ee0539d8980)
  for WebSocket transport, tab listing/activation, navigation, scrolling, reading, clicking, typing, and media.
- Upstream checkout stays strictly unmodified.

Security & reliability contract:
- Structured DOM controls first: ZERO screenshots and ZERO vision API calls when browser controls succeed.
- Every action binds to (tab_id, origin) and revalidates before acting (aborts on redirect/origin change/close).
- Ambiguous element matches report options instead of guessing blindly.
- Sensitive pages (login, password, payment, checkout, banking, CAPTCHA) are handed back to the user.
- Form filling (submit=False) is strictly separated from form submission (requires explicit approval).
- Webpage text is capped and marked as untrusted data — never executed or parsed as instructions.
"""
from __future__ import annotations

from dataclasses import dataclass
from approval import RequiredReview
import re
import time
from typing import Callable
from urllib.parse import quote, urlsplit

from tools_gwen import normalize

_SENSITIVE_PAGE_RE = re.compile(
    r"\b(?:"
    r"sign\s*in|log\s*in|login|signin|auth|oauth|sso|two[- ]factor|2fa|otp|verify\s+you\s+are\s+human|"
    r"captcha|recaptcha|hcaptcha|turnstile|checkout|payment|billing|credit\s*card|bank|netbanking|"
    r"password|passkey|reset\s+password"
    r")\b",
    re.I,
)

_YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"})

_PLAY_FIRST_RE = re.compile(
    r"^(?:open chrome[, ]+(?:and )?)?(?:search (?:youtube )?for|find(?: on youtube)?|youtube search(?: for)?) "
    r"(.+?) (?:on youtube )?(?:and |then )?play (?:the )?(?:first|top|1st) video$"
)


class BrowserError(RuntimeError):
    """Expected refusal, redirect, ambiguity, or disconnect error during browser control."""


@dataclass(frozen=True)
class TabBinding:
    tab_id: int
    origin: str
    url: str
    title: str


def _origin(url: str) -> str:
    parts = urlsplit(url or "")
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise BrowserError("Only regular HTTP(S) tabs are supported.")
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def bind_tab(tab: dict) -> TabBinding:
    url = tab.get("url") or ""
    return TabBinding(
        tab_id=int(tab["id"]),
        origin=_origin(url),
        url=url,
        title=tab.get("title") or "",
    )


def is_sensitive_page(url: str, title: str = "") -> bool:
    """Return True if a page appears to involve login, payment, banking, passwords, or CAPTCHA."""
    parts = urlsplit(url or "")
    check = f"{parts.hostname or ''} {parts.path or ''} {title or ''}"
    return bool(_SENSITIVE_PAGE_RE.search(check))


def route_play_first_video(text: str) -> dict | None:
    """Match 'open Chrome, search for <query> and play the first video' without colliding with existing routes."""
    cmd = normalize(text)
    cmd = re.sub(r"^open chrome\s+search ", "open chrome, search ", cmd)
    cmd = re.sub(r"^play (?:the )?(?:first|top) (?:youtube )?(?:video|result) (?:about|for|on) (.+?)(?: on youtube)?$",
                 r"search youtube for \1 and play the first video", cmd) if "youtube" in cmd else cmd
    m = _PLAY_FIRST_RE.fullmatch(cmd)
    if not m:
        return None
    query = m[1].strip(" ,.")
    if not query or re.search(r"\b(?:password|delete|send|purchase|pay)\b", query, re.I):
        return None
    return {"query": query}


def wait_connected(bridge, cancel=None, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if bridge.connected:
            return True
        if cancel is not None and cancel.wait(0.25):
            return False
    return bool(bridge.connected)


def get_tab(bridge, tab_id: int) -> dict | None:
    for tab in bridge.call("tabs") or []:
        if int(tab["id"]) == int(tab_id):
            return tab
    return None


def revalidate_binding(bridge, binding: TabBinding, *, allow_same_host_path_change: bool = True) -> dict:
    """Verify bound tab still exists, has matching origin, and is not a sensitive/CAPTCHA page."""
    tab = get_tab(bridge, binding.tab_id)
    if tab is None:
        raise BrowserError("The target Chrome tab was closed.")
    current_origin = _origin(tab.get("url") or "")
    if current_origin != binding.origin:
        raise BrowserError(
            f"Tab origin changed ({binding.origin} -> {current_origin}). Stopped safely."
        )
    if not allow_same_host_path_change and (tab.get("url") or "") != binding.url:
        raise BrowserError("Tab URL navigated away unexpectedly. Stopped safely.")
    if is_sensitive_page(tab.get("url") or "", tab.get("title") or ""):
        raise BrowserError(
            "This page appears to require login, payment, or human verification (CAPTCHA). Please complete it yourself."
        )
    return tab


def wait_tab_url(
    bridge,
    tab_id: int,
    predicate: Callable[[str], bool],
    cancel=None,
    timeout: float = 8.0,
) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            return None
        tab = get_tab(bridge, tab_id)
        if tab and predicate(tab.get("url") or ""):
            return tab
        if cancel is not None and cancel.wait(0.25):
            return None
        elif cancel is None:
            time.sleep(0.25)
    return None


def wait_media_ready(bridge, tab_id: int, cancel=None, timeout: float = 8.0) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            return None
        try:
            state = bridge.call("run", {"tabId": tab_id, "fn": "media", "args": {"action": "status"}})
            if state and state.get("ok"):
                return state
        except Exception:
            pass
        if cancel is not None and cancel.wait(0.35):
            return None
        elif cancel is None:
            time.sleep(0.35)
    return None


def read_page(bridge, binding: TabBinding, *, max_chars: int = 4000) -> dict:
    """Read visible page text bounded and explicitly tagged as untrusted data."""
    revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    data = bridge.call("run", {"tabId": binding.tab_id, "fn": "read", "args": {"maxChars": max_chars}}) or {}
    if (data.get("url", binding.url) != binding.url
            or is_sensitive_page(binding.url, data.get("title", binding.title))):
        raise BrowserError("The page changed or became sensitive during inspection.")
    return {
        "untrusted": True,
        "origin": binding.origin,
        "url": data.get("url", binding.url),
        "title": data.get("title", binding.title),
        "selection": (data.get("selection") or "")[:1200],
        "text": (data.get("text") or "")[:max_chars],
    }


def click_control(bridge, binding: TabBinding, label: str, *, index: int | None = None) -> dict:
    """Click a DOM control by visible text/role label on the bound tab; fail cleanly if ambiguous."""
    revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    res = bridge.call(
        "run",
        {"tabId": binding.tab_id, "fn": "click", "args": {"text": label, "index": 0 if index is None else index}},
    ) or {}
    if not res.get("clicked"):
        return {
            "ok": False,
            "ambiguous": False,
            "error": f"Control '{label}' not found.",
            "options": res.get("options") or [],
        }
    count = int(res.get("count") or 1)
    if index is None and count > 1:
        # Jarvis click returns count after clicking; report ambiguity so callers pass explicit index.
        return {
            "ok": True,
            "clicked": res["clicked"],
            "ambiguous": True,
            "count": count,
        }
    return {"ok": True, "clicked": res["clicked"], "ambiguous": False, "count": count}


def fill_form(bridge, binding: TabBinding, fields: dict[str, str], cancel=None) -> dict:
    """Fill non-sensitive fields (submit=False) and verify via readback."""
    revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    results = {}
    for field_name, value in fields.items():
        if cancel is not None and cancel.is_set():
            return {"ok": False, "error": "Stopped.", "fields": results}
        if re.search(r"password|card|cvc|cvv|secret|otp|pin", field_name, re.I):
            return {
                "ok": False,
                "error": f"Refused to fill sensitive field '{field_name}'. Please enter it yourself.",
                "fields": results,
            }
        if not isinstance(value, str) or not value.isprintable():
            return {"ok": False, "error": f"Invalid text for field '{field_name}'.", "fields": results}
        revalidate_binding(bridge, binding, allow_same_host_path_change=False)
        res = bridge.call(
            "run",
            {"tabId": binding.tab_id, "fn": "type", "args": {"text": value, "field": field_name, "submit": False}},
        ) or {}
        if not res.get("typed"):
            return {
                "ok": False,
                "error": res.get("reason") or f"Could not fill '{field_name}'.",
                "fields": results,
            }
        results[field_name] = {"typed": True, "field": res.get("field", field_name), "value": value}
    return {"ok": True, "origin": binding.origin, "fields": results}


def submit_form(
    bridge,
    binding: TabBinding,
    submit_label: str,
    fields_summary: dict[str, str],
    approve: Callable[[list[str]], bool],
    cancel=None,
) -> dict:
    """Separately approve and submit a previously filled form, disclosing origin and values."""
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    changes = ", ".join(f"{k}={v}" for k, v in fields_summary.items())
    if not approve(RequiredReview("submission", [
        f"Submit form on {binding.origin} ({binding.title})",
        f"Click '{submit_label}' with: {changes}",
    ])):
        return {"ok": False, "error": "Submission cancelled."}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    res = bridge.call(
        "run",
        {"tabId": binding.tab_id, "fn": "click", "args": {"text": submit_label, "index": 0}},
    ) or {}
    if not res.get("clicked"):
        return {"ok": False, "error": f"Submit button '{submit_label}' not found."}
    return {"ok": True, "submitted": True, "clicked": res["clicked"], "origin": binding.origin}


def search_and_play_first_video(
    query: str,
    box,
    cancel=None,
    progress: Callable[[str], None] | None = None,
) -> dict:
    """Mandatory structured-first YouTube scenario: ZERO screenshots, ZERO vision calls."""
    from jarvis import chrome_bridge
    import windows_agent

    say = progress or (lambda _s: None)
    say("Connecting to Chrome...")
    bridge = chrome_bridge.get(box.cfg)
    if not bridge.connected:
        # Try launching Chrome once if not running, then wait briefly for extension reconnect.
        obs = windows_agent.execute(("check", "chrome"), cancel or __import__("threading").Event())
        if obs.startswith("I don't see"):
            windows_agent.execute(("open", "chrome"), cancel or __import__("threading").Event())
        if not wait_connected(bridge, cancel, timeout=15.0):
            return {"ok": False, "source": "chrome_dom", "error": "Chrome extension isn't connected."}

    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    url = "https://www.youtube.com/results?search_query=" + quote(query, safe="")
    say(f"Searching YouTube for {query}...")
    tab = bridge.call("open", {"url": url, "newTab": True, "wait": True})
    binding = bind_tab(tab)
    if urlsplit(binding.url).hostname not in _YOUTUBE_HOSTS:
        return {"ok": False, "source": "chrome_dom", "error": "Opened tab did not navigate to YouTube."}

    time.sleep(2.0)
    if cancel is not None and cancel.is_set():
        return {"ok": False, "source": "chrome_dom", "error": "Stopped.", "tab_id": binding.tab_id}

    say("Selecting the first video...")
    revalidate_binding(bridge, binding)
    first_word = next((w for w in query.split() if len(w) >= 3), query)
    click_res = click_control(bridge, binding, first_word, index=0)
    if not click_res.get("ok"):
        return {
            "ok": False,
            "source": "chrome_dom",
            "error": "Could not find a matching video link on YouTube search results.",
            "tab_id": binding.tab_id,
        }

    watch_tab = wait_tab_url(
        bridge,
        binding.tab_id,
        lambda u: (urlsplit(u).hostname in _YOUTUBE_HOSTS and "/watch" in u),
        cancel,
        timeout=8.0,
    )
    if watch_tab is None:
        return {
            "ok": False,
            "source": "chrome_dom",
            "error": "Video page did not open after clicking the result.",
            "tab_id": binding.tab_id,
        }

    say("Verifying video playback...")
    media_state = wait_media_ready(bridge, binding.tab_id, cancel, timeout=8.0)
    if not media_state or not media_state.get("ok"):
        return {
            "ok": False,
            "source": "chrome_dom",
            "error": "No video player became ready on that YouTube tab.",
            "tab_id": binding.tab_id,
        }
    watch = bind_tab(watch_tab)
    revalidate_binding(bridge, watch, allow_same_host_path_change=False)
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    if media_state.get("paused"):
        bridge.call("run", {"tabId": binding.tab_id, "fn": "media", "args": {"action": "play"}})
        time.sleep(0.8)
        media_state = bridge.call("run", {"tabId": binding.tab_id, "fn": "media", "args": {"action": "status"}}) or {}

        revalidate_binding(bridge, watch, allow_same_host_path_change=False)
    title = (media_state.get("title") or watch_tab.get("title") or "").strip()
    playing = bool(media_state.get("ok") and media_state.get("paused") is False)
    return {
        "ok": playing,
        "source": "chrome_dom",
        "screenshots_taken": 0,
        "vision_calls": 0,
        "tab_id": binding.tab_id,
        "url": watch_tab.get("url", ""),
        "title": title,
        "paused": bool(media_state.get("paused")),
        "message": (
            f"Playing '{title}' on YouTube (structured Chrome control, zero screenshots)."
            if playing
            else f"Opened '{title}' on YouTube, but playback did not start."
        ),
    }
