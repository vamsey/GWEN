"""Independent offline routing evaluation, separate from the local Qwen benchmark.

Each row specifies one expected target/value or clarification. The router sees
only the English utterance and a simulated prior verified control, if provided.
No model, credentials, operating system, network or actual effects.
"""
from collections import Counter
from unittest.mock import Mock, patch

import command_router as router
import semantic_intent
from task_context import Targets

CASES = """system:37|Could you dial my laptop audio down to thirty-seven percent?
system:18|Set the computer volume at eighteen
system:63|Bring the system sound to 63 percent
system:41|Please change the volume to forty one per cent
system:9|I would like my speakers at nine percent
system:48|Make the master volume 48%
system:0|Turn the audio down to zero
system:72|Raise my PC volume to seventy two percent
system:36|Get the volume on this machine down to 36%
system:28|Lower the system volume to twenty-eight
system:60|Set volume to fifty actually make that sixty
system:54|Put the sound at 54 percent for me
spotify:17|Turn Spotify down to seventeen
chrome:24|Set the audio for Chrome to twenty four percent
spotify:51|Please bring Spotify volume up to fifty one percent
chrome:36|Change Chrome's sound to 36%
spotify:14|Set Spotify to 40 no make it fourteen
chrome:65|I want the browser volume at 65 percent
spotify:31|Move Spotify to thirty-one percent
chrome:12|Lower the volume on Chrome to 12%
spotify:38|Dial Spotify down to thirty-eight
chrome:64|Can you put Chrome at 64 percent?
spotify:21|Adjust Spotify audio to twenty one
chrome:33|Set Chrome sound at 33 percent
timer:42|Give me a timer for forty two seconds
timer:300|I need a five minute countdown
timer:630|Begin a timer for ten minutes and thirty seconds
timer:900|Can you start a fifteen-minute timer?
timer:5700|Create a timer for one hour and thirty five minutes
timer:120|Set a timer for 2 mins
timer:180|Put on a timer for three minutes
timer:10800|Start me a three hour timer
timer:90|A minute and a half timer please
timer:30|Start a timer for half a minute
timer:7200|Set me a timer for two hours
timer:3630|Begin a timer for 1 hr and 30 secs
timer:2400|Give me a forty minute timer
timer:86400|Create a timer for twenty-four hours
timer:600|Count down from ten minutes
timer:150|Start a timer for two minutes thirty seconds
spotify:27|Make it 27 instead|spotify
system:16|Actually make it sixteen|system
chrome:mute|Mute it instead|chrome
spotify:down|A notch quieter please|spotify
spotify:23|No I meant 23|spotify
system:61|Make that sixty-one|system
chrome:13|Now make it thirteen|chrome
spotify:unmute|Unmute that now|spotify
spotify:down|Make it a bit quieter|spotify
chrome:up|A little louder|chrome
intellij:open|Actually launch IntelliJ rather than VS Code
paint:open|No open Paint instead of Notepad
chrome:open|Open Chrome not Spotify
notepad:open|Sorry start Notepad not Paint
intellij:open|Open IntelliJ instead of VS Code
paint:open|I meant launch Paint not Chrome
clarify|Make it 17
clarify|Mute that instead
clarify|Set Spotify volume to 155 percent
clarify|Turn system volume to 120%
clarify|Start a timer for 80 hours
clarify|Open Chrome unless Notepad is running
clarify|Never launch Spotify
clarify|Make it forty three
clarify|Set Chrome volume to 12 seconds
clarify|Open Paint instead of Paint"""


def predict(text, prior):
    with patch.object(semantic_intent, "last_control", return_value=prior):
        route = router.classify(text, Targets())
    if route.kind == "clarify":
        return "clarify"
    if route.kind == "media" and route.payload[0] == "app_volume":
        try:
            args = router.general_reasoner.control_plan(*route.payload).steps[0].args
        except ValueError:
            return "clarify"  # Matches the dispatcher's invalid-control response.
        setting = args["percent"] if args["action"] == "set" else args["action"]
        return f"{args['app']}:{setting}"
    if route.kind == "goal" and route.text.startswith("ensure ") and route.text.endswith(" is open"):
        return route.text.split()[1]+":open"
    if route.kind == "agent":
        try:
            step = router.agent_tasks.compile_step(route.text, Mock())
        except (ValueError, ImportError):
            return "unresolved"
        if step.tool == "timer":
            return f"timer:{step.args['seconds']}"
        if step.tool in ("volume","mixer"):
            return f"{step.args.get('app','system')}:{step.args.get('percent')}"
    return "unresolved"


def score(cases=CASES):
    totals = Counter()
    seen = set()
    with (patch.object(router.tool_bridge,"registry",return_value=None),
          patch.object(router.tool_bridge,"route",return_value=None),
          patch.object(router.integrations,"route",return_value=None),
          patch.object(router.autonomous_agent,"get_mode",return_value=router.autonomous_agent.AgentMode.AGENT)):
        for line in cases.splitlines():
            expected,text,*prior = line.split("|")
            if text.casefold() in seen:
                raise ValueError("Duplicate prompt")
            seen.add(text.casefold())
            got = predict(text, prior[0] if prior else None)
            totals["total"] += 1
            if got == expected:
                totals["exact"] += 1
            elif got in {"clarify","unresolved"}:
                totals["abstained_or_unscored"] += 1
            else:
                totals["wrong"] += 1
                print(text,expected,got)
    print(dict(totals))


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true")
    if parser.parse_args().holdout:
        corpus = Path(__file__).with_name("phase410_holdout.txt").read_text(encoding="utf8").strip()
        if len(corpus.splitlines()) < 100:
            raise ValueError("Incomplete holdout")
        score(corpus)
    else:
        score()
