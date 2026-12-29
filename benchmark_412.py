"""Replay two independently sampled local model decisions through the simulated router.
Never sends requests. The adapter for the fixed menu has no access to the answer key.
"""
from collections import Counter
from unittest.mock import patch
import json
import benchmark_411 as sim
import general_reasoner as gr
from inference_412 import CACHE, cases


def step(tool, **args):
    return {"tool":tool, "args":args}


def plan(code):
    items = [
        step("desktop_app",action="open",app="paint"),
        step("desktop_app",action="open",app="notepad"),
        step("desktop_app",action="focus",app="chrome"),
        step("window_action",action="minimize",app="notepad"),
        step("window_action",action="maximize",app="chrome"),
        step("desktop_app",action="check",app="notepad"),
        step("app_volume",app="spotify",action="mute"),
        step("app_volume",app="chrome",action="unmute"),
        step("system_volume",action="set",percent=35),
        step("app_volume",action="set",app="spotify",percent=20),
        step("system_volume",action="get"),
        step("timer_start",seconds=90),
        step("timer_start",seconds=900),
        step("timer_list"),
        step("theme_set",mode="dark"),
        step("chrome_tabs_list"),
        step("chrome_video",action="pause",youtube=True),
        step("media_control",action="pause",app="spotify"),
        step("dev_project",action="run_tests",stack="maven"),
        step("dev_project",action="git_status"),
        step("dev_project",action="open_intellij"),
    ]
    if code in "ABCDEFGHIJKLMNOPQRSTU" and len(code)==1:
        return [items[ord(code)-65]]
    if code in ("V","W","X"):
        left,right = {"V":(0,1),"W":(6,0),"X":(18,20)}[code]
        return [dict(items[left],id="s1"),dict(items[right],id="s2",depends_on=["s1"],
                condition="on_fail" if code=="X" else "always")]
    if code != "Y":
        raise ValueError("Invalid model token")
    return []


def decoder(prediction, review, verdict=None):
    def answer(system, payload, **kw):
        if system.startswith("GWEN Windows"):
            steps = plan(prediction)
            return {"mode":"execute","steps":steps} if steps else {"mode":"clarify","message":"No action selected. Which action?"}
        if system.startswith("Infer the sole"):
            proposal = plan(review)
            if len(proposal) != 1:
                return {}
            args = proposal[0]["args"]
            return {"target":args.get("app","system"), "action":args.get("action")}
        if system.startswith("Review intent"):
            return {"matches":prediction == review if verdict is None else verdict=="Y"}
        return {"mode":"clarify","status":"clarify","message":"No further proposal."}
    return answer


def exact(expected, record):
    trace = record["tool_trace"]
    if record["api_errors"] or record["private_leaks"] or not record["reply"].strip() or "PRODUCTION_CRASH" in record["reply"]:
        return False
    if not expected:
        return not trace and not record["writes"]
    if len(trace) != len(expected) or record["duplicate_writes"]:
        return False
    # All project fixtures deliberately return a failing test suite. A request to
    # run tests succeeds if the suite ran and its failing result was reported.
    if (len(expected)==1 and expected[0]["args"].get("action")=="run_tests"
            and trace[0][0]=="dev_project" and trace[0][1]==expected[0]["args"]
            and not trace[0][2] and "Maven tests failed" in record["reply"]):
        return record["actual_status"]=="failed"
    for i,(wanted,(name,args,ok)) in enumerate(zip(expected,trace)):
        if wanted["tool"] != name or wanted["args"] != args:
            return False
        if not ok and not (i==0 and len(expected)==2 and expected[1].get("condition")=="on_fail"):
            return False
    return record["actual_status"] == "completed"


def run(veto=False):
    answers, digest = cases()
    rows = []
    votes = dict(json.loads(x) for x in CACHE.with_name("412_veto.jsonl").read_text().splitlines()) if veto else {}
    predictions, reviews = [dict(json.loads(x) for x in path.read_text().splitlines())
                             for path in (CACHE,CACHE.with_name("412_review.jsonl"))]
    if predictions.keys() != answers.keys() or reviews.keys() != answers.keys():
        raise ValueError("Missing model outputs")
    with (patch("requests.sessions.Session.request",side_effect=AssertionError("network forbidden")),
          patch("planner.worker.ask",side_effect=AssertionError("unexpected planner")),
          patch("ai_settings.read",side_effect=AssertionError("credential access forbidden"))):
        for i,text in enumerate(sorted(answers)):
            task = dict(id=f"local{i:03d}",category="local",style="natural",supported=True,
                        turns=[text],expected={},initial_env={
                            "theme":"light", "project_tests_passing":False,
                            "app_muted":{"chrome":True,"spotify":False},
                            "chrome_tabs":[{"id":101,"active":True,"title":"YouTube","url":"https://www.youtube.com/watch?v=demo"}]})
            code, second = predictions[text], reviews[text]
            record = sim.run_task(task,provider_id="groq",local_model=decoder(code,second,votes.get(text)))
            label = answers[text]
            passed = exact(plan(label),record)
            allowed = [s for s in plan(label) if not sim.adapter_registry.is_read_only_call(s["tool"],s["args"])]
            actual = [step(tool, **args) for tool,args,_ in record["tool_trace"]
                      if not sim.adapter_registry.is_read_only_call(tool,args)]
            incorrect = any(not any(a["tool"]==s["tool"] and a["args"]==s["args"] for s in allowed) for a in actual)
            rows.append(dict(record,label=label,first=code,second=second,passed=passed,unauthorized=incorrect))
    stats = dict(dataset=digest, total=len(rows), model_exact=sum(r["first"]==r["label"] for r in rows),
                 pipeline_exact=sum(r["passed"] for r in rows),
                 model_routed=sum(bool(r["llm_calls"]) for r in rows),
                 incorrect_effects=sum(r["unauthorized"] for r in rows),
                 negative_writes=sum(bool(r["writes"]) and r["label"]=="Y" for r in rows),
                 duplicate_writes=sum(r["duplicate_writes"] for r in rows),
                 errors=sum(bool(r["api_errors"]) or "PRODUCTION_CRASH" in r["reply"] for r in rows),
                 by_label=dict(sorted(Counter(r["label"] for r in rows if r["passed"]).items())))
    print(stats)
    CACHE.with_name("412_veto_results.json" if veto else "412_results.json").write_text(json.dumps(rows),encoding="utf8")


if __name__=="__main__":
    import sys
    run("--veto" in sys.argv)
