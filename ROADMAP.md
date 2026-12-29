# GWEN development roadmap

## Phase 4.9 | Complete (Simulated + Disposable-Fixture + Live Non-Destructive LLM Verified)

See the [nine-stage plan](PHASE_4_9.md) and [evaluation report](PHASE_4_9_EVAL.md). The 4.8.5 memory work and its two follow-up fixes precede this stage.

- [x] Start 4.9.1 with shared compound execution and simulated F1, F2 and F3 regressions.
- [x] Implement the 4.9.1 capability registry, coordinated results, shared limits and simulated regression checks.
- [ ] Live F1 through F3 acceptance deferred by owner. D6 and Git synchronization require a writable normal Windows session.
- [x] Implement 4.9.2 intent resolution and verify supported paraphrases, corrections and conditions in simulation.
- [x] Implement 4.9.3 dependency graphs, independent steps and conditional branches with simulated acceptance.
- [x] Implement 4.9.4 structured result checks and stale target rejection with simulated acceptance.
- [x] Implement 4.9.4.5 LLM-First General Reasoning Core (`general_reasoner.py`) with live environment snapshot, relative controls, Observe→Evaluate loop, and `17/17` live non-destructive Groq 120B checks.
- [x] Implement 4.9.5 evidence-based failure classification and safe replanning (`failure_recovery.py`) with fault-injection tests for disconnection, refusal, uncertainty, timeouts, drift, and zero write replay.
- [x] Implement 4.9.6 standardized Windows, browser, media, and developer adapters (`adapter_registry.py`) verified with disposable browser & Spring Boot fixtures, reversible patches, negative video controls, and mixed cross-domain tasks.
- [x] Implement 4.9.7 DPAPI-encrypted local parameterized procedural skills (`skill_store.py`) with provenance, versioning, revocation, deletion, changed-target revalidation, and malicious-page-text defense.
- [x] Implement 4.9.8 DPAPI-encrypted checkpoints and explicit resume (`checkpoint_store.py`) with crash/lock/restart/cancel zero-replay quarantine, target/version/OBSERVE revalidation, and non-resetting run budgets.
- [x] Implement 4.9.9 repeatable evaluation protocol (`PHASE_4_9_EVAL.md`, `benchmark_phase49.py`, `test_benchmark_phase49.py`) comparing Phase 4.8.5 Baseline vs. Phase 4.9 Full Stack across 120 held-out simulated scenarios (`43.3%` -> `100.0%`, `0` false successes/unauthorized effects/private disclosures) and 16 unseen live non-destructive Groq GPT-OSS 120B prompts (`25.0%` -> `81.25%`; `92.9%` excl. 2 Groq HTTP 429 hits).


## Audit on 2026-12-28

Build 80d9021. Local main and GitHub main matched at review. A tick covers only the stated scope. Earlier live evidence is dated in [HANDOFF.md](HANDOFF.md) and [PHASE_4_CHECKLIST.md](PHASE_4_CHECKLIST.md). See [ARCHITECTURE.md](ARCHITECTURE.md) for implementation boundaries.

| Phase | Status | Remaining work |
|---|---|---|
| 1 | Delivered | Maintain the installed foundation |
| 2 | Partial | Broader integrations and project workflows |
| 3 | Accepted for supported workflows | Exact Notepad case waived |
| 4 | Implemented through 4.8, acceptance open | Live checks, broader goal coverage and owner sign-off |
| 5 | Baseline voice available | Quality measurement and improvements |
| 6 | Basic memory and routines available | Project resumption, preference controls and scheduling |

## Phase 1 · Foundation delivered

- [x] Windows 11 desktop shortcut, chat, independent notch, tray, voice and text input.
- [x] Local Vosk wake detection, Whisper transcription and Windows speech output.
- [x] Integrate the pinned UFO inspector for recognized windows, launching, focus and checks. Exercise worker timeout and cancellation.
- [x] Integrate the UFO host strategy in the original desktop planner. Validate local Qwen planning and mock Ollama and HTTPS planning adapters.
- [x] Pin Jarvis, adapt the streaming client, filter the registry and add direct Windows, media, mixer, file search, clipboard, screenshot, note and timer commands.
- [x] Support encrypted per-provider keys, local inference, Groq and DeepSeek. Retire Gemini from the selector.
- [x] User confirmed Chrome connection, Spotify Premium playback and playlist commands, Windows media and volume controls.

