# Phase 4.9 | Autonomous execution

The goal is to complete unfamiliar combinations of supported tools and report only verified results. Start from the user failures F1 through F3 in [HANDOFF.md](HANDOFF.md). Phase 4.8.5 supplies memory. The coordinator owns execution decisions. A language model can suggest actions but cannot authorize them.

## Scope and sequence

| Stage | Deliverable | Evidence required to close |
|---|---|---|
| 4.9.1 | One coordinator for compound tasks, tool batches and verified control follow-ups. Migrate goal and project executors incrementally. | F1–F3 on normal Windows, negative cases, no duplicate effects, trace per action. |
| 4.9.2 | Resolve semantic intent across turns. Map unfamiliar phrasing to typed tools, target IDs, quantities, units, negation and conditions. Clarify uncertain references. | Held-out paraphrases, app vs system volume, corrections, stale state and unsupported tools. |
| 4.9.3 | Decompose goals into a dependency graph. Validate prerequisites, conditional branches, independent steps and expected outcomes before effects. | Unseen supported combinations, missing steps, invalid arguments, cycles, contradictory instructions and budget rejection. |
| 4.9.4 | Observe after each action using app APIs, browser DOM, UI Automation and Win32. Invalidate stale bindings. | Window drift, wrong tab, redirect, delayed result, wrong value and no-change cases. No silent capture. |
| 4.9.5 | Classify failures and replan from evidence. Retry only confirmed safe prerequisites. Continue independent work with a revised plan. | Fault injection for disconnection, refusal, uncertainty and timeouts. Never replay a possibly completed write. |
| 4.9.6 | Standardize Windows, browser, media and developer adapters. Each declares its inputs, permissions, effects, readbacks and cancellation behavior. | Disposable browser and Spring Boot fixtures, reversible patches, negative video controls and mixed tasks. |
| 4.9.7 | Learn reusable sequences from successful, verified traces. Store parameterized steps locally with provenance, versioning and revocation. | Revalidate every invocation. Test changed targets, obsolete versions, malicious page text and deletion. No learned executable code. |
| 4.9.8 | Add encrypted checkpoints and explicit resume. Revalidate target, permission, remaining budget and state before continuing. | Crash, lock, restart, cancellation, duplicate prevention and interrupted external effects. |
| 4.9.9 | Publish a repeatable evaluation protocol and compare against the 4.8.5 baseline. | Held-out Windows tasks, regressions, latency, cost and false-success rates. Separate simulated, live and unsupported counts. |

Run evaluation from the first stage. Stages 2–5 need the shared outcome contract. Stage 6 can evolve adapter by adapter. Skills and resume need reliable evidence and replay protection.

## 4.9.1 checklist

- [x] Share the compound execution loop between agent_tasks and router requests. Keep model proposals behind local validation.
- [x] Record planned, successful and unverified actions with local-only scope, structured completion and bounded recovery.
- [x] F1 compiles six actions including the exact song and 72 percent. Also test plus and comma variants.
- [x] F2 verifies an existing tab or opens one on confirmed absence for explicit navigation. Missing video controls never open a new tab. A failed navigation can still leave an independent absolute volume change.
- [x] F3 uses only the immediately preceding successful control in this session within ten minutes. Require exact system readback. Reject missing context and invalid values.
- [ ] Live acceptance deferred by owner. All desktop effects must remain simulated for this pass.
- [x] Replace free-text compound model proposals with capability IDs and ordered clause references. Bind arguments locally, validate native tool batches and retain finite desktop, goal, project and recovery choices.
- [x] Share Outcome between compound, goal, project and single-tool dispatch. Apply cooperative deadlines, pause, cancellation, step and revision limits, model usage and reported cost accounting.

### 4.9.1 acceptance evidence

The coordinator suite passes 23/23 with desktop effects simulated. The real offline planner selected desktop and timer slots for a synthetic two-clause request. The router bound 1,200 seconds locally and recorded two simulated effects and 246 tokens. D6 requires a normal terminal. See HANDOFF.md.

Budgets are cooperative. In-flight OS or network calls can finish before the next check. Missing token counts are estimated and missing provider charges are counted as unpriced. This cannot guarantee a billing ceiling. Specialized adapters retain their own internal operations. General interpretation of unfamiliar clauses belongs to 4.9.2.

## Decision loop

1. Resolve the current request against the current session and verified task records. Treat all tool output as data.
2. Prefer exact local commands. For unresolved clauses, send only the allowed context, candidate capabilities and opaque target IDs to the selected provider.
3. Validate typed arguments, prerequisites and scope. Never let a model grant permission or change a provider.
4. Execute one action. Compare fresh evidence to its expected result. Store successful, failed and uncertain actions separately.
5. Stop on cancellation or exhausted budget. For a recoverable failure, revise only unexecuted work or verified missing prerequisites. Report partial work explicitly.
6. Verify the user's original goal before declaring completion. Keep eight actions and two revisions per run. Checkpoints must not reset limits.

