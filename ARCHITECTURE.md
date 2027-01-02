# GWEN architecture

GWEN is a Windows 11 assistant. It owns the interface, voice, personal context, approvals and action verification. It uses selected Jarvis tools and Microsoft's UFO Windows inspector behind local adapters. Start with [HANDOFF.md](HANDOFF.md) for the next task and [ROADMAP.md](ROADMAP.md) for scope.

## Request flow

```mermaid
flowchart TD
    A[Chat or notch text] --> C[GWEN command handler]
    B[Wake phrase and transcription] --> C
    C --> D[Resolve local follow-ups]
    D --> E{Request type}
    E -->|Compound task| F[Compile or propose steps]
    E -->|Known command| G[Direct adapter]
    E -->|Conversation| H[Selected chat model]
    H -->|Proposed tool batch| F
    H -->|Text| L[Reply to origin]
    F --> I[Validate and review]
    I -->|Approved| J[Execute and verify]
    G -->|Apply tool policy| J
    J -->|Result| L
    J -->|Plan failure| K[Bounded recovery]
    K -->|Revised plan| I
    K -->|Stop| L
```

This diagram summarizes the common paths. Single commands have their own checks and do not all use the batch executor. Some direct actions can only report that a request was sent.

## Where to change behavior

| Responsibility | Entry points and constraints |
|---|---|
| Desktop shell | [Start-GWEN.cmd](Start-GWEN.cmd) runs the virtual environment's pythonw. [gwen.py](gwen.py) owns the Qt event loop, tray, notch controller, reviews and signal wiring. [notch_visuals.py](notch_visuals.py) and [pearl_notch.py](pearl_notch.py) own notch painting and icons. [desktop.py](desktop.py) owns chat, model selection, calculator and account dialogs, delegating custom Spider-Verse widgets to [chat_widgets.py](chat_widgets.py). Closing chat hides it. Quit from the tray to end the process. |
| Speech | Local Vosk wake and interrupt detection. Gemini Live streams activated speech, generates native audio, and transcribes dictation. Only input transcripts enter the guarded command router on a tool handoff. |
| Routing & app registry | [app_registry.py](app_registry.py) is the single source of truth for launch targets, aliases, managed processes, display names and media apps. [command_router.py](command_router.py) centralizes strict dispatch precedence and async execution; [gwen.py](gwen.py) `Notch.run_command` delegates to it. Calculator has a special path. After context resolution, compound plans precede integrations, Windows tools, media, desktop inspection, shortcuts and chat. Background threads return through Qt signals. The originating surface controls where progress and replies appear. |
| Models | [ai_settings.py](ai_settings.py) maps each provider to its model ID, base URL and request options. [brain.py](brain.py) handles conversation and bounded offline suggestions. [jarvis_tools/cloud.py](jarvis_tools/cloud.py) handles streaming, model tool calls and batch handoff. |
| Planning | [agent_tasks.py](agent_tasks.py) compiles recognized chains, validates proposed steps and runs reviewed batches. [planner.py](planner.py) manages a reusable subprocess. [planner_worker.py](planner_worker.py) generates JSON for the selected provider. Exact chains can skip inference. |
| Windows | [windows_agent.py](windows_agent.py) inspects recognized windows with UFO and Win32 in an isolated worker. [tools_gwen.py](tools_gwen.py) handles aliases, installed shortcuts and searches. [tool_bridge.py](tool_bridge.py) filters the upstream registry, validates arguments and handles tool-specific approvals. |
| Media and browser | [jarvis_tools/media.py](jarvis_tools/media.py) controls Windows sessions. [jarvis_tools/appvolume.py](jarvis_tools/appvolume.py) reads the app mixer. [integrations.py](integrations.py) handles Spotify OAuth, playback, Chrome, facts and routines. Check both direct routing and agent_tasks.perform when fixing a shared capability. |
| Context and failure handling | [task_context.py](task_context.py) tracks verified targets and resolves saved project folders. [recovery.py](recovery.py) proposes revised plans from local observations and the unexecuted tail. [test_phase3.py](test_phase3.py) covers these boundaries. |
| Opt-in vision (Phase 4) | [vision.py](vision.py) provides `inspect_structured_first` (routing through [screen_context.py](screen_context.py) first), `CaptureScope` revalidation (handle, PID, process, title, bounds, topology), multi-window disambiguation, isolated `PrintWindow` capture in memory, private/sensitive blocking, and explicit `ReviewDialog` approval. Uses [ai_settings.py](ai_settings.py) `VISION_KEY` (`groq_vision.dpapi`, Groq Qwen 3.8 27B) with no silent cloud fallback. [display_manager.py](display_manager.py) provides separate opt-in (`.runtime/vision-display.enabled`) single/multi-monitor topology, DPI scaling, negative coordinates, and overlapping private-window blocking. |
| Structured screen context (Phase 4.1) | [screen_context.py](screen_context.py) runs read-only Microsoft UFO UIA inspection (`windows_agent.inspect_window`, MIT rev `eae3c0a8d168c47cb10df0652e293e092eda1078`, skipping password controls) before optional approved local Windows WinRT OCR (`Windows.Media.Ocr.OcrEngine`, stdin pipe, zero temp files). `ObservationCache` keeps metadata-only summaries (max 4 windows, 120s TTL) and invalidates on title/bounds/foreground/topology changes. |
| Typed desktop control (Phase 4.2) | [desktop_control.py](desktop_control.py) enforces typed `DesktopAction` schemas, allowlisted shortcuts, bounds/focus/topology revalidation, DPI/negative-coordinate virtual-desktop `SendInput`, pointer-interference abort, and guaranteed modifier/button release. Prefers UFO UIA `invoke`/`select`/`set_value` (`windows_agent.invoke_control`) before coordinates. |
| Intelligent browser control (Phase 4.3) | [browser_control.py](browser_control.py) wraps pinned MIT Jarvis Chrome bridge (rev `f23879c35472bfdbb8fc49ecb7333ee0539d8980`, unmodified) with `TabBinding` origin/redirect checks, bounded waits, sensitive/CAPTCHA page handoff, separate form fill vs. approved submit, untrusted-data tagging, and zero-vision structured YouTube search + playback. |
| Autonomous execution (Phase 4.4) | [autonomous_agent.py](autonomous_agent.py) adds persisted `OBSERVE` / `ASSIST` / `AGENT` modes, typed `TypedStep` / `AgentPlan` schemas (8-step, 2-revision caps), `AgentRunner` verified single-action loop with `completed_ids` deduplication, per-run time/step/image/token/cost budgets, cooperative pause/resume with scope revalidation, emergency stop (`release_held_inputs()`), prompt-injection-resistant `safe_summarize`, and itemized `AgentReport` output. |
| Developer & GitHub workflows (Phase 4.5) | [dev_assistant.py](dev_assistant.py) handles Maven/Gradle/Spring Boot project detection, IntelliJ/VS Code launch, secret-redacting Java/Spring diagnostics, allowlisted `shell=False` build profiles (with async stdout pipe draining), unique-match diff preview/apply/rollback, and PID-scoped `ManagedService` startup with zero-vision Chrome localhost verification. [github_workflow.py](github_workflow.py) wraps `git.exe` with URL credential sanitization, secret scanning, approved commits, fast-forward-only pushes, and `ls-remote` SHA verification (no force-push). |
| Safety & reliability guard (Phase 4.6) | [safety_guard.py](safety_guard.py) provides one-click capture revoke (`vision` + `display_manager` + `ObservationCache` + `stop_event` + `release_held_inputs()`), persistent `vision_activity_badge()`, global emergency hotkey (`Ctrl+Alt+F12`), `WM_POWERBROADCAST`/`WM_WTSSESSION_CHANGE` auto-expiry on sleep/lock/disconnect/logoff, `SensitiveLogFilter` scrubbing image blobs/keys from `gwen.log`, and monotonic `RunTracker` discarding late replies after cancellation. |

