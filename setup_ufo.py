"""Install the pinned Microsoft UFO inspector without changing GWEN's dependencies."""
from pathlib import Path
import shutil
import subprocess
import sys
from windows_agent import ENGINE, PYTHON, ROOT

revision = "eae3c0a8d168c47cb10df0652e293e092eda1078"
source = ENGINE / "ufo-src"
packages = ["comtypes==1.4.11", "psutil==5.9.8", "pywin32==312", "pywinauto==0.6.8",
            "six==1.17.0", "uiautomation==2.0.18"]


def run(*args):
    subprocess.run(args, check=True)


if __name__ == "__main__":
    ENGINE.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        run("git", "init", source)
        run("git", "-C", source, "fetch", "--depth=1", "https://github.com/microsoft/UFO.git", revision)
        run("git", "-C", source, "checkout", "--detach", revision)
    if subprocess.check_output(["git","-C",source,"rev-parse","HEAD"], text=True).strip() != revision:
        raise SystemExit("Unexpected UFO revision. Existing files left untouched.")
    uv = ROOT / ".runtime/uv.exe"
    if uv.exists() or shutil.which("uv"):
        tool = uv if uv.exists() else "uv"
        if not PYTHON.exists():
            run(tool, "venv", "--python", sys.executable, ENGINE / "venv")
        run(tool, "pip", "install", "--python", PYTHON, *packages)
    else:
        run(sys.executable, "-m", "venv", ENGINE / "venv")
        run(PYTHON, "-m", "pip", "install", *packages)
    run(PYTHON, ROOT / "windows_agent.py", "list", "")
