"""Centralized Context Engineering Layer for GWEN's LLM requests (Phase 4.8.5+).

Actively constructs structured, relevant, privacy-filtered, token-budgeted context
for every applicable LLM call (conversation, tool selection, goal/compound/project
planning, failure diagnosis, recovery planning, follow-up interpretation, and task
continuation) and exposes a clean reusable API for Phase 4.9's reasoning agent.

Hard privacy & data-boundary invariants:
- Never silently transmits raw files, raw browser DOM, raw screen observations,
  raw build logs, credentials, or private local-only memories to cloud providers.
- Uses sanitized structured summaries, opaque labels, and explicitly permitted metadata.
- Filters stale observations, resolves contradictory preferences/corrections in favor
  of the latest authoritative statement, and strips prompt-injection directives.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
import time
from typing import Any, TYPE_CHECKING

from memory.privacy import (
    contains_secret,
    dedupe_preserve_order,
    estimate_tokens,
    redact_secrets,
    sanitize_for_storage,
    sanitize_untrusted,
)

if TYPE_CHECKING:
    from memory.manager import MemoryManager

_STALE_OBSERVATION_TTL = 120.0
_STALE_BROWSER_TTL = 600.0
_WIN_USER_PATH_RE = re.compile(r"(?i)[A-Za-z]:\\Users\\[^\\/\s\"']+(?:\\[^\s\"']*)*")
_ABS_PATH_RE = re.compile(r"(?i)\b[A-Za-z]:\\[^\s\"',;)]+")


class LLMTaskKind(str, Enum):
    CONVERSATION = "conversation"
    TOOL_SELECTION = "tool_selection"
    GOAL_PLANNING = "goal_planning"
    COMPOUND_PLANNING = "compound_planning"
    PROJECT_PLANNING = "project_planning"
    FAILURE_DIAGNOSIS = "failure_diagnosis"
    RECOVERY_PLANNING = "recovery_planning"
    FOLLOWUP_INTERPRETATION = "followup_interpretation"
    TASK_CONTINUATION = "task_continuation"


@dataclass(frozen=True)
class ContextPolicy:
    """Task- and provider-specific token budget and cloud data-boundary policy."""

    total_tokens: int
    history_tokens: int
    max_exchanges: int
    summary_tokens: int
    task_tokens: int
    results_tokens: int
    failures_tokens: int
    observations_tokens: int
    project_tokens: int
    preferences_tokens: int
    tools_tokens: int
    constraints_tokens: int
    include_history: bool = True
    include_observations: bool = True
    include_preferences: bool = True
    include_episodes: bool = True
    opaque_only_for_cloud: bool = True


def policy_for(task_kind: LLMTaskKind, provider: str | None) -> ContextPolicy:
    """Return dynamic token budget and filtering policy for (task_kind, provider)."""
    is_local = (provider or "local").strip().lower() == "local"

    if is_local:
        if task_kind in (
            LLMTaskKind.GOAL_PLANNING,
            LLMTaskKind.COMPOUND_PLANNING,
            LLMTaskKind.PROJECT_PLANNING,
            LLMTaskKind.RECOVERY_PLANNING,
        ):
            return ContextPolicy(
                total_tokens=180,
                history_tokens=0,
                max_exchanges=0,
                summary_tokens=0,
                task_tokens=45,
                results_tokens=30,
                failures_tokens=35,
                observations_tokens=0,
                project_tokens=30,
                preferences_tokens=20,
                tools_tokens=0,
                constraints_tokens=20,
                include_history=False,
                include_observations=False,
                include_preferences=True,
                include_episodes=(task_kind == LLMTaskKind.RECOVERY_PLANNING),
            )
        return ContextPolicy(
            total_tokens=340,
            history_tokens=160,
            max_exchanges=3,
            summary_tokens=50,
            task_tokens=50,
            results_tokens=40,
            failures_tokens=20,
            observations_tokens=0,
            project_tokens=20,
            preferences_tokens=0,
            tools_tokens=0,
            constraints_tokens=0,
            include_history=True,
            include_observations=False,
            include_preferences=False,
            include_episodes=False,
        )

    # Cloud providers (Groq GPT-OSS 120B, OpenRouter DeepSeek V4.1 Flash, Direct DeepSeek)
    if task_kind in (LLMTaskKind.GOAL_PLANNING, LLMTaskKind.COMPOUND_PLANNING, LLMTaskKind.PROJECT_PLANNING):
        return ContextPolicy(
            total_tokens=440,
            history_tokens=0,
            max_exchanges=0,
            summary_tokens=80,
            task_tokens=90,
            results_tokens=60,
            failures_tokens=45,
            observations_tokens=35,
            project_tokens=50,
            preferences_tokens=30,
            tools_tokens=0,
            constraints_tokens=50,
            include_history=False,
            include_observations=True,
            include_preferences=True,
            include_episodes=False,
        )
    if task_kind == LLMTaskKind.RECOVERY_PLANNING:
        return ContextPolicy(
            total_tokens=340,
            history_tokens=0,
            max_exchanges=0,
            summary_tokens=0,
            task_tokens=80,
            results_tokens=60,
            failures_tokens=90,
            observations_tokens=30,
            project_tokens=35,
            preferences_tokens=15,
            tools_tokens=0,
            constraints_tokens=30,
            include_history=False,
            include_observations=True,
            include_preferences=False,
            include_episodes=True,
        )
    if task_kind == LLMTaskKind.FAILURE_DIAGNOSIS:
        return ContextPolicy(
            total_tokens=1600,
            history_tokens=360,
            max_exchanges=4,
            summary_tokens=160,
            task_tokens=220,
            results_tokens=220,
            failures_tokens=300,
            observations_tokens=80,
            project_tokens=140,
            preferences_tokens=40,
            tools_tokens=40,
            constraints_tokens=40,
            include_history=True,
            include_observations=True,
            include_preferences=True,
            include_episodes=True,
        )
    # CONVERSATION, TOOL_SELECTION, FOLLOWUP_INTERPRETATION, TASK_CONTINUATION
    return ContextPolicy(
        total_tokens=2400,
        history_tokens=960,
        max_exchanges=10,
        summary_tokens=240,
        task_tokens=240,
        results_tokens=220,
        failures_tokens=160,
        observations_tokens=100,
        project_tokens=160,
        preferences_tokens=120,
        tools_tokens=120,
        constraints_tokens=80,
        include_history=True,
        include_observations=True,
        include_preferences=True,
        include_episodes=True,
    )


def _cloud_opaque(text: str, *, is_cloud: bool, max_chars: int = 240) -> str:
    """Scrub secrets, prompt injection, and raw local file paths before cloud transmission."""
    cleaned = sanitize_untrusted(text, max_chars=max_chars)
    if is_cloud:
        cleaned = _WIN_USER_PATH_RE.sub("<local_path>", cleaned)
        cleaned = _ABS_PATH_RE.sub("<local_path>", cleaned)
    return cleaned.strip()


def _trim_tokens(text: str, max_tokens: int) -> tuple[str, bool]:
    if not text or max_tokens <= 0:
        return "", bool(text)
    limit = max_tokens * 4
    if len(text) <= limit:
        return text, False
    return text[: max(0, limit - 3)].rstrip() + "...", True


def _trim_list_to_tokens(items: list[str], max_tokens: int) -> tuple[list[str], bool]:
    if not items or max_tokens <= 0:
        return [], bool(items)
    out: list[str] = []
    used = 0
    truncated = False
    for item in items:
        cost = estimate_tokens(item)
        if used + cost > max_tokens:
            truncated = True
            break
        out.append(item)
        used += cost
    return out, truncated


def _query_terms(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "that", "this", "with", "from", "have", "what", "when",
        "where", "which", "about", "into", "your", "please", "gwen", "hey", "can",
        "you", "did", "was", "were", "are", "how", "why", "then", "also",
    }
    return {w for w in re.findall(r"[a-z0-9_]{2,}", (text or "").lower()) if w not in stop}


def _is_preference_cloud_safe(rec) -> bool:
    """Never silently send private local-only facts.dpapi entries or secrets to cloud providers."""
    if getattr(rec, "source", "") == "facts.dpapi":
        return False
    if contains_secret(getattr(rec, "text", "")) or contains_secret(getattr(rec, "value", "")):
        return False
    # Only transmit non-sensitive operational preferences (IDE, build, app/workflow preferences)
    return getattr(rec, "kind", "") in ("app_preference", "preference")


@dataclass
class EngineeredContext:
    """Structured 12-dimension context package produced by ContextEngineer."""

    task_kind: LLMTaskKind
    provider: str
    user_request: str
    original_objective: str = ""
    conversation_history: list[dict[str, str]] = field(default_factory=list)
    rolling_summary: str = ""
    active_task_state: str = ""
    completed_actions: list[str] = field(default_factory=list)
    pending_actions: list[str] = field(default_factory=list)
    verified_tool_results: list[str] = field(default_factory=list)
    failed_attempts: list[str] = field(default_factory=list)
    environmental_observations: list[str] = field(default_factory=list)
    project_info: str = ""
    approved_preferences: list[str] = field(default_factory=list)
    available_tools: list[str] = field(default_factory=list)
    execution_constraints: list[str] = field(default_factory=list)
    estimated_tokens: int = 0
    budget_tokens: int = 0
    dropped_sections: list[str] = field(default_factory=list)
    contradictions_resolved: int = 0
    stale_filtered: int = 0

    def render_system_context(self) -> str:
        """Render concise structured context for conversational, tool, diagnosis, or Phase 4.9 LLM calls."""
        blocks: list[str] = []
        if self.original_objective and self.original_objective.casefold() != self.user_request.casefold():
            blocks.append(f"Original objective: {self.original_objective}")
        if self.rolling_summary:
            blocks.append(f"Earlier conversation summary: {self.rolling_summary}")
        if self.active_task_state:
            blocks.append(f"Active task state: {self.active_task_state}")
        if self.completed_actions:
            blocks.append("Verified completed actions:\n- " + "\n- ".join(self.completed_actions))
        if self.pending_actions:
            blocks.append("Pending actions:\n- " + "\n- ".join(self.pending_actions))
        if self.verified_tool_results:
            blocks.append("Verified tool results:\n- " + "\n- ".join(self.verified_tool_results))
        if self.failed_attempts:
            blocks.append("Previous failed/unverified attempts:\n- " + "\n- ".join(self.failed_attempts))
        if self.environmental_observations:
            blocks.append(
                "Sanitized environmental context (opaque summaries only; revalidate before acting):\n- "
                + "\n- ".join(self.environmental_observations)
            )
        if self.project_info:
            blocks.append(f"Active project metadata: {self.project_info}")
        if self.approved_preferences:
            blocks.append("Approved preferences:\n- " + "\n- ".join(self.approved_preferences))
        if self.available_tools:
            blocks.append("Available tools: " + ", ".join(self.available_tools))
        if self.execution_constraints:
            blocks.append("Execution constraints & permissions: " + "; ".join(self.execution_constraints))
        return "\n\n".join(blocks)

    def render_planner_context(self) -> str:
        """Compact, opaque single-block context safe for bounded JSON planner workers."""
        parts: list[str] = []
        if self.original_objective and self.original_objective.casefold() != self.user_request.casefold():
            parts.append(f"Objective={self.original_objective}")
        if self.active_task_state:
            parts.append(f"Task={self.active_task_state}")
        if self.completed_actions:
            parts.append("Done=" + "; ".join(self.completed_actions[:3]))
        if self.pending_actions:
            parts.append("Pending=" + "; ".join(self.pending_actions[:3]))
        if self.failed_attempts:
            parts.append("Failed=" + "; ".join(self.failed_attempts[:3]))
        if self.environmental_observations:
            parts.append("Env=" + "; ".join(self.environmental_observations[:3]))
        if self.project_info:
            parts.append(f"Project={self.project_info}")
        if self.approved_preferences:
            parts.append("Prefs=" + "; ".join(self.approved_preferences[:2]))
        if self.execution_constraints:
            parts.append("Constraints=" + "; ".join(self.execution_constraints[:4]))
        if not parts:
            return ""
        return "Context (sanitized metadata only; never invent disallowed tools): " + " | ".join(parts)

    def to_prompt_messages(self) -> list[dict[str, str]]:
        return list(self.conversation_history)


class ContextEngineer:
    """Centralized Context Engineering Layer shared by all GWEN LLM paths and Phase 4.9."""

    def __init__(self, manager: MemoryManager):
        self.manager = manager

    def _default_constraints(self) -> list[str]:
        constraints = [
            "max_steps=8",
            "max_revisions=2",
            "no_arbitrary_shell",
            "verify_after_acting",
            "consequential_requires_approval",
        ]
        try:
            import autonomous_agent as aa
            mode = aa.get_mode().value.upper()
            if mode == "OBSERVE":
                constraints.insert(0, "execution_mode=OBSERVE (READ-ONLY: all mutating tools and builds are FORBIDDEN)")
            else:
                constraints.insert(0, f"execution_mode={mode}")
        except Exception:
            pass
        return constraints

    def _resolve_preferences(
        self,
        query: str,
        *,
        active_pid: str,
        is_cloud: bool,
        limit: int = 4,
    ) -> tuple[list[str], int]:
        """Select relevant, non-contradictory preferences (project > session > global)."""
        candidates = self.manager.semantic.list_all(include_legacy=not is_cloud)
        # Group by preference key to resolve contradictions cleanly in favor of narrowest/newest scope
        scope_rank = {f"project:{active_pid}": 3, "session": 2, "global": 1}
        by_key: dict[str, Any] = {}
        contradictions = 0
        for rec in candidates:
            if is_cloud and not _is_preference_cloud_safe(rec):
                continue
            if rec.scope.startswith("project:") and rec.scope != f"project:{active_pid}":
                continue
            key = rec.key or rec.memory_id
            prev = by_key.get(key)
            if prev is not None:
                contradictions += 1
                prev_score = (scope_rank.get(prev.scope, 0), prev.updated_at)
                cur_score = (scope_rank.get(rec.scope, 0), rec.updated_at)
                if cur_score > prev_score:
                    by_key[key] = rec
            else:
                by_key[key] = rec

        q_terms = _query_terms(query)
        scored: list[tuple[float, str]] = []
        for rec in by_key.values():
            hay = f"{rec.kind} {rec.key} {rec.value} {rec.text}".lower()
            overlap = sum(1 for t in q_terms if t in hay)
            is_project_scoped = rec.scope == f"project:{active_pid}" and bool(active_pid)
            if overlap > 0 or is_project_scoped or rec.kind == "app_preference":
                score = overlap * 2.0 + (1.5 if is_project_scoped else 0.5)
                label = _cloud_opaque(f"{rec.key}={rec.value} ({rec.scope})", is_cloud=is_cloud, max_chars=120)
                if label:
                    scored.append((score, label))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return dedupe_preserve_order([txt for _, txt in scored[:limit]]), contradictions

    def _collect_observations(self, *, is_cloud: bool, active_pid: str) -> tuple[list[str], int]:
        """Collect non-stale, opaque environmental state. Never sends raw DOM or screen captures to cloud."""
        obs: list[str] = []
        stale_count = 0
        now_mono = time.monotonic()
        now_wall = time.time()

        # 1. Recent verified app / media targets (10-min freshness window)
        if self.manager.working.last_app:
            app, ts = self.manager.working.last_app
            if now_mono - ts <= _STALE_BROWSER_TTL:
                obs.append(f"recent_app={app}")
            else:
                stale_count += 1
        if self.manager.working.last_media:
            media_app, ts = self.manager.working.last_media
            if now_mono - ts <= _STALE_BROWSER_TTL:
                obs.append(f"recent_media={media_app}")
            else:
                stale_count += 1

        # 2. Browser target: opaque metadata only on cloud (origin/freshness, NEVER raw page body!)
        bp = self.manager.working.last_browser_page
        if bp is not None:
            if bp.stale or (now_wall - bp.observed_at) > _STALE_BROWSER_TTL:
                stale_count += 1
            else:
                if is_cloud:
                    obs.append(f"active_browser_origin={bp.origin} (tab_recorded=yes; raw content kept local)")
                else:
                    obs.append(f"active_browser_page={bp.origin} ({bp.title[:60]})")

        # 3. Last saved/opened file: filename only on cloud (no local directory paths)
        if self.manager.working.last_file:
            from pathlib import Path
            fname = Path(self.manager.working.last_file).name
            obs.append(f"recent_file={fname}")

        # 4. Working task observations (fresh <= 120s only, never raw screen captures to cloud)
        task = self.manager.working.get_task()
        if task is not None and (not active_pid or task.project_id in ("", active_pid)):
            for entry in task.observations[-5:]:
                age = now_wall - float(entry.get("timestamp", 0.0))
                if age > _STALE_OBSERVATION_TTL:
                    stale_count += 1
                    continue
                src = str(entry.get("source", ""))
                if is_cloud and (
                    task.local_only
                    or bool(entry.get("untrusted"))
                    or src in (
                        "vision",
                        "winrt_ocr",
                        "ufo_uia",
                        "chrome_dom",
                        "browser",
                        "raw_screen",
                        "clipboard",
                        "file",
                        "memory",
                        "git_diff",
                        "build_log",
                    )
                ):
                    # Keep local-only, untrusted, and raw screen/DOM/file observations strictly local on cloud
                    obs.append(f"local_observation_available(source={src}, verified={bool(entry.get('verified'))})")
                elif entry.get("verified"):
                    summary = _cloud_opaque(str(entry.get("summary", "")), is_cloud=is_cloud, max_chars=120)
                    if summary:
                        obs.append(f"[{src}] {summary}")

        return dedupe_preserve_order(obs), stale_count

    def build(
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
        """Construct a relevance-ranked, privacy-filtered, token-budgeted EngineeredContext."""
        prov = (provider or "local").strip().lower()
        is_cloud = prov != "local"
        policy = policy_for(task_kind, prov)
        total_budget = int(max_tokens) if max_tokens is not None else policy.total_tokens
        used = 0
        dropped: list[str] = []

        clean_req = sanitize_for_storage(user_request, max_chars=800)
        active_pid = self.manager.project.active_project_id or self.manager.working.last_project_id

        # Active task (strictly isolated to active_pid to prevent cross-project leakage)
        task = self.manager.working.get_task()
        if task is not None and active_pid and task.project_id and task.project_id != active_pid:
            task = None

        # 2. Original objective
        obj_raw = original_objective or (task.objective if task is not None else "")
        obj_text = _cloud_opaque(obj_raw, is_cloud=is_cloud, max_chars=220) if obj_raw else ""
        used += estimate_tokens(obj_text)

        # 12. Execution constraints & permissions (always high priority)
        raw_constraints = list(constraints) if constraints is not None else self._default_constraints()
        if task is not None and task.constraints:
            raw_constraints.extend(task.constraints)
        exec_constraints, c_trunc = _trim_list_to_tokens(
            dedupe_preserve_order(raw_constraints),
            min(policy.constraints_tokens, max(0, total_budget - used)),
        )
        if c_trunc:
            dropped.append("constraints_trimmed")
        used += sum(estimate_tokens(x) for x in exec_constraints)

        # 11. Available tools & compact schema hints
        tool_list, t_trunc = _trim_list_to_tokens(
            dedupe_preserve_order(available_tools or []),
            min(policy.tools_tokens, max(0, total_budget - used)),
        )
        if t_trunc:
            dropped.append("tools_trimmed")
        used += sum(estimate_tokens(x) for x in tool_list)

        # 4 & 5. Active task state, verified completed actions, pending actions
        active_task_state = ""
        completed_actions: list[str] = []
        pending_actions: list[str] = []
        if task is not None and policy.task_tokens > 0:
            if is_cloud and task.local_only:
                # Never transmit local-only browser/OCR/clipboard/memory/diff content to cloud!
                state_raw = f"status={task.status.value}; verified={task.verified}; local_only=True (details kept local)"
                active_task_state, _ = _trim_tokens(state_raw, min(policy.task_tokens, max(0, total_budget - used)))
                used += estimate_tokens(active_task_state)
            else:
                state_raw = f"status={task.status.value}; verified={task.verified}"
                if task.final_outcome:
                    state_raw += "; outcome=" + _cloud_opaque(task.final_outcome, is_cloud=is_cloud, max_chars=160)
                active_task_state, _ = _trim_tokens(state_raw, min(policy.task_tokens // 2 or policy.task_tokens, max(0, total_budget - used)))
                used += estimate_tokens(active_task_state)

                comp_raw = [
                    _cloud_opaque(f"{s.label} -> {s.detail[:90]}", is_cloud=is_cloud, max_chars=140)
                    for s in task.completed_steps[-5:]
                    if s.verified and not (is_cloud and s.local_only)
                ]
                completed_actions, _ = _trim_list_to_tokens(
                    dedupe_preserve_order(comp_raw),
                    min(policy.task_tokens // 2, max(0, total_budget - used)),
                )
                used += sum(estimate_tokens(x) for x in completed_actions)

                pend_raw = [
                    _cloud_opaque(s.label, is_cloud=is_cloud, max_chars=100)
                    for s in task.pending_steps[:5]
                    if not (is_cloud and s.local_only)
                ]
                pending_actions, _ = _trim_list_to_tokens(
                    dedupe_preserve_order(pend_raw),
                    min(policy.task_tokens // 2, max(0, total_budget - used)),
                )
                used += sum(estimate_tokens(x) for x in pending_actions)

        # 7. Previous failed attempts (and relevant failure episodes for diagnosis/recovery)
        failed_raw: list[str] = []
        if task is not None and not (is_cloud and task.local_only):
            for s in task.failed_steps[-4:]:
                if is_cloud and s.local_only:
                    continue
                failed_raw.append(
                    _cloud_opaque(f"{s.label} [{s.status}]: {s.detail[:120]}", is_cloud=is_cloud, max_chars=160)
                )
            for d in task.diagnostics[:4]:
                # Structured diagnostic metadata only (never raw build logs)
                loc = f"line {d.line}" if d.line else d.kind
                failed_raw.append(
                    _cloud_opaque(f"#{d.index} ({d.kind}, {loc}, repairable={d.repairable}): {d.summary[:120]}", is_cloud=is_cloud, max_chars=160)
                )
        if policy.include_episodes and policy.failures_tokens > 0:
            for ep in self.manager.episodic.search(clean_req, project_id=active_pid or None, limit=3):
                status = "succeeded" if ep.success else "failed"
                line = f"past_{ep.category} ({status}): {ep.summary[:110]}"
                if ep.failure_reason:
                    line += f" — {ep.failure_reason[:80]}"
                failed_raw.append(_cloud_opaque(line, is_cloud=is_cloud, max_chars=170))
        failed_attempts, f_trunc = _trim_list_to_tokens(
            dedupe_preserve_order(failed_raw),
            min(policy.failures_tokens, max(0, total_budget - used)),
        )
        if f_trunc:
            dropped.append("failures_trimmed")
        used += sum(estimate_tokens(x) for x in failed_attempts)

        # 6. Verified tool results (deduplicated, isolated to active_pid, never local_only on cloud)
        results_raw = [
            _cloud_opaque(item, is_cloud=is_cloud, max_chars=160)
            for item in self.manager.working.recent_verified_results(
                limit=5, project_id=active_pid, include_local_only=not is_cloud
            )
        ]
        verified_results, r_trunc = _trim_list_to_tokens(
            dedupe_preserve_order(results_raw),
            min(policy.results_tokens, max(0, total_budget - used)),
        )
        if r_trunc:
            dropped.append("results_trimmed")
        used += sum(estimate_tokens(x) for x in verified_results)

        # 9. Applicable project information (opaque structured summary, never local file paths/source on cloud)
        project_info = ""
        if active_pid and policy.project_tokens > 0:
            proj = self.manager.project.get(active_pid)
            if proj is not None:
                p_parts = [f"name={proj.name}", f"build={proj.build_system or 'unknown'}"]
                if proj.framework:
                    p_parts.append(f"framework={proj.framework}")
                if proj.preferred_ide:
                    p_parts.append(f"preferred_ide={proj.preferred_ide}")
                if proj.repo_branch:
                    p_parts.append(f"branch={proj.repo_branch}")
                if proj.last_build_ok is not None:
                    bstat = "PASSED" if proj.last_build_ok else f"FAILED({len(proj.last_diagnostics)} issues)"
                    p_parts.append(f"last_build={bstat}")
                if proj.last_diagnostics and not failed_attempts:
                    p_parts.append(
                        "issues=" + "; ".join(f"#{d.index} {d.kind}" for d in proj.last_diagnostics[:4])
                    )
                proj_str = _cloud_opaque(", ".join(p_parts), is_cloud=is_cloud, max_chars=360)
                project_info, p_trunc = _trim_tokens(proj_str, min(policy.project_tokens, max(0, total_budget - used)))
                if p_trunc:
                    dropped.append("project_trimmed")
                used += estimate_tokens(project_info)

        # 8. Environmental observations (stale-filtered & cloud-opaque)
        env_obs: list[str] = []
        stale_filtered = 0
        if policy.include_observations and policy.observations_tokens > 0:
            raw_obs, stale_filtered = self._collect_observations(is_cloud=is_cloud, active_pid=active_pid)
            env_obs, o_trunc = _trim_list_to_tokens(raw_obs, min(policy.observations_tokens, max(0, total_budget - used)))
            if o_trunc:
                dropped.append("observations_trimmed")
            used += sum(estimate_tokens(x) for x in env_obs)

        # 10. Approved preferences (contradiction-resolved, cloud-filtered)
        approved_prefs: list[str] = []
        contradictions_resolved = 0
        if policy.include_preferences and policy.preferences_tokens > 0:
            raw_prefs, contradictions_resolved = self._resolve_preferences(
                clean_req, active_pid=active_pid, is_cloud=is_cloud, limit=4
            )
            approved_prefs, pr_trunc = _trim_list_to_tokens(
                raw_prefs, min(policy.preferences_tokens, max(0, total_budget - used))
            )
            if pr_trunc:
                dropped.append("preferences_trimmed")
            used += sum(estimate_tokens(x) for x in approved_prefs)

        # 3. Relevant conversation history + rolling summary (provider-isolated & relevance-ranked)
        conv_history: list[dict[str, str]] = []
        rolling_summary = ""
        if policy.include_history and policy.history_tokens > 0:
            rem_hist = min(policy.history_tokens, max(0, total_budget - used))
            conv_history = self.manager.conversation.recent_messages(
                max_exchanges=policy.max_exchanges,
                target_provider=prov,
                token_budget=rem_hist,
                allow_cross_provider=allow_cross_provider,
            )
            for m in conv_history:
                used += estimate_tokens(m["content"])

        if policy.summary_tokens > 0:
            sum_raw = self.manager.conversation.rolling_summary(
                target_provider=prov,
                allow_cross_provider=allow_cross_provider,
            )
            # Surface 1-2 older high-relevance turns (including user corrections) not already in conv_history
            if is_cloud and clean_req:
                existing_u = {m["content"] for m in conv_history if m["role"] == "user"}
                hits = self.manager.conversation.search_turns(clean_req, limit=2, target_provider=prov)
                recalled = [
                    _cloud_opaque(f"T{h.turn_index}: U='{h.user_text[:80]}' -> A='{h.assistant_text[:90]}'", is_cloud=is_cloud, max_chars=190)
                    for h in hits
                    if h.user_text not in existing_u
                ]
                if recalled:
                    sum_raw = (sum_raw + " | " if sum_raw else "") + " | ".join(recalled)
            if sum_raw:
                sum_clean = _cloud_opaque(sum_raw, is_cloud=is_cloud, max_chars=policy.summary_tokens * 4)
                rolling_summary, s_trunc = _trim_tokens(
                    sum_clean, min(policy.summary_tokens, max(0, total_budget - used))
                )
                if s_trunc:
                    dropped.append("summary_trimmed")
                used += estimate_tokens(rolling_summary)

        return EngineeredContext(
            task_kind=task_kind,
            provider=prov,
            user_request=clean_req,
            original_objective=obj_text,
            conversation_history=conv_history,
            rolling_summary=rolling_summary,
            active_task_state=active_task_state,
            completed_actions=completed_actions,
            pending_actions=pending_actions,
            verified_tool_results=verified_results,
            failed_attempts=failed_attempts,
            environmental_observations=env_obs,
            project_info=project_info,
            approved_preferences=approved_prefs,
            available_tools=tool_list,
            execution_constraints=exec_constraints,
            estimated_tokens=used,
            budget_tokens=total_budget,
            dropped_sections=dropped,
            contradictions_resolved=contradictions_resolved,
            stale_filtered=stale_filtered,
        )