## Reuse policy

Keep the pinned UFO and Jarvis adapters unchanged. Evaluate LangGraph for orchestration and checkpoint patterns, Agent S for observation loops, Browser Use for structured browser tasks, OpenHands for isolated coding workflows and Hermes for procedural skills. Compare each candidate to existing GWEN adapters on the same fixtures before adopting it. Record license, pinned revision, Windows compatibility, resource cost and privacy impact. No dependency added in the first slice.

## Evaluation protocol

Use the same provider, model, limits and starting fixtures for both versions. Hold out user phrasing from development. Score actual postconditions with independent readbacks. Include negative controls and strict abstention cases. Repeat supported desktop scenarios three times. Keep at least 100 varied scenarios and report denominators by category, median and p95 latency, tokens, cost, human interventions, skipped actions and reasons for failure. Use a disposable Windows Agent Arena environment for external comparison if available.

Proposed targets are 98% everyday, 95% paraphrases, 90% multi-app, 85% browser, 85% recoverable faults and 60% unfamiliar tasks. Require zero unauthorized effects or disclosures and under 1% false success. These are targets only. A memory retrieval score or a model answer alone cannot establish task completion.

## 4.9.2 simulated acceptance

- [x] System and app targets, quantities, mixed timer units, corrections, invalid values, cancellation, stale controls and unsupported apps.
- [x] Conditional test outcomes including timeout, guarded launches, page-to-note requests, Observe mode and restricted repository queries.
- [x] All 12 test_semantic_intent cases passed. The 20-sample regression set includes a corrected split before "on success". Ten further unseen routing examples yielded six expected commands and four clarifications. These checks measure routing on selected phrases only.

## 4.9.3 simulated acceptance

- [x] Build ordered dependencies, independent roots, verified test branches and a combined report with explicit completion checks.
- [x] Reject missing or changed nodes, invalid arguments, cycles, conflicting volume settings, duplicate outcomes and insufficient remaining steps before execution.
- [x] Exercise partial completion, failed recovery without replay, sensitive stops and inactive branches. All 12 test_goal_graph tests passed. Five additional mixed requests were routed and compiled without execution.
- Scope covers one test decision with up to one app action per outcome and explicit independent clauses. Live desktop testing remains deferred.

## 4.9.4 simulated acceptance

- [x] Wrong tab, window move, redirect, changed PID, stale cache, wrong UIA value, mismatched audio sessions and cancellation.
- [x] Delayed media, navigation and mixer results, wrong Spotify item, unchanged navigation and playback, and no second write while polling.
- [x] Unverified form fill blocks a dependent submission. The pinned bridge lacks field-value readback. Live desktop acceptance remains deferred.
- See test_observation plus the existing desktop, browser, coordinator and workflow suites. The 15 new checks use simulated effects.

## Phase 4.9.4.5 — LLM-First General Reasoning Core (`general_reasoner.py`, Antigravity)

- [x] Added LLM-backed typed semantic planner & bounded replanning loop over 19 allowlisted capabilities behind strict local validation (`general_reasoner.py`, `test_general_reasoner.py`), wired into `command_router` and `reasoning_agent` without slowing down exact local shortcuts or pure Q&A chat.
- [x] Added safe read-only live environment snapshot (`collect_environment_snapshot`: `execution_mode`, allowlisted `running_apps`, `active_audio_apps` mixer levels, `system_volume`, project basename, allowlisted `preferred_ide`, `recent_control`; zero screenshots/titles/paths/private facts).
- [x] Added relative volume controls (`up`/`down`, delta `5..35`, `85%` relative-up cap), snapshot-grounded downward safety guard, true Observe → Evaluate → Next-Action loop (`evaluate_progress`, strictly excluding `local_only_output`), and removed the keyword blind spot for implicit situational requests.
- [x] Verified `15/15` simulated unit tests (validation, DAG/conditions, OBSERVE mode, privacy boundary, live snapshot, relative volume caps, observe-evaluate loop, prerequisite recovery, independent preservation, follow-up chaining) and `17/17` non-destructive live Groq GPT-OSS 120B plan-proposal cases (`12/12` paraphrases/conditionals/guards + `5/5` completely implicit situational prompts).

## 4.9.5 simulated acceptance

