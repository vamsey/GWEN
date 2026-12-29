"""Phase 4.9.1 coordinator for validated cross-app steps and control follow-ups."""
from dataclasses import dataclass
import logging
import run_scope
import re
import time
from collections import Counter

import capabilities
import agent_tasks as actions
import autonomous_agent as aa
import browser_control
from memory.schemas import StepRecord, TaskStatus
from task_context import Clarify


@dataclass(frozen=True)
class Outcome:
    reply: str
    status: TaskStatus

    @property
    def verified(self):
        return self.status == TaskStatus.COMPLETED


_VOLUME = re.compile(r"(?:(?:set|raise|increase|change|reduce|lower) )?(?:the )?(?:system )?volume to (-?\d+)(?:%| percent)?")
_FOLLOW = re.compile(r"(?:now )?(?:make|set|change|raise|lower|reduce|turn) (?:it|that|its volume) (?:to )?(-?\d+)(?:%| percent)?")
_YOUTUBE = re.compile(r"(?:switch to|focus|bring up) (?:the )?(?:youtube|you tube) tab")


def resolve_control(cmd, memory):
    """Bind a numerical ellipsis only to the immediately preceding verified control."""
    if _YOUTUBE.fullmatch(cmd):
        return "switch to youtube tab"
    match = _VOLUME.fullmatch(cmd)
    if not match:
        match = _FOLLOW.fullmatch(cmd)
        if not match:
            return None
        turns = memory.conversation.all_turns(include_cancelled=True) if memory else []
        last = turns[-1] if turns else None
        task = memory.working.get_task(last.task_id) if last and last.task_id else None
        if not (last and last.route_kind == "agent" and last.status == "completed" and last.completed_at
                and 0 <= time.time() - last.completed_at < 600 and task
                and task.turn_id == last.turn_id and task.verified
                and task.completed_steps and task.completed_steps[-1].kind == "volume"):
            if re.match(r"(?:now )?(?:make|change) (?:it|that) ", cmd):
                raise Clarify("Which control should I change?")
            return None
    if len(match[1]) > 3 or not 0 <= int(match[1]) <= 100:
        raise Clarify("Choose a system volume from 0 to 100%.")
    return f"set system volume to {int(match[1])}%"


def ensure_youtube(bridge, cancel):
    """One navigation operation. Never create a tab after uncertain enumeration."""
    tabs = bridge.call("tabs")
    if not isinstance(tabs, list) or cancel.is_set():
        return False, "Could not inspect Chrome tabs."
    tab = actions.integrations.youtube_tab(tabs)
    if tab is None:
        if cancel.is_set() or aa.get_mode() == aa.AgentMode.OBSERVE:
            return False, "Stopped."
        tab = bridge.call("open", {"url": "https://www.youtube.com/", "newTab": True, "wait": True})
        if not tab or not actions.integrations.youtube_tab([tab]):
            return False, "Could not verify the new YouTube tab."
    binding = browser_control.bind_tab(tab)
    live = browser_control.revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    if not live.get("active") and not cancel.is_set() and aa.get_mode() != aa.AgentMode.OBSERVE:
        bridge.call("activate", {"tabId": binding.tab_id})
        live = browser_control.revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    if cancel.is_set() or not live.get("active"):
        return False, "Could not verify YouTube focus."
    import run_scope
    scope = run_scope.current()
    if scope:
        scope.active_tab = binding
    return True, "Activated YouTube tab."


def prepare(steps, text):
    """Annotate only explicit navigation, never video controls or existing-only requests."""
    if not 1 <= len(steps) <= actions.LIMIT:
        raise ValueError
    navigation = (not any(s.tool == "chrome_video" for s in steps)
                  and not re.search(r"\b(?:existing|already|only|if|unless|pause|resume|video)\b", text, re.I))
    clauses = actions.clauses(text)
    settings = [int(m[1]) for clause in clauses if (m := _VOLUME.fullmatch(clause))]
    explicit = any(_YOUTUBE.fullmatch(part) for part in clauses)
    plan = []
    for step in steps:
        if step.tool not in capabilities.REGISTRY:
            raise ValueError("Unknown capability")
        if step.tool == "volume" and step.args.get("action") == "set":
            value = step.args.get("percent")
            if type(value) is not int or not 0 <= value <= 100 or not settings or settings.pop(0) != value:
                raise ValueError
        if (navigation and explicit and step.tool == "tab"
                and step.args.get("name") in ("youtube", "you tube")):
            step = actions.Step("ensure_youtube", step.args, "Focus YouTube or open it in Chrome if absent")
        plan.append(step)
    if settings:
        raise ValueError("Missing requested system volume")
    from goal_graph import check_conflicts
    check_conflicts(plan)
    return plan


