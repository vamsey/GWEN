# AGENTS.md — Shared Guide for Codex & Antigravity

Read this file first when resuming work on **GWEN** from either **Codex** or **Antigravity**.
Also consult [HANDOFF.md](HANDOFF.md), [ARCHITECTURE.md](ARCHITECTURE.md), and [ROADMAP.md](ROADMAP.md).

## 1. Environment & Platform Rules
- **OS / Runtime:** Windows 11, Python 3.12 (`.venv\Scripts\python.exe`), PySide6 (`PySide6-Essentials`).
- **Launcher:** `Start-GWEN.cmd` launches `gwen.py` via `.venv\Scripts\pythonw.exe`. Closing chat only hides it; **quit GWEN from the system tray** before relaunching to pick up code changes.
- **Git hygiene:** Commit meaningful changes directly to `main` (never commit `.runtime/`, API keys, tokens, private facts, logs, or screenshots). No tags/releases/ZIPs unless the user asks.
- **Pinned third-party engines:** Keep Microsoft UFO (`.runtime/phase1/ufo-src`) and Jarvis (`.runtime/phase1/jarvis-review`) unmodified; put all GWEN logic in tracked adapters.

## 2. Current Module Map
| Module | Ownership |
|---|---|
| `app_registry.py` | **Single source of truth** for `LAUNCH_TARGETS`, `APP_ALIASES`, `MANAGED_PROCESSES`, `PLANNER_TARGETS`, `DISPLAY_NAMES`, `PRODUCT_LABELS`, `MIXER_APPS`, `MEDIA_FOLLOWUP_APPS`, `DESKTOP_MEDIA_APPS`. Re-exported by `tools_gwen.py`, `windows_agent.py`, and `planner.py`. |
| `command_router.py` | Pure priority-ordered `classify(text, targets)` + `try_local()` + `execute_async()` dispatch pipeline (Calculator → context follow-up → compound `agent_tasks` → opt-in `vision` → `integrations` → `tool_bridge` → media/mixer → `windows_agent`/`planner` → local shortcuts → `Brain`). |
| `gwen.py` | Qt event loop, tray, `Notch` controller, voice/UI signal wiring, `ReviewDialog` invocation, and `run_command()` delegation to `command_router`. |
| `notch_visuals.py` | Classic Spider-Gwen Pearl notch painting (`GlassPanel`, `MicLight`, `draw_spider_crest`, icons, `NOTCH_STYLE`, step progress bar). |
| `pearl_notch.py` | Pearl V2 floating pill layout, painting, `pycaw` speaker-peak `OutputLevel` meter, and multi-step progress bar. |
| `desktop.py` | `Chat` skyline window (model selector, Spotify/Chrome/Vision setup, `ThinkingBubble`, inline Stop button, `HistoryLineEdit`, per-line `fit_bubbles`) and Spider-Verse `Calculator` with expression preview. |
| `chat_widgets.py` | Reusable Spider-Verse widgets: `ComicBubble` (Miles/Gwen suits, timestamps, hover Copy), `ComicAvatarSmall`, `ThinkingBubble`, `HistoryLineEdit`, `ReviewDialog` (numbered step cards + 60s animated countdown), and stylesheets. |
| `vision.py` | **Phase 4 opt-in read-only window vision**: `.runtime/vision.enabled` gate, `inspect_structured_first` priority wrapper, `CaptureScope` revalidation (handle/PID/process/title/bounds/topology), multi-window disambiguation, isolated `PrintWindow` capture in memory (never saved to disk), private/sensitive window blocker, and separate `run_display` gate. |
| `screen_context.py` | **Phase 4.1 structured-first screen understanding**: Microsoft UFO UIA read-only control/text extraction, native local Windows WinRT OCR via stdin (zero temp files), and metadata-only `ObservationCache` (TTL 120s, max 4 windows, invalidates on title/bounds/foreground/topology changes). |
| `display_manager.py` | **Phase 4.1 display topology & opt-in capture**: separate `.runtime/vision-display.enabled` gate, `list_monitors` (DPI, scale, orientation, negative coords), `topology_fingerprint`, `desktop_to_image_coords`, overlapping private-window refusal, and masked multi-monitor capture in memory. |
| `desktop_control.py` | **Phase 4.2 typed UIA-first mouse/keyboard control**: `DesktopAction` validator, allowlisted shortcuts, UFO UIA `invoke`/`select`/`set_value` first (`windows_agent.invoke_control`), verified virtual-desktop `SendInput` (100/125/150% DPI & negative coords), interference/focus abort, and `release_held_inputs()`. |
| `browser_control.py` | **Phase 4.3 intelligent origin-bound browser control**: wraps pinned Jarvis Chrome bridge with `TabBinding`, origin/redirect & sensitive/CAPTCHA guards, bounded waits, separate form fill/submit approval, untrusted-data tagging, and zero-vision YouTube search + play first video. |
| `autonomous_agent.py` | **Phase 4.4 autonomous agent execution**: persisted `OBSERVE`/`ASSIST`/`AGENT` modes (`.runtime/agent-mode`), typed `TypedStep`/`AgentPlan` schemas (max 8 steps, max 2 revisions), verified single-action `AgentRunner`, per-run budgets, pause/resume scope revalidation, emergency stop (`release_held_inputs()`), safe extractive summarizer, and itemized `AgentReport`. |
| `dev_assistant.py` / `github_workflow.py` | **Phase 4.5 developer & GitHub workflows**: Maven/Gradle/Spring Boot detection, IntelliJ/VS Code launch, secret-redacting diagnostics, allowlisted `shell=False` build profiles, diff preview/apply/rollback, PID-scoped `ManagedService` + zero-vision Chrome localhost check, secret-scanned Git commits, fast-forward-only pushes, and `ls-remote` SHA verification. |
| `safety_guard.py` | **Phase 4.6 safety & reliability guard**: one-click capture revoke, persistent `vision_activity_badge()`, global `Ctrl+Alt+F12` emergency hotkey, sleep/lock/session-change auto-expiry, `SensitiveLogFilter` scrubbing base64/images/secrets from logs, and `RunTracker` discarding late replies. |
| `memory/` (`manager.py`, `context_engineer.py`, `conversation.py`, `working.py`, `episodic.py`, `semantic.py`, `project.py`, `context_builder.py`, `resolver.py`, `storage.py`, `privacy.py`, `schemas.py`) | **Phase 4.8.5 Unified Memory & Context Engineering Foundation**: single source of truth for full-session conversation memory (rolling compression, late-reply & cancel guards), structured `WorkingMemory` (`CREATED`..`CANCELLED`), DPAPI-encrypted SQLite persistence (`memory.db`) with in-memory `:memory:` FTS5 search (zero plaintext sensitive DB/indexes), isolated `ProjectMemory`, backward-compatible `SemanticMemory` (`facts.dpapi`), centralized `ContextEngineer` actively shaping all LLM requests (`brain`, `cloud`, `planner`, `agent_tasks`, `recovery`, `workflows`, `goal_engine`) with dynamic provider/task budgets and cloud data-boundary filtering, and multi-turn `ReferenceResolver`. See [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md). |
| `agent_tasks.py` / `recovery.py` / `task_context.py` | 8-step cross-app compiler & validator, clause-aware `has_blocked_clause`/`has_blocked_request`, opaque-index bounded recovery (max 2 revisions), 10-min session target follow-ups (linked to `MemoryManager`), and saved Explorer project folder opening. |
| `ai_settings.py` / `brain.py` / `planner.py` / `planner_worker.py` | Windows DPAPI per-provider key encryption (`groq`, `groq_vision`, `openrouter`, `deepseek`), local Qwen 0.5B chat & 1.5B planner worker, vision model mapping (`VISION_MODELS`). |
| `core.py` | Offline Vosk wake-word, CPU `faster-whisper` (`_whisper_model_ready` checks required files), Windows `System.Speech` female TTS. |
| `windows_agent.py` / `tool_bridge.py` / `integrations.py` / `tools_gwen.py` | Isolated UFO/Win32 inspector (SHA-256 verified), guarded Jarvis tool bridge, DPAPI vault (`facts.dpapi`, `routines.dpapi`, `spotify.dpapi`), Chrome WebSocket bridge (port `47815`), safe Start Menu `.lnk` walker (`_walk_links`). |

