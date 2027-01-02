"""Conservative local interpretations of informal commands. No IO or model calls."""
import re
from dataclasses import dataclass

from app_registry import APP_ALIASES, MIXER_APPS, PLANNER_TARGETS
import semantic_intent as slots

# Only repair tokens inside recognized command frames. Never rewrite free text.
_WORDS = {
    "opn":"open", "opne":"open", "oen":"open", "openn":"open", "opneing":"open",
    "lanch":"launch", "launc":"launch", "lnch":"launch", "strt":"start",
    "nd":"and", "n":"and", "thn":"then", "pls":"please", "plz":"please",
    "vol":"volume", "volum":"volume", "volme":"volume", "vlume":"volume",
    "mut":"mute", "unmut":"unmute", "tmr":"timer", "timr":"timer",
    "timmer":"timer", "minits":"minutes",
    "seet":"set", "mak":"make", "lil":"little", "littel":"little",
    "dont":"don't", "dnt":"don't", "clse":"close", "cls":"close",
    "minimise":"minimize", "maximise":"maximize", "minimze":"minimize",
    "maximze":"maximize", "swtch":"switch", "resotre":"restore", "aur":"and",
}
_APPS = {"sptfy":"spotify", "spotfy":"spotify", "spoti":"spotify", "chrm":"chrome",
         "chrme":"chrome", "ntpad":"notepad", "vsc":"vs code", "dscord":"discord"}
_NAMES = set(PLANNER_TARGETS) | set(MIXER_APPS)
_PREFIX = re.compile(r"^(?:(?:hey |hi )?(?:gwen|gwn|ven|bro+|bruh+) |(?:can|could|would) (?:u|you) |please )+")
_PROTECTED = re.compile(r"\b(?:remember|note|copy|write|type|paste|forget|password|clipboard|files?|folders?|secret|routine|skill|checkpoint|unless|if|except|without|before|afterwards|instead of|only when|provided)\b")
_NEG = re.compile(r"\b(?:don't|dont|do not|never|not|avoid|skip|no|dnt|don't ever|stop|cancel)\b")


@dataclass(frozen=True)
class Interpretation:
    text: str = ""
    steps: tuple = ()
    question: str = ""
    alias: tuple | None = None
    music: bool = False


def _near(word, name):
    """A single substitution, adjacent swap, insertion or deletion."""
    if min(len(word), len(name)) < 5 or abs(len(word)-len(name)) > 1:
        return False
    if len(word) != len(name):
        short, long = sorted((word, name), key=len)
        return any(long[:i] + long[i+1:] == short for i in range(len(long)))
    diff = [i for i, pair in enumerate(zip(word, name)) if pair[0] != pair[1]]
    if len(diff) == 1:
        return True
    return (len(diff) == 2 and diff[1] == diff[0]+1 and
            word[diff[0]:diff[1]+1] == name[diff[0]:diff[1]+1][::-1])


def app(raw, choices):
    if raw in choices:
        return raw
    key = _APPS.get(raw, APP_ALIASES.get(raw))
    if key in choices:
        return key
    if not raw.isalpha() or raw in {"paint", "point", "print", "brave", "brake", "grave", "please"}:
        return None
    matches = [name for name in choices if len(name) >= 6 and _near(raw, name)]
    return matches[0] if len(matches) == 1 else None


def _step(tool, **args):
    return {"tool":tool, "args":args}


def _volume(target, action, value=None):
    args = {"action":action}
    if value is not None:
        args["percent"] = value
    if target != "system":
        args["app"] = target
    suffix = f" to {value}%" if action == "set" else ""
    return Interpretation(f"{action} {target} volume{suffix}",
                          (_step("system_volume" if target == "system" else "app_volume", **args),))