def execute(text, cancel, progress, approve, notify, *, calls=None, targets=None, task_id=None):
    scope = run_scope.current()
    mem = getattr(targets, "memory", None)
    reports = []
    completed = []
    revisions = attempted = 0
    deadline = time.monotonic() + 120

    history = []
    max_revisions = min(2, scope.budget.max_revisions) if scope else 2
    max_steps = min(actions.LIMIT, scope.budget.max_steps) if scope else actions.LIMIT

    def sync_plan(remaining):
        if mem and task_id:
            future = [StepRecord(step_id=f"action_{i}", label=s.tool, kind=s.tool, local_only=True)
                      for i, s in enumerate(remaining, attempted + 1)]
            mem.update_task(task_id, plan_steps=history + future, local_only=True)

    def stop():
        return (cancel.is_set() or time.monotonic() >= deadline
                or aa.get_mode() == aa.AgentMode.OBSERVE)

    def finish(message="", status=None):
        if message:
            reports.append(message)
        return Outcome("\n".join(reports), status or (
            TaskStatus.PARTIAL if completed else TaskStatus.FAILED))

    try:
        if stop():
            return finish("Stopped before execution.", TaskStatus.CANCELLED)
        if scope:
            scope.checkpoint()
        progress("Planning actions...")
        box = actions.tool_bridge.registry()
        try:
            steps = (actions.propose(text, box, cancel, memory=mem) if calls is None
                     else actions.model_steps(calls, text, box))
        except (ValueError, RuntimeError):
            if calls is None and not actions.has_blocked_request(text):
                import general_reasoner
                if general_reasoner.is_available():
                    fallback = general_reasoner.reason_and_execute(
                        text,
                        cancel=cancel,
                        progress=progress,
                        approve=approve,
                        notify=notify,
                        targets=targets,
                        memory=mem,
                        task_id=task_id,
                    )
                    if fallback is not None:
                        return fallback
            raise
        pending = prepare(steps, text)
        if calls is None and len(pending) == 1 and pending[0].tool in {"volume", "mixer", "timer"}:
            import general_reasoner
            single = pending[0]
            name = {"volume":"system_volume","mixer":"app_volume","timer":"timer_start"}[single.tool]
            plan = general_reasoner.control_plan(name, single.args)
            return general_reasoner.reason_and_execute(
                text, cancel=cancel, progress=progress, approve=approve, notify=notify,
                targets=targets, memory=mem, task_id=task_id, plan=plan, local_plan=True)
        if len(pending) + (scope.steps if scope else 0) > max_steps:
            return finish("Action limit exceeded. No steps ran.")
        if stop() or not approve([s.label for s in pending]):
            return finish("Cancelled. No steps ran.", TaskStatus.CANCELLED)
        sync_plan(pending)
        incomplete = False
        while pending:
            if stop():
                return finish("Stopped." if time.monotonic() < deadline else "Task timed out.")
            if attempted >= max_steps:
                return finish("Action limit reached. Remaining steps skipped.")
            step = pending.pop(0)
            attempted += 1
            progress(f"{attempted}/{attempted+len(pending)}  {step.label}")
            if stop():
                return finish("Stopped.")
            run_scope.action()
            if stop():
                return finish("Stopped.")
            try:
                ok, report = run_scope.dispatch(
                    step.tool, step.args or {"label":step.label}, lambda: actions.perform(step, box, cancel, approve, notify),
                    read_only=step.args.get("action") in {"get", "check", "list"})
            except InterruptedError:
                raise
            except Exception as exc:
                logging.warning("Step %s failed (%s)", step.tool, type(exc).__name__)
                ok, report = False, f"Could not verify {step.label}."
            if stop():
                return finish("Stopped. Last action unverified.")
            reports.append(report)
            if mem and task_id:
                record = mem.record_action(task_id, step_id=f"action_{attempted}", label=step.label,
                                  target=step.args.get("app", "") if step.tool == "mixer" else "",
                                  kind=step.tool, status="completed" if ok else "unverified",
                                  verified=ok, detail=report, source="coordinator", local_only=True)
                if record:
                    history.append(record)
                    sync_plan(pending)
            if ok:
                completed.append(step)
                if targets is not None:
                    targets.observed("tab" if step.tool == "ensure_youtube" else step.tool,
                                     step.args, step.label, report)
                continue
            if step.tool == "ensure_youtube" or report.startswith("YouTube isn't open"):
                incomplete = True
                if pending and pending[0].tool == "chrome_video":
                    reports[-1] = "YouTube isn't open in Chrome, so there's no video to control."
                # Keep only independent, explicitly requested absolute system settings.
                independent = [s for s in pending if s.tool == "volume" and s.args.get("action") == "set"]
                if len(independent) != len(pending):
                    reports.append("Dependent steps skipped.")
                if independent and revisions < max_revisions and not stop() and approve(
                        ["YouTube unavailable. Continue only with:"] + [s.label for s in independent]):
                    revisions += 1
                    if scope:
                        scope.revisions = revisions
                    pending = independent
                    sync_plan(pending)
                    continue
                return finish("Remaining steps skipped." if independent else "")
            revised = None
            if revisions < max_revisions and not stop():
                progress("Checking recovery options...")
                revised = actions.recovery.revise(step, report, pending, completed, cancel,
                                                  deadline, approve, memory=mem)
            if revised and attempted + len(revised) > max_steps:
                return finish("Recovery exceeds the action limit. Remaining steps skipped.")
            if not revised:
                return finish("Stopped before " + pending[0].label + "." if pending else "")
            # Preserve multiplicity when a repair reorders work or substitutes a Store launch.
            covered = Counter(id(s) for s in revised)
            if step.label == "open spotify" and any(s.tool == "store_spotify" for s in revised):
                covered[id(step)] += 1
            if Counter(id(s) for s in [step, *pending]) - covered:
                incomplete = True
            revisions += 1
            if scope:
                scope.revisions = revisions
            reports.append("Continuing with the revised plan.")
            pending = list(revised)
            sync_plan(pending)
        if not incomplete and completed:
            _record_verified_compound_trace(text, completed, task_id=task_id or "")
        return finish(status=None if incomplete else TaskStatus.COMPLETED)
    except Clarify as exc:
        return finish(str(exc), TaskStatus.WAITING_FOR_USER)
    except InterruptedError:
        return finish("Stopped.", TaskStatus.CANCELLED)
    except TimeoutError:
        return finish("Task timed out." if attempted else "Planning timed out. No steps ran.")
    except Exception as exc:
        logging.warning("Coordinator stopped (%s)", type(exc).__name__)
        return finish("Stopped. Remaining steps unverified." if attempted else
                      "I couldn't verify the full plan. No steps ran. Try simpler commands joined by 'then'.")