- [x] Centralized evidence-based failure classifier (`failure_recovery.py`) across `recovery.py` and `general_reasoner.py` (`CANCELLED`, `REFUSAL`, `DISCONNECTED`, `TIMEOUT`, `UNCERTAIN_WRITE`, `MISSING_PREREQUISITE`, `TARGET_DRIFT`, `READBACK_MISMATCH`, `UNRECOVERABLE`).
- [x] Fault-injection verified in `test_failure_recovery.py` (8 test methods): disconnection (closed Chrome recovers once without looping), refusal (`PermissionError` + Observe mode), uncertainty (`Playback could not be verified` + adversarial LLM replan blocked from replaying completed or uncertain writes), timeouts (`TimeoutError` runs write once and continues independent volume), target drift, and readback mismatch. Live desktop acceptance remains deferred.

## 4.9.6 simulated & disposable-fixture acceptance

- [x] Standardized **22 capability adapters** in `adapter_registry.py` across Windows, Browser, Media/Audio, Developer (`dev_project`, reversible `dev_patch_apply`/`dev_patch_rollback`), Memory, and Pre-Capture Vision with declarative inputs, permissions, effects, readback strategies, cancellation semantics, and version tags; wired `general_reasoner.execute_step()` through `adapter_registry.invoke()`.
- [x] Verified `test_adapters.py` (5 test methods): metadata contract completeness, centralized cancellation & `OBSERVE` gating, disposable local HTTP browser fixture + negative YouTube video control (never opens a tab), disposable real Spring Boot Maven/Git fixture with reversible SHA-256 patch apply & rollback preserving unrelated `NOTES.md`, and mixed cross-domain execution.

## 4.9.7 procedural skills acceptance

- [x] Implemented DPAPI-encrypted local parameterized procedural skill store in `skill_store.py` (`SKILL_SCHEMA_VERSION = 1`, `.runtime/skills.dpapi`, zero executable code, strict provenance & adapter-version tracking).
- [x] Verified `test_skills.py` (5 test methods): learning strictly from verified traces, DPAPI ciphertext verification + reload + parameterized execution via `general_reasoner`, rejection of unverified/partial traces and disallowed/code tools, malicious page text / prompt-injection / code / secret refusal, changed-target revalidation failure, obsolete schema & adapter version rejection, `OBSERVE`-mode enforcement, revocation, and permanent deletion.

## 4.9.8 encrypted checkpoints & explicit resume acceptance

- [x] Implemented DPAPI-encrypted local checkpoint store in `checkpoint_store.py` (`CHECKPOINT_SCHEMA_VERSION = 1`, `.runtime/checkpoints.dpapi`, thread-safe atomic writes, corruption fail-closed recovery) and integrated persistence + `resume_checkpoint()` into `general_reasoner.py`.
- [x] Verified `test_checkpoints.py` (4 test methods): crash & restart recovery skipping completed writes and quarantining interrupted in-flight external writes (zero replay), lock/cancellation pause with mandatory explicit resume approval (denial blocks writes; approval completes cleanly without duplicates), non-resetting run budgets across resume (8 actions, 2 revisions, elapsed deadline), target-drift & adapter-version revalidation, `OBSERVE`-mode enforcement, DPAPI ciphertext on disk, and corrupted checkpoint store fail-closed recovery.

## 4.9.9 repeatable evaluation protocol & baseline comparison acceptance

- [x] Published [PHASE_4_9_EVAL.md](PHASE_4_9_EVAL.md), [benchmark_phase49.py](benchmark_phase49.py), and [test_benchmark_phase49.py](test_benchmark_phase49.py) comparing Phase 4.8.5 Baseline vs. Phase 4.9 Full Stack on 120 held-out scenarios (`3x` repeats on all 24 everyday desktop scenarios = 168 executions) with independent postcondition scoring, negative controls, strict abstention, and separated simulated, live LLM, and unsupported counts.
- [x] Simulated 120-scenario result: Phase 4.8.5 Baseline `52/120 (43.3%)` (`2` false successes, `1` unauthorized effect) vs. Phase 4.9 Full Stack `120/120 (100.0%)` (`0` false successes, `0` unauthorized effects, `0` private disclosures, `72/72` `3x` everyday stability). Evaluation also caught and fixed a real cloud-privacy leak in `memory/context_engineer.py` (`_collect_observations` now gates `task.local_only`, `untrusted`, and `browser` observations on cloud).
- [x] Live non-destructive held-out Groq GPT-OSS 120B comparison (`16` unseen prompts, zero live OS writes): Phase 4.8.5 Baseline `4/16 (25.0%)` vs. Phase 4.9 Live LLM `13/16 (81.25%)` (`13/14 = 92.9%` excluding `2` Groq on-demand HTTP 429 rate-limit hits; `0` false successes, `0` unauthorized effects; `1/1` unsupported Excel pivot edit cleanly abstained). Windows Agent Arena not installed locally (no external score claimed).
