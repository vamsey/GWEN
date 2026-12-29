"""Per-turn effect reservations and validated dependency scheduling. No persistent payloads."""
from dataclasses import dataclass, field
import json

ALIASES = {"volume":"system_volume", "mixer":"app_volume", "desktop":"desktop_app",
           "timer":"timer_start", "window":"window_action", "theme":"theme_set"}


def identity(tool, args):
    tool = ALIASES.get(tool, tool)
    if tool == "dev_project" and args.get("action") == "run_tests":
        # The active workspace is fixed within a run. "auto" and a named
        # build tool are not authorization for two runs on that workspace.
        args = {"action":"run_tests"}
    return tool + ":" + json.dumps(args, sort_keys=True, ensure_ascii=True, default=str)


@dataclass
class Ledger:
    effects: dict = field(default_factory=dict, repr=False)

    def reserve(self, tool, args):
        key = identity(tool, args)
        if key in self.effects:
            return False
        self.effects[key] = "in_flight"
        return True

    def finish(self, tool, args, state):
        key = identity(tool, args)
        if state == "confirmed_not_started":
            self.effects.pop(key, None)
        else:
            self.effects[key] = state


def order_steps(items):
    """Stable topological order. Reject dangling dependencies before any effects."""
    todo = {}
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError("Invalid plan step")
        key = str(item.get("id") or f"s{i}").strip()
        deps = item.get("depends_on") or []
        if key in todo or not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
            raise ValueError("Duplicate ID or invalid dependencies")
        todo[key] = dict(item, id=key, depends_on=[d.strip() for d in deps])
    result, done = [], set()
    while todo:
        ready = next((k for k, v in todo.items() if set(v["depends_on"]) <= done), None)
        if ready is None:
            raise ValueError("Cycle or unknown dependency")
        result.append(todo.pop(ready))
        done.add(ready)
    return result


def dependent_closure(steps, failed):
    blocked = {failed}
    for step in steps:
        if blocked.intersection(step.depends_on):
            blocked.add(step.id)
    return blocked
