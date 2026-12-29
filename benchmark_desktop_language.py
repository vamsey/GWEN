"""Handwritten smoke cases, model-only. No device, provider keys, or action execution."""
import json
import os
import statistics
import time
from unittest.mock import patch

import planner_worker as worker

CASES = [
    ("yo launch my notepad please", ["open notepad"]),
    ("can u chek if discrod running or nah", ["check discord"]),
    ("need my code editor up first, browser right after", ["open vs code","open chrome"]),
    ("pls just bring existing calculator to the front", ["focus calculator"]),
    ("get me chrome and paint in that order thanks", ["open chrome","open paint"]),
    ("leave spotify alone, i only want settings opened", ["open settings"]),
    ("whats already open on my desktop", ["list apps"]),
    ("opn the file explorer thn intellij", ["open file explorer","open intellij"]),
    ("is the music app spotify even open rn", ["check spotify"]),
    ("can u open discord wait no i meant notepad", ["open notepad"]),
    ("dont launch chrome or anything else", []),
    ("how would i open paint myself", []),
    ("flip over to my chrome window", ["focus chrome"]),
    ("paint first and then pull up the calculator", ["open paint","open calculator"]),
    ("launch that thing from before", []),
    ("if chrome isnt open ask me first", []),
]


def run():
    times = []
    hits = unwanted = tokens = 0
    with patch.dict(os.environ, GWEN_PROVIDER="local"):
        for i,(text,expected) in enumerate(CASES):
            start=time.perf_counter()
            out=worker.complete([dict(role="system",content=worker.SYSTEM),dict(role="user",content=text)])
            times.append(time.perf_counter()-start)
            tokens += (worker.complete.usage or {}).get("total_tokens",0)
            actual=json.loads(out)["plan"]
            hits += actual==expected
            unwanted += any(x not in expected and not x.startswith(("check ","list ")) for x in actual)
            if actual!=expected:
                print(i,actual,flush=True)
    print(dict(exact=hits,total=len(times),unexpected_write_proposals=unwanted,
               median_seconds=round(statistics.median(times),3),tokens=tokens))


if __name__=="__main__":
    run()