def remember(memory, task_id, steps):
    """Store only validated control slots in RAM. A task ID alone never authorizes reuse."""
    if not task_id or not memory or len(steps) != 1:
        return
    s = steps[0]
    target = s.args.get("app")
    if s.tool == "system_volume":
        target = "system"
    elif s.tool == "desktop_app" and s.args.get("action") in {"open", "focus"}:
        if target not in MIXER_APPS:
            return
    elif s.tool != "app_volume":
        return
    memory.last_language_control = (task_id, target, s.args["action"], s.args.get("percent"))


def _followup(cmd, memory):
    same = re.fullmatch(r"(?:now |and )?(?:do |make )?(?:the )?same (?:for|on|with) (.+)", cmd)
    relative = re.fullmatch(r"(?:(?:nah+|no|now|actually) )?(?:make it )?(?:a )?little (more|less|louder|quieter)", cmd)
    absolute = re.fullmatch(r"(?:(?:nah+|now|actually) )?make (?:it|that) (?:to )?(\d{1,3})%?", cmd)
    if not (same or relative or absolute):
        return None
    saved = getattr(memory, "last_language_control", None)
    last = slots.previous_task(memory) if saved else None
    if not (last and last.verified and last.task_id == saved[0]):
        if same or relative:
            return Interpretation(question="Which setting and app should I change?")
        return None
    _, target, action, value = saved
    if same:
        other = app(same[1], MIXER_APPS)
        if not other or action not in {"set", "mute", "unmute"}:
            return Interpretation(question="Which volume or mute setting should I use?")
        return _volume(other, action, value)
    if relative:
        if action != "set" or type(value) is not int:
            return Interpretation(question="Which volume should I adjust?")
        up = relative[1] in {"more", "louder"}
        if (up and value >= 85) or (not up and value == 0):
            return Interpretation(question="The last level is at the adjustment limit. What exact level do you want?")
        return _volume(target, "set", min(85, value+10) if up else max(0, value-10))
    if action in {"open", "focus"} and target != "spotify":
        return None
    # Preserve existing online resolution of explicit audio follow-ups.
    if action not in {"open", "focus"} and not cmd.startswith("nah") and last.route_kind != "informal":
        return None
    return _volume(target, "set", int(absolute[1]))


def _everyday_sequence(cmd):
    """Resolve complete, bounded clauses together. An unknown clause rejects the whole shortcut."""
    parts = re.split(r" (?:and then|then|and|phir) (?!a half\b)", cmd)
    if len(parts) > 6:
        return None
    steps, labels = [], []
    previous = None
    translated = False
    for part in parts:
        part = part.removeprefix("now ").removeprefix("please ")
        if (steps and steps[-1]["args"].get("action") == "open"
                and app(part, PLANNER_TARGETS)):
            part = "open " + part
        reverse = re.fullmatch(r"(.+?) (kholo|open karo|open chey|open cheyyi|minimize karo|maximize karo|mute karo|unmute karo)", part)
        if reverse:
            translated = True
            verb = reverse[2].split()[0]
            part = ("open" if verb == "kholo" else verb) + " " + reverse[1]
        action = re.fullmatch(r"(open|launch|switch to|focus|minimize|maximize|restore|mute|unmute) (?:the )?(.+)", part)
        if action:
            verb, name = action.groups()
            if verb in {"open", "launch"} and name in {"notepad for notes", "notepad for taking notes"}:
                name = "notepad"
                translated = True
            audio = verb in {"mute", "unmute"}
            choices = MIXER_APPS if audio else PLANNER_TARGETS
            if name in {"it", "that window", "that app"}:
                if not steps:
                    return None
                if previous not in choices:
                    return Interpretation(question="Which app do you mean?")
                target = previous
            else:
                target = app(name, choices)
            if target is None:
                return None
            if audio:
                step = _step("app_volume", action=verb, app=target)
            elif verb in {"minimize", "maximize", "restore"}:
                step = _step("window_action", action=verb, app=target)
            else:
                verb = "open" if verb in {"open", "launch"} else "focus"
                step = _step("desktop_app", action=verb, app=target)
            label = f"{verb} {target}"
            previous = target
        elif len(parts) > 1:
            timer = re.fullmatch(r"(?:set|start) (?:a )?(?:timer for (.+)|(.+?) timer)", part)
            volume = re.fullmatch(r"(?:set|put|make|turn) (?:the )?(.+?) (?:to |at )?([0-9]+|[a-z-]+(?: [a-z]+)?)\s*(?:%|percent)", part)
            if timer and (seconds := slots.duration(timer[1] or timer[2])):
                label = f"start a timer for {seconds} seconds"
                step = _step("timer_start", seconds=seconds)
                previous = None
            elif volume and (number := slots.number(volume[2])) is not None:
                name = volume[1].removesuffix(" volume")
                target = ("system" if name in {"volume", "system", "master", "laptop"}
                          else previous if name in {"it", "its"} else app(name, MIXER_APPS))
                if target != "system" and target not in MIXER_APPS:
                    return None
                if number > 100:
                    return Interpretation(question="Choose a volume from 0 to 100%.")
                setting = _volume(target, "set", number)
                label, step = setting.text, setting.steps[0]
                previous = target
            else:
                return None
        else:
            return None
        if step in steps:
            return Interpretation(question="I heard the same action twice. Which steps should I run?")
        labels.append(label)
        steps.append(step)
    if all(s["tool"] == "desktop_app" and s["args"]["action"] == "open" for s in steps) and not translated:
        return None  # Existing launch and list handlers preserve their route contracts.
    if len(steps) == 1 and not translated and steps[0]["tool"] != "window_action":
        return None
    return Interpretation(" then ".join(labels), tuple(steps))


