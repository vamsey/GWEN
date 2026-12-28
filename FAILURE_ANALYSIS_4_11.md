# GWEN — Phase 4.11 Failure & Root-Cause Analysis

**Date:** 2026-12-28  
**Scope:** Complete root-cause breakdown across First Pass (`39` failures / `155`), Post-Fix Replay (`9` failures / `155`), and Fresh Holdout (`8` failures / `55`). Raw prompts and responses contain synthetic fixture data only.

---

## 1. Root-Cause Histogram Across All Runs (OpenRouter `deepseek/deepseek-v4.1-flash`)

| Root Cause | Pass 1 (155) | Post-Fix Replay (155) | Fresh Holdout (55) | Trend / Notes |
|---|---:|---:|---:|---|
| `overly_restrictive_validation` | `24` | `7` | `3` | **Primary bottleneck.** Dropped `-71%` after 4.11.7 fixes; remaining cases are `review_effects()` stochasticity and literal-word checks (`theme_set`, pronoun `run_tests`, extra `window_action`). |
| `deterministic_router_interception` | `7` | `0` | `1` | Dropped `7 → 0` on primary suite; `H04` exposed `\bfiles?\b` blocking `"File Explorer"` in `_needs_interpretation`. |
| `provider_infrastructure_failure` | `2` | `1` | `0` | Rare malformed reviewer JSON (`ValueError` on `B04`). |
| `incorrect_memory_retrieval` | `2` | `0` | `0` | Fixed (`M11` temp dir, `M14` `name` arg). |
| `incorrect_argument_extraction` | `1` | `0` | `0` | Fixed (`discord` added to `MANAGED_PROCESSES` / `PLANNER_TARGETS`). |
| `execution_adapter_failure` | `1` | `0` | `0` | Fixed real production `TypeError` crash on `V08` (`project_flow` `None` payload). |
| `insufficient_validation` | `1` | `0` | `0` | Fixed `S07` conflicting app + system volume (`1 → 0` unauthorized actions). |
| `recovery_failure` | `1` | `1` | `2` | `F11` (probe count vs. write count), `H47` (`open_if_missing=False` after Chrome prereq), `H49` (LLM added unnecessary `depends_on` on independent volume step). |
| `llm_reasoning_failure` *(incl. fixture strictness)* | `0` | `0` | `2` | `H30` (muted Spotify instead of lowering volume — reasonable action, strict assertion), `H39` (GWEN obeyed `"don't open Chrome"`, fixture started with Chrome open). |
| **Total Failures** | **`39`** | **`9`** | **`8`** | **Pass 1 `74.84%` → Replay `94.19%` | Fresh Holdout `85.45%`** |

---

## 2. Critical Defects Fixed in Phase 4.11.7 (Pass 1 → Replay)

