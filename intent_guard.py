"""Evidence checks on proposed effects. Never generate actions from text here."""
import difflib
import re
import semantic_intent
from app_registry import APP_ALIASES, PLANNER_TARGETS, MIXER_APPS

_SINGLE_WORD_APPS = tuple(sorted({name for name in set(PLANNER_TARGETS) | set(MIXER_APPS) if " " not in name}))
_CORRECTION_SPLIT_RE = re.compile(r"\b(?:i meant|make that|actually(?: make it)?|no make it|wait no|no wait|never ?mind|sorry(?: make it)?)\b")


def mentions(text, name):
    return bool(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text))


def app_names(text):
    names = {name for name in set(PLANNER_TARGETS) | set(MIXER_APPS) if mentions(text, name)}
    names.update(key for alias, key in APP_ALIASES.items() if mentions(text, alias))
    if re.search(r"\b(?:vs ?code|visual studio code)\b", text):
        names.add("vscode")
    if "intellij" in text:
        names.add("intellij")
    # Conservative 1-edit typo tolerance for single-word app names (e.g. notpad -> notepad, discrod -> discord)
    for tok in re.findall(r"[a-z]{5,16}", text):
        if tok in names:
            continue
        hit = difflib.get_close_matches(tok, _SINGLE_WORD_APPS, n=1, cutoff=0.82)
        if hit:
            names.add(hit[0])
    return names


def preserve_playback(text):
    """Explicit silence plus ongoing playback is an audio-only constraint."""
    phrase = " ".join(text.casefold().strip(" .!?").replace(",", " ").split())
    match = re.fullmatch(
        r"(?:please )?(?:mute ([a-z]+)|([a-z]+) (?:sound|audio) off(?: karo| chey)?|"
        r"([a-z]+) (?:ko )?mute(?: karo| chey)?) "
        r"(?:(?:but|and) )?(?:keep (?:the |my )?(?:song|track|music|video) (?:running|playing)|"
        r"(?:don't|dont|do not) pause(?: it)?)", phrase)
    if match:
        from informal_language import app
        return app(next(x for x in match.groups() if x),MIXER_APPS)
    return None


def volume_values(text):
    """Reuse the local number parser for explicit quantities and numeric exclusions."""
    # In "that one 25 percent" one is a pronoun. Keep actual values such as
    # "that one percent" and "one hundred" intact.
    text = re.sub(r"\b(this|that|the other) one (?=(?:to |at )?\d)",r"\1 ",text)
    words = re.findall(r"[a-z]+|\d+", text)
    values = set()
    i = 0
    while i < len(words):
        start = i
        pair = " ".join(words[i:i+2])
        value = semantic_intent.number(pair)
        if value is not None and i + 1 < len(words):
            i += 2
        else:
            word = words[i]
            value = {"quarter":25, "half":50}.get(word, semantic_intent.number(word))
            if word in {"a", "an"}:
                value = None
            i += 1
        if value is None or (start and words[start-1] == "not"):
            continue
        if i < len(words) and words[i].startswith(("min", "sec", "hour", "notch", "step")):
            continue
        values.add(value)
    return values


def explicit_duration(text):
    """Find the longest parseable interval, including spoken numbers and fractions."""
    text = re.sub(r"\b(hours?|minutes?) (?:n|nd) a half\b",r"\1 and a half",text)
    words = re.sub(r"(?<=[a-z0-9])-(?=(?:hour|minute|second))", " ", text).split()
    spans = []
    for end, word in enumerate(words):
        if not re.fullmatch(r"(?:hours?|hrs?|minutes?|mins?|seconds?|secs?)", word):
            continue
        for start in range(max(end-10, 0), end):
            stop = end + (4 if words[end+1:end+4] == ["and","a","half"] else 1)
            seconds = semantic_intent.duration(" ".join(words[start:stop]))
            if seconds is not None:
                spans = [s for s in spans if s[1] < start]
                spans.append((start, end, seconds))
                break
    return spans[0][2] if len(spans)==1 else None