## 3. Hard Safety & UX Invariants (Never Break)
1. **No arbitrary shell/code execution** from model text. Local models use GBNF grammars; cloud models only propose allowlisted tools/steps.
2. **Cancel is default** on `ReviewDialog` (60s expiry, `Escape` rejects, `desktop_stop` auto-cancels).
   - **OWNER DIRECTIVE (2026-12-27 — for ChatGPT Codex & Antigravity):** The owner explicitly insisted on **direct execution by default** — removing confirmation dialogs (`ReviewDialog` popups) for everyday tasks (`close spotify`, `open notepad and chrome`, window actions, timers, volume/mixer, theme, routines, compound plans, IDE/project commands) so GWEN acts immediately like a real personal assistant. **Do NOT re-introduce confirmation alerts for everyday tasks unless the owner explicitly requests it.** Controlled by `safety_guard.requires_confirmation()` and the opt-in `.runtime/confirm-everyday` toggle (OFF by default; `"Confirm everyday actions"` in the chat `More` menu). Keep confirmations ONLY for high-stakes privacy/external-write/consequential boundaries (screen vision/OCR capture & destination disclosure, form submissions, `git push`, build/dependency edits, forgetting memories, disconnecting Spotify, out-of-scope/paused-drift steps).
3. **Verify after acting** via real OS/app readbacks (Win32, `pycaw`, Spotify `/me/player`, Chrome tab state, Explorer COM).
4. **Pre-Capture Approved Vision only:** Never capture any window or display silently, never save vision images to disk, always block private/password/incognito/banking windows, and always show the explicit pre-capture `ReviewDialog` approval popup naming the exact window/display + destination model (`Groq Qwen 3.8 27B Vision`).
   - **OWNER DIRECTIVE (2026-12-28 — for ChatGPT Codex & Antigravity):** The owner explicitly directed **"just pre capture approval popup is enough"** for direct interactive vision requests (`command_router` `vision` & `general_reasoner` `screen_vision` pass `require_opt_in=False`) — do NOT block interactive vision requests behind manual menu opt-in switches while keeping the mandatory pre-capture approval dialog, private-window blocker, in-memory-only capture, and `Ctrl+Alt+F12` instant cancel intact.
5. **Preserve UI identity:** Dark skyline chat (`Chat`), Miles/Gwen `ComicBubble`, Pearl V2 + Classic notch toggle, female voice, tray-first lifecycle (`Chat` close only hides).
6. **Keep `Chat.feed` layout contract:** After `Chat.reset()`, `feed.count() == 3`; after one user+assistant turn, `feed.count() == 5` and `feed.itemAt(4)` holds the assistant `QLabel(objectName="message")` (`ThinkingBubble` must always be cleared before final `add()`/`stream()`).

## 4. Verification Commands
Run from `c:\Users\saima\Projects\GWEN` in PowerShell:
```powershell
.\.venv\Scripts\python.exe -m unittest test_providers test_agent_tasks test_jarvis test_bridge test_planner test_integrations test_phase3 test_notch test_hygiene test_vision test_screen_context test_desktop_control test_browser_control test_autonomous_agent test_dev_github test_safety_reliability test_workflows test_goals test_memory test_memory_integration test_context_engineering test_reasoning_agent test_semantic_intent test_goal_graph test_observation
.\.venv\Scripts\python.exe test_modes.py
.\.venv\Scripts\python.exe checks.py
```
Note: Inside sandboxed terminals (`Low` integrity), WinRT media sessions, `pycaw` mixer, and UFO window enumeration are denied by Windows UIPI. Live desktop verification requires normal `Medium` integrity (and quitting any old GWEN process so port `47815` / `gwen.lock` are free).

