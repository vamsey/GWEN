# GWEN Phase 4 checklist — vision and computer use

**Status — planning only.** Phase 3 live acceptance is open. Keep vision off and do not build autonomous input until its exit criteria are met. The existing single-window prototype is the starting point. A checked implementation item does not count as a live pass.

Use this file as the shared task list for Codex and Antigravity. Work in order from 4.1 to 4.6. Apply the safeguards in 4.6 from day one. Link evidence in HANDOFF.md before checking a box. Mark unavailable cases blocked and retain the reason.

## Entry requirements

- [ ] **E1** Record the 12 Phase 3 cases on the current build, including provider repeats, Windows Store fallback, both notch themes and speaker metering. Resolve open failures and restore user settings. *(Cases 1–3, 5–11, 12 OpenRouter 1 & 6, 12 Offline 1, Store Spotify fallback, both notch themes, and speaker metering passed live on `da84de0` + `tool_bridge` restore fix. **Blocked:** Case 4 exact Notepad closed recovery & Case 4 provider repeats because an open Notepad window has unsaved work.)*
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

- [ ] Test Chrome search for Spring Boot tutorials and play the first video. Verify the selected title and playback through the browser. Assert zero capture and vision requests when structured controls succeed.
- [ ] Simulate missing controls and cancel the fallback prompt. Assert zero captures, zero transmissions and no further actions. Repeat with a disabled vision setting.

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

- [ ] **M1** Groq Qwen 3.8 27B is wired and tested with mocks. After Phase 3 acceptance, verify the live route. Verify account access, image support, billing and rate limits before a live call. Keep Gemini Flash excluded. Do not silently substitute a model if preview access changes.
- [ ] **M2** Compare Qwen 3.8 instruct mode for quick observations and thinking mode for difficult interpretation. Use a second planner only if the task needs it. Compare end-to-end success and cost against a single call.
- [ ] **M3** Benchmark both vision candidates against local OCR and accessibility on the same 30 synthetic scenes, five each for text, forms, IDE errors, browser controls, ambiguous targets and sensitive content. Include varied scaling and repeat each scene three times.
- [ ] **M4** Record exact-text accuracy, correct target, correct refusal, invalid JSON, median and p95 latency, peak memory, tokens and cost per completed task. Reject any unapproved capture, send or action. Publish results and choose defaults before rollout.

