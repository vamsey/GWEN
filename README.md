# GWEN 0.3 for Windows 11

## How GWEN checks results

When an app responds slowly, GWEN can recheck the result without sending the command again. A video control stays on its selected tab, and a mixer change must match every targeted session. If a window changes identity or a requested effect cannot be confirmed, GWEN reports the uncertainty. The current Chrome bridge reports typing without returning the final field value, so a dependent form submission stops there.

## Conditional and independent goals

Try "Run Maven tests then if they pass open Chrome otherwise open Notepad". GWEN runs tests once and uses the verified result to select one app. An unavailable result selects neither.

Try "Ensure Chrome is open then summarize this tab and independently show Git branch then save the report". The branch lookup can still run if opening Chrome fails. GWEN saves the combined report only when all required results are verified. Actions run one at a time.

## More ways to give commands

Try "turn Spotify down to thirty percent" followed by "actually make it eighteen" within ten minutes, or "start a timer for an hour and a half". A correction needs a recent verified control. "If my Maven tests fail bring up IntelliJ" runs tests now and opens the app only on a verified failure. It does not monitor future builds.

## Multi-step controls

Try "switch to YouTube tab also set system volume to 72%". GWEN may open YouTube when no tab exists. Asking to pause an existing video never opens a replacement. After "raise system volume to 94", "now make it 22" uses the verified system control for up to ten minutes if no other request intervenes. New Chat clears this reference.

For development, start with [HANDOFF.md](HANDOFF.md), [ROADMAP.md](ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md), and [PHASE_4_11.md](PHASE_4_11.md).

Double-click Start-GWEN.cmd on the configured laptop. Hover at the top center,
click to type, use Enter to submit and Escape to fold. Closing chat leaves the
notch running. The compact dot is green while listening and gray otherwise.
Use the expanded microphone button to mute or unmute. Turn off notch hides
only the overlay and leaves voice settings unchanged. Restore it from Show
notch in chat or the GWEN tray menu. Quit GWEN stops the assistant completely.
Run gwen.py with --notch-only to start without opening chat. No automatic startup.

Say "Hey Gwen, could you open Discord for me?" or say "Hey Gwen" and finish
a command within seven seconds. Try "open VS Code", "search YouTube for Java",
"what time is it", "I need something to do calculations", or a short question.
If a suggested command appears, click the text field and press Enter to run it.
Some direct commands launch immediately. Linked Spotify supports playback.
Wallpaper opens settings. Supported theme changes ask for approval.

Vosk listens locally. Whisper base.en transcribes after wake detection, with tiny.en as an installation fallback.
For unclear commands, repeat the command within seven seconds of the retry prompt.
GWEN keeps up to 12 seconds of recent microphone input in memory for recognition.
The app does not save recordings or transcript history to disk. Search requests
go to the selected service. Qwen2.5 0.5B Instruct Q4_K_M runs locally and
remembers the previous Q&A in memory. Answers may be inaccurate. AI shortcuts
come from a fixed menu. AI text is never treated as a shell command.

Click the notch mask to restore chat. Closing chat keeps the notch running. Use Quit GWEN to exit. A built-in calculator opens when Windows Calculator is unavailable.

## Reinstall from source in PowerShell with Python 3.12 x64

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m pip install --only-binary llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.2
    New-Item -ItemType Directory -Force .runtime\whisper
    curl.exe -fL https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip -o .runtime\model.zip
    tar.exe -xf .runtime\model.zip -C .runtime
    foreach($name in 'config.json','tokenizer.json','vocabulary.txt','model.bin'){curl.exe -fL "https://huggingface.co/Systran/faster-whisper-tiny.en/resolve/main/$name" -o ".runtime\whisper\$name"}
    New-Item -ItemType Directory -Force .runtime\whisper-base.en
    foreach($name in 'config.json','tokenizer.json','vocabulary.txt','model.bin'){curl.exe -fL "https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/$name" -o ".runtime\whisper-base.en\$name"}
    .\.venv\Scripts\python.exe setup_jarvis.py
    .\.venv\Scripts\python.exe setup_ufo.py
    .\.venv\Scripts\python.exe setup_planner.py
    curl.exe -fL https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf -o .runtime\qwen.gguf
    .\.venv\Scripts\python.exe checks.py
    .\Start-GWEN.cmd

For troubleshooting run .\.venv\Scripts\python.exe gwen.py and inspect
.runtime\gwen.log. Source archive excludes dependencies, generated audio
fixtures and models. Speech tests skip absent fixtures.


## Desktop planning

