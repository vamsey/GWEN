"""Unified semantic & personal memory bridging existing encrypted facts.dpapi and structured preferences."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any

from memory.privacy import contains_secret, sanitize_for_storage, stable_hash
from memory.schemas import SemanticRecord, new_id
from memory.storage import EphemeralFTSIndex, MemoryStorage

_PREF_IDE_RE = re.compile(
    r"(?:i )?(?:prefer|use|want|like)\s+(intellij(?: idea)?|vs ?code|visual studio code)"
    r"(?:\s+for\s+([a-z0-9 ._-]{2,40}))?",
    re.I,
)
_PREF_KV_RE = re.compile(
    r"^(?:my )?([a-z][a-z0-9 _-]{1,40}?)\s+(?:is|are)\s+(.+)$",
    re.I,
)


def _canonical_ide(raw: str) -> str:
    low = (raw or "").strip().lower()
    if "intellij" in low or low == "idea":
        return "intellij"
    if "code" in low:
        return "vs code"
    return low


class SemanticMemory:
    """Manages explicit personal facts, structured preferences, and session-scoped overrides.

    Backward compatibility:
    - Reads existing DPAPI-encrypted `facts.dpapi` (via integrations.Vault) seamlessly.
    - Rejects secrets/credentials/tokens before storing.
    - Distinguishes permanent user memories from temporary session-only instructions.
    """

    def __init__(self, storage: MemoryStorage, *, facts_path: Path | None = None):
        self._storage = storage
        self._facts_path = facts_path
        self._lock = threading.RLock()
        self._session_overrides: dict[str, SemanticRecord] = {}
        self._fts = EphemeralFTSIndex()
        self._cache: dict[str, SemanticRecord] = {}
        self._dirty = True

    def clear_session_overrides(self) -> None:
        with self._lock:
            self._session_overrides.clear()
            self._dirty = True

    def _legacy_facts_path(self) -> Path | None:
        if self._facts_path is not None:
            return self._facts_path
        try:
            import integrations
            return integrations.DATA / "facts.dpapi"
        except Exception:
            return None

    def load_legacy_facts(self) -> list[str]:
        """Read existing Jarvis facts.dpapi entries cleanly without mutating them."""
        path = self._legacy_facts_path()
        if path is None or not path.exists():
            return []
        try:
            import integrations
            raw = integrations.Vault(path).read_text()
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(item["fact"]) for item in data if isinstance(item, dict) and item.get("fact")]
        except Exception:
            logging.warning("Could not read legacy facts.dpapi")
        return []

    def _refresh_index_locked(self) -> None:
        if not self._dirty:
            return
        self._cache.clear()
        docs: list[tuple[str, str, str, str]] = []
        for raw in self._storage.list_semantic(active_only=True):
            rec = SemanticRecord.from_dict(raw)
            self._cache[rec.memory_id] = rec
            docs.append((rec.memory_id, rec.kind, rec.scope, f"{rec.key} {rec.value} {rec.text}"))
        for rec in self._session_overrides.values():
            if rec.active:
                self._cache[rec.memory_id] = rec
                docs.append((rec.memory_id, rec.kind, rec.scope, f"{rec.key} {rec.value} {rec.text}"))
        self._fts.rebuild(docs)
        self._dirty = False

    def _infer_structure(self, text: str, kind: str = "fact") -> tuple[str, str, str]:
        clean = text.strip().rstrip(".")
        m_ide = _PREF_IDE_RE.search(clean)
        if m_ide:
            ide = _canonical_ide(m_ide[1])
            domain = (m_ide[2] or "default").strip().lower()
            return "app_preference", f"ide:{domain}", ide
        m_kv = _PREF_KV_RE.match(clean)
        if m_kv:
            key = re.sub(r"\s+", "_", m_kv[1].strip().lower())
            val = m_kv[2].strip()
            k = "project_association" if "project" in key else kind
            return k, key, val
        return kind, f"fact:{stable_hash(clean.lower())}", clean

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
        """Store an explicitly requested fact or preference. Rejects secrets."""
        raw = (text or "").strip()
        if not raw:
            raise ValueError("Memory text must not be empty.")
        if contains_secret(raw) or contains_secret(value):
            raise ValueError("Refused to store credentials, passwords, or API tokens as memory.")
        clean_text = sanitize_for_storage(raw, max_chars=500)
        inferred_kind, inferred_key, inferred_val = self._infer_structure(clean_text, kind=kind)
        final_kind = kind if kind != "fact" else inferred_kind
        final_key = (key or inferred_key).strip().lower()
        final_val = sanitize_for_storage(value or inferred_val, max_chars=300)

        with self._lock:
            now = time.time()
            # Update existing record with same (key, scope) to avoid conflicting duplicates
            self._refresh_index_locked()
            existing: SemanticRecord | None = None
            for rec in self._cache.values():
                if rec.active and rec.key == final_key and rec.scope == scope and rec.permanent == permanent:
                    existing = rec
                    break
            if existing is not None:
                existing.value = final_val
                existing.text = clean_text
                existing.kind = final_kind
                existing.source = source
                existing.updated_at = now
                record = existing
            else:
                record = SemanticRecord(
                    memory_id=new_id("mem"),
                    kind=final_kind,
                    key=final_key,
                    value=final_val,
                    text=clean_text,
                    scope=scope,
                    permanent=bool(permanent),
                    source=source,
                    created_at=now,
                    updated_at=now,
                    active=True,
                )
            if permanent:
                self._storage.save_semantic(record.to_dict(), stable_hash(f"{scope}:{final_key}"))
            else:
                self._session_overrides[f"{scope}:{final_key}"] = record
            self._dirty = True
            return record

    def forget(self, query: str, *, scope: str | None = None) -> list[SemanticRecord]:
        """Remove matching memories by substring/token overlap and return removed records."""
        q = (query or "").strip().lower()
        if not q:
            return []
        q_tokens = set(re.findall(r"[a-z0-9_]{2,}", q)) - {"my", "the", "previous", "old", "a", "an"}
        with self._lock:
            self._refresh_index_locked()
            removed: list[SemanticRecord] = []
            for rec in list(self._cache.values()):
                if scope is not None and rec.scope != scope:
                    continue
                hay = f"{rec.kind} {rec.key} {rec.value} {rec.text}".lower()
                hay_tokens = set(re.findall(r"[a-z0-9_]{2,}", hay))
                matched = (q in hay) or (q_tokens and q_tokens.issubset(hay_tokens))
                if not matched:
                    continue
                if rec.permanent:
                    self._storage.delete_semantic(rec.memory_id)
                else:
                    for k, v in list(self._session_overrides.items()):
                        if v.memory_id == rec.memory_id:
                            del self._session_overrides[k]
                removed.append(rec)
            if removed:
                self._dirty = True
            return removed

    def delete_by_id(self, memory_id: str) -> bool:
        with self._lock:
            removed = self._storage.delete_semantic(memory_id)
            for k, v in list(self._session_overrides.items()):
                if v.memory_id == memory_id:
                    del self._session_overrides[k]
                    removed = True
            if removed:
                self._dirty = True
            return removed

    def list_all(self, *, include_legacy: bool = True, scope: str | None = None, permanent_only: bool = False) -> list[SemanticRecord]:
        with self._lock:
            self._refresh_index_locked()
            items: list[SemanticRecord] = []
            seen_texts: set[str] = set()
            for rec in sorted(self._cache.values(), key=lambda r: r.updated_at, reverse=True):
                if not rec.active:
                    continue
                if permanent_only and not rec.permanent:
                    continue
                if scope is not None and rec.scope != scope:
                    continue
                items.append(rec)
                seen_texts.add(rec.text.casefold())
            if include_legacy and scope in (None, "global"):
                for fact in self.load_legacy_facts():
                    if fact.casefold() not in seen_texts and not contains_secret(fact):
                        k, key, val = self._infer_structure(fact)
                        items.append(
                            SemanticRecord(
                                memory_id=f"legacy_{stable_hash(fact)}",
                                kind=k,
                                key=key,
                                value=val,
                                text=fact,
                                scope="global",
                                permanent=True,
                                source="facts.dpapi",
                            )
                        )
                        seen_texts.add(fact.casefold())
            return items

    def get_preference(self, key_prefix: str, *, project_id: str = "") -> SemanticRecord | None:
        """Resolve preference with priority: project scope > session scope > global scope."""
        prefix = key_prefix.strip().lower()
        with self._lock:
            self._refresh_index_locked()
            candidates = [
                r for r in self._cache.values()
                if r.active and (r.key == prefix or r.key.startswith(prefix))
            ]
            if not candidates:
                return None
            # Priority order: matching project override -> session override -> global
            for wanted_scope in ([f"project:{project_id}"] if project_id else []) + ["session", "global"]:
                scoped = [r for r in candidates if r.scope == wanted_scope]
                if scoped:
                    return max(scoped, key=lambda r: r.updated_at)
            return None

    def search(self, query: str, *, project_id: str = "", limit: int = 5) -> list[SemanticRecord]:
        with self._lock:
            self._refresh_index_locked()
            hits = self._fts.search(query, limit=limit * 3)
            allowed_scopes = {"global", "session"}
            if project_id:
                allowed_scopes.add(f"project:{project_id}")
            out: list[SemanticRecord] = []
            seen: set[str] = set()
            for doc_id, _ in hits:
                rec = self._cache.get(doc_id)
                if rec is None or not rec.active or rec.scope not in allowed_scopes:
                    continue
                out.append(rec)
                seen.add(rec.text.casefold())
                if len(out) >= limit:
                    return out
            # Also match legacy facts.dpapi by token overlap
            q_words = set(re.findall(r"[a-z0-9_]{2,}", (query or "").lower())) - {"my", "the", "is", "what", "about"}
            if q_words:
                for fact in self.load_legacy_facts():
                    if fact.casefold() in seen or contains_secret(fact):
                        continue
                    f_words = set(re.findall(r"[a-z0-9_]{2,}", fact.lower()))
                    if q_words & f_words:
                        k, key, val = self._infer_structure(fact)
                        out.append(
                            SemanticRecord(
                                memory_id=f"legacy_{stable_hash(fact)}",
                                kind=k,
                                key=key,
                                value=val,
                                text=fact,
                                scope="global",
                                permanent=True,
                                source="facts.dpapi",
                            )
                        )
                        if len(out) >= limit:
                            break
            return out

    def invalidate(self) -> None:
        with self._lock:
            self._dirty = True

    def close(self) -> None:
        self._fts.close()
