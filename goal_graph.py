"""Build a stable, serial dependency graph over locally compiled goal steps."""
from dataclasses import replace

import agent_tasks
import autonomous_agent as aa
from app_registry import PLANNER_TARGETS

Error = aa.PlanValidationError
_CHECKS = {
    "ensure_app": "window present", "focus_app": "foreground window",
    "check_app": "window state known", "window_read": "bound window text",
    "observe_page": "active tab summary", "youtube_search": "playing video",
    "project_read": "repository or project readback", "project_test": "build exit status",
    "write_document": "new note content", "phase3_step": "tool readback",
}


def check_conflicts(actions):
    """A final setting cannot simultaneously have two values on the same target."""
    settings = {}
    for action in actions:
        if action.tool in {"volume", "mixer"} and action.args.get("action") == "set":
            key = action.args.get("app", "system")
            value = action.args.get("percent")
            if type(value) is not int or not 0 <= value <= 100:
                raise Error("Invalid volume percentage.")
            if settings.setdefault(key, value) != value:
                raise Error("Conflicting volume settings. Give one final value per target.")


def link(steps, clauses):
    if not steps or len(steps) != len(clauses):
        raise Error("Missing goal steps.")
    linked = []
    controls = []
    test = None
    branches = set()
    last_target = {}
    for i, (step, clause) in enumerate(zip(steps, clauses)):
        kind, target = step.kind, step.target_app
        value = step.payload.get("value")
        if kind not in _CHECKS or not isinstance(value, str) or not value:
            raise Error("Invalid goal or missing outcome.")
        if kind in {"ensure_app", "check_app", "focus_app", "window_read"}:
            if target not in PLANNER_TARGETS:
                raise Error("Invalid application target.")
        if kind == "phase3_step":
            action = step.payload.get("step")
            if not isinstance(action, agent_tasks.Step) or not isinstance(action.args, dict):
                raise Error("Missing control.")
            expected = action.args.get("app") or ("chrome" if action.tool in {"tab", "chrome_video"} else "windows")
        elif kind.startswith("project_"):
            expected = "project"
        elif kind in {"observe_page", "youtube_search"}:
            expected = "chrome"
        else:
            expected = value
        if target != expected:
            raise Error("Goal target changed.")
        independent = clause.startswith("independently ")
        gate = step.payload.get("condition")
        deps = []
        if gate:
            if (not test or gate not in ("pass", "fail") or gate in branches or
                    kind not in {"ensure_app", "focus_app"} or independent):
                raise Error("Use one app action per pass or fail branch after a test.")
            branches.add(gate)
            deps = [test]
        else:
            if branches and kind != "write_document" and not independent:
                raise Error("Specify a branch for actions following a test condition.")
            if kind == "project_test":
                if test or independent:
                    raise Error("Use a single test run per goal.")
                test = step.id
            if kind == "write_document":
                if independent or not i or i != len(steps)-1:
                    raise Error("A note needs verified source steps.")
                deps = [s.id for s in linked]
            elif independent:
                if not i or kind not in {"check_app", "project_read", "phase3_step", "ensure_app"}:
                    raise Error("Unsupported independent action.")
                if kind == "phase3_step" and step.payload["step"].tool not in {"volume", "timer"}:
                    raise Error("This control requires its target first.")
            elif i:
                deps = [linked[-1].id]
        if kind == "phase3_step":
            controls.append(step.payload["step"])
        if target in last_target and target not in {"project", "windows"} and not gate:
            if independent:
                raise Error("Actions on the same app cannot be independent.")
            if last_target[target] not in deps:
                deps.append(last_target[target])
        last_target[target] = step.id
        linked.append(replace(step, preconditions=tuple(deps),
                              expected_effect=f"{kind} {value}",
                              completion_check=_CHECKS[kind]))
    check_conflicts(controls)
    return tuple(linked)