## Execution contract

1. Normalize and resolve recent targets locally. The app and media targets expire after ten minutes. New chat and model changes clear them. Explicit saved facts persist separately.
2. Compile exact steps locally. For unfamiliar phrasing the selected model may propose commands. Validate the complete plan before dispatch. A registered tool is not automatically callable by a model. Direct keyboard input and shortcuts have narrower permissions.
3. Present up to eight initial steps for review. Cancel is the default and the dialog expires after 60 seconds. Individual actions can require additional confirmation. Stop is cooperative. The two-minute budget is checked between steps. An in-flight call may finish and completed effects remain.
4. Use evidence appropriate to each operation. Examples include a recognized app window, matching Spotify URI and active playback, mixer readback, a live timer or a matching Chrome tab and media state. An open app alone cannot verify a song or project run.
5. After failure, recheck state where safe. Possible revisions include trying the Windows Store Spotify shortcut, starting Chrome, or moving playback ahead of mixer adjustment. The planner can choose numbered eligible steps or a locally offered prerequisite. Validate indices and order, show skipped work, request approval and limit revisions to two. This is bounded recovery within supported actions.
6. Keep failures explicit. Never turn free-form model text into shell commands. Test refusal, cancellation and verification failures alongside success.

## Models and data boundaries

| Mode | Chat and planning |
|---|---|
| Offline | Qwen2.5 0.5B chat and 1.5B planning. External services still require connectivity. |
| Groq | GPT-OSS 120B for both paths. |
| OpenRouter | DeepSeek V4.1 Flash via the OpenRouter model ID. |
| Direct DeepSeek | Separate API key and rolling deepseek-flash alias. Live benchmark results apply to OpenRouter only. |

