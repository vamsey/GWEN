"""Local planner accuracy test. No application actions or remote calls."""
import asyncio
import os
import time
import statistics
from planner_worker import plan

CASES = [
    ("List apps and check File Explorer", ["list apps","check file explorer"]),
    ("Open Notepad then list apps", ["open notepad","list apps"]),
    ("Open Chrome and Notepad", ["open chrome","open notepad"]),
    ("Check Chrome then focus File Explorer", ["check chrome","focus file explorer"]),
    ("Open Paint and Notepad", ["open paint","open notepad"]),
    ("Switch to Chrome then check Spotify", ["focus chrome","check spotify"]),
    ("Open Settings and then switch to Chrome", ["open settings","focus chrome"]),
    ("Open Notepad and check Calculator", ["open notepad","check calculator"]),
    ("List apps and check Chrome", ["list apps","check chrome"]),
    ("Open File Explorer then check Notepad", ["open file explorer","check notepad"]),
]


async def main():
    import psutil
    os.environ["GWEN_PROVIDER"] = "local"
    process = psutil.Process()
    times = []
    passed = 0
    for request, expected in CASES*2:
        start = time.monotonic()
        try:
            actual = await plan(request)
        except Exception:
            actual = None
        times.append(time.monotonic()-start)
        passed += actual == expected
        print(request, actual, round(times[-1],2), flush=True)
    print("Correct", passed, "/",len(times), "First seconds", round(times[0],2),
          "Warm median seconds", round(statistics.median(times[1:]),2),
          "Peak MiB", round(process.memory_info().peak_wset/1048576),
          "CPU seconds", round(sum(process.cpu_times()[:2]),2))


if __name__ == "__main__":
    asyncio.run(main())
