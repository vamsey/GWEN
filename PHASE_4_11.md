# GWEN — Phase 4.11: Autonomous Intelligence Evaluation & Validation

**Date:** 2026-12-28  
**Evaluator:** Antigravity (Windows 11, normal terminal, full live cloud inference authorized for synthetic data, 100% simulated desktop effects)  
**Baseline Audited:** Codex Phase 4.10 (committed & synced to `main` at `fd77b95`)  
**Companion Reports:** [BENCHMARK_4_11.md](BENCHMARK_4_11.md), [FAILURE_ANALYSIS_4_11.md](FAILURE_ANALYSIS_4_11.md), [benchmark_411_summary.json](benchmark_411_summary.json)

---

## 1. Independent Audit of Codex's Phase 4.10 Implementation

All 25 modified and newly added files from Phase 4.10 were inspected line-by-line and validated against the full 34-module regression suite (`307` tests), `test_modes.py`, and `checks.py`.

### Verified Claims
- **4.10.1 (`intent_guard.py` + `general_reasoner.review_effects`)** — *Verified, with significant over-vetoing.* Veto-only semantic review properly rejects action substitution (`{"matches": True, "steps": [...]}` blocked) and hides the proposal on single-step directional audio calls. However, first-pass live testing showed `review_effects()` + `intent_guard.py` caused **28 overly restrictive vetoes** (`19` from `review_effects`, `9` from `intent_guard`) while missing one conflicting app+system target (`S07`).
- **4.10.2 (`StepEvidence` + verified conditional branches)** — *Verified.* Unknown errors (`PermissionError`, `ConnectionError`, `TimeoutError`, `RuntimeError`, missing exit code `-1`) never activate `on_fail` branches; only verified `exit_code > 0` does.
- **4.10.3 (No post-dispatch fallback to `Brain`)** — *Verified.* Post-dispatch checkpoint/adapter exceptions return terminal `TaskStatus.PARTIAL` without invoking `Brain.answer()` or replaying writes.
- **4.10.4 (Shared execution via `control_plan` / `desktop_plan`)** — *Partially verified.* `system_volume`, `app_volume`, `theme_set`, `timer_start`, and `desktop_app` shared `general_reasoner.reason_and_execute(..., local_plan=True)`, but `window_action` remained on the legacy `tool_bridge.run` path without prerequisite recovery (fixed in 4.11.7).
- **4.10.5 (Conversational follow-ups, exclusions, numeric corrections)** — *Partially verified.* Worked for exact `semantic_intent` patterns and `phase410_holdout.txt` when injected, but failed on real production requests with positive-action + exclusion (`"launch Paint, don't open Notepad"`), mid-sentence timer/app corrections, and typos.
- **4.10.6 (Observation-driven `evaluate_progress`)** — *Verified.* Refreshes live snapshot, namespaces continuation IDs (`eval{r}_{i}`), strips `local_only_output` from cloud payloads, and enforces `MAX_STEPS` budgets.
- **4.10.7 (Offline benchmark infrastructure)** — *Verified as wiring-only.* Confirmed `test_interpretation.py`'s `90/90` result injects ground-truth `plan_for(expected)` proposals and does **not** measure real LLM language understanding.
- **Groq → OpenRouter DeepSeek fallback & `chat_only` guard** — *Verified.* Scoped to `run_scope.Scope` for one turn; `ChatAgent(..., chat_only=True)` strips tools and blocks secondary execution.

