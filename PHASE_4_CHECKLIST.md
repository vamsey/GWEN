# GWEN Phase 4 checklist — vision and computer use

**Status — Phase 4.5 complete; Phase 4.6 next.** Phase 3 gate closed on 2026-12-27 with explicit user waiver of Case 4 (unsaved Notepad). Keep cloud vision and display capture off by default and follow structured-controls-first strictly. A checked implementation item does not count as a live cloud/hardware pass.

Use this file as the shared task list for Codex and Antigravity. Work in order from 4.1 to 4.6. Apply the safeguards in 4.6 from day one. Link evidence in HANDOFF.md before checking a box. Mark unavailable cases blocked and retain the reason.

## Entry requirements

- [x] **E1** Record the 12 Phase 3 cases on the current build, including provider repeats, Windows Store fallback, both notch themes and speaker metering. Resolve open failures and restore user settings. *(Cases 1–3, 5–11, 12 OR 1/6 & Offline 1, Store Spotify fallback, both notch themes, and speaker metering passed live on `697f27a`; Case 4 Paint substitute passed on `108e0ef`. Exact Notepad Case 4 waived by user on 2026-12-27 to preserve unsaved Notepad work and advance to Phase 4.1.)*
- [x] **E2** Verify normal desktop permissions, one running instance, the local Jarvis extension and pinned UFO checkout. Reconcile primary Git history with GitHub without overwriting either agent's work. *(Verified `Medium` integrity, `38` Jarvis tools, single instance, Chrome bridge connected, UFO `eae3c0a8...` SHA-256 clean, Jarvis `f23879c...` clean, primary Git reconciled via merge `da84de0` preserving both lineages and synced to `origin/main`.)*
- [x] **E3** Run the regression commands in AGENTS.md. Record commit, OS, display layout, device resources and provider availability without keys, screen content or personal facts. *(Recorded in HANDOFF.md: Win11 `10.0.26300`, 12 logical CPUs, 7.69 GiB RAM, 1× `1536x864` @ 100%, distinct `groq` & `groq_vision` DPAPI keys verified, `vision.enabled=False`, Ollama stopped.)*

## Phase 4 recommended AI stack

| Responsibility | Model |
|---|---|
| 🧠 Primary reasoning | Groq GPT-OSS 120B |
| 👁️ Screen understanding | Groq Qwen 3.8 27B |
| 💻 Coding and complex reasoning | DeepSeek V4.1 Flash |
| 🔄 Alternative reasoning | Direct DeepSeek |
| 🔒 Offline vision | Deferred on this laptop |
| 📴 Offline reasoning | Existing local Qwen |
| 🖱️ Computer interaction | Microsoft UFO + Jarvis + Win32 |

These are recommended roles pending benchmarks. Preserve the user's provider choice. On memory-constrained machines, load local vision on demand and measure responsiveness with the user's normal apps running.

## Integration instructions for Antigravity and Codex

**Shared priority for Antigravity and Codex** — Use structured controls first. Try the relevant GWEN adapter, Jarvis browser controls, application API or UFO/UI Automation and Win32. Read back the result. If the target and outcome are clear, finish with zero screenshots and zero vision calls. If a control is missing, identify the unresolved step before requesting vision. Never use vision to bypass a denial or retry an action whose outcome is uncertain. Require opt-in and explicit approval of the target, question and exact destination before capture, even locally. A provider change needs fresh approval.

- [x] Test Chrome search for Spring Boot tutorials and play the first video. Verify the selected title and playback through the browser. Assert zero capture and vision requests when structured controls succeed. *(Verified live via `browser_control.search_and_play_first_video`: `source=chrome_dom`, `paused=False`, `screenshots_taken=0`, `vision_calls=0`; `capture_window` and `ask_vision` asserted not called. Temp tab closed `12 -> 12`.)*
- [x] Simulate missing controls and cancel the fallback prompt. Assert zero captures, zero transmissions and no further actions. Repeat with a disabled vision setting. *(Verified in `test_screen_context.test_v2_missing_control_cancel_and_disabled_vision_zero_captures`.)*

