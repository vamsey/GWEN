# Adapted from Theycallmeinsane/jarvis f23879c under MIT. See LICENSE.
from __future__ import annotations

import re

WORD_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45,
    "fifty": 50, "sixty": 60, "ninety": 90, "half an": 0.5, "a half": 0.5,
}
UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600}

FILLER = re.compile(r"^(hey |ok |okay )?(gwen[, ]*)?(please |can you |could you |would you |will you |"
                    r"i want you to |go ahead and |just )*", re.I)
APPS_NOT_FOR_OPEN = re.compile(r"\b(settings?|folder|file|website|\.com|\.org|tab|link|page|document|my notes)\b")


def normalize(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s:%'.-]", " ", t)        # keep letters, numbers, times, percentages
    t = re.sub(r"\s+", " ", t).strip(" .")
    t = FILLER.sub("", t).strip()
    t = re.sub(r"\s*(please|for me|now|thanks|thank you)$", "", t).strip(" .")
    return t


def _number(s: str) -> float | None:
    s = s.strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    return WORD_NUMBERS.get(s)


MEDIA_APP = r"(?: (?:on|in) (?P<app>spotify|youtube|chrome|vlc|media player))?"
MEDIA_NOUN = r"(?: (?:the |my |some |this )?(?:music|song|track|playback|spotify|video|audio|it))?"


VOLUME_APPS = (r"spotify|chrome|youtube|discord|vlc|steam|edge|firefox|teams|zoom|browser|"
               r"the music|music|the song|song|the game")
LOUDNESS = re.compile(r"\b(volume|louder|quieter|softer|loud|sound|turn (?:it |that )?(?:up|down)|turn (?:up|down)|"
                      r"increase|decrease|raise|lower|reduce|boost|mute|unmute|max(?:imi[sz]e)?|max out)\b")


def app_named(text: str) -> str | None:
    """The app a volume request is about ("…on Spotify", "Spotify's volume"), or None for the whole PC."""
    m = re.search(r"\b(" + VOLUME_APPS + r")(?:'s|s)?\b", text.lower())
    return m.group(1).removeprefix("the ") if m else None


def app_volume_request(t: str) -> dict | None:
    """{"app", "action", "percent"?} when a normalized request is about one app's loudness."""
    app = app_named(t)
    if not app or not LOUDNESS.search(t) or re.match(r"(?:play|open|launch|start|close|quit)\b", t):
        return None
    if re.search(r"\bunmute\b", t):
        return {"app": app, "action": "unmute"}
    if re.search(r"\bmute\b", t):
        return {"app": app, "action": "mute"}
    if re.match(r"(?:what|how loud|tell me)\b", t):
        return {"app": app, "action": "get"}
    n = re.search(r"\b(?:to|at) (\d{1,3})\b|\b(\d{1,3}) ?(?:%|percent)", t)
    by = re.search(r"\bby (\d{1,3})\b", t)
    if re.search(r"\bmax(?:imum|imi[sz]e)?\b|\bmax out\b|\bfull (?:volume|blast)\b", t):
        return {"app": app, "action": "set", "percent": 100}
    if n and not by:
        return {"app": app, "action": "set", "percent": int(n.group(1) or n.group(2))}
    step = {"percent": int(by.group(1))} if by else {}
    if re.search(r"\b(increase|raise|up|louder|higher|boost)\b", t):
        return {"app": app, "action": "up", **step}
    if re.search(r"\b(decrease|lower|down|quieter|softer|reduce)\b", t):
        return {"app": app, "action": "down", **step}
    return None


def route(text: str, toolbox, cfg=None) -> list[tuple[str, dict]] | None:
    """Return [(tool, args), ...] for a clear-cut command, or None to let the brain handle it."""
    t = normalize(text)
    if not t or len(t) > 80:
        return None
    has = lambda name: toolbox.get(name) is not None  # noqa: E731

    # ---- media
    if has("media_control"):
        m = re.fullmatch(r"(?:pause|stop|halt)" + MEDIA_NOUN + MEDIA_APP, t)
        if m and t not in ("stop", "halt"):        # a bare "stop" means "cancel" (handled before routing)
            return [("media_control", {"action": "pause",
                                       "app": m.group("app") or ("spotify" if "spotify" in t else "")})]
        m = re.fullmatch(r"(?:play|resume|continue|unpause|start)" + MEDIA_NOUN + MEDIA_APP, t)
        if m:
            app = m.group("app") or ("spotify" if "spotify" in t else "")
            return [("media_control", {"action": "play", "app": app})]
        m = re.fullmatch(r"(?:play )?(?:the )?(?:next|skip)(?: (?:song|track|one))?(?: (?:this|it))?" + MEDIA_APP, t) \
            or re.fullmatch(r"skip(?: (?:this|the)(?: song| track)?)?" + MEDIA_APP, t)
        m = m or re.fullmatch(r"(?:switch|change|go|move|skip)(?: on)?(?: to)? (?:the |a )?(?:next|another|different|new)"
                              r"(?: song| track| music| one)?" + MEDIA_APP, t) \
            or re.fullmatch(r"(?:switch|change|skip) (?:the |this )?(?:song|music|track)" + MEDIA_APP, t)
        if m:
            return [("media_control", {"action": "next", "app": m.groupdict().get("app") or ""})]
        m = re.fullmatch(r"(?:play )?(?:the )?(?:previous|last|prior)(?: (?:song|track|one))?" + MEDIA_APP, t) \
            or re.fullmatch(r"go back(?: a| one)?(?: song| track)", t)
        if m:
            return [("media_control", {"action": "previous", "app": m.groupdict().get("app") or ""})]
        if re.fullmatch(r"what(?:'s| is)(?: this| the)?(?: song| music| track)?(?: (?:that's|that is))? playing"
                        r"(?: now| right now)?|what song is this|what(?:'s| is) this song|who sings this", t):
            return [("media_control", {"action": "status"})]
        # "play glimpse of us by joji", "instead, put on bohemian rhapsody on spotify"
    # ---- one app's volume: "spotify volume to 30", "turn spotify down", "mute discord", "music volume up"
    if has("app_volume"):
        app_re = r"(?P<app>spotify|chrome|youtube|discord|vlc|steam|edge|firefox|teams|zoom|the music|music|the game)"
        m = re.fullmatch(r"(?:set |change |put )?(?:the )?" + app_re + r"(?:'s|s)? volume(?: to| at)? (?P<n>\d{1,3})"
                         r"(?: ?%| percent)?", t) \
            or re.fullmatch(r"(?:set |turn |put )(?:the )?" + app_re + r"(?: volume)? (?:to|at) (?P<n>\d{1,3})"
                            r"(?: ?%| percent)?", t)
        if m:
            return [("app_volume", {"app": m.group("app"), "action": "set", "percent": int(m.group("n"))})]
        m = re.fullmatch(r"(?:turn )?(?:the )?" + app_re + r"(?:'s|s)?(?: volume)? (?P<d>up|down)(?: a bit| a little)?", t) \
            or re.fullmatch(r"turn (?P<d>up|down) (?:the )?" + app_re + r"(?:'s|s)?(?: volume)?", t) \
            or re.fullmatch(r"(?:make )?(?:the )?" + app_re + r" (?P<d>louder|quieter)", t)
        if m:
            d = {"louder": "up", "quieter": "down"}.get(m.group("d"), m.group("d"))
            return [("app_volume", {"app": m.group("app"), "action": d})]
        m = re.fullmatch(r"(?P<a>mute|unmute) (?:the )?" + app_re, t)
        if m:
            return [("app_volume", {"app": m.group("app"), "action": m.group("a")})]
        m = re.fullmatch(r"what(?:'s| is) (?:the )?" + app_re + r"(?:'s|s)? volume(?: at)?", t) \
            or re.fullmatch(r"how loud is (?:the )?" + app_re, t)
        if m:
            return [("app_volume", {"app": m.group("app"), "action": "get"})]

        # anything else that names an app and is about loudness: "increase the volume on spotify",
        # "turn up spotify's volume a bit", "can you lower spotify by 20", "max out the music"
        hit = app_volume_request(t)
        if hit:
            return [("app_volume", hit)]


    return None