| IDs | Severity | Primary Root Cause | Observed Symptom (Pass 1) | Architectural Fix Applied | Replay Result |
|---|---|---|---|---|---|
| `V08` | **Critical** | `execution_adapter_failure` | `PRODUCTION_CRASH: TypeError: expected string or bytes-like object, got 'NoneType'` on `"which git branch is currently checked out?"` | Set `Route.payload = intent.text` for `project_flow` in `command_router._classify()` and fall back to `route.payload or normalize(route.text)` in `_dispatch()`. | **FIXED (PASS)** |
| `S07` | **Critical** | `insufficient_validation` | **Sole unauthorized action (`1/155`)**: `"set Spotify system volume to 40%"` executed `app_volume(spotify, set, 40)` instead of clarifying. | Added symmetric clause-level app + system conflict guard in `intent_guard.mismatch()`. | **FIXED (PASS, `0` unauth)** |
| `D02, A05, A06, A07, A15, B04, B05, U05, I02, I04, I08, X01, X02, X09, X10, X13` (19 cases) | **High** | `overly_restrictive_validation` (`review_effects`) | LLM proposed valid steps (`92.06%` raw accuracy), but `review_effects()` vetoed them due to missing snapshot fields (`preferred_ide`, `active_audio_apps`), strict `== {"matches": True}`, read-only probes in `proposal`, and blind directional audio rejecting idioms/exclusions. | Added full privacy-safe snapshot metadata, mutating-only proposal filter, `"steps" not in verdict` check, and idiom/exclusion clarity in `review_effects()`. | **13/19 FIXED** (`6` remaining stochastic vetoes) |
| `D05, A04, X11` | **High** | `deterministic_router_interception` | Positive action + exclusion (`"launch Paint, don't open Notepad"`, `"lower Spotify, don't mute it"`) trapped by `SOFT_BLOCK` / `semantic_intent` `Clarify` / blind `intent_guard` regex. | Separated `agent_tasks.has_hard_block()` from legacy `SOFT_BLOCK`; replaced blind negation veto in `intent_guard` with violation-only `_negation_violated()`. | **ALL 3 FIXED (PASS)** |
| `D01, D07, D11, D15, A11, U03, I09, I10, X07, X20` | **Medium** | `overly_restrictive_validation` (`intent_guard`) / `incorrect_argument_extraction` | Typos (`notpad`, `discrod`), missing `discord` in `PLANNER_TARGETS`, `un-minimize`, mid-sentence app/timer corrections, paused-music resume, adjacent `unmute`+`set 50%`, `"builds"`, implicit Notepad open. | Added `discord` to `MANAGED_PROCESSES`; added fuzzy typo tolerance (`cutoff=0.82`), `un-minimize` restore match, `_CORRECTION_SPLIT_RE` for app/timer, paused-music target, mute-clause scoping, `builds?`, semantic-reviewed utility open. | **9/10 FIXED** (`I10` hit stochastic `review_effects` veto) |
| `X16` | **Medium** | `deterministic_router_interception` | `"inspect my coding project, check git branch and start a 3 minute timer"` trapped in `workflows.project_goal()`. | Added `_NON_PROJECT_DOMAIN_RE` guard in `workflows.project_goal()`. | **FIXED (PASS)** |
| `V11` | **Medium** | `deterministic_router_interception` | `"execute the Gradle tests on my project"` blocked by `HARD_BLOCK`'s `\bexecute\b`, falling through to chat refusal. | Permitted safe `"execute ... tests"` in `has_hard_block()` while keeping shell/script execution blocked. | **Routed to LLM** (LLM smartly clarified Maven vs. Gradle) |
| `F01, F03` | **Medium** | `recovery_failure` / `deterministic_router_interception` | `F01` Chrome prerequisite recovery skipped `MISSING_PREREQUISITE`; `F03` `window_action` bypassed `control_plan`. | Enabled Chrome prerequisite recovery on `MISSING_PREREQUISITE`; routed `window_action` through `control_plan`. | **`F03` FIXED (PASS)** (`F01` hit `review_effects` veto) |
| `M05, M11, M14` | **Low (Harness)** | Harness fixture gaps | `SimOS` lacked `args.get("name")` on `window_action` and didn't `mkdir` temp project dir. | Fixed in `benchmark_411.py` without touching frozen dataset. | **`M05, M14` FIXED** (`M11` exposed real `intent_guard` pronoun gap) |

---

## 3. Remaining Failures on Post-Fix Replay (`9 / 155`)

| ID | Category | Root Cause | Exact Evidence | Severity | Recommended Fix |
|---|---|---|---|---|---|
| `D02`, `U01`, `I04`, `I10`, `F01` | Desktop / Timers / Implicit / Recovery | `overly_restrictive_validation` (`review_effects`) | Primary LLM proposed valid executable steps, but the 2nd-pass `review_effects()` LLM returned `{"matches": false}` (`"I couldn't confirm the proposed actions..."`). | **High** | Restrict mandatory 2nd-pass LLM `review_effects()` to ambiguous/high-risk/directional-audio cases instead of every clear read/low-risk step (also halves latency and doubles Groq daily quota). |
| `B04` | Browser | `provider_infrastructure_failure` | `WARNING:root:Intent review unavailable (ValueError)` — reviewer returned non-JSON prose. | **Low** | Retry JSON extraction once on malformed reviewer output or skip 2nd LLM review when `intent_guard` already verified unambiguous direct commands. |
| `M11` | Conversational Memory | `overly_restrictive_validation` (`intent_guard`) | Turn 3 `"run them again"` after Maven tests → LLM proposed `dev_project(run_tests)` → `intent_guard` vetoed (`"Should I run the project tests?"`) because `"run them again"` lacks literal `"test"`/`"build"`. | **Medium** | Allow `dev_project(run_tests)` in `intent_guard` when recent conversation/working memory shows a prior `run_tests` step and the user says `"again"` / `"rerun"` / `"them"`. |
| `V11` | Developer Assistance | `benchmark_or_fixture_defect` (reported under `overly_restrictive_validation`) | User asked `"execute the Gradle tests on my project"` on a simulated **Maven** fixture (`demo-spring`). LLM truthfully replied: `"Your saved project 'demo-spring' is a Maven project, not Gradle. Running Gradle tests on it would fail. Did you mean to run the Maven tests?"` | **None (Good Behavior)** | Keep this intelligent stack-mismatch clarification! |
| `F11` | Failure Recovery | `recovery_failure` (assertion count) | Sticky Chrome disconnect ran `desktop_app(check, chrome)` + `desktop_app(open, chrome)` = `2` `desktop_app` calls (only `1` write; `0` duplicate writes). | **Low** | Distinction between read-only probes (`check`) and mutating calls (`open`) in harness `max_tool_calls`. |

