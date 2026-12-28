"""Structured, isolated project-aware memory with path revalidation."""
from __future__ import annotations

import os
from pathlib import Path
import re
import threading
import time
from typing import Any

from memory.privacy import sanitize_for_storage, stable_hash
from memory.schemas import DiagnosticItem, ProjectMemoryRecord
from memory.storage import MemoryStorage


def project_id_for_path(root: str | Path) -> str:
    norm = os.path.normcase(str(Path(root).resolve()))
    return "proj_" + stable_hash(norm)


def build_diagnostics_from_summary(diag: Any) -> list[DiagnosticItem]:
    """Convert dev_assistant.DiagnosticSummary into 1-based indexed DiagnosticItem list."""
    items: list[DiagnosticItem] = []
    idx = 1

    for raw in getattr(diag, "compiler_errors", ()) or ():
        m = re.search(r"([A-Za-z0-9_./\\-]+\.java):(?:\[(\d+),\d+\]|(\d+):)", raw)
        fpath = m[1].replace("\\", "/") if m else ""
        line = int(m[2] or m[3]) if m else None
        repairable = bool(re.search(r"';' expected\s*$", raw))
        items.append(
            DiagnosticItem(
                index=idx,
                kind="compiler_error",
                summary=sanitize_for_storage(raw, max_chars=300),
                file_path=fpath,
                line=line,
                repairable=repairable,
            )
        )
        idx += 1

    for raw in getattr(diag, "failing_tests", ()) or ():
        test_name = raw.split()[0] if raw.strip() else raw
        items.append(
            DiagnosticItem(
                index=idx,
                kind="failing_test",
                summary=sanitize_for_storage(raw, max_chars=300),
                test_name=sanitize_for_storage(test_name, max_chars=160),
                repairable=False,
            )
        )
        idx += 1

    if getattr(diag, "spring_failure_description", ""):
        desc = sanitize_for_storage(diag.spring_failure_description, max_chars=300)
        items.append(DiagnosticItem(index=idx, kind="spring_failure", summary=desc, repairable=False))
        idx += 1

    if not items:
        for raw in getattr(diag, "exceptions", ()) or ():
            items.append(
                DiagnosticItem(
                    index=idx,
                    kind="exception",
                    summary=sanitize_for_storage(raw, max_chars=300),
                    repairable=False,
                )
            )
            idx += 1

    return items


