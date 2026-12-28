"""Session-level conversational memory with rolling compression and late-reply guards."""
from __future__ import annotations

import re
import threading
import time
from typing import Any

from memory.privacy import (
    estimate_tokens,
    provider_can_read_turn,
    sanitize_for_storage,
)
from memory.schemas import TurnRecord, new_id

_CORRECTION_RE = re.compile(
    r"^(?:actually|no[,. ]+(?:i meant|use|make it|do|not)|wait[,. ]+|sorry[,. ]+i meant|instead[,. ]+|correction[: ]+)",
    re.I,
)


class ConversationMemory:
    """Thread-safe, provider-independent session conversation store.

    - Retains all turns in the current session (session-only by default).
    - Prevents duplicate turns and rejects late/cancelled completions.
    - Maintains a deterministic rolling summary of older turns so 50-100+ turn
      sessions stay within strict provider token budgets.
    """

    def __init__(
        self,
        *,
        session_id: str | None = None,
        recent_window: int = 8,
        max_summary_chars: int = 1200,
        persist_session: bool = False,
    ):
        self._lock = threading.RLock()
        self.session_id = session_id or new_id("sess")
        self.recent_window = max(2, int(recent_window))
        self.max_summary_chars = max(250, int(max_summary_chars))
        self.persist_session = bool(persist_session)
        self._turns: list[TurnRecord] = []
        self._by_id: dict[str, TurnRecord] = {}
        self._active_turn_id: str | None = None
        self._rolling_summary: str = ""
        self._summarized_up_to: int = 0
        self._corrections: list[str] = []

    def reset(self, *, session_id: str | None = None) -> str:
        with self._lock:
            self.session_id = session_id or new_id("sess")
            self._turns.clear()
            self._by_id.clear()
            self._active_turn_id = None
            self._rolling_summary = ""
            self._summarized_up_to = 0
            self._corrections.clear()
            return self.session_id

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
            tid = turn_id or new_id("turn")
            if tid in self._by_id:
                return self._by_id[tid]
            clean_user = sanitize_for_storage(user_text, max_chars=1200)
            clean_resolved = sanitize_for_storage(resolved_text or user_text, max_chars=1200)
            is_corr = bool(_CORRECTION_RE.match((user_text or "").strip()))
            rec = TurnRecord(
                turn_id=tid,
                session_id=self.session_id,
                turn_index=len(self._turns) + 1,
                user_text=clean_user,
                resolved_text=clean_resolved,
                route_kind=route_kind,
                provider=(provider or "local").lower(),
                task_id=task_id,
                status="active",
                is_correction=is_corr,
                local_only=bool(local_only),
                references=dict(references or {}),
            )
            self._turns.append(rec)
            self._by_id[tid] = rec
            self._active_turn_id = tid
            if is_corr and clean_user:
                self._corrections.append(f"Turn {rec.turn_index}: {clean_user[:180]}")
                if len(self._corrections) > 12:
                    self._corrections = self._corrections[-12:]
            return rec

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
            rec = self._by_id.get(turn_id)
            if rec is None:
                return None
            # Never let a cancelled or already-finalized turn be overwritten by a late async reply.
            if rec.status in ("cancelled", "completed"):
                return None
            rec.assistant_text = sanitize_for_storage(assistant_text, max_chars=1600)
            if route_kind is not None:
                rec.route_kind = route_kind
            if provider is not None:
                rec.provider = provider.lower()
            if local_only is True:
                rec.local_only = True
            if task_id:
                rec.task_id = task_id
            if tool_names:
                for name in tool_names:
                    if name and name not in rec.tool_names:
                        rec.tool_names.append(name)
            if verified_outcomes:
                for outcome in verified_outcomes:
                    clean = sanitize_for_storage(outcome, max_chars=300)
                    if clean and clean not in rec.verified_outcomes:
                        rec.verified_outcomes.append(clean)
            rec.status = status
            rec.completed_at = time.time()
            if self._active_turn_id == turn_id:
                self._active_turn_id = None
            self._maybe_compress_locked()
            return rec

    def cancel_turn(self, turn_id: str | None = None, reason: str = "Stopped.") -> bool:
        with self._lock:
            tid = turn_id or self._active_turn_id
            if not tid:
                return False
            rec = self._by_id.get(tid)
            if rec is None or rec.status == "completed":
                return False
            rec.status = "cancelled"
            if not rec.assistant_text:
                rec.assistant_text = sanitize_for_storage(reason, max_chars=240)
            rec.completed_at = time.time()
            if self._active_turn_id == tid:
                self._active_turn_id = None
            return True

    def record_completed_turn(
        self,
        user_text: str,
        assistant_text: str,
        *,
        route_kind: str = "",
        provider: str = "local",
        verified_outcomes: list[str] | None = None,
        tool_names: list[str] | None = None,
        task_id: str = "",
        resolved_text: str = "",
    ) -> TurnRecord:
        with self._lock:
            rec = self.begin_turn(
                user_text,
                route_kind=route_kind,
                provider=provider,
                task_id=task_id,
                resolved_text=resolved_text,
            )
            self.complete_turn(
                rec.turn_id,
                assistant_text,
                route_kind=route_kind,
                provider=provider,
                verified_outcomes=verified_outcomes,
                tool_names=tool_names,
                task_id=task_id,
            )
            return rec

    def _maybe_compress_locked(self) -> None:
        completed = [t for t in self._turns if t.status == "completed"]
        cutoff = len(completed) - self.recent_window
        if cutoff <= self._summarized_up_to:
            return
        newly_aged = completed[self._summarized_up_to:cutoff]
        snippets: list[str] = []
        if self._rolling_summary:
            snippets.append(self._rolling_summary)
        for t in newly_aged:
            tag = " [correction]" if t.is_correction else ""
            u = t.user_text.replace("\n", " ")[:90]
            a = (t.verified_outcomes[0] if t.verified_outcomes else t.assistant_text).replace("\n", " ")[:110]
            snippets.append(f"T{t.turn_index}{tag}: U='{u}' -> A='{a}'")
        joined = " | ".join(snippets)
        if len(joined) > self.max_summary_chars:
            # Keep the most recent compressed items plus earliest anchor facts/corrections.
            parts = joined.split(" | ")
            corrections = [p for p in parts if "[correction]" in p]
            kept: list[str] = []
            budget = self.max_summary_chars
            for p in reversed(parts):
                if len(p) + 3 <= budget:
                    kept.append(p)
                    budget -= len(p) + 3
            kept.reverse()
            for c in corrections[-3:]:
                if c not in kept and len(c) + 3 <= self.max_summary_chars:
                    kept.insert(0, c)
            joined = " | ".join(kept)[-self.max_summary_chars:]
        self._rolling_summary = joined
        self._summarized_up_to = cutoff

    def get_turn(self, turn_id: str) -> TurnRecord | None:
        with self._lock:
            return self._by_id.get(turn_id)

    def all_turns(self, *, include_cancelled: bool = False) -> list[TurnRecord]:
        with self._lock:
            if include_cancelled:
                return list(self._turns)
            return [t for t in self._turns if t.status != "cancelled"]

    def last_completed_turn(self) -> TurnRecord | None:
        with self._lock:
            for t in reversed(self._turns):
                if t.status == "completed":
                    return t
            return None

    def corrections(self) -> list[str]:
        with self._lock:
            return list(self._corrections)

    def rolling_summary(self, *, target_provider: str | None = None, allow_cross_provider: bool = False) -> str:
        with self._lock:
            if not self._rolling_summary:
                return ""
            is_cloud = bool(target_provider and target_provider.lower() != "local")
            if is_cloud and not allow_cross_provider:
                # Never include local_only or cross-provider turns in cloud summaries.
                completed = [t for t in self._turns if t.status == "completed"]
                aged = completed[:self._summarized_up_to]
                readable = [
                    t for t in aged
                    if not t.local_only
                    and provider_can_read_turn(t.provider, target_provider, allow_cross_provider=False)
                ]
                if not readable:
                    return ""
                if len(readable) < len(aged):
                    return " | ".join(
                        f"T{t.turn_index}: U='{t.user_text[:70]}' -> A='{t.assistant_text[:80]}'"
                        for t in readable[-6:]
                    )[: self.max_summary_chars]
            return self._rolling_summary

    def recent_messages(
        self,
        *,
        max_exchanges: int = 8,
        target_provider: str | None = None,
        token_budget: int | None = None,
        allow_cross_provider: bool = False,
    ) -> list[dict[str, str]]:
        """Return recent completed user/assistant pairs respecting provider privacy and token budget."""
        is_cloud = bool(target_provider and target_provider.lower() != "local")
        with self._lock:
            completed = [
                t for t in self._turns
                if t.status == "completed"
                and t.user_text
                and t.assistant_text
                and not (is_cloud and t.local_only)
                and provider_can_read_turn(
                    t.provider,
                    target_provider or t.provider,
                    allow_cross_provider=allow_cross_provider,
                )
            ]
            selected = completed[-max(1, int(max_exchanges)):]
            pairs: list[tuple[dict[str, str], dict[str, str]]] = [
                (
                    {"role": "user", "content": t.user_text},
                    {"role": "assistant", "content": t.assistant_text},
                )
                for t in selected
            ]
            if token_budget is not None and token_budget > 0:
                kept: list[tuple[dict[str, str], dict[str, str]]] = []
                used = 0
                for u, a in reversed(pairs):
                    cost = estimate_tokens(u["content"]) + estimate_tokens(a["content"])
                    if kept and used + cost > token_budget:
                        break
                    kept.append((u, a))
                    used += cost
                kept.reverse()
                pairs = kept
            msgs: list[dict[str, str]] = []
            for u, a in pairs:
                msgs.append(u)
                msgs.append(a)
            return msgs

    def search_turns(
        self,
        query: str,
        *,
        limit: int = 5,
        target_provider: str | None = None,
    ) -> list[TurnRecord]:
        """Keyword + recency retrieval across the entire session (10-100+ turns)."""
        words = set(re.findall(r"[a-z0-9_]{2,}", (query or "").lower())) - {
            "the", "and", "for", "that", "this", "what", "when", "where", "which", "about", "did", "was", "were", "you",
        }
        if not words:
            return []
        is_cloud = bool(target_provider and target_provider.lower() != "local")
        with self._lock:
            scored: list[tuple[float, TurnRecord]] = []
            total = max(1, len(self._turns))
            for idx, t in enumerate(self._turns):
                if t.status != "completed":
                    continue
                if is_cloud and t.local_only:
                    continue
                if target_provider and not provider_can_read_turn(t.provider, target_provider):
                    continue
                hay = f"{t.user_text} {t.assistant_text} {' '.join(t.verified_outcomes)}".lower()
                hits = sum(1 for w in words if w in hay)
                if hits:
                    recency = (idx + 1) / total
                    boost = 0.4 if t.is_correction else 0.0
                    scored.append((hits + 0.35 * recency + boost, t))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [t for _, t in scored[:limit]]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "session_id": self.session_id,
                "turns": [t.to_dict() for t in self._turns if t.status == "completed"],
                "rolling_summary": self._rolling_summary,
                "corrections": list(self._corrections),
            }
