"""Token-aware, provider-specific context construction for GWEN."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from memory.privacy import dedupe_preserve_order, estimate_tokens
from memory.schemas import ContextBundle

if TYPE_CHECKING:
    from memory.conversation import ConversationMemory
    from memory.episodic import EpisodicMemory
    from memory.project import ProjectMemory
    from memory.semantic import SemanticMemory
    from memory.working import WorkingMemory


@dataclass(frozen=True)
class ProviderBudget:
    total_tokens: int
    recent_turn_tokens: int
    max_recent_exchanges: int
    summary_tokens: int
    working_tokens: int
    project_tokens: int
    semantic_tokens: int
    episodic_tokens: int


PROVIDER_BUDGETS: dict[str, ProviderBudget] = {
    "groq": ProviderBudget(
        total_tokens=2400,
        recent_turn_tokens=1100,
        max_recent_exchanges=10,
        summary_tokens=320,
        working_tokens=360,
        project_tokens=260,
        semantic_tokens=180,
        episodic_tokens=180,
    ),
    "openrouter": ProviderBudget(
        total_tokens=2400,
        recent_turn_tokens=1100,
        max_recent_exchanges=10,
        summary_tokens=320,
        working_tokens=360,
        project_tokens=260,
        semantic_tokens=180,
        episodic_tokens=180,
    ),
    "deepseek": ProviderBudget(
        total_tokens=2400,
        recent_turn_tokens=1100,
        max_recent_exchanges=10,
        summary_tokens=320,
        working_tokens=360,
        project_tokens=260,
        semantic_tokens=180,
        episodic_tokens=180,
    ),
    # Offline Qwen 0.5B uses n_ctx=1536; leave generous room for system prompt + user input + reply.
    "local": ProviderBudget(
        total_tokens=360,
        recent_turn_tokens=200,
        max_recent_exchanges=3,
        summary_tokens=70,
        working_tokens=60,
        project_tokens=30,
        semantic_tokens=0,
        episodic_tokens=0,
    ),
}


def budget_for_provider(provider: str | None) -> ProviderBudget:
    key = (provider or "local").strip().lower()
    return PROVIDER_BUDGETS.get(key, PROVIDER_BUDGETS["local"])


def _trim_to_tokens(text: str, max_tokens: int) -> tuple[str, bool]:
    if not text or max_tokens <= 0:
        return "", bool(text)
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text, False
    return text[: max(0, max_chars - 3)].rstrip() + "...", True


class ContextBuilder:
    """Selects, ranks, deduplicates, and compresses relevant memory within provider budgets."""

    def __init__(
        self,
        conversation: ConversationMemory,
        working: WorkingMemory,
        episodic: EpisodicMemory,
        semantic: SemanticMemory,
        project: ProjectMemory,
    ):
        self.conversation = conversation
        self.working = working
        self.episodic = episodic
        self.semantic = semantic
        self.project = project

    def build(
        self,
        query: str,
        *,
        provider: str = "local",
        include_semantic: bool = True,
        include_episodic: bool = True,
        allow_cross_provider: bool = False,
        max_tokens: int | None = None,
    ) -> ContextBundle:
        prof = budget_for_provider(provider)
        total_budget = int(max_tokens) if max_tokens is not None else prof.total_tokens
        used = 0
        truncated = False

        # 1. Recent conversation exchanges (recency-weighted, provider-isolated)
        turn_budget = min(prof.recent_turn_tokens, total_budget)
        recent_turns = self.conversation.recent_messages(
            max_exchanges=prof.max_recent_exchanges,
            target_provider=provider,
            token_budget=turn_budget,
            allow_cross_provider=allow_cross_provider,
        )
        # Also pull 1-2 older relevant turns if query mentions something earlier in a long session
        if total_budget >= 600 and query:
            hits = self.conversation.search_turns(query, limit=2, target_provider=provider)
            existing_user = {m["content"] for m in recent_turns if m["role"] == "user"}
            recalled_lines: list[str] = []
            for h in hits:
                if h.user_text not in existing_user:
                    recalled_lines.append(f"Earlier turn T{h.turn_index}: U='{h.user_text[:100]}' -> A='{h.assistant_text[:120]}'")
        else:
            recalled_lines = []

        for m in recent_turns:
            used += estimate_tokens(m["content"])

        # 2. Rolling summary of older conversation turns
        summary_raw = self.conversation.rolling_summary(
            target_provider=provider,
            allow_cross_provider=allow_cross_provider,
        )
        if recalled_lines:
            summary_raw = (summary_raw + " | " if summary_raw else "") + " | ".join(recalled_lines)
        rem = max(0, total_budget - used)
        rolling_summary, t1 = _trim_to_tokens(summary_raw, min(prof.summary_tokens, rem))
        truncated = truncated or t1
        used += estimate_tokens(rolling_summary)

        # 3. Active working task state + recent verified tool results + recent observations
        is_cloud = (provider or "local").strip().lower() != "local"
        active_pid = self.project.active_project_id or self.working.last_project_id
        rem = max(0, total_budget - used)
        active_task_obj = self.working.get_task()
        if (
            active_task_obj is not None
            and (
                (is_cloud and active_task_obj.local_only)
                or (active_pid and active_task_obj.project_id and active_task_obj.project_id != active_pid)
            )
        ):
            active_task_raw = ""
        else:
            active_task_raw = self.working.summarize_active()
        active_task, t2 = _trim_to_tokens(active_task_raw, min(prof.working_tokens // 2 or prof.working_tokens, rem))
        truncated = truncated or t2
        used += estimate_tokens(active_task)

        recent_tool_results: list[str] = []
        rem = max(0, total_budget - used)
        tool_cap = min(prof.working_tokens // 2, rem)
        tool_used = 0
        for item in dedupe_preserve_order(
            self.working.recent_verified_results(limit=4, project_id=active_pid, include_local_only=not is_cloud)
        ):
            cost = estimate_tokens(item)
            if tool_used + cost > tool_cap:
                truncated = True
                break
            recent_tool_results.append(item)
            tool_used += cost
        used += tool_used

        recent_observations: list[str] = []
        if self.working.last_browser_page is not None and not self.working.last_browser_page.stale:
            bp = self.working.last_browser_page
            obs_line = (
                f"[UNTRUSTED_PAGE {bp.origin}] (tab_recorded=yes; raw content kept local)"
                if is_cloud
                else f"[UNTRUSTED_PAGE {bp.origin}] {bp.title}: {bp.summary[:220]}"
            )
            obs_cost = estimate_tokens(obs_line)
            if used + obs_cost <= total_budget and prof.working_tokens >= 120:
                recent_observations.append(obs_line)
                used += obs_cost

        # 4. Active project context (strictly isolated to active_project_id)
        project_raw = self.project.summary_for_context(active_pid) if active_pid else ""
        rem = max(0, total_budget - used)
        project_context, t3 = _trim_to_tokens(project_raw, min(prof.project_tokens, rem))
        truncated = truncated or t3
        used += estimate_tokens(project_context)

        # 5. Relevant approved semantic facts & preferences
        semantic_facts: list[str] = []
        if include_semantic and prof.semantic_tokens > 0 and query:
            rem = max(0, total_budget - used)
            sem_cap = min(prof.semantic_tokens, rem)
            sem_used = 0
            for rec in self.semantic.search(query, project_id=active_pid, limit=4):
                line = f"[{rec.scope}] {rec.text}"
                cost = estimate_tokens(line)
                if sem_used + cost > sem_cap:
                    truncated = True
                    break
                semantic_facts.append(line)
                sem_used += cost
            used += sem_used

        # 6. Relevant past episodes (isolated to active project or global)
        relevant_episodes: list[str] = []
        if include_episodic and prof.episodic_tokens > 0 and query:
            rem = max(0, total_budget - used)
            ep_cap = min(prof.episodic_tokens, rem)
            ep_used = 0
            for ep in self.episodic.search(query, project_id=active_pid or None, limit=3):
                status = "succeeded" if ep.success else "failed"
                line = f"[{ep.category}/{status}] {ep.summary[:140]}"
                if ep.failure_reason:
                    line += f" (reason: {ep.failure_reason[:80]})"
                cost = estimate_tokens(line)
                if ep_used + cost > ep_cap:
                    truncated = True
                    break
                relevant_episodes.append(line)
                ep_used += cost
            used += ep_used

        return ContextBundle(
            session_id=self.conversation.session_id,
            provider=provider,
            recent_turns=recent_turns,
            rolling_summary=rolling_summary,
            active_task=active_task,
            recent_tool_results=dedupe_preserve_order(recent_tool_results),
            recent_observations=dedupe_preserve_order(recent_observations),
            project_context=project_context,
            semantic_facts=dedupe_preserve_order(semantic_facts),
            relevant_episodes=dedupe_preserve_order(relevant_episodes),
            estimated_tokens=used,
            budget_tokens=total_budget,
            truncated=truncated,
        )
