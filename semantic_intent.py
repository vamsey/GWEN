"""Resolve local argument slots and constraints before dispatch. Never execute here."""
from dataclasses import dataclass
import re
import time

from app_registry import APP_ALIASES, MIXER_APPS, PLANNER_TARGETS
from task_context import Clarify

_UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_NUM = {w: i for i, w in enumerate(_UNITS)}
_NUM.update({w: i*10 for i, w in enumerate(_TENS, 2)})
_NUM.update({"a": 1, "an": 1, "one hundred": 100, "a hundred": 100})
_APP = "(?:" + "|".join(map(re.escape, MIXER_APPS)) + ")"
_SOUND = r"(?:sound|volume|audio)(?: level)?"
_CONTROL = re.compile(
    rf"(?:(?:set|turn|put|dial|drop|bump|bring|lower|raise|reduce|increase|change|make|adjust) )?"
    rf"(?:the |my )?(?P<target>(?:(?:system|master|computer|pc|laptop|windows) )?{_SOUND}"
    rf"(?: (?:for|of|on) {_APP})?|{_APP}(?:'s)?(?: {_SOUND})?|it|that|its volume)"
    r"(?: up| down)? (?:to |at |on )?(?P<amount>.+)")
_TIMER = re.compile(r"(?:give me|start|set|create|begin|put on)(?: me)? (?:a |an )?(?:timer for (.+)|(.+?) timer)")
_TESTS = r"(?:(?:my|the) )?(?:(maven|gradle|project|unit|spring boot) )?tests"
_LAUNCH = r"(?:bring up|launch|open|start|pull up|fire up) (.+?)"
_OUTCOMES = {"pass": "pass", "succeed": "pass", "success": "pass", "green": "pass",
             "fail": "fail", "failure": "fail", "red": "fail"}
_ACTION = r"(?:open|launch|switch|start|set|turn|make|raise|lower|bring|play|run|change|minimize|maximize|close|put|fire|pull|focus)"
_GUARD = re.compile(r"\b(?:if|unless|provided|only when|only on|on success|on failure|except|without|never|not|don't|dont|avoid|skip|instead of|as long as)\b")


@dataclass(frozen=True)
class Intent:
    route: str
    text: str


def number(raw):
    raw = raw.strip()
    if re.fullmatch(r"[0-9]{1,5}", raw):
        return int(raw)
    words = raw.replace("-", " ")
    if words in _NUM:
        return _NUM[words]
    first, _, last = words.partition(" ")
    if first in _TENS and last in _UNITS[1:10]:
        return _NUM[first] + _NUM[last]
    return None


def reconcile_mixer(cmd, args):
    """Check a loose media match against an explicit absolute or corrected amount."""
    parts = re.split(r"\b(?:i meant|make that|actually make it)\b", cmd)
    absolute = re.search(r"\b(?:up|down) to (.+)$", cmd)
    if len(parts) == 1 and not absolute:
        if len(set(re.findall(r"\b\d+\b", cmd))) > 1:
            raise Clarify("Which single volume should I use?")
        return args
    raw = parts[-1] if len(parts) > 1 else absolute[1]
    raw = re.sub(r"\s*(?:%|percent|per cent)?(?: volume)?(?: please)?[.?!]?$", "", raw.strip())
    value = number(raw)
    if (value is None or not 0 <= value <= 100 or raw in {"a", "an"}
            or len(parts) > 2 or args["action"] not in {"up", "down", "set"}
            or (len(parts) > 1 and args["action"] != "set")):
        raise Clarify("What exact volume should I set?")
    return {**args, "action": "set", "percent": value}


def duration(raw):
    raw = re.sub(r"(?<=\d)-(?=[a-z])", " ", raw).replace(" plus ", " and ")
    quarter = re.fullmatch(r"(?:a |one )?quarter (?:of )?(?:an? )?(hour|minute)", raw)
    if quarter:
        return 900 if quarter[1] == "hour" else 15
    half = re.fullmatch(r"half (?:an? )?(hour|minute)", raw)
    if half:
        return 1800 if half[1] == "hour" else 30
    mixed = re.fullmatch(r"(.+?) (?:and a half (minutes?|hours?)|(minutes?|hours?) and a half)", raw)
    if mixed:
        count = number(mixed[1])
        if count is None or count < 1:
            return None
        seconds = (count * 2 + 1) * (1800 if (mixed[2] or mixed[3]).startswith("hour") else 30)
        return seconds if seconds <= 86400 else None
    parts = re.split(r"(?:(?<=hours)|(?<=hour)|(?<=hrs)|(?<=hr)|(?<=minutes)|(?<=minute)|(?<=min)|(?<=mins)) (?:and )?", raw)
    seconds = 0
    previous = 86400
    for part in parts:
        m = re.fullmatch(r"(.+?)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)", part)
        if not m:
            return None
        count = number(m[1])
        factor = {"h":3600, "m":60, "s":1}[m[2][0]]
        if count is None or count < 1 or factor >= previous:
            return None
        seconds += count * factor
        previous = factor
    return seconds if 1 <= seconds <= 86400 else None


