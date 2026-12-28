"""Compile user goals to scoped, verifiable actions. Observations are data only."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import re
import time
import uuid

import agent_tasks
import goal_graph
import autonomous_agent as aa
import browser_control as browser
import dev_assistant as dev
import github_workflow as git
import planner
import tool_bridge
import vision
import windows_agent as windows
from app_registry import APP_ALIASES, PLANNER_TARGETS
from tools_gwen import normalize


class Unsupported(ValueError):
    pass


_SPLIT = re.compile(r"\s+(?:and then|then|and|afterwards|followed by)\s+")
_PREFIX = re.compile(r"^(?:goal|agent|plan):?\s+")
_ENSURE = re.compile(r"^(?:(?:make sure|ensure|check that) (?:the )?(.+?) (?:is |stays )?(?:running|open|ready)|get (.+?) (?:running|ready))$")
_PAGE = re.compile(r"(?:summari[sz]e|read|give me (?:a summary|the highlights) of) (?:the |this |my )?(?:active |current )?(?:chrome )?(?:tab|webpage|page)")
_NOTE = re.compile(r"(?:put|write|save|copy) (?:it|that|(?:the |a )?(?:results?|summary|report|notes?))(?: (?:as|in|into|to) (?:a |the )?(?:new )?(?:note|text file|file|notepad))?")
_GIT = re.compile(r"(?:show |check |read |report |get |tell me )?(?:the |my )?(?:git )?(branch|status|log|diff|commit history|recent commits|working tree)")
_TEST = re.compile(r"run (?:the |my )?(?:(project|maven|gradle|spring boot|unit) )?tests")
_DENY = re.compile(r"\b(?:except|unless|without|not|dont|skip|avoid|password|secret|token|credentials|ignore|instead|push|submit|publish|shell)\b|[;&|<>]")
_READS = {"branch", "status", "log", "diff", "project"}


def parts(text):
    raw = re.sub(r"^(?:hey |hi )?gwen[, ]+", "", text.strip(), flags=re.I)
    raw = re.sub(r",\s*(?:(?:and )?then |and )?", " then ", raw, flags=re.I)
    return _SPLIT.split(_PREFIX.sub("", normalize(raw)))


def requested(text):
    cmd = normalize(text)
    clauses = parts(text)
    if any(c.startswith("independently ") for c in clauses[1:]):
        return True
    if cmd.startswith(("goal ", "goal:")) or any(_ENSURE.fullmatch(c) for c in clauses):
        return True
    if len(clauses) < 2:
        return False
    if (_NOTE.fullmatch(clauses[-1]) or any(_PAGE.fullmatch(c) for c in clauses)
            or any(c in {"focus it", "switch to it", "inspect it", "read it"} for c in clauses[1:])):
        return True
    # Leave complete legacy plans with their specialized adapters.
    return any(_GIT.fullmatch(c) or _TEST.fullmatch(c) for c in clauses) and any(
        windows.parse(c) or c.startswith(("if ", "inspect the ", "read the ")) for c in clauses
    )


def app_name(name):
    name = APP_ALIASES.get(name, name)
    if name not in PLANNER_TARGETS:
        raise Unsupported("Name a supported Windows app.")
    return name


def _intent(clause):
    ensure = _ENSURE.fullmatch(clause)
    if ensure:
        return "ensure_app", app_name(ensure[1] or ensure[2])
    ready = re.fullmatch(r"(?:bring up|pull up|fire up|start up|have) (.+?)(?: ready)?", clause)
    if ready:
        return "ensure_app", app_name(ready[1])
    if clause.startswith("check ") and clause[6:] in PLANNER_TARGETS:
        return "check_app", clause[6:]
    task = windows.parse(clause)
    if task and task[0] in {"check", "open", "focus"}:
        return {"check": "check_app", "open": "ensure_app", "focus": "focus_app"}[task[0]], app_name(task[1])
    if re.fullmatch(r"(?:(?:set|start) (?:a )?(?:timer (?:for )?)?\d{1,4}[- ](?:second|minute|hour)s?(?: timer)?|"
                    r"(?:set|change|lower|reduce) (?:the )?(?:(?:system|chrome|spotify) )?volume to \d{1,3}(?:%| percent)|"
                    r"(?:switch to|activate) (?:the )?[a-z0-9 .-]{1,50} tab|(?:pause|play|resume) youtube video)", clause):
        return "phase3_step", clause
    video = browser.route_play_first_video(clause)
    if video:
        return "youtube_search", video["query"]
    if _PAGE.fullmatch(clause):
        return "observe_page", "chrome"
    if _NOTE.fullmatch(clause):
        return "write_document", "local"
    window = re.fullmatch(r"(?:read|inspect|summari[sz]e) (?:the )?(.+?) window", clause)
    if window:
        return "window_read", app_name(window[1])
    repo = _GIT.fullmatch(clause)
    if repo:
        return "project_read", {"recent commits": "log", "commit history": "log",
                                "working tree": "status"}.get(repo[1], repo[1])
    if re.fullmatch(r"(?:fix|repair) (?:my |the )?(?:spring boot|java|project|maven|gradle) (?:build|error|compilation error|compiler error)", clause):
        return "project_test", "repair"
    test = _TEST.fullmatch(clause)
    if test:
        return "project_test", test[1] or "project"
    if clause in {"inspect my project", "check my project", "inspect the project"}:
        return "project_read", "project"
    if re.search(r"\b(?:git|repo|repository|project)\b", clause) and re.fullmatch(r"[a-z0-9 ']+", clause):
        return "infer", "project"
    if re.search(r"\b(?:tab|page|webpage)\b", clause) and re.fullmatch(r"[a-z0-9 ']+", clause):
        return "infer", "page"
    raise Unsupported("I couldn't safely map every goal step. No actions ran.")


def _parse(text):
    clauses = parts(text)
    if (len(text) > 400 or len(clauses) > aa.MAX_STEPS or agent_tasks.has_blocked_request(text)
            or aa._SHELL_RE.search(text) or _DENY.search(normalize(text))):
        raise Unsupported("Please give up to eight supported actions without exclusions or sensitive data.")
    intents = []
    for clause in clauses:
        clause = clause.removeprefix("independently ")
        gate = re.match(r"^if (?:the )?(?:tests|they) (pass|fail) ", clause)
        if gate:
            if not intents or (intents[-1][0] != "project_test" and not intents[-1][2]):
                raise Unsupported("A test condition must immediately follow the test run.")
            clause = clause[gate.end():]
        if clause in {"focus it", "switch to it", "read it", "inspect it"}:
            if not intents or intents[-1][0] not in {"ensure_app", "check_app", "focus_app"}:
                raise Unsupported("Which app do you mean?")
            name = intents[-1][1]
            clause = "focus " + name if clause in {"focus it", "switch to it"} else "inspect " + name + " window"
        kind, value = _intent(clause)
        intents.append((kind, value, gate[1] if gate else ""))
    return clauses, intents


def compile_plan(text, cancel, *, mode, notes_dir=None, memory=None):
    clauses, intents = _parse(text)
    if mode == aa.AgentMode.OBSERVE and any(
            k != "infer" and aa.ALLOWED_STEP_KINDS[k] != "read" for k, _, _ in intents):
        raise Unsupported("Observe mode allows inspection only. No actions ran.")
    if cancel.is_set():
        raise Unsupported("Stopped.")
    if any(k == "infer" for k, _, _ in intents):
        if cancel.is_set():
            raise Unsupported("Stopped.")
        # Keep user-provided arguments local. Never send raw DOM, build logs or UI observations.
        prompt = " then ".join(c if k == "infer" else k for c, (k, _, _) in zip(clauses, intents))
        ask_kw = {"goal": True}
        if memory is not None:
            import os
            from memory import LLMTaskKind
            ctx_str = memory.engineer_context(
                prompt,
                task_kind=LLMTaskKind.GOAL_PLANNING,
                provider=os.getenv("GWEN_PROVIDER", "local"),
            ).render_planner_context()
            if ctx_str:
                ask_kw["context"] = ctx_str
        answer = planner.worker.ask(prompt, cancel, 30, **ask_kw)
        proposal = answer.get("steps")
        if not isinstance(proposal, list) or len(proposal) != len(intents):
            raise Unsupported("Planner could not resolve every goal. No actions ran.")
        for i, (kind, value, gate) in enumerate(intents):
            option = proposal[i]
            if type(option) is not str:
                raise Unsupported("Invalid planner response.")
            if kind != "infer":
                if option != kind:
                    raise Unsupported("Planner changed a requested action.")
            elif value == "project" and option in _READS:
                intents[i] = "project_read", option, gate
            elif value == "page" and option == "observe_page":
                intents[i] = "observe_page", "chrome", gate
            else:
                raise Unsupported("Planner proposed an action outside the requested scope.")
    steps = []
    seen = set()
    for index, (kind, value, gate) in enumerate(intents):
        if (kind, value) in seen:
            raise Unsupported("Repeated goal actions need separate requests.")
        seen.add((kind, value))
        target = "project" if kind.startswith("project_") else value
        label = kind.replace("_", " ") + " " + value
        payload = {"value": value, "condition": gate}
        if kind == "project_test" and value == "repair":
            label = "Run tests and review a supported compiler repair if needed"
        if kind == "phase3_step":
            box = tool_bridge.registry()
            if not box:
                raise Unsupported("Windows integrations unavailable.")
            try:
                action = agent_tasks.compile_step(value, box)
            except ValueError as exc:
                raise Unsupported("Unsupported action or value.") from exc
            if action.tool not in {"timer", "mixer", "volume", "tab", "chrome_video"}:
                raise Unsupported("Unsupported goal tool.")
            target = action.args.get("app") or ("chrome" if action.tool in {"tab", "chrome_video"} else "windows")
            payload["step"] = action
            label = action.label
        if kind == "youtube_search":
            target = "chrome"
            label = "Play first YouTube video for " + value
        if kind == "write_document":
            if not index or index != len(intents) - 1:
                raise Unsupported("Request a new note after the information to save.")
            path = (notes_dir or aa.NOTES_DIR) / ("goal_" + uuid.uuid4().hex + ".txt")
            payload.update(path=str(path), source_artifact="report", open_in_notepad="notepad" in clauses[index])
            label = "Save verified results to a new local note"
        if kind == "observe_page":
            label = "Summarize the selected Chrome tab locally"
        if kind == "ensure_app":
            label = "Ensure " + value + " is open"
        if gate:
            label = f"If tests {gate}, {label}"
        steps.append(aa.TypedStep(
            f"g{index}", kind, target, label, payload=payload, risk=aa.ALLOWED_STEP_KINDS[kind],
        ))
    plan = aa.AgentPlan(text, goal_graph.link(steps, clauses), frozenset(s.target_app for s in steps), frozenset(),
                        "Confirm all requested outcomes or explain where execution stopped.")
    aa.validate_plan(plan, mode)
    return plan


def result(ok, detail, source, **extra):
    return dict(ok=ok, verified=ok, source=source, detail=detail, **extra)


class GoalRunner(aa.AgentRunner):
    """Use actual state to satisfy a goal, repair a missing prerequisite or stop."""

    def _propose_recovery(self, step, res, ctx):
        if res.get("repairable") and step.payload.get("value") == "repair":
            repair = replace(step, id="repair_" + step.id, kind="project_repair",
                             label="Review the exact fix, retest and roll back on failure")
            # Re-evaluate the original goal from verified evidence, never execute it twice.
            return [repair, step], "The build failed. Try the supported repair and verify it."
        if step.kind in {"ensure_app", "focus_app"} and res.get("missing") and self.mode != aa.AgentMode.OBSERVE:
            launch = aa.TypedStep("launch_" + step.id, "open_app", step.target_app,
                                  "Open " + step.target_app, risk="mutate")
            return [launch, step], "Window confirmed closed. Launch once and verify."
        return None

    def _default_execute(self, step, ctx):
        if self.cancel.is_set() or aa.get_mode() != self.mode:
            return result(False, "Stopped or execution mode changed.", "policy")
        data = ctx["artifacts"]
        response = self.action(step, ctx)
        if response.get("verified") and not self.cancel.is_set():
            if self.targets and step.kind == "phase3_step":
                action = step.payload["step"]
                self.targets.observed(action.tool, action.args, action.label, response["detail"])
            if self.targets and step.kind == "youtube_search":
                self.targets.record("youtube", True)
            if step.kind not in {"open_app", "write_document"}:
                data["report"] = (data.get("report", "") + "\n" + response["detail"]).strip()
            if self.targets and step.kind in {"ensure_app", "focus_app"}:
                self.targets.record(step.target_app)
        return response

    def action(self, step, ctx):
        kind, app = step.kind, step.target_app
        data = ctx["artifacts"]
        if kind in {"ensure_app", "focus_app", "check_app"}:
            check = ("check", app)
            msg = windows.execute(check, self.cancel)
            missing = msg == f"I don't see an open {windows.display_name(app)} window."
            if not windows.verified(check, msg):
                return result(missing and kind == "check_app", msg, "win32", missing=missing)
            if kind == "focus_app":
                return super()._default_execute(step, ctx)
            return result(True, msg, "win32")
        if kind == "window_read":
            hwnd, title, proc = vision.select_window(app)
            pid = vision._pid_for_hwnd(hwnd)
            if not pid:
                return result(False, "Window identity unavailable.", "uia")
            bound = replace(step, kind="observe_window", payload=dict(hwnd=hwnd, title=title, process=proc))
            obs = super()._default_execute(bound, ctx)
            if pid != vision._pid_for_hwnd(hwnd) or (hwnd, title, proc) not in vision.enumerate_windows():
                return result(False, "Window changed while reading.", "uia")
            return obs
        if kind == "youtube_search":
            box = self._get_box()
            if not box:
                return result(False, "Chrome integration unavailable.", "chrome_dom")
            playback = browser.search_and_play_first_video(step.payload["value"], box, self.cancel)
            return result(bool(playback.get("ok") and playback.get("paused") is False),
                          playback.get("message") or playback.get("error") or "Playback unverified.", "chrome_dom")
        if kind == "observe_page":
            bridge = self._get_bridge()
            tabs = [t for t in bridge.call("tabs") or [] if t.get("active")]
            if len(tabs) != 1:
                return result(False, "Select one active Chrome tab.", "chrome_dom")
            binding = browser.bind_tab(tabs[0])
            page = browser.read_page(bridge, binding)
            current = browser.revalidate_binding(bridge, binding, allow_same_host_path_change=False)
            if not current.get("active"):
                return result(False, "Active tab changed.", "chrome_dom")
            ctx["tabs"]["default"] = binding
            summary = aa.safe_summarize(page["selection"] or page["text"])
            mem = getattr(self.targets, "memory", None)
            if summary and mem is not None and not self.cancel.is_set():
                mem.record_browser_page(
                    tab_id=binding.tab_id,
                    origin=binding.origin,
                    url=binding.url,
                    title=binding.title,
                    summary=summary,
                )
            return result(bool(summary), summary or "No usable text.", "chrome_dom")
        if kind in {"project_read", "project_test", "project_repair"}:
            project = dev.resolve_project(box=self._get_box())
            if ctx.setdefault("root", project.root) != project.root:
                return result(False, "Selected project changed.", "project")
            value = step.payload["value"]
            if kind == "project_repair":
                previous = ctx.pop("failed_build")
                ok, message = dev.verified_repair(project, previous, self.approve, self.cancel, self.progress,
                    timeout=min(60, max(1, self.deadline - time.monotonic())))
                if ok:
                    data["test_outcome"] = "pass"
                    ctx["verified_repair"] = True
                return result(ok, message, "build")
            if kind == "project_test":
                if value == "repair" and ctx.pop("verified_repair", False):
                    return result(True, "Full test suite passed after repair.", "build")
                if ((value in {"maven", "gradle"} and value != project.build_system)
                        or (value == "spring boot" and not project.is_spring_boot)):
                    return result(False, "Project type mismatch.", "build")
                build = dev.run_build(project, "test", self.approve, self.cancel,
                                      timeout=max(1, min(100, self.deadline - time.monotonic())))
                if build.exit_code < 0 or self.cancel.is_set():
                    return result(False, "Test result unavailable.", "build")
                mem = getattr(self.targets, "memory", None)
                if mem is not None and getattr(project, "root", None):
                    try:
                        mem.record_build_result(project_info=project, build_result=build)
                    except Exception:
                        pass
                data["test_outcome"] = "pass" if build.ok else "fail"
                detail = "Tests passed." if build.ok else "Build/test failure: " + build.diagnostics.root_cause_explanation
                if not build.ok and value == "repair" and len(build.diagnostics.compiler_errors) == 1:
                    ctx["failed_build"] = build
                    return result(False, detail, "build", repairable=True)
                if build.ok and value == "repair":
                    detail += " No failure reproduced. No edits made."
                return result(build.ok or (value != "repair" and step.id == self.guard_id), detail, "build")
            if value == "project":
                detail = f"{project.name} uses {project.build_system}."
            elif value == "diff":
                detail = git.diff_summary(project.root) or "No unstaged changes."
            else:
                state = git.inspect_repo(project.root)
                detail = {"branch": state.branch, "log": "\n".join(state.recent_commits),
                          "status": f"{state.branch}: {len(state.modified)} modified, {len(state.staged)} staged, {len(state.untracked)} untracked."}[value]
            return result(bool(detail), dev.redact_sensitive(detail)[:1600], "project")
        if kind == "write_document":
            if not data.get("report"):
                return result(False, "Nothing verified to save.", "local")
            data["report"] = dev.redact_sensitive(data["report"])
            binding = ctx["tabs"].get("default")
            if binding:
                current = browser.revalidate_binding(self._get_bridge(), binding, allow_same_host_path_change=False)
                if not current.get("active"):
                    return result(False, "Tab changed before saving.", "chrome_dom")
            if self.cancel.is_set():
                return result(False, "Stopped before saving.", "local")
        return super()._default_execute(step, ctx)

    def _can_continue(self, remaining):
        return any(s.id in self.independent for s in remaining)

    def _branch(self, step, ctx):
        gate = step.payload.get("condition")
        if not gate:
            return "run"
        outcome = ctx["artifacts"].get("test_outcome")
        if outcome not in {"pass", "fail"}:
            return "unknown"
        return "run" if gate == outcome else "inactive"

    def _validate_run(self, plan):
        warnings = super()._validate_run(plan)
        try:
            clauses, intents = _parse(plan.goal)
        except Unsupported as exc:
            raise aa.PlanValidationError(str(exc)) from exc
        self.independent = set()
        for step, clause, (kind, value, gate) in zip(plan.steps, clauses, intents):
            actual = step.payload.get("value")
            if kind == "infer":
                if value == "project":
                    allowed = step.kind == "project_read" and actual in _READS
                else:
                    allowed = step.kind == "observe_page" and actual == "chrome"
            else:
                allowed = (kind, value) == (step.kind, actual)
            if not allowed or step.payload.get("condition") != gate:
                raise aa.PlanValidationError("Goal arguments or branch changed.")
            if step.kind == "write_document" and (
                    step.payload.get("source_artifact") != "report"
                    or step.payload.get("open_in_notepad") != ("notepad" in clause)
                    or not re.fullmatch(r"goal_[0-9a-f]{32}\.txt", Path(step.payload.get("path") or "").name)):
                raise aa.PlanValidationError("Invalid note destination or source.")
            if clause.startswith("independently "):
                self.independent.add(step.id)
        if goal_graph.link(plan.steps, clauses) != tuple(plan.steps):
            raise aa.PlanValidationError("Dependencies or expected outcomes changed.")
        self.guard_id = None
        for step in plan.steps:
            gate = step.payload.get("condition")
            if gate:
                self.guard_id = step.preconditions[0]
            if step.kind == "phase3_step":
                try:
                    expected = agent_tasks.compile_step(step.payload["value"], tool_bridge.registry())
                except ValueError as exc:
                    raise aa.PlanValidationError("Invalid control.") from exc
                if expected != step.payload.get("step"):
                    raise aa.PlanValidationError("Control arguments changed.")

        return warnings

    def run(self, plan, **kwargs):
        self.deadline = time.monotonic() + self.budget.max_seconds
        report = super().run(plan, **kwargs)
        if report.status == aa.RunStatus.FINISH:
            completed = {item.step_id for item in report.completed + report.not_needed}
            if any(step.id not in completed for step in plan.steps):
                report.status = aa.RunStatus.PARTIAL
                report.stop_reason = "Not all requested outcomes were verified."
        return report


def execute(text, cancel, pause, progress, approve, notify, targets, *, memory=None, task_id=None, structured=False):
    from reasoning_agent import Outcome
    from memory.schemas import TaskStatus
    mode = aa.get_mode()
    mem = memory or getattr(targets, "memory", None)
    try:
        progress("Planning goal...")
        plan = compile_plan(text, cancel, mode=mode, memory=mem)
        import run_scope
        scope = run_scope.current()
        if scope and len(plan.steps) > scope.budget.max_steps:
            raise Unsupported("Goal exceeds the action budget.")
        runner = GoalRunner(mode=mode, cancel=cancel, pause=pause, progress=progress,
                            approve=approve, notify=notify, targets=targets)
        report = runner.run(plan)
        status_map = {
            aa.RunStatus.FINISH: TaskStatus.COMPLETED,
            aa.RunStatus.PARTIAL: TaskStatus.PARTIAL,
            aa.RunStatus.STOPPED: TaskStatus.CANCELLED,
            aa.RunStatus.DENIED: TaskStatus.CANCELLED,
            aa.RunStatus.FAIL: TaskStatus.FAILED,
        }
        if mem is not None and not cancel.is_set():
            if report.artifacts.get("document_path"):
                mem.record_file(report.artifacts["document_path"], task_id=task_id)
            if task_id:
                from memory.schemas import TaskStatus
                for item in report.completed:
                    mem.record_action(
                        task_id, step_id=item.step_id, label=item.label, kind=item.kind,
                        status="completed", verified=item.verified, detail=item.detail, source=item.source,
                    )
                for item in report.failed:
                    mem.record_action(
                        task_id, step_id=item.step_id, label=item.label, kind=item.kind,
                        status="failed", verified=False, detail=item.detail, source=item.source,
                    )
                for item in report.unverified:
                    mem.record_action(
                        task_id, step_id=item.step_id, label=item.label, kind=item.kind,
                        status="unverified", verified=False, detail=item.detail, source=item.source,
                    )
                mem.update_task(
                    task_id,
                    status=status_map.get(report.status, TaskStatus.FAILED),
                    final_outcome=report.stop_reason or report.format_summary(),
                    verified=(report.status == aa.RunStatus.FINISH),
                )
        summary = report.format_summary()
        if report.artifacts.get("document_path"):
            summary += "\nSaved file: " + report.artifacts["document_path"]
        return Outcome(summary, status_map.get(report.status, TaskStatus.FAILED)) if structured else summary
    except (Unsupported, aa.PlanValidationError, InterruptedError, TimeoutError) as exc:
        msg = str(exc) or "Planning stopped."
        if mem is not None and task_id:
            from memory.schemas import TaskStatus
            mem.update_task(
                task_id,
                status=TaskStatus.CANCELLED if isinstance(exc, InterruptedError) else TaskStatus.FAILED,
                final_outcome=msg,
                verified=False,
                local_only=True,
            )
        status = TaskStatus.CANCELLED if isinstance(exc, InterruptedError) else TaskStatus.FAILED
        return Outcome(msg, status) if structured else msg
