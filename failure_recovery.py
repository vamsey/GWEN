"""Phase 4.9.5 evidence-based failure classification and safe replanning guards.

Classifies execution failures from observed adapter errors/exceptions and enforces
strict replay-safety invariants:
  - Never replay a step whose mutating write may already have completed
    (timeouts, unverified writes, readback mismatches, mid-write disconnects,
    or target drift after dispatch).
  - Permit prerequisite insertion + retry ONLY on confirmed pre-write absence
    (MISSING_PREREQUISITE) and at most once per prerequisite per run.
  - Preserve strictly independent unexecuted steps (separate OS resource and
    no dependency on the failed step) when continuing with a revised plan.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import re
from typing import Any, Iterable


class FailureCategory(str, Enum):
    CANCELLED = "cancelled"
    REFUSAL = "refusal"
    DISCONNECTED = "disconnected"
    TIMEOUT = "timeout"
    UNCERTAIN_WRITE = "uncertain_write"
    MISSING_PREREQUISITE = "missing_prerequisite"
    TARGET_DRIFT = "target_drift"
    READBACK_MISMATCH = "readback_mismatch"
    UNRECOVERABLE = "unrecoverable"


@dataclass(frozen=True)
class FailureAssessment:
    category: FailureCategory
    write_outcome_uncertain: bool
    may_retry_step: bool
    may_insert_prerequisite: bool
    may_continue_independent: bool
    reason: str


_CANCEL_RE = re.compile(r"\b(?:stopped|cancelled|canceled|aborted|interrupted)\b", re.I)
_REFUSAL_RE = re.compile(
    r"\b(?:observe mode|permission denied|denied|access is denied|blocked|restricted|"
    r"sensitive|private|incognito|captcha|requires premium|refused|not permitted|"
    r"unauthorized|forbidden|read-only|cannot execute automatically)\b",
    re.I,
)
_TIMEOUT_RE = re.compile(r"\b(?:timed out|timeout|deadline reached|deadline exceeded)\b", re.I)
_DISCONNECT_RE = re.compile(
    r"\b(?:isn't connected|not connected|disconnected|connection reset|connection refused|"
    r"isn't linked|not linked|please reconnect|choose connect|network error|unreachable|"
    r"rate limit|429|503|502|504|service unavailable|bridge off)\b",
    re.I,
)
_DRIFT_RE = re.compile(
    r"\b(?:tab changed|window changed|active tab changed|redirected|different host|"
    r"origin mismatch|stale|binding|moved|no longer active|focus lost|minimized)\b",
    re.I,
)
_MISSING_PREREQ_RE = re.compile(
    r"(?:isn't open|not open|not running|don't see an open|couldn't find a matching window|"
    r"no matching window|no mixer session|no audio session|hasn't played anything yet|"
    r"window not found|no active spotify device)",
    re.I,
)
_UNCERTAIN_RE = re.compile(
    r"\b(?:could not verify|couldn't verify|was not verified|unverified|did not verify|"
    r"could not confirm|uncertain)\b",
    re.I,
)
_MISMATCH_RE = re.compile(
    r"\b(?:mismatch|still at|wrong track|wrong item|did not change|didn't mute|didn't unmute|"
    r"expected .+ got)\b",
    re.I,
)


def step_signature(tool: str, args: dict[str, Any] | None = None, label: str = "") -> str:
    """Stable canonical signature for replay & duplicate-write protection."""
    payload = json.dumps(args or {}, sort_keys=True, ensure_ascii=True, default=str)
    if tool == "desktop" and label:
        return f"{tool}:{label.strip().lower()}:{payload}"
    return f"{tool}:{payload}"


def step_resource(tool: str, args: dict[str, Any] | None = None, label: str = "") -> str:
    """Identify the primary OS/app resource touched by a step."""
    a = args or {}
    if tool in {"store_spotify", "spotify_play", "spotify_playlists"}:
        return "spotify"
    if tool in {"desktop", "desktop_app"}:
        app = str(a.get("app") or "").strip().lower()
        if not app and label:
            parts = label.strip().lower().split(None, 1)
            app = parts[1] if len(parts) > 1 else parts[0]
        return app or "desktop"
    if tool in {"window_action", "mixer", "app_volume"}:
        return str(a.get("app") or a.get("name") or "window").strip().lower()
    if tool in {"tab", "ensure_youtube", "chrome_tabs", "chrome_tabs_list", "chrome_tab",
                "chrome_video", "chrome_youtube_tab", "youtube_search_play", "chrome_read_page"}:
        return "chrome"
    if tool in {"media", "media_control"}:
        return str(a.get("app") or "media").strip().lower()
    if tool in {"volume", "system_volume"}:
        return "system_volume"
    if tool in {"timer", "timer_start", "list_timers", "timer_list"}:
        return "timer"
    if tool in {"theme", "theme_set"}:
        return "theme"
    if tool in {"dev_project", "project"}:
        return "project"
    if tool in {"clock", "system_info", "system_status", "system_stats", "get_datetime"}:
        return "system_info"
    if tool in {"recall", "list_memories", "recall_memory"}:
        return "memory"
    return tool


def classify_failure(
    tool: str,
    report: str,
    *,
    read_only: bool = False,
    exc: BaseException | None = None,
) -> FailureAssessment:
    """Classify a failure from adapter output / exception with strict write-safety rules."""
    text = (report or "").strip()
    low = text.lower()

    if isinstance(exc, InterruptedError) or _CANCEL_RE.search(low):
        return FailureAssessment(
            category=FailureCategory.CANCELLED,
            write_outcome_uncertain=not read_only,
            may_retry_step=False,
            may_insert_prerequisite=False,
            may_continue_independent=False,
            reason="Execution was cancelled or stopped.",
        )

    if isinstance(exc, PermissionError) or _REFUSAL_RE.search(low):
        # Observe mode / user refusal must stop; OS permission denial on one app may still allow unrelated safe steps
        stop_all = "observe mode" in low
        return FailureAssessment(
            category=FailureCategory.REFUSAL,
            write_outcome_uncertain=False,
            may_retry_step=False,
            may_insert_prerequisite=False,
            may_continue_independent=not stop_all,
            reason="Action was refused or denied by policy/permissions.",
        )

    if isinstance(exc, TimeoutError) or _TIMEOUT_RE.search(low):
        # A timed-out write may have already taken effect -> NEVER replay it!
        return FailureAssessment(
            category=FailureCategory.TIMEOUT,
            write_outcome_uncertain=not read_only,
            may_retry_step=False,
            may_insert_prerequisite=False,
            may_continue_independent=True,
            reason="Action timed out; write outcome is uncertain so it will not be replayed.",
        )

    if _DRIFT_RE.search(low):
        return FailureAssessment(
            category=FailureCategory.TARGET_DRIFT,
            write_outcome_uncertain=not read_only,
            may_retry_step=False,
            may_insert_prerequisite=False,
            may_continue_independent=True,
            reason="Target window or browser tab changed during execution.",
        )

    if _MISSING_PREREQ_RE.search(low):
        # Adapter confirmed target absence BEFORE executing the write -> safe prerequisite eligible
        return FailureAssessment(
            category=FailureCategory.MISSING_PREREQUISITE,
            write_outcome_uncertain=False,
            may_retry_step=True,
            may_insert_prerequisite=True,
            may_continue_independent=True,
            reason="Required target application or session is not currently open.",
        )

    if isinstance(exc, ConnectionError) or _DISCONNECT_RE.search(low):
        # Disconnection before or during call: never blindly replay writes, but independent local work can continue
        chrome_disconnected = "chrome extension isn't connected" in low
        return FailureAssessment(
            category=FailureCategory.DISCONNECTED,
            write_outcome_uncertain=not read_only and not chrome_disconnected,
            may_retry_step=False,
            may_insert_prerequisite=chrome_disconnected,
            may_continue_independent=True,
            reason="Target integration or bridge is disconnected.",
        )

    if _UNCERTAIN_RE.search(low):
        return FailureAssessment(
            category=FailureCategory.UNCERTAIN_WRITE,
            write_outcome_uncertain=not read_only,
            may_retry_step=False,
            may_insert_prerequisite=False,
            may_continue_independent=True,
            reason="Action outcome could not be verified; refusing to replay write.",
        )

    if _MISMATCH_RE.search(low):
        return FailureAssessment(
            category=FailureCategory.READBACK_MISMATCH,
            write_outcome_uncertain=not read_only,
            may_retry_step=False,
            may_insert_prerequisite=False,
            may_continue_independent=True,
            reason="Post-action readback did not match expected state; refusing to replay write.",
        )

    # Unexpected exception or unclassified failure on a mutating step is treated fail-closed as uncertain write!
    return FailureAssessment(
        category=FailureCategory.UNCERTAIN_WRITE if not read_only else FailureCategory.UNRECOVERABLE,
        write_outcome_uncertain=not read_only,
        may_retry_step=False,
        may_insert_prerequisite=False,
        may_continue_independent=True,
        reason=text[:180] or "Step failed with an unrecoverable or uncertain outcome.",
    )


def is_step_independent(
    failed_tool: str,
    failed_args: dict[str, Any] | None,
    failed_label: str,
    candidate_tool: str,
    candidate_args: dict[str, Any] | None,
    candidate_label: str,
    *,
    failed_id: str = "",
    candidate_deps: Iterable[str] = (),
    explicit_independent: bool | None = None,
) -> bool:
    """Determine if an unexecuted candidate step is strictly independent of a failed step."""
    if failed_id and failed_id in set(candidate_deps):
        return False
    if candidate_deps:
        # Dependent on something else in the chain; only independent if caller explicitly detached it
        return False

    f_res = step_resource(failed_tool, failed_args, failed_label)
    c_res = step_resource(candidate_tool, candidate_args, candidate_label)
    if f_res == c_res:
        return False
    if "media" in (f_res, c_res) and any(r in ("spotify", "chrome", "media") for r in (f_res, c_res)):
        return False

    if explicit_independent is True:
        return True

    # Safe standalone system/utility/read-only/launch operations on a completely distinct resource
    if candidate_tool in {
        "clock", "timer", "timer_start", "list_timers", "timer_list",
        "system_stats", "system_status", "system_info", "get_datetime",
        "theme", "theme_set",
    }:
        return True
    if candidate_tool in {"volume", "system_volume"} and (candidate_args or {}).get("action") in {"set", "get", "mute", "unmute"}:
        return True
    if candidate_tool == "desktop" and candidate_label.startswith(("open ", "check ", "list ")):
        return True
    if candidate_tool == "desktop_app" and (candidate_args or {}).get("action") in {"open", "check", "list"}:
        return True
    return False


def filter_safe_revision(
    proposed_steps: list[Any],
    *,
    completed_write_sigs: set[str],
    uncertain_write_sigs: set[str],
    failed_sig: str,
    assessment: FailureAssessment,
    sig_fn,
    read_only_fn,
) -> list[Any]:
    """Deterministically enforce never-replay-uncertain-write on any proposed revision."""
    if assessment.category == FailureCategory.CANCELLED:
        return []
    safe: list[Any] = []
    seen_new_writes: set[str] = set()
    for step in proposed_steps:
        ro = bool(read_only_fn(step))
        sig = sig_fn(step)
        if not ro:
            # Never replay any already-completed write
            if sig in completed_write_sigs:
                continue
            # Never replay any write whose outcome was uncertain (timeout, unverified, drift, mismatch)
            if sig in uncertain_write_sigs:
                continue
            # Only permit retrying the failed step itself if failure proved pre-write absence
            if sig == failed_sig and not assessment.may_retry_step:
                continue
            # Never emit duplicate mutating steps in one revision
            if sig in seen_new_writes:
                continue
            seen_new_writes.add(sig)
        safe.append(step)
    return safe
