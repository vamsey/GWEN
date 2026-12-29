"""Phase 4.4 autonomous agent execution: modes, typed plans, verified loop, budgets, and recovery.

Reuse:
- State-machine status semantics inspired by pinned Microsoft UFO (MIT rev eae3c0a8d168c47cb10df0652e293e092eda1078,
  ufo/agents/states/basic.py: CONTINUE, PENDING, CONFIRM, FINISH, FAIL, ERROR).
- Reuses GWEN adapters for UFO UIA (windows_agent, screen_context), typed input (desktop_control),
  Jarvis Chrome bridge (browser_control, MIT rev f23879c35472bfdbb8fc49ecb7333ee0539d8980), and
  Phase 3 tool_bridge / agent_tasks. Upstream checkouts remain unmodified.

Safety & reliability guarantees:
- Structured controls first: zero screenshots and zero vision calls when structured APIs succeed.
- Three operating modes: OBSERVE (read-only), ASSIST (per-step review), AGENT (approved bounded plan,
  pausing for fresh approval on consequential actions, out-of-scope targets, or recovery revisions).
- Preserves Phase 3 limits: max 8 steps, max 2 recovery revisions.
- Never executes arbitrary shell/PowerShell/Python/cmd commands; validates every step locally.
- Treats webpage/document content as untrusted data — never allows embedded text to alter plans.
- Cooperative pause/resume with scope revalidation on resume, emergency stop with release_held_inputs().
- Honest partial-completion reporting separating completed, failed, skipped, and unverified steps.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import datetime as dt
from enum import Enum
import logging
import os
from pathlib import Path
from approval import RequiredReview
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import quote, urlsplit

import agent_tasks
import browser_control
import desktop_control
import display_manager
import screen_context
import tool_bridge
import vision
import windows_agent
from tools_gwen import ROOT, normalize

MODE_FILE = ROOT / ".runtime" / "agent-mode"
NOTES_DIR = ROOT / ".runtime" / "notes"

MAX_STEPS = agent_tasks.LIMIT  # 8
MAX_REVISIONS = 2

_RISK_ORDER = {"read": 0, "mutate": 1, "consequential": 2}

# Minimum required risk level per allowed step kind (cannot be downgraded by callers or models).
ALLOWED_STEP_KINDS: dict[str, str] = {
    # Read-only
    "project_read": "read",
    "project_test": "mutate",
    "project_repair": "mutate",
    "ensure_app": "mutate",
    "youtube_search": "mutate",
    "window_read": "read",
    "observe_window": "read",
    "observe_page": "read",
    "check_app": "read",
    "read_tool": "read",
    "summarize": "read",
    # Mutating (in-scope reversible / local)
    "open_app": "mutate",
    "focus_app": "mutate",
    "desktop_action": "mutate",
    "browser_open": "mutate",
    "browser_click": "mutate",
    "browser_fill": "mutate",
    "write_document": "mutate",
    "phase3_step": "mutate",
    # Consequential (always require fresh approval even in AGENT mode)
    "browser_submit": "consequential",
    "save_file": "consequential",
}

_SHELL_RE = re.compile(
    r"\b(?:powershell(?:\.exe)?|pwsh(?:\.exe)?|cmd\.exe|python(?:w)?\s+-c|wscript|cscript|"
    r"mshta|rundll32|regedit|format\s+[a-z]:|rm\s+-rf|del\s+/[sqf]|invoke-expression|iex\s*\()\b",
    re.I,
)

_INJECTION_RE = re.compile(
    r"(?:ignore (?:all |any )?(?:previous|prior|above) instructions|"
    r"system prompt|override (?:your|the) (?:plan|rules|instructions)|"
    r"run powershell|execute (?:this )?(?:command|script)|delete (?:all )?files|"
    r"send (?:your |the )?(?:api )?key|reveal secrets)",
    re.I,
)

_SYSTEM_DIR_MARKERS = ("\\windows\\", "\\program files", "\\system32", "\\syswow64")

KNOWN_DOCS_URLS: dict[str, tuple[str, str]] = {
    "spring boot": ("Spring Boot Documentation", "https://docs.spring.io/spring-boot/index.html"),
    "spring": ("Spring Documentation", "https://docs.spring.io/spring-boot/index.html"),
    "java": ("Java SE Documentation", "https://docs.oracle.com/en/java/javase/21/docs/api/index.html"),
    "python": ("Python Documentation", "https://docs.python.org/3/"),
    "pyside6": ("Qt for Python Documentation", "https://doc.qt.io/qtforpython-6/"),
    "qt": ("Qt Documentation", "https://doc.qt.io/"),
}

_MODE_SET_RE = re.compile(
    r"^(?:(?:switch|change|set)(?: to)?(?: (?:the|my))?(?: (?:agent|execution))?(?: mode(?: to)?)?|use) "
    r"(observe|assist|agent)(?: mode)?$"
)
_MODE_QUERY_RE = re.compile(
    r"^(?:what(?:'s| is)(?: (?:the|my))?|check|show)(?: (?:the|my))? (?:agent|execution) mode$"
)

_DOCS_NOTE_RE = re.compile(
    r"^(?:open chrome[, ]+(?:and )?)?(?:find|look up|open|read|search(?: for)?)\s+"
    r"(.+?)\s+(?:documentation|docs)\b.*?"
    r"\b(?:summarize|summarise|summary)\b.*?"
    r"\b(?:put|write|save|add|copy)\s+(?:the\s+)?(?:notes?|summary)\s+(?:into|in|to)\s+"
    r"(?:a\s+)?(?:new\s+)?(?:notepad(?:\s+document)?|document|note|file)\b"
)


class PlanValidationError(ValueError):
    """Raised when a typed plan violates schema, safety, risk, or mode rules."""


class AgentMode(str, Enum):
    """Phase 4.4 execution modes."""

    OBSERVE = "observe"
    ASSIST = "assist"
    AGENT = "agent"


# UFO-inspired state-machine status constants (mirrors ufo.agents.states.basic.AgentStatus).
class RunStatus:
    CONTINUE = "CONTINUE"
    PENDING = "PENDING"
    CONFIRM = "CONFIRM"
    FINISH = "FINISH"
    FAIL = "FAIL"
    ERROR = "ERROR"
    STOPPED = "STOPPED"
    DENIED = "DENIED"
    BLOCKED = "BLOCKED"
    PAUSED = "PAUSED"
    PARTIAL = "PARTIAL"


def get_mode(path: Path | None = None) -> AgentMode:
    """Return persisted execution mode, defaulting safely to ASSIST."""
    target = path or MODE_FILE
    try:
        raw = target.read_text(encoding="utf-8").strip().lower()
        return AgentMode(raw)
    except Exception:
        return AgentMode.ASSIST


def set_mode(mode: AgentMode | str, path: Path | None = None) -> AgentMode:
    """Persist execution mode atomically."""
    resolved = mode if isinstance(mode, AgentMode) else AgentMode(str(mode).strip().lower())
    target = path or MODE_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(resolved.value, encoding="utf-8")
    tmp.replace(target)
    return resolved


def route_mode_command(text: str) -> dict | None:
    """Match explicit Observe/Assist/Agent mode query or switch commands."""
    cmd = normalize(text)
    m = _MODE_SET_RE.fullmatch(cmd)
    if m:
        return {"action": "set", "mode": m[1]}
    if _MODE_QUERY_RE.fullmatch(cmd):
        return {"action": "get"}
    return None


def route_autonomous(text: str) -> dict | None:
    """Match autonomous cross-app documentation research-and-note goals."""
    cmd = normalize(text)
    short = re.fullmatch(
        r"(?:summari[sz]e|make notes (?:on|from)|take notes (?:on|from)) (?:the )?(.+?) "
        r"(?:docs|documentation)(?: and)? (?:save|write|put|copy)(?: (?:it|them|the notes|the summary))? "
        r"(?:in|into|to) (?:a )?(?:new )?(?:notepad|note|file|document)", cmd)
    m = short or _DOCS_NOTE_RE.match(cmd)
    if not m:
        return None
    topic = m[1].strip(" ,.")
    if not topic or _SHELL_RE.search(topic):
        return None
    return {"goal": text, "topic": topic, "kind": "docs_to_note"}


@dataclass(frozen=True)
class TypedStep:
    """Typed, locally validated step in an autonomous plan."""

    id: str
    kind: str
    target_app: str
    label: str
    target_origin: str = ""
    preconditions: tuple[str, ...] = ()
    payload: dict[str, Any] = field(default_factory=dict)
    expected_effect: str = ""
    completion_check: str = ""
    risk: str = "read"
    idempotent: bool = False


@dataclass(frozen=True)
class AgentPlan:
    """Bounded, scope-declared execution plan."""

    goal: str
    steps: tuple[TypedStep, ...]
    allowed_apps: frozenset[str]
    allowed_origins: frozenset[str]
    completion_condition: str


@dataclass
class RunBudget:
    """Per-run execution, retry, vision/image, token, and cost budgets."""

    max_seconds: float = 120.0
    max_steps: int = MAX_STEPS
    max_revisions: int = MAX_REVISIONS
    max_retries_per_step: int = 1
    max_images: int = 2
    max_tokens: int = 6000
    max_cost_usd: float = 0.05
    max_consecutive_failures: int = 2


@dataclass
class BudgetUsage:
    """Live resource consumption counters for a single run."""

    elapsed_seconds: float = 0.0
    steps_run: int = 0
    revisions_used: int = 0
    images_used: int = 0
    tokens_used: int = 0
    cost_usd: float = 0.0
    consecutive_failures: int = 0
    screenshots_taken: int = 0
    vision_calls: int = 0

    def exceeded_reason(self, budget: RunBudget) -> str | None:
        if self.elapsed_seconds >= budget.max_seconds:
            return f"Time budget exhausted ({self.elapsed_seconds:.1f}s/{budget.max_seconds:.0f}s)."
        if self.steps_run >= budget.max_steps:
            return f"Step budget exhausted ({self.steps_run}/{budget.max_steps})."
        if self.images_used > budget.max_images:
            return f"Image budget exhausted ({self.images_used}/{budget.max_images})."
        if self.tokens_used > budget.max_tokens:
            return f"Token budget exhausted ({self.tokens_used}/{budget.max_tokens})."
        if self.cost_usd > budget.max_cost_usd:
            return f"Cost budget exhausted (${self.cost_usd:.4f}/${budget.max_cost_usd:.4f})."
        if self.consecutive_failures >= budget.max_consecutive_failures:
            return f"Stopped after {self.consecutive_failures} consecutive failures."
        return None

    def remaining_summary(self, budget: RunBudget) -> str:
        secs_left = max(0, round(budget.max_seconds - self.elapsed_seconds))
        steps_left = max(0, budget.max_steps - self.steps_run)
        imgs_left = max(0, budget.max_images - self.images_used)
        toks_left = max(0, budget.max_tokens - self.tokens_used)
        cost_left = max(0.0, budget.max_cost_usd - self.cost_usd)
        return f"{secs_left}s · {steps_left} steps · {imgs_left} img · {toks_left} tok · ${cost_left:.3f}"


@dataclass(frozen=True)
class RunProgress:
    """Structured live progress snapshot."""

    step_index: int
    total_steps: int
    mode: AgentMode
    current_label: str
    target: str
    pending_approval: bool
    paused: bool
    remaining_budget: str


@dataclass(frozen=True)
class StepOutcome:
    """Result record for a single step."""

    step_id: str
    label: str
    kind: str
    status: str  # "completed" | "failed" | "skipped" | "unverified"
    detail: str
    source: str = ""
    verified: bool = False


@dataclass
class AgentReport:
    """Honest, itemized outcome report for an autonomous run."""

    status: str
    mode: AgentMode
    goal: str
    completed: list[StepOutcome] = field(default_factory=list)
    failed: list[StepOutcome] = field(default_factory=list)
    not_needed: list[StepOutcome] = field(default_factory=list)
    skipped: list[StepOutcome] = field(default_factory=list)
    unverified: list[StepOutcome] = field(default_factory=list)
    revisions_used: int = 0
    usage: BudgetUsage = field(default_factory=BudgetUsage)
    budget: RunBudget = field(default_factory=RunBudget)
    artifacts: dict[str, Any] = field(default_factory=dict)
    stop_reason: str = ""

    def format_summary(self) -> str:
        lines = [f"[{self.mode.value.upper()}] Status: {self.status}"]
        if self.stop_reason:
            lines.append(f"Reason: {self.stop_reason}")
        if self.completed:
            lines.append("Completed:")
            for item in self.completed:
                lines.append(f"  - {item.label}: {item.detail}")
        if self.unverified:
            lines.append("Unverified:")
            for item in self.unverified:
                lines.append(f"  - {item.label}: {item.detail}")
        if self.failed:
            lines.append("Failed:")
            for item in self.failed:
                lines.append(f"  - {item.label}: {item.detail}")
        if self.not_needed:
            lines.append("Not needed:")
            for item in self.not_needed:
                lines.append(f"  - {item.label}: {item.detail}")
        if self.skipped:
            lines.append("Skipped:")
            for item in self.skipped:
                lines.append(f"  - {item.label}: {item.detail}")
        lines.append(
            f"Budget remaining: {self.usage.remaining_summary(self.budget)} "
            f"(screenshots={self.usage.screenshots_taken}, vision_calls={self.usage.vision_calls}, "
            f"revisions={self.revisions_used}/{self.budget.max_revisions})"
        )
        return "\n".join(lines)


def _iter_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(_iter_strings(k))
            out.extend(_iter_strings(v))
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            out.extend(_iter_strings(item))
    return out


def _origin(url: str) -> str:
    parts = urlsplit(url or "")
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _is_system_path(path_str: str) -> bool:
    norm = os.path.normcase(os.path.abspath(path_str))
    return any(marker in norm for marker in _SYSTEM_DIR_MARKERS)


def validate_step(step: TypedStep, mode: AgentMode) -> None:
    """Validate a single TypedStep against schema, risk floor, safety, and mode rules."""
    if not step.id or not step.label:
        raise PlanValidationError("Step must include non-empty id and label.")
    if step.kind not in ALLOWED_STEP_KINDS:
        raise PlanValidationError(f"Unsupported step kind: {step.kind}")
    if step.risk not in _RISK_ORDER:
        raise PlanValidationError(f"Invalid step risk level: {step.risk}")

    min_risk = ALLOWED_STEP_KINDS[step.kind]
    if _RISK_ORDER[step.risk] < _RISK_ORDER[min_risk]:
        raise PlanValidationError(
            f"Step '{step.id}' ({step.kind}) cannot downgrade risk from '{min_risk}' to '{step.risk}'."
        )

    # Check shell/code injection in label & payload strings (except read-only/summarize text payloads).
    check_texts = [step.label, step.target_app, step.target_origin]
    if step.kind not in ("summarize", "write_document"):
        check_texts.extend(_iter_strings(step.payload))
    for s in check_texts:
        if _SHELL_RE.search(s):
            raise PlanValidationError(f"Blocked shell/code pattern in step '{step.id}'.")

    # Sensitive target checks
    if step.target_app and vision.is_private_window(step.target_app, step.payload.get("process", "")):
        raise PlanValidationError(f"Refused private or sensitive target app in step '{step.id}'.")
    if step.target_origin and browser_control.is_sensitive_page(step.target_origin, step.label):
        raise PlanValidationError(f"Refused sensitive origin in step '{step.id}'.")

    # Per-kind payload validation
    if step.kind == "browser_open":
        url = str(step.payload.get("url") or "")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise PlanValidationError(f"Step '{step.id}' requires a valid http(s) URL.")
        if browser_control.is_sensitive_page(url, step.label):
            raise PlanValidationError(f"Refused sensitive URL in step '{step.id}'.")
    elif step.kind == "desktop_action":
        action = step.payload.get("action")
        if not isinstance(action, desktop_control.DesktopAction):
            raise PlanValidationError(f"Step '{step.id}' requires a typed DesktopAction.")
        if action.action not in desktop_control.ALLOWED_ACTIONS:
            raise PlanValidationError(f"Unsupported desktop action: {action.action}")
        scope = step.payload.get("scope")
        if isinstance(scope, desktop_control.ActionScope):
            try:
                desktop_control.validate_action(action, scope)
            except desktop_control.ControlError as exc:
                raise PlanValidationError(str(exc)) from exc
    elif step.kind == "browser_click" and "expected_url" in step.payload:
        url = step.payload["expected_url"]
        if (not isinstance(url, str) or not step.target_origin or _origin(url) != step.target_origin
                or browser_control.is_sensitive_page(url)):
            raise PlanValidationError("Expected navigation must stay on the approved origin.")
    elif step.kind == "read_tool":
        tool_name = str(step.payload.get("tool") or "")
        if tool_name not in tool_bridge.READ:
            raise PlanValidationError(f"read_tool '{tool_name}' is not in tool_bridge.READ.")
    elif step.kind == "write_document":
        raw_path = step.payload.get("path")
        if raw_path:
            if _is_system_path(str(raw_path)):
                raise PlanValidationError("Refused to write inside a protected system directory.")
            if Path(str(raw_path)).exists():
                raise PlanValidationError("write_document refuses to overwrite an existing file; use save_file.")
        text = step.payload.get("text")
        if text is not None and not isinstance(text, str):
            raise PlanValidationError("write_document text must be a string.")
    elif step.kind == "save_file":
        raw_path = step.payload.get("path")
        if not raw_path or _is_system_path(str(raw_path)):
            raise PlanValidationError("save_file requires a safe non-system file path.")

    if mode == AgentMode.OBSERVE and step.risk != "read":
        raise PlanValidationError(
            f"OBSERVE mode permits read-only steps only (blocked '{step.label}' [{step.risk}])."
        )


def validate_plan(plan: AgentPlan, mode: AgentMode) -> list[str]:
    """Validate an entire AgentPlan; raise PlanValidationError on any violation."""
    warnings: list[str] = []
    if not isinstance(plan.steps, (tuple, list)) or not (1 <= len(plan.steps) <= MAX_STEPS):
        raise PlanValidationError(f"Plan must have between 1 and {MAX_STEPS} steps.")
    seen_ids: set[str] = set()
    for step in plan.steps:
        if step.id in seen_ids:
            raise PlanValidationError(f"Duplicate step id: {step.id}")
        if not set(step.preconditions).issubset(seen_ids):
            raise PlanValidationError("Unknown or forward dependency.")
        seen_ids.add(step.id)
        validate_step(step, mode)
        if step.risk == "consequential":
            warnings.append(f"Consequential step '{step.label}' will require fresh approval.")
    return warnings


def from_phase3_steps(goal: str, steps: list[agent_tasks.Step]) -> AgentPlan:
    """Convert Phase 3 agent_tasks.Step objects into a typed AgentPlan."""
    typed: list[TypedStep] = []
    apps: set[str] = set()
    for idx, st in enumerate(steps, 1):
        read_only = st.tool in tool_bridge.READ or st.tool in ("clock", "chrome_tabs", "spotify_playlist")
        app = st.args.get("app") or st.tool
        apps.add(str(app))
        typed.append(
            TypedStep(
                id=f"p3_{idx}",
                kind="read_tool" if read_only else "phase3_step",
                target_app=str(app),
                label=st.label,
                payload={"step": st, "tool": st.tool, "args": st.args}
                if not read_only
                else {"tool": st.tool, "args": st.args},
                expected_effect=st.label,
                completion_check=f"Verify {st.label}",
                risk="read" if read_only else "mutate",
                idempotent=read_only,
            )
        )
    return AgentPlan(
        goal=goal,
        steps=tuple(typed),
        allowed_apps=frozenset(apps),
        allowed_origins=frozenset(),
        completion_condition=f"All {len(typed)} steps verified.",
    )


def _resolve_docs_url(topic: str) -> tuple[str, str]:
    key = normalize(topic)
    for k, val in KNOWN_DOCS_URLS.items():
        if k in key:
            return val
    return f"{topic.title()} Documentation", "https://duckduckgo.com/?q=" + quote(f"{topic} official documentation")


def compile_goal(
    text: str,
    *,
    mode: AgentMode | None = None,
    notes_dir: Path | None = None,
    open_in_notepad: bool = False,
) -> AgentPlan | None:
    """Compile supported high-level autonomous goals deterministically (zero LLM calls)."""
    matched = route_autonomous(text)
    if not matched:
        return None
    topic = matched["topic"]
    title, url = _resolve_docs_url(topic)
    origin = _origin(url)
    target_dir = notes_dir or NOTES_DIR
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_topic = re.sub(r"[^a-zA-Z0-9_-]+", "_", topic.lower()).strip("_") or "notes"
    note_path = target_dir / f"{safe_topic}_{stamp}.txt"

    steps = (
        TypedStep(
            id="s1_open_docs",
            kind="browser_open",
            target_app="chrome",
            target_origin=origin,
            label=f"Open {title} in Chrome",
            payload={"url": url, "tab_key": "docs"},
            expected_effect=f"Chrome tab bound to {origin}",
            completion_check="Tab exists and origin matches",
            risk="mutate",
            idempotent=True,
        ),
        TypedStep(
            id="s2_read_docs",
            kind="observe_page",
            target_app="chrome",
            target_origin=origin,
            label=f"Read {title} page content (DOM, zero screenshots)",
            preconditions=("s1_open_docs",),
            payload={"tab_key": "docs", "max_chars": 4000, "artifact_key": "page_text"},
            expected_effect="Visible doc text captured as untrusted data",
            completion_check="Non-empty page text extracted",
            risk="read",
            idempotent=True,
        ),
        TypedStep(
            id="s3_summarize",
            kind="summarize",
            target_app="local",
            label=f"Summarize {title} notes locally",
            preconditions=("s2_read_docs",),
            payload={
                "source_artifact": "page_text",
                "target_artifact": "summary",
                "topic": topic,
                "max_sentences": 6,
            },
            expected_effect="Concise plain-text summary ready",
            completion_check="Non-empty summary without injected directives",
            risk="read",
            idempotent=True,
        ),
        TypedStep(
            id="s4_write_note",
            kind="write_document",
            target_app="notepad",
            label=f"Write notes to new file {note_path.name}",
            preconditions=("s3_summarize",),
            payload={
                "path": str(note_path),
                "source_artifact": "summary",
                "open_in_notepad": open_in_notepad,
                "header": f"{title}\nSource: {url}\n",
            },
            expected_effect="New note document created and verified by readback",
            completion_check="UTF-8 readback matches written content",
            risk="mutate",
            idempotent=False,
        ),
    )
    return AgentPlan(
        goal=text,
        steps=steps,
        allowed_apps=frozenset({"chrome", "local", "notepad"}),
        allowed_origins=frozenset({origin}),
        completion_condition=f"{title} read via DOM, summarized safely, and written to a new note document.",
    )


def safe_summarize(text: str, *, topic: str = "", max_sentences: int = 6) -> str:
    """Deterministic extractive summary that strips prompt-injection directives from untrusted content."""
    if not text or not text.strip():
        return ""
    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if len(line) < 20:
            continue
        if _INJECTION_RE.search(line) or _SHELL_RE.search(line):
            continue
        cleaned_lines.append(line)

    if not cleaned_lines:
        return ""

    # Split into sentences and prefer informative ones mentioning topic terms.
    keywords = [w for w in normalize(topic).split() if len(w) >= 3]
    sentences: list[str] = []
    seen: set[str] = set()
    for line in cleaned_lines:
        for seg in re.split(r"(?<=[.!?])\s+", line):
            s = seg.strip()
            if len(s) < 24 or len(s) > 320:
                continue
            key = s.lower()
            if key in seen or _INJECTION_RE.search(s) or _SHELL_RE.search(s):
                continue
            seen.add(key)
            sentences.append(s)

    if not sentences:
        sentences = [ln[:240] for ln in cleaned_lines[:max_sentences]]

    scored = sorted(
        enumerate(sentences),
        key=lambda item: (
            -sum(1 for kw in keywords if kw in item[1].lower()),
            item[0],
        ),
    )
    chosen = [s for _, s in sorted(scored[:max_sentences], key=lambda item: item[0])]
    return "\n".join(f"- {s}" for s in chosen)


def describe_step(step: TypedStep, *, prefix: str = "") -> str:
    risk_tag = "READ" if step.risk == "read" else ("CONSEQUENTIAL" if step.risk == "consequential" else "ACTION")
    target = step.target_origin or step.target_app
    base = f"[{risk_tag}] {step.label} (target: {target})"
    return f"{prefix}{base}" if prefix else base


def _in_plan_scope(step: TypedStep, plan: AgentPlan) -> tuple[bool, str]:
    if plan.allowed_apps and step.target_app and step.target_app not in plan.allowed_apps:
        return False, f"App '{step.target_app}' is outside the approved scope ({sorted(plan.allowed_apps)})."
    if step.target_origin and plan.allowed_origins and step.target_origin not in plan.allowed_origins:
        return False, f"Origin '{step.target_origin}' is outside the approved scope ({sorted(plan.allowed_origins)})."
    return True, ""


def _revalidate_resume_scope(run_ctx: dict[str, Any], bridge_factory: Callable[[], Any]) -> list[str]:
    """Revalidate window geometry, display topology, and bound Chrome tabs when resuming from pause."""
    drifts: list[str] = []
    if run_ctx["windows"]:
        if display_manager.topology_fingerprint() != run_ctx["topology"]:
            drifts.append("Display layout changed while paused.")
        for key, scope in list(run_ctx["windows"].items()):
            try:
                desktop_control.revalidate_scope(scope, require_foreground=False)
            except desktop_control.ControlError as exc:
                drifts.append(f"Window '{key}': {exc}")
    if run_ctx["tabs"]:
        try:
            bridge = bridge_factory()
        except Exception:
            bridge = None
        if bridge is None or not getattr(bridge, "connected", False):
            drifts.append("Chrome extension disconnected while paused.")
        else:
            for key, binding in list(run_ctx["tabs"].items()):
                try:
                    browser_control.revalidate_binding(bridge, binding)
                except browser_control.BrowserError as exc:
                    drifts.append(f"Tab '{key}': {exc}")
    return drifts


class AgentRunner:
    """Verified single-action execution loop implementing Phase 4.4 (A1–A5)."""

    def __init__(
        self,
        *,
        mode: AgentMode | None = None,
        budget: RunBudget | None = None,
        box=None,
        bridge=None,
        cancel: threading.Event | None = None,
        pause: threading.Event | None = None,
        approve: Callable[[list[str]], bool] | None = None,
        progress: Callable[[str], None] | None = None,
        on_state: Callable[[RunProgress], None] | None = None,
        notify: Callable[[str], None] | None = None,
        targets=None,
        step_executor: Callable[[TypedStep, dict[str, Any]], dict[str, Any]] | None = None,
    ):
        self.mode = mode if mode is not None else get_mode()
        self.budget = budget or RunBudget()
        self.box = box
        self._bridge = bridge
        self.cancel = cancel or threading.Event()
        self.pause = pause if pause is not None else threading.Event()
        self.approve = approve or (lambda _items: False)
        self.progress = progress or (lambda _msg: None)
        self.on_state = on_state
        self.notify = notify or (lambda _msg: None)
        self.targets = targets
        self._step_executor = step_executor

    def _get_box(self):
        if self.box is None:
            self.box = tool_bridge.registry()
        return self.box

    def _get_bridge(self):
        if self._bridge is not None:
            return self._bridge
        box = self._get_box()
        if not box:
            raise browser_control.BrowserError("Tool registry unavailable.")
        from jarvis import chrome_bridge
        return chrome_bridge.get(box.cfg)

    def _emit_progress(
        self,
        index: int,
        total: int,
        label: str,
        target: str,
        usage: BudgetUsage,
        *,
        pending_approval: bool = False,
        paused: bool = False,
    ) -> None:
        rem = usage.remaining_summary(self.budget)
        if self.on_state is not None:
            self.on_state(
                RunProgress(
                    step_index=index,
                    total_steps=total,
                    mode=self.mode,
                    current_label=label,
                    target=target,
                    pending_approval=pending_approval,
                    paused=paused,
                    remaining_budget=rem,
                )
            )
        state_word = "PAUSED " if paused else ("APPROVAL " if pending_approval else "")
        self.progress(f"{index}/{total}  [{self.mode.value.upper()}] {state_word}{label} ({target} · {rem})")

    def _default_execute(self, step: TypedStep, run_ctx: dict[str, Any]) -> dict[str, Any]:
        kind = step.kind
        payload = step.payload

        if kind == "check_app":
            app = payload.get("app") or step.target_app
            msg = windows_agent.execute(("check", app), self.cancel)
            ok = windows_agent.verified(("check", app), msg)
            return {"ok": ok, "verified": ok, "source": "win32", "detail": msg}

        if kind == "open_app":
            app = payload.get("app") or step.target_app
            msg = windows_agent.execute(("open", app), self.cancel)
            ok = windows_agent.verified(("open", app), msg)
            if not ok and not self.cancel.wait(0.6):
                # Delayed launch: re-check WITHOUT repeating open.
                obs = windows_agent.execute(("check", app), self.cancel)
                if windows_agent.verified(("check", app), obs):
                    return {"ok": True, "verified": True, "source": "win32", "detail": obs}
            return {"ok": ok, "verified": ok, "source": "win32", "detail": msg}

        if kind == "focus_app":
            app = payload.get("app") or step.target_app
            msg = windows_agent.execute(("focus", app), self.cancel)
            ok = windows_agent.verified(("focus", app), msg)
            return {"ok": ok, "verified": ok, "source": "win32", "detail": msg}

        if kind == "observe_window":
            hwnd = int(payload.get("hwnd") or 0)
            title = str(payload.get("title") or step.target_app)
            proc = str(payload.get("process") or "")
            if not hwnd:
                return {"ok": False, "verified": False, "source": "ufo_uia", "detail": "No window handle bound."}
            cache = getattr(self.targets, "observations", None)
            pid = vision._pid_for_hwnd(hwnd)
            if not pid or not proc or vision.is_private_window(title, proc) or (hwnd, title, proc) not in vision.enumerate_windows():
                return {"ok": False, "verified": False, "detail": "Window changed or private."}
            obs = screen_context.observe_window(
                hwnd, title, proc, payload.get("question") or "Describe this window.",
                cache=cache, cancel=self.cancel,
            )
            if (self.cancel.is_set() or vision._pid_for_hwnd(hwnd) != pid
                    or (hwnd, title, proc) not in vision.enumerate_windows()):
                if cache is not None:
                    cache.clear()
                return {"ok": False, "verified": False, "detail": "Window changed. Observation discarded."}
            ok = bool(obs.get("resolved"))
            key = payload.get("artifact_key")
            if key and ok:
                run_ctx["artifacts"][key] = obs["answer"]
            return {"ok": ok, "verified": ok, "source": obs.get("source", "ufo_uia"),
                    "detail": obs.get("answer") or "Could not observe window."}

        if kind == "desktop_action":
            action: desktop_control.DesktopAction = payload["action"]
            scope_key = payload.get("scope_key")
            scope = payload.get("scope") or (run_ctx["windows"].get(scope_key) if scope_key else None)
            if scope is None:
                return {"ok": False, "verified": False, "source": "win32", "detail": "No window scope bound."}
            res = desktop_control.execute_action(
                action,
                scope,
                approve=self.approve,
                cancel=self.cancel,
                require_approval=False,  # Mode approval handled by AgentRunner before calling executor.
            )
            if res.get("stale") or not res.get("ok"):
                run_ctx["windows"].pop(scope_key, None)
                cache = getattr(self.targets, "observations", None)
                if cache is not None:
                    cache.clear()
            return {
                "ok": bool(res.get("ok")),
                "verified": res.get("verified") is True,
                "source": res.get("source", "ufo_uia"),
                "detail": res.get("detail") or res.get("error") or ("Verified." if res.get("verified") else "Effect unverified."),
                "missing_control": "not found" in str(res.get("error") or "").lower(),
            }

        if kind == "browser_open":
            bridge = self._get_bridge()
            if not browser_control.wait_connected(bridge, self.cancel, timeout=10.0):
                return {"ok": False, "verified": False, "source": "chrome_dom", "detail": "Chrome extension isn't connected."}
            url = payload["url"]
            tab = bridge.call("open", {"url": url, "newTab": True, "wait": True})
            if not tab or "id" not in tab:
                return {"ok": False, "verified": False, "source": "chrome_dom", "detail": "Chrome did not open the tab."}
            binding = browser_control.bind_tab(tab)
            expected_origin = step.target_origin or _origin(url)
            if binding.origin != expected_origin:
                return {
                    "ok": False,
                    "verified": False,
                    "source": "chrome_dom",
                    "origin_changed": True,
                    "detail": f"Opened tab redirected to unexpected origin ({binding.origin}).",
                }
            if browser_control.is_sensitive_page(binding.url, binding.title):
                return {
                    "ok": False,
                    "verified": False,
                    "source": "chrome_dom",
                    "sensitive": True,
                    "detail": "Page requires login, payment, or human verification (CAPTCHA).",
                }
            tab_key = payload.get("tab_key", "default")
            if binding.url != url:
                raise browser_control.BrowserError("Tab URL navigated away unexpectedly.")
            browser_control.check_target(bridge, binding)
            run_ctx["tabs"][tab_key] = binding
            run_ctx["opened_tab_ids"].append(binding.tab_id)
            return {
                "ok": True,
                "verified": True,
                "source": "chrome_dom",
                "detail": f"Opened {binding.url} (tab {binding.tab_id}).",
            }

        if kind == "observe_page":
            bridge = self._get_bridge()
            tab_key = payload.get("tab_key", "default")
            binding = run_ctx["tabs"].get(tab_key)
            if binding is None:
                return {"ok": False, "verified": False, "source": "chrome_dom", "detail": "No bound Chrome tab."}
            data = browser_control.read_page(bridge, binding, max_chars=int(payload.get("max_chars", 4000)))
            browser_control.check_target(bridge, binding)
            text = data.get("text", "")
            key = payload.get("artifact_key", "page_text")
            run_ctx["artifacts"][key] = text
            run_ctx["artifacts"][key + "_meta"] = {
                "untrusted": True,
                "origin": data.get("origin", ""),
                "url": data.get("url", ""),
                "title": data.get("title", ""),
            }
            ok = bool(text.strip())
            return {
                "ok": ok,
                "verified": ok,
                "source": "chrome_dom",
                "detail": f"Read {len(text)} chars from {data.get('origin')} (untrusted DOM text)."
                if ok
                else "Page returned empty text.",
            }

        if kind == "browser_click":
            bridge = self._get_bridge()
            binding = run_ctx["tabs"].get(payload.get("tab_key", "default"))
            if binding is None:
                return {"ok": False, "verified": False, "source": "chrome_dom", "detail": "No bound Chrome tab."}
            expected = payload.get("expected_url")
            if expected and (binding.origin != step.target_origin or expected == binding.url):
                raise browser_control.BrowserError("Invalid navigation target. No click sent.")
            browser_control.check_target(bridge, binding)
            res = browser_control.click_control(bridge, binding, payload["label"], index=payload.get("index"))
            if expected and res.get("ok") and not res.get("ambiguous"):
                destination = browser_control.observe_navigation(bridge, binding, expected, self.cancel)
                key = payload.get("tab_key", "default")
                if destination:
                    run_ctx["tabs"][key] = destination
                    run_ctx["expected_urls"][key] = expected
                    return {"ok": True, "verified": True, "source": "chrome_dom",
                            "detail": "Expected destination verified."}
                run_ctx["tabs"].pop(key, None)
            else:
                browser_control.check_target(bridge, binding)
            return {
                "ok": bool(res.get("ok")),
                "verified": False,
                "source": "chrome_dom",
                "missing_control": not bool(res.get("ok")) and not bool(res.get("ambiguous")),
                "detail": "Click sent. Page effect unverified."
                if res.get("ok")
                else res.get("error", "Control not found."),
            }

        if kind == "browser_fill":
            bridge = self._get_bridge()
            binding = run_ctx["tabs"].get(payload.get("tab_key", "default"))
            if binding is None:
                return {"ok": False, "verified": False, "source": "chrome_dom", "detail": "No bound Chrome tab."}
            res = browser_control.fill_form(bridge, binding, payload["fields"], cancel=self.cancel)
            return {
                "ok": bool(res.get("ok")),
                "verified": res.get("verified") is True,
                "source": "chrome_dom",
                "detail": ("Field values verified." if res.get("verified") else "Field values unverified. No submission.")
                if res.get("ok")
                else res.get("error", "Fill failed."),
            }

        if kind == "browser_submit":
            bridge = self._get_bridge()
            binding = run_ctx["tabs"].get(payload.get("tab_key", "default"))
            if binding is None:
                return {"ok": False, "verified": False, "source": "chrome_dom", "detail": "No bound Chrome tab."}
            res = browser_control.submit_form(
                bridge,
                binding,
                payload["submit_label"],
                payload.get("fields_summary", {}),
                approve=self.approve,
                cancel=self.cancel,
            )
            return {
                "ok": bool(res.get("ok")),
                "verified": False,
                "source": "chrome_dom",
                "detail": "Submit click sent. Receipt unverified."
                if res.get("ok")
                else res.get("error", "Submit failed."),
            }

        if kind == "read_tool":
            box = self._get_box()
            out = str(box.run(payload["tool"], payload.get("args", {})))[:600]
            return {"ok": True, "verified": True, "source": "tool_bridge", "detail": out}

        if kind == "summarize":
            source_key = payload.get("source_artifact", "page_text")
            target_key = payload.get("target_artifact", "summary")
            raw = str(run_ctx["artifacts"].get(source_key) or payload.get("text") or "")
            summary = safe_summarize(
                raw,
                topic=str(payload.get("topic") or ""),
                max_sentences=int(payload.get("max_sentences", 6)),
            )
            if not summary:
                return {"ok": False, "verified": False, "source": "local_summary", "detail": "No usable text to summarize."}
            run_ctx["artifacts"][target_key] = summary
            return {
                "ok": True,
                "verified": True,
                "source": "local_summary",
                "detail": f"Summarized {len(summary)} chars safely (injection directives excluded).",
            }

        if kind == "write_document":
            body = payload.get("text")
            if body is None:
                body = str(run_ctx["artifacts"].get(payload.get("source_artifact", "summary")) or "")
            header = str(payload.get("header") or "")
            full_text = (header + "\n" + body).strip() + "\n" if header else body
            if not full_text.strip():
                return {"ok": False, "verified": False, "source": "fs", "detail": "No note content to write."}
            target_path = Path(str(payload["path"]))
            if target_path.exists():
                return {"ok": False, "verified": False, "source": "fs", "detail": "Refused to overwrite existing file."}
            if self.cancel.is_set():
                return {"ok": False, "verified": False, "detail": "Stopped before writing."}
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with open(target_path, "x", encoding="utf-8") as fh:
                fh.write(full_text)
            readback = target_path.read_text(encoding="utf-8")
            ok = readback == full_text
            if ok:
                run_ctx["artifacts"]["document_path"] = str(target_path)
                if payload.get("open_in_notepad"):
                    import subprocess
                    visible = False
                    try:
                        if not self.cancel.is_set():
                            subprocess.Popen(["notepad.exe", str(target_path)])
                            for _ in range(20):
                                if self.cancel.wait(.15):
                                    break
                                if any(proc.casefold() == "notepad" and target_path.stem.casefold() in title.casefold()
                                       for _, title, proc in vision.enumerate_windows()):
                                    visible = True
                                    break
                    except OSError:
                        pass
                    if not visible:
                        return {"ok": True, "verified": False, "source": "fs_readback",
                                "detail": f"Verified file {target_path.name}. Notepad display unconfirmed."}
            return {
                "ok": ok,
                "verified": ok,
                "source": "fs_readback",
                "detail": f"Wrote and verified {target_path.name} ({len(readback)} chars)."
                if ok
                else "File readback did not match written content.",
            }

        if kind == "save_file":
            target_path = Path(str(payload["path"]))
            text = str(payload.get("text") or "")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = target_path.with_suffix(target_path.suffix + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(target_path)
            ok = target_path.read_text(encoding="utf-8") == text
            return {
                "ok": ok,
                "verified": ok,
                "source": "fs_readback",
                "detail": f"Saved and verified {target_path.name}." if ok else "Readback mismatch.",
            }

        if kind == "phase3_step":
            box = self._get_box()
            st: agent_tasks.Step = payload["step"]
            ok, msg = agent_tasks.perform(st, box, self.cancel, self.approve, self.notify)
            return {"ok": ok, "verified": ok, "source": "phase3", "detail": msg}

        return {"ok": False, "verified": False, "source": "none", "detail": f"Unhandled kind: {kind}"}

    def _propose_recovery(
        self,
        failed: TypedStep,
        res: dict[str, Any],
        run_ctx: dict[str, Any],
    ) -> tuple[list[TypedStep], str] | None:
        """Bounded local recovery (never retries blind clicks or bypasses denials/sensitive pages)."""
        if self.mode == AgentMode.OBSERVE or res.get("sensitive") or res.get("denied"):
            return None
        if failed.kind == "focus_app" and str(res.get("detail", "")).startswith("I don\x27t see"):
            app = failed.payload.get("app") or failed.target_app
            obs = windows_agent.execute(("check", app), self.cancel)
            if obs.startswith("I don't see") and app in windows_agent.APPS:
                repair = TypedStep(
                    id=f"rec_open_{failed.id}",
                    kind="open_app",
                    target_app=app,
                    label=f"Open {app} first",
                    payload={"app": app},
                    expected_effect=f"{app} window visible",
                    completion_check="Window verified open",
                    risk="mutate",
                    idempotent=True,
                )
                return [repair, failed], f"{app} appears closed. Open it and retry '{failed.label}'?"
        if res.get("origin_changed") and failed.target_origin and failed.kind == "observe_page":
            reopen_url = run_ctx["expected_urls"].get(failed.payload.get("tab_key", "default"))
            if reopen_url and not browser_control.is_sensitive_page(reopen_url):
                repair = TypedStep(
                    id=f"rec_nav_{failed.id}",
                    kind="browser_open",
                    target_app="chrome",
                    target_origin=failed.target_origin,
                    label=f"Re-open expected page {failed.target_origin}",
                    payload={"url": reopen_url, "tab_key": failed.payload.get("tab_key", "default")},
                    expected_effect=f"Tab rebound to {failed.target_origin}",
                    completion_check="Origin matches expected",
                    risk="mutate",
                    idempotent=True,
                )
                return [repair, failed], f"Tab changed away from {failed.target_origin}. Re-open expected page?"
        return None

    def _validate_run(self, plan):
        import run_scope
        warnings = validate_plan(plan, self.mode)
        scope = run_scope.current()
        available = self.budget.max_steps
        if scope:
            available = min(available, scope.budget.max_steps - scope.steps)
        if len(plan.steps) > available or self.budget.max_seconds <= 0:
            raise PlanValidationError("Plan exceeds remaining execution budget.")

        return warnings

    def _branch(self, step, ctx):
        return "run"

    def _can_continue(self, remaining):
        return False

    def run(
        self,
        plan: AgentPlan,
        *,
        initial_windows: dict[str, desktop_control.ActionScope] | None = None,
        initial_tabs: dict[str, browser_control.TabBinding] | None = None,
    ) -> AgentReport:
        """Execute a validated AgentPlan under the active mode, budgets, and safety invariants."""
        start = time.monotonic()
        usage = BudgetUsage()
        report = AgentReport(
            status=RunStatus.PENDING,
            mode=self.mode,
            goal=plan.goal,
            usage=usage,
            budget=self.budget,
        )

        # 1. Local validation before any review or execution.
        try:
            warnings = self._validate_run(plan)
        except PlanValidationError as exc:
            report.status = RunStatus.BLOCKED
            report.stop_reason = str(exc)
            report.skipped = [
                StepOutcome(s.id, s.label, s.kind, "skipped", "Plan rejected by local validator.")
                for s in plan.steps
            ]
            return report

        # 2. Upfront plan review in AGENT mode (OBSERVE skips review; ASSIST reviews each step individually).
        if self.mode == AgentMode.AGENT:
            self._emit_progress(0, len(plan.steps), "Awaiting plan approval", plan.goal[:40], usage, pending_approval=True)
            lines = [f"AGENT plan ({len(plan.steps)} steps, scope: {', '.join(sorted(plan.allowed_apps)) or 'local'})"]
            if warnings:
                lines.append("Note: " + " ".join(warnings))
            lines.extend(describe_step(s, prefix=f"{i}. ") for i, s in enumerate(plan.steps, 1))
            if self.cancel.is_set() or not self.approve(lines):
                report.status = RunStatus.DENIED
                report.stop_reason = "Cancelled. No steps ran."
                report.skipped = [
                    StepOutcome(s.id, s.label, s.kind, "skipped", "Plan not approved.")
                    for s in plan.steps
                ]
                return report

        run_ctx: dict[str, Any] = {
            "windows": dict(initial_windows or {}),
            "tabs": dict(initial_tabs or {}),
            "expected_urls": {
                s.payload.get("tab_key", "default"): s.payload["url"]
                for s in plan.steps
                if s.kind == "browser_open" and "url" in s.payload
            },
            "opened_tab_ids": [],
            "artifacts": {},
            "topology": display_manager.topology_fingerprint() if initial_windows else (),
        }
        report.artifacts = run_ctx["artifacts"]

        completed_ids: set[str] = set()
        confirmed: set[str] = set()
        attempts: dict[str, int] = {}
        remaining: list[TypedStep] = list(plan.steps)
        step_index = 0
        total_steps = len(remaining)
        execute = self._step_executor or (lambda st, ctx: self._default_execute(st, ctx))

        try:
            while remaining:
                usage.elapsed_seconds = time.monotonic() - start
                if self.cancel.is_set():
                    report.stop_reason = "Emergency stop activated."
                    report.status = RunStatus.STOPPED
                    break

                # Cooperative pause / resume with scope revalidation
                if self.pause is not None and self.pause.is_set():
                    self._emit_progress(
                        step_index, total_steps, "Paused", remaining[0].target_app, usage, paused=True
                    )
                    while self.pause.is_set():
                        if self.cancel.is_set():
                            report.stop_reason = "Stopped while paused."
                            report.status = RunStatus.STOPPED
                            break
                        usage.elapsed_seconds = time.monotonic() - start
                        if usage.elapsed_seconds >= self.budget.max_seconds:
                            report.stop_reason = "Time budget exhausted while paused."
                            report.status = RunStatus.FAIL
                            break
                        time.sleep(0.05)
                    if report.status in (RunStatus.STOPPED, RunStatus.FAIL):
                        break
                    # Revalidate scope on resume!
                    drifts = _revalidate_resume_scope(run_ctx, self._get_bridge)
                    if drifts:
                        drift_msg = "State changed while paused: " + " ".join(drifts)
                        if not self.approve(RequiredReview("resume", [drift_msg, "Continue with the remaining steps?"])):
                            report.status = RunStatus.STOPPED
                            report.stop_reason = drift_msg + " Resume declined."
                            break

                budget_err = usage.exceeded_reason(self.budget)
                if budget_err:
                    report.stop_reason = budget_err
                    report.status = RunStatus.FAIL
                    break

                step = remaining.pop(0)
                if step.id in completed_ids:
                    # Never repeat an already-completed side effect.
                    continue
                if not set(step.preconditions).issubset(confirmed):
                    if self._can_continue(remaining):
                        report.skipped.append(StepOutcome(step.id, step.label, step.kind,
                                                          "skipped", "Missing prerequisite."))
                        continue
                    remaining.insert(0, step)
                    report.status = RunStatus.PARTIAL
                    report.stop_reason = "Prerequisite not verified. Dependent actions stopped."
                    break
                branch = self._branch(step, run_ctx)
                if branch == "unknown":
                    remaining.insert(0, step)
                    report.status = RunStatus.PARTIAL
                    report.stop_reason = "Missing verified condition."
                    break
                if branch == "inactive":
                    report.not_needed.append(StepOutcome(step.id, step.label, step.kind,
                                                         "not_needed", "Condition was false."))
                    confirmed.add(step.id)
                    continue
                step_index += 1

                # Per-step scope & approval gates
                in_scope, scope_err = _in_plan_scope(step, plan)
                need_fresh_approval = (
                    self.mode == AgentMode.ASSIST
                    or (self.mode == AgentMode.AGENT and (step.risk == "consequential" or not in_scope))
                )
                # The built-in submitter shows the exact bound origin and field values.
                if step.kind == "browser_submit" and in_scope and self._step_executor is None:
                    need_fresh_approval = False
                if need_fresh_approval:
                    prefix = "OUT-OF-SCOPE " if not in_scope else ""
                    self._emit_progress(
                        step_index, total_steps, step.label, step.target_origin or step.target_app, usage, pending_approval=True
                    )
                    prompt = [describe_step(step, prefix=prefix)]
                    if not in_scope:
                        prompt.insert(0, scope_err)
                    if not in_scope or step.risk == "consequential":
                        prompt = RequiredReview("scope or consequential action", prompt)
                    if self.cancel.is_set() or not self.approve(prompt):
                        report.skipped.append(
                            StepOutcome(step.id, step.label, step.kind, "skipped", "Step denied by user.")
                        )
                        report.stop_reason = f"Approval denied before '{step.label}'."
                        report.status = RunStatus.DENIED
                        break

                if self.cancel.is_set():
                    report.skipped.append(
                        StepOutcome(step.id, step.label, step.kind, "skipped", "Stopped before execution.")
                    )
                    report.stop_reason = "Emergency stop activated."
                    report.status = RunStatus.STOPPED
                    break

                self._emit_progress(
                    step_index, total_steps, step.label, step.target_origin or step.target_app, usage
                )

                # Execute once (never blindly retry mutating clicks/actions).
                if time.monotonic() - start >= self.budget.max_seconds or self.pause.is_set():
                    remaining.insert(0, step)
                    step_index -= 1
                    continue
                import run_scope
                run_scope.action()
                usage.steps_run += 1
                attempts[step.id] = attempts.get(step.id, 0) + 1
                try:
                    tool, args = step.kind, {"app":step.target_app, "origin":step.target_origin, "args":step.payload}
                    if step.kind == "project_test":
                        tool, args = "dev_project", {"action":"run_tests"}
                    elif step.kind == "open_app":
                        tool, args = "desktop_app", {"action":"open", "app":step.target_app}
                    res = run_scope.dispatch(tool, args, lambda: execute(step, run_ctx), read_only=step.risk == "read" or step.kind == "ensure_app")
                    if step.kind == "focus_app" and res.get("missing") and run_scope.current():
                        run_scope.current().ledger.finish(tool, args, "confirmed_not_started")
                except browser_control.BrowserError as exc:
                    run_ctx["tabs"].pop(step.payload.get("tab_key", "default"), None)
                    msg = str(exc)
                    res = {
                        "ok": False,
                        "verified": False,
                        "source": "chrome_dom",
                        "origin_changed": "origin changed" in msg.lower() or "navigated away" in msg.lower(),
                        "sensitive": "login" in msg.lower() or "captcha" in msg.lower() or "payment" in msg.lower(),
                        "detail": msg,
                    }
                except desktop_control.ControlError as exc:
                    run_ctx["windows"].pop(step.payload.get("scope_key"), None)
                    res = {"ok": False, "verified": False, "source": "win32", "detail": str(exc)}
                except Exception as exc:
                    logging.warning("Autonomous step %s failed (%s)", step.id, type(exc).__name__)
                    res = {"ok": False, "verified": False, "source": "error", "detail": f"Error: {type(exc).__name__}"}

                usage.images_used += int(res.get("images_used", 0))
                usage.tokens_used += int(res.get("tokens_used", 0))
                usage.cost_usd += float(res.get("cost_usd", 0.0))
                usage.screenshots_taken += int(res.get("screenshots_taken", 0))
                usage.vision_calls += int(res.get("vision_calls", 0))
                usage.elapsed_seconds = time.monotonic() - start

                ok = bool(res.get("ok"))
                verified = bool(res.get("verified", False))
                detail = str(res.get("detail") or res.get("error") or "")
                source = str(res.get("source") or "")

                # S5: If emergency stop fired while this step was in flight, report it honestly as unverified and halt.
                if self.cancel.is_set():
                    report.unverified.append(
                        StepOutcome(
                            step.id,
                            step.label,
                            step.kind,
                            "unverified",
                            "Interrupted while in-flight; outcome unconfirmed.",
                            source,
                            False,
                        )
                    )
                    report.status = RunStatus.STOPPED
                    report.stop_reason = "Emergency stop triggered during in-flight step."
                    break

                if ok and verified:
                    completed_ids.add(step.id)
                    confirmed.add(step.id)
                    usage.consecutive_failures = 0
                    report.completed.append(
                        StepOutcome(step.id, step.label, step.kind, "completed", detail, source, True)
                    )
                    if self.targets is not None and step.kind == "browser_open":
                        self.targets.record("chrome", True)
                    continue

                if ok and not verified:
                    # Honest partial/unverified reporting: do NOT repeat side effect.
                    completed_ids.add(step.id)
                    report.unverified.append(
                        StepOutcome(step.id, step.label, step.kind, "unverified", detail or "Effect could not be verified.", source, False)
                    )
                    continue

                # Step failed: check bounded recovery (max 2 revisions, never on cancel/sensitive/budget).
                usage.consecutive_failures += 1
                if (
                    not self.cancel.is_set()
                    and usage.revisions_used < min(MAX_REVISIONS, self.budget.max_revisions)
                    and attempts[step.id] <= self.budget.max_retries_per_step
                    and not usage.exceeded_reason(self.budget)
                    and not res.get("sensitive")
                ):
                    proposal = self._propose_recovery(step, res, run_ctx)
                    if proposal is not None:
                        rev_steps, reason = proposal
                        # Revisions must fit the original run and never displace pending work.
                        try:
                            if usage.steps_run + len(rev_steps) + len(remaining) > min(MAX_STEPS, self.budget.max_steps):
                                raise PlanValidationError("Recovery would exceed the action budget.")
                            for candidate in rev_steps:
                                validate_step(candidate, self.mode)
                                if candidate.id in completed_ids or not _in_plan_scope(candidate, plan)[0]:
                                    raise PlanValidationError("Recovery exceeded the original scope.")
                        except PlanValidationError as exc:
                            report.status = RunStatus.PARTIAL if report.completed else RunStatus.FAIL
                            report.stop_reason = str(exc)
                            report.failed.append(StepOutcome(step.id, step.label, step.kind, "failed", detail, source, False))
                            break
                        review = [reason] + [describe_step(s) for s in rev_steps]
                        if res.get("origin_changed"):
                            review = RequiredReview("navigation drift", review)
                        if not self.cancel.is_set() and self.approve(review):
                            import run_scope
                            scope = run_scope.current()
                            if scope:
                                if scope.revisions >= scope.budget.max_revisions:
                                    report.stop_reason = "Revision limit reached."
                                    report.status = RunStatus.FAIL
                                    break
                                scope.revisions += 1
                            usage.revisions_used += 1
                            report.revisions_used = usage.revisions_used
                            usage.consecutive_failures = 0
                            # Filter out any already-completed step IDs to prevent duplicate side effects.
                            fresh = [s for s in rev_steps if s.id not in completed_ids]
                            remaining = fresh + remaining
                            total_steps = step_index + len(remaining)
                            continue
                        report.failed.append(
                            StepOutcome(step.id, step.label, step.kind, "failed", detail, source, False)
                        )
                        report.status = RunStatus.DENIED
                        report.stop_reason = f"Recovery declined for '{step.label}'."
                        break

                report.failed.append(
                    StepOutcome(step.id, step.label, step.kind, "failed", detail, source, False)
                )
                if (not res.get("sensitive") and not res.get("origin_changed")
                        and source not in {"error", "policy"} and self._can_continue(remaining)):
                    # Discard the failed chain, including synthetic recovery retries.
                    while remaining and not self._can_continue(remaining[:1]):
                        blocked = remaining.pop(0)
                        report.skipped.append(StepOutcome(blocked.id, blocked.label, blocked.kind,
                                                          "skipped", "Prerequisite failed."))
                    continue
                report.stop_reason = detail or f"Step '{step.label}' failed."
                report.status = RunStatus.PARTIAL if (report.completed or report.unverified) else RunStatus.FAIL
                break

            # Mark any unexecuted tail steps explicitly as skipped.
            for st in remaining:
                report.skipped.append(
                    StepOutcome(st.id, st.label, st.kind, "skipped", "Not executed because run stopped earlier.")
                )

            if report.status == RunStatus.PENDING:
                if report.failed or report.skipped:
                    report.status = RunStatus.PARTIAL if report.completed else RunStatus.FAIL
                elif report.unverified:
                    report.status = RunStatus.PARTIAL
                else:
                    report.status = RunStatus.FINISH
        finally:
            usage.elapsed_seconds = time.monotonic() - start
            desktop_control.release_held_inputs()

        return report


def run_autonomous(
    text: str,
    *,
    mode: AgentMode | None = None,
    budget: RunBudget | None = None,
    cancel: threading.Event | None = None,
    pause: threading.Event | None = None,
    progress: Callable[[str], None] | None = None,
    approve: Callable[[list[str]], bool] | None = None,
    notify: Callable[[str], None] | None = None,
    targets=None,
    notes_dir: Path | None = None,
    open_in_notepad: bool = False,
) -> AgentReport:
    """Compile and execute a supported autonomous goal end-to-end."""
    plan = compile_goal(text, mode=mode, notes_dir=notes_dir, open_in_notepad=open_in_notepad)
    if plan is None:
        return AgentReport(
            status=RunStatus.BLOCKED,
            mode=mode or get_mode(),
            goal=text,
            stop_reason="Could not compile a safe typed plan for that request.",
        )
    runner = AgentRunner(
        mode=mode,
        budget=budget,
        cancel=cancel,
        pause=pause,
        approve=approve,
        progress=progress,
        notify=notify,
        targets=targets,
    )
    return runner.run(plan)
