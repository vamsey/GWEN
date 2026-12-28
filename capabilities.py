"""Local capability IDs. A planner can reference a user clause, never supply its values."""
from dataclasses import dataclass
import json
import re


@dataclass(frozen=True)
class Capability:
    name: str
    read_only: bool
    model_selectable: bool = True


PROJECT_IDS = ("project", "status", "diff", "branch", "log", "tests", "diagnose", "vscode", "intellij")
GOAL_IDS = PROJECT_IDS[:5] + ("project_read", "project_test", "phase3_step", "youtube_search",
                              "ensure_app", "focus_app", "check_app", "window_read",
                              "observe_page", "write_document")
RECOVERY_IDS = tuple(str(i) for i in range(9))

READ = ("clock", "get_datetime", "system_status", "system_stats", "list_timers",
        "chrome_tabs", "spotify_playlist")
WRITE = ("desktop", "window_action", "spotify_play", "theme", "mixer", "media",
         "volume", "timer", "tab", "chrome_video")
REGISTRY = {key: Capability(key, key in READ) for key in READ + WRITE}
for key in ("ensure_youtube", "project", "recall", "list_memories", "store_spotify"):
    REGISTRY[key] = Capability(key, key in ("recall", "list_memories"), False)
IDS = tuple(key for key, spec in REGISTRY.items() if spec.model_selectable)
ITEM = {"type": "object", "additionalProperties": False, "required": ["tool", "slot"],
        "properties": {"tool": {"type": "string", "enum": list(IDS)},
                       "slot": {"type": "integer", "minimum": 1, "maximum": 8}}}
PLAN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["steps"],
               "properties": {"steps": {"type": "array", "minItems": 1, "maxItems": 8, "items": ITEM}}}
PROMPT = """Select exactly one tool per requested clause, in order. Slot is the one-based
clause number. Do not supply any other arguments. Use desktop for open/focus/check app,
window_action for minimize/maximize/restore, mixer for app volume, volume for system
volume, tab for tab navigation. Unsupported requests return an empty plan.
Tool IDs: """ + ", ".join(IDS)
GRAMMAR = (r'root ::= "{\"plan\":[" (item ("," item){0,7})? "]}"' + "\n"
           + r'item ::= "{\"tool\":" tool ",\"slot\":" [1-8] "}"' + "\n"
           + "tool ::= " + " | ".join(json.dumps(json.dumps(key)) for key in IDS))

_NUMBERS = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(1, 21)))
_NUMBERS.update(thirty=30, forty=40, fifty=50, sixty=60)


def grounded_clause(clause):
    """Normalize only unambiguous variants of a supported local command."""
    match = re.fullmatch(r"(?:give me|start|set)(?: a)? ([a-z]+|\d+) (minutes?|seconds?|hours?) timer", clause)
    if match and (match[1].isdigit() or match[1] in _NUMBERS):
        return f"start a {_NUMBERS.get(match[1], match[1])} {match[2]} timer"
    return re.sub(r"^(?:pull up|fire up|bring up the app) ", "open ", clause)


def bind(proposed, clauses, compile_local):
    if not isinstance(proposed, list) or not 1 <= len(clauses) == len(proposed) <= 8:
        raise ValueError("Incomplete plan")
    steps = compile_local([grounded_clause(c) for c in clauses])
    if len(steps) != len(clauses):
        raise ValueError("Unexpected expansion")
    for i, (item, step) in enumerate(zip(proposed, steps), 1):
        if (type(item) is not dict or set(item) != {"tool", "slot"}
                or type(item["slot"]) is not int or item["slot"] != i
                or item["tool"] not in IDS or item["tool"] != step.tool):
            raise ValueError("Proposal does not match the requested action")
    return steps