## 5. Cross-Agent Change Log
Append a short entry here whenever switching between Codex and Antigravity.

### Codex — Groq vision setup
- Use Groq Qwen 3.8 27B for approved window images and GPT-OSS 120B for Groq chat. Keep the two accounts separate. Qwen uses the groq_vision DPAPI slot exclusively. Prompt from the model menu only when missing. Never copy or reuse a chat key for vision. The local 2B trial was stopped at user request. Leave Ollama stopped. Live vision acceptance is pending.

### Codex — Phase 4 routing priority
- Added the structured-control requirement and browser acceptance cases in PHASE_4_CHECKLIST.md. Keep Phase 3 acceptance open.

### Through `eacc6e0` (Codex)
- Built Phases 1 & 3 core: Windows 11 desktop shell, Vosk + Whisper + TTS, pinned UFO inspector & host planner, pinned Jarvis registry & Chrome extension, Spotify OAuth + verified playback, DPAPI encrypted keys/facts/routines, 8-step cross-app planner, session follow-ups, bounded opaque-index recovery, paired Groq/OpenRouter benchmark, Pearl V2 notch, skyline chat, and Spotify playlist exact-title guard.

### `54705f8` — Stage 0 & Code Hygiene Refactor (Antigravity)
- Created `app_registry.py` (single source of truth for apps/aliases/processes/display labels) and wired `tools_gwen.py`, `windows_agent.py`, `planner.py`, `task_context.py`, `agent_tasks.py`.
- Extracted centralized `command_router.py` (`classify`, `try_local`, `execute_async`) out of `gwen.py`.
- Split UI painting into `notch_visuals.py` and `chat_widgets.py`; removed dead legacy classes (`ComicLogo`, `ComicHeroTitle`, `ComicAvatarBadge`).
- Fixed 3 Stage 0 bugs: Start Menu `PermissionError` guard (`_walk_links` in `tools_gwen.py`), Whisper file-presence check (`_whisper_model_ready` in `core.py`), and clause-aware `BLOCK` filtering (`has_blocked_clause`/`has_blocked_request` in `agent_tasks.py`) so song titles like *"Never Gonna Give You Up"* or *"Close to You"* work.
- Added `test_hygiene.py`.

### `f2e00cd` — 10/10 UI/UX Upgrade & Live Desktop Verification (Antigravity)
- Replaced stock `QMessageBox` in `Notch.review()` with custom Spider-Verse `ReviewDialog` (numbered step cards, live `60s` countdown bar, `Approve & Run`, Cancel default). Updated `test_agent_tasks.py` accordingly.
- Upgraded `Chat` & `ComicBubble`: tight per-line width sizing + `QSizePolicy.Maximum`, timestamps, hover Copy pill (`Copied ✓`), animated `ThinkingBubble`, inline composer `Stop` button, pink composer focus rim, `Routines` chip, and `HistoryLineEdit` (`↑`/`↓` command history in Chat & Notch).
- Fixed Classic notch listening waveform overlap (`notch_visuals.py` + `test_classic_listening_clears_waveform`) and added live `N/M` pink-to-cyan step progress bar to Pearl V2 and Classic notches.
- Upgraded built-in `Calculator` to Spider-Verse glass theme with live expression preview.
- Verified live on Windows 11 desktop (`Medium` integrity): permissions check (`38` Jarvis tools, Media/Mixer available), live `ReviewDialog` appearance & `Escape` cancel.

### Phase 4 Start — Opt-In Read-Only Window Vision (Antigravity)

Follow [PHASE_4_CHECKLIST.md](PHASE_4_CHECKLIST.md) for 4.1 through 4.6, model selection and live acceptance. Phase 3 remains the entry gate.

- Added `VISION_MODELS` in `ai_settings.py` (Groq Llama 4 Scout Vision, optional local Ollama vision) with zero silent cloud fallback.
- Created `vision.py` implementing opt-in `.runtime/vision.enabled` gating, single-window in-memory JPEG capture (`PrintWindow` only), private/sensitive window blocking, cancellation checks, and explicit destination approval.
- Wired `vision` route into `command_router.py`, opt-in toggle into `desktop.py` menu, and added `test_vision.py`.

### Codex review of ec9d8ee
- Rechecked 67 tests, test_modes and checks.py. Phase 3 live acceptance remains open. GitHub main was 3cdace1 and the local history branches from eacc6e0. Reconcile both histories without force-pushing.
- Keep Vision disabled. Remove the Gemini Flash mapping and test expectation, bind approval to a revalidated window, prefer exact process matches, block sensitive targets and fail closed if isolated capture fails. No real screen content was sent in this review.


### Codex safety and synchronization pass
- Removed the retired vision mapping. Groq and explicit local Ollama are the only configured vision routes. Fail closed on failed isolated capture, missing process identity, ambiguous windows or changed approval details. Keep vision off pending Phase 3 and separate consent.

### Antigravity — Git reconciliation (`da84de0`) & Phase 3 live acceptance pass
- Reconciled local Antigravity history (`ec9d8ee`, backed up at `backup/antigravity-ec9d8ee-pre-reconcile`) with GitHub `cd2bd0c` via reviewed merge `da84de0`; pushed and verified `HEAD == origin/main`.
- Verified separate `groq.dpapi` and `groq_vision.dpapi` credentials (distinct, valid, zero secrets printed), offline `vision_target() == None`, `.runtime/vision.enabled == False`, Ollama stopped, and pinned UFO/Jarvis revisions clean.
- Ran live Phase 3 acceptance on `Medium` integrity desktop: Cases 1, 2, 3 (caught and fixed Win32 `SW_RESTORE` on minimized-from-maximized Notepad in `tool_bridge.py` + `test_restore_from_minimized_maximized`), 5, 6, 7, 8, 9 (positive YouTube search/click/pause/resume/list/scroll with zero screenshots/vision + negative control leaving Spotify untouched), 10, 11, 12 (OpenRouter 1 & 6, Offline 1), Windows Store Spotify fallback, both notch themes, and live `pycaw` speaker output meter (`OutputLevel`).
- User explicitly waived exact Notepad Case 4 on 2026-12-27 to preserve unsaved Notepad work and close the Phase 3 gate (`697f27a`).