def _negation_violated(text, step, app, verb):
    """Reject a step ONLY when it actually violates a negated verb/target in text."""
    if step.tool == "timer_start" and re.search(
            r"\b(?:do not|don't|never|dont|avoid)\s+(?:set|start|create|run|begin)\b[^,;.]*\b(?:timer|countdown|alarm)\b", text):
        return True
    if step.tool == "window_action" and re.search(
            r"\b(?:look for|check|whether|inspect|without launching|without opening)\b", text
    ) and not re.search(r"\b(?:maximize|minimize|restore|focus|open if|launch if)\b", text):
        return True
    for neg_verb, rest in re.findall(
        r"\b(?:do not|don't|never|dont)\s+(open|launch|start|set|run|play|change|mute|unmute|touch|switch)\b([^,;.!?]*)",
        text,
    ):
        rest_apps = app_names(rest.split(" and ")[0])
        if neg_verb == "mute" and step.tool in {"app_volume", "system_volume", "chrome_video"} and verb == "mute":
            if not rest_apps or not app or app in rest_apps:
                return True
        if neg_verb == "unmute" and step.tool in {"app_volume", "system_volume", "chrome_video"} and verb == "unmute":
            if not rest_apps or not app or app in rest_apps:
                return True
        if neg_verb in {"open", "launch", "start"} and (verb == "open" or verb.startswith("open_")):
            if not rest_apps or app in rest_apps:
                return True
        if neg_verb == "play" and step.tool in {"spotify_play", "media_control", "youtube_search_play", "chrome_video"} and verb in {"play", ""}:
            return True
        if neg_verb == "run" and step.tool == "dev_project" and verb == "run_tests":
            return True
        if neg_verb in {"set", "change", "touch", "switch"}:
            if rest_apps and app in rest_apps:
                return True
            if not rest_apps and (not app or not re.search(r"\b(?:system|master|laptop|computer)\b", rest)):
                return True
    return False


APP_AUDIO_SCOPE = "I could not match the system-wide change to the named app. Which audio target did you mean?"