def previous_task(memory, *, current_turn_id=None):
    if memory is None:
        return None
    turns = memory.conversation.all_turns(include_cancelled=True)
    # Qt begins the incoming turn before the worker collects its snapshot.
    # Skip only that exact active turn. A cancelled or unrelated turn breaks continuity.
    if (current_turn_id and turns and turns[-1].turn_id == current_turn_id
            and turns[-1].status == "active"):
        turns = turns[:-1]
    last = turns[-1] if turns else None
    if not (last and last.status == "completed" and last.completed_at and last.task_id
            and 0 <= time.time() - last.completed_at < 600):
        return None
    task = memory.working.get_task(last.task_id)
    return task if task and task.turn_id == last.turn_id else None


def project_binding(memory):
    """Opaque local identity. Never include this value in model snapshots."""
    if memory is None:
        return ""
    project = memory.project.get()
    if project is None:
        return ""
    return project.project_id if isinstance(project.project_id, str) else ""


def last_tests(memory, current_turn_id=None):
    task = previous_task(memory, current_turn_id=current_turn_id)
    if task is None:
        return None
    steps = list(task.completed_steps) + list(task.failed_steps)
    if not steps:
        return None
    last = max(steps, key=lambda s: s.timestamp)
    if not last.verified or last.kind != "run_tests" or not last.target:
        return None
    if last.target != project_binding(memory):
        return None
    stack = memory.project.get().build_system
    return stack if stack in {"maven", "gradle"} else None


def last_control(memory, *, current_turn_id=None):
    task = previous_task(memory, current_turn_id=current_turn_id)
    if not (task and task.verified and task.completed_steps):
        return None
    step = task.completed_steps[-1]
    if step.verified and step.kind in ("mixer", "volume", "media"):
        if step.target in MIXER_APPS:
            return step.target
        if step.kind == "volume":
            return "system"
    return None


def _app(raw):
    key = APP_ALIASES.get(raw, raw)
    if key not in PLANNER_TARGETS:
        raise Clarify("Which supported Windows app should I use?")
    return key


def conditional(cmd):
    m = re.fullmatch(rf"if {_TESTS} (pass|fail|succeed) (?:then )?{_LAUNCH}", cmd)
    if not m:
        m = re.fullmatch(rf"(?:run|execute) {_TESTS} (?:and |then |and then )?(?:only )?if (?:they|the tests|tests) (pass|fail|succeed) (?:then )?{_LAUNCH}", cmd)
    if m:
        stack, state, target = m.groups()
    else:
        m = re.fullmatch(rf"(?:run|execute) {_TESTS} (?:and then |then |and )?{_LAUNCH} (?:only )?(?:(?:if|when) (?:they|the tests|tests) |on )(fail|pass|failure|success|succeed)", cmd)
        if not m:
            return None
        stack, target, state = m.groups()
    return Intent("goal", f"run {stack or 'project'} tests then if they {_OUTCOMES[state]} open {_app(target)}")


_FAST_MUTE_RE = re.compile(
    r"^(?:actually |now |please )?(mute|unmute|silence) (?:it|that|the sound|the audio|the volume)(?: please| now)?$"
)
_FAST_REL_RE = re.compile(
    r"^(?:actually |now |please )?(?:(?:make|turn|bring|dial|bump|take|lower|raise|drop) (?:it|that) )?"
    r"(?:a (?:bit|little) )?"
    r"(louder|quieter|softer|up|down)(?: a (?:bit|little|notch))?$"
)


