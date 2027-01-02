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
from urllib.parse import quote, urlsplit, parse_qs

from observation import observe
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
    window_id: int | None = None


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
        window_id=tab.get("windowId"),
    )


def is_sensitive_page(url: str, title: str = "") -> bool:
    """Return True if a page appears to involve login, payment, banking, passwords, or CAPTCHA."""
    parts = urlsplit(url or "")
    check = f"{parts.hostname or ''} {parts.path or ''} {title or ''}"
    return bool(_SENSITIVE_PAGE_RE.search(check))


def video_position(text, recent_youtube=False):
    """An ordinal on the current page is not a new search query."""
    cmd = re.sub(r"^(?:(?:now|then|and|just|pls|plz) )+", "", normalize(text))
    cmd = re.sub(r"\b(?:yt|you tube|youtub)\b", "youtube", cmd)
    match = re.fullmatch(
        r"(?:(play|open|watch|ply) )?(?:the )?(first|1st|frst|top|second|2nd|third|3rd|fourth|4th|fifth|5th)"
        r" (youtube )?(video|vid|result|one)(?: (?:on|from|in) (?:the )?(youtube)(?:'s)?"
        r"(?: (home ?page|home|feed|search results?))?)?", cmd)
    if not match:
        return None
    verb, pos, prefix, noun, site, page = match.groups()
    if not (prefix or site or (recent_youtube and verb)) or not verb and not page:
        return None
    positions = ("first 1st frst top", "second 2nd", "third 3rd", "fourth 4th", "fifth 5th")
    index = next(i for i, words in enumerate(positions) if pos in words.split())
    path = "/results" if noun == "result" or (page or "").startswith("search") else "/" if page else ""
    return index, path


def play_visible_video(bridge, index, path, cancel):
    """Use the current page only. Never click arbitrary page text or an ad link."""
    import vision
    import windows_agent

    def matches(tab):
        url = urlsplit(tab.get("url") or "")
        return (tab.get("active") is True and url.scheme == "https"
                and url.netloc in {"www.youtube.com", "youtube.com", "m.youtube.com"}
                and (url.path or "/") in ({path} if path else {"/", "/results"}))

    tabs = [tab for tab in bridge.call("tabs") or [] if matches(tab)]
    if len(tabs) != 1:
        return False, "Bring one YouTube homepage or results tab to the front, then tell me which video to play."
    binding = bind_tab(tabs[0])
    check_target(bridge, binding)
    windows = [w for w in vision.enumerate_windows() if w[2].casefold() == "chrome"
               and w[1].startswith(binding.title) and not vision.is_private_window(w[1], w[2])]
    if not binding.title or len(windows) != 1:
        return False, "I couldn't identify one visible Chrome window for this YouTube page."
    found = windows_agent.inspect_window(windows[0][0], cancel, youtube_page=binding.url)
    ids = found.get("ids", []) if found.get("ok") else []
    if not 0 <= index < len(ids) or not re.fullmatch(r"[\w-]{11}", ids[index], re.ASCII):
        return False, "I couldn't verify that video on this page. Tell me its title or scroll it into view."
    check_target(bridge, binding)
    if cancel.is_set():
        return False, "Stopped."
    url = "https://www.youtube.com/watch?v=" + ids[index]
    watch = bind_tab(bridge.call("open", {"url":url, "newTab":True, "wait":True}))
    target = urlsplit(watch.url)
    if (watch.origin != "https://www.youtube.com" or target.path != "/watch"
            or parse_qs(target.query).get("v") != [ids[index]]):
        return False, "The video destination changed. I couldn't verify playback."
    check_target(bridge, watch)
    state = wait_media_ready(bridge, watch.tab_id, cancel)
    if not state or cancel.is_set():
        return False, "The video opened but I couldn't verify the player."
    check_target(bridge, watch)
    if state.get("paused") is True:
        if cancel.is_set():
            return False, "Stopped."
        def media(action):
            check_target(bridge, watch)
            return bridge.call("run", {"tabId":watch.tab_id,"fn":"media","args":{"action":action}}) or {}
        media("play")
        state = observe(lambda: media("status"), lambda s: s.get("ok") and s.get("paused") is False, cancel)
    check_target(bridge, watch)
    if state and state.get("ok") and state.get("paused") is False and not cancel.is_set():
        return True, f"Playing video {index+1} on YouTube."
    return False, "The video opened but playback didn't start."


def route_play_first_video(text: str) -> dict | None:
    """Match 'open Chrome, search for <query> and play the first video' without colliding with existing routes."""
    cmd = normalize(text)
    if video_position(text):
        return None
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
    if tab.get("incognito") or tab.get("private"):
        raise BrowserError("Private tabs are excluded.")
    if binding.window_id is not None and tab.get("windowId") != binding.window_id:
        raise BrowserError("Target tab moved to another window.")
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


def check_target(bridge, binding, *, active=True):
    tab = revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    if active and tab.get("active") is not True:
        raise BrowserError("Target tab lost focus.")
    return tab


def activate(bridge, tab, cancel):
    import run_scope
    binding = bind_tab(tab)
    if is_sensitive_page(binding.url, binding.title) or cancel.is_set():
        return False
    bridge.call("activate", {"tabId": binding.tab_id})
    current = observe(lambda: check_target(bridge, binding, active=False),
                      lambda t: t.get("active") is True, cancel)
    scope = run_scope.current()
    if scope:
        scope.active_tab = binding if current else None
    return current is not None