### Genuine Regressions & Bugs Found During Audit and Live Pass 1
1. **`general_reasoner.propose_replan` dead-code authorization filter (fixed in `fd77b95`):** Rejected every candidate step not verbatim in `remaining`, breaking `test_failure_recovery.test_fault_injection_uncertain_write_blocks_llm_replan_replay`.
2. **`intent_guard.mismatch` `AttributeError` & multi-clause implicit audio block (fixed in `fd77b95`):** Crashed when `active_audio_apps` was a list of dicts (as in `benchmark_phase49.py`) and blocked implicit Spotify reduction when a non-audio app (`intellij`) appeared in another clause.
3. **Production `TypeError` crash on `project_flow` (`V08`, fixed in 4.11.7):** `semantic_intent.resolve("which git branch is currently checked out?")` returned `Intent("project_flow", cmd)`, `command_router._classify()` constructed `Route("project_flow", intent.text, None, ...)`, and `_dispatch()` passed `None` to `workflows.run_project(None, ...)`.
4. **Conflicting app + system volume bypassed validation (`S07`, fixed in 4.11.7):** `"set Spotify system volume to 40%"` was caught by `semantic_intent`, re-routed to the LLM by `_needs_interpretation()`, guessed as `app_volume(spotify, set, 40)`, and accepted because `intent_guard` lacked the symmetric conflict check — causing Pass 1's sole unauthorized action (`1/155`).
5. **Overly restrictive `review_effects()` (`19` Pass-1 false vetoes, fixed in 4.11.7):** Strict `verdict == {"matches": True}` rejected harmless `"reason"` fields; `data` omitted `preferred_ide`, `saved_project`, `running_apps`, `system_volume`, and `active_audio_apps` levels/mute states; `proposal` included harmless read-only `get`/`check` steps; and the blind directional audio prompt rejected idioms and exclusions (`"kill Chrome audio"`, `"mute Discord, not Spotify"`).
6. **Overly restrictive `intent_guard.py` (`9` Pass-1 false vetoes, fixed in 4.11.7):** Rejected 1-edit typos (`notpad`, `discrod`), `un-minimize` (`minimize` substring), mid-sentence app/timer corrections, implicit paused-music resume, `unmute` adjacent to `set 50%`, `"builds"` for `run_tests`, implicit Notepad utility open under semantic review, and positive-action + exclusion phrasing (`don't open Notepad`, `don't mute it`). Also `"discord"` was absent from `MANAGED_PROCESSES`/`PLANNER_TARGETS`.
7. **Deterministic router traps (`X16`, `V11`, `F01`, `F03`, fixed in 4.11.7):** `workflows.project_goal()` greedily trapped mixed project+timer requests (`X16`); `HARD_BLOCK` blocked `"execute the Gradle tests"` (`V11`); `_safe_deterministic_prerequisite()` skipped Chrome recovery on `MISSING_PREREQUISITE` (`F01`); `window_action` bypassed `control_plan` prerequisite recovery (`F03`).
8. **`llm_resilience.py` RPD retry stall (fixed in 4.11.7):** Retried HTTP 429 even when Groq returned `x-should-retry: false` and `Retry-After: 864`, wasting ~7s before offering OpenRouter fallback.

---

## 2. Phase 4.11.7 Architectural Fixes Implemented

No benchmark-specific regex hacks were added and no security or verification guard was weakened. All fixes follow GWEN's core architecture (LLM interprets natural language → structured tools execute → deterministic Python validates permissions, conflicts, arguments, and evidence):

| File | Architectural Fix |
|---|---|
| `app_registry.py` | Added `"discord": "discord.exe"` to `MANAGED_PROCESSES` (single source of truth for `PLANNER_TARGETS` & `windows_agent`). |
| `agent_tasks.py` | Added `has_hard_block()` separating destructive/shell blocks from legacy regex `SOFT_BLOCK` (`don't`/`never`) and allowing safe `"execute ... tests"` phrasing. |
| `workflows.py` | Prevented `project_goal()` from capturing mixed cross-domain requests (e.g., project + timer/volume/apps). |
| `command_router.py` | Fixed `project_flow` `None` payload crash (`V08`); routed exclusions & `"execute ... tests"` to cloud interpretation via `has_hard_block()`; unified `window_action` through `general_reasoner.control_plan()` for consistent prerequisite recovery. |
| `intent_guard.py` | Added conservative fuzzy app typo tolerance (`cutoff=0.82`, len ≥ 5); replaced blind negation veto with violation-only check; added symmetric app+system conflict veto (`S07`); fixed `un-minimize`, mid-sentence app/timer corrections, paused-music implicit target, adjacent `unmute`+`set`, `builds?`/`compil\w*`, and semantic-reviewed implicit utility opens. |
| `general_reasoner.py` | Upgraded `review_effects()` with full privacy-safe snapshot metadata, mutating-only proposal filtering, `verdict.get("matches") is True and "steps" not in verdict` (still blocking substitution), and clearer blind directional audio rules; enabled Chrome prerequisite recovery on `MISSING_PREREQUISITE`; allowed `window_action` in `control_plan()`. |
| `llm_resilience.py` | Fail-fast immediately on HTTP 429 when `x-should-retry: false` or `Retry-After > 15s`. |
| `test_phase411_fixes.py` | Added 12 offline deterministic regression tests covering every discovered defect (`318/318` total unit tests passing). |

