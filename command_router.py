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
import general_reasoner
import reasoning_agent
import semantic_intent
import informal_language
import guided_inspection
from memory.privacy import contains_secret, looks_like_injection
import run_scope
import autonomous_agent
import browser_control
import dev_assistant
import github_workflow
import integrations
import planner
import tool_bridge
import tools_gwen
import vision
import web_agent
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

_SKILL_SAVE_RE = re.compile(
    r"^(?:save|remember) (?:that|this|what you just did|the last (?:task|workflow|run)|this workflow|that workflow) "
    r"as (?:a |my )?skill(?: (?:called|named))? ([a-z0-9][a-z0-9 _-]{0,48})$"
)
_SKILL_RUN_RE = re.compile(
    r"^(?:run|use|execute|start) (?:(?:my |the )?skill ([a-z0-9][a-z0-9 _-]{0,48})|(?:my |the )?([a-z0-9][a-z0-9 _-]{0,48}) skill)$"
)
_SKILL_LIST_RE = re.compile(r"^(?:list|show) (?:my |all |saved )?skills$")
_SKILL_DEL_RE = re.compile(
    r"^(delete|remove|forget|revoke) (?:(?:my |the )?skill ([a-z0-9][a-z0-9 _-]{0,48})|(?:my |the )?([a-z0-9][a-z0-9 _-]{0,48}) skill)$"
)
_CKPT_RESUME_RE = re.compile(
    r"^resume (?:(?:the |my )?(?:interrupted|last|paused) (?:task|workflow|run)|checkpoint(?: ([a-z0-9_-]{4,40}))?)$"
)
_CKPT_DISCARD_RE = re.compile(
    r"^(?:discard|dismiss|clear|delete) (?:the |my )?(?:interrupted|last|paused) (?:task|workflow|checkpoint)$"
)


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
    if route.kind in {"web_agent","inspect_controls","compare_tabs","agent_mode", "clarify", "vision", "page_read", "goal", "memory_answer"}:
        return True
    if route.kind == "skill":
        return bool(route.payload and route.payload[0] in {"list","suggest"})
    if route.kind == "checkpoint":
        return bool(route.payload and route.payload[0] == "discard")
    if route.kind == "desktop":
        task, planned = route.payload
        return bool(not planned and task and task[0] in {"check", "list"})
    if route.kind == "dev":
        return route.payload[0] in {"inspect_project", "git_inspect"}
    return route.kind == "tool" and bool(route.payload[0])


OBSERVE_NOTICE = "Observe mode allows inspection only. Switch to Assist or Agent to run commands."


def classify(text: str, targets) -> Route:
    safe_short = len(text) <= 350 and not contains_secret(text) and not looks_like_injection(text)
    idiom = informal_language.control_idiom(text) if safe_short else None
    if safe_short and (idiom or not agent_tasks.has_hard_block(text)):
        inspection = guided_inspection.request(text)
        if inspection:
            route = Route(inspection[0], text, inspection[1], "Checking selected sources locally...", True)
            return route if allowed(route) else Route("clarify",text,OBSERVE_NOTICE)
        position = browser_control.video_position(text, recent_youtube=True)
        if position:
            if not browser_control.video_position(text) and (
                    not hasattr(targets, "target") or targets.target("app") != "youtube"):
                return Route("clarify", text, "Which list do you mean? You can say 'play the first video on YouTube'.")
            route = Route("visible_video", text, position, "Checking YouTube videos...", True)
            return route if allowed(route) else Route("clarify", text, OBSERVE_NOTICE)
        meaning = idiom or informal_language.interpret(text, getattr(targets, "memory", None))
        if meaning:
            if meaning.question:
                return Route("clarify", text, meaning.question)
            if meaning.alias:
                route = Route("language_alias", text, meaning.alias)
                return route if allowed(route) else Route("clarify", text, OBSERVE_NOTICE)
            if meaning.music:
                route = Route("music_source", text, None, "Checking music playback...", True)
                return route if allowed(route) else Route("clarify", text, OBSERVE_NOTICE)
            steps = [dict(step, depends_on=[f"s{i}"] if i else [])
                     for i, step in enumerate(meaning.steps)]
            try:
                plan = general_reasoner.validate_plan({"mode":"execute", "steps":steps}, meaning.text)
            except ValueError:
                return Route("clarify", text, "Could you confirm the app and value?")
            if plan.mode != "execute":
                return Route("clarify", text, plan.message)
            return Route("informal", text, plan, "Checking the request...", True)
    route = _classify(text, targets)
    if route.kind in {"tool", "media", "desktop"} and agent_tasks.has_hard_block(text):
        return Route("clarify", text, "I cannot run a restricted command. Which supported action did you mean?")
    if _needs_interpretation(text, route):
        # Preserve the actual utterance. A lossy parser rewrite is not the request.
        return Route("brain", text, "interpret", "Understanding the request...", True, False)
    return route if allowed(route) else Route("clarify", text, OBSERVE_NOTICE)