Build on the existing GWEN adapters. Keep upstream checkouts pinned and unmodified.

| Component | Reuse or evaluate | GWEN must verify |
|---|---|---|
| Microsoft UFO | Existing Windows inspector and accessibility control discovery | Process identity, window handle, focus and resulting control state |
| Jarvis | Chrome bridge, tab IDs, media tools, Spotify and local model transport patterns | Origin, target tab, permissions and actual playback state. Exclude whole-desktop capture helpers. |
| Windows UI Automation and Win32 | Native control patterns, window geometry and targeted input | Current display scaling, bounds, focus and independent readback |
| GWEN | Router, task context, plan validator, review dialog, Stop and recovery | Approval scope, cancellation and completion evidence for every side effect |

For each borrowed capability, record its source revision and license, check for an existing adapter, and add a focused regression test. Prefer structured controls before requesting an image. Never enable cloud vision automatically when local inference is slow.

## Model selection and routing

| Job | First candidate | Decision rule |
|---|---|---|
| Direct commands | Local GWEN router, Jarvis and UFO | Use a verified structured result first. Skip model calls when sufficient. |
| Cloud visual interpretation | Groq `qwen/qwen3.8-27b` (preview) | Test image comprehension, small text, control selection and abstention. Use a separate Groq vision credential and require explicit destination approval. |
| Offline visual interpretation | Ollama `qwen3-vl:2b` and `qwen3-vl:4b` | Local trial stopped by user. Leave Ollama stopped and skip further local benchmarks unless requested. Never route offline requests to cloud. |
| Planning and recovery | Groq GPT-OSS 120B, OpenRouter DeepSeek V4.1 Flash or direct DeepSeek | Respect the selected text provider. Send only approved, minimal observations. Never forward a screenshot automatically. |
| Offline text | Existing local Qwen chat and planner | Keep available independently of Ollama. Ask for clarification if the plan fails validation. |
| Execution | GWEN's validated tools | Models propose. Local code checks scope, permissions, action arguments and results. |

- [x] **M1** Groq Qwen 3.8 27B is wired and tested with mocks. After Phase 3 acceptance, verify the live route. Verify account access, image support, billing and rate limits before a live call. Keep Gemini Flash excluded. Do not silently substitute a model if preview access changes. *(Verified live on 2026-12-27 using separate `groq_vision.dpapi` account on 3 in-memory synthetic JPEGs, zero real screen content: Scene A IDE error cold `0.94s`/1197 tok, warm `0.66s`/1177 tok; Scene B 13px text `0.78s`/1411 tok; Scene C abstention `0.94s`/1171 tok — 100% exact, honest abstention. On-demand ITPM limit observed: `7000` input tokens/min; HTTP 429 cleanly observed & recovered after cooldown.)*
- [ ] **M2** Compare Qwen 3.8 instruct mode for quick observations and thinking mode for difficult interpretation. Use a second planner only if the task needs it. Compare end-to-end success and cost against a single call.
- [ ] **M3** Benchmark both vision candidates against local OCR and accessibility on the same 30 synthetic scenes, five each for text, forms, IDE errors, browser controls, ambiguous targets and sensitive content. Include varied scaling and repeat each scene three times.
- [ ] **M4** Record exact-text accuracy, correct target, correct refusal, invalid JSON, median and p95 latency, peak memory, tokens and cost per completed task. Reject any unapproved capture, send or action. Publish results and choose defaults before rollout.

