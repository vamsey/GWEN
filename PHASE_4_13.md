# Phase 4.13 | Native planning and verified continuation

Local implementation on top of the uncommitted Phase 4.12 workspace. Production model accuracy remains unmeasured.

## Reuse

The exact source revisions and MIT notices are in [THIRD_PARTY_AGENT_NOTICES.md](THIRD_PARTY_AGENT_NOTICES.md). No external runtime, upstream OAuth credential, Python execution tool or telemetry was added.

- Hermes Agent inspired the model and tool exchange. The native decoder adapts its canonical JSON duplicate detection, rejecting ambiguous batches to preserve branch references.
- OpenHands contributed the repeated and alternating action/observation checks. GWEN uses its own local event records, checkpoint store and side-effect ledger. The detector compares projected evidence and may conservatively stop on identical private observations.
- Browser Use contributed recursive empty delivery detection. GWEN retains the Jarvis Chrome bridge. A verified active playback target or page read now binds later reads in the same run. A changed tab, window or URL stops the read. Existing sensitivity checks remain in force.

## Execution contract

Online general planning sends up to 20 mode-filtered function definitions. Native calls are proposals. Numbered dependencies become a local graph and receive schema checks, intent review, mode checks and existing approvals. Unsupported tool transport can fall back to the older JSON protocol. Exact shortcuts, private routes, specialist planners and checkpoint resume retain their own behavior.

Actions execute serially. A fresh native batch triggers goal evaluation at its boundary, even when the final conditional action was skipped. Each step records local evidence. Evaluation uses the request, refreshed environment, recent controls and project test context where available, and bounded events. Raw screen, page and command output stay local. Follow-up proposals use structured JSON and pass validation and independent effect review. The existing budget allows at most eight actions and two revisions. A second review can exhaust the token budget. An interrupted check preserves partial status. This is batch-level reasoning, not a separate model round trip for every action. The model may still misinterpret the original request.

## Offline checks

206 focused tests passed, including native transport, malformed calls, budget interruption, branch outcomes, inactive branch protection, continuation, Observe mode and browser drift. Reproduce from the workspace in PowerShell.

~~~powershell
$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python.exe -m unittest test_phase411_fixes test_interpretation test_phase412 test_hardening test_semantic_intent test_goal_graph test_goals test_observation test_desktop_control test_browser_control test_autonomous_agent test_reasoning_agent test_phase3 test_bridge test_agent_tasks test_hygiene test_phase413 test_workflows.WorkflowTests.test_active_tab_local_summary test_general_reasoner.GeneralReasonerValidationTests
.\.venv\Scripts\python.exe benchmark_413.py
~~~

The execution-only replay supplied expected function calls, positive reviews and completion verdicts for the existing 250 Phase 4.12 requests. 244 entered native transport. 239 matched the exact scorer, including 29 of 30 multi-step cases. No duplicate writes, negative-request writes or private marker leaks were detected. This test isolates routing and simulated execution. It cannot be compared to the earlier local model accuracy run.

Misses by zero-based index were 37, 39, 56, 62, 72, 74, 77, 108, 173, 194 and 210. Two requests hit local file search. Several intent protections vetoed supplied calls. The notes-related compound request reached a specialist whose model was intentionally unavailable. The repository-status response did not meet the exact trace contract.

## Outstanding acceptance

Run the real configured Groq and DeepSeek via OpenRouter planners against an independently authored 250+ request holdout with simulated effects, using the same budget and initial state. Keep the previous corpora as regressions. Report missed goals, undesired actions, duplicate attempts, costs and latency separately. Live providers and the full suite have not been approved in this environment.
