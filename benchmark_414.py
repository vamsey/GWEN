"""500 template-generated language regressions. No supplied plans or real device effects.

This measures local routing only. It is not an independent model benchmark.
"""
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

import autonomous_agent as aa
import command_router as router
from task_context import Targets

APPS = {"spotfy":"spotify", "chorme":"chrome", "discrod":"discord", "notpad":"notepad", "intellj":"intellij"}
AUDIO = {"spotfy":"spotify","chorme":"chrome","discrod":"discord","firefx":"firefox","vlc":"vlc"}


def cases():
    for bad, app in APPS.items():
        for prefix in ("opn", "opne", "lanch", "lnch", "strt"):
            for end in ("", " pls", " plz"):
                yield "typos", f"{prefix} {bad}{end}", [("desktop_app", "open",app,None)]
        for other, target in APPS.items():
            if app == target:
                continue
            for correction in ("nah","wait no","i meant"):
                if correction == "i meant" and target not in ("chrome","spotify"):
                    continue
                yield "correction",f"opn {bad} {correction} {other}",[("desktop_app","open",target,None)]
        for prefix in ("dnt opn","dont opn","never opn","dnt clse","dnt mute"):
            yield "negative",f"{prefix} {bad}",[]
        for other in APPS:
            if bad != other:
                yield "ambiguous", f"opn {bad} or {other}", []
        yield "ambiguous",f"opn {bad} or vlc",[]
    for bad, app in AUDIO.items():
        for value in (0,17,35,62,100):
            for frame in ("{a} vol {n}", "seet {a} vlume {n}", "mak {a} volum to {n}"):
                yield "fragments",frame.format(a=bad,n=value),[("app_volume","set",app,value)]
        for prefix in ("bro","bruhh","gwn","ven","hey gwen"):
            for act in ("mute","unmute"):
                yield "slang",f"{prefix} {act} {bad}",[("app_volume",act,app,None)]
            for idiom in ("too loud","is way too loud","iz too damn loud rn"):
                yield "implicit", f"{prefix} {bad} {idiom}", [("app_volume","down",app,15)]
        for phrase in ("do same for","now do same for","the same on","and same with","make same for"):
            for end in ("", " pls"):
                yield "followup", f"{phrase} {bad}{end}", [("app_volume","set",app,37)]
    for bad in ("spotfy","chorme","discrod"):
        for value in range(20,45):
            app = AUDIO[bad]
            yield "compound", f"opn {bad} nd set it to {value}", [
                ("desktop_app","open",app,None), ("app_volume","set",app,value)]
    for bad in ("spotfy","chorme"):
        yield "correction", f"opn notpad nahh {bad}", [("desktop_app","open",AUDIO[bad],None)]


def run():
    rows = list(cases())
    assert len(rows) == len({x[1] for x in rows}) == 500, len(rows)
    counts, misses = Counter(), []
    targets = Targets()
    targets.memory = SimpleNamespace(last_language_control=("prior","system","set",37))
    prior = SimpleNamespace(task_id="prior",verified=True,route_kind="informal")
    with patch.object(aa,"get_mode",return_value=aa.AgentMode.AGENT), patch(
            "semantic_intent.previous_task", return_value=prior), patch.object(
            router.tool_bridge,"registry",return_value=None), patch.object(
            router.general_reasoner,"_active_cloud_provider",return_value=None):
        for group, text, expected in rows:
            route = router.classify(text, targets)
            actual = None
            if route.kind == "clarify":
                actual = []
            if route.kind == "informal":
                actual = [(s.tool,s.args.get("action"),s.args.get("app"),s.args.get("percent"))
                          for s in route.payload.steps]
                if len(actual)==2 and route.payload.steps[1].depends_on != ("s1",):
                    actual = None
            if actual != expected:
                misses.append((text,route.kind,actual,expected))
            else:
                counts[group] += 1
    print(sum(counts.values()),"/",len(rows),dict(counts))
    for miss in misses[:8]:
        print(miss)
    return len(misses)


if __name__ == "__main__":
    raise SystemExit(bool(run()))

