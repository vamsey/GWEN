"""Fetch the upstream Windows toolkit without running its assistant or installer."""
import subprocess
from tools_gwen import ROOT

SOURCE = ROOT / ".runtime/phase1/jarvis-review"
REV = "f23879c35472bfdbb8fc49ecb7333ee0539d8980"
URL = "https://github.com/Theycallmeinsane/jarvis.git"


def git(*args):
    return subprocess.check_output(["git","-C",SOURCE,*args],text=True).strip()


if __name__ == "__main__":
    if not SOURCE.exists():
        SOURCE.mkdir(parents=True)
        git("init")
        git("fetch","--depth=1",URL,REV)
        git("checkout","--detach",REV)
    if git("rev-parse","HEAD") != REV or git("status","--porcelain","--","jarvis","config.yaml","extension/chrome"):
        raise SystemExit("Unexpected Jarvis checkout. No changes made.")
    print("Pinned Jarvis source ready",REV)