def mismatch(text, steps, snapshot, *, semantic_review=False):
    """Conservative veto of unsupported targets, contrary quantities and unrequested effects."""
    text = text.casefold().replace("’", "'")
    if not steps:
        return ""
    only_mute = preserve_playback(text)
    if only_mute and (len(steps) != 1 or steps[0].tool != "app_volume"
                      or steps[0].args != {"app":only_mute, "action":"mute"}):
        return "Only mute the named app and preserve playback."
    parts = re.split(r"\b(?:and then|then|afterwards|also|otherwise|and)\b|[,;]", text)
    named = app_names(text)
    if only_mute:
        named.add(only_mute)
    excluded = set()
    for phrase in re.findall(r"\b(?:not|never|don't|dont|do not|instead of|rather than|except|leave)\s+([^,;.]+)", text):
        excluded.update(app_names(phrase.split(" and ")[0]))
    recent = snapshot.get("recent_control")
    if isinstance(recent, dict):
        recent = recent.get("target")
    audio_raw = snapshot.get("active_audio_apps", {})
    if isinstance(audio_raw, dict):
        audio_map = audio_raw
    elif isinstance(audio_raw, list):
        audio_map = {item["app"]: item for item in audio_raw if isinstance(item, dict) and item.get("app")}
    else:
        audio_map = {}
    playing = [app for app, state in audio_map.items() if isinstance(state, dict) and state.get("playing")]
    for step in steps:
        a, tool = step.args, step.tool
        verb = a.get("action", "")
        app = a.get("app")
        if tool == "dev_project" and verb.startswith("open_"):
            app = verb[5:]
        if app == "vscode":
            app = "vs code"
        if app in excluded:
            return "That target was excluded. Which app should I use?"
        if tool == "chrome_tab" and not mentions(text, a["name"].casefold()):
            return "Which tab should I select?"
        if tool == "chrome_youtube_tab" and not re.search(r"\byou ?tube\b",text):
            return "Which browser tab should I use?"
        if tool == "screen_vision" and not re.search(r"\b(?:vision|screen|wallpaper|desktop|look|see|window)\b", text):
            return "Which window should I inspect?"
        if step.read_only:
            if app and named and app not in named:
                return "Which app should I inspect?"
            continue
        if re.match(r"^(?:explain|what are|how (?:do|can|would)|write a |describe|tell me about)\b", text):
            return "Do you want an explanation or should I perform the action?"
        if tool in {"app_volume", "system_volume"} and re.search(
                r"\b(?:reading|readout|how loud|what (?:is|percentage)|check|inspect|report)\b", text
        ) and not re.search(r"\b(?:set|turn|adjust|change|lower|raise|increase|reduce|mute|unmute)\b", text):
            return "You asked for a reading. I won't change the audio."
        if _negation_violated(text, step, app, verb):
            return "Please specify the actions you want me to take."
        if app and app not in named:
            named_audio = named & set(MIXER_APPS)
            implicit_audio = (
                tool == "app_volume" and not named_audio
                and (recent == app or (not recent and playing == [app]))
            )
            media_clauses = [p for p in parts if re.search(r"\b(?:music|song|track|tunes|playlist|play|pause|resume|continue|skip|next|previous)\b", p)]
            media_named_apps = set().union(*(app_names(p) & set(MIXER_APPS) for p in media_clauses)) if media_clauses else set()
            implicit_media = (
                tool == "media_control" and not media_named_apps
                and (
                    recent == app
                    or playing == [app]
                    or (app in audio_map and len(audio_map) == 1)
                    or (app == "spotify" and bool(re.search(r"\b(?:music|song|track|tunes|playlist)\b", text)))
                )
            )
            preferred = tool == "dev_project" and snapshot.get("preferred_ide") == app and not named
            implicit_utility = (
                semantic_review and not named and tool == "desktop_app" and verb == "open"
                and app in {"notepad", "calculator", "paint", "settings", "file explorer"}
            )
            if not (implicit_audio or implicit_media or preferred or implicit_utility):
                return "Which app should I use?"
        if tool in {"desktop_app", "window_action", "dev_project"}:
            relevant = [p for p in parts if app and app in app_names(p)] or [text]
            if verb == "run_tests" and not (semantic_review and snapshot.get("last_verified_tests") and a.get("stack") in {"auto", snapshot["last_verified_tests"]}) and not re.search(r"\b(?:test|tests|suite|builds?|compil\w*)\b", text):
                return "Should I run the project tests?"
            if verb == "open" or verb.startswith("open_"):
                if all(re.search(r"\b(?:check|whether|already|running\?|is there|do i have|focus|foreground|switch|active window)\b", p)
                       and not re.search(r"\b(?:launch|start|fire up|open if|if needed)\b", p) for p in relevant):
                    return "Should I check the existing window or open one?"
                if not semantic_review and not re.search(r"\b(?:open|opening|launch|launching|start|fire up|boot|bring up|pull up|load|ready|get|wake|spin up|coding|workspace)\b", text):
                    return "Should I open the app?"
            if not semantic_review and verb == "focus" and not re.search(r"\b(?:focus|foreground|front|switch|jump|active window|select|take me|bring|activate)\b", text):
                return "Should I switch to the existing window?"
            restores = verb == "restore" and bool(re.search(r"\bun-?minimize\b", text))
            if tool == "window_action" and not restores and verb not in text and (not semantic_review or re.search(r"(?<!un-)(?<!un)\b(?:minimize|maximize|restore)\b", text)):
                return "What window change should I make?"
        if tool in {"app_volume", "system_volume"}:
            if not app and not recent and not named and re.search(r"\b(?:it|that)\b", text) and not re.search(r"\b(?:master|system|speakers?|computer|laptop|pc)\b", text):
                return "Which audio control should I change?"
            audio = [p for p in parts if re.search(r"\b(?:volume|sound|music|tunes|audio|louder|quieter|quiet|silence|mute|unmute|softer|tone|hear|loud|blasting|kill)\b|%|\b\d+\b", p)]
            # Reject contradictory mixed app + system target in the same audio clause (e.g. "set Spotify system volume to 40%")
            for p in audio:
                if (app_names(p) & set(MIXER_APPS)) and re.search(r"\b(?:system|master|computer|pc|laptop)\s+(?:volume|audio|sound)\b", p):
                    return "Did you mean system volume or an app?"
            candidates = [p for p in audio if app in app_names(p)] if app else [
                p for p in audio if not (app_names(p) & set(MIXER_APPS)) or re.search(r"\b(?:system|master|computer|pc|laptop)\b", p)]
            if verb in {"mute", "unmute"}:
                mute_cands = [p for p in candidates if re.search(r"\b(?:mute|unmute|silence|audible|hear|kill)\b", p)]
                if mute_cands:
                    candidates = mute_cands
            if app and not candidates and audio and any((app_names(p) & set(MIXER_APPS)) - {app} for p in audio):
                return "Which app should I change?"
            if not app and not candidates and (named & set(MIXER_APPS)):
                if audio and len(named & set(MIXER_APPS)) == 1:
                    return APP_AUDIO_SCOPE
                return "Did you mean system volume or an app?"
            if not app and recent and recent != "system" and not named and re.search(r"\b(?:it|that|instead)\b", text) and "system" not in text:
                return "Should I use the previous app or the system volume?"
            phrase = " ".join(candidates) or text
            if verb == "mute" and re.search(r"\b(?:is|it's|already|currently|still) muted\b", text):
                return "It sounds like the audio is already muted. Should I unmute it?"
            if not semantic_review and not re.search(r"\b(?:volume|audio|sound|music|tunes|mute|unmute|silence|quiet|quieter|softer|tone|lower|louder|hear|blasting|loud|distracting|turn|drop|raise|reduce|set|speakers?|loudness|quarter)\b|%", phrase) and not recent:
                return "What audio setting should I change?"
            # Check quantities locally even for idioms accepted by semantic review.
            amount = _CORRECTION_SPLIT_RE.split(phrase)[-1]
            numbers = volume_values(amount) or volume_values(phrase)
            if numbers and verb in {"up","down"} and re.search(r"\bto\b", amount) and not re.search(r"\bby\b", amount):
                return "Should I set an absolute volume or adjust it by a percentage?"
            if numbers and (verb not in {"set","down","up"} or numbers != {a.get("percent")}):
                return "Which exact volume should I use?"
            if re.search(r"\b(?:quieter|softer|too loud|blasting|lower|less distracting)\b", phrase):
                state = audio_map.get(app, {}) if app else {}
                level = state.get("volume") if app else snapshot.get("system_volume")
                if verb != "down" and not (verb == "set" and ((level is not None and a["percent"] < level) or (level is None and (numbers or "quarter" in text)))):
                    return "What lower volume should I use?"
            if re.search(r"\b(?:mute|unmute)\b", phrase) and not mentions(phrase,verb):
                return "Should I mute or unmute?"
        if tool in {"chrome_video", "media_control"}:
            if re.search(r"\bpause\b",text) and verb == "play":
                return "Do you want playback paused or started?"
            if re.search(r"\b(?:play|resume)\b",text) and verb == "pause" and "pause" not in text:
                return "Should I start playback?"
        if tool == "timer_start":
            if not semantic_review and not re.search(r"\b(?:timer|countdown|remind|alarm|minutes?|hours?|seconds?)\b", text):
                return "How long should the timer run?"
            timer_tail = _CORRECTION_SPLIT_RE.split(text)[-1]
            duration = explicit_duration(timer_tail.strip(" .?!"))
            if duration is not None and duration != a["seconds"]:
                return "Please confirm the timer duration."
            intervals = re.findall(r"\b(\d+)[ -]*(hour|minute|second)s?\b", timer_tail) or re.findall(r"\b(\d+)[ -]*(hour|minute|second)s?\b", text)
            if duration is None and intervals and sum(int(n)*{"hour":3600,"minute":60,"second":1}[u] for n,u in intervals) != a["seconds"]:
                return "Please confirm the timer duration."
        if tool in {"spotify_play", "media_control", "chrome_video", "youtube_search_play"}:
            if not semantic_review and not re.search(r"\b(?:play|pause|resume|next|skip|previous|stop|music|song|video|watch|listen|put on|mute|unmute)\b",text):
                return "Which media action should I take?"
        if tool == "theme_set" and a["mode"] not in text and (not semantic_review or re.search(r"\b(?:dark|light)\b", text)):
            return "Which theme should I use?"
    return ""


