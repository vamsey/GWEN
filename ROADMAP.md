# GWEN implementation checklist

Update after verified changes. Keep the existing voice, chat, memory and notch independent of the engine.
Commit changes to main. Publish releases only on request.

## 1. Integrate Microsoft UFO directly and measure feasibility (in progress)

- [x] Pin Microsoft UFO at eae3c0a8d168c47cb10df0652e293e092eda1078. Install only its Windows inspector dependencies in a separate environment.
- [x] Route supported commands through GWEN. List recognized applications, check open windows, launch and switch using UI Automation and Win32.
- [x] Verify first live results through GWEN on Windows 11. File Explorer detected, Notepad opened in 2.94 s and switched to in 1.72 s. Single trials on 2026-12-26.
- [x] Exercise task cancellation and timeout. Stop ends the worker, without reversing completed actions.
- [ ] Integrate the existing agent planner with a replaceable model. Check Ollama and compatible remote providers separately.
- [ ] Measure peak RAM, CPU, accuracy and latency across repeated tasks. Verify failure recovery and approval enforcement before broader automation.

## 2. Agent bridge

- [x] Run bounded desktop tasks off the UI thread and return results to the originating interface.
- [ ] Add progress events, per-action approvals and cancellation across planning and execution.

## 3. Windows control

- [ ] Extend verified interactions to app controls, settings, files and folders. Prefer APIs and UI Automation. Retry only safe steps.

## 4. Application tools

- [ ] Add Playwright and verified YouTube playback.
- [ ] Add Spotify playback and check actual playback state.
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