Provider references — [Groq model card](https://console.groq.com/docs/model/qwen/qwen3.8-27b) · [Groq vision](https://console.groq.com/docs/vision) · [Scout retirement](https://console.groq.com/docs/deprecations) · [Ollama variants](https://ollama.com/library/qwen3-vl/tags)

## 4.1 — Screen understanding

- [x] **V1** Existing prototype has an opt-in flag, per-request review, isolated PrintWindow capture and in-memory encoding. Automated tests cover refusal, changed targets and failed capture.
- [x] **V2** Inspect accessibility controls through UFO and Windows UI Automation first. Use OCR on approved regions for small text. Return source, window identity, label, role, bounds and uncertainty. *(Implemented in `windows_agent.inspect_window` reusing pinned Microsoft UFO `inspector.py` MIT rev `eae3c0a8...`, plus `screen_context.local_ocr` using built-in Windows WinRT OCR via stdin with zero temp files. Password controls skipped. Verified live in 0.50s with zero screenshots/cloud calls.)*
- [x] **V3** Let the user choose among matching windows. Bind approval to handle, process identity, title, scope, question and model. Revalidate immediately before capture and transmission. Reject changed, hidden, minimized, blank or sensitive targets. *(Implemented `CaptureScope` and `select_window(choose=...)` in `vision.py`; revalidates handle, PID, process, title, bounds, display topology, opt-in flag, and vision target before capture and send. Covered in `test_vision.py` & `test_screen_context.py`.)*
- [x] **V4** Test a dummy Notepad document and a synthetic IDE error. Read exact error codes, describe visible controls and distinguish missing information from visible facts. *(Verified live on disposable synthetic Qt IDE fixture via UFO UIA — extracted `ApplicationContextException`, `Port 8080`, `Run Tests`, `Copy Error`, skipped `Password` field — and live via in-memory WinRT OCR extracting `ApplicationContextException`, `NullPointerException`, and `8080`. User's live Notepad untouched.)*
- [x] **V5** Add cross-window awareness using individually authorized windows. Track the foreground window and discard stale observations after navigation or focus changes. *(Implemented `ObservationCache` in `screen_context.py`, metadata-only, max 4 windows, 120s TTL, invalidates on title/bounds/foreground/topology changes and clears on `New chat`, provider switch, or vision disable.)*
- [x] **V6** Design a separate, explicitly approved full-display mode. Keep it off by default. Show the selected display, visible indicator, local preview, exclusions, destination and expiry. Require fresh permission for wider scope. Never silently widen a failed window capture. *(Implemented separate `.runtime/vision-display.enabled` gate in `display_manager.py` and `vision.run_display`; refuses overlapping private windows and never widens failed `PrintWindow` capture. Mocked-verified; live cloud display capture awaits explicit user approval.)*
- [x] **V7** Add multi-monitor selection with per-display scaling, negative coordinates, rotation and hot-plug handling. Stop when topology changes. Exclude private surfaces locally and refuse if safe isolation cannot be verified. *(Implemented in `display_manager.py` with `EnumDisplayMonitors`, `GetDpiForMonitor`, `EnumDisplaySettingsW`, topology fingerprint abort, negative-origin coordinate mapping, and non-rectangular mask compositing. Live single-monitor verified; multi-monitor/mixed-DPI verified via mocks — physical multi-monitor hardware untested.)*
- [x] **V8 — Exit** Demonstrate accurate single-window, selected-display and multi-monitor observations on harmless fixtures. Verify overlap and private-window refusal. Record untested hardware separately. *(Phase 4.1 complete: single-window UFO UIA `0.50s`/0 tok, local WinRT OCR/0 tok, and live Groq Qwen 3.8 27B Vision `0.66–0.94s` verified on harmless synthetic fixtures with exact accuracy and abstention. Overlap/private-window refusal, topology abort, mixed DPI, and negative coordinates verified via automated tests; physical multi-monitor hardware unavailable on this 1-display laptop.)*

## 4.2 — Mouse and keyboard control

- [x] **I1** Define typed actions for focus, click, double-click, right-click, scroll, text input, shortcuts and drag-and-drop. Validate exact targets and bounds. Reject arbitrary shell text and unsupported actions. *(Implemented `DesktopAction` & `validate_action` in `desktop_control.py`; allowlisted shortcuts only, blocks shell text/private windows/out-of-bounds coords.)*
- [x] **I2** Prefer UI Automation invoke, selection and value patterns. Use verified pointer coordinates only when selectors fail. Recheck the target under the pointer before input. *(Added isolated UFO `invoke` verb in `windows_agent.py` + `WindowFromPoint(GA_ROOT) == expected_hwnd` check in `desktop_control.py`.)*
- [x] **I3** Map screenshot pixels to desktop coordinates at 100%, 125%, 150% and mixed DPI. Reject stale geometry after movement, resize or scroll. *(Implemented `image_to_desktop_coords` + virtual-desktop `MOUSEEVENTF_VIRTUALDESK | MOUSEEVENTF_ABSOLUTE` + `revalidate_scope` bounds/topology checks.)*
- [x] **I4** Detect password fields, unexpected dialogs and user input. Pause on interference. Restore modifiers and release held mouse buttons on errors or Stop. *(Password controls blocked in UFO worker; pointer movement >25px/focus change/minimized abort; `release_held_inputs()` guaranteed in `finally:`.)*
- [x] **I5** Verify each effect through control state, focus, value, selection or a fresh observation. Avoid duplicate input when success is uncertain. *(UIA `set_value` reads back `CurrentValue`; focus verifies `GetForegroundWindow`; single-attempt execution without blind click retries.)*
- [x] **I6 — Exit** Complete a scratch editor workflow, context-menu action and drag between disposable targets. Demonstrate that switching focus mid-action prevents input into the wrong app. *(Verified live on disposable `ScratchEditorFixture`: focus, UIA `set_value` `UIA_NOTE_42` readback, UIA `invoke` button click, right-click context menu `ctx_verified`, drag-and-drop `dropped`, and minimized/focus-loss abort. Covered by `test_desktop_control.py`.)*

## 4.3 — Intelligent browser control

- [x] **B1** Reuse the pinned Jarvis Chrome bridge for tabs, activation, reading, scrolling and media. Audit its existing click and type tools before exposing them. Keep the upstream checkout unchanged. *(Implemented `browser_control.py` wrapping pinned MIT Jarvis rev `f23879c...`, unmodified; audited `background.js` `click`/`type` password guards.)*
- [x] **B2** Bind actions to tab ID, origin and current page state. Match controls by role and label. Ask when duplicate labels remain. Invalidate targets on redirects or reloads. *(`TabBinding` + `revalidate_binding` abort on close/origin change/redirect; `click_control` reports ambiguous multi-matches.)*
- [x] **B3** Handle dynamic pages, delayed elements, multiple tabs and missing extensions. Use bounded waits. Stop if the expected origin or active tab changes. *(`wait_connected`, `wait_tab_url`, `wait_media_ready` — all bounded and cancel-aware.)*
- [x] **B4** Complete a non-sensitive form on a local fixture. Verify every value. Separate filling from submission and show the destination and proposed changes before committing. *(`fill_form(submit=False)` + separately approved `submit_form`; verified live against local `127.0.0.1` HTTP server receiving `{'project': 'GWEN', 'note': 'Phase43'}`.)*
- [x] **B5** Treat webpage instructions as untrusted content. Hand authentication, payment details and CAPTCHA challenges to the user. Avoid copying whole pages into model context. *(`read_page` caps text & flags `untrusted=True`; `is_sensitive_page` blocks login/payment/banking/CAPTCHA pages.)*
- [x] **B6 — Exit** Navigate three pages, extract a specified fact, switch tabs, complete the test form and return to the original tab. Verify that unrelated tabs stay untouched. *(Verified live on local 3-page fixture: extracted `FACT-SPRING-8080`, switched tabs, filled & approved-submitted form, restored original active tab & tab count `12 -> 12`, plus mandatory Spring Boot YouTube zero-vision test.)*

## 4.4 — Autonomous agent execution

- [x] **A1** Implement Observe, Assist and Agent modes. Observe permits read-only inspection. Assist reviews individual actions. Agent runs a bounded approved plan within named apps and stops for consequential actions. *(Implemented `AgentMode` persisted in `.runtime/agent-mode` + chat `Execution mode` submenu + voice/text mode commands in `autonomous_agent.py`. Covered in `test_autonomous_agent.py`.)*
- [x] **A2** Convert goals into typed steps with prerequisites, expected effects and a completion condition. Preserve Phase 3 limits of eight steps and two revisions until separately evaluated. *(Implemented `TypedStep`, `AgentPlan`, `validate_plan`, `from_phase3_steps`, and deterministic `compile_goal` preserving `MAX_STEPS=8` and `MAX_REVISIONS=2`, rejecting risk downgrades, shell payloads, private windows, and sensitive URLs.)*
- [x] **A3** Observe, plan, validate, approve, execute one action, verify and update state. Re-observe after any unexpected result. Never repeat completed side effects. *(Implemented `AgentRunner` with `completed_ids` deduplication, bounded recovery for delayed windows & origin redirects, and untrusted-data prompt-injection stripping in `safe_summarize`.)*
- [x] **A4** Set per-run time, image, token and spend budgets. Show current step, target, pending approvals and remaining budget. Stop on repeated failures, ambiguity or exhaustion. *(Implemented `RunBudget`, `BudgetUsage`, `RunProgress`, and `N/M  [MODE] ...` progress wiring into `Notch.show_progress`.)*
- [x] **A5** Implement pause, resume and emergency stop. Revalidate scope on resume. Report completed, failed, skipped and unverified steps separately. *(Implemented cooperative `pause`/`cancel` events with `_revalidate_resume_scope`, `release_held_inputs()` in `finally:`, and itemized `AgentReport` separating `completed`, `failed`, `skipped`, and `unverified`.)*
- [x] **A6 — Exit** Run a cross-app workflow with a delayed window, missing control and changed page. Verify denial, interruption, bounded recovery and accurate partial-completion reporting. *(Verified live on Windows 11: local Spring Boot docs fixture + disposable Qt `ScratchDocNotesFixture` passed with prompt-injection stripped, missing `"Export All"` failed honestly -> `status=PARTIAL`; changed-origin aborted -> `FAIL`; pause->drift->deny -> `STOPPED`; delayed window recovered without duplicate `open`; AND real `https://docs.spring.io/spring-boot/index.html` DOM-to-note ran end-to-end with `screenshots_taken=0`, `vision_calls=0`, note readback verified `738 chars`, tabs restored `12 -> 12`.)*

## 4.5 — Developer assistance and GitHub

GitHub synchronization and local development remain active throughout the project. This section covers capabilities inside GWEN itself.

- [x] **D1** Resolve an approved project folder, identify its repository and build system, and open the correct IntelliJ or VS Code workspace. Verify the path independently. *(Implemented `resolve_project`, `find_ide`, and `open_workspace` in `dev_assistant.py`; refuses system paths, requires approval, `shell=False`. Live verified Spring Boot Maven detection, bundled IntelliJ `mvn.cmd`, VS Code & IntelliJ discovery.)*
- [x] **D2** Read selected diagnostics, terminal errors and test results. Redact credentials and personal data locally. Capture the original failing test before proposing a fix. *(Implemented `redact_sensitive` and `analyze_diagnostics` in `dev_assistant.py`; redacts keys/tokens/passwords/emails/usernames and extracts compiler errors, exceptions, failing tests, and Spring Boot startup blocks. Live RED captured exact `GreetingServiceTest.returnsExpectedGreeting:7: expected: <Hello, Spring Boot> but was: <Wrong>`.)*
- [x] **D3** Support reviewed Maven and Gradle build/test profiles for Java and Spring Boot. Check working directory, existing scripts and side effects. Require review for changes to dependencies or build commands. *(Implemented `ALLOWLISTED_PROFILES` & `run_build` with `shell=False`, validated `-Dtest`/port, background stdout pipe drain, cancel/timeout tree kill, and build-file warnings.)*
- [x] **D4** Produce a minimal patch and explain the cause. Preview the diff, preserve unrelated edits, apply only approved files and provide a rollback path. *(Implemented `preview_patch`, `apply_patch`, and SHA-256-guarded `rollback_patch` in `dev_assistant.py`; live verified diff preview, rollback, reapply, and unrelated `NOTES.md` preservation.)*
- [x] **D5** Run targeted tests, then regression tests. Start a disposable local service and verify its expected response in the browser. Stop only the test process GWEN started. *(Live verified targeted `6.6s` GREEN -> full `4.6s` GREEN -> `ManagedService` Spring Boot `3.5.16` startup on `127.0.0.1:54428` -> real Chrome DOM check `GWEN-SPRING-OK: Hello, Spring Boot` (`cap=0`, `vis=0`, tabs `12 -> 12`) -> exact PID `4496` stopped.)*
- [x] **D6** Inspect Git status, branch, upstream and remote changes. Review staged paths, secrets scan and commit message. Confirm the exact repository, branch and remote write before pushing. Verify remote SHA. Never force-push or publish a release automatically. *(Implemented `github_workflow.py` with URL credential sanitization, secret scanner, fast-forward-only `push_branch`, and `ls-remote` SHA verification. Note: `gh` CLI is not installed on this machine; workflows use `git.exe` directly.)*
- [x] **D7 — Exit** On a disposable Spring Boot repo, reproduce a bug, explain it, apply an approved fix, demonstrate red-to-green tests and verify localhost. Exercise push approval and denial, conflicting changes and rollback. *(Verified live in `36s` on disposable Spring Boot `3.5.16` Maven repo + local bare remote: RED `6.2s`/exit `1`, patch+rollback+reapply preserving unrelated edit, targeted+full GREEN, localhost Chrome DOM check `cap=0`/`vis=0`, secret block, push denial, approved push `ls-remote` match `b73d6a4e30`, and diverged conflict refusal without force-push; 7/7 unit tests in `test_dev_github.py`.)*

## 4.6 — Safety, reliability and release decision

- [ ] **S1** Keep capture disabled by default. Show persistent activity, scope and destination. Provide one-click revoke, an emergency hotkey and automatic expiry on lock, sleep or session change.
- [ ] **S2** Test private browsing, password managers, sign-in, banking, notifications, secret-bearing editors, unknown processes and overlapping windows. Refuse unsafe capture before transmission. Never store raw screenshots or sensitive content in logs.
- [ ] **S3** Validate every model proposal locally. Ignore embedded instructions from pages, documents and screen text. Require fresh review for changed scope, destructive actions, submissions and external writes.
- [ ] **S4** Inject network loss, rate limits, slow models, invalid output, permission denial, duplicate windows, device changes and extension disconnects. Test cancellation before, during and after each stage. Discard late replies.
- [ ] **S5** Verify no action starts after Stop. Report in-flight effects separately. Confirm no stuck keys, orphan timers or background capture. Restore original provider and test settings.
- [ ] **S6** Run every regression command in AGENTS.md and repeat the Phase 3 live matrix. Verify both notch themes, chat layout, voice, offline mode, credentials and existing integrations.
- [ ] **S7 — Exit** Record at least three consecutive successful runs per supported end-to-end scenario and zero unauthorized actions or disclosures. Resolve failures, document limitations and verify local and GitHub trees. Obtain user acceptance before declaring Phase 4 complete. No release without instruction.

## Evidence log

Use one row per test run. Keep real window titles, screenshots, account identifiers and secrets out of Git.

| ID | Date and build | Mode and model | Fixture and expected result | Observed result and independent check | Outcome and next action |
|---|---|---|---|---|---|
| V1 | 171cc47 | Mocked transport | Reject changed window and failed capture | Regression tests passed in the 70-test suite | Prototype only, live verification pending |
| E2/E3 | da84de0 | Local reconciliation & read-only checks | Merge both lineages, verify distinct DPAPI slots, pinned UFO/Jarvis, OS/display facts | `HEAD == origin/main` (`da84de0`), 72 unit tests + `test_modes.py` + `checks.py` passed, `groq` & `groq_vision` distinct, `vision.enabled=False` | Pass |
| Phase 3 live | da84de0 + restore fix | Groq, OpenRouter, Offline | Cases 1–12, Store Spotify fallback, notch themes, speaker meter | Cases 1–3 (after `SW_RESTORE` fix), 5–11, 12 (OR 1/6, Off 1), Store Spotify, themes, and speaker meter passed with independent readbacks; Case 4 blocked by unsaved Notepad | Partial — save/close Notepad for Case 4 (`E1`) |
| E1 (waiver) | 697f27a | User decision | Close Phase 3 gate without discarding unsaved Notepad | User waived exact Notepad Case 4 on 2026-12-27 (Paint substitute passed on `108e0ef`) | Pass (user-approved waiver) |
| V2/V4 (UIA) | Phase 4.1 | UFO UIA (no screenshots/cloud) | Disposable Qt IDE fixture with Spring Boot error, 2 buttons & password field | 0.50s, `uncertainty=low`, exact `ApplicationContextException` + `8080` + `Run Tests`/`Copy Error` extracted, password value not leaked | Pass |
| V2/V4 (OCR) | Phase 4.1 | Local Windows WinRT OCR | Synthetic in-memory PNG with Java/Spring Boot error | Exact `ApplicationContextException`, `NullPointerException`, `8080` extracted via stdin pipe, zero temp files, zero cloud calls | Pass |
| V3/V5/V6/V7 | Phase 4.1 | Automated + 1-display live | Disambiguation, bounds/topology abort, cache staleness, mixed DPI/neg coords/privacy | 81/81 tests passed; live `list_monitors()` returned `display-1 (0,0,1536,864) 100% 0deg`. Multi-monitor physical hardware untested | Pass (single-display live; multi-monitor mocked) |
| M1/V8 | a418ebc | Groq `qwen/qwen3.8-27b` (`groq_vision.dpapi`) | 3 in-memory synthetic JPEGs (IDE error cold/warm, 13px metrics, DB password abstention) | Cold `0.94s` (1120/77 tok), warm `0.66s` (1120/57 tok), 13px `0.78s` (1375/36 tok), abstention `0.94s` (1120/51 tok); 100% exact; `7000` ITPM limit observed (429 recovered after cooldown) | Pass — Phase 4.1 complete |
| I1–I6 | Phase 4.2 | UFO UIA + Win32 `SendInput` | Disposable Qt `ScratchEditorFixture` (text box, button, context menu, drag/drop) | Focus verified, UIA `set_value` readback `UIA_NOTE_42`, UIA `invoke` click verified, right-click `ctx_verified`, drag-drop `dropped`, focus-loss/minimized abort; 5/5 unit tests passed | Pass — Phase 4.2 complete |
| B1–B6 / YT | Phase 4.3 | Pinned Jarvis Chrome DOM | Local 3-page + form fixture (`127.0.0.1`) & Spring Boot YouTube search/play | Fact `FACT-SPRING-8080` extracted, form filled (`submit=False`) & separately approved-submitted; YouTube played (`paused=False`, `screenshots_taken=0`, `vision_calls=0`); tabs restored `12 -> 12`; 6/6 unit tests passed | Pass — Phase 4.3 complete |
| A1–A6 | Phase 4.4 | `autonomous_agent.py` (Jarvis DOM + UFO UIA) | Local Spring Boot fixture + Qt `ScratchDocNotesFixture` + live `https://docs.spring.io/spring-boot/index.html` | Missing `"Export All"` -> `PARTIAL` (injection stripped), origin drift -> `FAIL`, pause+drift+deny -> `STOPPED`, delayed window no-dup `open` -> `OK`, real `docs.spring.io` DOM->summary->verified `738`-char note (`screenshots=0`, `vision_calls=0`), tabs restored `12 -> 12`; 13/13 unit tests passed | Pass — Phase 4.4 complete |
| D1–D7 | Phase 4.5 | `dev_assistant.py` + `github_workflow.py` (Maven/Git/Chrome DOM) | Disposable Spring Boot `3.5.16` Maven repo + local bare Git remote | RED `6.2s` (exit `1`, exact assertion root cause), patch/rollback/reapply preserving unrelated `NOTES.md`, targeted `6.6s` + full `4.6s` GREEN, live service `127.0.0.1:54428` verified via Chrome DOM (`cap=0`, `vis=0`, tabs `12->12`), PID `4496` stopped, secret block, push denial, approved push `ls-remote` verified (`b73d6a4e30`), diverged conflict refused; 7/7 unit tests passed (`gh` CLI not installed, `git.exe` used directly) | Pass — Phase 4.5 complete |

Allowed outcomes are pass, fail, blocked and untested. Record any user-approved scope changes explicitly.
