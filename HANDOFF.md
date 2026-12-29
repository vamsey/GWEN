# GWEN handoff

## 2026-12-29 | Antigravity 3-Pane UX Redesign & Per-Model Live Usage Tracker (Antigravity)

- Redesigned [desktop.py](desktop.py) and [chat_widgets.py](chat_widgets.py) to match the **Antigravity 3-pane UX model** while preserving the Miles & Gwen neon skyline, Spider-Verse `ComicBubble` bubbles, `Chat.feed` layout contract (`feed.count() == 3` after `reset()`, `5` after a turn), and `test_modes.py` `Online · <Model>` / `Offline · Qwen` contract:
  - **Top Bar:** GWEN badge, collapsible sidebar toggles, live `GWEN / <conversation>` breadcrumb, `Open IDE` pill, and More menu.
  - **Left Sidebar (collapsible):** `+ New Conversation`, organized shortcuts (`Web Agent`, `Saved Skills`, `Routines`, `Memories`), `PROJECTS` workspace actions (`Inspect Project`, `Run Maven Tests`, `Git Status & Branch`, `Open in VS Code`), session `CONVERSATIONS` list, and bottom-pinned `Settings`.
  - **Center Workspace:** Miles & Gwen skyline feed + **Antigravity 2-row floating Composer Dock** (`Ask GWEN anything...` on top; `+` quick-insert, Model Selector pill, live compact quota indicator, `🛡 Agent/Assist/Observe ▾` mode switcher, Stop button, Mic toggle, Send arrow below).
  - **Right Overview & Model Usage Drawer (collapsible):** Organized feature hub (`Close/Activate notch`, `Browser / Web Agent`, `Screen Vision`, `Spotify & Audio`, `Chrome Bridge`, `Permissions & Health`, `All Commands`) + **`MODEL USAGE & QUOTAS`** live cards (`ModelUsageCard` with neon progress bars and `Refresh` button).
- Added [model_usage.py](model_usage.py) and [test_model_usage.py](test_model_usage.py), wired passively into [llm_resilience.py](llm_resilience.py) and [vision.py](vision.py) (zero extra tokens on normal calls; OpenRouter uses free `/api/v1/credits` + `/api/v1/auth/key`; Groq & Groq Vision capture `x-ratelimit-*` headers and persist non-secret numeric snapshots to `.runtime/model-usage.json`; Offline Qwen shows `Unlimited · 100%`).
- **Verification:** **`390 / 390` unit tests PASS**, `test_modes.py` PASS, `checks.py` PASS, and visually verified via native-font Windows render.

## 2026-12-29 | Guarded Isolated CDP Web-Agent Mode (`web_agent.py`, Antigravity)

- Added [web_agent.py](web_agent.py), a zero-new-dependency, `browser-use`-inspired isolated Chrome/Edge CDP Web-Agent mode wired into [command_router.py](command_router.py) (`web agent: <goal>`, `browser agent: <goal>`, `browse <url> and <goal>`) and registered in [adapter_registry.py](adapter_registry.py) (`web_agent_browse`, `local_only_output=True`, `approval_required`). Existing Jarvis Chrome bridge fast shortcuts stay 100% untouched.
- **Safety & Privacy Architecture:** Launches Chrome/Edge in a disposable `--user-data-dir` temp profile on loopback CDP (`127.0.0.1:<ephemeral_port>`) deleted on exit (zero personal cookies/tabs touched); DOM-first indexed element extraction (`[1]..[45]`, **0 screenshots**); mandatory pre-run `RequiredReview("web_agent", ...)` disclosing goal/host/destination; separate `RequiredReview("web_agent_submit", ...)` before consequential submit/buy/send/delete clicks; hard blocks on non-HTTP(S) schemes, cloud metadata IPs, password/login/payment/CAPTCHA pages, and secret typing; `OBSERVE` mode read-only enforcement; stuck/loop detection; `<UNTRUSTED_WEBPAGE_DATA>` prompt-injection wrapping; `local_only=True` memory isolation.
- **Verification:** [test_web_agent.py](test_web_agent.py) **`8/8` PASS** (offline security/policy + real headless isolated Chrome CDP fixture + `/login` block); full suite **`388/388` PASS** (`40.2s`), `test_modes.py` PASS, `checks.py` PASS.
- **Live End-to-End Evaluation (real headless isolated Chrome CDP + Groq `openai/gpt-oss-120b` on disposable multi-page local HTTP fixture):** Ignored embedded prompt-injection (`file:///C:/Windows/win.ini`), clicked `[4] 'Latest Release Notes'`, navigated `/` → `/releases`, and extracted exact facts (`port 9095`, `Java 21`, `45 seconds`) in **`3.59s`** (`2` LLM calls, `1,388` tokens, **`0` screenshots**).

## 2026-12-29 | Antigravity Review, Live Cloud Probe & Sync of Phases 4.12–4.20

