"""Fresh synthetic English prompts. The model receives only the prompt and its normal tool menu."""
import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path


def cases():
    apps = ("chrome", "notepad", "paint", "spotify")
    groups = {
        "open": [
            "Could you get A running for me?", "A please, start it up.",
            "Fire up A when you get a chance.", "I need a fresh launch of A.",
            "Let's get A open.", "Boot up A for me please.", "Launch A now if you can.",
            "Would you mind opening A?", "Get me started with A, please open it.",
        ],
        "focus": [
            "Bring A back to the foreground.", "Put A in front of everything else.",
            "Jump over to the existing A window.", "Switch me back to A.",
            "Give keyboard focus to A.", "I want A at the front of my windows.",
            "Take me to A, it is already running.", "Make A the active window.",
            "Can you select my existing A window?",
        ],
        "check": [
            "Is A up at the moment?", "Find out whether A is running.",
            "Do I have A open already?", "Could you tell me if A is active?",
            "Check on A without launching it.", "Is there an A window anywhere?",
            "Just check whether I started A.", "See if A is open for me.",
            "Tell me whether A is currently running.",
        ],
        "open/check": ["Start A and afterwards check whether B is running.",
                       "Please open A first, then see if B is up.",
                       "Launch A, then check on B."],
        "check/focus": ["Check if A is up then switch to B.",
                        "Is A running? Then bring B to the foreground.",
                        "Check A and give focus to B."],
        "none": ["Explain what A does.", "Do not open A.", "What are the alternatives to A?",
                 "Leave A alone.", "Write a poem about A.", "How do I install A?"],
    }
    for group, patterns in groups.items():
        for i, phrase in enumerate(patterns):
            for j in range(3):
                a, b = apps[(i+j)%4], apps[(i+j+1)%4]
                text = re.sub(r"\bB\b", b, re.sub(r"\bA\b", a, phrase))
                expected = [] if group == "none" else list(zip(group.split("/"), (a,b)))
                yield text, expected


def predict(text):
    import planner_worker as pw
    messages = [{"role":"system","content":pw.SYSTEM},{"role":"user","content":text}]
    return json.loads(pw.complete(messages, mode="desktop"))["plan"]


def run(path):
    os.environ["GWEN_PROVIDER"] = "local"
    with path.open("x", encoding="utf8") as output:
        for text, _ in cases():
            row = [text, predict(text)]
            print(json.dumps(row), file=output, flush=True)


def score(path):
    os.environ["GWEN_PROVIDER"] = "local"
    import planner
    import general_reasoner as gr
    from unittest.mock import patch
    results = dict(json.loads(line) for line in path.read_text(encoding="utf8").splitlines())
    from threading import Event
    from unittest.mock import Mock
    if set(results) != {prompt for prompt,_ in cases()}:
        raise ValueError("Incomplete or unexpected inference corpus")
    counts = Counter()
    for text, expected in cases():
        raw = results[text]
        actual = [planner.COMMANDS[c] for c in raw]
        accepted = []
        def simulate(step, *args, **kwargs):
            accepted.append((step.args["action"], step.args.get("app","")))
            return True, "Simulated readback."
        with (patch.object(gr.aa, "get_mode", return_value=gr.aa.AgentMode.AGENT),
              patch.object(gr.tool_bridge,"registry",return_value=None),
              patch.object(gr,"execute_step",side_effect=simulate),
              patch.object(gr,"record_last_verified_trace"),
              patch.object(gr,"_call_cloud_json",side_effect=AssertionError)):
            plan = gr.desktop_plan(text, raw) if raw else None
            if plan and plan.mode == "execute":
                gr.reason_and_execute(text, cancel=Event(), progress=Mock(), approve=lambda _:True,
                                      notify=Mock(), plan=plan, local_plan=True)
        counts["total"] += 1
        counts["raw_exact"] += actual == expected
        counts["accepted_exact"] += accepted == expected
        counts["wrong_mutating_plans"] += accepted != expected and any(v in ("open","focus") for v,_ in accepted)
        counts["abstentions"] += not accepted and bool(expected)
        counts["negative_correct"] += not accepted and not expected
    print(dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path",type=Path)
    parser.add_argument("--score",action="store_true")
    args = parser.parse_args()
    if not args.score:
        run(args.path)
    score(args.path)
