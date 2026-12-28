# Adapted from Theycallmeinsane/jarvis f23879c under MIT. See LICENSE.
"""Per-app volume (the Windows volume mixer) and "ducking" the music while Jarvis listens and talks."""
from __future__ import annotations

import contextlib
from observation import observe
import logging
import os
import threading

log = logging.getLogger(__name__)

ALIASES = {"spotify's": "spotify", "youtube": "chrome", "browser": "chrome", "google chrome": "chrome",
           "edge": "msedge", "microsoft edge": "msedge", "media player": "microsoft.media.player",
           "discord's": "discord", "steam's": "steam", "games": "steam", "the game": "steam"}
MEDIA_WORDS = {"music", "the music", "song", "the song", "media", "the media", "player", "it"}
OWN = {os.path.basename(p).lower() for p in ("python.exe", "pythonw.exe")}


@contextlib.contextmanager
def _com():
    import comtypes

    comtypes.CoInitialize()
    try:
        yield
    finally:
        comtypes.CoUninitialize()


def _sessions():
    from pycaw.pycaw import AudioUtilities

    out = []
    for s in AudioUtilities.GetAllSessions():
        if s.Process is None or s.SimpleAudioVolume is None:
            continue
        try:
            name = s.Process.name().lower().removesuffix(".exe")
        except Exception:  # noqa: BLE001  (process exited)
            continue
        out.append((name, s.SimpleAudioVolume, s.Process.pid))
    return out


def _playing_apps() -> list[str]:
    """Process-name keywords of the apps Windows says are playing media right now."""
    try:
        from . import media

        ids = [s.app.lower() for s in media.sessions() if s.status == "playing"]
    except Exception:  # noqa: BLE001
        return []
    return ids


def resolve(app: str) -> str:
    a = app.lower().strip().removesuffix(" app").removesuffix("'s").strip()
    return ALIASES.get(a, a)


def _matching(app: str):
    """Audio sessions for an app name; 'music' / 'it' = whatever is playing now."""
    key = resolve(app)
    sessions = [s for s in _sessions() if s[0] + ".exe" not in OWN and s[2] != os.getpid()]
    if key in MEDIA_WORDS or not key:
        playing = _playing_apps()
        return [s for s in sessions if any(s[0] in pid for pid in playing)], "the music"
    hits = [s for s in sessions if key.replace(" ", "") in s[0].replace(" ", "")]
    return hits, key.title()


def _running(key: str) -> bool:
    import psutil

    key = key.replace(" ", "")
    return any(key in (p.info["name"] or "").lower().replace(" ", "")
               for p in psutil.process_iter(["name"]))


def control(app: str, action: str, percent: int | None = None) -> tuple[bool, str]:
    """action: get | set | up | down | mute | unmute. Reads the real level back afterwards."""
    with _com():
        hits, label = _matching(app)
        if not hits:
            if label == "the music":
                return False, "Nothing is playing, so I can't tell which app's volume you mean."
            if not _running(resolve(app)):
                return False, f"{label} isn't open."
            # Windows only creates an app's mixer entry once it has played something since it started
            return False, (f"{label} is open but hasn't played anything yet, so Windows has no volume for it. "
                           "Start a song and ask again.")
        vol = hits[0][1]
        current = round(vol.GetMasterVolume() * 100)
        if action == "get":
            muted = " (muted)" if vol.GetMute() else ""
            return True, f"{label} is at {current}%{muted}."
        if action in ("mute", "unmute"):
            for _, v, _ in hits:
                v.SetMute(1 if action == "mute" else 0, None)
            ok = observe(lambda: [bool(v.GetMute()) for _, v, _ in hits],
                         lambda states: all(x == (action == "mute") for x in states)) is not None
            return ok, f"{label} {'muted' if action == 'mute' else 'unmuted'}." if ok else f"{label} didn't {action}."
        step = percent if percent is not None else 15
        target = {"set": step, "up": current + step, "down": current - step}[action]
        target = max(0, min(100, int(target)))
        for _, v, _ in hits:
            v.SetMasterVolume(target / 100, None)
        levels = observe(lambda: [round(v.GetMasterVolume() * 100) for _, v, _ in hits],
                         lambda values: all(x == target for x in values))
        if levels is None:
            return False, f"Could not verify {target}% across all {label} audio sessions."
        return True, f"{label} volume is at {target}%."
