"""Bounded project and browser workflows. Never use model output as a command."""
from __future__ import annotations

import re
import time

import capabilities
import agent_protocol
import run_scope
import agent_tasks
import autonomous_agent as aa
import browser_control as browser
import dev_assistant as dev
import github_workflow as git
import planner
import tool_bridge


class WorkflowError(ValueError):
    pass


# Only the user's own request supplies scope. No project or page contents go to the planner.
EVIDENCE = {
    "project": r"\b(?:project|codebase|workspace|spring boot|repo)\b",
    "branch": r"\bbranch\b",
    "status": r"\b(?:status|dirty|untracked|working tree|working directory)\b",
    "diff": r"\b(?:diff|changes|changed|modified|edits)\b",
    "log": r"\b(?:history|log|commits?)\b",
    "tests": r"\b(?:run|execute|launch|start|rerun)\b.*\btests?\b",
    "diagnose": r"\b(?:debug|diagnose|troubleshoot|failing|fails|broken|fix|failure)\b",
    "vscode": r"\b(?:open|launch|start)\b.*\bvs ?code\b",
    "intellij": r"\b(?:open|launch|start)\b.*\bintellij\b",
}
READ_ONLY = {"project", "branch", "status", "diff", "log"}
UNSUPPORTED = re.compile(
    r"\b(?:never|not|don't|dont|without|except|avoid|skip|push|delete|remove|reset|"
    r"install|deploy|publish|upload|password|token|secret|credentials|rebase|merge|"
    r"submit|send|shell|terminal|powershell|cmd|browser|chrome|localhost)\b|[;&|]"
)


_NON_PROJECT_DOMAIN_RE = re.compile(
    r"\b(?:timer|countdown|alarm|volume|sound|audio|mute|unmute|spotify|youtube|notepad|paint|calculator|dark mode|light mode|theme)\b"
)


def project_goal(cmd):
    if not re.search(r"\b(?:git|repo|repository|project|codebase|workspace|spring boot|maven|gradle)\b", cmd):
        return False
    if _NON_PROJECT_DOMAIN_RE.search(cmd):
        return False
    return bool(re.match(
        r"^(?:diagnose|debug|troubleshoot|fix|why (?:is|does)|run (?:the |my )?(?:project |unit )?tests|"
        r"inspect|check|show|report|give me|tell me|review|open|launch|what(?:'s| is| has))\b", cmd
    ) and (any(re.search(pattern, cmd) for key, pattern in EVIDENCE.items() if key != "project")
           or re.search(r"\b(?:git|repo|repository)\b", cmd)))


def project_plan(cmd, cancel, *, memory=None):
    if cancel.is_set():
        raise WorkflowError("Stopped.")
    if agent_tasks.has_blocked_request(cmd) or len(cmd) > 400 or UNSUPPORTED.search(cmd):
        raise WorkflowError("Please separate the project checks from other actions.")
    if cmd in {"show git details", "show git overview", "check my repo"}:
        return ("status",)
    if re.fullmatch(r"(?:fix|debug|diagnose|troubleshoot) (?:my |the )?(?:spring boot|project|maven|gradle)(?: (?:project|error|failure|build|tests?))*", cmd):
        return ("diagnose",)
    if re.fullmatch(r"run (?:the |my )?(?:project |unit )?tests", cmd):
        return ("tests",)
    clauses = re.split(r"\s+(?:and then|and|then|followed by)\s+|,\s*", cmd)
    if len(clauses) > 8:
        raise WorkflowError("Split this into at most eight project actions.")
    # One canonical tool per clause, ordered exactly as spoken.
    choices = []
    for clause in clauses:
        keys = {k for k, pattern in EVIDENCE.items() if re.search(pattern, clause)}
        if keys <= {"project"} and re.search(r"\b(?:git|repo|repository)\b", clause):
            # Let the selected planner distinguish only evidence-supported reads.
            if re.search(r"\b(?:lately|recently|since|working on|touched)\b", clause):
                keys.update(("status", "log"))
            if re.search(r"\b(?:working copy|pending|uncommitted)\b", clause):
                keys.update(("status", "diff"))
            if "checked out" in clause:
                keys.add("branch")
        if len(keys) > 1:
            keys.discard("project")
        if not keys and re.fullmatch(r"[a-z ]{3,72}", clause):
            keys = READ_ONLY
        if not keys:
            raise WorkflowError("I couldn't identify every project step. No commands ran.")
        choices.append(keys)
    if all(len(keys) == 1 for keys in choices):
        plan = [next(iter(keys)) for keys in choices]
    else:
        # Only user text + sanitized opaque metadata go to the selected planner. Its suggestions cannot add writes.
        if any(len(group) > 1 and group - READ_ONLY for group in choices):
            raise WorkflowError("Please separate builds and IDE actions into individual steps.")
        ask_kw = {"project": True}
        if memory is not None:
            import os
            from memory import LLMTaskKind
            ctx_str = memory.engineer_context(
                cmd,
                task_kind=LLMTaskKind.PROJECT_PLANNING,
                provider=os.getenv("GWEN_PROVIDER", "local"),
            ).render_planner_context()
            if ctx_str:
                ask_kw["context"] = ctx_str
        plan = planner.worker.ask(cmd, cancel, 30, **ask_kw).get("steps")
    # Small planners sometimes emit one log call per requested commit.
    # Collapse only identical read-only log requests for a single history clause.
    if (len(choices) == 1 and isinstance(plan, list) and 1 < len(plan) <= 8
            and all(item == "log" for item in plan) and re.search(r"\b(?:entries|commits|history)\b", cmd)):
        plan = ["log"]
    if (not isinstance(plan, list) or len(plan) != len(choices)
            or any(type(k) is not str or k not in allowed for k, allowed in zip(plan, choices))
            or len(set(plan)) != len(plan)):
        raise WorkflowError("Ambiguous or repeated project actions. Please separate the steps.")
    if "tests" in plan and "diagnose" in plan:
        # Diagnosis already runs the full test suite and verifies an approved repair.
        plan.remove("tests")
    if set(plan) & {"tests", "diagnose"} and not re.search(
        r"^(?:fix|debug|diagnose|troubleshoot|run|execute|open|launch|inspect|check)\b", cmd
    ):
        raise WorkflowError("Say 'run project tests' to execute the build.")
    return tuple(plan)