def _fast_followup_control(cmd, memory):
    """Zero-token local resolution for 'mute it', 'unmute it', 'louder', 'quieter', 'turn it down/up'
    when a verified recent audio control exists within 10 minutes. Returns None if no recent
    control exists so implicit situational prompts can still reach general_reasoner."""
    m_mute = _FAST_MUTE_RE.fullmatch(cmd)
    if m_mute:
        target = last_control(memory)
        if not target:
            return None
        verb = "unmute" if m_mute.group(1) == "unmute" else "mute"
        if target == "system":
            return Intent("tool", verb)
        return Intent("media", f"{verb} {target}")

    m_rel = _FAST_REL_RE.fullmatch(cmd)
    if m_rel:
        # Guard bare "up"/"down" without a verb (e.g. "up" alone is not a volume command)
        if cmd in {"up", "down"}:
            return None
        target = last_control(memory)
        if not target:
            return None
        direction = "up" if m_rel.group(1) in {"louder", "up"} else "down"
        if target == "system":
            return Intent("tool", f"volume {direction}")
        return Intent("media", f"turn {target} {direction}")
    return None


def control(cmd, memory):
    fast = _fast_followup_control(cmd, memory)
    if fast is not None:
        return fast
    cmd = re.sub(r"^(?:actually |no |sorry )(?:please )?(?=(?:set|turn|put|make|change) )", "", cmd)
    correction = re.fullmatch(r"(?:no |actually |sorry |i meant |make that )(?:(?:make|set) (?:it|that) )?(?:to )?(.+)", cmd)
    if correction and number(re.sub(r"\s*(?:%|percent)$", "", correction[1])) is not None:
        cmd = "make it " + correction[1]
    m = _CONTROL.fullmatch(cmd)
    if not m:
        return None
    label, amount = m.groups()
    if cmd.startswith(label+" ") and (label in ("it", "that", "its volume") or label in MIXER_APPS):
        return None
    if re.match(r"(?:and|then|also|plus|followed by) ", amount):
        return None
    def percent(value):
        raw = re.sub(r"\s*(?:%|percent|per cent)$", "", value)
        return number(raw) if raw not in ("a", "an") else None
    amounts = re.split(r" (?:no |actually |sorry )?(?:make (?:it|that)|i meant) ", amount)
    values = [percent(a) for a in amounts]
    if len(values) > 2 or None in values:
        if re.search(r"\b(?:then|and|also|plus|afterwards)\b", amount):
            return None
        if re.match(r"(?:set|turn|raise|make|change|put|dial|lower|drop|reduce|adjust|increase|bump|bring) ", cmd) and (
                re.search(r"\d|%|\bpercent\b", amount) or "volume" in label):
            raise Clarify("What exact volume percentage should I use, from 0 to 100?")
        return None
    if not 0 <= values[-1] <= 100:
        raise Clarify("Choose a volume from 0 to 100%.")
    if label in ("it", "that", "its volume"):
        target = last_control(memory)
        if not target:
            if label == "its volume" and " to " in cmd:
                return None  # Existing explicit media follow-up, e.g. after playback.
            raise Clarify("Which control should I change, system volume or a specific app?")
    else:
        apps = re.findall(rf"\b{_APP}\b", label)
        if apps and re.search(r"\b(?:system|master|computer|pc|laptop|windows)\b", label):
            raise Clarify("Do you mean system volume or app volume?")
        target = apps[0] if apps else "system"
    return Intent("agent", f"set {target} volume to {values[-1]}%")


def _single(cmd, memory):
    cmd = re.sub(r"^now ", "", cmd)
    branch = conditional(cmd)
    if branch:
        return branch
    m = re.fullmatch(r"open (.+?) if (?:it is|it's) (?:closed|not open|not running)(?: and (?:bring it to the front|focus it))?", cmd)
    if m:
        name = _app(m[1])
        return Intent("goal", f"ensure {name} is open" + (" then focus it" if " and " in cmd else ""))
    m = re.fullmatch(r"bring (.+?) to (?:the )?(?:front|foreground) and (?:launch|open|start) it if needed", cmd)
    if m:
        return Intent("goal", f"ensure {_app(m[1])} is open then focus it")
    guarded = re.sub(r"\bplay (?:never |don't )", "play ", cmd)
    if _GUARD.search(guarded) and re.search(rf"\b{_ACTION}\b", cmd):
        raise Clarify("I couldn't safely apply that condition or exclusion. Which actions should run?")
    if re.fullmatch(r"(?:turn|convert|make) (?:the |this |my )?(?:current |active )?(?:chrome )?(?:tab|webpage|page) (?:into|to) a (?:short |brief )?(?:note|summary file)", cmd) or re.fullmatch(
            r"(?:give me|show me) (?:the )?(?:highlights|key points) (?:of|from) (?:the |this |my )?(?:current |active )?(?:chrome )?(?:tab|page|webpage) (?:and|then) (?:write|save|put) them (?:to|in) a (?:file|note)", cmd):
        return Intent("goal", "summarize this chrome tab then save the summary")
    focus = re.fullmatch(r"(?:bring|move|put) (.+?) (?:to the front|to the foreground|in focus)", cmd)
    if focus:
        name = _app(focus[1])
        return Intent("goal", f"goal: focus {name}")
    ready = re.fullmatch(r"(?:pull up|fire up|start up|have) (.+?)(?: ready)?", cmd)
    if ready and (not cmd.startswith("have ") or cmd.endswith(" ready")) and not re.search(r"\b(?:and|then|also|plus)\b", cmd):
        return Intent("goal", f"ensure {_app(ready[1])} is open")
    timer = _TIMER.fullmatch(cmd)
    if timer and not re.search(r"\b(?:then|also|plus)\b", cmd):
        seconds = duration(timer[1] or timer[2])
        if seconds is None:
            if not re.search(rf"\band {_ACTION}\b", cmd):
                raise Clarify("How long should the timer run? Use seconds, minutes or hours, up to 24 hours.")
        else:
            return Intent("agent", f"start a {seconds} second timer")
    return control(cmd, memory)