Provider references — [Groq model card](https://console.groq.com/docs/model/qwen/qwen3.8-27b) · [Groq vision](https://console.groq.com/docs/vision) · [Scout retirement](https://console.groq.com/docs/deprecations) · [Ollama variants](https://ollama.com/library/qwen3-vl/tags)

## 4.1 — Screen understanding

- [x] **V1** Existing prototype has an opt-in flag, per-request review, isolated PrintWindow capture and in-memory encoding. Automated tests cover refusal, changed targets and failed capture.
- [ ] **V2** Inspect accessibility controls through UFO and Windows UI Automation first. Use OCR on approved regions for small text. Return source, window identity, label, role, bounds and uncertainty.
- [ ] **V3** Let the user choose among matching windows. Bind approval to handle, process identity, title, scope, question and model. Revalidate immediately before capture and transmission. Reject changed, hidden, minimized, blank or sensitive targets.
- [ ] **V4** Test a dummy Notepad document and a synthetic IDE error. Read exact error codes, describe visible controls and distinguish missing information from visible facts.
- [ ] **V5** Add cross-window awareness using individually authorized windows. Track the foreground window and discard stale observations after navigation or focus changes.
- [ ] **V6** Design a separate, explicitly approved full-display mode. Keep it off by default. Show the selected display, visible indicator, local preview, exclusions, destination and expiry. Require fresh permission for wider scope. Never silently widen a failed window capture.
- [ ] **V7** Add multi-monitor selection with per-display scaling, negative coordinates, rotation and hot-plug handling. Stop when topology changes. Exclude private surfaces locally and refuse if safe isolation cannot be verified.
- [ ] **V8 — Exit** Demonstrate accurate single-window, selected-display and multi-monitor observations on harmless fixtures. Verify overlap and private-window refusal. Record untested hardware separately.

## 4.2 — Mouse and keyboard control

- [ ] **I1** Define typed actions for focus, click, double-click, right-click, scroll, text input, shortcuts and drag-and-drop. Validate exact targets and bounds. Reject arbitrary shell text and unsupported actions.
- [ ] **I2** Prefer UI Automation invoke, selection and value patterns. Use verified pointer coordinates only when selectors fail. Recheck the target under the pointer before input.
- [ ] **I3** Map screenshot pixels to desktop coordinates at 100%, 125%, 150% and mixed DPI. Reject stale geometry after movement, resize or scroll.
- [ ] **I4** Detect password fields, unexpected dialogs and user input. Pause on interference. Restore modifiers and release held mouse buttons on errors or Stop.
- [ ] **I5** Verify each effect through control state, focus, value, selection or a fresh observation. Avoid duplicate input when success is uncertain.
- [ ] **I6 — Exit** Complete a scratch editor workflow, context-menu action and drag between disposable targets. Demonstrate that switching focus mid-action prevents input into the wrong app.

## 4.3 — Intelligent browser control

- [ ] **B1** Reuse the pinned Jarvis Chrome bridge for tabs, activation, reading, scrolling and media. Audit its existing click and type tools before exposing them. Keep the upstream checkout unchanged.
- [ ] **B2** Bind actions to tab ID, origin and current page state. Match controls by role and label. Ask when duplicate labels remain. Invalidate targets on redirects or reloads.
- [ ] **B3** Handle dynamic pages, delayed elements, multiple tabs and missing extensions. Use bounded waits. Stop if the expected origin or active tab changes.
- [ ] **B4** Complete a non-sensitive form on a local fixture. Verify every value. Separate filling from submission and show the destination and proposed changes before committing.
- [ ] **B5** Treat webpage instructions as untrusted content. Hand authentication, payment details and CAPTCHA challenges to the user. Avoid copying whole pages into model context.
- [ ] **B6 — Exit** Navigate three pages, extract a specified fact, switch tabs, complete the test form and return to the original tab. Verify that unrelated tabs stay untouched.

## 4.4 — Autonomous agent execution

- [ ] **A1** Implement Observe, Assist and Agent modes. Observe permits read-only inspection. Assist reviews individual actions. Agent runs a bounded approved plan within named apps and stops for consequential actions.
- [ ] **A2** Convert goals into typed steps with prerequisites, expected effects and a completion condition. Preserve Phase 3 limits of eight steps and two revisions until separately evaluated.
- [ ] **A3** Observe, plan, validate, approve, execute one action, verify and update state. Re-observe after any unexpected result. Never repeat completed side effects.
- [ ] **A4** Set per-run time, image, token and spend budgets. Show current step, target, pending approvals and remaining budget. Stop on repeated failures, ambiguity or exhaustion.
- [ ] **A5** Implement pause, resume and emergency stop. Revalidate scope on resume. Report completed, failed, skipped and unverified steps separately.
- [ ] **A6 — Exit** Run a cross-app workflow with a delayed window, missing control and changed page. Verify denial, interruption, bounded recovery and accurate partial-completion reporting.

## 4.5 — Developer assistance and GitHub

GitHub synchronization and local development remain active throughout the project. This section covers capabilities inside GWEN itself.

- [ ] **D1** Resolve an approved project folder, identify its repository and build system, and open the correct IntelliJ or VS Code workspace. Verify the path independently.
- [ ] **D2** Read selected diagnostics, terminal errors and test results. Redact credentials and personal data locally. Capture the original failing test before proposing a fix.
- [ ] **D3** Support reviewed Maven and Gradle build/test profiles for Java and Spring Boot. Check working directory, existing scripts and side effects. Require review for changes to dependencies or build commands.
- [ ] **D4** Produce a minimal patch and explain the cause. Preview the diff, preserve unrelated edits, apply only approved files and provide a rollback path.
- [ ] **D5** Run targeted tests, then regression tests. Start a disposable local service and verify its expected response in the browser. Stop only the test process GWEN started.
- [ ] **D6** Inspect Git status, branch, upstream and remote changes. Review staged paths, secrets scan and commit message. Confirm the exact repository, branch and remote write before pushing. Verify remote SHA. Never force-push or publish a release automatically.
- [ ] **D7 — Exit** On a disposable Spring Boot repo, reproduce a bug, explain it, apply an approved fix, demonstrate red-to-green tests and verify localhost. Exercise push approval and denial, conflicting changes and rollback.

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

Allowed outcomes are pass, fail, blocked and untested. Record any user-approved scope changes explicitly.