def control_idiom(text):
    """Only whole sentences with a known app. No free-text arguments, paths or recipients."""
    cmd = " ".join(text.casefold().replace("’", "'").strip(" .!?").split())
    cmd = _PREFIX.sub("", cmd).removesuffix(" please")
    check = re.fullmatch(r"(?:find out if|check if|tell me if|is) (.+?) (?:is )?(?:already |still )?(?:up|open|running)", cmd)
    if check and (target := app(check[1], PLANNER_TARGETS)):
        return Interpretation(f"check {target}", (_step("desktop_app", action="check", app=target),))
    minimize = re.fullmatch(r"(?:put|send|move) (.+?) (?:down )?to (?:the )?task ?bar", cmd)
    if minimize and minimize[1] in PLANNER_TARGETS:
        return Interpretation(f"minimize {minimize[1]}", (_step("window_action", action="minimize", app=minimize[1]),))
    unmute = re.fullmatch(r"remove (.+?)'s mute setting", cmd)
    if unmute and unmute[1] in MIXER_APPS:
        return _volume(unmute[1], "unmute")


def interpret(text, memory=None):
    if not text or len(text) > 350 or not re.fullmatch(r"[a-zA-Z0-9 ’'%,.!?-]+", text):
        return None
    raw = " ".join(text.casefold().replace("’", "'").strip(" .!?").split())
    if _PROTECTED.search(raw):
        return None
    cmd = re.sub("[a-z]+", lambda m: _WORDS.get(m[0], m[0]), raw.replace(",", " "))
    cmd = _PREFIX.sub("", " ".join(cmd.split())).removesuffix(" please")
    aliases = getattr(memory, "language_aliases", None)
    if isinstance(aliases, dict):
        teach = re.fullmatch(r"when i say ([a-z]{3,18}) (?:i )?mean ([a-z ]+)", raw.replace(", ", " "))
        if teach:
            word, target = teach.groups()
            if (word in _WORDS or word in _WORDS.values() or word in _NAMES or word in APP_ALIASES
                    or word in _APPS or _NEG.search(word) or target not in PLANNER_TARGETS):
                return Interpretation(question="Choose a new nickname and an exact supported app name.")
            return Interpretation(alias=(word, target))
        use = re.fullmatch(r"(?:open|launch) ([a-z]+)", cmd)
        if use and use[1] in aliases and aliases[use[1]] in PLANNER_TARGETS:
            target = aliases[use[1]]
            return Interpretation("open "+target, (_step("desktop_app", action="open", app=target),))
    follow = _followup(cmd, memory)
    if follow:
        return follow
    # Anchor the whole request so a title, quoted instruction or exclusion cannot trigger a control.
    if re.fullmatch(r"(?:find|check|show|tell me|what is|what's) (?:my |the )?(?:current )?"
                    r"(?:speaker|system|laptop|master) (?:volume|percentage|volume level)", cmd):
        return _volume("system", "get")
    minimize = re.fullmatch(r"leave (.+?) (?:running |open )?but minimi[sz]ed", cmd)
    if minimize and (target := app(minimize[1], PLANNER_TARGETS)):
        return Interpretation(f"minimize {target}", (_step("window_action", action="minimize", app=target),))
    unmute = re.fullmatch(r"(?:take (.+?) off mute|undo (?:the )?mute on (.+?)|(.+?) ko unmute karo)", cmd)
    if unmute and (target := app(next(x for x in unmute.groups() if x), MIXER_APPS)):
        return _volume(target, "unmute")
    silence = re.fullmatch(r"(?:zero noise from (.+?) (?:please )?mute it|(.+?) ko mute karo)", cmd)
    if silence and (target := app(silence[1] or silence[2], MIXER_APPS)):
        return _volume(target, "mute")
    if re.fullmatch(r"stop spotify (?:here|at this point|for now) so i can resume(?: later)?", cmd):
        return Interpretation("pause spotify", (_step("media_control", action="pause", app="spotify"),))
    # Explicitly negated close plus a separate positive mute. No generic negation removal.
    m = re.fullmatch(r"(?:don't|do not) close ([a-z]+) (?:and |but )?(?:just )?(?:mute it|make it silent)", cmd)
    if m and (target := app(m[1], MIXER_APPS)):
        return _volume(target, "mute")
    correction = re.fullmatch(r"open ([a-z]+) (?:wait no|no wait|nah+|i meant) (?:open )?([a-z]+)(?: instead)?", cmd)
    if correction and app(correction[1], PLANNER_TARGETS) and (target := app(correction[2], PLANNER_TARGETS)):
        return Interpretation("open "+target, (_step("desktop_app", action="open", app=target),))
    if re.fullmatch(r"(?:(?:i can't|i cant) hear (?:my )?(?:friends|frnds|call|professor) (?:properly )?(?:because )?"
                    r"(?:this |the )?music (?:is |iz )?(?:way |too |damn )*loud|"
                    r"(?:this |the )?music (?:is |iz )?(?:way )?too (?:damn )?loud)(?: rn)?", cmd):
        return Interpretation("lower the music volume", music=True)
    if re.fullmatch(r"(?:open|launch) [a-z]+ (?:or|maybe) [a-z]+", cmd):
        return Interpretation(question="Which one should I open?")
    if _NEG.search(cmd):
        if re.match(r"(?:don't|do not|never) (?:open|launch|close|mute|play|ply|start) ", cmd) and cmd != raw and not re.search(r"\b(?:and|but|instead|just)\b", cmd):
            return Interpretation(question="I won't perform that action.")
        return None

    sequence = _everyday_sequence(cmd)
    if sequence:
        return sequence

    # Extract payload from the original text, never from repaired command tokens.
    plain = _PREFIX.sub("", raw)
    song = re.fullmatch(r"(?:opn|opne|open|launch) ([a-z]+) (?:and|nd|n|then) (?:play|ply) (.+)", plain)
    video = re.fullmatch(r"(?:opn |open )?(?:yt|youtube) (?:search|srch) (?:for )?(.+?) (?:and|nd|n|then) (?:play|ply) (?:the )?(?:first|frst|1st)(?: video| result| vid| one)?", plain)
    if song and app(song[1], PLANNER_TARGETS) != "spotify":
        song = None
    if song or video:
        original = " ".join(text.strip(" .!?").split())
        match, group = (song, 2) if song else (video, 1)
        offset = len(original) - len(plain)
        query = original[offset+match.start(group):offset+match.end(group)]
        if re.search(r"[,!?]|\b(?:and|nd|then|also|but|open|close|delete|send|run|mute|set|pause|playlist|album|artist|opn|ply|thn|clse|unmute|switch|change|plus)\b", query, re.I):
            return None
        if video:
            query = re.sub(r"\bspringbot tut\b", "spring boot tutorial", query, flags=re.I)
            return Interpretation(f"search youtube for {query} and play the first video",
                                  (_step("youtube_search_play", query=query),))
        return Interpretation(f"open spotify then play {query}", (
            _step("desktop_app", action="open", app="spotify"),
            _step("spotify_play", kind="track", query=query)))

    mixed = re.fullmatch(r"(?:open|launch) ([a-z]+) (?:and then|and|then) (?:set|make|turn) (?:it|its volume|[a-z]+ volume) (?:to )?(\d{1,3})%?", cmd)
    if mixed and (target := app(mixed[1], MIXER_APPS)) and target in PLANNER_TARGETS:
        named = re.search(r"(?:set|turn|make) ([a-z]+) volume", cmd)
        if (named and named[1] != "its" and app(named[1], MIXER_APPS) != target):
            return None
        volume = _volume(target, "set", int(mixed[2]))
        return Interpretation(f"open {target} then {volume.text}", (
            _step("desktop_app", action="open", app=target), *volume.steps))
    m = re.fullmatch(r"(?:open|launch|start|fire up|pull up|bring up) (.+)", cmd)
    reverse = re.fullmatch(r"([a-z]+) (?:open (?:chey|cheyyi|karo)|please open)", cmd)
    if m or reverse:
        names = re.split(r" (?:and then|and|then) (?:open |launch )?", m[1] if m else reverse[1])
        targets = [app(n, PLANNER_TARGETS) for n in names]
        if (all(targets) and len(targets) <= 8 and len(set(targets)) == len(targets)
                and (cmd != raw or reverse or names != targets)):
            return Interpretation(" then ".join("open "+t for t in targets),
                                  tuple(_step("desktop_app", action="open", app=t) for t in targets))

    m = re.fullmatch(r"(?:set |make |put |turn )?(?:my )?([a-z]+)(?: volume)? (?:to |at )?(\d{1,3})%?(?: percent)?", cmd)
    if (m and (target := app(m[1], MIXER_APPS)) and (cmd != raw or target != m[1])
            and ("volume" in cmd or "%" in cmd or "percent" in cmd or " to " in cmd)):
        return _volume(target, "set", int(m[2]))
    m = re.fullmatch(r"([a-z]+) (?:is |iz )?(?:way |so |too |damn )+loud(?: rn)?", cmd)
    if m and (target := app(m[1], MIXER_APPS)):
        return _volume(target, "down")
    m = re.fullmatch(r"([a-z]+) (?:lo )?(?:sound|volume) (tagginchu|thagginchu|kam karo|penchu|badhao)", cmd)
    if m and (target := app(m[1], MIXER_APPS)):
        return _volume(target, "up" if m[2] in {"penchu", "badhao"} else "down")
    m = re.fullmatch(r"(mute|unmute) ([a-z]+)", cmd)
    if m and (target := app(m[2], MIXER_APPS)) and (cmd != raw or target != m[2]):
        return _volume(target, m[1])
    m = re.fullmatch(r"(?:(?:set|start) )?(?:a )?timer (?:for )?(.+)", cmd)
    if m and cmd != raw and (seconds := slots.duration(m[1])):
        return Interpretation(f"start a timer for {seconds} seconds", (_step("timer_start", seconds=seconds),))
    return None