### Antigravity — Phase 4.1 structured-first screen understanding (V2–V8) & M1 COMPLETE
- Extended `windows_agent.py` with isolated UFO UIA read-only `inspect` verb (reusing pinned MIT Microsoft UFO `inspector.py` rev `eae3c0a8...`, skipping password/secret controls). Verified live on disposable Qt IDE fixture (`0.50s`, zero screenshots/cloud calls, exact `ApplicationContextException` + `8080` + buttons, password not leaked).
- Added `screen_context.py`: native local Windows WinRT OCR (`Windows.Media.Ocr.OcrEngine` piped via stdin, zero temp files), `observe_window` (UFO UIA → optional approved local OCR → unresolved), and metadata-only `ObservationCache` (TTL 120s, max 4 windows, stale invalidation).
- Added `display_manager.py`: separate `.runtime/vision-display.enabled` opt-in gate, `list_monitors` (DPI/scale/orientation/negative coordinates), `topology_fingerprint`, overlapping private-window blocking, and masked in-memory multi-monitor capture.
- Updated `vision.py` (`CaptureScope`, multi-window disambiguation `choose`, `inspect_structured_first`, `run_display`, bounds/PID/topology revalidation), `command_router.py`, `brain.py`, `task_context.py`, `desktop.py`, and added `test_screen_context.py` (81/81 unit tests, `test_modes.py`, `checks.py` passing).
- **Live `M1` Groq Qwen 3.8 27B Vision verified** (user-approved, synthetic in-memory JPEGs only, separate `groq_vision.dpapi` exclusively, zero real screen content): IDE error cold `0.94s` (`1120/77` tok), warm `0.66s` (`1120/57` tok), 13px small text `0.78s` (`1375/36` tok), abstention `0.94s` (`1120/51` tok — `"No database password is visible"`). **Real rate limit observed:** `7000` ITPM on Groq `on_demand` tier (HTTP 429 recovered after cooldown), validating structured-first + local OCR priority.
- **Status for Codex handoff:** Phases 1, 3 (Case 4 user-waived), and **4.1 (`V1–V8`, `M1`) are COMPLETE** and synced to `origin/main` (`a418ebc` + this handoff commit). Both `.runtime/vision.enabled` and `.runtime/vision-display.enabled` remain OFF by default; Ollama stopped; physical multi-monitor hardware untested (mock-verified). **Next:** Phase 4.2 (`I1–I6` UIA-first desktop control) & Phase 4.3 (`B1–B6` Chrome browser control + mandatory Spring Boot YouTube zero-vision test).

### Antigravity — Phase 4.2 (`I1–I6`) & Phase 4.3 (`B1–B6` + Zero-Vision YouTube) COMPLETE
- **Phase 4.2 (`f6265db`):** Added UFO UIA `invoke`/`select`/`set_value` verb in `windows_agent.py` (password/sensitive blocking, ambiguity check, `ValuePattern` readback) and `desktop_control.py` (`DesktopAction` schema, allowlisted shortcuts, DPI/negative-coordinate virtual-desktop `SendInput`, `WindowFromPoint` & foreground revalidation, `AttachThreadInput` focus fallback, `release_held_inputs()`). Live verified on disposable Qt `ScratchEditorFixture` (focus, UIA `set_value` readback `UIA_NOTE_42`, UIA `invoke` click, right-click context menu `ctx_verified`, drag-and-drop `dropped`, minimized/focus-loss abort) + `test_desktop_control.py`.
- **Phase 4.3:** Added `browser_control.py` wrapping pinned MIT Jarvis Chrome bridge (`f23879c...`, unmodified) with `TabBinding` origin/redirect guards, sensitive/CAPTCHA handoff, bounded waits, `fill_form(submit=False)` vs. approved `submit_form`, untrusted-data tagging, and zero-vision YouTube search + play first video wired into `command_router.py`. Live verified on local 3-page + form `127.0.0.1` fixture (`FACT-SPRING-8080`, `{'project': 'GWEN', 'note': 'Phase43'}`) AND mandatory `"open Chrome, search for Spring Boot tutorials and play the first video"` (`source=chrome_dom`, `paused=False`, **`screenshots_taken=0`, `vision_calls=0`**, temp tabs closed `12 -> 12`) + `test_browser_control.py`.
- **Current status for Codex:** Phases **1, 3 (Case 4 waived), 4.1 (`V1–V8`, `M1`), 4.2 (`I1–I6`), and 4.3 (`B1–B6`)** are COMPLETE and synced to GitHub `main`. Both `.runtime/vision.enabled` and `.runtime/vision-display.enabled` stay OFF; Ollama stopped. **Next:** Phase 4.4 (`A1–A6` Observe/Assist/Agent modes, budgets, pause/resume) → Phase 4.5 (`D1–D7` Java/Spring Boot dev & GitHub workflows) → Phase 4.6 (`S1–S7` hardening & 3-run end-to-end reliability).