def resolve(cmd, memory):
    """Resolve supported clauses together or preserve the entire request for the legacy route."""
    cmd = cmd.replace("\u2019", "'")
    correction = re.fullmatch(r"(?:actually |no |sorry |i meant )?(?:open|launch|start) (.+?) (?:not|instead of|rather than) (.+)", cmd)
    if correction and " if " not in cmd:
        chosen, excluded = map(_app, correction.groups())
        if chosen == excluded:
            raise Clarify("Which app should I open?")
        return Intent("goal", f"ensure {chosen} is open")
    if cmd.endswith(" instead"):
        corrected = _fast_followup_control(cmd.removesuffix(" instead"), memory)
        if corrected:
            return corrected
        if _FAST_MUTE_RE.fullmatch(cmd.removesuffix(" instead")):
            raise Clarify("Which app or system control do you mean?")
    if cmd.startswith("play ") and re.search(r"\b(?:only if|unless|only when|provided that)\b", cmd):
        raise Clarify("I can't safely apply that playback condition. What should I play?")
    if len(cmd) > 450 or cmd.startswith(("play ", "remember ", "save routine ", "note ", "type ", "copy ", "take a note ")):
        return None
    if re.fullmatch(r"(?:what(?:'s| is| have| has| did)|show me|tell me|which) [a-z ']{1,85}", cmd) and (
            re.search(r"\b(?:repo|repository|git)\b", cmd)
            and re.search(r"\b(?:working on|working copy|lately|recently|touched|pending|uncommitted|since|checked out)\b", cmd)
            and not re.search(rf"\b{_ACTION}\b|\b(?:and|then|push|pull|commit|reset|merge|delete|fix|deploy)\b", cmd)
            and not _GUARD.search(cmd)):
        return Intent("project_flow", cmd)
    branches = re.fullmatch(
        rf"(?:run|execute) {_TESTS} (?:and |then )?if (?:they|the tests|tests) (pass|fail) "
        rf"(?:then )?{_LAUNCH} (?:else|otherwise) {_LAUNCH}", cmd)
    if branches:
        stack, state, first, second = branches.groups()
        other = "fail" if state == "pass" else "pass"
        return Intent("goal", f"run {stack or 'project'} tests then if they {state} open {_app(first)} "
                      f"then if they {other} open {_app(second)}")
    if (re.match(rf"(?:run|execute) {_TESTS} ", cmd)
            and len(re.findall(r"\bif (?:they|tests|the tests) (?:pass|fail) ", cmd)) == 2):
        return Intent("goal", re.sub("^execute ", "run ", cmd))
    if _GUARD.search(cmd):
        return _single(cmd, memory)
    # Preserve titles and payloads. Only split before a distinct command verb.
    if not re.search(r"\b(?:play|note|copy|type|remember|routine)\b", cmd):
        clauses = re.split(rf" (?:and then|then|and also|and|also|plus) (?={_ACTION}\b)", cmd)
        if len(clauses) > 1:
            mapped = []
            for clause in clauses:
                if re.search(r"\b(?:it|that|its)\b", clause) or clause.startswith("actually "):
                    return None  # do not borrow a prior turn across a new action
                item = _single(clause, None)
                if item and item.route != "agent":
                    return None
                mapped.append(item.text if item else clause)
            if mapped != clauses and all(re.match(rf"^{_ACTION}\b", c) for c in mapped):
                return Intent("agent", " then ".join(mapped))
            return None
    return _single(cmd, memory)