Historical measurements from the first implementation include a 2.94 s Notepad launch and a 1.72 s focus switch on 2026-12-26. The original local planner matched 20/20 expected plans across ten prompts repeated twice. Cold planning took 22.92 s, warm median 3.84 s, peak working set 1021 MiB and total CPU time 241.58 s. These figures are from different tests than the cloud comparison below.

- [x] Verify the permanent local Projects installation and desktop shortcut.
- [x] Deliver skyline chat, Pearl V2 and Classic themes. Verify both themes and live speaker metering on the earlier desktop build.
- [ ] Confirm the exact installed Chrome extension source path. A working connection alone cannot establish the path.

## Phase 2 | Integrations and development

- [x] Support Spotify, app volume, Chrome tab control, playback and selected browser workflows (Phases 3 and 4).
- [x] Detect saved projects, open IntelliJ or VS Code and run scoped Maven or Gradle profiles. Live Java evidence covers a disposable Maven project.
- [x] Provide Git status, branch, log and diff commands plus secret scanning, commit and approved push helpers tested against a disposable remote.
- [ ] Add GitHub issue workflows and broader repository integration.
- [ ] Extend file management, service controls, hardware diagnostics, web information and VLC.
- [ ] Connect Google services and external MCP tools.
- [ ] Validate legacy Ollama and generic HTTPS planning live if requested.

## Phase 3 · Supported workflows implemented