Type "Open Notepad and then list apps" or "Check Chrome then focus File Explorer".
Use "Plan: ..." to request planning explicitly. Single app shortcuts stay direct.
GWEN presents the exact ordered steps. Cancel is the default. The dialog expires
after 60 seconds. The chat menu and tray can stop an active desktop task.
Completed actions are not reversed. Check the proposed steps before accepting,
especially if a spoken request was mistranscribed.

The legacy desktop planner handles up to five open, focus, check and list operations. An unsupported
action cannot execute through this interface. A failed verification stops the plan.
Only a read-only check can be retried after a transient failure. A window's presence
does not prove that an app has completed an internal operation such as playback.

The cross-app planner supports eight initial steps and reviewed recovery. See [Cross-app tasks](#cross-app-tasks).

### Models and privacy

The offline planner runs Qwen2.5-1.5B-Instruct Q4_K_M with llama.cpp. Setup downloads
about 1.12 GB of model weights from Qwen. The original lightweight chat model stays
separate. Use the header menu for normal model switching. The table below describes legacy
planning options. A saved UI selection can override environment settings at startup.

| GWEN_PROVIDER | Additional settings | Destination |
| --- | --- | --- |
| local (default) | None | Local GGUF |
| ollama | GWEN_MODEL set to an installed model | 127.0.0.1 port 11434 |
| remote | GWEN_MODEL, GWEN_BASE_URL ending in /v1, GWEN_API_KEY | HTTPS chat/completions |

Remote mode sends the planning request and fixed tool list to your configured provider.
The planner gets no screenshots, window titles, files or chat history. Never commit keys.
No silent cloud fallback. The local model stays warm for two minutes after a plan.
First use may take tens of seconds. Planning times out at 90 seconds.

### Integration and tests

The planner worker runs the pinned Microsoft UFO HostLLMInteractionStrategy with a
GWEN model adapter and restricted JSON plan schema. It uses UFO context, response
validation and retry handling. GWEN validates the whole plan before approval and
executes only predefined Windows tools through the existing inspector worker.
UFO's unrestricted desktop action loop is disabled.

From the project root on Windows run the following tests.

    .\.venv\Scripts\python.exe -m unittest test_planner
    .\.venv\Scripts\python.exe checks.py
    .\.runtime\phase1\host\Scripts\python.exe benchmark_planner.py

The benchmark runs ten local planning requests twice without executing actions.

## Fast commands and model selection

Explicit chains such as "List apps and check File Explorer" now go straight to review.
Use "Plan: ..." to request a plan. Exact requests can bypass the model. Windows media queries and controls run locally.
Try "What's playing?", "pause Spotify", "resume music" or "Spotify volume to 30".
Windows must grant media session and audio mixer access. Without a Spotify login, ordinary song requests open search.

Select the header model menu and choose Offline, Groq GPT-OSS 120B or DeepSeek V4.1 Flash.
For an OpenRouter key choose **DeepSeek V4.1 Flash via OpenRouter**. GWEN requests deepseek/deepseek-v4.1-flash for both chat and planning. The direct DeepSeek option uses a separate key.
Enter keys only in the masked dialog. Manage each key under API keys.
Groq uses openai/gpt-oss-120b and DeepSeek uses the rolling deepseek-flash alias.
The selected provider handles streaming chat and model planning. No automatic fallback to another provider.
It receives conversational text with up to four preceding chat exchanges and requests requiring model planning.
Usage limits and charges may apply. Switching clears model context. Offline refers to model inference only.
Each key is encrypted using Windows DPAPI under .runtime, which may sync via OneDrive.
The selection persists across restarts. Offline retains saved keys. Forget deletes the selected local key.
Previous Online settings still load Groq. Run test_modes.py and test_providers.py for dummy-key checks.

### Attribution

jarvis_tools adapts router.py, media.py, appvolume.py, agent.py and llm/base.py
and llm/openai_compat.py from https://github.com/Theycallmeinsane/jarvis/tree/f23879c35472bfdbb8fc49ecb7333ee0539d8980
by Muhammad (Theycallmeinsane). See jarvis_tools/LICENSE for the MIT notice.

## Jarvis toolkit

Run setup_jarvis.py to fetch the complete MIT-licensed upstream checkout pinned to
f23879c35472bfdbb8fc49ecb7333ee0539d8980. GWEN uses the registry and selected
tools directly. Keep the checkout under .runtime/phase1/jarvis-review.
GWEN does not run the upstream installer, voice daemon or startup scripts.

Use the chat menu's Check permissions action in the running app. The report shows
the Windows integrity level and attempts read-only media and mixer queries.
Closing chat leaves the application running. Quit GWEN from the tray and launch
the desktop shortcut to load updated code in your ordinary desktop session.
Access still depends on Windows, hardware and the specific target app.

Try "what is my CPU usage", "maximize Chrome", "snap Chrome left", "volume to 30",
"set a timer for 5 minutes", "take a note: study", "read my notes", "list timers",
"type Hello into Notepad" or "press ctrl s in Notepad". Timers last only until exit.
Notes and screenshots use the ignored .runtime folder, which may sync via OneDrive.
Check the target in the approval dialog before accepting. Window matching can be fuzzy.
Raw typing and shortcuts are direct requests only. No generic shell or file deletion
tools are exposed. Jarvis tool results return directly without another model call.
Run test_bridge.py to check routing, denied actions and registry boundaries.

## Local commands and optional accounts

Install requirements.txt and run setup_jarvis.py with the GWEN virtual environment.
Quit from the tray and launch the desktop shortcut. Use the chat menu (...) for setup.

* **Saved memories** supports "Remember that my project is PlacementSheet", "Recall project", "List memories" and "Forget project". Recall matches words locally. Saved facts are not injected into model prompts.
* **Routines** lists coding mode and study mode. Try "Save routine focus as open notepad then timer 25" and "Activate focus". Review up to six steps before saving or running. Allowed steps are planner.COMMANDS and timers in minutes. Stop prevents later steps. Keep GWEN running for timers.
* **Chrome setup** copies the pinned Jarvis Control directory after confirmation. Enable Developer mode at chrome://extensions and Load unpacked using that path. This extension has broad access to sites. The local bridge listens on 127.0.0.1 port 47815 when requested. Try "Chrome status", "List tabs", "Switch to YouTube tab", "Scroll down", "Read selected text" and "Pause YouTube video" on the active tab. Remove the extension in Chrome to disconnect.
* **Connect Spotify** uses the public Client ID from https://developer.spotify.com/dashboard with redirect URI http://127.0.0.1:8888/callback and browser consent. Never paste a secret. Open Spotify on a playback device. Playback control requires Premium. Try "Play my workout playlist", "List my playlists", "Show my queue" and "Like this song". Without a login, ordinary song requests open search. Disconnect Spotify removes the local token. Revoke access separately in Spotify account settings.

Windows DPAPI protects saved facts, routines and Spotify tokens in .runtime for your Windows account. The public client ID is stored separately. These integrations use direct commands and are excluded from direct cloud tool schemas.

## Cross-app tasks

Try "Open Chrome and Notepad, play After Hours by The Weeknd on Spotify, reduce Spotify volume to 25% and start a 30-minute timer."
Use the desktop Spotify client for the Windows app mixer. Remote Spotify devices are separate.
Use "then" between actions if speech recognition drops punctuation. Prefix an unusual request with "Agent" to request planning.

GWEN translates common sequences locally. For unfamiliar phrasing, the selected planner can propose steps from the request.
Online mode sends the request to the selected provider. The executor keeps the resulting desktop observations local.
The plan is limited to eight steps. Check the proposed titles, targets, numbers and order before approving.
Some actions such as settings changes ask again. Stop desktop task prevents later steps and does not reverse completed changes.
A running external call may finish before cancellation takes effect. The two-minute execution budget is checked between steps.
If verification fails, GWEN can recheck a window, wait for the mixer or Chrome, or ask before opening a missing focus target.
After other failures GWEN can propose a revised plan for approval. Sensitive commands including sending, deleting and arbitrary scripts are unavailable in a plan.

### Follow-ups and recovery

After verified Spotify playback, try "Reduce its volume to 20%" or "Pause it". After opening Notepad, try "Minimize it".
Voice, notch and chat share recent app and media targets for ten minutes. New chat and model switching clear them.
To open a saved project folder, first type "Remember that my coding project is C:\Projects\PlacementSheet" with a real local directory.
Then say "Open my coding project". GWEN asks before opening the folder in Explorer and checks for an Explorer window.
No IDE run is implied. Multiple saved paths need clarification.

Recovery is limited to two proposed revisions and the original execution budget. GWEN may suggest an alternate Spotify
launch, opening a missing app, moving a mixer step after playback, or continuing independent work. Every change requires review.
For unfamiliar failures the planner receives task categories, recognized app names, completed count and numbered options.
It cannot add arbitrary commands, change step arguments or replay completed steps. A skipped step remains incomplete.
Denying recovery stops the remaining work. Earlier effects stay in place.

## Desktop appearance

Use Ctrl+N for a new chat. The microphone is beside Send. The welcome screen includes Memories, Commands and the notch toggle. For a personal background, place a landscape WebP in `.runtime/skyline.webp` and restart GWEN. Sideways portrait files rotate counterclockwise. The bundled city image is the fallback. Personal wallpaper stays out of Git.


## Codex checkpoint

Screen vision remains experimental and off by default pending desktop acceptance. The active chat provider never receives window images through the chat route. The full roadmap and synchronization procedure are in AGENTS.md.

### Qwen vision account

Open **AI mode and models** and select **Groq Qwen 3.8 27B Vision**. The first selection prompts for your separate Groq vision account key in a masked field. GWEN encrypts it for this Windows account independently of the GPT-OSS key. Replace or forget it under **API keys** in the same menu.

Selecting vision preserves your chat model, history and screen vision toggle. In any online chat mode, approved window images go only to the configured Qwen vision account. Offline mode blocks cloud vision. Screen vision requires separate opt-in and approval of the window, question and destination for each capture.

### Structured-first screen understanding (Phase 4.1)

When you ask GWEN to inspect a window or read an error/controls, GWEN tries **Microsoft UFO UI Automation** first (zero screenshots, zero cloud calls, skipping password controls). If UI Automation is insufficient, GWEN can offer **local Windows WinRT OCR** in memory (zero cloud transmission, zero temp files) before ever falling back to opt-in **Groq Qwen Vision**. Full-display and multi-monitor captures have a separate opt-in gate (`.runtime/vision-display.enabled`, off by default) and block automatically if a private or sensitive window overlaps the selected display.

### Desktop & browser control (Phases 4.2 & 4.3)

`desktop_control.py` uses typed, allowlisted UI Automation actions (`invoke`, `select`, `set_value` with readback) before verified virtual-desktop coordinates, aborting on focus loss or moved windows and releasing held inputs on error/stop. `browser_control.py` extends the pinned Jarvis Chrome bridge with origin/redirect checks, CAPTCHA/login handoff, separate form-fill vs. approved submit, and structured YouTube search + playback (try *"open Chrome, search for Spring Boot tutorials and play the first video"* — zero screenshots, zero vision calls).

### Autonomous execution modes (Phase 4.4)

Open the chat menu (**…**) → **Execution mode** (or say *"switch to observe/assist/agent mode"*) to choose between **Observe** (read-only), **Assist** (review every individual action), and **Agent** (bounded approved plans up to 8 steps that still pause for consequential actions, out-of-scope targets, or recovery revisions). Use **Pause task** / **Resume task** in the chat menu or **Stop** to halt safely at any time. Try *"open Chrome, find Spring Boot documentation, summarize the relevant section and put the notes into a new Notepad document"* — verified via Chrome DOM with zero screenshots and zero vision calls.

### Developer & GitHub workflows (Phase 4.5)

With a saved project folder, try *"inspect my coding project"*, *"open my coding project in IntelliJ"* / *"VS Code"*, *"run Maven tests"* / *"run Gradle tests"*, *"git status"*, *"show git branch"*, *"show git diff"*, or *"show commit history"*. `dev_assistant.py` redacts credentials before summarizing Java/Spring diagnostics, uses strictly allowlisted `shell=False` build profiles, previews unified diffs with SHA-guarded rollback, and verifies disposable localhost Spring Boot services through Chrome DOM (zero screenshots). `github_workflow.py` scans for secrets before commits, requires approval for every commit/push, refuses diverged force-pushes, and confirms pushed SHAs with `git ls-remote`.

### Safety controls & emergency revoke (Phase 4.6)

Screen vision and full-display capture remain **off by default**. Whenever enabled, the chat status bar displays the exact scope and destination model. Everyday tasks (`close spotify`, `open notepad and chrome`, window actions, timers, volume, routines, compound plans, and IDE/project commands) execute immediately by default without confirmation dialogs; turn on **Confirm everyday actions** in the chat **…** menu if you want popups back. Confirmation remains on for high-stakes privacy/external-write operations (screen vision/OCR capture, form submissions, `git push`, build/dependency edits, forgetting memories, disconnecting Spotify, and consequential/out-of-scope steps). Press **`Ctrl+Alt+F12`** anywhere (or **`Ctrl+Shift+X`** inside GWEN, or **Revoke vision & stop** in the tray / chat menu) to immediately disable all capture flags, clear the observation cache, stop active tasks, discard late replies, and release held inputs. Capture opt-in also expires automatically on Windows sleep, lock, disconnect, or logoff, and log filtering strips image payloads, base64 blobs, and credentials before anything hits disk.

## Trying the Phase 4.7 local changes

Quit GWEN from the tray before relaunching. Try these commands in Assist or Agent mode.

- “Summarize this Chrome tab” summarizes selected text or visible page text locally. It needs one active tab and the Chrome bridge.
- “Summarize Spring Boot docs and save to Notepad” creates a new note.
- “Click the Find button in Notepad” needs a unique visible UI Automation button. No coordinate guessing.
- “Open my project in IntelliJ then run tests” uses the saved project. Only use build commands on projects you trust.
- “Fix my Spring Boot error” runs tests. The automatic repair currently handles a single unambiguous missing Java semicolon. GWEN shows the diff before editing and reruns tests after approval.

Observe allows inspection commands only. Screen OCR requires vision opt-in. Explicit all-display screenshot exports require the display setting and review. Clipboard access also requires review.

## Working toward a goal

After restarting from the tray, try these examples with the selected apps and project.

- Make sure Notepad is open and focus it.
- Make sure Chrome is open then summarize this tab and save it to a file.
- Show recent Git activity then save the report.
- Run Maven tests and if they fail open IntelliJ.
- Fix my Spring Boot error and save the report.

The last example handles a supported missing Java semicolon and asks before editing. New reports are local text files under .runtime/notes. GWEN returns the path and checks file contents. Use the goal prefix to request the goal runner explicitly. Unsupported goals can stop before any action. Existing direct commands and specialist workflows remain available.

## Unified memory foundation (Phase 4.8.5)

GWEN now maintains unified session, working, episodic, semantic, and project-scoped memory in `memory/` (documented in [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md)):

- **Full-session continuity**: Direct commands, tool-assisted replies, workflows, goals, and chat turns share one conversation lifecycle with rolling compression and provider-specific token budgets (`2400` tok online / `360` tok offline Qwen).
- **Project & diagnostic follow-ups**: After running Maven/Gradle tests, ask *"Which ones?"*, *"What is the second error?"*, *"Fix the second one"*, *"Run them again"*, *"Actually, use VS Code for this project"*, or *"Switch to `<project>` project"* with strict cross-project isolation.
- **Execution & page follow-ups**: Ask *"What did you just do?"*, *"What happened?"*, *"What did that page say?"*, or *"Where did you save it?"* — external page text is sanitized and tagged untrusted.
- **Privacy & encryption**: Persistent episodes, preferences, and project memories are stored in `.runtime/memory.db` as Windows DPAPI-encrypted `BLOB`s with in-memory FTS5 search (zero plaintext private indexes on disk). Secrets/passwords/API keys are rejected before storage. Raw chat history remains session-only by default, **New chat** clears session memory while keeping permanent preferences, and switching AI providers prevents silent cross-provider disclosure of prior chat turns.

## Phase 4.10

GWEN checks proposed actions against the request. Cloud plans with writes may require an extra review call to the configured provider. If review is unavailable, GWEN asks for clarification. Exact local shortcuts can still run offline. See [scope and benchmark results](PHASE_4_10.md).

## Phase 4.12

GWEN now tracks attempted actions across execution paths and checks dependencies before dispatch. Multi-step reliability remains experimental. See [PHASE_4_12.md](PHASE_4_12.md) for local results and reproduction steps.

## Phase 4.13

Native function proposals and bounded goal checks are available in the online general planner. Real provider performance remains unverified. See [PHASE_4_13.md](PHASE_4_13.md).


## Agent reliability review | 2026-12-29

Named Chrome tab switching checks the active tab after switching. For multiple matching titles, use a more specific name or an ordinal. Automatic system volume increases stop at 85% and leave higher levels unchanged.


## Informal commands

Try 'opn spotfy nd ply After Hrs', 'opn chorme nd notpad', 'dont close spotfy just make it silent', or 'chorme lo sound tagginchu'. For a session nickname, say 'when I say jukebox I mean Spotify', then 'open jukebox'. Clearing the session removes nicknames.

After opening Spotify, try 'make it 30', 'nah little more', then 'now do same for Chrome'. A little more or less means ten percentage points from the last verified set level. Automatic increases stop at 85%. References expire after ten minutes or an unrelated turn. Windows needs an audio session for the target app. Music complaints handled locally require a single playing, unmuted Spotify or VLC source.


## Windows, Chrome and workflow updates

Try 'show buttons in the active window', 'compare tabs Alpha and Beta about battery', 'switch to tab Guide and find installation' or 'suggest skills for study'. Use unique fragments from your open Chrome tab titles and keep the extension disabled for incognito. See [local implementation and limits](PHASE_4_14_20.md).