def _needs_interpretation(text, route):
    """Keep local-only capabilities and exact shortcuts out of cloud planning."""
    if not general_reasoner._active_cloud_provider() or not text.strip():
        return False
    if autonomous_agent.get_mode() == autonomous_agent.AgentMode.OBSERVE:
        return False
    if contains_secret(text) or looks_like_injection(text) or agent_tasks.has_hard_block(text):
        return False
    cmd = tools_gwen.normalize(text)
    if route.kind == "tool":
        diagnostic, command = route.payload
        if diagnostic or not command or command[0] not in {"volume", "theme", "set_timer", "window_action"}:
            return False
    elif route.kind == "integration":
        if route.payload[0][0] not in {"spotify_play", "chrome_video"}:
            return False
        # Unambiguous single-clause "play <song> on spotify" executes directly without cloud LLM burn.
        if (
            route.payload[0][0] == "spotify_play"
            and re.fullmatch(r"(?:please )?play [a-z0-9 '&.,-]{1,80} on spotify", cmd)
            and not re.search(r"\b(?:and then|then|also|if|unless|except|without|instead)\b", cmd)
        ):
            return False
    elif route.kind == "desktop":
        task, planned = route.payload
        if not planned and task and cmd in {" ".join(filter(None, task)), "list apps"}:
            return False
    elif route.kind == "project_flow":
        # Keep project-specific diagnostics, approved repairs and reports in their specialist.
        if not re.search(r"\b(?:git|tests?|maven|gradle|intellij|vscode)\b", cmd) or re.search(
                r"\b(?:fix|diagnose|debug|repair|troubleshoot|report|summary|summarize|explain|why)\b", cmd):
            return False
    elif route.kind == "local_or_brain":
        # Qt handles local lookups and explicit search shortcuts. Other text
        # already reaches the general reasoner on the worker.
        return False
    elif route.kind not in {"agent", "media", "clarify", "goal", "browser", "dev"}:
        return False
    if route.kind == "dev" and route.payload[0] in {"inspect_project", "git_inspect"}:
        return False
    if route.kind == "clarify" and route.payload == OBSERVE_NOTICE:
        return False
    if re.search(r"(?i)\b(?:clipboard|password|credential|secret|remember|forget|recall|notes?|screenshots?|files?(?!\s+explorer\b)|folders?|routines?|skills?|checkpoint)\b|[a-z]:[\\/]|https?://", text):
        return False
    if re.fullmatch(r"(?:set )?(?:(?:system|spotify|chrome) )?volume (?:to )?\d{1,3}%?|(?:mute|unmute|pause|resume)(?: spotify| chrome)?|(?:start|set) (?:a )?timer (?:for )?\d+ (?:seconds?|minutes?|hours?)", cmd):
        return False
    return True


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

    suggest = re.fullmatch(r"(?:suggest|find|recommend|show) (?:my )?skills? (?:for |like )?([a-z0-9 ]{2,50})",normalized)
    if suggest:
        return Route("skill",text,("suggest",suggest[1]),"Looking up saved workflows...")
    m_sk_save = _SKILL_SAVE_RE.fullmatch(normalized)
    if m_sk_save:
        return Route(kind="skill", text=text, payload=("save", m_sk_save.group(1).strip()), status_text="Saving skill...")
    if _SKILL_LIST_RE.fullmatch(normalized):
        return Route(kind="skill", text=text, payload=("list", ""), status_text="Checking saved skills...")
    m_sk_del = _SKILL_DEL_RE.fullmatch(normalized)
    if m_sk_del:
        act = "revoke" if m_sk_del.group(1) == "revoke" else "delete"
        return Route(kind="skill", text=text, payload=(act, (m_sk_del.group(2) or m_sk_del.group(3)).strip()), status_text="Updating skills...")
    m_sk_run = _SKILL_RUN_RE.fullmatch(normalized)
    if m_sk_run:
        return Route(kind="skill", text=text, payload=("run", (m_sk_run.group(1) or m_sk_run.group(2)).strip()), status_text="Running saved skill...", cancellable=True)

    m_cp_res = _CKPT_RESUME_RE.fullmatch(normalized)
    if m_cp_res:
        return Route(kind="checkpoint", text=text, payload=("resume", (m_cp_res.group(1) or "").strip()), status_text="Checking interrupted task...", cancellable=True)
    if _CKPT_DISCARD_RE.fullmatch(normalized):
        return Route(kind="checkpoint", text=text, payload=("discard", ""), status_text="Clearing interrupted task...")

    try:
        intent = semantic_intent.resolve(normalized, getattr(targets, "memory", None))
        if intent:
            if intent.route == "tool":
                tool_cmd = tool_bridge.route(intent.text)
                if tool_cmd:
                    return Route("tool", intent.text, (False, tool_cmd), "Checking audio...")
            if intent.route == "media":
                media_plan = media_router.route(intent.text, {"media_control": True, "app_volume": True})
                if media_plan:
                    return Route("media", intent.text, media_plan[0], "Checking audio...", use_progress_signal=False)
            return Route(
                intent.route,
                intent.text,
                intent.text if intent.route == "project_flow" else None,
                "Checking the request...",
                True,
            )
        control = reasoning_agent.resolve_control(normalized, getattr(targets, "memory", None))
        if control:
            return Route("agent", control, None, "Checking controls...", True)
        resolved = targets.resolve(text)
    except Clarify as exc:
        return Route(kind="clarify", text=text, payload=str(exc))

    mem = getattr(targets, "memory", None)
    if mem is not None and resolved == text:
        ref = mem.resolve_reference(resolved)
        if ref.resolved:
            if ref.kind == "clarify":
                return Route(kind="clarify", text=text, payload=ref.clarification)
            if ref.kind == "direct_answer":
                return Route(kind="memory_answer", text=text, payload=ref.direct_reply)
            if ref.kind in ("target_rewrite", "project_action") and ref.rewritten_text:
                if ref.mutating and autonomous_agent.get_mode() == autonomous_agent.AgentMode.OBSERVE:
                    return Route(kind="clarify", text=text, payload=OBSERVE_NOTICE)
                resolved = ref.rewritten_text

    mode_req = autonomous_agent.route_mode_command(resolved)
    if mode_req:
        return Route(kind="agent_mode", text=resolved, payload=mode_req)

    wa_req = web_agent.route_request(text)
    if wa_req:
        return Route(
            kind="web_agent",
            text=text,
            payload=wa_req,
            status_text="Preparing isolated web agent...",
            cancellable=True,
        )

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
    if not button:
        button = re.fullmatch(r"(?:click|press|invoke) (?:the )?([a-z0-9 ._-]{1,45}?) button (?:in|on) ([a-z0-9 ._-]{2,40})", cmd)
        if button and (button[2] in {"chrome","edge","firefox","brave","microsoft edge"} or
                       re.search(r"\b(?:and|then|unless|if|except|instead|without|or|not)\b",cmd) or
                       agent_tasks.has_hard_block(text) or contains_secret(text)):
            button = None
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
    # "Find out whether..." is a question, never a filename search.
    tool_cmd = None if is_planner_req or resolved_norm.startswith("find out ") else tool_bridge.route(resolved)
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
        media_command = media_plan[0]
        if media_command[0] == "app_volume":
            try:
                media_command = ("app_volume", semantic_intent.reconcile_mixer(resolved_norm, media_command[1]))
            except Clarify as exc:
                return Route(kind="clarify", text=text, payload=str(exc))
        return Route(
            kind="media",
            text=resolved,
            payload=media_command,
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
        result = tools_gwen.local(text)
        if (result and result.startswith("I couldn't find that app.") and
                general_reasoner.is_available() and not contains_secret(text)):
            return None
        return result
    except OSError:
        return "Couldn't open that app. Check that it's installed."


def execute_async(route, *, brain, targets, cancel, progress, approve, notify,
                  on_fragment, pause=None, memory=None, turn_id=None, budget=None):
    """One cooperative scope per turn. The Qt boundary retains its reply tuple."""
    scope = run_scope.Scope(cancel, pause, budget or autonomous_agent.RunBudget(
        max_seconds=180 if route.kind == "project_flow" else 120))
    scope.fallback_approval = approve
    mem = memory or getattr(targets, "memory", None) or getattr(brain, "memory", None)
    with run_scope.bind(scope):
        try:
            scope.checkpoint()
            result = _dispatch(route, brain=brain, targets=targets, cancel=scope,
                               progress=progress, approve=approve, notify=notify,
                               on_fragment=on_fragment, pause=pause, memory=mem, turn_id=turn_id)
            if not scope.is_set():
                return result
        except InterruptedError:
            pass
        reason = scope.reason or "Stopped."
        if mem and turn_id:
            mem.cancel_turn(turn_id, reason=reason)
        return reason, ""


def _dispatch(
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
    memory=None,
    turn_id: str | None = None,
) -> tuple[str, str]:
    """Execute a background route and return (reply_text, suggested_command)."""
    mem = memory or getattr(targets, "memory", None) or (getattr(brain, "memory", None) if brain else None)
    if cancel.is_set():
        if mem is not None and turn_id:
            mem.cancel_turn(turn_id, reason="Stopped.")
        return "Stopped.", ""
    if not allowed(route):
        if mem and turn_id:
            mem.cancel_turn(turn_id, reason=OBSERVE_NOTICE)
        return OBSERVE_NOTICE, ""
    kind = route.kind

    if kind == "language_alias":
        word, target = route.payload
        if not mem or cancel.is_set():
            return "No active session.", ""
        mem.language_aliases[word] = target
        reply = f"For this session, I'll open {target} when you say 'open {word}'."
        if turn_id:
            mem.complete_turn(turn_id, reply, route_kind=kind, provider="direct", local_only=True)
        return reply, ""

    if kind == "memory_answer":
        reply = str(route.payload or "")
        if mem is not None and turn_id and not cancel.is_set():
            mem.complete_turn(turn_id, reply, route_kind=kind, provider="direct", local_only=True)
        return reply, ""

    _LOCAL_ONLY_ROUTES = frozenset({"web_agent","navigate_tab","inspect_controls","compare_tabs","music_source", "informal", "agent", "dev", "page_read", "vision", "memory_answer", "goal", "autonomous", "project_flow"})
    _LOCAL_ONLY_INTEGRATIONS = frozenset({"chrome_read", "chrome_tabs", "remember", "recall", "list_memories", "forget"})
    _LOCAL_ONLY_TOOLS = frozenset({"read_clipboard", "copy_to_clipboard", "read_notes", "take_note", "take_screenshot", "find_files"})

    initial_local_only = kind in _LOCAL_ONLY_ROUTES or kind == "visible_video"
    task_id = None
    if mem is not None and kind != "brain":
        task = mem.start_task(
            route.text,
            turn_id=turn_id or "",
            objective=route.text,
            route_kind=kind,
            local_only=initial_local_only,
        )
        task_id = task.task_id
        from memory.schemas import TaskStatus
        mem.update_task(task_id, status=TaskStatus.RUNNING, local_only=initial_local_only)

    verified_mixer = ""

    def _finalize(
        reply: str | reasoning_agent.Outcome,
        suggestion: str = "",
        *,
        verified: bool = False,
        status=None,
        tool_name: str = "",
        local_only: bool = False,
    ) -> tuple[str, str]:
        from memory.schemas import TaskStatus
        if isinstance(reply, reasoning_agent.Outcome):
            status, verified, reply = reply.status, reply.verified, reply.reply
        if cancel.is_set():
            raise InterruptedError
        if mem is not None:
            if task_id:
                mem.record_observation(task_id=task_id, source="runtime", summary="Execution usage",
                                       metadata=cancel.stats(), verified=False)
            is_local_only = bool(local_only or initial_local_only)
            is_verified = bool(verified)
            if task_id:
                cur = mem.working.get_task(task_id)
                if cur is not None:
                    if is_local_only:
                        mem.update_task(task_id, local_only=True)
                    if cur.status == TaskStatus.RUNNING:
                        low = (reply or "").strip().lower()
                        if status is not None:
                            final_status = status
                        elif is_verified:
                            final_status = TaskStatus.COMPLETED
                        elif low.startswith(("cancelled", "stopped")):
                            final_status = TaskStatus.CANCELLED
                        else:
                            final_status = TaskStatus.FAILED
                        final_verified = bool(is_verified and final_status == TaskStatus.COMPLETED)
                        step_status = (
                            "completed" if final_status == TaskStatus.COMPLETED
                            else "unverified" if final_status == TaskStatus.PARTIAL
                            else "failed"
                        )
                        if kind != "agent":
                            rec_kind = "volume" if (kind == "tool" and tool_name == "volume") else kind
                            rec_target = (
                                verified_mixer or route.payload[1].get("app", "")
                                if (kind == "media" and route.payload and route.payload[0] == "app_volume")
                                else ""
                            )
                            if tool_name == "run_tests":
                                rec_kind, rec_target = "run_tests", semantic_intent.project_binding(mem)
                            mem.record_action(
                                task_id,
                                step_id=f"exec_{kind}",
                                label=route.text[:140],
                                kind=rec_kind,
                                target=rec_target,
                                status=step_status,
                                verified=final_verified,
                                detail=reply[:400],
                                source=kind,
                                local_only=is_local_only,
                            )
                        mem.update_task(
                            task_id,
                            status=final_status,
                            final_outcome=reply[:500],
                            verified=final_verified,
                            local_only=is_local_only,
                        )
                        is_verified = final_verified
                    else:
                        is_verified = bool(cur.verified and cur.status == TaskStatus.COMPLETED)
                        is_local_only = bool(is_local_only or cur.local_only)
            if turn_id and kind != "brain":
                mem.complete_turn(
                    turn_id,
                    reply,
                    route_kind=kind,
                    provider="direct",
                    tool_names=[tool_name or kind],
                    verified_outcomes=[reply[:240]] if is_verified else [],
                    task_id=task_id or "",
                    local_only=is_local_only,
                )
        return reply, suggestion

    # A delegated executor charges its own step budget. Never charge the
    # outer route as a second action for a one-step typed plan.
    delegated = (kind in {"music_source","informal","agent","goal","autonomous","project_flow","brain","desktop"}
                 or (kind == "skill" and route.payload[0] == "run")
                 or (kind == "media" and route.payload[0] == "app_volume")
                 or (kind == "tool" and not route.payload[0] and route.payload[1]
                     and (route.payload[1][0] in {"volume","theme","set_timer"} or (
                         route.payload[1][0] == "window_action" and route.payload[1][1].get("action") in {"minimize","maximize","restore"}))))
    if kind == "music_source":
        # Only an unambiguous music player may be adjusted. A browser or call
        # app may carry the conversation itself. Never lower master volume.
        snap = general_reasoner.collect_environment_snapshot()
        audio = snap.get("active_audio_apps", {})
        players = [key for key in ("spotify", "vlc")
                   if audio.get(key, {}).get("playing") and not audio[key].get("muted")]
        if len(players) != 1:
            return _finalize("Which app's music should I turn down?", local_only=True)
        plan = general_reasoner.control_plan("app_volume", {"app":players[0], "action":"down"})
        route = Route("informal", route.text, plan)
    if route.kind == "informal":
        outcome = general_reasoner.reason_and_execute(
            route.text, cancel=cancel, progress=progress, approve=approve, notify=notify,
            targets=targets, memory=mem, task_id=task_id, plan=route.payload, local_plan=True)
        return _finalize(outcome, tool_name="informal", local_only=True)
    if not delegated:
        cancel.action()
    try:
        if kind == "web_agent":
            from memory.schemas import TaskStatus
            wa_payload = route.payload or {}
            report = web_agent.run_web_agent(
                wa_payload.get("goal", route.text),
                start_url=wa_payload.get("start_url", ""),
                approve=approve,
                cancel=cancel,
                progress=progress,
            )
            st_map = {
                "completed": TaskStatus.COMPLETED,
                "partial": TaskStatus.PARTIAL,
                "cancelled": TaskStatus.CANCELLED,
                "blocked": TaskStatus.FAILED,
                "failed": TaskStatus.FAILED,
            }
            return _finalize(
                report.format_reply(),
                verified=report.verified,
                status=st_map.get(report.status, TaskStatus.FAILED),
                tool_name="web_agent_browse",
                local_only=True,
            )
        if kind == "project_flow":
            return _finalize(
                workflows.run_project(
                    route.payload or tools_gwen.normalize(route.text),
                    cancel, pause, progress, approve, memory=mem, task_id=task_id, structured=True,
                ),
                tool_name="project_flow",
                local_only=True,
            )
        if kind in {"inspect_controls","compare_tabs","navigate_tab","visible_video"}:
            if kind == "inspect_controls":
                ok, reply = guided_inspection.controls(*route.payload, cancel)
            else:
                box = tool_bridge.registry()
                if not box:
                    return _finalize("Chrome integration is unavailable.", local_only=True)
                from jarvis import chrome_bridge
                bridge = chrome_bridge.get(box.cfg)
                if not bridge or not bridge.connected:
                    return _finalize("Chrome is disconnected.", local_only=True)
                if kind == "visible_video":
                    ok, reply = run_scope.dispatch("visible_video", {"index":route.payload[0]},
                        lambda: browser_control.play_visible_video(bridge, *route.payload, cancel))
                    if ok:
                        targets.record("youtube", True)
                elif kind == "navigate_tab":
                    ok, reply = run_scope.dispatch("chrome_tab", {"name":route.payload[0]},
                        lambda: guided_inspection.navigate(bridge, *route.payload, cancel))
                else:
                    ok, reply = guided_inspection.compare(bridge, *route.payload, cancel)
            return _finalize(reply, verified=ok, tool_name=kind, local_only=True)
        if kind == "page_read":
            return _finalize(
                workflows.summarize_tab(cancel, memory=mem, task_id=task_id),
                tool_name="page_read",
                local_only=True,
            )
        if kind == "button":
            from memory.schemas import TaskStatus
            btn_reply = run_scope.dispatch("button", {"target":route.payload},
                lambda: desktop_control.invoke_named_button(*route.payload, approve, cancel))
            low_b = btn_reply.lower()
            if "the window content changed." in low_b:
                return _finalize(btn_reply, verified=True, status=TaskStatus.COMPLETED, tool_name="button")
            if low_b.startswith(("cancelled", "stopped")):
                return _finalize(btn_reply, verified=False, status=TaskStatus.CANCELLED, tool_name="button")
            if "unverified" in low_b or "couldn't verify" in low_b:
                return _finalize(btn_reply, verified=False, status=TaskStatus.PARTIAL, tool_name="button")
            return _finalize(btn_reply, verified=False, status=TaskStatus.FAILED, tool_name="button")
    except (workflows.WorkflowError, browser_control.BrowserError, dev_assistant.DevError,
            desktop_control.ControlError, vision.VisionError, TimeoutError) as exc:
        return _finalize(
            str(exc) or "Task timed out.",
            verified=False,
            tool_name=kind,
            local_only=initial_local_only,
        )

    if kind == "goal":
        return _finalize(
            goal_engine.execute(route.text, cancel, pause, progress, approve, notify, targets, memory=mem, task_id=task_id, structured=True),
            tool_name="goal",
            local_only=True,
        )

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
        if mem is not None and not cancel.is_set():
            if report.artifacts.get("document_path"):
                mem.record_file(report.artifacts["document_path"], task_id=task_id)
            if task_id:
                from memory.schemas import TaskStatus
                for item in report.completed:
                    mem.record_action(
                        task_id, step_id=item.step_id, label=item.label, kind=item.kind,
                        status="completed", verified=item.verified, detail=item.detail, source=item.source,
                        local_only=True,
                    )
                for item in report.failed:
                    mem.record_action(
                        task_id, step_id=item.step_id, label=item.label, kind=item.kind,
                        status="failed", verified=False, detail=item.detail, source=item.source,
                        local_only=True,
                    )
                status_map = {
                    autonomous_agent.RunStatus.FINISH: TaskStatus.COMPLETED,
                    autonomous_agent.RunStatus.PARTIAL: TaskStatus.PARTIAL,
                    autonomous_agent.RunStatus.STOPPED: TaskStatus.CANCELLED,
                    autonomous_agent.RunStatus.DENIED: TaskStatus.CANCELLED,
                    autonomous_agent.RunStatus.FAIL: TaskStatus.FAILED,
                }
                mem.update_task(
                    task_id,
                    status=status_map.get(report.status, TaskStatus.FAILED),
                    final_outcome=report.format_summary(),
                    verified=(report.status == autonomous_agent.RunStatus.FINISH),
                    local_only=True,
                )
        return _finalize(
            report.format_summary(),
            verified=(report.status == autonomous_agent.RunStatus.FINISH),
            tool_name="autonomous",
            local_only=True,
        )

    if kind == "dev":
        action_kind, arg = route.payload
        box = tool_bridge.registry()
        try:
            project = dev_assistant.resolve_project(box=box)
        except Exception as exc:
            return _finalize(str(exc), verified=False, tool_name="dev")
        if mem is not None:
            mem.project.upsert_project(
                root=project.root,
                name=project.name,
                build_system=project.build_system,
                framework="Spring Boot" if project.is_spring_boot else "",
                activate=True,
            )
        if action_kind == "inspect_project":
            return _finalize(
                f"Project: {project.name} ({project.root})\n"
                f"Build: {project.build_system}"
                + (" (Spring Boot)" if project.is_spring_boot else "")
                + f" | Git: {'yes' if project.is_git_repo else 'no'}"
                + (f" | Tool: {project.build_executable}" if project.build_executable else ""),
                verified=True,
                tool_name="inspect_project",
                local_only=True,
            )
        if action_kind == "open_ide":
            res = run_scope.dispatch("dev_project", {"action":"open_" + arg.replace(" ", "")},
                lambda: dev_assistant.open_workspace(project, arg, approve, cancel))
            if res.get("ok") and mem is not None:
                mem.project.upsert_project(root=project.root, name=project.name, preferred_ide=res["ide"])
            return _finalize(
                f"Opened {project.name} in {res['ide']}." if res.get("ok") else res.get("error", "Could not open IDE."),
                verified=bool(res.get("ok")),
                tool_name="open_ide",
            )
        if action_kind == "run_tests":
            if project.build_system != arg:
                return _finalize(f"Project '{project.name}' uses {project.build_system}, not {arg}.", verified=False, tool_name="run_tests")
            try:
                res = run_scope.dispatch("dev_project", {"action":"run_tests"},
                    lambda: dev_assistant.run_build(project, "test", approve, cancel))
                if mem is not None and not cancel.is_set() and res.exit_code >= 0:
                    mem.record_build_result(project_info=project, build_result=res, task_id=task_id)
                return _finalize(
                    f"{arg.title()} tests {'PASSED' if res.ok else 'FAILED'} in {res.duration_s:.1f}s.\n"
                    f"{res.diagnostics.root_cause_explanation}",
                    verified=bool(res.ok),
                    tool_name="run_tests",
                )
            except dev_assistant.DevError as exc:
                return _finalize(str(exc), verified=False, tool_name="run_tests")
        if action_kind == "git_inspect":
            try:
                if arg == "diff":
                    d = github_workflow.diff_summary(project.root)
                    return _finalize(
                        dev_assistant.redact_sensitive(d or "No unstaged diff."),
                        verified=True,
                        tool_name="git_diff",
                        local_only=True,
                    )
                st = github_workflow.inspect_repo(project.root)
                if mem is not None:
                    mem.project.upsert_project(
                        root=project.root,
                        name=project.name,
                        repo_branch=st.branch,
                        repo_remote=st.remote_url or "",
                        repo_head_sha=st.head_sha,
                    )
                if arg == "branch":
                    return _finalize(
                        f"Branch: {st.branch} (HEAD {st.head_sha[:10]}, upstream: {st.upstream or 'none'}, +{st.ahead}/-{st.behind})",
                        verified=True,
                        tool_name="git_branch",
                    )
                if arg == "log":
                    return _finalize(
                        dev_assistant.redact_sensitive("\n".join(st.recent_commits) or "No commits yet."),
                        verified=True,
                        tool_name="git_log",
                        local_only=True,
                    )
                return _finalize(
                    f"Repo: {st.root.name} | Branch: {st.branch} ({st.head_sha[:10]})\n"
                    f"Remote: {st.remote_url or 'none'} | Staged: {len(st.staged)} | Modified: {len(st.modified)} | Untracked: {len(st.untracked)}",
                    verified=True,
                    tool_name="git_status",
                )
            except github_workflow.GitWorkflowError as exc:
                return _finalize(str(exc), verified=False, tool_name="git_inspect")

    if kind == "browser":
        payload, box = route.payload
        res = run_scope.dispatch("youtube_search_play", {"query":payload["query"]},
            lambda: browser_control.search_and_play_first_video(
                payload["query"], box, cancel=cancel, progress=progress))
        if res.get("ok"):
            targets.record("youtube", True)
            if mem is not None:
                mem.record_verified_result(
                    summary=f"Played YouTube video for '{payload['query']}'",
                    outcome=res.get("message") or "Playing video",
                    category="browser",
                    actions_attempted=["youtube_search", "play_first_video"],
                    task_id=task_id,
                )
        return _finalize(
            res.get("message") or res.get("error") or "Browser action failed.",
            verified=bool(res.get("ok")),
            tool_name="browser",
        )

    if kind == "agent":
        result = reasoning_agent.execute(
            route.text, cancel, progress, approve, notify, targets=targets, task_id=task_id
        )
        return _finalize(result, tool_name="agent", local_only=True)

    if kind == "vision":
        cache = getattr(targets, "observations", None)
        reply = vision.inspect_structured_first(
            route.payload, approve, cancel, progress, cache=cache, require_opt_in=False
        )
        low_v = (reply or "").lower()
        ok_vis = bool(reply) and not any(
            m in low_v for m in (
                "cancelled", "stopped", "revoked", "couldn't", "failed", "not found",
                "enable screen vision", "no matching", "no description", "expired", "unavailable",
            )
        )
        return _finalize(reply, verified=ok_vis, tool_name="vision", local_only=True)

    if kind == "integration":
        task, box = route.payload
        iname, iargs = task
        reply = run_scope.dispatch(iname, iargs,
            lambda: integrations.run(task, box, approve, notify, cancel, progress),
            read_only=iname in {"chrome_read","chrome_tabs","chrome_status","recall","list_memories"})
        low_i = (reply or "").lower()
        ok_int = bool(reply) and not any(
            m in low_i for m in (
                "cancelled", "stopped", "unavailable", "no matching", "can't save",
                "what should", "isn't open", "isn't linked", "couldn't", "choose connect",
                "requires premium", "please reconnect", "unknown routine", "no text selected",
                "was not verified",
            )
        )
        if iname == "chrome_video":
            ok_int = reply in {"Video paused.", "Video playing.", "Video muted.", "Video unmuted."}
        if ok_int and not cancel.is_set():
            targets.observed(iname, iargs, report=reply)
        if mem is not None and not cancel.is_set():
            if iname == "remember" and ok_int:
                try:
                    mem.remember(iargs.get("fact", ""), permanent=True, source="user_explicit")
                except ValueError:
                    pass
            elif iname == "forget" and ok_int:
                mem.semantic.forget(iargs.get("query", ""))
            elif iname == "list_memories":
                extra = [r.text for r in mem.inspect_memories(include_legacy=False) if r.permanent]
                if extra and reply:
                    for item in extra:
                        if item not in reply:
                            reply = f"{reply}\n{item}"
        return _finalize(
            reply,
            verified=ok_int,
            tool_name=iname,
            local_only=(iname in _LOCAL_ONLY_INTEGRATIONS),
        )

    # Exact local controls and inferred plans use the same adapter evidence, run
    # budget, cancellation checks and per-step memory. No cloud call for shortcuts.
    control = None
    if kind == "tool" and not route.payload[0]:
        name, params = route.payload[1]
        mapped = {"volume":"system_volume", "theme":"theme_set", "set_timer":"timer_start"}.get(name)
        if mapped:
            control = (mapped, params)
        elif name == "window_action":
            from app_registry import PLANNER_TARGETS, canonical_app
            w_act = (params.get("action") or "").lower()
            w_app = canonical_app(tools_gwen.normalize(params.get("name") or params.get("app") or ""))
            if w_act in {"minimize", "maximize", "restore"} and w_app in PLANNER_TARGETS:
                control = ("window_action", {"action": w_act, "app": w_app})
            elif w_act in {"minimize", "maximize", "restore"}:
                return _finalize("Which supported window should I change?", verified=False)
    elif kind == "media" and route.payload[0] == "app_volume":
        control = route.payload
    if control:
        try:
            local = general_reasoner.control_plan(*control)
        except ValueError:
            return _finalize("Which control and value should I use?", verified=False)
        outcome = general_reasoner.reason_and_execute(
            route.text, cancel=cancel, progress=progress, approve=approve, notify=notify,
            targets=targets, memory=mem, task_id=task_id, plan=local, local_plan=True)
        if control[0] == "app_volume":
            # Remember the verified canonical mixer ID, not the user's alias.
            verified_mixer = local.steps[0].args["app"]
        return _finalize(outcome, tool_name="volume" if control[0]=="system_volume" else control[0])

    if kind == "tool":
        diagnostic, command = route.payload
        reply = (
            tool_bridge.diagnostics()
            if diagnostic
            else run_scope.dispatch(command[0], command[1],
                lambda: tool_bridge.run(*command, approve, notify, route.text),
                read_only=command[0] in tool_bridge.READ)
        )
        if command and command[0] == "window_action" and reply == "Window updated.":
            targets.observed(*command, report=reply)
        tname = "diagnostics" if diagnostic else command[0]
        from memory.schemas import TaskStatus
        ok_tool = bool(diagnostic) or tool_bridge.verified(tname, command[1], reply)
        state = TaskStatus.COMPLETED if ok_tool else TaskStatus.PARTIAL
        if reply == "Cancelled.":
            state = TaskStatus.CANCELLED
        outcome = reasoning_agent.Outcome(reply, state)
        return _finalize(
            outcome,
            tool_name=tname,
            local_only=(not diagnostic and tname in _LOCAL_ONLY_TOOLS),
        )

    if kind == "media":
        tool, params = route.payload
        ok = False
        try:
            handler = media.control if tool == "media_control" else appvolume.control
            ok, reply = run_scope.dispatch(tool, params, lambda: handler(**params))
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
        return _finalize(reply, verified=ok, tool_name=tool)

    if kind == "desktop":
        task, is_planner = route.payload
        try:
            if is_planner:
                commands = planner.direct_plan(route.text)
                if not commands and general_reasoner.is_available():
                    outcome = general_reasoner.reason_and_execute(
                        route.text, cancel=cancel, progress=progress, approve=approve, notify=notify,
                        targets=targets, memory=mem, task_id=task_id)
                    if outcome is None:
                        return _finalize("Which desktop actions should I take?", verified=False)
                    return _finalize(outcome, tool_name="desktop", local_only=True)
                if not commands:
                    commands = planner.propose(route.text, cancel)
            else:
                commands = ["list apps" if task[0] == "list" else " ".join(task)]
            plan = general_reasoner.desktop_plan(route.text, commands)
        except (ValueError, RuntimeError, TimeoutError, InterruptedError):
            return _finalize("I couldn't validate the desktop request. No actions ran.", verified=False)
        outcome = general_reasoner.reason_and_execute(
            route.text, cancel=cancel, progress=progress, approve=approve, notify=notify,
            targets=targets, memory=mem, task_id=task_id, plan=plan, local_plan=True)
        return _finalize(outcome, tool_name="desktop")

    if kind == "skill":
        import skill_store as sk_mod
        import checkpoint_store as cp_mod
        action, sname = route.payload
        sstore = sk_mod.SkillStore()
        if action == "save":
            ok_s, reply_s = general_reasoner.save_last_trace_as_skill(sname, store=sstore)
            return _finalize(reply_s, verified=ok_s, tool_name="skill_save", local_only=True)
        if action in {"list","suggest"}:
            skills = sstore.suggestions(sname) if action == "suggest" else sstore.list_skills(include_revoked=False)
            if not skills and action == "suggest":
                return _finalize("No matching saved workflows.", verified=True, local_only=True)
            if not skills:
                return _finalize("No saved skills yet. Run a task and say 'save that as a skill called <name>'.", verified=True, tool_name="skill_list", local_only=True)
            lines = []
            for sk in skills:
                info = sk.provenance
                good = info.get("completed",0)
                runs = good + info.get("failed",0) + info.get("partial",0)
                lines.append(f"- {sk.name} ({len(sk.steps)} steps, {good}/{runs} completed) — {sk.description[:80]}")
            return _finalize("Saved skills:\n" + "\n".join(lines), verified=True, tool_name="skill_list", local_only=True)
        if action in {"delete", "revoke"}:
            rec = sstore.find_by_name(sname)
            if rec is None:
                return _finalize(f"No saved skill named '{sname}'.", verified=False, tool_name="skill_delete", local_only=True)
            if action == "revoke":
                sstore.revoke_skill(rec.skill_id, reason="user_request")
                return _finalize(f"Revoked skill '{rec.name}'.", verified=True, tool_name="skill_revoke", local_only=True)
            sstore.delete_skill(rec.skill_id)
            return _finalize(f"Deleted skill '{rec.name}'.", verified=True, tool_name="skill_delete", local_only=True)
        if action == "run":
            out = general_reasoner.run_saved_skill(
                sname,
                cancel=cancel,
                progress=progress,
                approve=approve,
                notify=notify,
                targets=targets,
                memory=mem,
                store=sstore,
                checkpoint_store=cp_mod.CheckpointStore(),
            )
            return _finalize(out, tool_name="skill_run", local_only=True)

    if kind == "checkpoint":
        import checkpoint_store as cp_mod
        from safety_guard import RequiredReview
        action, cid = route.payload
        cstore = cp_mod.CheckpointStore()
        if action == "discard":
            resumable = cstore.list_resumable()
            if not resumable:
                return _finalize("No interrupted tasks to clear.", verified=True, tool_name="checkpoint_discard", local_only=True)
            for rec in resumable:
                cstore.delete(rec.checkpoint_id)
            return _finalize(f"Cleared {len(resumable)} interrupted task checkpoint{'s' if len(resumable) != 1 else ''}.", verified=True, tool_name="checkpoint_discard", local_only=True)
        if action == "resume":
            target_id = cid
            if not target_id:
                resumable = cstore.list_resumable()
                if not resumable:
                    return _finalize("There is no interrupted task to resume.", verified=False, tool_name="checkpoint_resume", local_only=True)
                target_id = resumable[0].checkpoint_id
            out = general_reasoner.resume_checkpoint(
                target_id,
                checkpoint_store=cstore,
                cancel=cancel,
                progress=progress,
                approve=lambda steps: approve(RequiredReview("resume_checkpoint", list(steps))),
                notify=notify,
                targets=targets,
                memory=mem,
            )
            return _finalize(out, tool_name="checkpoint_resume", local_only=True)

    if kind == "brain":
        interpreted = route.payload == "interpret" or general_reasoner.should_reason(route.text, memory=mem)
        if interpreted:
            import checkpoint_store as cp_mod
            outcome = general_reasoner.reason_and_execute(
                route.text,
                cancel=cancel,
                progress=progress,
                approve=approve,
                notify=notify,
                targets=targets,
                memory=mem,
                turn_id=turn_id,
                checkpoint_store=cp_mod.CheckpointStore(),
            )
            if outcome is not None:
                if mem is not None and turn_id and not cancel.is_set():
                    cur = mem.conversation.get_turn(turn_id)
                    if cur is not None and cur.status != "completed":
                        mem.complete_turn(
                            turn_id,
                            outcome.reply,
                            route_kind="agent",
                            provider="general_reasoner",
                            verified_outcomes=[outcome.reply[:240]] if outcome.verified else [],
                            local_only=True,
                        )
                return outcome.reply, ""
        try:
            return brain.answer(
                route.text, on_fragment, approve, notify, cancel, progress, turn_id=turn_id,
                **({"chat_only": True} if interpreted else {})
            )
        except Exception:
            logging.exception("Local model failure")
            return "Local AI unavailable. Type help for offline shortcuts.", ""

    raise ValueError(f"Unsupported async route kind: {kind}")