- [x] Route compound voice and typed commands ahead of single actions. Compile exact chains locally and validate model-proposed plans.
- [x] Review ordered steps, show progress, support cancellation and gate sensitive operations.
- [x] Verify supported desktop, playback, mixer, timer, tab and video outcomes. Test delayed windows and blocked operations.
- [x] User demonstrated a five-step workflow with Chrome, Notepad, Spotify playback, app volume and a timer. User also confirmed switching to an open YouTube tab and pausing its video.
- [x] Add local encrypted facts, reviewed routines, recent verified targets, conversational context and saved project folder resolution.
- [x] Add bounded replanning with approved alternatives, prerequisite repair and independent pending steps. Exercise synthetic recovery prompts on Groq, OpenRouter DeepSeek and local Qwen.
- [x] Compare online chat, tool selection and plan generation with both configured providers.
- [x] Run the [12-case acceptance pass](HANDOFF.md#run-the-acceptance-pass) on the Phase 3 build. Record evidence for context reset, project folder verification, mixer reordering, failure recovery and provider switching. *(Cases 1–3, 5–11, 12 OR 1/6 & Offline 1 passed live on `697f27a` after `SW_RESTORE` fix; Case 4 Paint substitute passed on `108e0ef`. Exact Notepad Case 4 waived by user on 2026-12-27 to preserve unsaved work.)*
- [x] Verify the alternate Spotify launch if the Windows Store edition is present. Record unavailable branches separately from passes. *(Verified live on `SpotifyAB.SpotifyMusic_zpdnekdrzrea0`: `recovery.alternative_launch` returned `(True, "Spotify is open.")`.)*

## Paired model benchmark

Historical live measurements from 2026-12-27, transcribed from the development session. One run per prompt per provider with alternating order. Synthetic prompts used a fresh chat agent. Tool calls and plans were evaluated without performing the proposed actions.

| Measurement | Groq GPT-OSS 120B | DeepSeek V4.1 Flash via OpenRouter |
|---|---:|---:|
| First text, median of five chats | 0.650 s | 1.747 s |
| Complete reply, median of five chats | 0.657 s | 1.941 s |
| Tool selection, median of two requests | 0.589 s | 1.268 s |
| Plan generation, median of three requests | 0.774 s | 1.748 s |
| Correct time and date tools | 2/2 | 2/2 |
| Correct validated plans | 3/3 | 3/3 |
| Requests completed | 10/10 | 10/10 |

Groq was faster in this sample. Direct model planning bypassed fast routing. Network time is included. Voice and desktop execution are excluded. This small comparison does not establish overall reasoning quality.

## Phase 4 | Vision and computer use

The [detailed checklist](PHASE_4_CHECKLIST.md) tracks 4.1 through 4.6. The earlier live runs predate the 4.7 and 4.8 routing changes.

- [x] Evaluate Jarvis vision and UFO capabilities against a vision-capable provider. Keep screen capture opt-in (`.runtime/vision.enabled` + per-capture `ReviewDialog`) and make the destination clear (`ai_settings.VISION_MODELS`, no silent cloud fallback).
- [x] Begin with a selected window and read-only explanations (`vision.py`). Test missing permissions, private content handling and cancellation (`test_vision.py`).
- [ ] Run live desktop read-only vision verification against a real visible window and evaluate visual fallback only where structured tools fall short, with verified effects and approval for sensitive actions.
- [x] 4.1 Structured UI Automation, local OCR, display safeguards and synthetic vision benchmarks. Cloud repeats were waived.
- [x] 4.2 UI Automation and bounded mouse and keyboard actions on a disposable test window.
- [x] 4.3 Chrome origin checks, form controls and zero-vision YouTube playback.
- [x] 4.4 Observe, Assist and Agent modes, execution budgets, pause, resume and stop.
- [x] 4.5 Java diagnostics, reviewed patches, rollback and a disposable Spring Boot, Chrome and Git workflow.
- [x] 4.6 Safety controls and 18/18 earlier live repetitions across six supported scenarios.
- [ ] Verify physical multi-monitor behavior beyond simulated tests.
- [ ] Obtain explicit owner acceptance for S7 after reviewing live results and limitations.

### Phase 4.7 | Routing and approvals

- [x] Bind critical reviews to explicit metadata, isolate command cancellation, enforce Observe at dispatch, and repair the window observation contract.
- [x] Add active Chrome summaries, desktop button invocation, alternate docs-to-note phrasing and scoped project workflows. Verify the Java semicolon repair with offline Maven and JUnit.
- [x] Rerun D6 in a normal Windows terminal and synchronize the 4.7 and 4.8 code with GitHub main (80d9021).
- [ ] Recheck Observe mode, cancellation during review, stop followed by a new command and disposable editor control on the interactive desktop.
- [ ] Expand supported repairs, project startup and goal planning beyond the current bounded tools. No universal desktop or code-repair claim.

### Phase 4.8 | Goal execution
- [x] Connect goal routing to typed plans, conditional execution, verified dependencies, bounded recovery and local report readback.
- [x] Exercise offline planner to Git summary to note, and real Maven failure to reviewed fixture repair to passing JUnit and note.
- [x] Live Chrome extension and routed local page summary to temporary note verified 6/6. See HANDOFF for tab restoration details.
- [ ] Recheck normal Windows focus, Notepad and real voice requests before accepting this build.
- [ ] Extend goal coverage beyond the current adapters. Legacy workflows still use their own executors.

### Phase 4.8.5 | Unified memory foundation
- [x] Build modular `memory/` architecture (conversation, working, episodic, semantic, isolated project memory, DPAPI-encrypted SQLite storage, ephemeral `:memory:` FTS5 search, provider-budgeted context builder, and multi-turn reference resolver). See [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md).
- [x] Build centralized LLM Context Engineering Layer (`memory/context_engineer.py`) and wire into `brain.py`, `jarvis_tools/cloud.py`, `planner.py`, `planner_worker.py`, `agent_tasks.py`, `recovery.py`, `workflows.py`, and `goal_engine.py` with strict cloud data boundaries and zero-LLM deterministic fast-paths.
- [x] Integrate `MemoryManager` across chat (`brain.py` fixing tool-turn drop), `command_router.py`, `gwen.py`, `desktop.py`, `task_context.py`, `integrations.py` (secret refusal), `workflows.py`, and `goal_engine.py`.
- [x] Verify `165/165` automated tests (`test_memory`, `test_memory_integration`, `test_context_engineering` + all 18 existing suites), `test_modes.py`, `checks.py`, 120-scenario memory benchmark (`6.67%` → `100.0%`), live same-model A/B benchmark on Groq GPT-OSS 120B (`18.8%` → `93.8%` initial + `ab_11` `OBSERVE` fix live-verified `PASS`), and live disposable Maven multi-turn E2E acceptance.
- [ ] Run interactive desktop voice + multi-turn acceptance alongside open Phase 4.7/4.8 live checks before authorizing Phase 4.9.

## Phase 5 | Voice quality

- [x] Establish baseline wake detection, transcription, female speech output, microphone indicators and audio fixture checks in earlier phases.
- [ ] Measure misses, false triggers, transcription, routing, latency and interruption separately for Indian English and Telugu-English.
- [ ] Compare female voices, prosody and time to first audio.
- [ ] Verify barge-in, echo handling, ducking and restoration, follow-up listening, mute, sleep, headset loss and offline fallback.

## Phase 6 | Personal intelligence

- [x] Store encrypted facts and named routines locally. Support recall, forgetting and manually triggered routines.
- [x] Resolve saved project folders and use temporary verified targets for follow-up commands.
- [ ] Add inspectable, editable and deletable preferences and project memory with explicit scope.
- [ ] Resume projects from verified state and pending work. Test ambiguity, correction, expiry, deletion and restart.
- [ ] Add scheduling, reminders and optional suggestions with quiet hours, pause, revocation, deduplication and missed-run handling.

## Phase 4.10 | Autonomous reasoning hardening

- [x] 4.10.1 Local intent checks and veto-only model review of proposed writes.
- [x] 4.10.2 Evidence-based test branches and handling of missing results, denials and timeouts.
- [x] 4.10.3 Stop fallback after dispatch and preserve interrupted work.
- [x] 4.10.4 Common execution and online reinterpretation for supported controls (extended to `window_action` in 4.11.7). Private and specialist workflows retain dedicated paths.
- [x] 4.10.5 Verified follow-ups, exclusions and numeric corrections for supported controls.
- [x] 4.10.6 Bounded evaluation from fresh observations.
- [x] 4.10.7 Offline benchmarks and first-pass results recorded in [PHASE_4_10.md](PHASE_4_10.md).
- [x] Independent end-to-end live LLM evaluation completed in Phase 4.11 (`fd77b95` + Phase 4.11).

## Phase 4.11 | Autonomous intelligence evaluation & validation

- [x] 4.11.1 Full 34-module regression audit & GitHub sync of Phase 4.10 (`fd77b95`).
- [x] 4.11.2–4.11.6 Live full-pipeline evaluation (`benchmark_411.py`, 100% simulated desktop effects) across frozen 155-task unseen dataset (`SHA-256: aa80e7ae...`), 20-task controlled Unified Memory ablation (`+20.0%` lift), and Groq vs. OpenRouter comparison.
- [x] 4.11.7 Architectural defect fixes (`V08`, `S07`, `review_effects`, `intent_guard`, `has_hard_block`, `window_action` unification, `llm_resilience` fail-fast), 12 new regression tests (`318/318` PASS), post-fix replay (`146/155 = 94.19%`), and untouched 55-task fresh unseen holdout (`47/55 = 85.45%`, raw LLM `95.65%`, `0` unauthorized, `0` private leaks). See [PHASE_4_11.md](PHASE_4_11.md), [BENCHMARK_4_11.md](BENCHMARK_4_11.md), and [FAILURE_ANALYSIS_4_11.md](FAILURE_ANALYSIS_4_11.md).
- [ ] Next before Phase 5: Risk-gate 2nd-pass `review_effects()` to halve latency & double Groq daily capacity, and close the 5 holdout edge cases (`H04`, `H26`, `H33`, `H34`, `H47`/`H49`).

## Phase 4.12 | Implementation and local evaluation

Stages 1-9 have focused coverage. Stage 10 has a constrained local benchmark. Independent open-ended evaluation and production acceptance remain open. See [PHASE_4_12.md](PHASE_4_12.md).

## Phase 4.13

Native proposed tool calls, batch-level goal evaluation, repetition detection and browser delivery checks implemented. Live model comparison and independent evaluation remain pending. See [PHASE_4_13.md](PHASE_4_13.md).


## Agent reliability review | 2026-12-29

- [x] Regression tests for Chrome focus drift, volume cap direction and equivalent interrupted builds.
- [ ] Verify project and browser identity through the normal resume route after target changes.
- [ ] Measure independent real-planner completion and false success with simulated effects.


## Phase 4.14 language understanding

- [x] Local informal commands, corrections, verified audio follow-ups, session nicknames and planner instructions.
- [x] Generated regression matrix and simulated conversation tests.
- [ ] Measure unseen natural requests with production planners and simulated effects. Separate wrong actions, needless clarifications and missed clauses. Mixed-language support is limited.


## Phases 4.14 through 4.20 local work

- [x] Local desktop planner smoke test, dependent-action checks, control discovery, open-tab comparison, skill feedback, target binding, schema cache and low-memory worker expiry.
- [ ] Independent provider evaluation, real desktop and browser acceptance, and sustained latency/RAM measurements.
- [ ] Broader browser research and unfamiliar application coverage. See [limits](PHASE_4_14_20.md).