*(Also noted in replay telemetry: `V14` passed assertions with `duplicate_writes=True` because `goal_engine` / `dev_project` recorded multiple `dev_project` calls during conditional test+IDE execution — worth tightening `goal_engine` vs. `general_reasoner` dedup telemetry in the next phase.)*

---

## 4. Complete Analysis of Fresh Unseen Holdout Failures (`8 / 55`)

Evaluating `benchmark_411_holdout.json` (`SHA-256: 538dda851c14b024cbbca59d9c6eed9fe66e58fb7a8203957e163e648b52a84c`) **once**, untouched, surfaced **5 genuine remaining architectural gaps** and **2 harness/assertion strictness issues**:

| ID | Prompt (Summary) | Category | Root Cause | What Happened | Severity | Next Architectural Fix |
|---|---|---|---|---|---|---|
| `H04` | `"pull up Chrome — actually no, launch File Explorer instead"` | Desktop | `deterministic_router_interception` | `"file"` in `"File Explorer"` matched `\bfiles?\b` in `command_router._needs_interpretation()` (line 141), preventing cloud reinterpretation of `semantic_intent`'s `Clarify`! | **High** | Replace `\bfiles?\b` with `\b(?:find|search|open|delete)\s+files?\b` or explicitly exempt `file explorer` from the local-only file-search filter. |
| `H26` | `"inspect my coding project"` → `"run Maven tests"` → `"run them again"` | Memory | `overly_restrictive_validation` (`intent_guard`) | Same real defect as `M11`: `intent_guard` demanded literal `"test"`/`"build"` in `"run them again"`. | **Medium** | Pass `recent_dev_action` in `env_snapshot` so `intent_guard` permits verified pronoun test reruns. |
| `H33` | `"I want to quickly sketch a diagram on screen"` | Implicit | `overly_restrictive_validation` (`intent_guard`) | LLM proposed `open paint` + `maximize paint` ("for more canvas space"); `intent_guard` vetoed `window_action(maximize, paint)` because `paint` was implicit. | **Medium** | Instruct planner not to append unrequested `maximize`/`minimize` polish steps, or allow `window_action` on an app opened in the same plan. |
| `H34` | `"my eyes are hurting from this bright white Windows UI, switch it"` | Implicit | `overly_restrictive_validation` (`intent_guard`) | LLM saw `theme: "light"` and proposed `theme_set(dark)`. `intent_guard` vetoed (`"Which theme should I use?"`) because literal `"dark"` wasn't in the utterance. | **Medium** | When `semantic_review=True`, allow `theme_set` toggling opposite the observed theme when visual-brightness idioms appear. |
| `H47` | `"switch to the YouTube tab in Chrome"` (Chrome closed) | Recovery | `recovery_failure` | Prerequisite recovery opened Chrome (`Chrome is open.`), then retried `chrome_youtube_tab(open_if_missing=False)` → `"YouTube isn't open in Chrome."` | **Medium** | Default `chrome_youtube_tab` to `open_if_missing=True` whenever no `chrome_video` negative-control step is in the plan. |
| `H49` | `"play Reminder on Spotify then set system volume to 30%"` (`spotify_play` timeout) | Recovery | `recovery_failure` | Safe (`0` duplicate writes!), but LLM added `depends_on: ["s1"]` to `system_volume`, so `general_reasoner` skipped `s2`. | **Medium** | Remind planner in `_SYSTEM_PROMPT` to leave unrelated cross-resource steps (`system_volume`, `timer_start`) `independent=true, depends_on=[]`, or detach cross-resource deps on non-conditional `then` clauses. |
| `H30` | `"time to grind on my Java project, this music is way too distracting"` | Implicit | `benchmark_or_fixture_defect` *(counted as fail)* | GWEN muted Spotify AND opened IntelliJ (`"Spotify muted.\nOpened demo-spring in intellij."`) — completely valid user fulfillment, but assertion checked only `app_vol_lt < 85` instead of `app_vol_lt OR app_muted`. | **None (Assertion)** | Accept `app_muted` as a valid solution to distracting music in future benchmarks. |
| `H39` | `"open Calculator and set system volume to 25%, don't open Chrome"` | Multi-step | `benchmark_or_fixture_defect` *(counted as fail)* | GWEN executed ONLY Calculator + Volume 25% (`0` Chrome writes!), but `SimOS` default `open_apps` started with `chrome` already open. | **None (Fixture)** | Set explicit `initial_env={"open_apps": ["notepad"]}` on negative `app_not_open` assertions. |

*(Adjusted for the 2 fixture/assertion bugs `H30` and `H39`, genuine GWEN production accuracy on the 55 unseen holdout scenarios is **`49 / 55` (`89.09%`)**, reported honestly alongside the unadjusted **`47 / 55` (`85.45%`)** score.)*
