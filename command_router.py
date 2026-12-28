"""Centralized priority-ordered command classification and execution for GWEN.

Separates pure routing decisions from Qt UI state in gwen.py so dispatch
precedence is explicit, readable, and directly unit-testable.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable

import agent_tasks
import autonomous_agent
import browser_control
import dev_assistant
import github_workflow
import integrations
import planner
import tool_bridge
import tools_gwen
import vision
import windows_agent
import workflows
import goal_engine
import desktop_control
from jarvis_tools import appvolume, media, router as media_router
from task_context import Clarify

CALCULATOR_RE = re.compile(
    r"(?:(?:open(?: up)?|launch|start|run|bring up|show me) )?"
    r"(?:the |my )?(?:windows )?(?:calculator|calc)(?: app)?"
)
DIAGNOSTIC_COMMANDS = frozenset(("check permissions", "windows diagnostics"))

_DEV_OPEN_IDE_RE = re.compile(
    r"^open (?:my |the )?(?:coding |current |main )?project in (vs code|vscode|intellij(?: idea)?|idea)$"
)
_DEV_INSPECT_RE = re.compile(
    r"^(?:inspect|detect|check) (?:my |the )?(?:coding |current |main )?project$"
)
_DEV_TESTS_RE = re.compile(r"^run (maven|gradle) tests$")
_GIT_INSPECT_MAP = {
    "git status": "status",
    "check git status": "status",
    "show git branch": "branch",
    "check git branch": "branch",
    "show git diff": "diff",
    "show commit history": "log",
    "git log": "log",
}


@dataclass(frozen=True)
class Route:
    """Resolved dispatch decision for a single user request."""

    kind: str
    text: str
    payload: Any = None
    status_text: str = ""
    cancellable: bool = False
    use_progress_signal: bool = True


def allowed(route: Route) -> bool:
    """Fail closed before synchronous shortcuts and before worker dispatch."""
    if autonomous_agent.get_mode() != autonomous_agent.AgentMode.OBSERVE:
        return True
    if route.kind in {"agent_mode", "clarify", "vision", "page_read", "goal"}:
        return True
    if route.kind == "desktop":
        task, planned = route.payload
        return bool(not planned and task and task[0] in {"check", "list"})
    if route.kind == "dev":
        return route.payload[0] in {"inspect_project", "git_inspect"}
    return route.kind == "tool" and bool(route.payload[0])


OBSERVE_NOTICE = "Observe mode allows inspection only. Switch to Assist or Agent to run commands."


def classify(text: str, targets) -> Route:
    route = _classify(text, targets)
    return route if allowed(route) else Route("clarify", text, OBSERVE_NOTICE)


def _classify(text: str, targets) -> Route:
    """Classify a user request in strict priority order without side effects.

    Order:
      1. Calculator fallback path
      2. Session target follow-up resolution (or clarification prompt)
      3. Compound cross-app plans (agent_tasks)
      4. Local integrations (Spotify, Chrome, memories, routines)
      5. Permissions diagnostics & guarded Windows tools (tool_bridge)
      6. Windows media sessions & per-app mixer (jarvis_tools)
      7. Desktop window inspection & legacy planner (windows_agent / planner)
      8. Local shortcuts or conversational AI fallback (local_or_brain)
    """
    normalized = tools_gwen.normalize(text)
    if CALCULATOR_RE.fullmatch(normalized):
        return Route(kind="calculator", text=text, status_text="Checking Calculator...")

    try:
        resolved = targets.resolve(text)
    except Clarify as exc:
        return Route(kind="clarify", text=text, payload=str(exc))

    mode_req = autonomous_agent.route_mode_command(resolved)
    if mode_req:
        return Route(kind="agent_mode", text=resolved, payload=mode_req)

    if goal_engine.requested(resolved) and not autonomous_agent.route_autonomous(resolved):
        return Route("goal", resolved, None, "Understanding the goal...", True)

    yt_first = browser_control.route_play_first_video(resolved)
    if yt_first:
        box = tool_bridge.registry()
        if box:
            return Route(
                kind="browser",
                text=resolved,
                payload=(yt_first, box),
                status_text="Searching YouTube...",
                cancellable=True,
            )

    auto_req = autonomous_agent.route_autonomous(resolved)
    if auto_req:
        return Route(
            kind="autonomous",
            text=resolved,
            payload=auto_req,
            status_text="Planning autonomous task...",
            cancellable=True,
        )

    cmd = tools_gwen.normalize(resolved)
    if re.fullmatch(r"(?:summari[sz]e|give me a summary of|what is on|read) (?:this |the |my )?(?:current |active )?(?:chrome )?(?:page|tab|webpage)", cmd):
        return Route("page_read", resolved, None, "Reading Chrome locally...", True)
    button = re.fullmatch(r"(?:click|press|invoke) (?:the )?([a-z0-9 ._-]{1,45}?) (?:button )?(?:in|on) (notepad|calculator|paint)", cmd)
    if button:
        return Route("button", resolved, button.groups(), "Checking controls...", True)
    if (cmd not in _GIT_INSPECT_MAP and not _DEV_TESTS_RE.fullmatch(cmd)
            and not _DEV_OPEN_IDE_RE.fullmatch(cmd) and not _DEV_INSPECT_RE.fullmatch(cmd)
            and workflows.project_goal(cmd)):
        return Route("project_flow", resolved, cmd, "Planning project checks...", True)
    if agent_tasks.requested(resolved):
        return Route(
            kind="agent",
            text=resolved,
            status_text="Planning actions...",
            cancellable=True,
        )

    resolved_norm = tools_gwen.normalize(resolved)
    m_ide = _DEV_OPEN_IDE_RE.fullmatch(resolved_norm)
    if m_ide:
        ide_key = "intellij" if "intellij" in m_ide[1] or m_ide[1] == "idea" else "vs code"
        return Route(kind="dev", text=resolved, payload=("open_ide", ide_key), status_text="Checking project...", cancellable=True)
    if _DEV_INSPECT_RE.fullmatch(resolved_norm):
        return Route(kind="dev", text=resolved, payload=("inspect_project", None), status_text="Inspecting project...")
    m_tests = _DEV_TESTS_RE.fullmatch(resolved_norm)
    if m_tests:
        return Route(kind="dev", text=resolved, payload=("run_tests", m_tests[1]), status_text="Preparing tests...", cancellable=True)
    if resolved_norm in _GIT_INSPECT_MAP:
        return Route(kind="dev", text=resolved, payload=("git_inspect", _GIT_INSPECT_MAP[resolved_norm]), status_text="Checking Git...")

    vision_req = vision.route(resolved)
    if vision_req:
        return Route(
            kind="vision",
            text=resolved,
            payload=vision_req,
            status_text="Checking vision...",
            cancellable=True,
        )

    box = tool_bridge.registry()
    integration_task = integrations.route(resolved, box) if box else None
    if integration_task:
        return Route(
            kind="integration",
            text=resolved,
            payload=(integration_task, box),
            status_text="Working...",
            cancellable=(integration_task[0] == "routine"),
        )

    diagnostic = resolved_norm in DIAGNOSTIC_COMMANDS
    is_planner_req = planner.requested(resolved)
    tool_cmd = None if is_planner_req else tool_bridge.route(resolved)
    if tool_cmd or diagnostic:
        return Route(
            kind="tool",
            text=resolved,
            payload=(diagnostic, tool_cmd),
            status_text="Checking Windows...",
        )

    media_plan = media_router.route(
        resolved_norm, {"media_control": True, "app_volume": True}
    )
    if media_plan and not is_planner_req:
        return Route(
            kind="media",
            text=resolved,
            payload=media_plan[0],
            status_text="Checking audio...",
            use_progress_signal=False,
        )

    desktop_task = windows_agent.parse(resolved)
    if desktop_task or is_planner_req:
        return Route(
            kind="desktop",
            text=resolved,
            payload=(desktop_task, is_planner_req),
            status_text="Checking Windows...",
            cancellable=True,
            use_progress_signal=False,
        )

    return Route(kind="local_or_brain", text=resolved)


def try_local(text: str) -> str | None:
    """Attempt a direct local shortcut or search synchronously."""
    try:
        return tools_gwen.local(text)
    except OSError:
        return "Couldn't open that app. Check that it's installed."


def execute_async(
    route: Route,
    *,
    brain,
    targets,
    cancel,
    progress: Callable[[str], None],
    approve: Callable[[list[str]], bool],
    notify: Callable[[str], None],
    on_fragment: Callable[[str], None],
    pause=None,
) -> tuple[str, str]:
    """Execute a background route and return (reply_text, suggested_command)."""
    if cancel.is_set():
        return "Stopped.", ""
    if not allowed(route):
        return OBSERVE_NOTICE, ""
    kind = route.kind

    try:
        if kind == "project_flow":
            return workflows.run_project(route.payload, cancel, pause, progress, approve), ""
        if kind == "page_read":
            return workflows.summarize_tab(cancel), ""
        if kind == "button":
            return desktop_control.invoke_named_button(*route.payload, approve, cancel), ""
    except (workflows.WorkflowError, browser_control.BrowserError, dev_assistant.DevError,
            desktop_control.ControlError, vision.VisionError, TimeoutError) as exc:
        return str(exc) or "Task timed out.", ""

    if kind == "goal":
        return goal_engine.execute(route.text, cancel, pause, progress, approve, notify, targets), ""

    if kind == "autonomous":
        report = autonomous_agent.run_autonomous(
            route.text,
            mode=autonomous_agent.get_mode(),
            open_in_notepad="notepad" in route.text.lower(),
            cancel=cancel,
            pause=pause,
            progress=progress,
            approve=approve,
            notify=notify,
            targets=targets,
        )
        return report.format_summary(), ""

    if kind == "dev":
        action_kind, arg = route.payload
        box = tool_bridge.registry()
        try:
            project = dev_assistant.resolve_project(box=box)
        except Exception as exc:
            return str(exc), ""
        if action_kind == "inspect_project":
            return (
                f"Project: {project.name} ({project.root})\n"
                f"Build: {project.build_system}"
                + (" (Spring Boot)" if project.is_spring_boot else "")
                + f" | Git: {'yes' if project.is_git_repo else 'no'}"
                + (f" | Tool: {project.build_executable}" if project.build_executable else ""),
                "",
            )
        if action_kind == "open_ide":
            res = dev_assistant.open_workspace(project, arg, approve, cancel)
            return (f"Opened {project.name} in {res['ide']}." if res.get("ok") else res.get("error", "Could not open IDE.")), ""
        if action_kind == "run_tests":
            if project.build_system != arg:
                return f"Project '{project.name}' uses {project.build_system}, not {arg}.", ""
            try:
                res = dev_assistant.run_build(project, "test", approve, cancel)
                return (
                    f"{arg.title()} tests {'PASSED' if res.ok else 'FAILED'} in {res.duration_s:.1f}s.\n"
                    f"{res.diagnostics.root_cause_explanation}"
                ), ""
            except dev_assistant.DevError as exc:
                return str(exc), ""
        if action_kind == "git_inspect":
            try:
                if arg == "diff":
                    d = github_workflow.diff_summary(project.root)
                    return dev_assistant.redact_sensitive(d or "No unstaged diff."), ""
                st = github_workflow.inspect_repo(project.root)
                if arg == "branch":
                    return f"Branch: {st.branch} (HEAD {st.head_sha[:10]}, upstream: {st.upstream or 'none'}, +{st.ahead}/-{st.behind})", ""
                if arg == "log":
                    return dev_assistant.redact_sensitive("\n".join(st.recent_commits) or "No commits yet."), ""
                return (
                    f"Repo: {st.root.name} | Branch: {st.branch} ({st.head_sha[:10]})\n"
                    f"Remote: {st.remote_url or 'none'} | Staged: {len(st.staged)} | Modified: {len(st.modified)} | Untracked: {len(st.untracked)}"
                ), ""
            except github_workflow.GitWorkflowError as exc:
                return str(exc), ""

    if kind == "browser":
        payload, box = route.payload
        res = browser_control.search_and_play_first_video(
            payload["query"], box, cancel=cancel, progress=progress
        )
        if res.get("ok"):
            targets.record("youtube", True)
        return res.get("message") or res.get("error") or "Browser action failed.", ""

    if kind == "agent":
        reply = agent_tasks.run(
            route.text, cancel, progress, approve, notify, targets=targets
        )
        return reply, ""

    if kind == "vision":
        cache = getattr(targets, "observations", None)
        reply = vision.inspect_structured_first(route.payload, approve, cancel, progress, cache=cache)
        return reply, ""

    if kind == "integration":
        task, box = route.payload
        reply = integrations.run(task, box, approve, notify, cancel, progress)
        targets.observed(task[0], task[1], report=reply)
        return reply, ""

    if kind == "tool":
        diagnostic, command = route.payload
        reply = (
            tool_bridge.diagnostics()
            if diagnostic
            else tool_bridge.run(*command, approve, notify, route.text)
        )
        if command and command[0] == "window_action" and reply == "Window updated.":
            targets.observed(*command, report=reply)
        return reply, ""

    if kind == "media":
        tool, params = route.payload
        try:
            handler = media.control if tool == "media_control" else appvolume.control
            ok, reply = handler(**params)
            if ok:
                targets.observed(tool, params, report=reply)
        except Exception as exc:
            if isinstance(exc, PermissionError) or getattr(exc, "hresult", 0) == -2147024891:
                reply = (
                    "Windows denied audio access. Quit GWEN from the tray, "
                    "then try your desktop shortcut."
                )
            else:
                reply = "I couldn't access the Windows audio session."
        return reply, ""

    if kind == "desktop":
        task, is_planner = route.payload
        message = (
            planner.run(route.text, cancel, progress, approve)
            if is_planner
            else windows_agent.execute(task, cancel)
        )
        if not is_planner and windows_agent.verified(task, message):
            targets.observed("desktop", {}, " ".join(task), message)
        return message, ""

    if kind == "brain":
        try:
            return brain.answer(
                route.text, on_fragment, approve, notify, cancel, progress
            )
        except Exception:
            logging.exception("Local model failure")
            return "Local AI unavailable. Type help for offline shortcuts.", ""

    raise ValueError(f"Unsupported async route kind: {kind}")
