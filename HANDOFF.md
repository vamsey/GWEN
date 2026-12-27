# GWEN handoff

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