### Antigravity — Phase 4.4 (`A1–A6` Autonomous Agent Execution) COMPLETE
- Created `autonomous_agent.py` (`AgentMode`: `OBSERVE`/`ASSIST`/`AGENT`, persisted in `.runtime/agent-mode`; `TypedStep`/`AgentPlan`/`validate_plan` preserving 8-step & 2-revision caps; `compile_goal` for docs-to-note workflows; `AgentRunner` with `completed_ids` dedup & UFO-inspired `RunStatus`; `RunBudget`/`BudgetUsage`/`RunProgress`; cooperative pause/resume with `_revalidate_resume_scope`; emergency stop calling `release_held_inputs()`; prompt-injection-resistant `safe_summarize`; itemized `AgentReport`).
- Wired `agent_mode` and `autonomous` routes into `command_router.py`, `Execution mode` submenu & `Pause/Resume task` into `desktop.py` `More` menu, and `agent_pause`/`toggle_pause`/`stop_desktop_task` into `gwen.py`.
- Added `test_autonomous_agent.py` (13 tests). Live verified on Windows 11 (`Medium` integrity): local Spring Boot docs fixture + Qt `ScratchDocNotesFixture` (`PARTIAL` on missing `"Export All"`, injection stripped), origin drift (`FAIL`), pause+drift+deny (`STOPPED`), delayed window (no duplicate `open`), and live `https://docs.spring.io/spring-boot/index.html` DOM-to-summary-to-verified `738`-char note (`screenshots=0`, `vision_calls=0`, tabs restored `12 -> 12`).
- **Next:** Phase 4.5 (`D1–D7` Java/Spring Boot dev & GitHub workflows) → Phase 4.6 (`S1–S7` hardening & 3-run end-to-end reliability).

### Antigravity — Phase 4.5 (`D1–D7` Developer Assistance & GitHub) COMPLETE
- Created `dev_assistant.py` (project/build/IDE detection with bundled IntelliJ `mvn.cmd`, secret-redacting Java/Spring diagnostics, allowlisted `shell=False` Maven/Gradle profiles with async stdout pipe draining, unique-match unified diff preview/apply/SHA-guarded rollback, and PID-scoped `ManagedService` + zero-vision Chrome localhost check) and `github_workflow.py` (`git.exe` inspect/diff/secret-scan/commit/fast-forward-only push with `ls-remote` SHA verification). Caught and fixed a real stdout pipe-buffer deadlock during live Maven RED testing (`120.5s` timeout → `6.2s` exit code `1`).
- Wired `dev` routes (`open my coding project in vs code/intellij`, `inspect my coding project`, `run maven/gradle tests`, `git status/branch/diff/log`) into `command_router.py` without altering Phase 1–4.4 routes.
- Added `test_dev_github.py` (7 tests) and passed live `D7` in `36s` on disposable Spring Boot `3.5.16` Maven repo + bare Git remote (RED → root cause → patch/rollback/reapply preserving unrelated `NOTES.md` → targeted & full GREEN → live Chrome DOM `GWEN-SPRING-OK` with `cap=0`/`vis=0`, tabs `12->12`, PID `4496` stopped → secret block, push denial, approved push `b73d6a4e30`, diverged conflict refusal). Note: `gh` CLI is not installed on this PC.
- **Next:** Phase 4.6 (`S1–S7` safety/reliability hardening & 3 consecutive successful runs per supported end-to-end scenario).

### Antigravity — Phase 4.6 (`S1–S6` COMPLETE; `S7` 18/18 live runs passing, awaiting user acceptance)
- Created `safety_guard.py` (one-click `revoke_all_capture()`, persistent `vision_activity_badge()`, global `Ctrl+Alt+F12` hotkey, `WM_POWERBROADCAST`/`WM_WTSSESSION_CHANGE` auto-expiry, `SensitiveLogFilter`, and monotonic `RunTracker`).
- Hardened `vision.py` (notifications & secret-bearing editors), `autonomous_agent.py` (in-flight stop reported under `report.unverified`), `gwen.py` (hotkey/WTS `nativeEvent`, late-reply discard, `_reset_after_cancel`, tray revoke), and `desktop.py` (menu revoke + persistent vision badge).
- Added `test_safety_reliability.py` (5 tests covering `S1–S5` + 8 fault modes). Completed **18/18 consecutive live runs (3/3 per supported scenario)** with `cap=0`, `vis=0`, tabs restored `12 -> 12`, and `0` unauthorized actions.
- **Known remaining limits (documented honestly):** `M2–M4` 30-scene vision benchmark deferred, physical multi-monitor hardware unavailable (mock-verified), `gh` CLI not installed (`git.exe` used directly), exact Notepad Case 4 user-waived. **Awaiting explicit user acceptance to declare Phase 4 complete (no release/tag/ZIP).**