def focus_existing_tab(bridge, name, cancel):
    """Lookup only. Require stable URL, window and active state after activation."""
    import integrations
    try:
        tabs = bridge.call("tabs")
        if not isinstance(tabs, list) or cancel.is_set():
            return False, "Could not inspect Chrome tabs."
        want = re.sub(r"\b(the|my|tab|one|page|website|site)\b", " ", name.casefold()).strip()
        want = {"email": "gmail", "mail": "gmail", "e-mail": "gmail"}.get(want, want)
        positions = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
        if want in positions:
            tab = tabs[positions[want]] if tabs and positions[want] < len(tabs) else None
        elif want == "youtube":
            tab = integrations.youtube_tab(tabs)
        else:
            matches = [t for t in tabs if want and any(
                want in (t.get(k) or "").casefold() for k in ("title", "url"))]
            if len(matches) > 1:
                return False, "Multiple Chrome tabs match. Which tab should I activate?"
            tab = matches[0] if matches else None
        if not tab:
            return False, "No matching Chrome tab is open."
        if activate(bridge, tab, cancel):
            return True, f"Activated {name} tab."
    except (BrowserError, KeyError, ValueError, TypeError, AttributeError):
        pass
    return False, "Could not verify Chrome tab activation."


def control_video(bridge, action, cancel, *, youtube=False):
    """Perform one media command, then poll only status on that exact tab."""
    import integrations
    import run_scope
    if action not in {"pause", "play", "mute", "unmute"} or cancel.is_set():
        return False, "Stopped before playback."
    scope = run_scope.current()
    binding = scope.active_tab if scope else None
    try:
        if binding:
            tab = check_target(bridge, binding)
            if youtube and not integrations.youtube_tab([tab]):
                raise BrowserError("Expected a YouTube tab.")
        else:
            tabs = bridge.call("tabs") or []
            if youtube:
                tab = integrations.youtube_tab(tabs)
                if not tab:
                    return False, "YouTube isn't open in Chrome. No video was changed."
            else:
                active = [t for t in tabs if t.get("active") is True]
                if len(active) != 1:
                    return False, "Select one active Chrome tab."
                tab = active[0]
            binding = bind_tab(tab)
        if cancel.is_set() or is_sensitive_page(binding.url, binding.title):
            return False, "Stopped before playback."
        require_active = bool(tab.get("active"))
        def media(command):
            return bridge.call("run", {"tabId": binding.tab_id, "fn": "media",
                                       "args": {"action": command}}) or {}
        if media(action).get("ok") is not True:
            return False, "Could not control this video."
        def read():
            check_target(bridge, binding, active=require_active)
            state = media("status")
            check_target(bridge, binding, active=require_active)
            return state
        field = "paused" if action in ("pause", "play") else "muted"
        wanted = action in ("pause", "mute")
        if observe(read, lambda s: s.get("ok") is True and s.get(field) is wanted, cancel):
            if scope and require_active:
                scope.active_tab = binding
            return True, {"pause":"Video paused.", "play":"Video playing.",
                          "mute":"Video muted.", "unmute":"Video unmuted."}[action]
    except BrowserError:
        if scope:
            scope.active_tab = None
    return False, "I couldn't verify video playback on the requested tab."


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


def observe_navigation(bridge, binding, expected_url, cancel):
    """Allow only the original URL while waiting for one exact same-origin destination."""
    def probe():
        tab = revalidate_binding(bridge, binding)
        if tab.get("active") is not True or tab.get("url") not in (binding.url, expected_url):
            raise BrowserError("Unexpected navigation or focus change.")
        return tab
    tab = observe(probe, lambda t: t["url"] == expected_url != binding.url, cancel,
                  delays=(0, .1, .25, .5, 1))
    return bind_tab(tab) if tab else None


def fill_form(bridge, binding: TabBinding, fields: dict[str, str], cancel=None) -> dict:
    """Keep dispatch separate from actual DOM value evidence."""
    check_target(bridge, binding)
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
        check_target(bridge, binding)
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
        check_target(bridge, binding)
        verified = res.get("field") == field_name and res.get("readback") == value
        results[field_name] = {"typed": True, "field": res.get("field"), "verified": verified}
        if not verified:
            return {"ok": True, "verified": False, "origin": binding.origin, "fields": results}
    return {"ok": bool(results), "verified": bool(results), "origin": binding.origin, "fields": results}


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
    check_target(bridge, binding)
    changes = ", ".join(f"{k}={v}" for k, v in fields_summary.items())
    if not approve(RequiredReview("submission", [
        f"Submit form on {binding.origin} ({binding.title})",
        f"Click '{submit_label}' with: {changes}",
    ])):
        return {"ok": False, "error": "Submission cancelled."}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    check_target(bridge, binding)
    res = bridge.call(
        "run",
        {"tabId": binding.tab_id, "fn": "click", "args": {"text": submit_label, "index": 0}},
    ) or {}
    if not res.get("clicked"):
        return {"ok": False, "error": f"Submit button '{submit_label}' not found."}
    check_target(bridge, binding)
    return {"ok": True, "verified": False, "clicked": res["clicked"], "origin": binding.origin}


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
    check_target(bridge, binding)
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
    if watch.window_id != binding.window_id or watch.origin != binding.origin:
        raise BrowserError("Video target changed during navigation.")
    check_target(bridge, watch)
    if cancel is not None and cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    if media_state.get("paused"):
        bridge.call("run", {"tabId": binding.tab_id, "fn": "media", "args": {"action": "play"}})
        time.sleep(0.8)
        media_state = bridge.call("run", {"tabId": binding.tab_id, "fn": "media", "args": {"action": "status"}}) or {}

        check_target(bridge, watch)
    title = (media_state.get("title") or watch_tab.get("title") or "").strip()
    playing = bool(media_state.get("ok") and media_state.get("paused") is False)
    if playing:
        import run_scope
        scope = run_scope.current()
        if scope:
            scope.active_tab = watch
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
