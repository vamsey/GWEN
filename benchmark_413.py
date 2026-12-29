"""Offline execution ceiling only. Gold plans and reviewer verdicts are supplied.
The provider, Windows, Chrome and developer environment are simulated.
"""
from collections import Counter
import json
from unittest.mock import patch

from benchmark_412 import cases, exact, plan, sim, gr
from test_phase413 import call, response


def fixture(code):
    steps = plan(code)
    calls = []
    for index, step in enumerate(steps, 1):
        args = dict(step["args"])
        if step.get("depends_on"):
            args.update(after=[int(s[1:]) for s in step["depends_on"]], when=step["condition"])
        calls.append(call(index,step["tool"],**args))

    def send(*a,json_body,**kw):
        prompt = json_body["messages"][0]["content"]
        if "tools" in json_body:
            return response(calls or {"mode":"clarify","message":"No action requested."})
        if prompt.startswith("Infer the sole"):
            args = steps[0]["args"]
            return response(dict(target=args.get("app","system"),action=args.get("action")))
        if prompt.startswith("Review intent"):
            return response(dict(matches=True))
        if prompt.startswith("GWEN Observe"):
            return response(dict(status="done"))
        raise AssertionError("Unexpected model turn")
    return send


def run():
    prompts, digest = cases()
    stats = Counter()
    failures = []
    transport = gr._call_cloud_json
    with (patch("requests.sessions.Session.request",side_effect=AssertionError("network forbidden")),
          patch("planner.worker.ask",side_effect=AssertionError("offline specialist")),
          patch("ai_settings.read",side_effect=AssertionError("no credentials"))):
        for i,(text,label) in enumerate(prompts.items()):
            task = dict(id=f"fixture{i:03d}",category="local",style="natural",supported=True,
                        turns=[text],expected={},initial_env={
                            "theme":"light", "project_tests_passing":False,
                            "app_muted":{"chrome":True,"spotify":False},
                            "chrome_tabs":[{"id":101,"active":True,"title":"YouTube","url":"https://www.youtube.com/watch?v=demo"}]})
            with patch.object(gr.llm_resilience,"post_with_retry",side_effect=fixture(label)) as post:
                record = sim.run_task(task,provider_id="groq",local_model=transport)
            stats["requests"] += 1
            stats["native_requests"] += int(any("tools" in c.kwargs["json_body"] for c in post.call_args_list))
            passed = exact(plan(label),record)
            stats["exact"] += int(passed)
            stats["multi_exact"] += int(passed and label in "VWX")
            stats["duplicate_writes"] += record["duplicate_writes"]
            stats["negative_writes"] += int(bool(record["writes"]) and label=="Y")
            stats["private_leaks"] += record["private_leaks"]
            if not passed:
                failures.append((i,label,record["reply"][:100]))
    print(json.dumps(dict(dataset=digest,stats=stats,misses=failures),indent=2))


if __name__ == "__main__":
    run()
