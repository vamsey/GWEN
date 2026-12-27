# GWEN implementation checklist

Update after verified changes. Keep the existing voice, chat, memory and notch independent of the engine.
Commit changes to main. Publish releases only on request.

## 1. Integrate Microsoft UFO directly and measure feasibility (in progress)

- [x] Pin Microsoft UFO at eae3c0a8d168c47cb10df0652e293e092eda1078. Install only its Windows inspector dependencies in a separate environment.
- [x] Route supported commands through GWEN. List recognized applications, check open windows, launch and switch using UI Automation and Win32.
- [x] Verify first live results through GWEN on Windows 11. File Explorer detected, Notepad opened in 2.94 s and switched to in 1.72 s. Single trials on 2026-12-26.
- [x] Exercise task cancellation and timeout. Stop ends the worker, without reversing completed actions.
- [x] Integrate UFO HostLLMInteractionStrategy with a local Qwen2.5 1.5B planning model, separate from chat.
- [x] Add replaceable Ollama and HTTPS chat-completion adapters and test request/response formats using mocks.
- [ ] Validate live Ollama and remote providers. No running Ollama server or remote credentials were available.
- [x] Benchmark local planning with benchmark_planner.py. 20/20 exact matches on ten prompts repeated twice. First 22.92 s, warm median 3.84 s, peak working set 1021 MiB, total CPU time 241.58 s. These are planning measurements only.
- [x] Test read-only recovery, rejection of unsupported steps, stopping, denial and no automatic retry of launches.
- [x] Live chat smoke test listed apps then checked File Explorer. Four other plans cancelled at review. Deletion request blocked.
- [ ] Evaluate varied end-to-end desktop workflows before allowing broader automation.

## 2. Agent bridge

- [x] Run bounded desktop tasks off the UI thread and return results to the originating interface.
- [x] Add planning and step progress, whole-plan approval, timeout and cancellation.
- [ ] Add separate per-action approvals before introducing sensitive actions. Currently unavailable actions are blocked.

## 3. Windows control

- [x] Pin the complete Jarvis source and load selected registry tools, with a smaller request-specific Groq tool list.
- [x] Add permission diagnostics and approval prompts. Verify a live Groq CPU query and a cancelled Bluetooth change.
- [x] Add direct routes for window management, targeted typing, settings, notes and timers.
- [ ] Verify actions on the normal desktop and measure hardware support. Registry availability alone does not guarantee execution.
- [ ] Complete integration of browser, external accounts, routines, long-term memory, vision and MCP.

- [ ] Extend verified interactions to app controls, settings, files and folders. Prefer APIs and UI Automation. Retry only safe steps.

## 4. Application tools

- [x] Adapt Jarvis media routing, Windows sessions, app mixer and streaming client. Test routing and simulated playback.
- [x] Add Groq chat and planning options. Measure direct two-step request to review at 0.11 s in a live UI trial.
- [x] User confirmed the desktop media and volume checks passed.
- [x] Add encrypted explicit memory and reviewed local routines. Test persistence, denial and early stop.
- [x] Connect Chrome tab, page and video commands. Test bridge origin filtering and simulated tabs.
- [ ] Test the unpacked extension against real Chrome tabs and video.

- [ ] Add Playwright and verified YouTube playback.
- [x] Add Spotify sign-in, encrypted tokens and playback state checks with simulated Spotify responses.
- [x] User confirmed Spotify sign-in, playlist and playback commands on their Premium account.
- [x] User confirmed Chrome extension connection.
 
## Phase 3 cross-app execution (complete for supported actions, optional Phase 2 integrations deferred)

- [x] Route compound requests before individual commands from both interfaces.
- [x] Adapt the Jarvis tool loop for ordered batches, dynamic planning and local result handling.
- [x] Review up to eight steps together. Validate model suggestions locally and gate sensitive actions.
- [x] Check desktop, media, mixer, timer, Chrome tab and video outcomes. Stop on unverified changes.
- [x] Recover from delayed windows and audio sessions. Offer to launch a missing focus target with approval.
- [x] Test cancellation, invalid proposals, offline model planning and simulated five-step workflow.
- [x] User verified the five-step Spotify, Windows mixer, app and timer workflow, plus switching to an open YouTube tab and pausing playback.
- [x] Replan after failures using local observations and constrained model choices. Review changes and exclude completed steps.
- [x] Resolve follow-ups from recent verified app and media targets and explicit saved project locations.
- [x] Exercise recovery with synthetic prompts on Groq, OpenRouter DeepSeek and local Qwen. Validate cancellation and skipped dependencies.
- [ ] Future extension beyond Phase 3: discover new actions outside the supported tool set.
- [ ] Add IntelliJ, VS Code and GitHub workflows. Verify project identity and run results.

## 5. Personal memory and voice

- [ ] Add editable SQLite preferences, project locations, conversation context and voice refinements.

## 6. Advanced autonomy

- [ ] Add reusable cross-app tasks, scheduling, recovery and opt-in visual fallback.

## Running the first integration

On an existing GWEN installation run .venv\Scripts\python.exe setup_ufo.py once with Git available.
The installer fetches Microsoft UFO under .runtime/phase1. Its MIT license remains with the checkout.
The adapter loads the pinned inspector directly to avoid pulling in unrelated model and screenshot modules.
No model or external service is called by these desktop checks. Only recognized windows are listed.
Process visibility varies by Windows session. A missing match is inconclusive.
Try "What apps are open?", "Is Notepad open?" or "Switch to Notepad".
Use Stop desktop task in the chat menu or tray. The worker has a 12-second deadline.

## Cloud model selection

- [x] Use one selected provider for chat and planning. Preserve offline mode and existing Groq credentials.
- [x] Test Groq GPT-OSS 120B and DeepSeek Flash API requests with mocks.
- [ ] Confirm live chat, tool calls, latency and plan quality across Groq and DeepSeek via OpenRouter with configured keys.