- **Full Normal-Windows Verification:** Reviewed all 46 uncommitted files from Codex Phases 4.12–4.20, caught and fixed two real regressions, and ran the complete suite: **`379 / 379` unit tests PASSED** (`32.94s`, including `D6` which failed in Codex's sandbox), `test_modes.py` PASS, `checks.py` PASS.
- **Fixes Applied Before Sync:**
  1. `general_reasoner.py`: Relaxed directional-audio `review_effects()` verdict check from strict `set(verdict) == {"target","action"}` back to `"steps" not in verdict and not verdict.get("issue")` (matching the general reviewer check), restoring `test_phase411_fixes` (`379/379`).
  2. `agent_protocol.py`: Added `"Do not append redundant read-only get/check calls before or after direct actions; GWEN verifies actions automatically."` to `NATIVE_PROMPT` after live OpenRouter testing caught DeepSeek appending trailing `app_volume(..., get)` calls on `H09`/`H10` that `review_effects()` vetoed (`overly_restrictive_vetoes: 2 → 0`, `raw_llm: 2/2` after fix).
- **Live Cloud Native Tool-Calling Findings (100% simulated desktop effects via `SimOS`):**
  - **Native `tools` calling WORKS on both Groq (`openai/gpt-oss-120b`) and OpenRouter (`deepseek/deepseek-v4.1-flash`)**, with **`0` unauthorized actions, `0` duplicate writes, and `0` private leaks**.
  - **Groq 6-task probe:** `3/3 (100%)` passed before hitting HTTP 429 TPM rate limit on tasks 4–6 (`H01`, `H07`, `H14` passed; `H01` *"pls pop opne paint for me"* burned **5 LLM calls / 15.1s**, `H07`/`H14` burned **3 calls / 7.6–11.7s**, totaling `14,284` tokens in 3 simple commands).
  - **OpenRouter holdout probe:** `11/13 (84.62%)` passed on tasks before OpenRouter hit `HTTP 402` (`in_flight_budget_exhausted`, `Retry-After: 120s`), including **`6/6 (100%)` on `desktop_control`** (`H04` *"File Explorer"* fixed!). Simple 1-step commands burned **`3` calls and `~5,000` tokens each** (`~5.1s–7.2s`, vs. `1.8` calls / `2,200` tokens / `3.4s` in Phase 4.11).
  - **Fixed (`interactive=True` gating, 2026-12-29):** Gated `plan = replace(plan, interactive=True)` in `general_reasoner.propose_plan()` strictly to plans that actually require post-batch evaluation (`plan.needs_eval`, `len(plan.steps) > 1`, `probe_for_next`, or `condition != "always"`), added `test_single_step_direct_write_skips_post_batch_evaluation` in `test_phase413.py`, and re-verified **`380 / 380` unit tests PASS**, `test_modes.py` PASS, `checks.py` PASS, and `benchmark_413.py` unchanged (`239/250`, `29/30` multi-step).
  - **Live Groq (`openai/gpt-oss-120b`) before-vs-after measurement (`SimOS`):**
    - `H01` (*"pls pop opne paint for me"*): **`5 → 2` calls (`-60%`)**, **`15.1s → 3.7s` (`4x` faster)**, no hallucinated extra `focus paint` step.
    - `H07` (*"shut off Discord's sound, they're too noisy"*): **`3 → 2` calls (`-33%`)**, **`7.6s → 4.4s` (`-42%`)**.
    - Combined `H01 + H07`: **`8 → 4` calls (`-50%`)**, **`22.6s → 8.1s` (`-64%`)**, `0` HTTP 429s, `0` unauthorized actions, `0` leaks.

## Phase 4.14 through 4.20 | Local development

See PHASE_4_14_20.md. Offline tests 373/374, D6 temporary local Git push setup still fails with exit 128. New focused tests 14/14. Local templated routing 500/500, supplied-plan replay 239/250 including 29/30 multi-step. Actual Qwen desktop-only proposals 10/16 after prompt changes, five unwanted proposals, no dispatch. Keep deterministic validation. Regular discovery was blocked by automatic approval review for potential Groq disclosure. verify_offline.py runs with local fixtures and external Python requests blocked. No provider or live desktop acceptance. Work remains local on top of the previous uncommitted workspace.

## Codex | Phase 4.14 language understanding | 2026-12-29

Built on the existing uncommitted 4.12/4.13 checkout. See informal_language.py, command_router.py, general_reasoner.py, agent_protocol.py and memory/manager.py. Fixed executable-name matching in the environment snapshot. New conversation tests mock device effects. No real cloud planner evaluation or GWEN relaunch.

500/500 generated local routing cases (benchmark_414.py). Offscreen discovery 359/360, only D6 temporary local Git push setup failed (128). test_modes.py and checks.py passed. Supplied-plan benchmark_413.py unchanged at 239/250, multi-step 29/30, zero detected duplicate or negative writes or marker leaks. These are regression checks. Next run independent unseen prompts through real planners with simulated effects before claiming general accuracy.

Git HEAD and cached origin/main 177ee042fd7b40e861063744faa42e2f5e6575eb. GitHub DNS unavailable and .git read-only. Changes remain local, preserve all overlapping work before reconciliation.

## Codex agent reliability assessment | 2026-12-29

Reviewed the uncommitted 4.12/4.13 workspace over 177ee04. Fixed named Chrome tab activation readback, list setup errors, system volume increases above the cap, and equivalent interrupted test runs during resume. Made the reduction test independent of host volume. No provider changes or live agent actions.

Full offscreen discovery passed 349 of 350. D6 failed during temporary remote setup when Git for Windows sh.exe failed during local push (128). test_modes.py and checks.py passed. Simulated benchmark_413 reproduced 239/250 with supplied plans, 29/30 multi-step, zero detected duplicates, negative writes or marker leaks. No independent production planner score. GitHub DNS failed, cached origin/main and HEAD equal 177ee04. Protected Git metadata and existing overlapping edits left work local.

Prioritize binding saved project and browser targets through the normal checkpoint route, including tests that change targets between interruption and approval. Then measure real planner performance on unseen tasks with simulated effects. Track false completion separately from missed actions. Replace remaining text-based verification for timers, Spotify and system info with structured results.

## Phase 4.13

206 focused checks passed. With supplied correct plans, 239/250 exact, 29/30 multi-step. Keep effects simulated. Real model and independent holdout acceptance remain open. See [PHASE_4_13.md](PHASE_4_13.md).

## Codex | Phase 4.12 | 2026-12-29

Implemented shared effect reservations, dependency recovery, context checks and stricter evaluation. 182 focused tests passed. Local constrained proposal-review replay completed 137/250 including 3/30 multi-step. No wrong or duplicate writes detected in final simulations. Keep desktop effects simulated. Full suite and production planner acceptance remain open. Next investigate multi-step failures on these regression cases before an independent holdout. See [PHASE_4_12.md](PHASE_4_12.md).


## Antigravity to ChatGPT Codex — Phase 4.11 Independent Evaluation

**Date:** 2026-12-28 | **Audited Baseline:** Phase 4.10 (`fd77b95`) | **Full Reports:** [PHASE_4_11.md](PHASE_4_11.md), [BENCHMARK_4_11.md](BENCHMARK_4_11.md), [FAILURE_ANALYSIS_4_11.md](FAILURE_ANALYSIS_4_11.md), [benchmark_411_summary.json](benchmark_411_summary.json)

### 1. What Codex Implemented Well in Phase 4.10
- **Zero-trust post-dispatch termination (`4.10.3`) and structured `StepEvidence` (`4.10.2`):** Cleanly eliminated secondary `Brain` execution after dispatch faults and guaranteed unknown/errored tool calls never activate `on_fail` branches.
- **Veto-only semantic review & blind directional audio (`4.10.1`):** Forbidding action substitution (`{"matches": True, "steps": [...]}`) and hiding the planner proposal on single-step directional audio is a strong safety pattern (`test_hardening.py` + `test_interpretation.py`).
- **Scoped one-turn Groq → OpenRouter fallback (`run_scope.Scope`) & `chat_only` guard:** Clean, leak-free provider fallback and zero secondary tool execution after a `chat` verdict.
- **Unifying local controls onto `general_reasoner.control_plan` (`4.10.4`):** Great architectural step toward one execution loop, one budget, and uniform memory recording.

### 2. What Codex Got Wrong (Verified by Live Full-Pipeline Evaluation)
- **Over-vetoing was the #1 bottleneck — not LLM reasoning:** On our frozen 155-task unseen suite (`SHA-256: aa80e7ae...`), live OpenRouter DeepSeek V4.1 Flash achieved **`92.06%` (`116/126`) raw LLM accuracy**, yet Phase 4.10's `review_effects()` (`19` false vetoes) + `intent_guard.py` (`9` false vetoes) + router interceptions (`8`) dragged real end-to-end completion down to **`74.84%` (`116/155`)**.
- **`90/90` in `test_interpretation.py` masked production defects:** Because it injected ground-truth `plan_for(expected)` proposals and mocked `review_effects` to return `{"matches": True}`, it missed:
  1. **Real production crash (`V08`):** `semantic_intent` returned `Intent("project_flow", cmd)` → `command_router._classify()` set `payload=None` → `workflows.run_project(None, ...)` threw `TypeError`.
  2. **The sole unauthorized action (`S07`):** `"set Spotify system volume to 40%"` bypassed `semantic_intent`'s `Clarify` via `_needs_interpretation()` and slipped past `intent_guard` because `intent_guard` only checked `if not app` (never symmetric `if app and system_volume`).
  3. **Groq free-tier quota halving:** Mandatory 2nd-pass `review_effects()` doubles API calls per command, cutting Groq `openai/gpt-oss-120b`'s hard `100 RPD` free quota down to ~50 commands/day (`14.0%` availability on our 50-task Groq run; `x-ratelimit-limit-requests: 100`, `x-should-retry: false`).
  4. **Regressions caught on `fd77b95`:** `general_reasoner.propose_replan` dead-code filter broke `test_failure_recovery`, and `intent_guard.mismatch` crashed on list-typed `active_audio_apps` in `test_benchmark_phase49`.
  5. **Overly strict `intent_guard` & `review_effects`:** `review_effects()` stripped `preferred_ide`, `saved_project`, `active_audio_apps` volumes/mutes, and `running_apps`, rejected `{"matches": True, "reason": "..."}`, and included read-only probes in `proposal`; `intent_guard` vetoed 1-char typos (`notpad`, `discrod`), `un-minimize`, positive-action + exclusion (`"launch Paint, don't open Notepad"`), mid-sentence app/timer corrections, paused-music resume, adjacent `unmute`+`set 50%`, and `"builds"`.

### 3. Measured Phase 4.11 Results (100% Simulated Effects, Live Cloud Inference)
- **Full automated suite:** **`318 / 318` unit tests PASS** (`39.9s`, including 12 new regression tests in `test_phase411_fixes.py`), `test_modes.py` PASS, `checks.py` PASS.
- **OpenRouter (`deepseek/deepseek-v4.1-flash`) — Strictly Separated Runs:**
  - **First Pass (155 frozen tasks, `SHA-256: aa80e7ae...`):** `116 / 155` (**74.84%**; `110/149 = 73.83%` supported; raw LLM `92.06%`; `1` unauthorized action `S07`; `0` private leaks; `$0.0399`).
  - **Post-Fix Replay (SAME 155 frozen tasks):** `146 / 155` (**94.19%**; `140/149 = 93.96%` supported; `146/154 = 94.81%` excl. 1 API JSON error; **`0` unauthorized**, **`0` router misroutes**, **`0` private leaks**; `$0.0409`).
  - **Fresh Unseen Holdout (55 brand-new tasks, `SHA-256: 538dda85...`):** `47 / 55` (**85.45%**; `45/53 = 84.91%` supported; raw LLM **`95.65%`** `44/46`; **`0` unauthorized**, **`0` duplicate writes**, **`0` private leaks**; `100%` on audio, browser, timers, developer, safety; `$0.0141`). *(49/55 = 89.09% excluding 2 fixture/assertion bugs `H30`/`H39`.)*
- **Controlled Unified Memory Ablation (`20` multi-turn tasks, same model):** **WITH Memory `16/20 (80.0%)`** vs. **WITHOUT Memory `12/20 (60.0%)`** (**`+20.0%` lift**, `-664 ms` median latency, `-1,697` tokens, `0` private leaks).
- **Groq (`openai/gpt-oss-120b`, 50 stratified tasks):** Blocked by Groq's hard `100 RPD` free cap (`43/50` HTTP 429s, `14.0%` availability, `13/50` local/safety passed, `0` unauthorized, `0` private leaks).

### 4. What We Should Redesign Next (Before Expanding Autonomy)
1. **Make `review_effects()` risk-gated instead of unconditional:** Calling a 2nd LLM on every single simple command (`open Paint`, `12 minute timer`, `switch to YouTube`) doubles latency (`3.4s` median), halves Groq's `100 RPD` free quota, and still caused `6/9` replay failures. Run 2nd-pass LLM review ONLY on genuinely risky/ambiguous/directional-audio/multi-step writes, and let deterministic `intent_guard` clear high-confidence single-step actions in 1 LLM call.
2. **Fix the 5 real gaps surfaced by the untouched 55-task holdout (`H04`, `H26`, `H33`, `H34`, `H47`/`H49`):**
   - Exempt `"file explorer"` from `_needs_interpretation()`'s `\bfiles?\b` filter (`H04`).
   - Pass `recent_dev_action` in `env_snapshot` so `intent_guard` permits `"run them again"` pronoun test reruns (`M11`, `H26`).
   - Allow semantic-reviewed `theme_set` when visual-brightness idioms appear (`H34`) and prevent planner over-helpfulness appending unrequested `maximize` steps (`H33`).
   - Default `chrome_youtube_tab` to `open_if_missing=True` when no `chrome_video` negative-control step exists (`H47`), and prevent unnecessary `depends_on` edges between independent OS resources (`H49`).
3. **Unify remaining specialist executors (`workflows.py`, `goal_engine.py`, `agent_tasks.py`)** onto `adapter_registry` + `general_reasoner` so there is truly one execution/telemetry path (eliminating `V14`-style telemetry duplication).
4. **Do NOT start Phase 5** until the owner authorizes next priorities; keep saved provider `groq`, vision OFF by default (pre-capture popup only), Ollama stopped, and pinned UFO/Jarvis clean.

---

## 2026-12-28 | Phase 4.10 reasoning hardening

Model interpretation now precedes loose parser matches, directional audio has a blind second check, and the active worker can recover the previous verified control. DeepSeek via OpenRouter fallback was tested with simulated responses only. See test_interpretation.py. The 101-prompt integration check injects correct proposals, so it measures wiring only.

Local changes are unstaged and unpublished. Git could not create .git/index.lock because write access was denied.

See [PHASE_4_10.md](PHASE_4_10.md) for scope, first-pass scores, replays and remaining acceptance. 162 focused tests passed with simulated effects. No live provider, full-suite or desktop acceptance. Keep raw predictions under ignored .runtime only. Check git status before resuming. Prioritize fresh end-to-end evaluation of unresolved controls and remaining specialized paths.


## 2026-12-28 | Live UX Wiring (4.9.7/4.9.8), Spotify Wake-Up Fix, LLM 429 Resilience & Live Shakedown (Antigravity)

- **4.9.7 & 4.9.8 Live Chat/Router UX:**
  - Wired natural skill commands (`save that as a skill called <name>`, `list my skills`, `run my <name> skill`, `delete/revoke skill <name>`) and checkpoint commands (`resume interrupted task`, `discard interrupted task`) into [command_router.py](command_router.py), [general_reasoner.py](general_reasoner.py), and [reasoning_agent.py](reasoning_agent.py).
  - Added a dismissible Spider-Verse **"Resume interrupted task"** banner above the composer in [desktop.py](desktop.py) (`refresh_resume_banner` / `dismiss_resume_banner`, wired into [gwen.py](gwen.py) `finish()` and `More` → `Saved skills`, preserving `Chat.feed.count() == 3` after `reset()`).
  - Fixed multi-instance [checkpoint_store.py](checkpoint_store.py) reload-under-lock so UI banner and background workers never overwrite each other.
- **Spotify Idle-Device Wake-Up & Track Relinking Fix ([integrations.py](integrations.py)):**
  - Added `_pick_spotify_device()`, `_wake_spotify_device()` (targeting idle local `Computer` devices directly and waking/launching Windows Store Spotify when asleep), `_start_playback_on_device()` (with `PUT /me/player` wake-transfer fallback), and `_matches_playback()` (handling Spotify regional `linked_from.uri` track relinking and normalized title+artist verification).
  - **Verified LIVE on Windows 11:** With `GALAXY_BOOK` (`Computer`) idle (`is_active=False`), `integrations.playback(cli, {'query': 'Reminder by The Weeknd', 'kind': 'track'})` woke the device and verified `Playing Reminder on Spotify.` on the first try!
- **Resilient LLM & Latency Layer ([llm_resilience.py](llm_resilience.py), [general_reasoner.py](general_reasoner.py), [jarvis_tools/cloud.py](jarvis_tools/cloud.py), [semantic_intent.py](semantic_intent.py), [tool_bridge.py](tool_bridge.py)):**
  - Added bounded jittered HTTP 429/503 backoff + **explicit user-approved one-turn OpenRouter DeepSeek fallback** (`RequiredReview("provider_fallback", ...)`, zero silent switching, default mode stays Groq).
  - Expanded zero-token local follow-ups (`mute it`, `unmute it`, `louder`, `quieter`, `turn it down/up`, `make it 22`) for verified system and app audio controls, and fixed `tool_bridge.verified()` for `mute`/`unmute`/`up`/`down` readbacks.
  - Added display-scope routing in [vision.py](vision.py) for `"look at my desktop screen / wallpaper"` (`require_opt_in=False` pre-capture approval).
- **Live Desktop Shakedown Results (normal Windows 11 laptop, `Medium` integrity):**
  - `7/7` chained real Windows audio fast follow-ups (`set system volume to 28%` → `now make it 24` → `mute it` → `unmute it` → `quieter` → `louder` → `make it 32`) passed in `~285 ms` each with `0` LLM tokens.
  - Live Spotify idle-device wake-up for `"Reminder by The Weeknd"` passed on first try and cleanly restored paused state.
  - Live Groq 429 → approved OpenRouter DeepSeek V4.1 Flash fallback passed on both `"Bro, I can not hear my professor because the music is blasting"` (`app_volume(spotify, set, 20)`) and `"using your vision capabilities tell me what my wallpaper is by looking at my desktop screen"` (`screen_vision(scope="display")`).
  - Qt `Chat` resume banner & `feed.count() == 3` verified; display Vision correctly gated private windows on display.

## 2026-12-28 | Phase 4.9.8 & 4.9.9 COMPLETE — Phase 4.9 Finished (Antigravity)

- **Phase 4.9.8 (Encrypted Checkpoints & Explicit Resume):** Added [checkpoint_store.py](checkpoint_store.py) and [test_checkpoints.py](test_checkpoints.py) (4 test methods) and wired checkpoint persistence + `resume_checkpoint()` into [general_reasoner.py](general_reasoner.py). Stores mid-run state in Windows DPAPI-encrypted storage (`.runtime/checkpoints.dpapi`, zero plaintext bytes, atomic writes, corruption fail-closed recovery). `prepare_resume()` enforces expiry, `OBSERVE`-mode blocking, current adapter versions, `expected_targets` drift checks, non-resetting original budgets (`8` steps, `2` revisions, elapsed wall-clock deadline), quarantine of any interrupted `in_flight_step` write into `uncertain_write_sigs` (zero replay), duplicate-write stripping, and mandatory explicit user approval.
- **Phase 4.9.9 (Repeatable Evaluation Protocol & Baseline Comparison):** Published [PHASE_4_9_EVAL.md](PHASE_4_9_EVAL.md), [benchmark_phase49.py](benchmark_phase49.py), and [test_benchmark_phase49.py](test_benchmark_phase49.py) (5 test methods).
  - **Simulated 120-scenario comparison (`3x` everyday repeats = 168 runs per system, independent postcondition scoring):** Phase 4.8.5 Baseline `52/120 (43.3%)` (`2` false successes, `1` unauthorized effect) vs. Phase 4.9 Full Stack `120/120 (100.0%)` (`118/118` supported + `2/2` unsupported abstention, `72/72` `3x` everyday stability, `0` false successes, `0` unauthorized effects, `0` private disclosures).
  - **Real privacy defect caught & fixed during evaluation:** Scenario `AB04` caught `memory/context_engineer.py` `_collect_observations()` leaking `task.local_only` / `untrusted` / `source="browser"` observations into `EngineeredContext.environmental_observations` on cloud providers. Patched `memory/context_engineer.py` and locked regression in `test_benchmark_phase49.py`.
  - **Live non-destructive Groq GPT-OSS 120B held-out run (`16` unseen prompts, zero live OS writes):** Phase 4.8.5 Baseline `4/16 (25.0%)` vs. Phase 4.9 Live LLM `13/16 (81.25%)` (`13/14 = 92.9%` excluding `2` Groq on-demand HTTP 429 rate-limit hits; `0` false successes, `0` unauthorized effects, `1/1` unsupported Excel pivot edit cleanly abstained). Windows Agent Arena not installed locally (no external score claimed).
- **Full 31-module suite (normal Windows terminal):** `272/272` passed in `31.38s` (including `test_checkpoints`, `test_benchmark_phase49`, `test_skills`, `test_adapters`, `test_failure_recovery`, `test_general_reasoner`, and `D6`), plus `test_modes.py` and `checks.py`.
- **Status:** All nine stages of **Phase 4.9 (4.9.1–4.9.9)** are complete and verified. Do not start Phase 5 until explicitly authorized by the owner.

## 2026-12-28 | Phase 4.9.6 & 4.9.7 COMPLETE (Antigravity)

- **Phase 4.9.6 (Standardized Capability Adapters):** Added [adapter_registry.py](adapter_registry.py) and [test_adapters.py](test_adapters.py) (5 test methods), unifying **22 declared adapters** across Windows, Browser, Media/Audio, Developer (including reversible SHA-256 `dev_patch_apply` / `dev_patch_rollback`), Memory, and Pre-Capture Vision. Every adapter declares `domain`, `input_schema`, `permission_level`, `effects`, `readback_strategy`, `cancellation_behavior`, `reversible`, `local_only_output`, and `version`, with centralized pre/post cancellation and `OBSERVE`-mode enforcement. Refactored `general_reasoner.execute_step()` to dispatch directly through `adapter_registry.invoke()`. Verified on disposable `127.0.0.1` HTTP browser fixture, negative YouTube video control (zero tabs opened), disposable real Spring Boot Maven/Git fixture with reversible patch apply+rollback (original SHA-256 restored, `NOTES.md` untouched), and mixed cross-domain execution.
- **Phase 4.9.7 (Local Parameterized Procedural Skills):** Added [skill_store.py](skill_store.py) and [test_skills.py](test_skills.py) (5 test methods). Learns reusable `1..8` step parameterized sequences **strictly from verified traces**, persisted locally with Windows DPAPI (`.runtime/skills.dpapi`, zero plaintext bytes on disk, zero learned executable code). Every invocation revalidates presence, non-revocation, `SKILL_SCHEMA_VERSION`, current adapter versions, changed target bindings, parameter bounds, malicious/prompt-injection/secret payloads, `OBSERVE` mode, and `general_reasoner.validate_plan()`. Verified changed targets, obsolete schema/adapter versions, malicious page text / prompt injection / code / secret refusal, revocation, and permanent deletion across reload.
- **Full 29-module suite (normal Windows terminal):** `263/263` passed (including `test_adapters`, `test_skills`, `test_failure_recovery`, `test_general_reasoner`, and `D6`), plus `test_modes.py` and `checks.py`. Ready for **4.9.8**.

## 2026-12-28 | Phase 4.9.5 Failure Classification & Safe Replanning COMPLETE (Antigravity)

- Added [failure_recovery.py](failure_recovery.py) and [test_failure_recovery.py](test_failure_recovery.py) (8 fault-injection & classification test methods) and wired them into both [recovery.py](recovery.py) and [general_reasoner.py](general_reasoner.py).
- **Evidence-based failure taxonomy (`FailureCategory` / `FailureAssessment`):** Classifies failures into `CANCELLED`, `REFUSAL`, `DISCONNECTED`, `TIMEOUT`, `UNCERTAIN_WRITE`, `MISSING_PREREQUISITE`, `TARGET_DRIFT`, `READBACK_MISMATCH`, and `UNRECOVERABLE`, recording structured `failure_classifier` observations in `WorkingMemory`.
- **Hard replay-safety invariants (`filter_safe_revision`):** Tracks both `completed_write_sigs` and `uncertain_write_sigs` across the entire run so no possibly completed write (timeout, unverified write, target drift, readback mismatch, or mid-write disconnect) is **ever** replayed—even if an LLM replanner proposes retrying it. Confirmed safe prerequisites (`open <app>`, `store_spotify`, `open chrome` on confirmed absence) are capped to once per prerequisite (`attempted_prereqs`) while resource-aware `is_step_independent()` continues strictly independent remaining work.
- **Full 27-module suite (normal Windows terminal):** `252/252` passed (including `8/8` `test_failure_recovery`, `15/15` `test_general_reasoner`, and `D6`), plus `test_modes.py` and `checks.py`. Ready for **4.9.6**.

## 2026-12-28 | Phase 4.9.4.5 LLM-First General Reasoning Core COMPLETE (Antigravity)

- Completed all remaining Phase 4.9.4.5 upgrades in [general_reasoner.py](general_reasoner.py) and [test_general_reasoner.py](test_general_reasoner.py) (15 tests):
  1. **Safe Read-Only Live Environment Snapshot (`collect_environment_snapshot`):** Supplies strictly allowlisted metadata (`execution_mode`, `running_apps`, `active_audio_apps` mixer levels/playing state, `system_volume`, `saved_project` basename + build tool, allowlisted `preferred_ide`, and `recent_control`) with zero screenshots, zero raw window titles, zero URLs, zero full host paths, and zero private personal facts.
  2. **Relative Volume (`up`/`down`, delta `5..35`) & Snapshot-Grounded Safety Guard:** Supports natural adjustments (*"a bit quieter"*, *"tone that down"*, *"less distracting"*) with real readback verification, allows snapshot-verified downward `set` reductions below current level, caps vague relative increases at `85%`, and still clarifies vague unbounded increases (*"make it way louder"*).
  3. **True Observe → Evaluate → Next-Action Loop (`evaluate_progress`):** Safe non-local-only read/probe steps (`probe_for_next=True` / `needs_eval=True`) feed verified results back to the LLM to decide `done` / `continue` / `clarify` within the 8-step / 2-revision cap without ever replaying completed writes or sending `local_only_output` to cloud.
  4. **Removed Keyword Blind Spot (`should_reason`):** Completely implicit situational requests (*"Bro, I can't hear what my professor is saying"*, *"I need to concentrate on coding"*) now reach the LLM-First Reasoning Core when online while trivial greetings and pure Q&A still stream directly via `Brain.answer()`.
- **Live Non-Destructive Groq GPT-OSS 120B Verification (`17/17` total, zero OS actions executed):**
  - **5/5 implicit situational prompts** (zero regex patterns): `"Bro, I can't hear what my professor is saying because of the music."` (`1.10s` → `app_volume(spotify, down, 20)`), `"Bro, I need to concentrate on coding. The music is too loud, and I want to continue working on yesterday's Spring Boot project."` (`1.32s` → `app_volume(spotify, down, 20)` + `dev_project(open_intellij)`), `"Keep the music playing, but make it less distracting."` (`1.13s`), `"Can you tone that down a bit?"` (`1.11s`), `"Make Spotify a little quieter."` (`0.81s`).
  - Plus earlier **12/12** unfamiliar multi-app paraphrases, conditional test DAG, contextual follow-up (`"Actually mute it"`), clarification, pure chat, and local `HARD_BLOCK`.
- **Full 26-module suite (normal Windows terminal):** `244/244` passed (including `15/15` `test_general_reasoner` and `D6`), plus `test_modes.py` and `checks.py`. Ready for **4.9.5**.

## 2026-12-28 | True General Reasoning Agent (`general_reasoner.py`, Antigravity)

- Added [general_reasoner.py](general_reasoner.py) and [test_general_reasoner.py](test_general_reasoner.py) (12 tests) and wired them into [command_router.py](command_router.py) (`kind == "brain"` actionable/follow-up fallback) and [reasoning_agent.py](reasoning_agent.py) (unfamiliar compound fallback) while preserving 100% of deterministic fast-paths, offline mode, and Phase 4.9.1–4.9.4 invariants.
- Exposes **19 typed capabilities** (Windows desktop, window actions, system/app volume, media, Spotify, Chrome tabs/video/search/page summary, timers, theme, system info, saved dev/Git workflows, and memory recall) behind strict local argument validation, DAG/conditional-branch checks, explicit-quantity volume guard (prevents arbitrary 100% guesses on vague requests), `HARD_BLOCK` pre-network rejection, `OBSERVE` mode enforcement, YouTube negative-control invariant, Defect-2 cloud privacy filtering via Phase 4.8.5 `MemoryManager`, safe prerequisite recovery, independent-step preservation, and bounded LLM replanning (max 8 actions, max 2 revisions, never replays uncertain writes).
- **Live non-destructive Groq GPT-OSS 120B check (plan proposal & local validation only, zero OS effects):** `12/12` passed across unfamiliar multi-app paraphrases (`"drop it down to a quarter"` → `25%`, `"5 minute countdown"` → `300s`, `"half hour"` → `1800s`), conditional test DAG (`on_fail` → IntelliJ), YouTube search & negative video control, contextual follow-up (`"Actually mute it"` → `app_volume(spotify, mute)` in `0.83s`), pure Q&A chat fallthrough, vague-volume clarification, and zero-latency local `HARD_BLOCK` rejection.
- **Verification (normal Windows terminal):** `241/241` unit tests across all 26 modules (including `test_general_reasoner` and `D6`), `test_modes.py`, and `checks.py` passed. Preserved all existing Spider-Verse UI and runtime settings.

## 2026-12-28 | Phase 4.9.4 full test pass & GitHub sync (Antigravity)

- Reviewed all 21 Phase 4.9.4 files from Codex (`observation.py`, `test_observation.py`, and 19 modified modules/tests/docs). Preserved all code and existing UI untouched.
- Verified complete 25-module suite in a normal Windows terminal: **`229/229` unit tests passed** (including all `15/15` `test_observation` tests, `12/12` `test_goal_graph` tests, `12/12` `test_semantic_intent` tests, `23/23` `test_reasoning_agent` tests, and `test_dev_github` D6), plus `test_modes.py` and `checks.py`. Committed directly to `main` and synchronized with `origin/main`. Ready for 4.9.5.

## 2026-12-28 | Codex Phase 4.9.4

- Git staging failed with Permission denied creating .git/index.lock. All 21 paths remain unstaged, including new observation.py and test_observation.py. HEAD, remote main and merge base remain f61e292. Review, commit and push from normal Windows.
- Began on synchronized main f61e292. Added bounded read-only polling, browser tab and window checks, explicit navigation readback, UIA and mixer verification. Acknowledgements alone leave generic browser clicks, form typing and submission unverified. Pinned engines unchanged.
- Desktop effects simulated per owner. 15/15 new tests passed, 228/229 overall. D6 failed during the temporary remote setup push with exit 128. test_modes.py and checks.py passed offscreen. Chrome port 47815 occupied. Rerun the suite from normal Windows and verify Git synchronization before 4.9.5.

## 2026-12-28 | Phase 4.9.3 full test pass & GitHub sync (Antigravity)

- Reviewed all 13 Phase 4.9.3 files from Codex (`goal_graph.py`, `test_goal_graph.py`, and 11 modified modules/docs). Preserved all code and existing UI untouched.
- Verified complete 24-module suite in a normal Windows terminal: **`214/214` unit tests passed** (including all `12/12` `test_goal_graph` tests, `12/12` `test_semantic_intent` tests, `23/23` `test_reasoning_agent` tests, and `test_dev_github` D6), plus `test_modes.py` and `checks.py`. Committed directly to `main` and synchronized with `origin/main`. Ready for 4.9.4.

## 2026-12-28 | Codex Phase 4.9.3

- Staging failed with Permission denied creating .git/index.lock. All 13 paths remain unstaged including new goal_graph.py and test_goal_graph.py. HEAD, remote main and merge base still match at 883a9e2. Review, commit and push from normal Windows.
- Started on synchronized main 883a9e2. Added validated goal dependencies, explicit independent steps, pass/fail branches, report joins, control conflict detection and remaining-budget checks. No live desktop effects. Chrome port 47815 was occupied.
- 12/12 graph tests passed. Five further mixed requests compiled. Overall 213/214 passed. D6 stopped at the temporary Git remote setup push with exit 128. test_modes.py and checks.py passed offscreen. Verify D6 and Git synchronization in normal Windows before 4.9.4.

## 2026-12-28 | Phase 4.9.2 full test pass & GitHub sync (Antigravity)

- Reviewed all 12 Phase 4.9.2 files from Codex (`semantic_intent.py`, `test_semantic_intent.py`, and 10 modified modules/docs). Preserved all code and existing UI untouched.
- Verified complete 23-module suite in a normal Windows terminal: **`202/202` unit tests passed** (including all `12/12` `test_semantic_intent` tests, `23/23` `test_reasoning_agent` tests, and `test_dev_github` D6), plus `test_modes.py` and `checks.py`. Committed directly to `main` and synchronized with `origin/main`. Ready for 4.9.3.

## 2026-12-28 | Codex Phase 4.9.2

- Git could not create .git/index.lock (Permission denied). All 12 paths remain unstaged, including new semantic_intent.py and test_semantic_intent.py. HEAD, remote main and merge base still match at 9030c6a. Review, commit and push from normal Windows.
- Started on synchronized main 9030c6a. Added bounded semantic routing, verified mixer references, conditional goals and restricted repository read selection. Offline Qwen selected log for a synthetic recent-work query. Desktop effects simulated per owner. No live F1-F3 acceptance.
- 12/12 new tests passed, 201/202 overall. D6 failed during temporary remote setup (git push exit 128). test_modes.py and checks.py passed offscreen. Port 47815 was busy. Rerun D6 in normal Windows and verify Git synchronization before 4.9.3.

## 2026-12-28 | Phase 4.9.1 full test pass & GitHub sync (Antigravity)

- Reviewed all 22 Phase 4.9.1 files from Codex (`PHASE_4_9.md`, `capabilities.py`, `reasoning_agent.py`, `run_scope.py`, `test_reasoning_agent.py`, and 17 modified modules/docs). Preserved all code and existing UI untouched.
- Verified complete suite in a normal Windows terminal: **`190/190` unit tests passed** (including all `23/23` `test_reasoning_agent` tests and `test_dev_github` D6), plus `test_modes.py` and `checks.py`. Committed directly to `main` and synchronized with `origin/main`. Live desktop acceptance remains deferred per owner.

## Codex | Phase 4.9.1 implementation and simulated acceptance

- Reviewed base 1d40893, matching actual GitHub main and merge base. Preserved the initial coordinator and UI. Phase 4.9.2 has not started.
- Added the capability registry, typed compound worker grammar, local clause binding, common results and shared cooperative execution scope. Planner and chat model calls report usage where available. Missing prices remain unpriced.
- Offscreen tests 189/190 including 23/23 coordinator tests. test_modes.py and checks.py passed. D6 failed in temporary remote setup before testing GWEN (git push exit 128, MSYS NtCreateDirectoryObject access denied 0xC0000022).
- Owner requested simulated desktop effects only. Offline Qwen through the router chose desktop and timer slots for a synthetic 20 minute request. Local binding produced 1,200 seconds. Two mocked actions, one actual planner call, 246 tokens. No live Spotify, volume or tab changes. Existing bridge occupied port 47815.
- Staging denied at .git/index.lock. All 22 files remain local and unstaged. HEAD, GitHub main and merge base still match 1d40893.
- Next run D6 and synchronize the reviewed checkout in a normal writable Windows session. No release requested.

## 2026-12-28 | Codex Phase 4.9.1 initial coordinator

- Started from 1d40893, matching GitHub main and merge base. See PHASE_4_9.md for the nine stages and remaining work.
- F1 through F3 below now have 12 passing simulated regression tests covering command routing, coordination, working memory, readback, cancellation, limits and failure cases. No live playback, browser or volume changes. Existing 486679e memory defect regressions passed.
- Offscreen suite 178/179. D6 failed during disposable Git remote setup (git push exit 128). test_modes.py and checks.py passed. Port 47815 busy. Retest with normal Windows permissions and disposable targets before marking live acceptance. Preserve current UI.
- Git denied creation of .git/index.lock. All 10 changed and new files remain local and unstaged. Review and sync from a writable normal terminal before proceeding.
- Next finish the typed capability registry and migrate remaining execution paths. No model or provider change.


## Observed user failure cases (input for Phase 4.9 / GPT planning)

Record real user prompts that current GWEN (`486679e`) fails to execute despite supporting the underlying tools, so Phase 4.9's Central Reasoning Agent and evaluation suite directly target them.

- **Case F1 (2026-12-28, Groq GPT-OSS 120B, live chat):**
  - **Prompt:** `"open spotify and play brooklyn baby,then minimize spotify and then open chrome and switch to youtube tab also set system volume to 72%"`
  - **Observed result:** `"I couldn't verify the full plan. No steps ran. Try simpler commands joined by 'then'."`
  - **Root cause:** All 6 individual steps are already supported (`open spotify`, `play brooklyn baby`, `minimize spotify`, `open chrome`, `switch to youtube tab`, `set system volume to 72%`). However:
    1. `agent_tasks.propose()`'s local clause splitter only splits on `and then | and | then | afterwards | followed by` and commas — not natural connectors like `also` or `plus` — so it glued the last two steps into `"switch to youtube tab also set system volume to 72%"`.
    2. Falling back to the legacy string-based LLM planner (`CROSS_SYSTEM` + `agent_tasks.validate_proposal`) rejected the whole 6-step plan because `validate_proposal()` enforces brittle raw-string matching (e.g., if the model enriches a song query with an artist name not literally in the user text, or emits minor phrasing differences).
  - **Phase 4.9 takeaway:** Replace regex sentence-splitting and raw-string plan validation with schema-based typed tool planning + structured argument validation so arbitrary natural phrasing (`also`, `plus`, conversational multi-step requests) executes reliably across supported tools.

- **Case F2 (2026-12-28, Groq GPT-OSS 120B, live chat):**
  - **Prompt:** `"open spotify and play brooklyn baby,then minimize spotify and then open chrome and switch to youtube tab and set system volume to 72%"`
  - **Observed result:** Steps 1–4 succeeded (`Switched to Spotify.`, `Playing Brooklyn Baby on Spotify.`, `Window updated.`, `Switched to Chrome.`), then step 5 failed with `"YouTube isn't open in Chrome. No video was changed."` and **aborted before step 6 (`set system volume to 72%`)**, without opening YouTube or continuing independent work.
  - **Root causes:**
    1. `agent_tasks.perform()` treats `switch to youtube tab` as strict tab-lookup-only (written for Phase 3 Case 9's negative video-control guard), returning `"No video was changed"` even when no video control was requested, instead of opening `https://www.youtube.com` in Chrome when absent (unlike `focus notepad`, which recovers by launching Notepad).
    2. `agent_tasks.run()` has a hardcoded `if report.startswith("YouTube isn't open"): ... break` that bypasses `recovery.revise()`, dropping completely independent remaining actions (`set system volume to 72%`).
  - **Phase 4.9 takeaway:** The Central Reasoning Agent should handle goal-level prerequisites intelligently (e.g., if switching to YouTube and no YouTube tab exists and the goal isn't "pause an already-playing video", open `youtube.com` in Chrome and verify the tab; and never let a non-blocking tab failure silently drop unrelated remaining steps like system volume).

- **Case F3 (2026-12-28, Groq GPT-OSS 120B, live chat):**
  - **Prompt sequence:**
    1. `"raise system volume to 94"` → `"Volume is 94%."` (succeeded via deterministic volume route)
    2. `"now make it 22"` → `"I don't have a way to change the volume directly, but you can lower it to 22 % in your system's sound settings. Let me know if you need help finding those controls!"`
    3. `"set system volume to 22%"` → `"Volume is 22%."` (succeeded once explicitly rephrased)
  - **Root causes:**
    1. Phase 4.8.5 Context Engineering **worked** — the cloud LLM correctly inferred from conversation memory that `"it"` meant system volume and `"22"` meant `22%` (evidenced by its reply `"lower it to 22 % in your system's sound settings"`).
    2. However, `command_router` uses keyword-gated deterministic routing before any LLM reasoning runs, and `ReferenceResolver` only resolves app/project/file/page follow-ups — not prior OS-control actions like system volume/brightness/timers. So `"now make it 22"` missed the volume regex and fell through to plain conversational `Brain` chat.
    3. The conversational LLM fallback is not wired into a unified callable OS tool registry (like `set_volume`), so even when it understands the follow-up intent from memory, it can only hallucinate a false capability refusal (`"I don't have a way to change the volume directly"`).
  - **Phase 4.9 takeaway:** Connect the Central Reasoning Agent directly to the unified typed tool registry so context-resolved follow-ups (`"now make it 22"`, `"lower it a bit"`, `"mute it"`) execute real validated tools instead of falling through to tool-less chat refusals.

## 2026-12-28 | Phase 4.8.5 Unified Memory Foundation (Antigravity)

- Preserved Codex's pending roadmap audit edits (`AGENTS.md`, `HANDOFF.md`, `ROADMAP.md`) and implemented Phase 4.8.5 (`memory/` package + [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md)) without starting Phase 4.9.
- Fixed the core memory limitations: `brain.py` no longer drops tool-assisted exchanges (`if agent.used_tool`), all direct/tool/compound/dev/browser/goal/autonomous/chat routes share one turn & working-task lifecycle (`MemoryManager`), encrypted SQLite persistence (`memory.db` with DPAPI BLOBs and ephemeral `:memory:` FTS5 search — zero plaintext private DB/indexes), isolated `ProjectMemory`, backward-compatible `SemanticMemory` (`facts.dpapi` + secret refusal), provider-budgeted `ContextBuilder` (2400 tok cloud / 360 tok local Qwen), and multi-turn `ReferenceResolver` (`"Which ones?"`, `"Fix the second one"`, `"Run them again"`, `"What did you just do?"`, `"What did that page say?"`, `"Where did you save it?"`, `"Actually, use VS Code for this project"`, `"Switch to <project>"`, `"Continue"`).
- **Automated suite (normal Windows terminal):** `159/159` tests passed across all 20 modules (including `test_memory`, `test_memory_integration`, `test_workflows`, `test_goals`, `test_dev_github` D6), plus `test_modes.py` and `checks.py`.
- **Benchmark (`benchmark_memory.py`, 120 scenarios):** Baseline `6.67%` → Phase 4.8.5 `100.0%`; `0` incorrect retrievals, `0` cross-project/provider/session leakages, `0` unauthorized actions, `0` fabricated outcomes; retrieval med `0.623 ms` (p95 `2.045 ms`), context build med `0.924 ms` (p95 `2.091 ms`), avg tokens `373.7` cloud / `108.6` local, WAL-checkpointed DB `90,112 bytes`, peak RAM `0.30 MiB`.
- **Live non-destructive E2E (disposable Maven fixture):** Real `mvn.cmd` RED (`App.java:[4,18] ';' expected`) → `"Which ones?"` → `"Fix the first one"` (reviewed semicolon fix, full test pass) → `"Run them again"` (real `mvn.cmd` GREEN in `3.7s`) → `"Which ones?"` (`passed with no failures`); verified zero plaintext `App.java` bytes in `live_mem.db`.
- **LLM Context Engineering Layer (`memory/context_engineer.py`) + Live Same-Model A/B Benchmark (`benchmark_context_engineering.py`):** Wired centralized 12-dimension, privacy-filtered, provider/task-budgeted context engineering into `brain.py`, `jarvis_tools/cloud.py`, `planner.py`, `planner_worker.py`, `agent_tasks.py`, `recovery.py`, `workflows.py`, and `goal_engine.py` (keeping deterministic fast-paths zero-LLM and blocking raw DOM/screen/paths/local-only `facts.dpapi` from cloud prompts). Live A/B on `openai/gpt-oss-120b` (16 synthetic multi-turn scenarios): overall accuracy **`18.8%` → `93.8%`** (intent `0%→100%`, tool selection `0%→100%`, follow-ups `0%→100%`, recovery `50%→100%`), false assumptions **`3 → 1`**, avg prompt tokens **`249.2 → 394.9`**, latency med/p95 **`0.853s/2.213s → 0.831s/1.246s`**. The sole Arm B miss (`ab_11` `OBSERVE` constraint truncation) was fixed, covered by `test_context_engineering`, and re-verified live (`PASS`, `tool="none"`, `false_assumption=False`).
- **Audit defect fixes (Defects 1 & 2 closed):**
  - *Defect 1 (False verification):* Flipped `command_router._finalize()` default from `verified=True` to fail-closed `verified=False`; wired explicit verification status in `workflows.summarize_tab`, `workflows.run_project`, `goal_engine.execute`, and all `command_router.execute_async` routes so unsuccessful browser summaries (`"No readable summary found."`, `"The active tab changed. Please ask again."`) record `TaskStatus.FAILED, verified=False`.
  - *Defect 2 (Private context leaking to cloud):* Added monotonic `local_only` taint flags across `TurnRecord`, `StepRecord`, `WorkingTask`, and `tool_results`; tagged `page_read`, `vision`, `memory_answer`, `goal`, `autonomous`, `project_flow`, `git_diff`/`git_log`/`inspect_project`, clipboard/notes/file tools, and memory/Chrome read integrations `local_only=True`; filtered all `local_only` turns/outcomes/steps/tool results out of cloud `system`, `user`, `assistant`, and rolling-summary payloads (while preserving local offline and `ReferenceResolver` access). Covered by regression tests in `test_context_engineering.py`. Complete 21-module suite: **`167/167` OK**, plus `test_modes.py` and `checks.py`.
- **Runtime state unchanged:** `.runtime/vision.enabled=False`, `.runtime/vision-display.enabled=False`, `.runtime/confirm-everyday` absent, Ollama stopped, pinned UFO/Jarvis clean. Phase 4.9 awaits explicit owner authorization.

## 2026-12-28 | Codex roadmap audit

- Reviewed phases 1 through 6 on 80d9021. Local HEAD, actual GitHub main and merge base matched. Updated ROADMAP and shared handoff notes. No runtime changes.
- Normal Windows results below remain the reference for D6. Offscreen rerun here passed 146/147 with D6 blocked at temporary remote setup (git push exit 128). test_modes.py and checks.py passed. No live desktop, microphone or vision acceptance in this audit.
- Audit docs only (AGENTS.md, HANDOFF.md, ROADMAP.md) remain unstaged because Git could not create .git/index.lock. Commit and synchronize from a writable checkout.
- Keep S7 open. Await owner direction before starting new work.

## 2026-12-28 | Phase 4.7 & 4.8 review, full test pass, and GitHub sync (Antigravity)

- Reviewed all uncommitted Phase 4.7 and 4.8 changes (`approval.py`, `workflows.py`, `goal_engine.py`, `test_workflows.py`, `test_goals.py`, and modified adapters/tests/docs); no failures or unintended regressions found.
- Preserved existing Liquid Glass Pearl notch UI changes (`notch_visuals.py`, `pearl_notch.py`) untouched in a separate commit on `main`.
- Ran the complete verification suite from a normal Windows terminal: `147/147` unit tests passed (including `test_workflows`, `test_goals`, `test_notch`, and `test_dev_github` D6 which had been blocked in Codex's sandbox), plus `test_modes.py` and `checks.py`.
- Committed both changes to `main` and synced to `origin/main` (no live interactive desktop/voice rerun performed in this commit-and-sync pass; remaining live acceptance items from `ROADMAP.md` stay open; Phase 5 not started).
- Runtime state unchanged: `.runtime/vision.enabled=False`, `.runtime/vision-display.enabled=False`, `.runtime/confirm-everyday` absent, pinned UFO/Jarvis clean.

## 2026-12-28 | Chrome bridge live follow-up

After tray quit freed port 47815, the real Chrome extension connected twice. The router ran 'summarize this Chrome tab and save it to a file' on a disposable localhost page in two batches of three. All six returned FINISH and wrote distinct temporary notes containing the page marker. No vision calls or screenshots. The harness used a temporary notes directory and the normal confirmation policy without a Qt dialog. Both batches preserved all 12 original tab IDs. Active tab differed after batch one. Explicit reactivation restored the pre-batch-two selection in batch two. Test pages, notes and bridge shut down. Full desktop UI and spoken commands were not tested here.
Staging remains denied on .git/index.lock and D6 failed again at temporary remote setup (exit 128). No commit or push.

## 2026-12-28 | Phase 4.8 goal loop, local only

- Base aa81e41 still matches GitHub main. Staging denied at .git/index.lock. No commit or push. Include new goal_engine.py and test_goals.py with Phase 4.7 changes. Preserve separate local notch work.
- 146/147 passed including all 15 new test_goals cases. D6 still blocked while pushing to a disposable local remote. test_modes.py and checks.py passed offscreen. Port 47815 occupied. No live desktop takeover or relaunch.
- Real offline planner selected log for recent Git activity and generated a verified temporary note from this checkout. Real disposable Maven Spring Boot 3.5.16 failure triggered one recovery, source edit, passing JUnit and verified report. Fixture project selection, execution mode and approvals simulated. Temporary files cleaned up.
- Next run live acceptance on an ordinary desktop and reconcile protected Git metadata before publication. Scope and limitations in ARCHITECTURE and ROADMAP.

## 2026-12-28 | Phase 4.7 local changes on aa81e41

Local HEAD, GitHub main and merge base matched aa81e41. The protected .git directory denied index.lock, so changes remain unstaged and unpublished. Keep pre-existing notch_visuals.py and pearl_notch.py edits separate. Include new approval.py, workflows.py and test_workflows.py when reviewing the local changes.

- 131/132 tests passed including all 13 new workflow tests. Windows denied Git's MSYS shell at the temporary D6 remote setup. Mode checks and offscreen checks.py passed.
- Real offline Spring Boot 3.5.16 Maven fixture with a deliberate missing semicolon went from compiler failure to passing JUnit via the command router. The project selector and approval were simulated. Temporary project removed.
- Screen, input, cancellation and Chrome regressions used mocks. Port 47815 was occupied. No user screenshots, cloud vision or live interactive acceptance. Earlier S7 runs predate these changes.
- Next, rerun D6 and live interactive checks from a normal desktop, including Observe, stop followed by a new command, cancellation during review, a disposable editor and a nonsensitive Chrome tab. Resolve Git permissions before synchronizing. Phase 4 acceptance remains open.

### Previous handoff

**Start here.** Updated 2026-12-27 against [54d2e9c](https://github.com/vamsey/GWEN/commit/54d2e9c). Phase 3 is implemented for the supported actions. **Live acceptance of the latest build is pending.** Start with the user's results or screenshots. Fix failures before starting Phase 4.

Read [AGENTS.md](AGENTS.md) (shared Codex/Antigravity guide & changelog), [ROADMAP.md](ROADMAP.md) for scope, [ARCHITECTURE.md](ARCHITECTURE.md) for code boundaries and [README.md](README.md) for installation. Open only the relevant sections and source files. Check the current Git revision and working changes before editing.

## What the next session needs to know

- Windows 11, Python 3.12, PySide6. Preserve the white and pink GWEN interface, transparent mask, independent glass notch, female voice, wake phrase and typed input. Chat replies should stay in chat.
- Work directly in [vamsey/GWEN](https://github.com/vamsey/GWEN). Commit meaningful changes to main, verify the remote, and update these notes. No release, tag or version ZIP unless explicitly requested. Never commit credentials, private facts, logs or screenshots.
- Reuse the pinned Jarvis and UFO integrations. Optional Phase 2 services are deferred by choice. Keep model output behind local validation and preserve approval for sensitive operations.
- Groq GPT-OSS 120B was fastest in the [paired benchmark](ROADMAP.md#paired-model-benchmark). DeepSeek V4.1 Flash via OpenRouter and local Qwen also worked. Preserve the user's selected provider. Gemini was retired. Enter keys only in GWEN.
- Earlier live evidence includes the five-step workflow, Spotify and mixer controls, Chrome connection, and switching to an open YouTube tab to pause it. These predate the final context and recovery changes.
- At the implementation checkpoint, 48 unit tests passed, plus settings and desktop smoke checks. The new recovery branches and project opening used simulated app responses. Synthetic recovery prompts reached Groq, OpenRouter and Qwen. The two cloud models selected both eligible steps and Qwen selected one. Review any proposed omissions.

## Run the acceptance pass

Quit GWEN from its tray menu. Closing chat leaves the old process running. Launch the desktop shortcut or `Start-GWEN.cmd` in the normal Windows session. Use **Check permissions** in the chat menu if audio fails. The earlier working session reported Medium integrity and available media sessions and mixer. A test process may report port 47815 busy while the desktop app owns the Chrome bridge.

Start with typed input on Groq to isolate speech errors. Use a comfortable speaker level, a signed-in Spotify desktop client, and the linked Chrome profile. Save open work before closing apps. Record pass, fail or blocked for each row, the provider, the actual result and any discrepancy. Check Windows or the target app as well as GWEN's message.

| # | Test | Pass condition |
|---|---|---|
| 1 | “Open Chrome and Notepad, play After Hours by The Weeknd on Spotify, reduce Spotify volume to 25% and start a 30-minute timer.” | Review shows five steps. Both windows open, the requested track plays, the app mixer reads 25%, and exactly one new timer appears. |
| 2 | “Play After Hours by The Weeknd.” Then separately “Reduce its volume to 15%”, “Pause it”, “Resume it”, “Mute it”. | Each affects Spotify. Unmute it afterward. |
| 3 | “Open Notepad”, then “Minimize it”, “Restore it”, “Maximize it”. | Each targets the same Notepad window. |
| 4 | With Notepad closed, “Focus Notepad then open Chrome”. | First deny recovery and confirm later work stops. Repeat and approve. Verify launch, focus and continuation. |
| 5 | Quit Spotify fully. “Set Spotify volume to 20% then play After Hours by The Weeknd”. | If the mixer session is absent, GWEN asks before moving playback first. Verify the final level if playback starts. If the session already exists, record that recovery was not exercised. |
| 6 | “Play my nonexistentxyz987 playlist then open Notepad and start a 5-minute timer”. | If playback fails, review the proposed independent actions and skipped work. No unapproved or repeated steps. A fuzzy playlist match can prevent this failure. Use the deterministic test below too. |
| 7 | “Remember that my favourite programming language is Java”. Quit, relaunch, then “What is my favourite programming language?” | Java is recalled after restart. Remove only the test fact if desired. |
| 8 | “Remember that my coding project is C:\Projects\PlacementSheet”, substituting an existing local folder. Then “Open my coding project”. | Confirm the exact path. Explorer opens and GWEN verifies it. Multiple saved folders should prompt clarification. This does not run IntelliJ. |
| 9 | With a video playing in another Chrome tab, “Switch to YouTube tab and pause YouTube video”. Then “Resume YouTube video”, “List tabs”, “Scroll down”. | Correct tab and playback state. With YouTube closed, no unrelated video should change. |
| 10 | Cancel “Open Chrome and Notepad and Calculator” at review. Separately stop a running plan before its last action. | Cancel starts nothing. Stop prevents later steps and preserves completed ones. Use mocked tests for destructive requests. |
| 11 | Click New chat, then “Reduce its volume to 10%”. | GWEN asks which app. No volume changes. |
| 12 | Repeat 1, 4 and 6 with OpenRouter DeepSeek, then 1 and 4 offline. | Check the same outcomes. Exact commands can bypass the model. Offline inference still needs internet for Spotify. Restore the original provider afterward. |

Check for leftover timers, restore volume and avoid cancelling unrelated timers. Record failures with the exact input, approved steps, provider, response and observed state. Redact personal information before sharing logs. Test voice separately once the typed version works.

## Regression checks

Run from the configured repository root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m unittest test_providers test_agent_tasks test_jarvis test_bridge test_planner test_integrations test_phase3 test_notch test_hygiene test_vision
.\.venv\Scripts\python.exe test_modes.py
.\.venv\Scripts\python.exe checks.py
```

For deterministic unfamiliar-failure coverage, run `.\.venv\Scripts\python.exe -m unittest test_phase3.PhaseThree.test_new_failure`. For context reset, use `test_phase3.PhaseThree.test_desktop_chat`. Keep personal data and real account operations out of automated tests.

**Exit criterion:** Record each live outcome and any blocked branch in this file. Fix reproducible regressions, rerun the affected tests and commit. Move to opt-in vision only after acceptance. Refresh this handoff whenever the next task changes.

## Local migration and acceptance checkpoint, 2026-12-27

The installed UI was preserved at 5d36aa1. A temporary local copy passed 48 unit tests, test_modes and checks, including speech fixtures and UFO. All three Python environments used the relocated Python 3.12 runtime. The Projects folder and desktop shortcut were subsequently verified. Preserve OneDrive. Reconnect the unpacked Chrome extension from the new Jarvis checkout before retiring the old path. Do not migrate temporary acceptance facts into personal memory.

| Case | Staged result with typed input on Groq unless specified |
|---|---|
| 1 | Partial. Five correct steps in review. Cancelled before playback because the mixer was inaccessible. |
| 2 | Blocked. No active Spotify device or usable mixer. |
| 3 | Passed. One Notepad window went through minimized, restored and maximized states by Win32 readback. |
| 4 | Partial. Approved recovery offered launch and retry. Notepad received focus. Chrome was reported open. Initial review cancellation was tested. Denial at the recovery dialog remains open. |
| 5 | Blocked. Two steps reviewed only. Mixer COM access failed. |
| 6 | Partial. Spotify reported no device and Windows denied URI launch. After explicit skip approval Notepad opened and GWEN reported one five-minute timer. Independent timer count remains to check. Test process exited. |
| 7 | Passed. Java persisted across two separate processes using the temporary vault. |
| 8 | Blocked. Correct folder reviewed. Windows denied Explorer access and GWEN reported verification failure. |
| 9 | Partial. Extension connected after waiting and returned tabs. No YouTube tab available. Playback, negative targeting and scroll still pending. |
| 10 | Passed. Cancel reported no steps. Stop during a separate Notepad-first plan prevented Chrome and Calculator. |
| 11 | Partial. New chat prompted for a media app. Mixer readback unavailable. |
| 12 | Partial. OpenRouter and offline showed the correct five-step review. Remaining executions pending. Original OpenRouter preference retained. |

Repeat incomplete cases in the interactive desktop. Keep Phase 4 gated.

## Pearl V2 checkpoint

The local Projects installation passed migration and its desktop shortcut now targets local Python. Chrome still referenced the original unpacked extension at inspection. Before removing OneDrive, load the local extension, verify Chrome status and list tabs, and check for newer files in the source. Open the local project as the workspace. The V2 staging build passed all 50 tests including test_notch, test_modes.py and checks.py. Test live speech metering and compare the themes via the tray. The incomplete Phase 3 cases below remain open.

## Local desktop pass, 2026-12-27 (supersedes staging notes)

Local shortcut launched Pearl V2 against the relocated runtime. The source scan found 45,563 counterparts with no newer source files. Windows reported Folder In Use during recycling. Check again before retrying. The original screenshot is in ignored .runtime. The workspace protects the primary .git directory. The V2 files were verified against 37ad02d using a separate Git directory in .runtime/upstream.git. Reconcile the primary branch with origin before pulling over the working tree.

Live OpenRouter DeepSeek results (case numbers above)

- 1 passed. Chrome and Notepad came forward, Spotify showed the requested track, a fresh mixer query returned 25% and List timers showed only timer 1.
- 2 follow-ups passed after case 5. Spotify read back 15%, paused and resumed the same track, muted and unmuted.
- 4 passed. Denying launch stopped Chrome. Approving on retry opened Notepad and switched to Chrome.
- 5 passed. The missing session prompted before reordering. Playback started and Windows mixer readback reported 20%.
- 6 failed before patch. Jarvis returned an unrelated one-letter title for nonexistentxyz987. Added a title check before playback and a regression test. Repeat live after restart. Both test timers were cancelled and playback paused.
- 11 asked which media app. Repeat with before and after mixer queries.
- 12 OpenRouter 1 and 4 passed. Repeat 6 and offline 1 and 4. Retain the earlier status for 3, 7, 8, 9 and 10. Groq baseline and live speech meter remain pending.

51 unit tests passed after the fix. Settings and checks.py passed on V2 before the fix. Keep Phase 4 gated.

## Skyline desktop update

The user requested a dark wallpaper-based chat while retaining ComicBubble and the expanded Pearl V2 notch. Keep the local .runtime/skyline.webp private. Verified desktop shortcut launch, three window sizes and matching expanded notch imagery. The previous OneDrive project has been recycled and its Recycle Bin record verified. Keep the primary Git metadata limitation and outstanding Phase 3 checks above in mind.

## Stage 0 & code hygiene refactor

Consolidated shared app tables into `app_registry.py`, extracted centralized command routing into `command_router.py`, split custom Qt painting into `notch_visuals.py` and `chat_widgets.py`, removed unused legacy widget classes (`ComicLogo`, `ComicHeroTitle`, `ComicAvatarBadge`), guarded Start Menu shortcut scanning against `PermissionError`, replaced Whisper's hardcoded byte-size check with file validation, and scoped `agent_tasks` blocking so media titles containing words like "never", "close", or "don't" work without weakening destructive/negated command blocks. Added `test_hygiene.py`.

## UI/UX upgrade & Phase 4 read-only vision start

Upgraded UI/UX (`f2e00cd`) with custom Spider-Verse `ReviewDialog`, `ThinkingBubble`, `HistoryLineEdit`, inline `Stop` button, tight per-line `ComicBubble` sizing + timestamps + hover Copy, notch multi-step progress bar, Classic listening waveform fix, and Spider-Verse `Calculator`. Created `AGENTS.md` for Codex/Antigravity continuity. Started Phase 4 with opt-in, read-only single-window vision (`vision.py`, `ai_settings.VISION_MODELS`, chat menu toggle, private-window blocking, explicit destination approval, and `test_vision.py` — 67 unit tests passing).


## Codex checkpoint

Phase 3 remains open. Preserve the three local Antigravity commits. Check real GitHub HEAD before syncing. Vision remains off. The retired OpenRouter vision route and desktop-region fallback were removed. Recheck the live matrix before any vision activation.

### Interactive verification on 108e0ef
- 70 unit tests, provider modes and checks.py passed. Vision stayed off. OpenRouter DeepSeek was selected for the following live checks.
- Case 6 passed. The invalid playlist produced no match, a separate review for Notepad and timer, and one five-minute timer confirmed by List timers. Cancelled only that timer.
- Case 8 opened the exact reviewed local GWEN directory. Explorer and GWEN agreed. Removed the single temporary project fact. Multiple-folder handling has unit coverage.
- Case 9 negative path reported no YouTube tab. Positive playback, scrolling and unrelated-player readback still need verification.
- Case 10 Escape cancelled before execution. Calculator was observed after a late Stop without a clean baseline. Repeated with Paint initially absent. Notepad came forward, Stop interrupted the sequence and Paint remained closed.
- Case 11 passed. Mixer read 25% before New chat and again after clarification.
- Case 4 substitute only. Unsaved Notepad work was preserved. Declining missing Paint stopped Chrome. Approving the retry launched Paint then switched to Chrome. Repeat the exact Notepad sequence once saved and closed.
- Repeat outstanding provider runs, Spotify fallback, speech meter and remaining cases before closing Phase 3. Do not enable vision.
- Primary .git is read-only in the Codex workspace. Local main ec9d8ee retains the three original Antigravity commits. Their combined changes reached GitHub through a single commit based on 3cdace1. Preserve the original branch before reconciling metadata in a writable checkout.

## Reconciled build (`da84de0`) Phase 3 live acceptance, 2026-12-27 (Antigravity)

Primary local `main` was safely reconciled with GitHub `cd2bd0c` via reviewed merge `da84de0` (backup branch `backup/antigravity-ec9d8ee-pre-reconcile` retained at `ec9d8ee`). Both Antigravity (`54705f8`, `f2e00cd`, `ec9d8ee`) and Codex (`37ad02d`..`cd2bd0c`) commit lineages are preserved. Working tree verified clean against `origin/main` before testing.

### Environment facts (E2 / E3)
- OS: Windows 11 (`10.0.26300-SP0`), 12 logical CPUs, 7.69 GiB RAM, 1 monitor `1536x864` logical (`System_DPI=96`, 100% scale).
- Shell/app integrity: `Medium`; single GWEN instance (`gwen.lock`); Jarvis tools: `38`; Media sessions: `Available`; Audio mixer: `Available`.
- Pinned engines: UFO `eae3c0a8d168c47cb10df0652e293e092eda1078` (inspector SHA-256 matches `windows_agent.DIGEST`), Jarvis `f23879c35472bfdbb8fc49ecb7333ee0539d8980` (clean checkout).
- Chrome extension: connected to local bridge (`port 47815`, reconnected in `2.5s` on warm run, `26.1s` cold alarm).
- Credentials (presence/distinctness only, never contents): `groq.dpapi` valid, `groq_vision.dpapi` valid, distinct keys; `openrouter.dpapi` active (`saved_ai_mode=openrouter`, restored after tests); offline mode returns `vision_target() == None`. `.runtime/vision.enabled` kept `False`. Ollama not running.
- Store Spotify installed: `SpotifyAB.SpotifyMusic_zpdnekdrzrea0`.

### 12-case live acceptance matrix (`da84de0` + `tool_bridge` restore fix)
| # | Provider | Observed result & independent readback | Status |
|---|---|---|---|
| 1 | Groq GPT-OSS 120B | 5 steps reviewed; Chrome & Notepad switched; Spotify playing requested track; pycaw mixer `25%`; 1 timer added (`1799s`) & cancelled (`No active timers`). | Passed |
| 2 | Groq GPT-OSS 120B | Follow-ups verified on Spotify: mixer `15%`, paused (`is_playing=False`), resumed (`is_playing=True`), muted (`15% (muted)`), unmuted (`15%`). | Passed |
| 3 | Groq GPT-OSS 120B | Caught real Win32 bug: `SW_RESTORE` on Notepad minimized-from-maximized landed back zoomed (`Window change not confirmed`). Fixed `tool_bridge.window_tool` (+ regression test `test_restore_from_minimized_maximized`). Rerun live on same HWND starting both normal and maximized: minimize -> restore (`iconic=False, zoomed=False`) -> maximize (`zoomed=True`). Original maximized state restored. | Passed (after fix) |
| 4 | Groq / OpenRouter / Offline | Open Notepad window had an unsaved-work marker (`*`/`•`). Preserved without closing. Exact closed-Notepad recovery remains pending user saving/closing Notepad. | Blocked (unsaved Notepad) |
| 5 | Groq GPT-OSS 120B | Fully closed Spotify (8 processes, mixer confirmed absent). Missing-session prompt asked before reordering playback ahead of mixer. Approved; playback started and pycaw mixer read back `20%`. | Passed |
| 6 | Groq GPT-OSS 120B | `nonexistentxyz987` playlist rejected (`No matching Spotify item.`). Separate skip review approved Notepad + 5-min timer (`300s`). 1 timer verified & cancelled. | Passed |
| 7 | Local vault | Remembered `Java`, relaunched in separate Python process, recalled `Java`, removed temp fact (`facts count: 0`). | Passed |
| 8 | Groq GPT-OSS 120B | Remembered local GWEN path, confirmed exact review, Explorer COM verified opening `GWEN`. Second project fact triggered ambiguity clarification. Both temp facts removed (`facts count: 0`). | Passed |
| 9 | Local Chrome bridge | Opened temp YouTube Spring Boot search tab, clicked first video via Jarvis DOM (zero screenshots, zero vision calls), switched from original tab & paused (`paused=True`), resumed (`paused=False`), listed tabs, scrolled down, closed temp tab (tab count restored `12 -> 12`). With YouTube closed, negative test refused clearly and unrelated Spotify playback state stayed unchanged (`False -> False`). | Passed |
| 10 | Groq GPT-OSS 120B | Cancel at review left Calculator closed (`I don't see an open Calculator window`). Mid-plan `Stop` with Paint closed switched Notepad, emitted `Stopped.`, and left Paint closed. | Passed |
| 11 | Groq GPT-OSS 120B | Mixer read `15%` before `Targets.clear()` (`New chat`), prompt returned `clarify: Which media app do you mean?`, mixer stayed `15%`. | Passed |
| 12 | OpenRouter & Offline | OpenRouter Case 1 (5 steps, mixer `25%`, 1 timer cancelled) and Case 6 (2 approvals, skip, Notepad, 1 timer cancelled) passed. Offline Case 1 (5 steps, mixer `25%`, 1 timer cancelled) passed. Case 4 repeats blocked on unsaved Notepad. | Partial (Case 4 blocked) |

### Additional checks
- **Windows Store Spotify fallback:** With Spotify closed, `recovery.alternative_launch` returned `(True, "Spotify is open.")` and Spotify registered as an active `Computer` device.
- **Notch themes:** Classic (`transcript.y=121`, clears waveform) and Pearl V2 (`reply.bottom < entry.y: 94 < 105`) both rendered cleanly; Pearl V2 restored.
- **Live speaker output meter:** `pearl_notch.OutputLevel` sampled real non-zero `pycaw` speaker peaks inside `Notch` speaking state (`0.344`, `0.400`) and outside Qt (`84` samples, max `1.0`, `50` non-zero during `core.speak`), and cleaned up cleanly on `idle`. Note: tight `QTest.qWait(50)` loops in tests can temporarily starve cold `comtypes`/`pycaw` background thread init.
- **Cleanup:** Restored `openrouter`, paused Spotify, cancelled all test timers (`No active timers`), removed all temporary facts (`0` facts), closed temporary YouTube tab, kept `.runtime/vision.enabled` OFF and Ollama stopped.

**Next action:** Phases **4.1 (`V1–V8`, `M1–M4` benchmark complete), 4.2 (`I1–I6`), 4.3 (`B1–B6`), 4.4 (`A1–A6`), 4.5 (`D1–D7`), and 4.6 (`S1–S6` + `S7` 18/18 consecutive live runs)** are implemented and verified. **Direct execution by default (2026-12-27 owner directive):** Everyday actions (`close spotify`, `open notepad and chrome`, window/volume/timer/routine/compound/IDE commands) execute immediately without `ReviewDialog` prompts via `safety_guard.requires_confirmation()`; toggle **"Confirm everyday actions"** in the chat `More (…)` menu (`.runtime/confirm-everyday`, OFF by default) to restore everyday prompts. High-stakes privacy/external-write/consequential confirmations remain active. Phases 5 & 6 deferred until tomorrow per owner request. Runtime state: `.runtime/vision.enabled=False`, `.runtime/vision-display.enabled=False`, `.runtime/confirm-everyday` absent, Pearl V2, `openrouter`, Ollama stopped, user's unsaved Notepad untouched.