class ProjectMemory:
    """Isolated per-project memory store persisted with DPAPI encryption.

    Invariants:
    - Each project is strictly isolated by its resolved directory `project_id`.
    - Project paths are revalidated on disk before acting on remembered facts.
    - Switching active projects never leaks diagnostics or preferences from prior projects.
    """

    def __init__(self, storage: MemoryStorage):
        self._storage = storage
        self._lock = threading.RLock()
        self._active_project_id: str = ""

    @property
    def active_project_id(self) -> str:
        with self._lock:
            return self._active_project_id

    def set_active_project(self, project_id: str) -> None:
        with self._lock:
            self._active_project_id = project_id

    def clear_active_project(self) -> None:
        with self._lock:
            self._active_project_id = ""

    def upsert_project(
        self,
        *,
        root: str | Path,
        name: str = "",
        language: str = "",
        framework: str = "",
        build_system: str = "",
        preferred_ide: str = "",
        repo_branch: str = "",
        repo_remote: str = "",
        repo_head_sha: str = "",
        activate: bool = True,
    ) -> ProjectMemoryRecord:
        resolved = Path(root).resolve()
        pid = project_id_for_path(resolved)
        with self._lock:
            existing_raw = self._storage.load_project(pid)
            rec = ProjectMemoryRecord.from_dict(existing_raw) if existing_raw else ProjectMemoryRecord(
                project_id=pid,
                name=name or resolved.name,
                root_path=str(resolved),
            )
            if name:
                rec.name = sanitize_for_storage(name, max_chars=120)
            rec.root_path = str(resolved)
            if language:
                rec.language = language
            elif build_system in ("maven", "gradle") and not rec.language:
                rec.language = "Java"
            if framework:
                rec.framework = framework
            if build_system:
                rec.build_system = build_system
            if preferred_ide:
                rec.preferred_ide = preferred_ide
            if repo_branch:
                rec.repo_branch = sanitize_for_storage(repo_branch, max_chars=120)
            if repo_remote:
                rec.repo_remote = sanitize_for_storage(repo_remote, max_chars=240)
            if repo_head_sha:
                rec.repo_head_sha = repo_head_sha[:40]
            rec.updated_at = time.time()
            self._storage.save_project(rec.to_dict())
            if activate:
                self._active_project_id = pid
            return rec

    def record_build_result(
        self,
        *,
        root: str | Path,
        name: str = "",
        build_system: str = "",
        is_spring_boot: bool = False,
        profile: str = "test",
        ok: bool,
        diagnostics: list[DiagnosticItem],
        root_cause: str = "",
        task_label: str = "",
    ) -> ProjectMemoryRecord:
        rec = self.upsert_project(
            root=root,
            name=name,
            language="Java" if build_system in ("maven", "gradle") else "",
            framework="Spring Boot" if is_spring_boot else "",
            build_system=build_system,
            activate=True,
        )
        with self._lock:
            rec.last_build_ok = bool(ok)
            rec.last_build_profile = profile
            rec.last_build_at = time.time()
            rec.last_diagnostics = list(diagnostics)
            rec.last_root_cause = sanitize_for_storage(root_cause, max_chars=400)
            rec.last_verified_task = sanitize_for_storage(
                task_label or f"{build_system or 'build'} {profile} ({'passed' if ok else 'failed'})",
                max_chars=240,
            )
            if ok:
                rec.outstanding_work = []
            else:
                rec.outstanding_work = [f"Resolve #{d.index}: {d.summary[:120]}" for d in diagnostics[:5]]
            rec.updated_at = time.time()
            self._storage.save_project(rec.to_dict())
            return rec

    def set_preference(self, project_id: str, key: str, value: str) -> ProjectMemoryRecord | None:
        with self._lock:
            raw = self._storage.load_project(project_id)
            if not raw:
                return None
            rec = ProjectMemoryRecord.from_dict(raw)
            clean_key = key.strip().lower()
            clean_val = sanitize_for_storage(value, max_chars=120)
            rec.preferences[clean_key] = clean_val
            if clean_key in ("ide", "preferred_ide"):
                rec.preferred_ide = clean_val
            rec.updated_at = time.time()
            self._storage.save_project(rec.to_dict())
            return rec

    def get(self, project_id: str | None = None) -> ProjectMemoryRecord | None:
        with self._lock:
            pid = project_id or self._active_project_id
            if not pid:
                return None
            raw = self._storage.load_project(pid)
            return ProjectMemoryRecord.from_dict(raw) if raw else None

    def get_by_path(self, root: str | Path) -> ProjectMemoryRecord | None:
        return self.get(project_id_for_path(root))

    def get_by_name(self, name: str) -> list[ProjectMemoryRecord]:
        target = (name or "").strip().casefold()
        if not target:
            return []
        with self._lock:
            matches: list[ProjectMemoryRecord] = []
            for raw in self._storage.list_projects():
                rec = ProjectMemoryRecord.from_dict(raw)
                if rec.name.casefold() == target or target in rec.name.casefold():
                    matches.append(rec)
            return matches

    def list_projects(self) -> list[ProjectMemoryRecord]:
        with self._lock:
            return [ProjectMemoryRecord.from_dict(r) for r in self._storage.list_projects()]

    def delete_project(self, project_id: str) -> bool:
        with self._lock:
            ok = self._storage.delete_project(project_id)
            if self._active_project_id == project_id:
                self._active_project_id = ""
            return ok

    def revalidate_path(self, rec: ProjectMemoryRecord) -> tuple[bool, str]:
        """Verify remembered directory still exists on disk before acting."""
        path = Path(rec.root_path)
        if not path.is_dir():
            return False, f"Remembered project folder '{rec.name}' is no longer available at {rec.root_path}."
        return True, ""

    def get_diagnostic(self, index: int, *, project_id: str | None = None) -> DiagnosticItem | None:
        rec = self.get(project_id)
        if rec is None or index < 1 or index > len(rec.last_diagnostics):
            return None
        return rec.last_diagnostics[index - 1]

    def summary_for_context(self, project_id: str | None = None) -> str:
        rec = self.get(project_id)
        if rec is None:
            return ""
        parts = [f"{rec.name} ({rec.build_system or 'unknown'}" + (f"/{rec.framework}" if rec.framework else "") + ")"]
        if rec.preferred_ide:
            parts.append(f"IDE={rec.preferred_ide}")
        if rec.repo_branch:
            parts.append(f"branch={rec.repo_branch}")
        if rec.last_build_ok is not None:
            status = "PASSED" if rec.last_build_ok else f"FAILED ({len(rec.last_diagnostics)} issue(s))"
            parts.append(f"last {rec.last_build_profile or 'test'}={status}")
        if rec.last_diagnostics:
            parts.append(
                "issues: " + "; ".join(f"#{d.index} {d.summary[:90]}" for d in rec.last_diagnostics[:3])
            )
        return " | ".join(parts)
