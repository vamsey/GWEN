"""Phase 4.9.8 DPAPI-encrypted execution checkpoints & explicit revalidated resume.

Guarantees:
  - Encrypted at rest via Windows DPAPI (.runtime/checkpoints.dpapi); zero plaintext on disk.
  - Explicit resume ONLY (never auto-resumes on restart without caller + user approval).
  - Never resets run limits: carried-over attempted_count (max 8), revisions_used (max 2),
    and elapsed_seconds (max_seconds) strictly constrain remaining execution.
  - Interrupted external effects protection: any mutating step that was in-flight during a
    crash, lock, or cancellation is moved to uncertain_write_sigs and NEVER replayed.
  - Revalidates target bindings, adapter versions, permissions/OBSERVE mode, and expiry.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import threading
import time
import uuid
from typing import Any, Callable

import win32crypt

import adapter_registry
import autonomous_agent as aa
import failure_recovery
import execution_policy
from approval import RequiredReview
from tools_gwen import ROOT

CHECKPOINT_SCHEMA_VERSION = 1
DEFAULT_CHECKPOINTS_PATH = ROOT / ".runtime/checkpoints.dpapi"
DEFAULT_MAX_AGE_SECONDS = 3600.0
MAX_CHECKPOINTS = 32


class CheckpointError(ValueError):
    """Raised when a checkpoint cannot be resumed safely."""


@dataclass(frozen=True)
class CheckpointRecord:
    checkpoint_id: str
    task_id: str
    user_text: str
    schema_version: int
    status: str  # "in_progress" | "paused" | "cancelled" | "interrupted" | "completed" | "failed" | "expired"
    pause_reason: str
    created_at: float
    updated_at: float
    completed_steps: tuple[dict[str, Any], ...] = ()
    in_flight_step: dict[str, Any] | None = None
    pending_steps: tuple[dict[str, Any], ...] = ()
    step_status_by_id: dict[str, bool] = field(default_factory=dict)
    completed_write_sigs: tuple[str, ...] = ()
    uncertain_write_sigs: tuple[str, ...] = ()
    attempted_prereqs: tuple[str, ...] = ()
    reports: tuple[str, ...] = ()
    attempted_count: int = 0
    revisions_used: int = 0
    elapsed_seconds: float = 0.0
    max_steps: int = 8
    max_revisions: int = 2
    max_seconds: float = 120.0
    expected_targets: dict[str, str] = field(default_factory=dict)
    adapter_versions: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ResumePackage:
    checkpoint: CheckpointRecord
    remaining_steps: tuple[dict[str, Any], ...]
    completed_write_sigs: frozenset[str]
    uncertain_write_sigs: frozenset[str]
    attempted_prereqs: frozenset[str]
    remaining_step_budget: int
    remaining_revision_budget: int
    remaining_seconds: float
    skipped_interrupted_label: str = ""


def _dpapi_encrypt(raw: bytes) -> bytes:
    return win32crypt.CryptProtectData(raw, "GWEN_CHECKPOINTS", None, None, None, 1)


def _dpapi_decrypt(blob: bytes) -> bytes:
    return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1]


class CheckpointStore:
    """Thread-safe DPAPI-encrypted persistence for execution checkpoints."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else DEFAULT_CHECKPOINTS_PATH
        self._lock = threading.RLock()
        self._records: dict[str, CheckpointRecord] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            self._records.clear()
            if not self.path.exists():
                return
            try:
                raw = _dpapi_decrypt(self.path.read_bytes())
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("checkpoints"), list):
                    raise ValueError("Invalid checkpoints payload.")
                for entry in data["checkpoints"]:
                    rec = self._deserialize(entry)
                    self._records[rec.checkpoint_id] = rec
            except Exception as exc:
                logging.warning("Checkpoint store unreadable/corrupted (%s); starting clean.", type(exc).__name__)
                self._records.clear()

    def _save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Prune oldest completed/expired checkpoints if over cap
            if len(self._records) > MAX_CHECKPOINTS:
                ordered = sorted(self._records.values(), key=lambda r: r.updated_at)
                for old in ordered[: len(self._records) - MAX_CHECKPOINTS]:
                    self._records.pop(old.checkpoint_id, None)
            payload = {
                "schema_version": CHECKPOINT_SCHEMA_VERSION,
                "checkpoints": [self._serialize(r) for r in self._records.values()],
            }
            blob = _dpapi_encrypt(json.dumps(payload, ensure_ascii=True).encode("utf-8"))
            tmp = self.path.with_suffix(".tmp")
            tmp.write_bytes(blob)
            tmp.replace(self.path)

    @staticmethod
    def _serialize(rec: CheckpointRecord) -> dict[str, Any]:
        return {
            "checkpoint_id": rec.checkpoint_id,
            "task_id": rec.task_id,
            "user_text": rec.user_text,
            "schema_version": rec.schema_version,
            "status": rec.status,
            "pause_reason": rec.pause_reason,
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
            "completed_steps": list(rec.completed_steps),
            "in_flight_step": rec.in_flight_step,
            "pending_steps": list(rec.pending_steps),
            "step_status_by_id": dict(rec.step_status_by_id),
            "completed_write_sigs": list(rec.completed_write_sigs),
            "uncertain_write_sigs": list(rec.uncertain_write_sigs),
            "attempted_prereqs": list(rec.attempted_prereqs),
            "reports": list(rec.reports),
            "attempted_count": rec.attempted_count,
            "revisions_used": rec.revisions_used,
            "elapsed_seconds": rec.elapsed_seconds,
            "max_steps": rec.max_steps,
            "max_revisions": rec.max_revisions,
            "max_seconds": rec.max_seconds,
            "expected_targets": dict(rec.expected_targets),
            "adapter_versions": dict(rec.adapter_versions),
        }

    @staticmethod
    def _deserialize(entry: dict[str, Any]) -> CheckpointRecord:
        return CheckpointRecord(
            checkpoint_id=str(entry["checkpoint_id"]),
            task_id=str(entry.get("task_id") or ""),
            user_text=str(entry.get("user_text") or ""),
            schema_version=int(entry.get("schema_version", 0)),
            status=str(entry.get("status") or "interrupted"),
            pause_reason=str(entry.get("pause_reason") or ""),
            created_at=float(entry.get("created_at", 0.0)),
            updated_at=float(entry.get("updated_at", 0.0)),
            completed_steps=tuple(entry.get("completed_steps") or ()),
            in_flight_step=entry.get("in_flight_step"),
            pending_steps=tuple(entry.get("pending_steps") or ()),
            step_status_by_id={str(k): bool(v) for k, v in (entry.get("step_status_by_id") or {}).items()},
            completed_write_sigs=tuple(str(x) for x in (entry.get("completed_write_sigs") or ())),
            uncertain_write_sigs=tuple(str(x) for x in (entry.get("uncertain_write_sigs") or ())),
            attempted_prereqs=tuple(str(x) for x in (entry.get("attempted_prereqs") or ())),
            reports=tuple(str(x) for x in (entry.get("reports") or ())),
            attempted_count=int(entry.get("attempted_count", 0)),
            revisions_used=int(entry.get("revisions_used", 0)),
            elapsed_seconds=float(entry.get("elapsed_seconds", 0.0)),
            max_steps=int(entry.get("max_steps", 8)),
            max_revisions=int(entry.get("max_revisions", 2)),
            max_seconds=float(entry.get("max_seconds", 120.0)),
            expected_targets=dict(entry.get("expected_targets") or {}),
            adapter_versions=dict(entry.get("adapter_versions") or {}),
        )

    def create(
        self,
        *,
        user_text: str,
        pending_steps: list[dict[str, Any]],
        task_id: str = "",
        max_steps: int = 8,
        max_revisions: int = 2,
        max_seconds: float = 120.0,
        expected_targets: dict[str, str] | None = None,
    ) -> CheckpointRecord:
        now = time.time()
        versions = adapter_registry.adapter_versions()
        used_versions = {
            str(s["tool"]): versions[str(s["tool"])]
            for s in pending_steps
            if str(s.get("tool")) in versions
        }
        rec = CheckpointRecord(
            checkpoint_id=f"ckpt_{uuid.uuid4().hex[:10]}",
            task_id=task_id,
            user_text=user_text[:450],
            schema_version=CHECKPOINT_SCHEMA_VERSION,
            status="in_progress",
            pause_reason="",
            created_at=now,
            updated_at=now,
            pending_steps=tuple(pending_steps),
            max_steps=min(8, max(1, int(max_steps))),
            max_revisions=min(2, max(0, int(max_revisions))),
            max_seconds=max(1.0, float(max_seconds)),
            expected_targets=dict(expected_targets or {}),
            adapter_versions=used_versions,
        )
        with self._lock:
            self._load()
            self._records[rec.checkpoint_id] = rec
            self._save()
        return rec

    def save_state(
        self,
        checkpoint_id: str,
        *,
        status: str | None = None,
        pause_reason: str | None = None,
        completed_steps: list[dict[str, Any]] | None = None,
        in_flight_step: dict[str, Any] | None | object = ...,
        pending_steps: list[dict[str, Any]] | None = None,
        step_status_by_id: dict[str, bool] | None = None,
        completed_write_sigs: set[str] | list[str] | None = None,
        uncertain_write_sigs: set[str] | list[str] | None = None,
        attempted_prereqs: set[str] | list[str] | None = None,
        reports: list[str] | None = None,
        attempted_count: int | None = None,
        revisions_used: int | None = None,
        expected_targets: dict[str, str] | None = None,
        elapsed_seconds: float | None = None,
    ) -> CheckpointRecord:
        with self._lock:
            self._load()
            cur = self._records.get(checkpoint_id)
            if cur is None:
                raise CheckpointError(f"Unknown checkpoint: {checkpoint_id}")
            updated = CheckpointRecord(
                checkpoint_id=cur.checkpoint_id,
                task_id=cur.task_id,
                user_text=cur.user_text,
                schema_version=cur.schema_version,
                status=status if status is not None else cur.status,
                pause_reason=pause_reason if pause_reason is not None else cur.pause_reason,
                created_at=cur.created_at,
                updated_at=time.time(),
                completed_steps=tuple(completed_steps) if completed_steps is not None else cur.completed_steps,
                in_flight_step=cur.in_flight_step if in_flight_step is ... else in_flight_step,
                pending_steps=tuple(pending_steps) if pending_steps is not None else cur.pending_steps,
                step_status_by_id=dict(step_status_by_id) if step_status_by_id is not None else dict(cur.step_status_by_id),
                completed_write_sigs=tuple(sorted(completed_write_sigs)) if completed_write_sigs is not None else cur.completed_write_sigs,
                uncertain_write_sigs=tuple(sorted(uncertain_write_sigs)) if uncertain_write_sigs is not None else cur.uncertain_write_sigs,
                attempted_prereqs=tuple(sorted(attempted_prereqs)) if attempted_prereqs is not None else cur.attempted_prereqs,
                reports=tuple(reports) if reports is not None else cur.reports,
                attempted_count=int(attempted_count) if attempted_count is not None else cur.attempted_count,
                revisions_used=int(revisions_used) if revisions_used is not None else cur.revisions_used,
                elapsed_seconds=max(cur.elapsed_seconds, float(elapsed_seconds)) if elapsed_seconds is not None else cur.elapsed_seconds,
                max_steps=cur.max_steps,
                max_revisions=cur.max_revisions,
                max_seconds=cur.max_seconds,
                expected_targets=dict(cur.expected_targets if expected_targets is None else expected_targets),
                adapter_versions=dict(cur.adapter_versions),
            )
            self._records[checkpoint_id] = updated
            self._save()
            return updated

    def mark_interrupted(self, checkpoint_id: str, reason: str = "lock") -> CheckpointRecord | None:
        with self._lock:
            self._load()
            cur = self._records.get(checkpoint_id)
            if cur is None or cur.status in {"completed", "failed", "expired"}:
                return cur
            return self.save_state(checkpoint_id, status="interrupted", pause_reason=reason)

    def get(self, checkpoint_id: str) -> CheckpointRecord | None:
        with self._lock:
            self._load()
            return self._records.get(checkpoint_id)

    def list_resumable(self, *, max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS) -> list[CheckpointRecord]:
        now = time.time()
        with self._lock:
            self._load()
            return [
                r for r in self._records.values()
                if r.status in {"in_progress", "paused", "cancelled", "interrupted"}
                and (now - r.updated_at) <= max_age_seconds
                and (r.pending_steps or (r.in_flight_step and r.in_flight_step.get("read_only")))
            ]

    def delete(self, checkpoint_id: str) -> bool:
        with self._lock:
            self._load()
            if checkpoint_id not in self._records:
                return False
            del self._records[checkpoint_id]
            self._save()
            return True

    def prepare_resume(
        self,
        checkpoint_id: str,
        *,
        approve: Callable[[list[str]], bool],
        current_targets: dict[str, str] | None = None,
        current_adapter_versions: dict[str, str] | None = None,
        max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
    ) -> ResumePackage:
        """Strictly revalidate target, permission, budget, versions, and interrupted writes before resume."""
        with self._lock:
            self._load()
            rec = self._records.get(checkpoint_id)
        if rec is None:
            raise CheckpointError(f"Checkpoint '{checkpoint_id}' was not found.")
        if rec.schema_version != CHECKPOINT_SCHEMA_VERSION:
            raise CheckpointError(f"Checkpoint schema version {rec.schema_version} is incompatible.")
        if rec.status in {"completed", "failed", "expired"}:
            raise CheckpointError(f"Checkpoint '{checkpoint_id}' is already {rec.status} and cannot be resumed.")
        if (time.time() - rec.updated_at) > max_age_seconds:
            self.save_state(checkpoint_id, status="expired", pause_reason="expired")
            raise CheckpointError("Checkpoint expired; please start a fresh request.")

        # 1. Budget check — checkpoints MUST NEVER reset limits!
        rem_steps = rec.max_steps - rec.attempted_count
        rem_revisions = rec.max_revisions - rec.revisions_used
        rem_seconds = rec.max_seconds - rec.elapsed_seconds
        if rem_steps <= 0:
            raise CheckpointError(f"Action limit ({rec.max_steps}) already exhausted; checkpoint cannot reset limits.")
        if rem_revisions < 0:
            raise CheckpointError("Revision limit already exhausted.")
        if rem_seconds <= 0.5:
            raise CheckpointError("Time budget already exhausted; checkpoint cannot reset deadline.")

        # 2. Adapter version freshness
        live_versions = current_adapter_versions if current_adapter_versions is not None else adapter_registry.adapter_versions()
        for tool, saved_ver in rec.adapter_versions.items():
            if live_versions.get(tool) != saved_ver:
                raise CheckpointError(f"Adapter '{tool}' version changed ({saved_ver} -> {live_versions.get(tool)}); resume refused.")

        # 3. Target binding revalidation
        if rec.expected_targets:
            live_targets = current_targets or {}
            for key, expected_val in rec.expected_targets.items():
                actual_val = live_targets.get(key)
                if actual_val is None or str(actual_val).strip().lower() != str(expected_val).strip().lower():
                    raise CheckpointError(
                        f"Target '{key}' changed since checkpoint (expected '{expected_val}', observed '{actual_val}')."
                    )

        # 4. Handle interrupted in-flight step safely (NEVER replay an interrupted mutating write!)
        completed_writes = set(rec.completed_write_sigs)
        uncertain_writes = set(rec.uncertain_write_sigs)
        skipped_interrupted = ""
        candidate_steps: list[dict[str, Any]] = []

        if rec.in_flight_step is not None:
            inflight = rec.in_flight_step
            tool = str(inflight.get("tool") or "")
            args = dict(inflight.get("args") or {})
            label = str(inflight.get("label") or tool)
            ro = bool(inflight.get("read_only", adapter_registry.is_read_only_call(tool, args)))
            sig = failure_recovery.step_signature(tool, args, label)
            if ro:
                # Safe read-only probe can be re-executed cleanly
                candidate_steps.append(inflight)
            else:
                # Interrupted external write -> outcome is uncertain; permanently prevent replay!
                uncertain_writes.add(sig)
                uncertain_writes.add(execution_policy.identity(tool, args))
                skipped_interrupted = label

        candidate_steps.extend(rec.pending_steps)

        # Filter out any completed or uncertain writes (strict duplicate prevention!)
        safe_remaining: list[dict[str, Any]] = []
        seen_sigs: set[str] = set()
        for st in candidate_steps:
            tool = str(st.get("tool") or "")
            args = dict(st.get("args") or {})
            label = str(st.get("label") or tool)
            ro = bool(st.get("read_only", adapter_registry.is_read_only_call(tool, args)))
            sig = failure_recovery.step_signature(tool, args, label)
            keys = {sig, execution_policy.identity(tool, args)}
            if not ro and keys.intersection(completed_writes | uncertain_writes | seen_sigs):
                continue
            if not ro:
                seen_sigs.update(keys)
            safe_remaining.append(st)

        if not safe_remaining:
            raise CheckpointError("No safe unexecuted steps remain to resume.")
        if len(safe_remaining) > rem_steps:
            raise CheckpointError(
                f"Remaining steps ({len(safe_remaining)}) exceed remaining action budget ({rem_steps}/{rec.max_steps})."
            )

        # 5. Permission / OBSERVE mode revalidation
        if aa.get_mode() == aa.AgentMode.OBSERVE and any(
            not bool(s.get("read_only", adapter_registry.is_read_only_call(str(s.get("tool", "")), dict(s.get("args") or {}))))
            for s in safe_remaining
        ):
            raise CheckpointError("Observe mode allows inspection only. Switch to Assist or Agent before resuming.")

        # 6. Mandatory explicit user approval before resuming
        review_lines = [
            f"Resume checkpoint {rec.checkpoint_id} ({rec.attempted_count}/{rec.max_steps} actions already used)",
        ]
        if skipped_interrupted:
            review_lines.append(f"Skipping interrupted unverified write (will NOT replay): {skipped_interrupted}")
        for st in safe_remaining:
            review_lines.append(f"Next: {st.get('label') or st.get('tool')}")
        if not approve(RequiredReview("resume checkpoint", review_lines)):
            raise CheckpointError("Resume cancelled by user.")

        return ResumePackage(
            checkpoint=rec,
            remaining_steps=tuple(safe_remaining),
            completed_write_sigs=frozenset(completed_writes),
            uncertain_write_sigs=frozenset(uncertain_writes),
            attempted_prereqs=frozenset(rec.attempted_prereqs),
            remaining_step_budget=rem_steps,
            remaining_revision_budget=rem_revisions,
            remaining_seconds=rem_seconds,
            skipped_interrupted_label=skipped_interrupted,
        )
