# GWEN development roadmap


## Phase 4.8 | Goal execution
- [x] Connect goal routing to typed plans, conditional execution, verified dependencies, bounded recovery and local report readback.
- [x] Exercise offline planner to Git summary to note, and real Maven failure to reviewed fixture repair to passing JUnit and note.
- [x] Live Chrome extension and routed local page summary to temporary note verified 6/6. See HANDOFF for tab restoration details.
- [ ] Recheck normal Windows focus, Notepad, real voice requests and D6 before accepting this build.
- [ ] Extend goal coverage beyond the current adapters. Legacy workflows still use their own executors.

## Phase 4.7 local progress

- [x] Bind critical reviews to explicit metadata, isolate command cancellation, enforce Observe at dispatch, and repair the window observation contract.
- [x] Add active Chrome summaries, desktop button invocation, alternate docs-to-note phrasing and scoped project workflows. Verify the Java semicolon repair with offline Maven and JUnit.
- [ ] Run live desktop and browser acceptance on the revised build, rerun D6 and synchronize main.
- [ ] Expand supported repairs, project startup and goal planning beyond the current bounded tools. No universal desktop or code-repair claim.

### Earlier milestones

**Current milestone · Phase 4.6 (`S1–S6` & `M2–M4` complete; `S7` 18/18 live runs verified, awaiting user acceptance).** Phases 1, 3 (Case 4 user-waived), **4.1 (`V1–V8`, `M1–M4`)**, **4.2 (`I1–I6`)**, **4.3 (`B1–B6` + zero-vision YouTube)**, **4.4 (`A1–A6`)**, **4.5 (`D1–D7`)**, and **4.6 (`S1–S6` + 3× consecutive live verification)** are complete as of 2026-12-27. Start with [HANDOFF.md](HANDOFF.md) and [PHASE_4_CHECKLIST.md](PHASE_4_CHECKLIST.md). See [ARCHITECTURE.md](ARCHITECTURE.md) for module boundaries and [README.md](README.md) for setup.

A check mark records the specific implementation or test stated. Only mark a live check complete after observing its result. Update this file when a milestone changes, commit meaningful changes to main and publish releases only on request.

## Phase 1 · Foundation delivered

- [x] Windows 11 desktop shortcut, chat, independent notch, tray, voice and text input.
- [x] Local Vosk wake detection, Whisper transcription and Windows speech output.
- [x] Integrate the pinned UFO inspector for recognized windows, launching, focus and checks. Exercise worker timeout and cancellation.
- [x] Integrate the UFO host strategy in the original desktop planner. Validate local Qwen planning and mock Ollama and HTTPS planning adapters.
- [x] Pin Jarvis, adapt the streaming client, filter the registry and add direct Windows, media, mixer, file search, clipboard, screenshot, note and timer commands.
- [x] Support encrypted per-provider keys, local inference, Groq and DeepSeek. Retire Gemini from the selector.
- [x] User confirmed Chrome connection, Spotify Premium playback and playlist commands, Windows media and volume controls.

Historical measurements from the first implementation include a 2.94 s Notepad launch and a 1.72 s focus switch on 2026-12-26. The original local planner matched 20/20 expected plans across ten prompts repeated twice. Cold planning took 22.92 s, warm median 3.84 s, peak working set 1021 MiB and total CPU time 241.58 s. These figures are from different tests than the cloud comparison below.

## Phase 2 · Optional integrations deferred

Keep existing integrations working. The user chose to prioritize Phase 3. These items are not prerequisites for Phase 4.

- [ ] Extended file management, service controls, advanced hardware diagnostics, web information and VLC.
- [ ] GitHub, Google services, external MCP tools and broader browser actions.
- [ ] Project-aware IntelliJ and VS Code workflows with verified run results. The current saved-project action opens a folder in Explorer.
- [ ] Live validation of legacy Ollama and generic HTTPS planning if requested.

## Phase 3 · Supported workflows implemented

- [x] Route compound voice and typed commands ahead of single actions. Compile exact chains locally and validate model-proposed plans.
- [x] Review ordered steps, show progress, support cancellation and gate sensitive operations.
- [x] Verify supported desktop, playback, mixer, timer, tab and video outcomes. Test delayed windows and blocked operations.
- [x] User demonstrated a five-step workflow with Chrome, Notepad, Spotify playback, app volume and a timer. User also confirmed switching to an open YouTube tab and pausing its video.
- [x] Add local encrypted facts, reviewed routines, recent verified targets, conversational context and saved project folder resolution.
- [x] Add bounded replanning with approved alternatives, prerequisite repair and independent pending steps. Exercise synthetic recovery prompts on Groq, OpenRouter DeepSeek and local Qwen.
- [x] Compare online chat, tool selection and plan generation with both configured providers.
- [x] Run the [12-case acceptance pass](HANDOFF.md#run-the-acceptance-pass) on the latest build. Record evidence for context reset, project folder verification, mixer reordering, failure recovery and provider switching. *(Cases 1–3, 5–11, 12 OR 1/6 & Offline 1 passed live on `697f27a` after `SW_RESTORE` fix; Case 4 Paint substitute passed on `108e0ef`. Exact Notepad Case 4 waived by user on 2026-12-27 to preserve unsaved work.)*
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

## Phase 4 · Vision and computer use

Follow [PHASE_4_CHECKLIST.md](PHASE_4_CHECKLIST.md) for 4.1 through 4.6, model selection and live acceptance. Phase 3 remains the entry gate.


- [x] Evaluate Jarvis vision and UFO capabilities against a vision-capable provider. Keep screen capture opt-in (`.runtime/vision.enabled` + per-capture `ReviewDialog`) and make the destination clear (`ai_settings.VISION_MODELS`, no silent cloud fallback).
- [x] Begin with a selected window and read-only explanations (`vision.py`). Test missing permissions, private content handling and cancellation (`test_vision.py`).
- [ ] Run live desktop read-only vision verification against a real visible window and evaluate visual fallback only where structured tools fall short, with verified effects and approval for sensitive actions.

## Phase 5 · Voice quality

- [ ] Measure wake and recognition errors independently of command routing. Improve Indian English and evaluate Telugu-English speech.
- [ ] Evaluate natural female speech, interruption, audio ducking and follow-up conversations.

## Phase 6 · Personal intelligence

- [ ] Add editable preferences, project awareness and richer opt-in memory with review and deletion.
- [ ] Extend routines with scheduling, reminders and user-controlled proactive assistance.

## Installation checkpoint, 2026-12-27

- [x] Preserve the installed UI, refine notch rendering and run staged regression checks.
- [ ] Verify the permanent local installation, shortcut and Chrome extension path.
- [ ] Complete the outstanding live checks recorded in HANDOFF.md before enabling vision.

## Notch V2

- [x] Stage the floating pearl notch, classic theme switch and output-responsive waveform with regression tests.
- [ ] Verify both themes and live speech on the permanent installation and confirm Chrome uses the local extension before retiring OneDrive.

## Desktop appearance checkpoint

Delivered the skyline chat, updated navigation and composer, and restored classic detailing inside the collapsed V2 pill. Phase 3 acceptance remains the next milestone.


## Codex checkpoint

GitHub synchronization and local project development are active priorities. Follow the detailed AGENTS.md sequence. Phase 3 acceptance still gates vision and computer use.
