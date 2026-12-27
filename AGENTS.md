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
| `vision.py` | **Phase 4 opt-in read-only window vision**: `.runtime/vision.enabled` gate, single-window capture in memory (never saved to disk), private/sensitive window blocker, clear provider/model disclosure in `ReviewDialog`, and cancellation. |
| `agent_tasks.py` / `recovery.py` / `task_context.py` | 8-step cross-app compiler & validator, clause-aware `has_blocked_clause`/`has_blocked_request`, opaque-index bounded recovery (max 2 revisions), 10-min session target follow-ups, and saved Explorer project folder opening. |
| `ai_settings.py` / `brain.py` / `planner.py` / `planner_worker.py` | Windows DPAPI per-provider key encryption (`groq`, `openrouter`, `deepseek`), local Qwen 0.5B chat & 1.5B planner worker, vision model mapping (`VISION_MODELS`). |
| `core.py` | Offline Vosk wake-word, CPU `faster-whisper` (`_whisper_model_ready` checks required files), Windows `System.Speech` female TTS. |
| `windows_agent.py` / `tool_bridge.py` / `integrations.py` / `tools_gwen.py` | Isolated UFO/Win32 inspector (SHA-256 verified), guarded Jarvis tool bridge, DPAPI vault (`facts.dpapi`, `routines.dpapi`, `spotify.dpapi`), Chrome WebSocket bridge (port `47815`), safe Start Menu `.lnk` walker (`_walk_links`). |

## 3. Hard Safety & UX Invariants (Never Break)
1. **No arbitrary shell/code execution** from model text. Local models use GBNF grammars; cloud models only propose allowlisted tools/steps.
2. **Cancel is default** on `ReviewDialog` (60s expiry, `Escape` rejects, `desktop_stop` auto-cancels).
3. **Verify after acting** via real OS/app readbacks (Win32, `pycaw`, Spotify `/me/player`, Chrome tab state, Explorer COM).
4. **Opt-in Vision only:** Never capture full desktop silently, never save vision images to disk, always block private/password/incognito/banking windows, and always disclose the exact window title + destination model before capture.
5. **Preserve UI identity:** Dark skyline chat (`Chat`), Miles/Gwen `ComicBubble`, Pearl V2 + Classic notch toggle, female voice, tray-first lifecycle (`Chat` close only hides).
6. **Keep `Chat.feed` layout contract:** After `Chat.reset()`, `feed.count() == 3`; after one user+assistant turn, `feed.count() == 5` and `feed.itemAt(4)` holds the assistant `QLabel(objectName="message")` (`ThinkingBubble` must always be cleared before final `add()`/`stream()`).

## 4. Verification Commands
Run from `c:\Users\saima\Projects\GWEN` in PowerShell:
```powershell
.\.venv\Scripts\python.exe -m unittest test_providers test_agent_tasks test_jarvis test_bridge test_planner test_integrations test_phase3 test_notch test_hygiene test_vision
.\.venv\Scripts\python.exe test_modes.py
.\.venv\Scripts\python.exe checks.py
```
Note: Inside sandboxed terminals (`Low` integrity), WinRT media sessions, `pycaw` mixer, and UFO window enumeration are denied by Windows UIPI. Live desktop verification requires normal `Medium` integrity (and quitting any old GWEN process so port `47815` / `gwen.lock` are free).

## 5. Cross-Agent Change Log
Append a short entry here whenever switching between Codex and Antigravity.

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
- Added `VISION_MODELS` in `ai_settings.py` (Groq Llama 4 Scout Vision, OpenRouter Gemini 2.5 Flash, optional local Ollama vision) with zero silent cloud fallback.
- Created `vision.py` implementing opt-in `.runtime/vision.enabled` gating, single-window in-memory JPEG capture (`PrintWindow` + `ImageGrab` fallback), private/sensitive window blocking, cancellation checks, and explicit destination approval.
- Wired `vision` route into `command_router.py`, opt-in toggle into `desktop.py` menu, and added `test_vision.py`.