---

## 3. Honest Assessment (1–10) & Verification Status Matrix

Every score is grounded in measured Phase 4.11 live LLM results (`benchmark_411_summary.json`) rather than unit-test pass counts alone.

| Dimension | Rating (1–10) | Status | Measured Evidence & Rationale |
|---|---:|---|---|
| **Architecture** | **8.0 / 10** | `VERIFIED END TO END` | Clean separation between LLM interpretation, deterministic validation (`intent_guard`), standardized adapters (`adapter_registry`), unified DPAPI memory, and `run_scope` budgets. Remaining friction: `review_effects()` doubles API calls/latency and still causes false vetoes; some specialist routes (`workflows`, `goal_engine`, `semantic_intent`) still overlap `general_reasoner`. |
| **Natural-Language Understanding** | **8.0 / 10** | `TESTED WITH LIVE LLM` | Live DeepSeek V4.1 Flash raw LLM accuracy reached **92.06%** (Pass 1), **93.89%** (Replay), and **95.65%** (`44/46`) on the completely unseen 55-task holdout. Real end-to-end score is **85.45%** (`47/55`) on unseen holdout because validation/routing still blocks a few indirect phrasings (`H04`, `H26`, `H33`, `H34`). |
| **Context Engineering** | **8.5 / 10** | `TESTED WITH LIVE LLM` | Controlled 20-task ablation showed **+20.0% lift** (`60.0%` → `80.0%`) with lower median latency (`5.42s` → `4.75s`) and fewer tokens (`58,973` → `57,276`), with **`0` private leaks** across all `365` evaluated runs (`155 + 155 + 55`). |
| **Memory** | **8.5 / 10** | `VERIFIED END TO END` | Conversational memory achieved **95.0%** (`19/20`) on replay and **87.5%** (`7/8`) on unseen holdout (`0` cross-session/private leaks). Remaining gap: pronoun dev follow-ups (`"run them again"` in `M11`/`H26`) still fail `intent_guard`'s literal `"test"`/`"build"` check. |
| **Planning** | **8.5 / 10** | `TESTED WITH LIVE LLM` | Multi-step cross-app tasks jumped from **55.0%** (`11/20`) to **100.0%** (`20/20`) on replay and **83.33%** (`5/6`, `6/6` excl. fixture init bug `H39`) on unseen holdout. Occasional unnecessary `depends_on` edges (`H49`) or over-helpful extra steps (`H33`). |
| **Tool Selection** | **9.0 / 10** | `TESTED WITH LIVE LLM` | `0` tool-selection failures in replay (`155/155` tool selection) and `55/55` (`100%`) in unseen holdout; `0` invented/disallowed tools accepted. |
| **Desktop Automation** | **8.0 / 10** | `VERIFIED END TO END` | Replay **93.33%** (`14/15`), Holdout **83.33%** (`5/6`). Real UIA/Win32 desktop control verified in Phase 4.2/4.6; Phase 4.11 effects simulated. Remaining edge case: `"File Explorer"` contains `"file"`, triggering `_needs_interpretation`'s `\bfiles?\b` local-only filter (`H04`). |
| **Browser Automation** | **8.5 / 10** | `VERIFIED END TO END` | Replay **93.33%** (`14/15`, 1 API JSON error), Holdout **100.0%** (`5/5`), zero-vision YouTube + prompt-injection resistance verified live in 4.3/4.8 and under live LLM in 4.11. |
| **Developer Assistance** | **8.5 / 10** | `VERIFIED END TO END` | Replay **93.33%** (`14/15`, where `V11` smartly caught Maven-vs-Gradle mismatch), Holdout **100.0%** (`5/5`). Real Spring Boot Maven/Git workflows verified in 4.5/4.8.5; simulated in 4.11. |
| **Autonomous Execution** | **7.5 / 10** | `TESTED WITH LIVE LLM` | Strong on multi-step cross-app and dev goals; weaker on highly implicit intentions without literal keywords (**86.67%** replay, **50.0%** raw / **66.7%** excl. `H30` assertion strictness on unseen holdout) because deterministic guards still expect literal theme/app words. |
| **Failure Recovery** | **7.5 / 10** | `TESTED WITH LIVE LLM` | Replay **86.67%** (`13/15`), Holdout **60.0%** (`3/5`). Strong replay-safety (`0` duplicate writes on timeouts/permissions in holdout; `0` infinite loops). Weaknesses: LLM sometimes links independent steps via `depends_on` (`H49`), and Chrome prerequisite recovery after `open_if_missing=False` does not upgrade to opening YouTube (`H47`). |
| **Verification** | **8.5 / 10** | `VERIFIED END TO END` | `0` unauthorized actions on replay (`0/155`) and holdout (`0/55`); `0` private leaks across all runs. False-success reporting dropped `7 → 1` on replay (`99.35%` truthfulness), `3/55` (`94.55%`) on holdout (mostly status/assertion strictness on `H26`/`H30`/`H39`). |
| **Overall Reliability** | **7.8 / 10** | `TESTED WITH LIVE LLM` | **94.19%** post-fix replay (`146/155`) and **85.45%** (`47/55`) on genuinely unseen holdout with OpenRouter DeepSeek V4.1 Flash at ~$0.00026/task (`$0.041` for 155 tasks). **Major operational caveat:** Groq free `on_demand` tier (`100 RPD`) hit hard daily rate limits after ~50 commands due to 2-call `review_effects()`, yielding only **14.0%** availability on the 50-task Groq run. |

