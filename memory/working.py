"""Structured working memory for ongoing and recent tasks within a session."""
from __future__ import annotations

import threading
import time
from typing import Any

from memory.privacy import sanitize_for_storage, sanitize_untrusted
from memory.schemas import (
    BrowserTargetRecord,
    DiagnosticItem,
    StepRecord,
    TaskStatus,
    WorkingTask,
    new_id,
)

MAX_SESSION_TASKS = 50


class WorkingMemory:
    """Tracks live task plans, verified actions, observations, diagnostics, and targets."""

    def __init__(self, *, max_tasks: int = MAX_SESSION_TASKS):
        self._lock = threading.RLock()
        self._max_tasks = max(5, int(max_tasks))
        self._tasks: list[WorkingTask] = []
        self._by_id: dict[str, WorkingTask] = {}
        self._active_task_id: str | None = None
        # Session-level verified resource pointers (cleared on New Chat)
        self.last_app: tuple[str, float] | None = None
        self.last_media: tuple[str, float] | None = None
        self.last_browser_page: BrowserTargetRecord | None = None
        self.last_file: str = ""
        self.last_project_id: str = ""
        self.last_diagnostics: list[DiagnosticItem] = []
        self.last_build_command: dict[str, Any] | None = None

    def clear(self) -> None:
        with self._lock:
            self._tasks.clear()
            self._by_id.clear()
            self._active_task_id = None
            self.last_app = None
            self.last_media = None
            self.last_browser_page = None
            self.last_file = ""
            self.last_project_id = ""
            self.last_diagnostics = []
            self.last_build_command = None

    def start_task(
        self,
        *,
        session_id: str,
        turn_id: str,
        original_request: str,
        objective: str = "",
        route_kind: str = "",
        constraints: list[str] | None = None,
        conversation_refs: list[str] | None = None,
        project_id: str = "",
        task_id: str | None = None,
        local_only: bool = False,
    ) -> WorkingTask:
        with self._lock:
            tid = task_id or new_id("task")
            if tid in self._by_id:
                return self._by_id[tid]
            task = WorkingTask(
                task_id=tid,
                session_id=session_id,
                turn_id=turn_id,
                original_request=sanitize_for_storage(original_request, max_chars=800),
                objective=sanitize_for_storage(objective or original_request, max_chars=400),
                route_kind=route_kind,
                constraints=[sanitize_for_storage(c, max_chars=200) for c in (constraints or [])],
                conversation_refs=list(conversation_refs or []),
                status=TaskStatus.CREATED,
                local_only=bool(local_only),
                project_id=project_id,
            )
            self._tasks.append(task)
            self._by_id[tid] = task
            self._active_task_id = tid
            if project_id:
                self.last_project_id = project_id
            while len(self._tasks) > self._max_tasks:
                evicted = self._tasks.pop(0)
                self._by_id.pop(evicted.task_id, None)
            return task

    def get_task(self, task_id: str | None = None) -> WorkingTask | None:
        with self._lock:
            if task_id:
                return self._by_id.get(task_id)
            if self._active_task_id and self._active_task_id in self._by_id:
                return self._by_id[self._active_task_id]
            return self._tasks[-1] if self._tasks else None

    def recent_tasks(self, limit: int = 10) -> list[WorkingTask]:
        with self._lock:
            return list(self._tasks[-max(1, int(limit)):])

    def update_task(
        self,
        task_id: str,
        *,
        status: TaskStatus | None = None,
        objective: str | None = None,
        plan_steps: list[StepRecord] | None = None,
        final_outcome: str | None = None,
        verified: bool | None = None,
        project_id: str | None = None,
        outstanding_question: str | None = None,
        local_only: bool | None = None,
    ) -> WorkingTask | None:
        with self._lock:
            task = self._by_id.get(task_id)
            if task is None:
                return None
            if status is not None:
                task.status = status
            if objective is not None:
                task.objective = sanitize_for_storage(objective, max_chars=400)
            if plan_steps is not None:
                task.plan_steps = list(plan_steps)
                task.pending_steps = [s for s in plan_steps if s.status == "pending"]
            if final_outcome is not None:
                task.final_outcome = sanitize_for_storage(final_outcome, max_chars=1200)
            if verified is not None:
                task.verified = bool(verified)
            if local_only is True:
                task.local_only = True
            if project_id:
                task.project_id = project_id
                self.last_project_id = project_id
            if outstanding_question:
                q = sanitize_for_storage(outstanding_question, max_chars=240)
                if q and q not in task.outstanding_questions:
                    task.outstanding_questions.append(q)
            task.updated_at = time.time()
            return task

    def record_action(
        self,
        task_id: str,
        *,
        step_id: str,
        label: str,
        kind: str = "",
        target: str = "",
        status: str = "completed",
        verified: bool = False,
        detail: str = "",
        source: str = "",
        local_only: bool = False,
    ) -> StepRecord | None:
        """Record a step outcome; never marks verified=True unless explicitly supplied."""
        with self._lock:
            task = self._by_id.get(task_id)
            if task is None:
                return None
            is_local = bool(local_only or task.local_only)
            if is_local:
                task.local_only = True
            step = StepRecord(
                step_id=step_id,
                label=sanitize_for_storage(label, max_chars=240),
                kind=kind,
                target=sanitize_for_storage(target, max_chars=120),
                status=status,
                verified=bool(verified),
                local_only=is_local,
                detail=sanitize_for_storage(detail, max_chars=600),
                source=source,
            )
            # Remove from pending if present
            task.pending_steps = [s for s in task.pending_steps if s.step_id != step_id]
            if status == "completed" and verified:
                if not any(s.step_id == step_id for s in task.completed_steps):
                    task.completed_steps.append(step)
            elif status in ("failed", "unverified"):
                task.failed_steps.append(step)
                if step.detail:
                    task.errors.append(step.detail)
            task.tool_results.append({
                "step_id": step.step_id,
                "label": step.label,
                "kind": step.kind,
                "target": step.target,
                "status": step.status,
                "verified": step.verified,
                "local_only": is_local,
                "detail": step.detail,
                "source": step.source,
                "timestamp": step.timestamp,
            })
            if len(task.tool_results) > 40:
                task.tool_results = task.tool_results[-40:]
            task.updated_at = time.time()
            return step

    def record_observation(
        self,
        task_id: str | None,
        *,
        source: str,
        summary: str,
        target: str = "",
        untrusted: bool = False,
        verified: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            clean = sanitize_untrusted(summary, max_chars=800) if untrusted else sanitize_for_storage(summary, max_chars=800)
            entry = {
                "source": source,
                "target": sanitize_for_storage(target, max_chars=160),
                "summary": clean,
                "untrusted": bool(untrusted),
                "verified": bool(verified),
                "metadata": dict(metadata or {}),
                "timestamp": time.time(),
            }
            task = self.get_task(task_id)
            if task is not None:
                task.observations.append(entry)
                if len(task.observations) > 25:
                    task.observations = task.observations[-25:]
                task.updated_at = time.time()
            return entry

    def record_browser_page(
        self,
        *,
        tab_id: int | None,
        origin: str,
        url: str,
        title: str,
        summary: str,
        task_id: str | None = None,
    ) -> BrowserTargetRecord:
        with self._lock:
            rec = BrowserTargetRecord(
                tab_id=tab_id,
                origin=sanitize_for_storage(origin, max_chars=160),
                url=sanitize_for_storage(url, max_chars=400),
                title=sanitize_for_storage(title, max_chars=200),
                summary=sanitize_untrusted(summary, max_chars=1000),
                untrusted=True,
                observed_at=time.time(),
                stale=False,
            )
            self.last_browser_page = rec
            task = self.get_task(task_id)
            if task is not None:
                task.local_only = True
                task.browser_targets.append(rec)
                task.discovered_resources["browser_page"] = rec.to_dict()
                task.updated_at = time.time()
            return rec

    def mark_browser_stale(self) -> None:
        with self._lock:
            if self.last_browser_page is not None:
                self.last_browser_page.stale = True

    def record_file(self, path: str, *, task_id: str | None = None) -> None:
        with self._lock:
            clean = sanitize_for_storage(str(path), max_chars=360)
            if not clean:
                return
            self.last_file = clean
            task = self.get_task(task_id)
            if task is not None:
                if clean not in task.files:
                    task.files.append(clean)
                task.discovered_resources["last_file"] = clean
                task.updated_at = time.time()

    def record_app(self, app: str, *, media: bool = False, task_id: str | None = None) -> None:
        with self._lock:
            if not app:
                return
            now = time.monotonic()
            self.last_app = (app, now)
            if media:
                self.last_media = (app, now)
            task = self.get_task(task_id)
            if task is not None:
                if app not in task.apps:
                    task.apps.append(app)
                task.updated_at = time.time()

    def record_diagnostics(
        self,
        diagnostics: list[DiagnosticItem],
        *,
        task_id: str | None = None,
        build_info: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self.last_diagnostics = list(diagnostics)
            if build_info is not None:
                self.last_build_command = dict(build_info)
            task = self.get_task(task_id)
            if task is not None:
                task.diagnostics = list(diagnostics)
                task.errors = [d.summary for d in diagnostics]
                if build_info is not None:
                    task.discovered_resources["build"] = dict(build_info)
                task.updated_at = time.time()

    def record_recovery(self, task_id: str, reason: str, proposed_steps: list[str], *, approved: bool) -> None:
        with self._lock:
            task = self._by_id.get(task_id)
            if task is None:
                return
            task.recovery_attempts.append({
                "reason": sanitize_for_storage(reason, max_chars=240),
                "proposed_steps": [sanitize_for_storage(s, max_chars=160) for s in proposed_steps[:8]],
                "approved": bool(approved),
                "timestamp": time.time(),
            })
            task.updated_at = time.time()

    def summarize_active(self) -> str:
        with self._lock:
            task = self.get_task()
            if task is None:
                return ""
            parts = [f"Task {task.task_id} [{task.status.value}]: {task.objective}"]
            if task.completed_steps:
                done = ", ".join(s.label for s in task.completed_steps[-4:])
                parts.append(f"Completed: {done}")
            if task.failed_steps:
                failed = ", ".join(f"{s.label} ({s.detail[:80]})" for s in task.failed_steps[-3:])
                parts.append(f"Failed: {failed}")
            if task.pending_steps:
                pend = ", ".join(s.label for s in task.pending_steps[:4])
                parts.append(f"Pending: {pend}")
            if task.diagnostics:
                parts.append(f"Diagnostics ({len(task.diagnostics)}): " + "; ".join(f"#{d.index} {d.summary[:80]}" for d in task.diagnostics[:3]))
            if task.final_outcome:
                parts.append(f"Outcome (verified={task.verified}): {task.final_outcome[:220]}")
            return " | ".join(parts)

    def recent_verified_results(self, limit: int = 5, *, project_id: str = "", include_local_only: bool = True) -> list[str]:
        with self._lock:
            out: list[str] = []
            for task in reversed(self._tasks):
                if project_id and task.project_id and task.project_id != project_id:
                    continue
                if not include_local_only and task.local_only:
                    continue
                for tr in reversed(task.tool_results):
                    if not include_local_only and tr.get("local_only"):
                        continue
                    if tr.get("verified") and tr.get("detail"):
                        line = f"{tr['label']}: {tr['detail'][:180]}"
                        out.append(line)
                        if len(out) >= limit:
                            return list(reversed(out))
            return list(reversed(out))
