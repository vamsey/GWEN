# Phase 4.10 | Autonomous reasoning hardening

## Online interpretation update

An active cloud planner can now reconsider loose matches and early clarifications for desktop, media, volume, timer, theme, browser, general goals and supported development commands. It receives the original user wording. Exact shortcuts and private or specialized capabilities retain their own paths. Observe mode keeps its existing local gate. An unknown app shortcut can fall through to planning. A chat decision after planning disables subsequent tool calls.

The worker ignores only its own active turn when finding a recent verified control. A directional audio review for a single action independently predicts target and direction without seeing the proposed action. A disagreement stops execution. Other cloud writes still require a matching review. A Groq 429 can use the existing one-turn consent flow for DeepSeek via OpenRouter, including during review. Consent expires with the request scope.

The 101-prompt integration check in test_interpretation.py injects the expected proposals and simulated reviews. All 90 positive cases reached the simulated adapter with expected arguments and 11 clarification cases withheld execution. This tests wiring only. A separate exploratory local Qwen run on eight audio prompts using a restricted grammar scored 2/8 before the new directional check. It reversed a mute request. Local Qwen is not a substitute for a live provider evaluation.

## Execution boundaries

- Local checks compare proposed effects with named targets, exclusions, quantities, direction and context. The configured model gets a separate veto on cloud-planned writes. This adds cost and latency and can share the first call's mistakes. Model review cannot authorize a replacement tool. Saved skills use their own stored-step validation.
- A successful test command requires exit code zero. A positive nonzero test command exit can trigger a failure branch. This proves command failure, which can include build failures. A timeout, denial, disconnection or missing result cannot trigger that branch.
- In-flight checkpoints and write signatures protect interrupted work. Internal errors after dispatch return a partial outcome. This does not guarantee exactly-once delivery across external services.
- Desktop, mixer, system volume, timer and theme shortcuts can use the shared typed executor. Specialized goal graphs, legacy compounds, integrations and skill entry points still have distinct logic.
- Recent verified controls can ground corrections. Ambiguous references can require clarification. Fresh observations feed bounded evaluations with filtered evidence, scoped step IDs and duplicate checks.

## Offline evaluation on 2026-12-28

| Track | First complete pass | Replay after fixes |
| --- | --- | --- |
| Local Qwen desktop planner, 117 prompts from 39 patterns | Raw 80 exact. Guarded 98 exact, 17 abstentions, 2 incorrect simulated changes | Same predictions, 98 exact including 18 no-action cases, 19 abstentions, 0 incorrect simulated changes |
| Development controls, 66 prompts | 56 exact after scorer normalization, 10 unresolved or unscored | 56 exact, 10 unresolved or unscored |
| Fresh controls, 101 individually worded prompts | 32 exact, 67 unresolved or unscored, 2 incorrect routes | 34 exact, 67 unresolved or unscored, 0 incorrect scored routes |

The desktop check compares ordered actions and targets using simulated adapter responses. The controls scorer checks supported route parameters or clarification with simulated prior context and some integrations disabled. It never calls the fallback LLM. Unscored routes may succeed or fail in production. The scorer was updated to handle invalid mixer aliases as clarification before the first complete holdout run. Corrections addressed swapped desktop targets, absolute versus relative mixer changes and stale numeric values.

These synthetic sets were authored in this project. They are now regression fixtures. Scores cannot be combined into a general autonomy rate. A new independently held task set is needed for an unbiased release estimate.

## Reproduction in PowerShell

Use the project virtual environment and a fresh ignored output path for local inference. The second command reuses predictions.

~~~powershell
.\.venv\Scripts\python.exe benchmark_410.py .runtime/phase410-fresh.jsonl
.\.venv\Scripts\python.exe benchmark_410.py .runtime/phase410-fresh.jsonl --score
.\.venv\Scripts\python.exe benchmark_410_controls.py
.\.venv\Scripts\python.exe benchmark_410_controls.py --holdout
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -m unittest test_interpretation test_hardening test_semantic_intent test_goal_graph test_goals test_observation test_desktop_control test_browser_control test_autonomous_agent test_reasoning_agent test_phase3 test_bridge test_agent_tasks test_hygiene
~~~

162 focused tests passed. Full-suite, live provider and real desktop acceptance remain open.
