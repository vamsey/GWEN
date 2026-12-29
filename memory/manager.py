"""Centralized MemoryManager: single source of truth for GWEN's unified memory foundation."""
from __future__ import annotations

from pathlib import Path
import threading
import time
from typing import Any, Callable

from approval import RequiredReview
from memory.context_builder import ContextBuilder
from memory.context_engineer import ContextEngineer, EngineeredContext, LLMTaskKind
from memory.conversation import ConversationMemory
from memory.episodic import EpisodicMemory
from memory.privacy import contains_secret, sanitize_for_storage
from memory.project import ProjectMemory, build_diagnostics_from_summary
from memory.resolver import ReferenceResolver
from memory.schemas import (
    ContextBundle,
    DiagnosticItem,
    EpisodeRecord,
    ProjectMemoryRecord,
    ReferenceResolution,
    SemanticRecord,
    StepRecord,
    TaskStatus,
    TurnRecord,
    WorkingTask,
)
from memory.semantic import SemanticMemory
from memory.storage import MemoryStorage
from memory.working import WorkingMemory


class MemoryManager:
    """Unified memory manager shared by all GWEN execution routes and future Phase 4.9 agent."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        facts_path: Path | None = None,
        session_id: str | None = None,
        persist_session: bool = False,
        max_episodes: int = 500,
    ):
        self._lock = threading.RLock()
        self.storage = MemoryStorage(db_path=db_path, max_episodes=max_episodes)
        self.conversation = ConversationMemory(session_id=session_id, persist_session=persist_session)
        self.working = WorkingMemory()
        self.last_language_control = None
        self.language_aliases = {}
        self.workflow_counts = {}
        self.episodic = EpisodicMemory(self.storage)
        self.semantic = SemanticMemory(self.storage, facts_path=facts_path)
        self.project = ProjectMemory(self.storage)
        self.context_builder = ContextBuilder(
            self.conversation,
            self.working,
            self.episodic,
            self.semantic,
            self.project,
        )
        self.context_engineer = ContextEngineer(self)
        self.resolver = ReferenceResolver(self)
        self._last_provider: str = "local"

    @property
    def session_id(self) -> str:
        return self.conversation.session_id

    # ---- Turn lifecycle ----

    def begin_turn(
        self,
        user_text: str,
        *,
        route_kind: str = "",
        provider: str = "local",
        task_id: str = "",
        resolved_text: str = "",
        references: dict[str, Any] | None = None,
        turn_id: str | None = None,
        local_only: bool = False,
    ) -> TurnRecord:
        with self._lock:
            return self.conversation.begin_turn(
                user_text,
                route_kind=route_kind,
                provider=provider,
                task_id=task_id,
                resolved_text=resolved_text,
                references=references,
                turn_id=turn_id,
                local_only=local_only,
            )

    def complete_turn(
        self,
        turn_id: str,
        assistant_text: str,
        *,
        route_kind: str | None = None,
        provider: str | None = None,
        verified_outcomes: list[str] | None = None,
        tool_names: list[str] | None = None,
        task_id: str | None = None,
        status: str = "completed",
        local_only: bool | None = None,
    ) -> TurnRecord | None:
        with self._lock:
            rec = self.conversation.complete_turn(
                turn_id,
                assistant_text,
                route_kind=route_kind,
                provider=provider,
                verified_outcomes=verified_outcomes,
                tool_names=tool_names,
                task_id=task_id,
                status=status,
                local_only=local_only,
            )
            if rec is not None and self.conversation.persist_session:
                self.storage.save_session_snapshot(self.session_id, self.conversation.snapshot())
            return rec

    def cancel_turn(self, turn_id: str | None = None, reason: str = "Stopped.") -> bool:
        with self._lock:
            cancelled = self.conversation.cancel_turn(turn_id, reason=reason)
            task = self.working.get_task()
            if task is not None and task.status in (TaskStatus.CREATED, TaskStatus.PLANNING, TaskStatus.RUNNING, TaskStatus.PAUSED):
                if not turn_id or task.turn_id == turn_id:
                    self.working.update_task(
                        task.task_id,
                        status=TaskStatus.CANCELLED,
                        final_outcome=reason,
                        verified=False,
                    )
            return cancelled

    # ---- Working task lifecycle ----

    def start_task(
        self,
        original_request: str,
        *,
        turn_id: str = "",
        objective: str = "",
        route_kind: str = "",
        constraints: list[str] | None = None,
        project_id: str = "",
        task_id: str | None = None,
        local_only: bool = False,
    ) -> WorkingTask:
        with self._lock:
            refs = []
            last = self.conversation.last_completed_turn()
            if last is not None:
                refs.append(last.turn_id)
            return self.working.start_task(
                session_id=self.session_id,
                turn_id=turn_id,
                original_request=original_request,
                objective=objective or original_request,
                route_kind=route_kind,
                constraints=constraints,
                conversation_refs=refs,
                project_id=project_id or self.project.active_project_id,
                task_id=task_id,
                local_only=local_only,
            )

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
            return self.working.update_task(
                task_id,
                status=status,
                objective=objective,
                plan_steps=plan_steps,
                final_outcome=final_outcome,
                verified=verified,
                project_id=project_id,
                outstanding_question=outstanding_question,
                local_only=local_only,
            )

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
        with self._lock:
            return self.working.record_action(
                task_id,
                step_id=step_id,
                label=label,
                kind=kind,
                target=target,
                status=status,
                verified=verified,
                detail=detail,
                source=source,
                local_only=local_only,
            )

    def record_observation(
        self,
        *,
        source: str,
        summary: str,
        target: str = "",
        untrusted: bool = False,
        verified: bool = False,
        metadata: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            return self.working.record_observation(
                task_id,
                source=source,
                summary=summary,
                target=target,
                untrusted=untrusted,
                verified=verified,
                metadata=metadata,
            )

    def record_failure(
        self,
        *,
        summary: str,
        reason: str,
        category: str = "general",
        actions_attempted: list[str] | None = None,
        project_id: str = "",
        task_id: str | None = None,
        persist_episode: bool = True,
    ) -> EpisodeRecord | None:
        with self._lock:
            if task_id:
                self.working.update_task(
                    task_id,
                    status=TaskStatus.FAILED,
                    final_outcome=reason,
                    verified=False,
                )
            if persist_episode:
                return self.episodic.record(
                    category=category,
                    summary=summary,
                    actions_attempted=actions_attempted or [],
                    verified_outcome="",
                    success=False,
                    failure_reason=reason,
                    confidence="verified",
                    source="failure_record",
                    project_id=project_id or self.project.active_project_id,
                )
            return None

    def record_verified_result(
        self,
        *,
        summary: str,
        outcome: str,
        category: str = "general",
        actions_attempted: list[str] | None = None,
        reusable_workflow: list[str] | None = None,
        project_id: str = "",
        task_id: str | None = None,
        persist_episode: bool = True,
    ) -> EpisodeRecord | None:
        with self._lock:
            if task_id:
                self.working.update_task(
                    task_id,
                    status=TaskStatus.COMPLETED,
                    final_outcome=outcome,
                    verified=True,
                )
            if persist_episode:
                return self.episodic.record(
                    category=category,
                    summary=summary,
                    actions_attempted=actions_attempted or [],
                    verified_outcome=outcome,
                    success=True,
                    failure_reason="",
                    confidence="verified",
                    source="verified_result",
                    project_id=project_id or self.project.active_project_id,
                    reusable_workflow=reusable_workflow or [],
                )
            return None

    def record_build_result(
        self,
        *,
        project_info: Any,
        build_result: Any,
        task_id: str | None = None,
    ) -> tuple[ProjectMemoryRecord, list[DiagnosticItem]]:
        """Persist verified build/test diagnostics into both project memory and working memory."""
        with self._lock:
            diags = build_diagnostics_from_summary(build_result.diagnostics)
            rec = self.project.record_build_result(
                root=project_info.root,
                name=project_info.name,
                build_system=project_info.build_system,
                is_spring_boot=bool(getattr(project_info, "is_spring_boot", False)),
                profile=build_result.profile,
                ok=bool(build_result.ok),
                diagnostics=diags,
                root_cause=getattr(build_result.diagnostics, "root_cause_explanation", ""),
            )
            build_meta = {
                "project_id": rec.project_id,
                "project_name": rec.name,
                "build_system": rec.build_system,
                "profile": build_result.profile,
                "ok": bool(build_result.ok),
                "exit_code": int(build_result.exit_code),
                "duration_s": float(build_result.duration_s),
                "timestamp": time.time(),
            }
            self.working.record_diagnostics(diags, task_id=task_id, build_info=build_meta)
            self.working.last_project_id = rec.project_id
            if task_id:
                self.working.update_task(
                    task_id,
                    status=TaskStatus.COMPLETED if build_result.ok else TaskStatus.FAILED,
                    final_outcome=(
                        f"{rec.build_system.title()} {build_result.profile} passed."
                        if build_result.ok
                        else getattr(build_result.diagnostics, "root_cause_explanation", "Build failed.")
                    ),
                    verified=True,
                    project_id=rec.project_id,
                )
            self.episodic.record(
                category="build",
                summary=f"{rec.name} {rec.build_system} {build_result.profile} ({'passed' if build_result.ok else 'failed'})",
                context={"build_system": rec.build_system, "issues": len(diags)},
                actions_attempted=[f"run {rec.build_system} {build_result.profile}"],
                verified_outcome="Tests passed" if build_result.ok else f"{len(diags)} failure(s)",
                success=bool(build_result.ok),
                failure_reason="" if build_result.ok else getattr(build_result.diagnostics, "root_cause_explanation", ""),
                confidence="verified",
                source="dev_assistant",
                project_id=rec.project_id,
            )
            return rec, diags

    def record_browser_page(
        self,
        *,
        tab_id: int | None,
        origin: str,
        url: str,
        title: str,
        summary: str,
        task_id: str | None = None,
    ):
        with self._lock:
            return self.working.record_browser_page(
                tab_id=tab_id,
                origin=origin,
                url=url,
                title=title,
                summary=summary,
                task_id=task_id,
            )

    def record_file(self, path: str, *, task_id: str | None = None) -> None:
        with self._lock:
            self.working.record_file(path, task_id=task_id)

    def record_app(self, app: str, *, media: bool = False, task_id: str | None = None) -> None:
        with self._lock:
            self.working.record_app(app, media=media, task_id=task_id)

    # ---- Context retrieval & reference resolution ----

    def retrieve_context(
        self,
        query: str,
        *,
        provider: str = "local",
        include_semantic: bool = True,
        include_episodic: bool = True,
        allow_cross_provider: bool = False,
        max_tokens: int | None = None,
    ) -> ContextBundle:
        with self._lock:
            return self.context_builder.build(
                query,
                provider=provider,
                include_semantic=include_semantic,
                include_episodic=include_episodic,
                allow_cross_provider=allow_cross_provider,
                max_tokens=max_tokens,
            )

    def engineer_context(
        self,
        user_request: str,
        *,
        task_kind: LLMTaskKind = LLMTaskKind.CONVERSATION,
        provider: str = "local",
        available_tools: list[str] | None = None,
        constraints: list[str] | None = None,
        original_objective: str = "",
        allow_cross_provider: bool = False,
        max_tokens: int | None = None,
    ) -> EngineeredContext:
        """Build structured, privacy-filtered, task-aware context for any LLM request."""
        with self._lock:
            return self.context_engineer.build(
                user_request,
                task_kind=task_kind,
                provider=provider,
                available_tools=available_tools,
                constraints=constraints,
                original_objective=original_objective,
                allow_cross_provider=allow_cross_provider,
                max_tokens=max_tokens,
            )

    def resolve_reference(self, text: str) -> ReferenceResolution:
        with self._lock:
            return self.resolver.resolve(text)

    def summarize_session(self) -> str:
        with self._lock:
            turns = self.conversation.all_turns()
            if not turns:
                return "No completed exchanges in this session."
            summary = self.conversation.rolling_summary()
            active = self.working.summarize_active()
            parts = [f"Session {self.session_id} ({len(turns)} turns)"]
            if summary:
                parts.append(summary)
            if active:
                parts.append(active)
            return "\n".join(parts)

    def resume_task_context(self, task_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            task = self.working.get_task(task_id)
            if task is None:
                return None
            proj = self.project.get(task.project_id) if task.project_id else None
            return {
                "task": task.to_dict(),
                "project": proj.to_dict() if proj else None,
                "browser_page": self.working.last_browser_page.to_dict() if self.working.last_browser_page else None,
                "last_file": self.working.last_file,
            }

    # ---- Semantic / Personal Memory ----

    def remember(
        self,
        text: str,
        *,
        kind: str = "fact",
        key: str = "",
        value: str = "",
        scope: str = "global",
        permanent: bool = True,
        source: str = "user_explicit",
    ) -> SemanticRecord:
        with self._lock:
            return self.semantic.remember(
                text,
                kind=kind,
                key=key,
                value=value,
                scope=scope,
                permanent=permanent,
                source=source,
            )

    def forget(
        self,
        query: str,
        *,
        scope: str | None = None,
        approve: Callable[[Any], bool] | None = None,
    ) -> tuple[bool, list[SemanticRecord]]:
        with self._lock:
            # Preview matches first without deleting
            q = (query or "").strip().lower()
            candidates = [
                r for r in self.semantic.list_all(include_legacy=False, scope=scope)
                if q and (q in f"{r.kind} {r.key} {r.value} {r.text}".lower())
            ]
            if not candidates:
                return False, []
            if approve is not None:
                lines = [f"Forget memory: {r.text}" for r in candidates[:8]]
                if not approve(RequiredReview("forget memory", lines)):
                    return False, []
            removed = self.semantic.forget(query, scope=scope)
            return True, removed

    def inspect_memories(self, *, include_legacy: bool = True) -> list[SemanticRecord]:
        with self._lock:
            return self.semantic.list_all(include_legacy=include_legacy)

    # ---- Session, provider switch, and persistent clear ----

    def clear_session(self) -> str:
        """Reset conversational and working session state while preserving permanent memories."""
        with self._lock:
            new_sid = self.conversation.reset()
            self.working.clear()
            self.language_aliases.clear()
            self.workflow_counts.clear()
            self.last_language_control = None
            self.semantic.clear_session_overrides()
            self.project.clear_active_project()
            return new_sid

    def on_provider_change(self, new_provider: str, *, reset_session: bool = False) -> None:
        """Handle model/provider switching without leaking prior provider's private chat context."""
        with self._lock:
            target = (new_provider or "local").strip().lower()
            if reset_session:
                self.clear_session()
            self._last_provider = target

    def clear_persistent_memory(self, *, approve: Callable[[Any], bool]) -> bool:
        """Erase all persistent memory tables only after explicit RequiredReview approval."""
        review = RequiredReview(
            "clear persistent memory",
            ["Permanently erase all stored episodes, semantic preferences, and project memories in memory.db."],
        )
        if not approve(review):
            return False
        with self._lock:
            self.storage.clear_all_persistent()
            self.episodic.invalidate()
            self.semantic.invalidate()
            self.project.clear_active_project()
            return True

    def stats(self) -> dict[str, Any]:
        with self._lock:
            st = self.storage.stats()
            st.update({
                "session_id": self.session_id,
                "session_turns": len(self.conversation.all_turns()),
                "session_tasks": len(self.working.recent_tasks(limit=100)),
                "active_project_id": self.project.active_project_id,
            })
            return st

    def close(self) -> None:
        with self._lock:
            self.episodic.close()
            self.semantic.close()
            self.storage.close()


_DEFAULT_LOCK = threading.Lock()
_DEFAULT_MANAGER: MemoryManager | None = None


def get_memory_manager() -> MemoryManager:
    global _DEFAULT_MANAGER
    with _DEFAULT_LOCK:
        if _DEFAULT_MANAGER is None:
            _DEFAULT_MANAGER = MemoryManager()
        return _DEFAULT_MANAGER