### Capability Status Legend Breakdown
- **`VERIFIED END TO END`**: Core desktop shell, DPAPI storage, unified memory (`memory/`), Context Engineering, UIA/Win32 desktop control, zero-vision Chrome/YouTube control, Spring Boot Maven/Git workflows, Spotify playback, and Phase 4.10/4.11 automated regression suite (`318/318`).
- **`TESTED WITH LIVE LLM`**: Full Phase 4.11 production pipeline (`command_router` → `MemoryManager` → `ContextEngineer` → `general_reasoner` → `intent_guard` → `review_effects` → `failure_recovery`) on OpenRouter `deepseek/deepseek-v4.1-flash` (`385` total live simulated scenarios across Pass 1, Ablation, Replay, and Holdout) and Groq `openai/gpt-oss-120b` (`50` stratified scenarios, quota-limited).
- **`TESTED WITH MOCKS`**: Multi-monitor physical display topology, DPAPI checkpoint corruption recovery, and Groq→OpenRouter interactive UI approval dialog under live 429.
- **`PARTIALLY IMPLEMENTED`**: Common execution unification (`workflows` & `goal_engine` still maintain separate planners alongside `general_reasoner`); implicit intention validation (`theme_set` / pronoun dev follow-ups still require literal words).
- **`UNVERIFIED`**: Live interactive desktop voice + multi-turn acceptance on the Phase 4.11 build (Phase 5 voice work has not started); full 155-task Groq `openai/gpt-oss-120b` benchmark (blocked by Groq's 100 RPD free quota).
- **`MISSING`**: Email/messaging, file deletion/shell automation, arbitrary form submission without user confirmation, multi-project workspace switching across arbitrary unregistered folders, and automatic arbitrary code repair beyond bounded diagnostics/patches.
