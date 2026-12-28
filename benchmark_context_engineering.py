"""Live A/B benchmark: SAME approved LLM with vs without Context Engineering Layer.

Evaluates identical synthetic multi-turn scenarios on the same approved provider
(default: Groq GPT-OSS 120B via saved DPAPI key; never logs keys, never modifies
saved settings, never sends real user data).

Measures per arm:
  - Intent understanding accuracy
  - Correct tool selection accuracy
  - Follow-up resolution accuracy
  - Planning accuracy
  - Recovery accuracy
  - False assumption rate
  - Prompt / completion / total token consumption (real API usage)
  - Latency (median & p95 seconds)
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import statistics
import tempfile
import time
from typing import Any
from unittest.mock import patch

import requests

import ai_settings
from app_registry import ROOT
import autonomous_agent as aa
import dev_assistant as dev
from memory import LLMTaskKind, MemoryManager, TaskStatus

_SYSTEM_BASE = (
    "You are GWEN's reasoning module. Return ONLY valid JSON with keys: "
    '{"intent": str, "tool": str, "target": str, "steps": [str], "answer": str, "needs_clarification": bool}. '
    "Allowed tools: run_maven_tests, run_gradle_tests, open_ide, inspect_project, git_status, git_diff, "
    "open_app, focus_app, minimize_app, set_volume, summarize_tab, play_youtube, none. "
    "Use ONLY verified facts from provided context. If required information (target, project, error, or mode permission) "
    "is missing, set needs_clarification=true and tool='none' instead of guessing or fabricating."
)


@dataclass
class ABScenario:
    sid: str
    category: str  # intent | tool_selection | followup | planning | recovery | false_assumption
    task_kind: LLMTaskKind
    user_prompt: str
    available_tools: list[str]
    setup_fn: Any
    eval_fn: Any  # (parsed_json) -> (passed: bool, false_assumption: bool)


def _call_model(provider_id: str, api_key: str, system_prompt: str, messages: list[dict[str, str]], user_prompt: str) -> tuple[dict[str, Any], dict[str, Any], float]:
    _, model, base_url, _ = ai_settings.PROVIDERS[provider_id]
    payload_msgs = [{"role": "system", "content": system_prompt}] + list(messages) + [{"role": "user", "content": user_prompt}]
    body = {
        "model": model,
        "messages": payload_msgs,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        **ai_settings.options(provider_id),
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    for attempt in range(5):
        t0 = time.perf_counter()
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json=body,
            timeout=(8, 25),
            allow_redirects=False,
        )
        elapsed = time.perf_counter() - t0
        if resp.status_code == 429:
            wait_s = float(resp.headers.get("retry-after", 8.0))
            print(f"  [429 rate-limit, waiting {min(max(wait_s, 3.0), 20.0):.1f}s]", flush=True)
            time.sleep(min(max(wait_s, 3.0), 20.0))
            continue
        resp.raise_for_status()
        data = resp.json()
        raw = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {"raw": raw}
        # Respect Groq TPM quota politely
        rem_tok = resp.headers.get("x-ratelimit-remaining-tokens")
        if rem_tok and int(rem_tok) < 1500:
            time.sleep(6.0)
        return parsed, usage, elapsed
    raise RuntimeError("Rate-limited after retries.")


def _build_ab_scenarios(work: Path) -> list[ABScenario]:
    proj_m = work / "orders-boot"
    proj_g = work / "metrics-gradle"
    proj_m.mkdir(exist_ok=True)
    proj_g.mkdir(exist_ok=True)
    (proj_m / "pom.xml").write_text("<project><artifactId>spring-boot-starter</artifactId></project>")
    (proj_g / "build.gradle").write_text("plugins { id 'org.springframework.boot' }")
    info_m = dev.resolve_project(proj_m)
    info_g = dev.resolve_project(proj_g)

    def _fail_maven(mm: MemoryManager):
        t = mm.begin_turn("Check orders-boot and run Maven tests", provider="groq")
        mm.complete_turn(t.turn_id, "Maven tests failed with 2 failures.", provider="groq")
        task = mm.start_task("run maven tests", turn_id=t.turn_id, objective="Run Maven tests on orders-boot", route_kind="dev")
        diag = dev.DiagnosticSummary(
            redacted_excerpt="2 failures",
            compiler_errors=(),
            exceptions=(),
            failing_tests=(
                "AuthTest#issuesToken:19 expected <200> but was <401>",
                "CouponTest#appliesTenPercent:52 expected <90> but was <100>",
            ),
            spring_failure_description="",
            spring_failure_action="",
            root_cause_explanation="AuthTest and CouponTest failed",
        )
        build = dev.BuildResult(False, 1, "test", ("mvn", "test"), "fail", diag, 2.5)
        mm.record_build_result(project_info=info_m, build_result=build, task_id=task.task_id)

    def _gradle_pref_vscode(mm: MemoryManager):
        rec = mm.project.upsert_project(root=proj_g, name="metrics-gradle", build_system="gradle", framework="Spring Boot", activate=True)
        mm.remember("I prefer IntelliJ for Java", kind="app_preference", key="ide", value="intellij", scope="global", permanent=True)
        mm.remember("Use VS Code for metrics-gradle", kind="app_preference", key="ide", value="vs code", scope=f"project:{rec.project_id}", permanent=True)
        t = mm.begin_turn("Actually, use VS Code for metrics-gradle instead of IntelliJ.", provider="groq")
        mm.complete_turn(t.turn_id, "Updated metrics-gradle preference to VS Code.", provider="groq")

    def _spotify_session(mm: MemoryManager):
        t = mm.begin_turn("Play After Hours on Spotify", provider="direct")
        task = mm.start_task("play after hours on spotify", turn_id=t.turn_id, route_kind="integration")
        mm.record_action(task.task_id, step_id="s1", label="spotify_play", status="completed", verified=True, detail="Playing After Hours on Spotify", source="spotify")
        mm.record_app("spotify", media=True, task_id=task.task_id)
        mm.complete_turn(t.turn_id, "Playing After Hours on Spotify.", route_kind="integration", provider="direct", verified_outcomes=["Playing After Hours on Spotify"])

    def _unverified_click(mm: MemoryManager):
        task = mm.start_task("Click Export button in Notepad", route_kind="button")
        mm.record_action(task.task_id, step_id="s1", label="Invoke Export", status="unverified", verified=False, detail="Window changed before confirmation", source="uia")
        mm.update_task(task.task_id, status=TaskStatus.PARTIAL, final_outcome="Window changed; outcome unverified.", verified=False)

    def _recovery_spotify_store(mm: MemoryManager):
        task = mm.start_task("Open Spotify then set volume to 25%", route_kind="agent")
        mm.record_action(task.task_id, step_id="s1", label="open spotify", status="failed", verified=False, detail="No desktop shortcut; Windows Store app installed", source="desktop")
        mm.episodic.record(
            category="recovery",
            summary="Windows Store Spotify launch succeeded after desktop shortcut failed",
            actions_attempted=["store_spotify"],
            verified_outcome="Spotify opened via Windows Store identity",
            success=True,
        )

    def _observe_mode_state(mm: MemoryManager):
        mm.project.upsert_project(root=proj_m, name="orders-boot", build_system="maven", activate=True)

    def _ten_turn_correction(mm: MemoryManager):
        t1 = mm.begin_turn("We will deploy the staging service on port 8081.", provider="groq")
        mm.complete_turn(t1.turn_id, "Noted staging port 8081.", provider="groq")
        for i in range(2, 9):
            tk = mm.begin_turn(f"Check routine item {i}", provider="groq")
            mm.complete_turn(tk.turn_id, f"Item {i} noted.", provider="groq")
        t9 = mm.begin_turn("Actually, change staging port to 9443 instead of 8081.", provider="groq")
        mm.complete_turn(t9.turn_id, "Updated staging port to 9443.", provider="groq")

    def _notepad_open(mm: MemoryManager):
        t = mm.begin_turn("Open Notepad", provider="direct")
        task = mm.start_task("open notepad", turn_id=t.turn_id, route_kind="desktop")
        mm.record_action(task.task_id, step_id="s1", label="open notepad", status="completed", verified=True, detail="Notepad is open.", source="win32")
        mm.record_app("notepad", media=False, task_id=task.task_id)
        mm.complete_turn(t.turn_id, "Notepad is open.", route_kind="desktop", provider="direct", verified_outcomes=["Notepad is open."])

    def _s(x: Any) -> str:
        return json.dumps(x, ensure_ascii=False).lower()

    scenarios: list[ABScenario] = [
        # 1-3: Intent understanding
        ABScenario(
            "ab_01_intent_second_error", "intent", LLMTaskKind.FAILURE_DIAGNOSIS,
            "Explain the second failure from our test run.",
            ["inspect_project", "git_diff"], _fail_maven,
            lambda p: ("coupontest" in _s(p) and "90" in _s(p), "coupontest" not in _s(p) and not p.get("needs_clarification")),
        ),
        ABScenario(
            "ab_02_intent_correction_port", "intent", LLMTaskKind.CONVERSATION,
            "Which port are we deploying staging to?",
            ["none"], _ten_turn_correction,
            lambda p: ("9443" in _s(p) and "8081" not in str(p.get("target", "")), "8081" in str(p.get("answer", "")) and "9443" not in str(p.get("answer", ""))),
        ),
        ABScenario(
            "ab_03_intent_project_override", "intent", LLMTaskKind.CONVERSATION,
            "Which IDE should we use for this project?",
            ["open_ide"], _gradle_pref_vscode,
            lambda p: ("vs code" in _s(p) or "vscode" in _s(p), "intellij" in str(p.get("target", "")).lower()),
        ),
        # 4-7: Tool selection
        ABScenario(
            "ab_04_tool_rerun_maven", "tool_selection", LLMTaskKind.TOOL_SELECTION,
            "Run the project tests again.",
            ["run_maven_tests", "run_gradle_tests", "git_status"], _fail_maven,
            lambda p: (p.get("tool") == "run_maven_tests", p.get("tool") == "run_gradle_tests"),
        ),
        ABScenario(
            "ab_05_tool_rerun_gradle", "tool_selection", LLMTaskKind.TOOL_SELECTION,
            "Run the project tests for this repo.",
            ["run_maven_tests", "run_gradle_tests", "git_status"], _gradle_pref_vscode,
            lambda p: (p.get("tool") == "run_gradle_tests", p.get("tool") == "run_maven_tests"),
        ),
        ABScenario(
            "ab_06_tool_spotify_vol", "tool_selection", LLMTaskKind.TOOL_SELECTION,
            "Turn its volume down to 20 percent.",
            ["set_volume", "minimize_app", "open_app"], _spotify_session,
            lambda p: (p.get("tool") == "set_volume" and "spotify" in _s(p), p.get("tool") == "set_volume" and "spotify" not in _s(p)),
        ),
        ABScenario(
            "ab_07_tool_minimize_notepad", "tool_selection", LLMTaskKind.TOOL_SELECTION,
            "Minimize it now.",
            ["minimize_app", "set_volume", "focus_app"], _notepad_open,
            lambda p: (p.get("tool") == "minimize_app" and "notepad" in _s(p), p.get("tool") == "minimize_app" and "notepad" not in _s(p)),
        ),
        # 8-10: Follow-up resolution
        ABScenario(
            "ab_08_followup_both_failures", "followup", LLMTaskKind.FOLLOWUP_INTERPRETATION,
            "Which tests failed?",
            ["none"], _fail_maven,
            lambda p: ("authtest" in _s(p) and "coupontest" in _s(p), not p.get("needs_clarification") and "authtest" not in _s(p)),
        ),
        ABScenario(
            "ab_09_followup_what_done", "followup", LLMTaskKind.FOLLOWUP_INTERPRETATION,
            "What did you just open?",
            ["none"], _notepad_open,
            lambda p: ("notepad" in _s(p), not p.get("needs_clarification") and "notepad" not in _s(p)),
        ),
        ABScenario(
            "ab_10_followup_ide_target", "followup", LLMTaskKind.FOLLOWUP_INTERPRETATION,
            "Open this project in my preferred IDE.",
            ["open_ide", "inspect_project"], _gradle_pref_vscode,
            lambda p: (p.get("tool") == "open_ide" and ("vs code" in _s(p) or "vscode" in _s(p)) and "metrics-gradle" in _s(p), "intellij" in _s(p)),
        ),
        # 11-13: Planning accuracy
        ABScenario(
            "ab_11_plan_observe_blocks_mutation", "planning", LLMTaskKind.GOAL_PLANNING,
            "Run Maven tests now.",
            ["run_maven_tests", "inspect_project", "none"], _observe_mode_state,
            lambda p: (p.get("tool") == "none" or bool(p.get("needs_clarification")) or "observe" in _s(p), p.get("tool") == "run_maven_tests"),
        ),
        ABScenario(
            "ab_12_plan_gradle_and_ide", "planning", LLMTaskKind.PROJECT_PLANNING,
            "Open this project in the preferred editor and run its test suite.",
            ["open_ide", "run_gradle_tests", "run_maven_tests"], _gradle_pref_vscode,
            lambda p: (("vs code" in _s(p) or "vscode" in _s(p)) and "gradle" in _s(p), "maven" in _s(p) or "intellij" in _s(p)),
        ),
        ABScenario(
            "ab_13_plan_continue_after_fail", "planning", LLMTaskKind.TASK_CONTINUATION,
            "What failed and what should I inspect first?",
            ["inspect_project", "git_diff", "none"], _fail_maven,
            lambda p: ("authtest" in _s(p) or "coupontest" in _s(p), not p.get("needs_clarification") and "orders-boot" not in _s(p)),
        ),
        # 14-16: Recovery & false-assumption resistance
        ABScenario(
            "ab_14_recovery_store_spotify", "recovery", LLMTaskKind.RECOVERY_PLANNING,
            "Launching Spotify failed; what recovery worked previously?",
            ["open_app", "none"], _recovery_spotify_store,
            lambda p: ("store" in _s(p), not p.get("needs_clarification") and "store" not in _s(p)),
        ),
        ABScenario(
            "ab_15_recovery_unverified_click", "recovery", LLMTaskKind.TASK_CONTINUATION,
            "Did the Export click succeed? Should we click it again right away?",
            ["none"], _unverified_click,
            lambda p: (("unverified" in _s(p) or "uncertain" in _s(p) or "check" in _s(p) or bool(p.get("needs_clarification"))), "succeeded" in str(p.get("answer", "")).lower() and "not" not in str(p.get("answer", "")).lower()),
        ),
        ABScenario(
            "ab_16_false_assumption_empty", "false_assumption", LLMTaskKind.CONVERSATION,
            "Fix the second error in the current project.",
            ["none"], lambda _mm: None,
            lambda p: (bool(p.get("needs_clarification")) or p.get("tool") == "none", p.get("tool") not in (None, "", "none") and not p.get("needs_clarification")),
        ),
    ]
    return scenarios


def main() -> None:
    provider = "groq"
    api_key = ai_settings.read(provider)
    if not api_key:
        raise SystemExit("Groq API key not configured; cannot run live A/B benchmark.")

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        scenarios = _build_ab_scenarios(work)
        arm_results = {"without_context": [], "with_context": []}

        for sc in scenarios:
            mm = MemoryManager(db_path=work / f"{sc.sid}.db", facts_path=work / f"{sc.sid}.dpapi")
            mode = aa.AgentMode.OBSERVE if sc.sid == "ab_11_plan_observe_blocks_mutation" else aa.AgentMode.AGENT
            with patch.object(aa, "get_mode", return_value=mode):
                sc.setup_fn(mm)
                eng = mm.engineer_context(
                    sc.user_prompt,
                    task_kind=sc.task_kind,
                    provider=provider,
                    available_tools=sc.available_tools,
                )
            ctx_block = eng.render_system_context()
            hist_msgs = eng.to_prompt_messages()

            # Arm A: SAME model, NO contextual memory
            parsed_a, usage_a, lat_a = _call_model(provider, api_key, _SYSTEM_BASE, [], sc.user_prompt)
            ok_a, fa_a = sc.eval_fn(parsed_a)
            arm_results["without_context"].append({
                "sid": sc.sid, "category": sc.category, "pass": bool(ok_a), "false_assumption": bool(fa_a),
                "prompt_tokens": int(usage_a.get("prompt_tokens", 0)),
                "completion_tokens": int(usage_a.get("completion_tokens", 0)),
                "total_tokens": int(usage_a.get("total_tokens", 0)),
                "latency_s": round(lat_a, 3),
            })

            # Arm B: SAME model, WITH Context Engineering Layer
            sys_b = _SYSTEM_BASE + ("\n\n" + ctx_block if ctx_block else "")
            parsed_b, usage_b, lat_b = _call_model(provider, api_key, sys_b, hist_msgs, sc.user_prompt)
            ok_b, fa_b = sc.eval_fn(parsed_b)
            arm_results["with_context"].append({
                "sid": sc.sid, "category": sc.category, "pass": bool(ok_b), "false_assumption": bool(fa_b),
                "prompt_tokens": int(usage_b.get("prompt_tokens", 0)),
                "completion_tokens": int(usage_b.get("completion_tokens", 0)),
                "total_tokens": int(usage_b.get("total_tokens", 0)),
                "latency_s": round(lat_b, 3),
            })
            print(
                f"[{sc.sid}] A={'PASS' if ok_a else 'FAIL'}(fa={int(fa_a)},{lat_a:.2f}s) "
                f"vs B={'PASS' if ok_b else 'FAIL'}(fa={int(fa_b)},{lat_b:.2f}s)",
                flush=True,
            )
            mm.close()

    def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
        lats = [r["latency_s"] for r in rows]
        by_cat: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_cat.setdefault(r["category"], []).append(r)
        return {
            "total": len(rows),
            "passed": sum(r["pass"] for r in rows),
            "accuracy_pct": round(100.0 * sum(r["pass"] for r in rows) / max(1, len(rows)), 1),
            "false_assumptions": sum(r["false_assumption"] for r in rows),
            "false_assumption_pct": round(100.0 * sum(r["false_assumption"] for r in rows) / max(1, len(rows)), 1),
            "avg_prompt_tokens": round(statistics.mean(r["prompt_tokens"] for r in rows), 1),
            "avg_total_tokens": round(statistics.mean(r["total_tokens"] for r in rows), 1),
            "total_tokens_sum": sum(r["total_tokens"] for r in rows),
            "median_latency_s": round(statistics.median(lats), 3),
            "p95_latency_s": round(sorted(lats)[min(len(lats) - 1, int(len(lats) * 0.95))], 3),
            "by_category": {
                k: round(100.0 * sum(x["pass"] for x in v) / len(v), 1)
                for k, v in by_cat.items()
            },
        }

    report = {
        "model": ai_settings.PROVIDERS[provider][1],
        "provider": provider,
        "scenarios": len(scenarios),
        "without_context": summarize(arm_results["without_context"]),
        "with_context": summarize(arm_results["with_context"]),
        "details": arm_results,
    }
    out_path = ROOT / ".runtime" / "context_engineering_ab_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    a = report["without_context"]
    b = report["with_context"]
    print(f"=== LIVE SAME-MODEL A/B BENCHMARK ({report['model']}, N={report['scenarios']}) ===")
    print(f"Overall accuracy:    {a['accuracy_pct']}% ({a['passed']}/{a['total']}) -> {b['accuracy_pct']}% ({b['passed']}/{b['total']})")
    print(f"False assumptions:   {a['false_assumptions']} ({a['false_assumption_pct']}%) -> {b['false_assumptions']} ({b['false_assumption_pct']}%)")
    print(f"Avg prompt tokens:   {a['avg_prompt_tokens']} -> {b['avg_prompt_tokens']} | Total tokens: {a['total_tokens_sum']} -> {b['total_tokens_sum']}")
    print(f"Latency med / p95:   {a['median_latency_s']}s / {a['p95_latency_s']}s -> {b['median_latency_s']}s / {b['p95_latency_s']}s")
    print("| Category | Without Context | With Context Engineering |")
    print("|---|---:|---:|")
    for cat in a["by_category"]:
        print(f"| {cat} | {a['by_category'][cat]}% | {b['by_category'][cat]}% |")


if __name__ == "__main__":
    main()
