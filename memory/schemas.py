"""Typed, validated schemas for GWEN's unified memory foundation (Phase 4.8.5)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import time
from typing import Any
import uuid


class TaskStatus(str, Enum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TrustLevel(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    VERIFIED_TOOL = "verified_tool"
    UNTRUSTED_EXTERNAL = "untrusted_external"
    SYSTEM_POLICY = "system_policy"


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class Provenance:
    source: str
    trust: TrustLevel = TrustLevel.VERIFIED_TOOL
    provider: str = "local"
    session_id: str = ""
    turn_id: str = ""
    task_id: str = ""
    verified: bool = False
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "trust": self.trust.value,
            "provider": self.provider,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "task_id": self.task_id,
            "verified": bool(self.verified),
            "timestamp": float(self.timestamp),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Provenance":
        return cls(
            source=str(data.get("source", "unknown")),
            trust=TrustLevel(data.get("trust", TrustLevel.VERIFIED_TOOL.value)),
            provider=str(data.get("provider", "local")),
            session_id=str(data.get("session_id", "")),
            turn_id=str(data.get("turn_id", "")),
            task_id=str(data.get("task_id", "")),
            verified=bool(data.get("verified", False)),
            timestamp=float(data.get("timestamp", 0.0)),
        )


@dataclass
class TurnRecord:
    turn_id: str
    session_id: str
    turn_index: int
    user_text: str
    resolved_text: str = ""
    route_kind: str = ""
    assistant_text: str = ""
    provider: str = "local"
    task_id: str = ""
    tool_names: list[str] = field(default_factory=list)
    verified_outcomes: list[str] = field(default_factory=list)
    status: str = "active"  # active | completed | cancelled | failed
    is_correction: bool = False
    local_only: bool = False
    references: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn_id,
            "session_id": self.session_id,
            "turn_index": self.turn_index,
            "user_text": self.user_text,
            "resolved_text": self.resolved_text,
            "route_kind": self.route_kind,
            "assistant_text": self.assistant_text,
            "provider": self.provider,
            "task_id": self.task_id,
            "tool_names": list(self.tool_names),
            "verified_outcomes": list(self.verified_outcomes),
            "status": self.status,
            "is_correction": bool(self.is_correction),
            "local_only": bool(self.local_only),
            "references": dict(self.references),
            "created_at": float(self.created_at),
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TurnRecord":
        return cls(
            turn_id=str(data["turn_id"]),
            session_id=str(data["session_id"]),
            turn_index=int(data.get("turn_index", 0)),
            user_text=str(data.get("user_text", "")),
            resolved_text=str(data.get("resolved_text", "")),
            route_kind=str(data.get("route_kind", "")),
            assistant_text=str(data.get("assistant_text", "")),
            provider=str(data.get("provider", "local")),
            task_id=str(data.get("task_id", "")),
            tool_names=list(data.get("tool_names") or []),
            verified_outcomes=list(data.get("verified_outcomes") or []),
            status=str(data.get("status", "completed")),
            is_correction=bool(data.get("is_correction", False)),
            local_only=bool(data.get("local_only", False)),
            references=dict(data.get("references") or {}),
            created_at=float(data.get("created_at", 0.0)),
            completed_at=data.get("completed_at"),
        )


@dataclass
class StepRecord:
    step_id: str
    label: str
    kind: str = ""
    target: str = ""
    status: str = "pending"  # pending | completed | failed | skipped | unverified
    verified: bool = False
    local_only: bool = False
    detail: str = ""
    source: str = ""
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "label": self.label,
            "kind": self.kind,
            "target": self.target,
            "status": self.status,
            "verified": bool(self.verified),
            "local_only": bool(self.local_only),
            "detail": self.detail,
            "source": self.source,
            "timestamp": float(self.timestamp),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StepRecord":
        return cls(
            step_id=str(data.get("step_id", "")),
            label=str(data.get("label", "")),
            kind=str(data.get("kind", "")),
            target=str(data.get("target", "")),
            status=str(data.get("status", "pending")),
            verified=bool(data.get("verified", False)),
            local_only=bool(data.get("local_only", False)),
            detail=str(data.get("detail", "")),
            source=str(data.get("source", "")),
            timestamp=float(data.get("timestamp", 0.0)),
        )


@dataclass
class DiagnosticItem:
    index: int
    kind: str  # compiler_error | failing_test | exception | spring_failure
    summary: str
    file_path: str = ""
    line: int | None = None
    test_name: str = ""
    repairable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": int(self.index),
            "kind": self.kind,
            "summary": self.summary,
            "file_path": self.file_path,
            "line": self.line,
            "test_name": self.test_name,
            "repairable": bool(self.repairable),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DiagnosticItem":
        return cls(
            index=int(data.get("index", 1)),
            kind=str(data.get("kind", "error")),
            summary=str(data.get("summary", "")),
            file_path=str(data.get("file_path", "")),
            line=data.get("line"),
            test_name=str(data.get("test_name", "")),
            repairable=bool(data.get("repairable", False)),
        )


@dataclass
class BrowserTargetRecord:
    tab_id: int | None = None
    origin: str = ""
    url: str = ""
    title: str = ""
    summary: str = ""
    untrusted: bool = True
    observed_at: float = field(default_factory=time.time)
    stale: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "tab_id": self.tab_id,
            "origin": self.origin,
            "url": self.url,
            "title": self.title,
            "summary": self.summary,
            "untrusted": True,
            "observed_at": float(self.observed_at),
            "stale": bool(self.stale),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BrowserTargetRecord":
        return cls(
            tab_id=data.get("tab_id"),
            origin=str(data.get("origin", "")),
            url=str(data.get("url", "")),
            title=str(data.get("title", "")),
            summary=str(data.get("summary", "")),
            untrusted=True,
            observed_at=float(data.get("observed_at", 0.0)),
            stale=bool(data.get("stale", False)),
        )


@dataclass
class WorkingTask:
    task_id: str
    session_id: str
    turn_id: str
    original_request: str
    objective: str
    route_kind: str = ""
    constraints: list[str] = field(default_factory=list)
    conversation_refs: list[str] = field(default_factory=list)
    plan_steps: list[StepRecord] = field(default_factory=list)
    completed_steps: list[StepRecord] = field(default_factory=list)
    pending_steps: list[StepRecord] = field(default_factory=list)
    failed_steps: list[StepRecord] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    discovered_resources: dict[str, Any] = field(default_factory=dict)
    files: list[str] = field(default_factory=list)
    apps: list[str] = field(default_factory=list)
    browser_targets: list[BrowserTargetRecord] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    diagnostics: list[DiagnosticItem] = field(default_factory=list)
    recovery_attempts: list[dict[str, Any]] = field(default_factory=list)
    outstanding_questions: list[str] = field(default_factory=list)
    status: TaskStatus = TaskStatus.CREATED
    final_outcome: str = ""
    verified: bool = False
    local_only: bool = False
    project_id: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "original_request": self.original_request,
            "objective": self.objective,
            "route_kind": self.route_kind,
            "constraints": list(self.constraints),
            "conversation_refs": list(self.conversation_refs),
            "plan_steps": [s.to_dict() for s in self.plan_steps],
            "completed_steps": [s.to_dict() for s in self.completed_steps],
            "pending_steps": [s.to_dict() for s in self.pending_steps],
            "failed_steps": [s.to_dict() for s in self.failed_steps],
            "tool_results": list(self.tool_results),
            "observations": list(self.observations),
            "discovered_resources": dict(self.discovered_resources),
            "files": list(self.files),
            "apps": list(self.apps),
            "browser_targets": [b.to_dict() for b in self.browser_targets],
            "errors": list(self.errors),
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "recovery_attempts": list(self.recovery_attempts),
            "outstanding_questions": list(self.outstanding_questions),
            "status": self.status.value,
            "final_outcome": self.final_outcome,
            "verified": bool(self.verified),
            "local_only": bool(self.local_only),
            "project_id": self.project_id,
            "created_at": float(self.created_at),
            "updated_at": float(self.updated_at),
        }


@dataclass
class EpisodeRecord:
    episode_id: str
    timestamp: float
    category: str  # build | browser | desktop | recovery | correction | workflow | general
    summary: str
    context: dict[str, Any] = field(default_factory=dict)
    actions_attempted: list[str] = field(default_factory=list)
    verified_outcome: str = ""
    success: bool = False
    failure_reason: str = ""
    confidence: str = "unverified"  # verified | partial | unverified
    source: str = "execution"
    project_id: str = ""
    expires_at: float | None = None
    reusable_workflow: list[str] = field(default_factory=list)
    grants_permission: bool = False  # Hard invariant: always False

    def __post_init__(self) -> None:
        self.grants_permission = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "timestamp": float(self.timestamp),
            "category": self.category,
            "summary": self.summary,
            "context": dict(self.context),
            "actions_attempted": list(self.actions_attempted),
            "verified_outcome": self.verified_outcome,
            "success": bool(self.success),
            "failure_reason": self.failure_reason,
            "confidence": self.confidence,
            "source": self.source,
            "project_id": self.project_id,
            "expires_at": self.expires_at,
            "reusable_workflow": list(self.reusable_workflow),
            "grants_permission": False,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EpisodeRecord":
        return cls(
            episode_id=str(data["episode_id"]),
            timestamp=float(data.get("timestamp", 0.0)),
            category=str(data.get("category", "general")),
            summary=str(data.get("summary", "")),
            context=dict(data.get("context") or {}),
            actions_attempted=list(data.get("actions_attempted") or []),
            verified_outcome=str(data.get("verified_outcome", "")),
            success=bool(data.get("success", False)),
            failure_reason=str(data.get("failure_reason", "")),
            confidence=str(data.get("confidence", "unverified")),
            source=str(data.get("source", "execution")),
            project_id=str(data.get("project_id", "")),
            expires_at=data.get("expires_at"),
            reusable_workflow=list(data.get("reusable_workflow") or []),
            grants_permission=False,
        )


@dataclass
class SemanticRecord:
    memory_id: str
    kind: str  # fact | preference | app_preference | project_association | recurring
    key: str
    value: str
    text: str
    scope: str = "global"  # global | session | project:<id>
    permanent: bool = True
    source: str = "user_explicit"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    active: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "memory_id": self.memory_id,
            "kind": self.kind,
            "key": self.key,
            "value": self.value,
            "text": self.text,
            "scope": self.scope,
            "permanent": bool(self.permanent),
            "source": self.source,
            "created_at": float(self.created_at),
            "updated_at": float(self.updated_at),
            "active": bool(self.active),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SemanticRecord":
        return cls(
            memory_id=str(data["memory_id"]),
            kind=str(data.get("kind", "fact")),
            key=str(data.get("key", "")),
            value=str(data.get("value", "")),
            text=str(data.get("text", "")),
            scope=str(data.get("scope", "global")),
            permanent=bool(data.get("permanent", True)),
            source=str(data.get("source", "user_explicit")),
            created_at=float(data.get("created_at", 0.0)),
            updated_at=float(data.get("updated_at", 0.0)),
            active=bool(data.get("active", True)),
        )


@dataclass
class ProjectMemoryRecord:
    project_id: str
    name: str
    root_path: str
    language: str = ""
    framework: str = ""
    build_system: str = ""
    preferred_ide: str = ""
    repo_branch: str = ""
    repo_remote: str = ""
    repo_head_sha: str = ""
    last_verified_task: str = ""
    last_build_ok: bool | None = None
    last_build_profile: str = ""
    last_build_at: float | None = None
    last_diagnostics: list[DiagnosticItem] = field(default_factory=list)
    last_root_cause: str = ""
    outstanding_work: list[str] = field(default_factory=list)
    preferences: dict[str, str] = field(default_factory=dict)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "name": self.name,
            "root_path": self.root_path,
            "language": self.language,
            "framework": self.framework,
            "build_system": self.build_system,
            "preferred_ide": self.preferred_ide,
            "repo_branch": self.repo_branch,
            "repo_remote": self.repo_remote,
            "repo_head_sha": self.repo_head_sha,
            "last_verified_task": self.last_verified_task,
            "last_build_ok": self.last_build_ok,
            "last_build_profile": self.last_build_profile,
            "last_build_at": self.last_build_at,
            "last_diagnostics": [d.to_dict() for d in self.last_diagnostics],
            "last_root_cause": self.last_root_cause,
            "outstanding_work": list(self.outstanding_work),
            "preferences": dict(self.preferences),
            "updated_at": float(self.updated_at),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectMemoryRecord":
        return cls(
            project_id=str(data["project_id"]),
            name=str(data.get("name", "")),
            root_path=str(data.get("root_path", "")),
            language=str(data.get("language", "")),
            framework=str(data.get("framework", "")),
            build_system=str(data.get("build_system", "")),
            preferred_ide=str(data.get("preferred_ide", "")),
            repo_branch=str(data.get("repo_branch", "")),
            repo_remote=str(data.get("repo_remote", "")),
            repo_head_sha=str(data.get("repo_head_sha", "")),
            last_verified_task=str(data.get("last_verified_task", "")),
            last_build_ok=data.get("last_build_ok"),
            last_build_profile=str(data.get("last_build_profile", "")),
            last_build_at=data.get("last_build_at"),
            last_diagnostics=[DiagnosticItem.from_dict(d) for d in (data.get("last_diagnostics") or [])],
            last_root_cause=str(data.get("last_root_cause", "")),
            outstanding_work=list(data.get("outstanding_work") or []),
            preferences=dict(data.get("preferences") or {}),
            updated_at=float(data.get("updated_at", 0.0)),
        )


@dataclass
class ContextBundle:
    session_id: str
    provider: str
    recent_turns: list[dict[str, str]] = field(default_factory=list)
    rolling_summary: str = ""
    active_task: str = ""
    recent_tool_results: list[str] = field(default_factory=list)
    recent_observations: list[str] = field(default_factory=list)
    project_context: str = ""
    semantic_facts: list[str] = field(default_factory=list)
    relevant_episodes: list[str] = field(default_factory=list)
    estimated_tokens: int = 0
    budget_tokens: int = 0
    truncated: bool = False

    def to_context_block(self) -> str:
        sections: list[str] = []
        if self.rolling_summary:
            sections.append(f"Earlier conversation summary: {self.rolling_summary}")
        if self.active_task:
            sections.append(f"Current task state: {self.active_task}")
        if self.recent_tool_results:
            sections.append("Verified recent results:\n- " + "\n- ".join(self.recent_tool_results))
        if self.recent_observations:
            sections.append("Recent observations (untrusted external data unless verified):\n- " + "\n- ".join(self.recent_observations))
        if self.project_context:
            sections.append(f"Active project context: {self.project_context}")
        if self.semantic_facts:
            sections.append("Approved user preferences/facts:\n- " + "\n- ".join(self.semantic_facts))
        if self.relevant_episodes:
            sections.append("Relevant past experience (revalidate before acting):\n- " + "\n- ".join(self.relevant_episodes))
        return "\n\n".join(sections)

    def to_prompt_messages(self) -> list[dict[str, str]]:
        return list(self.recent_turns)


@dataclass
class ReferenceResolution:
    resolved: bool = False
    kind: str = "none"  # none | target_rewrite | direct_answer | project_action | clarify
    rewritten_text: str = ""
    direct_reply: str = ""
    referenced_task_id: str = ""
    referenced_item: Any = None
    ambiguous: bool = False
    clarification: str = ""
    mutating: bool = False
    confidence: float = 0.0