def _record_verified_compound_trace(text: str, completed: list, *, task_id: str = "") -> None:
    """Record a verified deterministic compound run so 'save that as a skill' works for it too."""
    try:
        import general_reasoner
        mapped: list[dict] = []
        for idx, st in enumerate(completed, 1):
            t = st.tool
            a = dict(st.args or {})
            sid = f"c{idx}"
            if t == "desktop" and a.get("action") in {"open", "focus", "check", "list"}:
                mapped.append({"id": sid, "tool": "desktop_app", "args": a, "label": st.label, "verified": True})
            elif t == "window" and a.get("action") in {"minimize", "maximize", "restore"}:
                mapped.append({"id": sid, "tool": "window_action", "args": a, "label": st.label, "verified": True})
            elif t == "volume" and a.get("action") in {"set", "get", "up", "down", "mute", "unmute"}:
                mapped.append({"id": sid, "tool": "system_volume", "args": a, "label": st.label, "verified": True})
            elif t == "mixer" and a.get("action") in {"set", "get", "up", "down", "mute", "unmute"}:
                mapped.append({"id": sid, "tool": "app_volume", "args": a, "label": st.label, "verified": True})
            elif t == "media" and a.get("action") in {"play", "pause", "play_pause", "next", "previous", "stop"}:
                mapped.append({"id": sid, "tool": "media_control", "args": a, "label": st.label, "verified": True})
            elif t == "spotify_play":
                mapped.append({"id": sid, "tool": "spotify_play", "args": {"kind": a.get("kind", "track"), "query": a.get("query", "")}, "label": st.label, "verified": True})
            elif t == "timer" and "seconds" in a:
                mapped.append({"id": sid, "tool": "timer_start", "args": {"seconds": int(a["seconds"])}, "label": st.label, "verified": True})
            elif t == "theme" and a.get("mode") in {"dark", "light"}:
                mapped.append({"id": sid, "tool": "theme_set", "args": {"mode": a["mode"]}, "label": st.label, "verified": True})
            elif t == "ensure_youtube":
                mapped.append({"id": sid, "tool": "chrome_youtube_tab", "args": {"open_if_missing": True}, "label": st.label, "verified": True})
            elif t == "tab" and a.get("name"):
                mapped.append({"id": sid, "tool": "chrome_tab", "args": {"name": str(a["name"])}, "label": st.label, "verified": True})
        if mapped:
            general_reasoner.record_last_verified_trace(text, mapped, task_id=task_id)
    except Exception:
        pass