Online chat may send up to four previous chat exchanges. Model planning sends the request and instructions. Recovery sends limited step descriptions, counts and numbered choices. Local facts and tool results are not automatically injected into conversational prompts. No automatic provider failover. Legacy Ollama and generic HTTPS planning adapters are separate from the normal selector.

Windows DPAPI protects provider keys, Spotify tokens, facts and routines for the current account. The ignored `.runtime` directory also contains local models, preferences, the public Spotify client ID, logs, notes and screenshots. Some of these files are plaintext and may sync through OneDrive. Never publish this directory or copy keys into documentation.

Chrome uses the pinned Jarvis Control extension and a loopback WebSocket on port 47815. It has broad site permissions. YouTube actions check the hostname and address a tab ID. Spotify uses browser consent with a loopback callback on port 8888. Playback can occur on a different Spotify device from the local Windows mixer.

## Dependency boundaries

- [setup_jarvis.py](setup_jarvis.py) pins [Jarvis](https://github.com/Theycallmeinsane/jarvis/tree/f23879c35472bfdbb8fc49ecb7333ee0539d8980). The ignored checkout supplies the registry and extension. Keep GWEN changes in tracked adapters and preserve [the upstream license](jarvis_tools/LICENSE).
- [setup_ufo.py](setup_ufo.py) and [setup_planner.py](setup_planner.py) prepare the Windows inspector and planning host. The legacy desktop planner uses a narrower five-command schema. The cross-app worker has its own prompt and validation. GWEN does not enable unrestricted UFO desktop execution.
- For a new tool, define the permitted inputs, review policy, observable success condition and recovery behavior. Add direct and compound tests as applicable. Prefer application APIs, structured browser controls and UI Automation before visual fallback.

## Relocation and notch

The launcher resolves its own directory. Repoint pyvenv.cfg and activation paths for .venv, .runtime/phase1/host and .runtime/phase1/venv after moving. Check sys.base_prefix in each. Use the same Windows account for DPAPI and load the unpacked extension from the new checkout. Classic notch painting lives in [notch_visuals.py](notch_visuals.py) (pearl surface, animated crest, microphone halo and waveform) while [gwen.py](gwen.py) measures wrapped text and owns the controller.

## Pearl V2 rendering

pearl_notch.py paints the floating pill and lays out existing controls. The tray checkbox uses .runtime/notch-classic as an opt-out. During visible spoken replies the existing pycaw dependency reads a scalar peak from the default Windows output, which may include other apps. No audio samples are stored. When Windows denies metering, the animation uses a timed pulse. The original GlassPanel rendering remains available.

## Desktop artwork

Chat loads its local skyline once and uses a cropped source rectangle with a contrast gradient at paint time. ComicBubble still owns message styling. At zero expansion the Pearl shell uses the Antigravity panel painter with rounded bounds, the original wordmark and the miniature crest. Expanded Pearl rendering and the classic tray option remain separate.


## Codex checkpoint

Vision uses isolated PrintWindow only. Selection prioritizes exact registered processes and rejects ambiguous matches. Recheck target and destination around capture. Online Qwen vision reads only the separately configured groq_vision DPAPI credential. It never uses a chat session key or GROQ_API_KEY. Selecting vision leaves the chat provider unchanged. Offline mode permits only explicitly selected local Ollama.

## Phase 4.7 dispatch and verification

The router applies an Observe allowlist before local shortcuts and again at worker dispatch. Generic tool-capable chat is excluded in Observe. Qt delivery checks run IDs. Each command owns distinct stop and pause events. RequiredReview carries the mandatory gate independently of display text. Existing label matching remains a compatibility fallback. Window OCR requires vision opt-in and a separate review. Manual all-display PNG export is a separate local command with explicit review and display permission.

workflows.py resolves the saved project once, selects tools from ordered clauses and checks planner suggestions against each clause. Unknown project clauses can only propose inspection tools. The selected planner receives user text, never file contents or build output from this workflow. Repairs require explicit fix intent, a unique supported compiler diagnostic, diff approval and test readback. Failed verification triggers hash-guarded rollback.
Benchmark exact_text_pct is a legacy JSON key for normalized text containment.

## Phase 4.8 | Goal loop

The command router recognizes explicit goal requests and supported mixed workflows. goal_engine compiles the full request before effects. Explicit verbs and arguments stay under local control. For ambiguous supported reads the selected planner returns tool IDs in clause order. The local worker uses an enumerated grammar. Reject missing, extra, repeated or out-of-scope proposals. Page text, project data and execution observations do not enter planner prompts.

GoalRunner extends AgentRunner. Dependencies require verified step IDs. A closed window permits a single launch followed by observation. An eligible compiler failure after a fix request permits a reviewed repair with test readback and guarded rollback. A timeout never selects the failure branch. Revalidate recovery scope, mode and remaining budget. Plans have up to eight typed steps including recovery, with at most two revisions. Adapter internals and planner latency are separate from the step count. The runner's token and cost counters do not measure the external planning request. Reports distinguish saved notes from verified Notepad display.

## Phase 4.8.5 | Unified memory foundation

`memory/` provides a single, thread-safe `MemoryManager` shared across `gwen.py`, `command_router.py`, `brain.py`, `jarvis_tools/cloud.py`, `task_context.py`, `integrations.py`, `workflows.py`, `goal_engine.py`, `agent_tasks.py`, `recovery.py`, and `planner.py`/`planner_worker.py`. It separates session-only `ConversationMemory` (with deterministic rolling summaries and late/cancelled turn guards), structured `WorkingMemory` (typed task states, steps, verified outcomes, diagnostics, files, and untrusted browser page summaries), DPAPI-encrypted `EpisodicMemory`, backward-compatible `SemanticMemory` (`facts.dpapi` + structured preferences + secret rejection), and isolated `ProjectMemory`. Persistent records live in `.runtime/memory.db` as DPAPI-encrypted `BLOB` payloads with WAL mode and corruption quarantine; full-text ranking uses an ephemeral `:memory:` SQLite FTS5 index so zero plaintext private data is indexed on disk. `ContextEngineer` (`memory/context_engineer.py`) actively constructs structured, 12-dimension, privacy-filtered, task- and provider-budgeted context before every applicable LLM call (conversation, tool selection, goal/compound/project planning, failure diagnosis, recovery, follow-up interpretation, and task continuation), keeping deterministic fast-paths zero-LLM and blocking raw DOM, raw screen observations, raw file paths/logs, and private local facts from cloud prompts. `ReferenceResolver` handles structured multi-turn follow-ups and ambiguity clarifications without blindly replaying uncertain actions. See [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md) for full schemas, lifecycle, and Phase 4.9 interfaces.

## Phase 4.9.1 | Execution coordinator

The router resolves explicit system volume and verified numerical follow-ups before generic chat. reasoning_agent.execute coordinates validated agent_tasks steps and chat batches. Router-owned compound tasks record local-only step evidence in WorkingMemory and return an Outcome with TaskStatus. The router no longer infers compound success from reply keywords. Only a confirmed missing YouTube navigation target may cause creation of a new tab. Playback requests remain lookup-only. Goal and project adapters retain specialized executors and share Outcome with coordinated and individual tool dispatch.

capabilities.py supplies compound IDs, a JSON schema, local GBNF and finite goal, project and recovery IDs. Each compound model slot references one clause. Locally compiled arguments are authoritative. Reject attempts to inject values or change the order. Unsupported scope stops before execution.

run_scope.py binds one cooperative scope to the worker using ContextVar. The router passes its cancellation interface to the adapters. Count tool steps, revisions, elapsed time, tokens and reported USD. Usage observations exclude message text. Token counts fall back to estimates and unknown charges are tracked separately. The coordinator cannot preempt blocking OS calls or determine unreported prices. See [PHASE_4_9.md](PHASE_4_9.md).

## Phase 4.9.2 intent resolution

command_router calls semantic_intent.resolve before legacy follow-ups. It converts supported phrasing to canonical requests for existing validators and runners. It has no execution authority. For numeric corrections, the last completed turn must be less than ten minutes old and linked to a verified task and final control step. Mixer targets are stored as app IDs. Unresolved exclusions on recognized commands prompt for clarification. For indirect repository questions, workflows.project_plan restricts the selected planner to evidence-supported read operations and validates the choice.

## Phase 4.9.3 goal dependencies

goal_graph.link builds a directed acyclic graph in request order over TypedStep.preconditions. Each node carries an expected effect and an adapter check. GoalRunner reparses the locally supplied goal and checks the links, targets, arguments and outcomes before review. AgentRunner rejects forward or missing edges, cycles and plans exceeding remaining step capacity. Both sides of a condition count toward the eight-node limit.

Sequential clauses depend on the previous action. Explicitly independent roots can survive ordinary failures. Recovery retries are never promoted to roots. A note joins every prior result. A verified false branch satisfies the join without claiming an action ran or recording a completed effect in memory. A missing test result cannot activate either branch. Execution stays serial. The compound coordinator also rejects conflicting absolute volumes. Specialized workflows retain their own planners.

## Phase 4.9.4 structured readback

observation.observe makes a bounded number of read-only probes. Cancellation is checked before and after each sample when an event is available. Probe errors propagate, and a missing match yields no evidence. A slow individual API call may outlast the polling schedule.

- Browser video controls retain a per-run TabBinding after activation. Revalidate the tab ID, window ID when available, origin, URL and applicable active state around media status reads. A typed browser_click may declare an exact same-origin expected_url. Rebind only after observing that URL. A generic click, typing acknowledgement or submit click alone cannot prove the effect.
- UI Automation uses actual selection or ValuePattern readback. A generic Invoke is unverified. Win32 checks window identity on focus and state changes. Discard a changed window observation and clear stale metadata before using its text.
- The Windows mixer checks all targeted audio sessions. System volume checks the requested percentage. Retain the Spotify item URI check and existing WinRT session readback. No new screenshot, OCR, model or vision fallback.

## Phase 4.9.4.5 | LLM-First General Reasoning Core (`general_reasoner.py`)

When an online cloud provider is active and an unfamiliar, implicit, conversational, or contextual follow-up request misses deterministic local routes (or fails local compound regex binding), `command_router` and `reasoning_agent` delegate to `general_reasoner.reason_and_execute`. Exact local shortcuts stay instant and zero-token; trivial greetings and pure Q&A skip straight to streaming `Brain.answer` via `should_reason()`. The LLM receives privacy-filtered Phase 4.8.5 context (zero `local_only` leaks) plus a safe read-only `collect_environment_snapshot()` (`execution_mode`, allowlisted `running_apps`, `active_audio_apps` mixer levels, `system_volume`, project basename, allowlisted `preferred_ide`, `recent_control`; never screenshots, window titles, URLs, full paths, or private facts) and proposes strictly typed JSON plans over 19 allowlisted capabilities (`mode` in `execute|clarify|chat|unsupported`, including relative `up`/`down` volume controls). Local validation enforces strict argument types/enums/ranges, DAG acyclicity, snapshot-grounded volume bounds (`85%` cap on vague relative increases), `HARD_BLOCK` pre-network refusal, `OBSERVE` mode read-only gating, and the YouTube negative-control invariant before executing steps through GWEN's verified adapters with an Observe → Evaluate → Next-Action loop (`evaluate_progress`, strictly excluding `local_only_output`), evidence-based failure classification, safe prerequisite recovery, independent-step preservation, and bounded replanning (max 8 actions, max 2 revisions).

## Phase 4.9.5 | Failure classification & safe replanning (`failure_recovery.py`)

`failure_recovery.classify_failure` maps adapter reports and exceptions into `CANCELLED`, `REFUSAL`, `DISCONNECTED`, `TIMEOUT`, `UNCERTAIN_WRITE`, `MISSING_PREREQUISITE`, `TARGET_DRIFT`, `READBACK_MISMATCH`, or `UNRECOVERABLE`. Both `recovery.revise` and `general_reasoner.reason_and_execute` track `completed_write_sigs`, `uncertain_write_sigs`, and `attempted_prereqs`, filtering all deterministic and LLM-proposed revisions through `filter_safe_revision` so possibly completed writes are never replayed. Confirmed pre-write absences may insert a safe prerequisite at most once, while `is_step_independent` preserves strictly independent remaining actions across distinct OS resources.

## Phase 4.9.6 | Standardized capability adapters (`adapter_registry.py`)

`adapter_registry.ADAPTERS` declares 22 standardized adapters spanning Windows, Browser, Media/Audio, Developer (including reversible SHA-256 `dev_patch_apply` and `dev_patch_rollback`), Memory, and Pre-Capture Vision. Every adapter specifies its domain, input schema, permission level, effects, readback strategy, cancellation behavior, reversibility, cloud privacy flag, and version tag. `adapter_registry.invoke()` returns a unified `AdapterResult` with centralized pre/post cancellation checks and `OBSERVE`-mode read-only enforcement, and serves as the single execution backend for `general_reasoner.execute_step()`.

## Phase 4.9.7 | Local parameterized procedural skills (`skill_store.py`)

`skill_store.SkillStore` persists parameterized multi-step tool sequences learned strictly from verified traces into Windows DPAPI-encrypted storage (`.runtime/skills.dpapi`, zero plaintext on disk, zero learned executable code). Every `instantiate_skill()` call revalidates existence, non-revocation, `SKILL_SCHEMA_VERSION`, current adapter version fingerprints, expected target bindings, parameter bounds, malicious/prompt-injection/secret payloads, `OBSERVE` mode, and `general_reasoner.validate_plan()` before execution.

## Phase 4.9.8 | Encrypted checkpoints & explicit resume (`checkpoint_store.py`)

`checkpoint_store.CheckpointStore` persists mid-run execution state to DPAPI-encrypted local storage (`.runtime/checkpoints.dpapi`) before/after every step in `general_reasoner.reason_and_execute()`. `prepare_resume()` and `general_reasoner.resume_checkpoint()` enforce checkpoint expiry, current adapter versions, `expected_targets` drift checks, `OBSERVE` mode refusal, non-resetting original budgets (`max_steps=8`, `max_revisions=2`, elapsed deadline), quarantine of any interrupted `in_flight_step` write into `uncertain_write_sigs` (zero replay), duplicate-write stripping, and mandatory explicit user approval before resuming remaining steps.

## Phase 4.9.9 | Repeatable evaluation protocol (`benchmark_phase49.py`, `PHASE_4_9_EVAL.md`)

`benchmark_phase49.py` runs a 120-scenario held-out evaluation suite (`3x` everyday repeats = 168 simulated executions) plus an optional 16-scenario live non-destructive `--live-llm` suite comparing Phase 4.8.5 Baseline vs. Phase 4.9 Full Stack via independent postcondition checks on disposable `SimulatedEnvironment` fixtures, tracking false successes, unauthorized effects, private disclosures, latency, tokens, human interventions, skipped actions, and separated simulated/live/unsupported counts. See [PHASE_4_9_EVAL.md](PHASE_4_9_EVAL.md).

## Phase 4.10 execution and evidence

Online interpretation can reconsider early clarifications and non-exact matches using the original utterance. A single directional audio change requires agreement with a separate target and direction prediction. Approved rate-limit fallback stays inside run_scope.Scope. Desktop and supported local control routes construct typed steps and enter general_reasoner.reason_and_execute. Local shortcuts avoid planner calls. Cloud-generated changes go through intent_guard and veto-only model review before dispatch. The model cannot substitute a new action in its verdict. Adapters return structured readback. Only verified results can activate conditional branches. A post-dispatch internal error terminates the run without handing the same request to Brain. See [boundaries and evaluation](PHASE_4_10.md).

## Phase 4.11 live evaluation and validation hardening

- `benchmark_411.py` evaluates GWEN end-to-end through the real production pipeline (`command_router` → `MemoryManager` → `ContextEngineer` → `semantic_intent` → `general_reasoner` → `intent_guard` → `review_effects` → `failure_recovery`) with `SimOS` isolating all external OS/browser/app effects.
- `agent_tasks.has_hard_block()` cleanly separates hard destructive/shell blocks from legacy regex `SOFT_BLOCK` exclusions so cloud interpretation can safely handle positive-action + exclusion utterances (`don't open Notepad`, `don't mute it`) and safe test-suite phrasing (`execute ... tests`), while `intent_guard._negation_violated()` deterministically blocks any step violating an exclusion and enforces symmetric app+system audio conflict refusal.
- `window_action` (for `PLANNER_TARGETS`) is unified onto `general_reasoner.control_plan()`, `discord` is registered in `app_registry.MANAGED_PROCESSES`, `review_effects()` receives full privacy-safe snapshot metadata and filters read-only probes out of mutating proposals, and `llm_resilience.post_with_retry()` fails fast on non-retryable HTTP 429 (`x-should-retry: false` or `Retry-After > 15s`). See [PHASE_4_11.md](PHASE_4_11.md), [BENCHMARK_4_11.md](BENCHMARK_4_11.md), and [FAILURE_ANALYSIS_4_11.md](FAILURE_ANALYSIS_4_11.md).

## Phase 4.12

Run scope shares effect reservations across dispatch paths. execution_policy.py orders dependencies and tracks effect identities. General reasoning discovers mode-filtered adapters and preserves independent work after failures. Specialist planners retain domain checks. See [PHASE_4_12.md](PHASE_4_12.md) for boundaries and tests.

## Phase 4.13

Online general planning offers mode-filtered native functions. Native batches feed projected evidence into bounded goal evaluation. Specialist and JSON fallback routes remain separate. See [PHASE_4_13.md](PHASE_4_13.md).


## Agent reliability review | 2026-12-29

Named tab adapters use browser_control.focus_existing_tab and activate for URL, window and active-state checks. Checkpoint resume compares execution_policy.identity alongside older step signatures for interrupted and pending writes.


## Phase 4.14 informal language

The router keeps original text and checks bounded whole-request patterns before legacy shortcuts. informal_language.py resolves app aliases and a limited set of spelling variants within typed slots. Candidate actions go through general_reasoner.validate_plan and reason_and_execute with shared budgets, mode, approvals, ledger and verification. Music source selection reads session metadata in the worker. Unmatched requests retain the existing planner path. Both planning prompts include agent_protocol.LANGUAGE_GUIDE.

MemoryManager holds explicit app nicknames and the last verified single control in RAM. Reuse requires the preceding verified task ID and semantic_intent.previous_task freshness. Session reset clears both. No raw tool output is parsed to learn a control.


## Phases 4.14 through 4.20

guided_inspection.py handles structured UIA listings and bounded comparison and navigation of named tabs. execution_context.py projects opaque checkpoint identities and validates structured readbacks. general_reasoner.py checks dependent actions after public observations and records verified workflow patterns. skill_store.py records encrypted outcomes. See [implementation notes](PHASE_4_14_20.md) for boundaries and tests.

## Guarded Isolated CDP Web-Agent (`web_agent.py`)

For explicit multi-step web research/navigation requests (`web agent: <goal>`, `browser agent: <goal>`, `browse <url> and <goal>`), `command_router` dispatches to `web_agent.run_web_agent` (also registered in `adapter_registry` as `web_agent_browse`, `local_only_output=True`), while keeping all fast everyday Jarvis Chrome bridge shortcuts untouched. `IsolatedBrowserSession` launches installed Chrome/Edge with a disposable `--user-data-dir` temp profile over loopback CDP (`127.0.0.1`), extracts up to 45 indexed visible DOM elements (`[1]..[45]`) with zero screenshots, wraps webpage text in `<UNTRUSTED_WEBPAGE_DATA>`, blocks sensitive/login/payment/CAPTCHA pages and non-HTTP(S)/metadata URLs, enforces `OBSERVE` read-only browsing, requires explicit `RequiredReview` approval both before launch and before consequential clicks/submissions, verifies DOM `.value` readback after typing, detects action loops, and cleans up the child browser process and temp profile on exit.
