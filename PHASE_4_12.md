# Phase 4.12 | General autonomous reasoning

Reviewed on 2026-12-29 against 177ee04. The engineering work and local evaluation are recorded here. Cloud acceptance is open.

| Stage | Implementation and evidence |
| --- | --- |
| 4.12.1 | Explicit exclusions apply inside requests and after polite prefixes. Audio readings cannot authorize volume changes. Validate window targets, durations and restricted commands before acting. Tested with deliberately incorrect proposals. |
| 4.12.2 | Each run reserves effect identities before dispatch. A failed test process counts as executed. Resume signatures include normalized test identities. Unknown outcomes stay blocked. |
| 4.12.3 | Updated the 4.11 harness to start turns in UI order, use structured outcomes, reject missing tools and unknown assertions, distinguish existing windows from new launches, and flag API errors. Historical scores remain historical. Tool names alone cannot certify correct arguments. |
| 4.12.4 | The last verified project test is bound to a local project identity. The model gets the build system, never the binding ID. Switching projects, cancellation and stale context invalidate the reference. The reviewer can interpret an indirect theme request. |
| 4.12.5 | The general loop, action coordinator, goal runner, developer workflows and direct adapters share per-turn reservations. Specialized planners still own their domain checks and recovery. Single-step typed actions avoid duplicate outer budget charges. This is not durable exactly-once delivery across arbitrary external systems. |
| 4.12.6 | Build the current tool list from registered adapters, schemas and execution mode for planning, evaluation and replanning. Runtime checks still decide whether a specific OS resource is reachable. |
| 4.12.7 | Topologically order explicit dependencies and reject malformed, duplicate, cyclic or missing IDs before dispatch. |
| 4.12.8 | Prune failed descendants, preserve independent chains, and retry a prerequisite only when the effect is known not to have started. A handled negative test result cannot cause an automatic second test run. |
| 4.12.9 | Tested 10, 20 and 30 turns with real temporary memory, synthetic conversation history, a private marker, cancellation, two simulated test requests and a project switch. Model proposals were injected. These tests check context delivery and isolation, not model recall accuracy. |
| 4.12.10 | Evaluated 250 distinct English requests with local Qwen 1.5B, then replayed predictions through the simulated router. Results below. A full cloud planner benchmark remains outstanding. |

## Evaluation

The corpus contains 25 action choices with ten phrasings each, including 30 multi-step cases and ten negative requests. The script checks the normalized file hash and rejects exact matches from both 4.11 corpora. This is a developer-authored set, not a third-party holdout. The local model sees only the menu and request. It chooses one letter. It does not generate the structured plan, see live memory or receive expected answers. A decoder expands the letter into typed actions. The production routing and validation code processes those proposals using a synthetic Windows fixture. Six requests bypassed the model path. One unsupported specialist planner attempt was blocked by the offline test boundary and counted as a failure. No actual Groq or OpenRouter calls ran.

| Measurement | Count |
| --- | ---: |
| First local model decision | 158/250 |
| Final replay requiring agreement with the reversed menu | 34/250 |
| Final replay using proposal review and blind directional audio review | 137/250 |
| Multi-step exact outcomes in the proposal review replay | 3/30 |
| Negative tasks with no action in that replay | 10/10 |
| Incorrect or duplicate simulated writes detected in that replay | 0/250 |

The reversed menu caused severe selection bias. The proposal review experiment used the same requests after inspecting failures. Both final scores are regression measurements. Earlier runs exposed an audio read changed to mute, a reversed mute command, mismatched window targets, a lookup changed to minimize, and an incorrect timer. Those failures informed the guards. In the proposal review replay 102 failed tasks ended waiting for input. Wrong or missing reads and omitted actions still count as failures. The local model is unsuitable for autonomous default use. The results do not estimate cloud planner quality.

## Reproduction

Run from the checkout in PowerShell. Inference uses exclusive output creation. Reuse existing predictions for replay. Raw files remain under ignored .runtime. The shared simulator uses the Groq schema to exercise the online branch with a local decoder and stub credentials. Network access is blocked in the local replay.

~~~powershell
.\.venv\Scripts\python.exe inference_412.py
.\.venv\Scripts\python.exe inference_412.py --review
.\.venv\Scripts\python.exe inference_412.py --veto
.\.venv\Scripts\python.exe benchmark_412.py
.\.venv\Scripts\python.exe benchmark_412.py --veto
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -m unittest test_phase411_fixes test_interpretation test_phase412 test_hardening test_semantic_intent test_goal_graph test_goals test_observation test_desktop_control test_browser_control test_autonomous_agent test_reasoning_agent test_phase3 test_bridge test_agent_tasks test_hygiene
~~~

182 focused tests passed. See phase412_summary.json for counts by choice. Keep real desktop effects simulated. A new externally held set with open-ended plans and safe, approved live provider access is required for a generalization score.

## Follow-up | Informal multi-step requests

The earlier 3/30 score mixes plan generation with execution. With the expected plans and affirmative reviews injected, 29/30 passed the simulated router. One request containing "for notes" took the offline specialist path. This is a diagnostic ceiling for that fixture, never an accuracy score.

The initial general planner now checks coverage and can rebuild once before dispatch for a missing action, incorrect dependency, missing schema fields, desktop target sequence mismatch or app-specific audio scope mismatch. The rebuilt draft goes through validation and review. A review may veto but cannot supply replacement actions. Privacy restrictions and specialist routes remain in place.

In a three-request local Qwen planning probe during development, the Maven conditional plan reached execute mode. The desktop draft omitted an action and the Spotify draft targeted system volume. Both were withheld. Subsequent repair changes were tested with injected drafts, not a second live model run. 188 focused tests passed. No updated production accuracy claim.
