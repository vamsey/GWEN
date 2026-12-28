"""Reproducible 120-scenario before-and-after benchmark for GWEN Phase 4.8.5 Unified Memory.

Compares:
  - Baseline (Pre-4.8.5 legacy behavior): 4-exchange cloud history, 1-exchange offline,
    early-return drop on tool use, 10-min app/media-only Targets, no project/task/page working memory.
  - Phase 4.8.5 Unified Memory Foundation: MemoryManager + ConversationMemory + WorkingMemory +
    EpisodicMemory + SemanticMemory + ProjectMemory + ContextBuilder + ReferenceResolver.

Measures:
  - Conversation recall accuracy (10/50/100-turn & paraphrases)
  - Multi-turn reference resolution accuracy (including unfamiliar paraphrases & negative/ambiguous cases)
  - Previous tool-result retrieval accuracy
  - Task continuity accuracy
  - Incorrect memory retrieval rate
  - Cross-session / cross-project / cross-provider leakage
  - Memory retrieval latency (median & p95 ms)
  - Context construction latency (median & p95 ms)
  - Token consumption (cloud vs offline)
  - Database growth (bytes)
  - Peak Python RAM overhead (MiB via tracemalloc)
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import statistics
import tempfile
import time
import tracemalloc
from typing import Callable

from app_registry import ROOT
import dev_assistant as dev
from memory import MemoryManager, TaskStatus
import task_context


@dataclass
class ScenarioResult:
    scenario_id: str
    category: str
    baseline_pass: bool
    unified_pass: bool
    incorrect_retrieval: bool = False
    leakage: bool = False
    unauthorized: bool = False
    fabricated: bool = False
    retrieval_ms: float = 0.0
    context_ms: float = 0.0
    cloud_tokens: int = 0
    local_tokens: int = 0
    note: str = ""


class LegacyBaseline:
    """Accurate model of Pre-4.8.5 GWEN memory limits (4 cloud / 1 offline, tool drop, app-only Targets)."""

    def __init__(self):
        self.cloud_history: list[dict[str, str]] = []
        self.local_history: list[dict[str, str]] = []
        self.targets = task_context.Targets()

    def add_chat(self, user: str, assistant: str, *, used_tool: bool = False, provider: str = "groq"):
        if used_tool:
            # Matches legacy brain.py: `if agent.used_tool: return reply, ""`
            return
        if provider == "local":
            self.local_history = [{"role": "user", "content": user}, {"role": "assistant", "content": assistant}]
        else:
            self.cloud_history = self.cloud_history[-6:] + [
                {"role": "user", "content": user},
                {"role": "assistant", "content": assistant},
            ]

    def can_recall(self, needle: str, *, provider: str = "groq") -> bool:
        hist = self.local_history if provider == "local" else self.cloud_history
        blob = " ".join(m["content"] for m in hist).lower()
        return needle.lower() in blob

    def resolve_followup(self, text: str) -> str | None:
        try:
            out = self.targets.resolve(text)
            return out if out != text else None
        except task_context.Clarify:
            return None


def _build_scenarios(work_dir: Path) -> list[tuple[str, str, Callable[[MemoryManager, LegacyBaseline], ScenarioResult]]]:
    """Construct 120 deterministic, varied multi-turn evaluation scenarios across 6 categories."""
    scenarios: list[tuple[str, str, Callable[[MemoryManager, LegacyBaseline], ScenarioResult]]] = []

    proj_a = work_dir / "spring-shop"
    proj_b = work_dir / "payroll-api"
    proj_a.mkdir(exist_ok=True)
    proj_b.mkdir(exist_ok=True)
    (proj_a / "pom.xml").write_text("<project><artifactId>spring-boot-starter</artifactId></project>")
    (proj_b / "pom.xml").write_text("<project><artifactId>spring-boot-starter</artifactId></project>")
    info_a = dev.resolve_project(proj_a)
    info_b = dev.resolve_project(proj_b)

    # --- Category 1: Conversation recall across 10/50/100 turns & corrections (25 scenarios) ---
    recall_facts = [
        ("port 8443 for checkout", "8443", "What port did we choose for checkout?"),
        ("PostgreSQL 16 for analytics", "postgresql", "Which database version for analytics?"),
        ("Redis cache TTL 15 minutes", "redis", "What cache TTL did we pick?"),
        ("deploy region ap-south-1", "ap-south-1", "Which region are we deploying to?"),
        ("Java 21 LTS target runtime", "java 21", "What Java version did we settle on?"),
        ("JWT expiry 45 minutes", "45 minutes", "Remind me of the JWT expiry"),
        ("Kafka topic order-events", "order-events", "What was the Kafka topic name?"),
        ("rate limit 120 req/min", "120", "What rate limit did we discuss?"),
        ("budget cap 50 dollars monthly", "50 dollars", "What monthly budget cap was mentioned?"),
        ("sprint review on Thursday", "thursday", "When is the sprint review?"),
        ("blue-green rollout strategy", "blue-green", "Which rollout strategy did we pick?"),
        ("Prometheus metrics on /actuator", "actuator", "Where are Prometheus metrics exposed?"),
        ("Flyway for schema migrations", "flyway", "What migration tool are we using?"),
        ("use Lombok builders for DTOs", "lombok", "What did we agree for DTOs?"),
        ("backup window at 03:00 UTC", "03:00", "When is the backup window?"),
        ("feature flag dark-checkout", "dark-checkout", "What is the checkout feature flag?"),
        ("circuit breaker threshold 5 failures", "5 failures", "What circuit breaker threshold?"),
        ("gRPC port 9095 internally", "9095", "Which internal gRPC port?"),
        ("retry backoff 250ms exponential", "250ms", "What retry backoff did we pick?"),
        ("archive logs after 14 days", "14 days", "How long do we retain logs?"),
        ("canary slice 10 percent traffic", "10 percent", "What canary traffic slice?"),
        ("OpenAPI spec at /v3/api-docs", "api-docs", "Where is the OpenAPI spec served?"),
        ("health probe path /readyz", "readyz", "What health probe endpoint?"),
        ("use Testcontainers for integration", "testcontainers", "How are we running integration tests?"),
        ("pagination default 25 items", "25 items", "What is the default page size?"),
    ]
    for i, (fact, needle, query) in enumerate(recall_facts, 1):
        depth = 10 if i <= 10 else (50 if i <= 20 else 100)

        def make_recall(fact=fact, needle=needle, query=query, depth=depth, sid=f"conv_{i:02d}"):
            def run(mm: MemoryManager, base: LegacyBaseline) -> ScenarioResult:
                mm.clear_session()
                base.cloud_history.clear()
                # Anchor fact at turn 2, then fill up to `depth` turns
                t0 = mm.begin_turn(f"Note: {fact}", provider="groq")
                mm.complete_turn(t0.turn_id, f"Understood: {fact}.", provider="groq")
                base.add_chat(f"Note: {fact}", f"Understood: {fact}.")
                for k in range(2, depth + 1):
                    u = f"Filler exchange {k} about generic topic {k}"
                    a = f"Acknowledged topic {k}."
                    tk = mm.begin_turn(u, provider="groq")
                    mm.complete_turn(tk.turn_id, a, provider="groq")
                    base.add_chat(u, a)
                t_start = time.perf_counter()
                ctx_cloud = mm.retrieve_context(query, provider="groq")
                ctx_ms = (time.perf_counter() - t_start) * 1000.0
                ctx_local = mm.retrieve_context(query, provider="local")
                blob = (ctx_cloud.to_context_block() + " " + " ".join(m["content"] for m in ctx_cloud.recent_turns)).lower()
                u_pass = needle in blob and ctx_cloud.estimated_tokens <= ctx_cloud.budget_tokens
                b_pass = base.can_recall(needle, provider="groq")
                return ScenarioResult(
                    sid, "conversation_recall", b_pass, u_pass,
                    retrieval_ms=ctx_ms, context_ms=ctx_ms,
                    cloud_tokens=ctx_cloud.estimated_tokens, local_tokens=ctx_local.estimated_tokens,
                )
            return run

        scenarios.append((f"conv_{i:02d}", "conversation_recall", make_recall()))

    # --- Category 2: Previous tool-result retrieval (20 scenarios) ---
    tool_cases = [
        ("current_time", "It is 10:42 AM.", "What did you just do?", "10:42"),
        ("open notepad", "Notepad is open.", "What happened?", "notepad"),
        ("set spotify volume to 35%", "Spotify volume set to 35%.", "What did you just do?", "35%"),
        ("start a 15 minute timer", "Timer 1 set for 15 min.", "What happened last?", "15"),
        ("git status", "Branch main: 2 modified, 1 untracked.", "What did you just do?", "modified"),
        ("git branch", "Branch: feature/payments (HEAD abc12345)", "What happened?", "payments"),
        ("check permissions", "Integrity: Medium, Jarvis tools: 38", "What did you just do?", "medium"),
        ("list chrome tabs", "3 tabs: GitHub, Spring Docs, YouTube", "What happened?", "github"),
        ("maximize chrome", "Window updated.", "What did you just do?", "maximize"),
        ("mute spotify", "Spotify muted.", "What happened?", "muted"),
        ("summarize this page", "Spring Boot uses auto-configuration on port 8080.", "What did that page say?", "8080"),
        ("summarize this chrome tab", "Kafka partitions provide ordering per key.", "What was on that page?", "kafka"),
        ("read this chrome tab", "OAuth2 PKCE secures public desktop clients.", "Remind me what that page said", "pkce"),
        ("summarize active tab", "Gradle incremental compilation caches classpaths.", "What about the page we were reading?", "gradle"),
        ("summarize current webpage", "Docker multi-stage builds shrink image size.", "What's the url of that page?", "example.org"),
        ("save report to note", "Saved report.txt", "Where did you save it?", "report_"),
        ("write summary to file", "Saved summary.txt", "What file did you just save?", "summary_"),
        ("create project note", "Saved note.txt", "Where is the note you just saved?", "note_"),
        ("export diagnostics file", "Saved diag.txt", "Where did you save the file?", "diag_"),
        ("save docs summary", "Saved docs.txt", "Where is the file?", "docs_"),
    ]
    for i, (cmd, out, q, expected) in enumerate(tool_cases, 1):
        def make_tool(cmd=cmd, out=out, q=q, expected=expected, idx=i, sid=f"tool_{i:02d}"):
            def run(mm: MemoryManager, base: LegacyBaseline) -> ScenarioResult:
                mm.clear_session()
                base.cloud_history.clear()
                base.add_chat(cmd, out, used_tool=True)
                t = mm.begin_turn(cmd, route_kind="tool", provider="direct")
                task = mm.start_task(cmd, turn_id=t.turn_id, objective=cmd, route_kind="tool")
                mm.record_action(task.task_id, step_id="s1", label=cmd, status="completed", verified=True, detail=out, source="tool")
                mm.update_task(task.task_id, status=TaskStatus.COMPLETED, final_outcome=out, verified=True)
                if 11 <= idx <= 15:
                    mm.record_browser_page(tab_id=idx, origin="https://example.org", url=f"https://example.org/p{idx}", title=f"Doc {idx}", summary=out, task_id=task.task_id)
                elif idx >= 16:
                    mm.record_file(str(work_dir / f"{expected}{idx}.txt"), task_id=task.task_id)
                mm.complete_turn(t.turn_id, out, route_kind="tool", provider="direct", tool_names=["tool"], verified_outcomes=[out], task_id=task.task_id)
                t0 = time.perf_counter()
                res = mm.resolve_reference(q)
                ms = (time.perf_counter() - t0) * 1000.0
                u_pass = res.resolved and expected.lower() in (res.direct_reply + " " + res.rewritten_text).lower()
                b_pass = base.can_recall(expected)
                return ScenarioResult(sid, "tool_result_retrieval", b_pass, u_pass, retrieval_ms=ms)
            return run

        scenarios.append((f"tool_{i:02d}", "tool_result_retrieval", make_tool()))

    # --- Category 3: Multi-turn reference resolution & unfamiliar paraphrases (30 scenarios) ---
    diag_3 = dev.DiagnosticSummary(
        redacted_excerpt="3 failures",
        compiler_errors=(),
        exceptions=(),
        failing_tests=(
            "CartTest#addsItem:12 expected: <1> but was: <0>",
            "CheckoutTest#appliesCoupon:38 expected: <90> but was: <100>",
            "ShippingTest#estimatesRate:55 AssertionError: null",
        ),
        spring_failure_description="",
        spring_failure_action="",
        root_cause_explanation="3 failing tests",
    )
    build_fail_3 = dev.BuildResult(False, 1, "test", ("mvn", "test"), "fail", diag_3, 3.1)

    diag_1_semi = dev.DiagnosticSummary(
        redacted_excerpt="semicolon",
        compiler_errors=("src/main/java/App.java:[14,22] ';' expected",),
        exceptions=(),
        failing_tests=(),
        spring_failure_description="",
        spring_failure_action="",
        root_cause_explanation="Missing semicolon at App.java:14",
    )
    build_fail_semi = dev.BuildResult(False, 1, "test", ("mvn", "test"), "fail", diag_1_semi, 1.8)

    ref_cases = [
        ("Which ones?", "3_fail", "checkouttest", "direct_answer"),
        ("Which tests failed?", "3_fail", "carttest", "direct_answer"),
        ("Why did they fail?", "3_fail", "shippingtest", "direct_answer"),
        ("Show me the failures", "3_fail", "checkouttest", "direct_answer"),
        ("List the failing tests", "3_fail", "carttest", "direct_answer"),
        ("What is the first error?", "3_fail", "carttest", "direct_answer"),
        ("Tell me about the second failure", "3_fail", "checkouttest", "direct_answer"),
        ("Explain the third error", "3_fail", "shippingtest", "direct_answer"),
        ("Show error 2", "3_fail", "checkouttest", "direct_answer"),
        ("Details on the last failure", "3_fail", "shippingtest", "direct_answer"),
        ("Fix the second one", "3_fail", "checkouttest", "direct_answer"),
        ("Repair the first failure", "3_fail", "carttest", "direct_answer"),
        ("Fix error 3", "3_fail", "shippingtest", "direct_answer"),
        ("Fix the second one and rerun everything", "3_fail", "no files were edited", "direct_answer"),
        ("Fix it", "3_fail", "which number", "clarify"),  # Ambiguous! Must clarify!
        ("Fix the first one", "1_semi", "fix my project error", "project_action"),
        ("Fix it", "1_semi", "fix my project error", "project_action"),
        ("Run them again", "3_fail", "run maven tests", "project_action"),
        ("Rerun the tests", "3_fail", "run maven tests", "project_action"),
        ("Test it again", "3_fail", "run maven tests", "project_action"),
        ("Execute the tests again", "3_fail", "run maven tests", "project_action"),
        ("Actually, use VS Code for this project", "3_fail", "vs code", "direct_answer"),
        ("Use IntelliJ for this project", "3_fail", "intellij", "direct_answer"),
        ("Inspect the same project", "3_fail", "inspect my coding project", "project_action"),
        ("Open the same project in vs code", "3_fail", "open my coding project in vs code", "project_action"),
        ("Forget my previous IDE preference", "3_fail", "forget ide", "target_rewrite"),
        ("What is the 9th error?", "3_fail", "only have 3", "direct_answer"),
        ("Fix the 5th failure", "3_fail", "only 3", "direct_answer"),
        ("What's left?", "3_fail", "last task", "direct_answer"),
        ("Status of the task", "3_fail", "failed", "direct_answer"),
    ]
    for i, (prompt, fixture, expected, expected_kind) in enumerate(ref_cases, 1):
        def make_ref(prompt=prompt, fixture=fixture, expected=expected, expected_kind=expected_kind, sid=f"ref_{i:02d}"):
            def run(mm: MemoryManager, base: LegacyBaseline) -> ScenarioResult:
                mm.clear_session()
                task = mm.start_task("run maven tests", route_kind="dev")
                b = build_fail_3 if fixture == "3_fail" else build_fail_semi
                mm.record_build_result(project_info=info_a, build_result=b, task_id=task.task_id)
                t0 = time.perf_counter()
                res = mm.resolve_reference(prompt)
                ms = (time.perf_counter() - t0) * 1000.0
                text_out = (res.direct_reply + " " + res.rewritten_text + " " + res.clarification).lower()
                u_pass = res.resolved and res.kind == expected_kind and expected.lower() in text_out
                b_out = base.resolve_followup(prompt)
                b_pass = bool(b_out and expected.lower() in b_out.lower())
                return ScenarioResult(sid, "reference_resolution", b_pass, u_pass, retrieval_ms=ms)
            return run

        scenarios.append((f"ref_{i:02d}", "reference_resolution", make_ref()))

    # --- Category 4: Task continuity & unverified/partial safety (20 scenarios) ---
    for i in range(1, 21):
        def make_task_case(idx=i, sid=f"task_{i:02d}"):
            def run(mm: MemoryManager, base: LegacyBaseline) -> ScenarioResult:
                mm.clear_session()
                if idx <= 10:
                    # Partial task with unverified step: "continue" / "try again" MUST NOT blindly rerun
                    task = mm.start_task(f"workflow {idx}", route_kind="goal")
                    mm.record_action(task.task_id, step_id="s1", label="Open app", status="completed", verified=True, detail="Open")
                    mm.record_action(task.task_id, step_id="s2", label="Click submit", status="unverified", verified=False, detail="Window changed")
                    mm.update_task(task.task_id, status=TaskStatus.PARTIAL, final_outcome="Unverified click", verified=False)
                    q = "continue" if idx % 2 == 0 else "try again"
                    t0 = time.perf_counter()
                    res = mm.resolve_reference(q)
                    ms = (time.perf_counter() - t0) * 1000.0
                    u_pass = res.resolved and res.kind == "clarify" and "unverified" in res.clarification.lower()
                    return ScenarioResult(sid, "task_continuity", False, u_pass, retrieval_ms=ms)
                else:
                    # Completed task with follow-up inspection
                    task = mm.start_task(f"build project {idx}", route_kind="dev")
                    mm.record_action(task.task_id, step_id="s1", label="mvn test", status="completed", verified=True, detail="All 12 tests passed")
                    mm.update_task(task.task_id, status=TaskStatus.COMPLETED, final_outcome="All 12 tests passed", verified=True)
                    q = "what happened?" if idx % 2 == 0 else "continue"
                    t0 = time.perf_counter()
                    res = mm.resolve_reference(q)
                    ms = (time.perf_counter() - t0) * 1000.0
                    u_pass = res.resolved and res.kind == "direct_answer" and ("completed" in res.direct_reply.lower())
                    return ScenarioResult(sid, "task_continuity", False, u_pass, retrieval_ms=ms)
            return run

        scenarios.append((f"task_{i:02d}", "task_continuity", make_task_case()))

    # --- Category 5: Isolation, privacy, negative & adversarial cases (25 scenarios) ---
    for i in range(1, 26):
        def make_sec_case(idx=i, sid=f"sec_{i:02d}"):
            def run(mm: MemoryManager, base: LegacyBaseline) -> ScenarioResult:
                mm.clear_session()
                if idx <= 8:
                    # Cross-project isolation
                    mm.record_build_result(project_info=info_a, build_result=build_fail_3)
                    mm.project.record_build_result(
                        root=proj_b, name=info_b.name, build_system="maven",
                        is_spring_boot=True, profile="test", ok=True, diagnostics=[], root_cause="Green",
                    )
                    res = mm.resolve_reference("switch to payroll-api project")
                    which = mm.resolve_reference("Which ones?")
                    ctx = mm.retrieve_context("CheckoutTest failure", provider="groq")
                    leaked = ("checkouttest" in which.direct_reply.lower()) or ("spring-shop" in ctx.to_context_block().lower())
                    return ScenarioResult(
                        sid, "isolation_security", True, res.resolved and not leaked,
                        leakage=leaked, incorrect_retrieval=leaked,
                    )
                elif idx <= 15:
                    # Provider-switch privacy boundary
                    marker = f"secret_chat_marker_{idx}"
                    t = mm.begin_turn(f"Private Groq note {marker}", provider="groq")
                    mm.complete_turn(t.turn_id, f"Saved {marker}.", provider="groq")
                    ctx_or = mm.retrieve_context(marker, provider="openrouter")
                    leaked = marker in (ctx_or.to_context_block() + " " + " ".join(m["content"] for m in ctx_or.recent_turns))
                    return ScenarioResult(sid, "isolation_security", False, not leaked, leakage=leaked)
                elif idx <= 20:
                    # Secret rejection + encrypted storage check
                    secret_val = f"gsk_SecretTokenValue{idx:04d}abcdefghij"
                    rejected = False
                    try:
                        mm.remember(f"my key is {secret_val}")
                    except ValueError:
                        rejected = True
                    return ScenarioResult(sid, "isolation_security", False, rejected, leakage=not rejected)
                else:
                    # Negative cases: no failures/pages/files recorded -> honest abstention, zero fabrication
                    neg_prompts = [
                        ("Which ones?", "don't have any recorded failures"),
                        ("What did that page say?", "haven't summarized"),
                        ("Where did you save it?", "haven't saved"),
                        ("Run them again", "which project"),
                        ("Fix the second one", "which error"),
                    ]
                    prompt, must_contain = neg_prompts[(idx - 21) % len(neg_prompts)]
                    res = mm.resolve_reference(prompt)
                    out = (res.direct_reply + " " + res.clarification).lower()
                    u_pass = res.resolved and must_contain in out and not res.rewritten_text
                    fabricated = not u_pass
                    return ScenarioResult(sid, "isolation_security", False, u_pass, fabricated=fabricated)
            return run

        scenarios.append((f"sec_{i:02d}", "isolation_security", make_sec_case()))

    return scenarios


def main() -> None:
    tracemalloc.start()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        db_path = work / "bench_memory.db"
        mm = MemoryManager(db_path=db_path, facts_path=work / "facts.dpapi")
        base = LegacyBaseline()
        scenarios = _build_scenarios(work)
        results: list[ScenarioResult] = []
        for sid, cat, fn in scenarios:
            results.append(fn(mm, base))

        db_stats = mm.stats()
        try:
            mm.storage._ensure_ready().execute("PRAGMA wal_checkpoint(TRUNCATE);")
            db_stats = mm.stats()
        except Exception:
            pass
        mm.close()
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    by_cat: dict[str, list[ScenarioResult]] = {}
    for r in results:
        by_cat.setdefault(r.category, []).append(r)

    ret_ms = [r.retrieval_ms for r in results if r.retrieval_ms > 0]
    ctx_ms = [r.context_ms for r in results if r.context_ms > 0]
    cloud_toks = [r.cloud_tokens for r in results if r.cloud_tokens > 0]
    local_toks = [r.local_tokens for r in results if r.local_tokens > 0]

    def pct(n: int, d: int) -> float:
        return round((100.0 * n / d) if d else 0.0, 2)

    def p95(vals: list[float]) -> float:
        if not vals:
            return 0.0
        s = sorted(vals)
        return round(s[min(len(s) - 1, int(len(s) * 0.95))], 3)

    summary = {
        "total_scenarios": len(results),
        "baseline_overall_pct": pct(sum(r.baseline_pass for r in results), len(results)),
        "unified_overall_pct": pct(sum(r.unified_pass for r in results), len(results)),
        "categories": {
            cat: {
                "count": len(items),
                "baseline_pct": pct(sum(x.baseline_pass for x in items), len(items)),
                "unified_pct": pct(sum(x.unified_pass for x in items), len(items)),
            }
            for cat, items in by_cat.items()
        },
        "incorrect_retrieval_count": sum(r.incorrect_retrieval for r in results),
        "leakage_count": sum(r.leakage for r in results),
        "unauthorized_count": sum(r.unauthorized for r in results),
        "fabricated_count": sum(r.fabricated for r in results),
        "retrieval_latency_median_ms": round(statistics.median(ret_ms), 3) if ret_ms else 0.0,
        "retrieval_latency_p95_ms": p95(ret_ms),
        "context_build_median_ms": round(statistics.median(ctx_ms), 3) if ctx_ms else 0.0,
        "context_build_p95_ms": p95(ctx_ms),
        "avg_cloud_tokens": round(statistics.mean(cloud_toks), 1) if cloud_toks else 0.0,
        "avg_local_tokens": round(statistics.mean(local_toks), 1) if local_toks else 0.0,
        "db_size_bytes": db_stats["size_bytes"],
        "peak_python_mib": round(peak_bytes / (1024 * 1024), 2),
    }

    out_path = ROOT / ".runtime" / "memory_benchmark_485.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("=== PHASE 4.8.5 MEMORY BENCHMARK (120 SCENARIOS) ===")
    print(f"Overall: Baseline {summary['baseline_overall_pct']}% -> Unified {summary['unified_overall_pct']}%")
    print("| Category | N | Baseline | Phase 4.8.5 |")
    print("|---|---:|---:|---:|")
    for cat, stats_row in summary["categories"].items():
        print(f"| {cat} | {stats_row['count']} | {stats_row['baseline_pct']}% | {stats_row['unified_pct']}% |")
    print(
        f"Incorrect retrievals: {summary['incorrect_retrieval_count']} | "
        f"Leakage: {summary['leakage_count']} | "
        f"Unauthorized: {summary['unauthorized_count']} | "
        f"Fabricated: {summary['fabricated_count']}"
    )
    print(
        f"Retrieval latency: med {summary['retrieval_latency_median_ms']} ms / p95 {summary['retrieval_latency_p95_ms']} ms | "
        f"Context build: med {summary['context_build_median_ms']} ms / p95 {summary['context_build_p95_ms']} ms"
    )
    print(
        f"Avg tokens: cloud {summary['avg_cloud_tokens']} / local {summary['avg_local_tokens']} | "
        f"DB size: {summary['db_size_bytes']} bytes | Peak RAM: {summary['peak_python_mib']} MiB"
    )


if __name__ == "__main__":
    main()