def run_project(cmd, cancel, pause, progress, approve, *, memory=None, task_id=None, structured=False):
    from reasoning_agent import Outcome
    from memory.schemas import TaskStatus
    import run_scope
    plan = project_plan(cmd, cancel, memory=memory)
    if cancel.is_set():
        return Outcome("Stopped.", TaskStatus.CANCELLED) if structured else "Stopped."
    if any(key not in capabilities.PROJECT_IDS for key in plan):
        raise WorkflowError("Unsupported project action.")
    scope = run_scope.current()
    if scope and len(plan) > scope.budget.max_steps:
        raise WorkflowError("Project plan exceeds the action budget.")
    project = dev.resolve_project(box=tool_bridge.registry())
    if ("maven" in cmd and project.build_system != "maven"
            or "gradle" in cmd and project.build_system != "gradle"
            or "spring boot" in cmd and not project.is_spring_boot):
        msg = "The selected project does not match the requested stack."
        if memory is not None and task_id:
            from memory.schemas import TaskStatus
            memory.update_task(task_id, status=TaskStatus.FAILED, final_outcome=msg, verified=False, local_only=True)
        return Outcome(msg, TaskStatus.FAILED) if structured else msg
    if memory is not None:
        memory.project.upsert_project(
            root=project.root,
            name=project.name,
            build_system=project.build_system,
            framework="Spring Boot" if project.is_spring_boot else "",
            activate=True,
        )
    result = []
    all_ok = bool(plan)
    cancelled = False
    deadline = time.monotonic() + 180
    for index, key in enumerate(plan, 1):
        while pause and pause.is_set() and time.monotonic() < deadline and not cancel.wait(.1):
            pass
        if cancel.is_set() or time.monotonic() >= deadline:
            result.append("Stopped before the next step.")
            all_ok = False
            cancelled = cancel.is_set()
            break
        if key not in READ_ONLY and aa.get_mode() == aa.AgentMode.OBSERVE:
            result.append("Observe mode blocked this action.")
            all_ok = False
            break
        progress(f"{index}/{len(plan)} {key} - {project.name}")
        run_scope.action()
        try:
            if key == "project":
                result.append(f"{project.name} uses {project.build_system}.")
            elif key == "diff":
                result.append(dev.redact_sensitive(git.diff_summary(project.root) or "No unstaged changes."))
            elif key in {"branch", "log", "status"}:
                state = git.inspect_repo(project.root)
                if memory is not None:
                    memory.project.upsert_project(
                        root=project.root,
                        name=project.name,
                        repo_branch=state.branch,
                        repo_remote=state.remote_url or "",
                        repo_head_sha=state.head_sha,
                    )
                if key == "branch":
                    result.append(f"Branch {state.branch} at {state.head_sha[:10]}")
                elif key == "log":
                    result.append(dev.redact_sensitive("\n".join(state.recent_commits)))
                else:
                    result.append(f"{len(state.staged)} staged, {len(state.modified)} modified, {len(state.untracked)} untracked.")
            elif key in {"intellij", "vscode"}:
                opened = run_scope.dispatch("dev_project", {"action":"open_" + key},
                    lambda: dev.open_workspace(project, "vs code" if key == "vscode" else key, approve, cancel))
                if not opened.get("ok"):
                    raise WorkflowError(opened.get("error") or "IDE launch unverified.")
                if memory is not None:
                    memory.project.upsert_project(root=project.root, name=project.name, preferred_ide=opened["ide"])
                result.append(f"Opened {project.name} in {opened['ide']}.")
            else:
                build = run_scope.dispatch("dev_project", {"action":"run_tests"},
                    lambda: dev.run_build(project, "test", approve, cancel, timeout=min(120, max(1, deadline-time.monotonic()))))
                if memory is not None and not cancel.is_set() and build.exit_code >= 0:
                    memory.record_build_result(project_info=project, build_result=build, task_id=task_id)
                if build.ok:
                    result.append(f"{project.build_system.title()} tests passed in {build.duration_s:.1f}s.")
                    if key == "diagnose":
                        result.append("The test run did not reproduce a failure. No edits made.")
                else:
                    result.append(f"Tests failed. {build.diagnostics.root_cause_explanation}")
                    repaired = False
                    if re.search(r"(?:^|\bthen |\band )fix\b", cmd) and not cancel.is_set():
                        run_scope.action()
                        ok_fix, msg_fix = dev.verified_repair(project, build, approve, cancel, progress)
                        result.append(msg_fix)
                        repaired = bool(ok_fix)
                        if memory is not None and ok_fix:
                            memory.record_verified_result(
                                summary=f"Repaired {project.name} compiler error",
                                outcome=msg_fix,
                                category="build",
                                actions_attempted=["diagnose", "verified_repair", "test"],
                                task_id=task_id,
                            )
                    if not repaired:
                        all_ok = False
                        break
        except (dev.DevError, git.GitWorkflowError, WorkflowError, OSError) as exc:
            result.append(f"Stopped at {key}. {dev.redact_sensitive(str(exc))}")
            all_ok = False
            break
    out = "\n".join(result)
    status = TaskStatus.CANCELLED if cancelled else (TaskStatus.COMPLETED if all_ok else TaskStatus.FAILED)
    if memory is not None and task_id:
        memory.record_action(
            task_id,
            step_id="exec_project_flow",
            label=cmd[:140],
            kind="project_flow",
            status="completed" if all_ok else "failed",
            verified=bool(all_ok),
            detail=out[:400],
            source="project_flow",
            local_only=True,
        )
        memory.update_task(
            task_id,
            status=status,
            final_outcome=out[:500],
            verified=bool(all_ok),
            local_only=True,
        )
    return Outcome(out, status) if structured else out


