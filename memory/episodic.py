"""Local DPAPI-encrypted episodic and procedural workflow memory."""
from __future__ import annotations

import threading
import time
from typing import Any

from memory.privacy import sanitize_for_storage
from memory.schemas import EpisodeRecord, new_id
from memory.storage import EphemeralFTSIndex, MemoryStorage

DEFAULT_RETENTION_SECONDS = 30 * 24 * 3600  # 30 days


class EpisodicMemory:
    """Stores sanitized summaries of past tasks, failures, recoveries, and validated workflows.

    Safety invariants:
    - All persisted episodes are DPAPI-encrypted via MemoryStorage.
    - Search uses an in-memory FTS5 index (never written to disk).
    - Historical episodes NEVER auto-grant consequential permission (grants_permission=False).
    - Project-scoped episodes are strictly isolated when project_id is provided.
    """

    def __init__(self, storage: MemoryStorage, *, retention_seconds: float = DEFAULT_RETENTION_SECONDS):
        self._storage = storage
        self._retention = float(retention_seconds)
        self._lock = threading.RLock()
        self._fts = EphemeralFTSIndex()
        self._cache: dict[str, EpisodeRecord] = {}
        self._dirty = True

    def _refresh_index_locked(self) -> None:
        if not self._dirty:
            return
        rows = self._storage.list_episodes(limit=500)
        self._cache.clear()
        docs: list[tuple[str, str, str, str]] = []
        for raw in rows:
            ep = EpisodeRecord.from_dict(raw)
            self._cache[ep.episode_id] = ep
            scope = f"project:{ep.project_id}" if ep.project_id else "global"
            body = " ".join(
                filter(
                    None,
                    [
                        ep.category,
                        ep.summary,
                        ep.verified_outcome,
                        ep.failure_reason,
                        " ".join(ep.actions_attempted),
                        " ".join(ep.reusable_workflow),
                    ],
                )
            )
            docs.append((ep.episode_id, ep.category, scope, body))
        self._fts.rebuild(docs)
        self._dirty = False

    def record(
        self,
        *,
        category: str,
        summary: str,
        context: dict[str, Any] | None = None,
        actions_attempted: list[str] | None = None,
        verified_outcome: str = "",
        success: bool = False,
        failure_reason: str = "",
        confidence: str = "verified",
        source: str = "execution",
        project_id: str = "",
        reusable_workflow: list[str] | None = None,
        retention_seconds: float | None = None,
    ) -> EpisodeRecord:
        with self._lock:
            now = time.time()
            ttl = self._retention if retention_seconds is None else float(retention_seconds)
            clean_ctx = {
                str(k): sanitize_for_storage(str(v), max_chars=240)
                for k, v in (context or {}).items()
            }
            ep = EpisodeRecord(
                episode_id=new_id("ep"),
                timestamp=now,
                category=str(category or "general"),
                summary=sanitize_for_storage(summary, max_chars=500),
                context=clean_ctx,
                actions_attempted=[sanitize_for_storage(a, max_chars=160) for a in (actions_attempted or [])[:8]],
                verified_outcome=sanitize_for_storage(verified_outcome, max_chars=500),
                success=bool(success),
                failure_reason=sanitize_for_storage(failure_reason, max_chars=400),
                confidence=confidence if confidence in ("verified", "partial", "unverified") else "unverified",
                source=str(source or "execution"),
                project_id=str(project_id or ""),
                expires_at=now + ttl if ttl > 0 else None,
                reusable_workflow=[sanitize_for_storage(s, max_chars=160) for s in (reusable_workflow or [])[:8]],
                grants_permission=False,
            )
            self._storage.save_episode(ep.to_dict())
            self._dirty = True
            return ep

    def search(
        self,
        query: str,
        *,
        category: str | None = None,
        project_id: str | None = None,
        limit: int = 5,
    ) -> list[EpisodeRecord]:
        """Retrieve relevant episodes; strictly prevents cross-project leakage."""
        with self._lock:
            self._refresh_index_locked()
            hits = self._fts.search(query, kind=category, limit=limit * 3)
            out: list[EpisodeRecord] = []
            for doc_id, _ in hits:
                ep = self._cache.get(doc_id)
                if ep is None:
                    continue
                if project_id:
                    # Allow only matching project or global non-project episodes
                    if ep.project_id and ep.project_id != project_id:
                        continue
                else:
                    # Without an active project, never leak another project's private episode
                    if ep.project_id:
                        continue
                out.append(ep)
                if len(out) >= limit:
                    break
            return out

    def recent(self, *, project_id: str | None = None, category: str | None = None, limit: int = 10) -> list[EpisodeRecord]:
        with self._lock:
            self._refresh_index_locked()
            items = sorted(self._cache.values(), key=lambda e: e.timestamp, reverse=True)
            out: list[EpisodeRecord] = []
            for ep in items:
                if category and ep.category != category:
                    continue
                if project_id is not None:
                    if ep.project_id != project_id:
                        continue
                out.append(ep)
                if len(out) >= limit:
                    break
            return out

    def delete(self, episode_id: str) -> bool:
        with self._lock:
            ok = self._storage.delete_episode(episode_id)
            if ok:
                self._cache.pop(episode_id, None)
                self._dirty = True
            return ok

    def invalidate(self) -> None:
        with self._lock:
            self._dirty = True

    def close(self) -> None:
        self._fts.close()