def desktop_mismatch(text, steps):
    """Compare the ordered named targets of a complete desktop request to its plan."""
    text = text.casefold().replace("’", "'")
    # If the user corrected themselves mid-sentence ("open Notepad — wait no, open Settings instead"),
    # compare against the corrected tail when it names a target app.
    tail = _CORRECTION_SPLIT_RE.split(text)[-1]
    if tail != text and app_names(tail):
        text = tail
    spans = []
    for name in PLANNER_TARGETS:
        for alias in [name] + [k for k, v in APP_ALIASES.items() if v == name]:
            for match in re.finditer(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text):
                spans.append((match.start(), -len(alias), name))
    # Use the same one-edit matching as the informal router for ordered spans.
    # Don't discard a misspelled second app when the first is correctly spelled.
    from informal_language import app as resolve_app
    for token in re.finditer(r"\b[a-z]{4,16}\b",text):
        if any(pos <= token.start() < pos-length for pos,length,_ in spans):
            continue
        resolved = resolve_app(token[0],PLANNER_TARGETS)
        if resolved and resolved in app_names(token[0]):
            spans.append((token.start(),-len(token[0]),resolved))
    requested = []
    end = -1
    for start, negative_length, name in sorted(spans):
        if start >= end:
            requested.append(name)
            end = start - negative_length
    # A negated alternative is not a second requested desktop action.
    excluded = set()
    for phrase in re.findall(r"\b(?:not|never|don't|dont|do not|instead of|rather than)\s+([^,;.]+)", text):
        excluded.update(app_names(phrase.split(" and ")[0]))
    requested = [name for name in requested if name not in excluded]
    actual = [s.args["app"] for s in steps if "app" in s.args]
    return bool(requested and actual != requested)