def summarize_tab(cancel, *, memory=None, task_id=None, structured=False):
    def _record_outcome(msg: str, *, ok: bool, cancelled: bool = False) -> str:
        if memory is not None and task_id:
            from memory.schemas import TaskStatus
            status = TaskStatus.CANCELLED if cancelled else (TaskStatus.COMPLETED if ok else TaskStatus.FAILED)
            memory.record_action(
                task_id,
                step_id="exec_page_read",
                label="Summarize active Chrome tab",
                kind="page_read",
                status="completed" if ok else "failed",
                verified=bool(ok),
                detail=msg[:400],
                source="chrome_dom",
                local_only=True,
            )
            memory.update_task(
                task_id,
                status=status,
                final_outcome=msg[:500],
                verified=bool(ok),
                local_only=True,
            )
        return (ok, msg) if structured else msg

    box = tool_bridge.registry()
    if not box:
        return _record_outcome("Chrome integration is unavailable.", ok=False)
    from jarvis import chrome_bridge
    bridge = chrome_bridge.get(box.cfg)
    if not bridge.connected or cancel.is_set():
        return _record_outcome(
            "Chrome is disconnected or the request was stopped.",
            ok=False,
            cancelled=cancel.is_set(),
        )
    tabs = [t for t in bridge.call("tabs") or [] if t.get("active")]
    if len(tabs) != 1:
        return _record_outcome("I need a single active Chrome tab. Select one Chrome window.", ok=False)
    binding = browser.bind_tab(tabs[0])
    scope = run_scope.current()
    if scope and scope.active_tab:
        expected = scope.active_tab
        if (binding.tab_id, binding.window_id, binding.url) != (expected.tab_id, expected.window_id, expected.url):
            return _record_outcome("The active tab changed. Please ask again.", ok=False)
    if cancel.is_set():
        return _record_outcome("Stopped.", ok=False, cancelled=True)
    page = browser.read_page(bridge, binding)
    if cancel.is_set():
        return _record_outcome("Stopped.", ok=False, cancelled=True)
    tab = browser.revalidate_binding(bridge, binding, allow_same_host_path_change=False)
    if not tab.get("active"):
        return _record_outcome("The active tab changed. Please ask again.", ok=False)
    material = page["text"] if agent_protocol.holds_nothing(page["selection"]) else page["selection"]
    summary = aa.safe_summarize(material)
    if agent_protocol.holds_nothing(summary):
        return _record_outcome("No readable summary found.", ok=False)
    if scope:
        scope.active_tab = binding
    if memory is not None and not cancel.is_set():
        memory.record_browser_page(
            tab_id=binding.tab_id,
            origin=binding.origin,
            url=binding.url,
            title=binding.title,
            summary=summary,
            task_id=task_id,
        )
    return _record_outcome(f"{binding.origin}\n{summary}", ok=True)
