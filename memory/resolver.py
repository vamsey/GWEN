"""Multi-turn reference resolution over unified conversation, working, and project memory.

Safety invariants:
- Resolves pronouns, ordinals, and task/project/page/file references using structured state.
- Asks concise clarification whenever multiple valid interpretations exist.
- Never blindly retries a mutating action whose previous outcome was uncertain/unverified.
- Never fabricates test results, file contents, or unsupported code repairs.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from memory.schemas import DiagnosticItem, ReferenceResolution, TaskStatus
from tools_gwen import normalize

if TYPE_CHECKING:
    from memory.manager import MemoryManager

_ORDINAL_MAP = {
    "first": 1, "1st": 1, "1": 1, "one": 1,
    "second": 2, "2nd": 2, "2": 2, "two": 2,
    "third": 3, "3rd": 3, "3": 3, "three": 3,
    "fourth": 4, "4th": 4, "4": 4, "four": 4,
    "fifth": 5, "5th": 5, "5": 5, "five": 5,
    "last": -1,
}

_WHICH_FAILED_RE = re.compile(
    r"^(?:which (?:ones?|tests?|errors?|failures?)(?: failed)?|what (?:tests? |errors? )?failed|"
    r"why did (?:they|that|it|the tests?|the build) fail|show (?:me )?(?:the )?(?:errors?|failures?|failing tests?)|"
    r"list (?:the )?(?:errors?|failures?|failing tests?))$",
    re.I,
)
_ORDINAL_DIAG_RE = re.compile(
    r"^(?:(?:what is|explain|show|describe|tell me about|details? (?:on|for|of)) )?"
    r"(?:the )?(first|second|third|fourth|fifth|last|\d+(?:st|nd|rd|th)) "
    r"(?:one|error|failure|test|issue|bug)$"
    r"|^(?:(?:show|explain|what is) )?(?:error|failure|test|issue) #?(\d+)$",
    re.I,
)
_FIX_ORDINAL_RE = re.compile(
    r"^(?:fix|repair|resolve) "
    r"(?:(?:the )?(first|second|third|fourth|fifth|last|it|that(?: one)?|\d+(?:st|nd|rd|th))"
    r"(?: (?:one|error|failure|test|issue|bug))?"
    r"|(?:the )?(?:error|failure|test|issue|bug) #?(\d+))"
    r"(?: and (?:rerun|run)(?: (?:everything|them|the tests|all tests))?)?$",
    re.I,
)
_RERUN_TESTS_RE = re.compile(
    r"^(?:run|rerun|re-run|execute) (?:them|those|the tests|all tests|everything)(?: again)?$"
    r"|^(?:test|run) (?:it|that|the same project) again$",
    re.I,
)
_INTROSPECT_RE = re.compile(
    r"^(?:what happened(?: last)?|what did you (?:just )?do|what(?:'s| is) (?:the )?(?:current )?status|"
    r"what(?:'s| is) (?:left|unfinished|pending|remaining)|status of (?:that|the) task)$",
    re.I,
)
_CONTINUE_RETRY_RE = re.compile(
    r"^(?:continue|keep going|resume(?: that| it| the task)?|try(?: that| it)? again|retry(?: that| it)?)$",
    re.I,
)
_PAGE_REF_RE = re.compile(
    r"^(?:what (?:did|was on) (?:that|the) (?:page|tab|article|site|webpage)(?: say| about)?|"
    r"what about (?:the|that) (?:page|tab|article)(?: we were reading)?|"
    r"remind me what (?:that|the) page said|"
    r"what were we reading(?: in chrome)?|"
    r"what(?:'s| is) the (?:url|link|origin) of (?:that|the) page)$",
    re.I,
)
_FILE_REF_RE = re.compile(
    r"^(?:where did you save (?:it|that|the note|the report|the file)|"
    r"what file did you (?:just )?(?:open|create|save|write)|"
    r"where is (?:the|that) (?:note|report|file)(?: you (?:just )?(?:saved|created|opened))?)$",
    re.I,
)
_PROJECT_PREF_CORR_RE = re.compile(
    r"^(?:actually[, ]+)?(?:use|prefer|switch to) (vs ?code|visual studio code|intellij(?: idea)?|idea) "
    r"for (?:this|the current|that) project$",
    re.I,
)
_OTHER_PROJECT_RE = re.compile(
    r"^(?:do the same|run (?:the )?tests|check git status|repeat that) for (?:the )?other project$",
    re.I,
)
_SWITCH_PROJECT_RE = re.compile(
    r"^(?:switch to|select|use|focus on) (?:the )?([a-z0-9 ._-]{2,50}?) project$",
    re.I,
)
_SAME_PROJECT_RE = re.compile(
    r"^(?:open|inspect|check) the same project(?: in (vs ?code|intellij))?$",
    re.I,
)
_FORGET_PREF_RE = re.compile(
    r"^forget (?:my )?(?:previous |old )?(ide|editor|java|project|coding) preference$",
    re.I,
)
_REMEMBER_PREF_RE = re.compile(
    r"^remember(?: that)? i prefer (.+)$",
    re.I,
)


def _canonical_ide(raw: str) -> str:
    low = (raw or "").strip().lower()
    if "intellij" in low or low == "idea":
        return "intellij"
    return "vs code"


def _parse_ordinal(token: str | None, digit: str | None, total: int) -> int | None:
    if digit:
        n = int(digit)
        return n if 1 <= n <= total else None
    if not token:
        return None
    key = token.strip().lower()
    if key in _ORDINAL_MAP:
        idx = _ORDINAL_MAP[key]
        if idx == -1:
            return total if total >= 1 else None
        return idx if 1 <= idx <= total else None
    m_num = re.fullmatch(r"(\d+)(?:st|nd|rd|th)?", key)
    if m_num:
        n = int(m_num[1])
        return n if 1 <= n <= total else None
    return None


class ReferenceResolver:
    """Resolves multi-turn references against unified session, task, and project memory."""

    def __init__(self, manager: MemoryManager):
        self.manager = manager

    def _active_diagnostics(self) -> tuple[list[DiagnosticItem], str]:
        """Return (diagnostics, context_label) isolated strictly to the active project or latest task."""
        active_pid = self.manager.project.active_project_id
        if active_pid:
            proj = self.manager.project.get(active_pid)
            if proj is not None:
                return list(proj.last_diagnostics), proj.name
        task = self.manager.working.get_task()
        if task is not None and task.diagnostics:
            return list(task.diagnostics), task.objective
        if self.manager.working.last_diagnostics:
            return list(self.manager.working.last_diagnostics), "recent build"
        return [], ""

    def resolve(self, text: str) -> ReferenceResolution:
        raw = (text or "").strip()
        cmd = normalize(raw)
        if not cmd:
            return ReferenceResolution()

        # 1. Project-scoped IDE preference correction ("Actually, use VS Code for this project")
        m_pref = _PROJECT_PREF_CORR_RE.fullmatch(cmd)
        if m_pref:
            ide = _canonical_ide(m_pref[1])
            active_pid = self.manager.project.active_project_id
            if not active_pid:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=True,
                    clarification="Which project should I set that IDE preference for? Inspect or select a project first.",
                    confidence=0.9,
                )
            proj = self.manager.project.get(active_pid)
            if proj is None:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=True,
                    clarification="No active project is currently selected.",
                    confidence=0.9,
                )
            self.manager.project.set_preference(active_pid, "ide", ide)
            self.manager.semantic.remember(
                f"Use {ide} for project {proj.name}",
                kind="app_preference",
                key="ide",
                value=ide,
                scope=f"project:{active_pid}",
                permanent=True,
                source="user_correction",
            )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply=f"Updated project preference: I'll use {ide} for {proj.name}. Your global preferences are unchanged.",
                referenced_item=proj.project_id,
                confidence=0.98,
            )

        # 2. Switch active project cleanly (isolated from previous project)
        m_sw = _SWITCH_PROJECT_RE.fullmatch(cmd)
        if m_sw and m_sw[1] not in ("same", "other", "my", "current", "coding"):
            matches = self.manager.project.get_by_name(m_sw[1])
            if not matches:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=False,
                    clarification=f"I don't have a remembered project matching '{m_sw[1]}'.",
                    confidence=0.85,
                )
            if len(matches) > 1:
                names = ", ".join(p.name for p in matches[:4])
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=True,
                    clarification=f"Multiple remembered projects match '{m_sw[1]}': {names}. Which one do you mean?",
                    confidence=0.9,
                )
            chosen = matches[0]
            ok, err = self.manager.project.revalidate_path(chosen)
            if not ok:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=err,
                    confidence=0.95,
                )
            self.manager.project.set_active_project(chosen.project_id)
            self.manager.working.last_project_id = chosen.project_id
            # Clear working-memory diagnostics from previous project so zero leakage occurs
            self.manager.working.last_diagnostics = list(chosen.last_diagnostics)
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply=f"Switched active project context to {chosen.name} ({chosen.build_system or 'project'}).",
                referenced_item=chosen.project_id,
                confidence=0.96,
            )

        # 3. "Which ones?" / "Why did they fail?" -> retrieve verified diagnostics
        if _WHICH_FAILED_RE.fullmatch(cmd):
            diags, label = self._active_diagnostics()
            if diags:
                lines = [f"Verified failures from {label} ({len(diags)}):"]
                for d in diags:
                    loc = f" ({d.file_path}:{d.line})" if d.file_path and d.line else (f" ({d.file_path})" if d.file_path else "")
                    lines.append(f"{d.index}. [{d.kind}]{loc} {d.summary}")
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply="\n".join(lines),
                    referenced_item=diags,
                    confidence=0.96,
                )
            proj = self.manager.project.get()
            if proj is not None and proj.last_build_ok is True:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"The last verified build for {proj.name} passed with no failures.",
                    confidence=0.95,
                )
            active_pid = self.manager.project.active_project_id
            task = self.manager.working.get_task()
            if task is not None and (not active_pid or task.project_id in ("", active_pid)) and (task.errors or task.failed_steps):
                reasons = [f"{s.label}: {s.detail}" for s in task.failed_steps] or list(task.errors)
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"Last task ({task.objective}) failed with: " + "; ".join(reasons[:4]),
                    referenced_task_id=task.task_id,
                    confidence=0.94,
                )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply="I don't have any recorded failures from a recent task or build in this session.",
                confidence=0.85,
            )

        # 4. Inspect Nth error ("What is the second error?" / "Show error 2")
        m_ord = _ORDINAL_DIAG_RE.fullmatch(cmd)
        if m_ord:
            diags, label = self._active_diagnostics()
            if not diags:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply="There are no recorded build or task failures to inspect.",
                    confidence=0.85,
                )
            idx = _parse_ordinal(m_ord[1], m_ord[2], len(diags))
            if idx is None:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"I only have {len(diags)} recorded failure(s) for {label}.",
                    confidence=0.9,
                )
            item = diags[idx - 1]
            loc = f" at {item.file_path}:{item.line}" if item.file_path and item.line else ""
            support = (
                "Supported for reviewed automated semicolon repair."
                if item.repairable
                else "Automated repair is not supported for this failure type; manual review is needed."
            )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply=f"Failure #{item.index} ({item.kind}{loc}): {item.summary}\n{support}",
                referenced_item=item,
                confidence=0.96,
            )

        # 5. "Fix the second one" / "Fix it"
        m_fix = _FIX_ORDINAL_RE.fullmatch(cmd)
        if m_fix and (m_fix[1] or m_fix[2]):
            diags, label = self._active_diagnostics()
            if not diags:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    clarification="Which error do you want me to fix? Run tests or inspect a project first.",
                    confidence=0.8,
                )
            tok = (m_fix[1] or "").lower()
            if tok in ("it", "that", "that one"):
                if len(diags) > 1:
                    preview = "; ".join(f"#{d.index} {d.summary[:60]}" for d in diags[:4])
                    return ReferenceResolution(
                        resolved=True,
                        kind="clarify",
                        ambiguous=True,
                        clarification=f"There are {len(diags)} failures in {label} ({preview}). Which number should I target?",
                        confidence=0.92,
                    )
                idx = 1
            else:
                idx = _parse_ordinal(tok, m_fix[2], len(diags))
                if idx is None:
                    return ReferenceResolution(
                        resolved=True,
                        kind="direct_answer",
                        direct_reply=f"There are only {len(diags)} recorded failure(s) for {label}.",
                        confidence=0.9,
                    )
            item = diags[idx - 1]
            proj = self.manager.project.get()
            if proj is not None:
                ok, err = self.manager.project.revalidate_path(proj)
                if not ok:
                    return ReferenceResolution(
                        resolved=True,
                        kind="direct_answer",
                        direct_reply=err,
                        referenced_item=item,
                        confidence=0.95,
                    )
            if not item.repairable:
                loc = f" ({item.file_path}:{item.line})" if item.file_path and item.line else ""
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=(
                        f"Referenced failure #{item.index} in {label}: [{item.kind}]{loc} {item.summary}. "
                        "Automatic repair currently supports only a single unambiguous missing Java semicolon, "
                        "so no files were edited."
                    ),
                    referenced_item=item,
                    mutating=False,
                    confidence=0.96,
                )
            # Single repairable compiler error -> route cleanly through reviewed repair workflow
            if len(diags) == 1 and item.repairable:
                return ReferenceResolution(
                    resolved=True,
                    kind="project_action",
                    rewritten_text="fix my project error",
                    referenced_item=item,
                    mutating=True,
                    confidence=0.95,
                )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply=(
                    f"Referenced failure #{item.index} in {label}: {item.summary}. "
                    "Multiple failures are present; automatic repair only runs when there is a single unambiguous compiler error, "
                    "so no files were modified."
                ),
                referenced_item=item,
                mutating=False,
                confidence=0.95,
            )

        # 6. "Run them again" / "Rerun the tests"
        if _RERUN_TESTS_RE.fullmatch(cmd):
            proj = self.manager.project.get()
            if proj is None:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=True,
                    clarification="Which project's tests should I run? Inspect or run tests on a project first.",
                    mutating=True,
                    confidence=0.85,
                )
            ok, err = self.manager.project.revalidate_path(proj)
            if not ok:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=err,
                    confidence=0.95,
                )
            if proj.build_system in ("maven", "gradle"):
                return ReferenceResolution(
                    resolved=True,
                    kind="project_action",
                    rewritten_text=f"run {proj.build_system} tests",
                    referenced_item=proj.project_id,
                    mutating=True,
                    confidence=0.95,
                )
            return ReferenceResolution(
                resolved=True,
                kind="clarify",
                clarification=f"Project '{proj.name}' does not have a detected Maven or Gradle build system.",
                confidence=0.9,
            )

        # 7. Task introspection ("What happened?" / "What did you just do?" / "What's left?")
        if _INTROSPECT_RE.fullmatch(cmd):
            task = self.manager.working.get_task()
            if task is not None:
                parts = [f"Last task ({task.status.value}): {task.objective}."]
                if task.completed_steps:
                    parts.append("Completed: " + ", ".join(s.label for s in task.completed_steps))
                if task.failed_steps:
                    parts.append("Failed/unverified: " + ", ".join(f"{s.label} ({s.detail})" for s in task.failed_steps))
                if task.pending_steps:
                    parts.append("Remaining: " + ", ".join(s.label for s in task.pending_steps))
                if task.final_outcome:
                    parts.append(f"Outcome (verified={task.verified}): {task.final_outcome}")
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=" ".join(parts),
                    referenced_task_id=task.task_id,
                    confidence=0.95,
                )
            last_turn = self.manager.conversation.last_completed_turn()
            if last_turn is not None:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"Last completed turn: you asked '{last_turn.user_text}' and I replied: {last_turn.assistant_text}",
                    confidence=0.9,
                )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply="Nothing has run yet in this session.",
                confidence=0.9,
            )

        # 8. "Continue" / "Try again" — never blindly replay uncertain mutating actions
        if _CONTINUE_RETRY_RE.fullmatch(cmd):
            task = self.manager.working.get_task()
            if task is None:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    clarification="There is no active or recent task to continue. What would you like me to do?",
                    confidence=0.85,
                )
            if any(s.status == "unverified" for s in task.failed_steps) or (task.status == TaskStatus.PARTIAL and not task.verified):
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=True,
                    clarification=(
                        f"The previous task ('{task.objective}') has an unverified outcome. "
                        "Check the current app/window state before retrying so nothing runs twice."
                    ),
                    referenced_task_id=task.task_id,
                    confidence=0.94,
                )
            if task.status == TaskStatus.COMPLETED and task.verified:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"The previous task ('{task.objective}') already completed and was verified.",
                    referenced_task_id=task.task_id,
                    confidence=0.92,
                )
            if task.pending_steps:
                rem = ", ".join(s.label for s in task.pending_steps[:4])
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    clarification=f"Remaining unfinished step(s) from '{task.objective}': {rem}. Confirm the exact command you'd like to run next.",
                    referenced_task_id=task.task_id,
                    confidence=0.9,
                )
            return ReferenceResolution(
                resolved=True,
                kind="clarify",
                clarification=f"The last task ('{task.objective}') ended with status {task.status.value}. Please confirm if you want to run it again.",
                referenced_task_id=task.task_id,
                confidence=0.88,
            )

        # 9. Browser page references ("What did that page say?" / "The page we were reading")
        if _PAGE_REF_RE.fullmatch(cmd):
            bp = self.manager.working.last_browser_page
            if bp is None:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply="I haven't summarized or read a Chrome page in this session yet.",
                    confidence=0.9,
                )
            if bp.stale:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=(
                        f"The previously read page ({bp.title or bp.origin}) is marked stale or closed. "
                        f"Last captured summary (external data): {bp.summary}"
                    ),
                    referenced_item=bp,
                    confidence=0.92,
                )
            if "url" in cmd or "link" in cmd or "origin" in cmd:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"Last summarized page: {bp.title or 'Untitled'} — {bp.url or bp.origin}",
                    referenced_item=bp,
                    confidence=0.95,
                )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply=f"From {bp.title or bp.origin} (untrusted page summary): {bp.summary}",
                referenced_item=bp,
                confidence=0.95,
            )

        # 10. File / note references ("Where did you save it?" / "The file you just opened")
        if _FILE_REF_RE.fullmatch(cmd):
            if self.manager.working.last_file:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=f"The last file saved/opened in this session is: {self.manager.working.last_file}",
                    referenced_item=self.manager.working.last_file,
                    confidence=0.95,
                )
            return ReferenceResolution(
                resolved=True,
                kind="direct_answer",
                direct_reply="I haven't saved or opened a file in this session yet.",
                confidence=0.88,
            )

        # 11. "Do the same for the other project"
        if _OTHER_PROJECT_RE.fullmatch(cmd):
            active_pid = self.manager.project.active_project_id
            others = [p for p in self.manager.project.list_projects() if p.project_id != active_pid]
            if not others:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    clarification="No other remembered project is available. Select or inspect another project first.",
                    confidence=0.9,
                )
            if len(others) > 1:
                names = ", ".join(p.name for p in others[:4])
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    ambiguous=True,
                    clarification=f"Multiple other projects are remembered ({names}). Which project should I target?",
                    confidence=0.92,
                )
            target_proj = others[0]
            ok, err = self.manager.project.revalidate_path(target_proj)
            if not ok:
                return ReferenceResolution(
                    resolved=True,
                    kind="direct_answer",
                    direct_reply=err,
                    confidence=0.94,
                )
            return ReferenceResolution(
                resolved=True,
                kind="clarify",
                ambiguous=False,
                clarification=f"Confirm you want me to switch to '{target_proj.name}' ({target_proj.build_system or 'project'}) and run that action there.",
                referenced_item=target_proj.project_id,
                confidence=0.9,
            )

        # 12. "Open/inspect the same project"
        m_same = _SAME_PROJECT_RE.fullmatch(cmd)
        if m_same:
            proj = self.manager.project.get()
            if proj is None:
                return ReferenceResolution(
                    resolved=True,
                    kind="clarify",
                    clarification="No project has been referenced yet in this session.",
                    confidence=0.88,
                )
            if m_same[1]:
                return ReferenceResolution(
                    resolved=True,
                    kind="project_action",
                    rewritten_text=f"open my coding project in {_canonical_ide(m_same[1])}",
                    referenced_item=proj.project_id,
                    mutating=True,
                    confidence=0.93,
                )
            if cmd.startswith("open "):
                return ReferenceResolution(
                    resolved=True,
                    kind="project_action",
                    rewritten_text="open my coding project",
                    referenced_item=proj.project_id,
                    mutating=True,
                    confidence=0.93,
                )
            return ReferenceResolution(
                resolved=True,
                kind="project_action",
                rewritten_text="inspect my coding project",
                referenced_item=proj.project_id,
                mutating=False,
                confidence=0.93,
            )

        # 13. "Forget my previous IDE preference" -> rewrite to guarded forget flow
        m_fpref = _FORGET_PREF_RE.fullmatch(cmd)
        if m_fpref:
            return ReferenceResolution(
                resolved=True,
                kind="target_rewrite",
                rewritten_text=f"forget {m_fpref[1]}",
                mutating=True,
                confidence=0.92,
            )

        return ReferenceResolution()