### Antigravity — Phase 4 `M2–M4` 30-Scene Vision Benchmark COMPLETE
- Added resumable `benchmark_vision.py` (30 synthetic scenes × 6 categories at 100/125/150% scale, strict credential separation, sensitive pre-send blocking, incremental `.runtime/vision_benchmark_m2_m4.json` checkpointing).
- Ran **30×3 (`90` runs each)** locally for UFO UIA (`100%/100%/100%`, `1.875s` med, `0` tok) & WinRT OCR (`92%/100%/100%`, `0.703s` med, `0` tok), plus **30×1 (`30` runs each, user-approved due to Groq's `100 RPD / 8000 TPM` quota)** for Groq Qwen 3.8 27B Instruct (`68%/80%/100%`, `0.687s` med, `730.7` tok, `$0.000154`) & Thinking `high/parsed` (`76%/80%/100%`, `1.016s` med, `880.4` tok, `$0.000232`), plus 10 `M2` two-stage GPT-OSS 120B runs (`60%`, `1.93s` med, `1201.7` tok, `$0.00032`). All `0%` invalid JSON, `0` unapproved sends.
- Codified `reasoning_mode="instruct"|"thinking"` in `vision.ask_vision` (default `"instruct"`, `"thinking"` for escalation) + unit test in `test_vision.py`.
- **Remaining limits:** Groq vision `100 RPD / 8000 TPM` cap (cloud repeats 2–3 user-waived, resumable with `--resume`), single-display hardware (multi-monitor mock-verified), `gh` CLI absent, exact Notepad Case 4 user-waived. **Awaiting explicit user acceptance to close Phase 4 (no release/tag/ZIP).**

### Antigravity — Owner Directive: Direct Execution by Default (No Everyday Confirmation Alerts)
- **Explicit instruction from the project owner (for ChatGPT Codex):** The owner explicitly persisted/insisted on removing confirmation alerts (`ReviewDialog` popups) for everyday tasks such as *"close spotify"*, *"open notepad and chrome"*, window management, volume/mixer, timers, themes, routines, compound plans, and IDE/project commands so GWEN acts immediately instead of nagging for approval. **Do NOT re-add confirmation prompts to everyday actions unless the owner asks.**
- Implemented via `safety_guard.requires_confirmation(steps)` + `CONFIRM_EVERYDAY_FILE` (`.runtime/confirm-everyday`, OFF by default), wired into `Notch.approve_plan()` in `gwen.py`, plus an opt-in **"Confirm everyday actions"** checkable item in the chat `More (…)` menu (`desktop.py`).
- Safety confirmations remain active ONLY for high-stakes privacy/external-write/consequential actions: screen vision/OCR capture & destination disclosure, form submissions, `git push`, build/dependency config edits, forgetting memories, disconnecting Spotify, and consequential/out-of-scope/paused-drift autonomous steps.
- Updated `test_agent_tasks.test_ui_review` and added `test_safety_reliability.test_direct_execution_default_and_high_stakes_gates`. Phases 5 & 6 deferred until tomorrow per owner request.

### Codex - Phase 4.7 local integration (2026-12-28)
- Added explicit review gates, isolated cancellation, dispatch-level Observe checks, named UIA buttons, active-tab summaries and scoped project diagnosis/repair. See HANDOFF for test evidence, Git restriction and pending live acceptance. Include test_workflows in the suite.


### Codex - Phase 4.8 goal execution
- goal_engine.py compiles scoped goals into AgentRunner steps. Run test_goals and test_workflows with the existing suite. Preserve the local Phase 4.7 work and the separate notch changes. Read HANDOFF for pending checks.

### Antigravity - Phase 4.7 & 4.8 review, full test pass & GitHub sync (2026-12-28)
- Reviewed all Phase 4.7 & 4.8 changes (`approval.py`, `workflows.py`, `goal_engine.py`, `test_workflows.py`, `test_goals.py`, and modified adapters/tests/docs) and ran the full suite from a normal Windows terminal: `147/147` unit tests (including `test_workflows`, `test_goals`, `test_notch`, and `test_dev_github` D6), `test_modes.py`, and `checks.py` all passed.
- Preserved `notch_visuals.py` and `pearl_notch.py` untouched in a separate commit on `main`, committed Phase 4.7 & 4.8 in a second commit, and pushed/verified `HEAD == origin/main` (Phase 5 not started).

### Codex - Phase 1 through 6 roadmap audit
- Reconciled the checklist with 80d9021 and prior live evidence. Phase 4 acceptance remains open. No feature changes.

### Antigravity - Phase 4.8.5 Unified Memory Foundation & Context Engineering (2026-12-28)
- Built modular `memory/` package (`schemas.py`, `privacy.py`, `storage.py`, `conversation.py`, `working.py`, `episodic.py`, `semantic.py`, `project.py`, `context_builder.py`, `context_engineer.py`, `resolver.py`, `manager.py`), documented in [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md).
- Integrated `MemoryManager` and `ContextEngineer` across `brain.py` (fixing the `agent.used_tool` early-return history drop), `jarvis_tools/cloud.py`, `gwen.py`, `desktop.py`, `command_router.py`, `task_context.py`, `integrations.py` (secret refusal), `planner.py`, `planner_worker.py`, `agent_tasks.py`, `recovery.py`, `workflows.py`, and `goal_engine.py`.
- Added `test_memory.py`, `test_memory_integration.py`, `test_context_engineering.py`, `benchmark_memory.py` (120 scenarios: Baseline `6.67%` → Unified `100.0%`, `0` leakage/fabrications), and `benchmark_context_engineering.py` (live same-model A/B on Groq GPT-OSS 120B: `18.8%` → `93.8%` initial run + `ab_11` `OBSERVE` constraint truncation fixed and live-verified `PASS`). Full suite: `165/165` unit & integration tests + `test_modes.py` + `checks.py` + live disposable Maven E2E passed. Preserved Codex's pending audit docs; Phase 4.9 not started.

### Codex - Phase 4.9.1 integration
- capabilities.py binds model-selected tool IDs to local user clauses. run_scope.py shares per-turn limits. Preserve simulated desktop effects for this acceptance pass per owner. See HANDOFF for D6 and Git restrictions.

### Codex - Phase 4.9.1 start
- See PHASE_4_9.md and test_reasoning_agent.py for F1 through F3. Preserve the lookup-only video guard and per-step verification. Live desktop acceptance is open.

## 6. Shared execution roadmap for Antigravity and Codex

### Working agreement for every phase
- Work in the local Projects checkout only. At start and handoff inspect status, actual GitHub main via git ls-remote, HEAD and their common ancestor. A stale origin/main cannot establish sync. Coordinate one writer at a time. Preserve uncommitted work and reconcile divergence with a reviewed merge. Never force-push or hard-reset.
- Keep GitHub and local development synchronized during each session. Run the verification commands above, stage reviewed paths only, commit and push main, fetch it back and compare both commit IDs and trees. If .git is protected, report the exact discrepancy, preserve the work and reconcile before starting a different feature. Never publish private runtime assets or credentials. No releases without explicit instruction.
- Update HANDOFF with build, test outcomes, blockers, cleanup and next action. Keep ROADMAP checkboxes evidence-based. Update ARCHITECTURE for boundaries and README for user-visible changes. Label simulations, prior builds and live observations separately.
- Retain Groq GPT-OSS 120B, OpenRouter DeepSeek V4.1 Flash, direct DeepSeek and offline Qwen. Never restore Gemini Flash, even for vision. Do not change the selected provider or paid service without consent. Prefer exact local commands and bounded prompts.

### Phase 1 — Maintain the delivered foundation
1. Validate local launcher, shortcuts, three Python environments, model files and DPAPI access under the Windows user. Preserve offline startup, wake word, female speech, typed chat, tray and both notch themes.
2. Keep app aliases in app_registry and routing in command_router. Preserve the skyline, bubble layout contract, history, cancellation and keyboard accessibility. Run smoke, audio, UI and provider checks after every refactor.
3. Verify pinned Jarvis and UFO integrity. Adapt upstream APIs behind GWEN validation. Recover from absent services without losing local chat.

### Phase 2 — Integrations and developer workflows
1. Maintain Spotify authentication, verified playback, per-app mixer, Chrome extension, tab IDs and supported Windows tools. Test disconnected accounts and missing permissions.
2. GitHub development sync is mandatory now. For the assistant's GitHub features, start with read-only repository status, branches, issues and diffs. Then add reviewed changes, tests, commit previews and explicit remote write approval. Scope access to selected repos.
3. Local development assistance starts with selected project folders, IntelliJ and VS Code launch, project detection and verified build/test results. Restrict execution to approved tools and paths. Review edits with diffs, protect secrets, and offer rollback. Never execute arbitrary model output.
4. Extend files, hardware diagnostics, service controls, VLC, Google services and MCP individually as requested. Use least privilege, review side effects, test cancellation and disconnect. Do not block existing Phase 3 work on optional accounts.

### Phase 3 — Current gate, reliable autonomous workflows
1. Maintain the eight-action limit, local validation, exact action review, progress, timeout, cancellation and session target expiry. Verify outcomes before updating context. Recovery may only repair prerequisites or select independent unexecuted actions. Require a fresh review and cap revisions at two.
2. Execute every numbered HANDOFF case on the current interactive build. Cover five-step playback, mixer and timer count, pronouns, same-window control, denied and approved missing-window recovery, missing mixer reorder, unavailable playlist and independent continuation, encrypted recall after restart, exact Explorer path and ambiguity, YouTube targeting and negative control, cancel and mid-plan stop, New chat reset and alternate providers.
3. Check the Store Spotify fallback separately. Recheck live speech meter and theme switching. Use temporary facts, preserve unsaved work, restore provider and playback settings, cancel only test timers. Record provider, inputs, approvals, independent readbacks and failures without titles or personal facts.
4. Fix failures, add regression cases, rerun affected workflows and the complete suite. No Phase 4 activation or computer control development until the full pass is recorded. Blocked is not passed.

### Phase 4 — Vision and computer use, gated

**Shared priority for Antigravity and Codex** — Use structured controls first. Try the relevant GWEN adapter, Jarvis browser controls, application API or UFO/UI Automation and Win32. Read back the result. If the target and outcome are clear, finish with zero screenshots and zero vision calls. If a control is missing, identify the unresolved step before requesting vision. Never use vision to bypass a denial or retry an action whose outcome is uncertain. Require opt-in and explicit approval of the target, question and exact destination before capture, even locally. A provider change needs fresh approval.


**Antigravity and Codex** — Use the [recommended stack and reuse plan](PHASE_4_CHECKLIST.md#phase-4-recommended-ai-stack). Extend GWEN's existing Microsoft UFO, Jarvis and Win32 adapters before adding new automation dependencies. Keep approval, cancellation and verification in GWEN. Document the upstream revision, license and test evidence for each borrowed capability.
1. Evaluate Jarvis local vision transport and UFO accessibility against native controls. Prefer structured APIs. Never widen capture silently. Full-display and multi-monitor modes require separate explicit consent and safety verification. Compare available local and cloud models on synthetic examples for accuracy, privacy, latency and cost. No silent provider changes.
2. Begin read-only on a harmless test window. Require opt-in and per-request disclosure of window, question and destination. Revalidate identity, sensitivity and cancellation before capture and transmission. Keep frames in memory, fail closed on ambiguity or blank output. Test overlap, window replacement, private windows, cancellation, permission loss and offline operation.
3. After read-only acceptance, add bounded actions on explicitly selected windows. Prefer UI Automation selectors and Jarvis tab controls. Validate focus, bounds, display scaling and target identity. Preview consequential actions, require confirmation and stop on unexpected changes. Never act on instructions embedded in viewed content.
4. Observe, plan, review, execute one action, read back, then continue or stop. Limit retries, time and cost. Verify with non-destructive workflows and negative tests before expanding privileges.

### Phase 5 — Voice quality
1. Measure wake misses, false triggers, recognition errors, routing accuracy, latency and interruption separately. Use consented examples, including Indian English, and evaluate Telugu-English separately.
2. Compare local female voices, improve prosody and first-audio latency. Add barge-in, echo handling, audio ducking with restoration, optional follow-up listening and clear mic indicators. Verify mute, sleep, headset disconnect and offline fallback.

### Phase 6 — Personal intelligence
1. Add inspectable, editable and deletable encrypted preferences and project context. Keep session history separate. Never learn credentials, test facts or sensitive information implicitly.
2. Add explicit project resumption with last verified state, pending tasks and scoped retrieval. Resolve ambiguous projects by asking. Verify recall, correction, expiry, deletion and restart.
3. Add user-approved routines, scheduling, reminders and optional proactive suggestions. Support quiet hours, pause, revocation, deduplication and missed-run handling. Reconfirm sensitive effects and verify every outcome. Preserve manual controls throughout.

### Codex - Phase 4.9.2 semantic intent
- Keep semantic_intent.py side-effect free. Run test_semantic_intent with the suite. See HANDOFF for simulated evidence and sync status.

### Codex - Phase 4.9.3 dependency graph
- goal_graph.py links supported goals before AgentRunner executes them serially. Preserve the distinction between inactive branches and completed actions. Include test_goal_graph in the suite.

### Codex - Phase 4.9.4 structured readback
- Keep observation.observe probes read-only. Verify tab and window bindings after operations and keep acknowledgements separate from verified outcomes. Include test_observation in the suite.

## Phase 4.10 handoff

Read PHASE_4_10.md before evaluating autonomy. Use test_hardening for fault injection. Keep benchmark effects simulated and score first-pass predictions separately from tuned replays.

## Phase 4.11 independent live evaluation & hardening (Antigravity)

- Synchronized Codex's Phase 4.10 changes to `main` (`fd77b95`) after fixing two regressions (`propose_replan` dead-code filter and `intent_guard` list `active_audio_apps` / multi-clause implicit audio).
- Built production-pipeline live harness (`benchmark_411.py`) with 100% simulated desktop effects (`SimOS`), froze `benchmark_411_dataset.json` (`155` tasks, `SHA-256: aa80e7ae...`) and `benchmark_411_holdout.json` (`55` unseen tasks, `SHA-256: 538dda85...`), and ran live OpenRouter (`deepseek/deepseek-v4.1-flash`) + Groq (`openai/gpt-oss-120b`, capped by Groq's 100 RPD limit) + 20-task controlled Memory ablation (`+20.0%` lift: `60% → 80%`).
- Fixed 8 genuine defects discovered in Pass 1 (`V08` `project_flow` `None` crash, `S07` conflicting app+system unauthorized action, `review_effects()` missing snapshot context & strict dict equality, `intent_guard` typos/negations/corrections/`un-minimize`/`unmute+set`/`builds`, `discord` in `MANAGED_PROCESSES`, `workflows.project_goal` cross-domain trap, `has_hard_block` `"execute ... tests"`, Chrome `MISSING_PREREQUISITE` & `window_action` `control_plan` recovery, and `llm_resilience` fail-fast on `x-should-retry: false`).
- Results (OpenRouter `deepseek/deepseek-v4.1-flash`): Pass 1 `116/155 (74.84%)` → Post-Fix Replay `146/155 (94.19%, 0 unauthorized, 0 router misroutes)` → Fresh 55-Task Unseen Holdout `47/55 (85.45%, raw LLM 95.65%, 0 unauthorized, 0 duplicate writes, 0 private leaks)`. Complete suite: `318/318` unit tests (including `test_phase411_fixes.py`) + `test_modes.py` + `checks.py` PASS. See `PHASE_4_11.md`, `BENCHMARK_4_11.md`, `FAILURE_ANALYSIS_4_11.md`, and `HANDOFF.md`. Phase 5 not started.

## Phase 4.12

Preserve per-turn effect reservations across direct and planned paths. Treat the 250 local cases as regression data. See [PHASE_4_12.md](PHASE_4_12.md) for offline checks and outstanding acceptance.

## Phase 4.13

Preserve THIRD_PARTY_AGENT_NOTICES.md for agent_protocol.py adaptations. Treat benchmark_413.py as a supplied-plan execution check only. See [PHASE_4_13.md](PHASE_4_13.md).


## Codex - Phase 4.14 informal language

Run test_informal_language and benchmark_414.py alongside existing checks. Keep the 500 generated cases separate from independent provider evaluation. Preserve original text, scope checks, title handling and the verified previous-turn requirement.

## Phase 4.12–4.20 sync & live native-tools audit (Antigravity, 2026-12-29)

- Audited, regression-fixed, live-probed (Groq `openai/gpt-oss-120b` & OpenRouter `deepseek/deepseek-v4.1-flash`, 100% simulated desktop effects), and pushed Codex's Phases 4.12–4.20 changes to `main`.
- Fixed directional-audio `review_effects()` extra-key regression (`general_reasoner.py`, restoring `379/379` unit tests + `test_modes.py` + `checks.py`) and added the no-redundant-`get` guard to `agent_protocol.NATIVE_PROMPT` (eliminating `H09`/`H10` vetoes live).
- **Fixed unconditional `interactive=True` overhead:** Gated `interactive=True` on `NativeDraft` plans in `general_reasoner.propose_plan()` strictly to probe, conditional, or multi-step plans (`380/380` tests + `test_modes.py` + `checks.py` + `benchmark_413.py` `239/250` PASS). Live Groq verification cut `H01` from `5` calls / `15.1s` to `2` calls / `3.7s` and `H07` from `3` calls / `7.6s` to `2` calls / `4.4s` (`-50%` calls, `-64%` latency). See `HANDOFF.md`.
- **Added Guarded Isolated CDP Web-Agent (`web_agent.py`, `test_web_agent.py`):** Zero-new-dependency `browser-use`-style indexed-DOM agent running in a disposable Chrome/Edge `--user-data-dir` profile (`0` screenshots, mandatory `RequiredReview` pre-run & pre-submit gates, CAPTCHA/login/password/secret blocks, `OBSERVE` read-only enforcement, `local_only=True` memory taint). Wired into `command_router.py` (`web agent: ...` / `browse <url> and ...`) and `adapter_registry.py` (`web_agent_browse`) without touching Jarvis Chrome shortcuts. Full suite: **`388/388` PASS** + `test_modes.py` + `checks.py`, plus live isolated Chrome CDP + Groq E2E pass (`3.59s`, `2` calls, `1,388` tokens, `0` screenshots).
- **Antigravity 3-Pane UX Redesign & Live Per-Model Quota Tracker (`desktop.py`, `chat_widgets.py`, `model_usage.py`, `test_model_usage.py`):** Rebuilt `Chat` with collapsible Left Sidebar (Projects, Conversations, Skills/Routines/Memories/Web Agent, Settings), Center Miles & Gwen skyline + 2-row Antigravity Composer Dock (`+`, Model selector, live quota pill, `Observe/Assist/Agent` switcher, Mic, Send), and collapsible Right Overview & Model Usage Drawer (`ModelUsageCard` live remaining quotas for Groq, Groq Vision, OpenRouter free `/credits`, DeepSeek Direct, and Offline Qwen; passively updated via `llm_resilience.py` & `vision.py`). Full suite: **`390/390` PASS** + `test_modes.py` + `checks.py`.
