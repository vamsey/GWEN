"""Small GWEN interface to UFO's Windows inspector. One worker per desktop task."""
import ctypes
import hashlib
import json
import logging
from _ctypes import COMError

import re
import subprocess
import sys
import time

from tools_gwen import ALIASES, ROOT, local, normalize

ENGINE = ROOT / ".runtime/phase1"
PYTHON = ENGINE / "venv/Scripts/python.exe"
INSPECTOR = ENGINE / "ufo-src/ufo/automator/ui_control/inspector.py"
DIGEST = "eb180763dd14948691bfeeff470fba3facd7b1c4bb3ea1b52086070cbcd87bb6"
APPS = {
    "notepad": "notepad.exe", "spotify": "spotify.exe", "chrome": "chrome.exe",
    "vs code": "code.exe", "paint": "mspaint.exe", "settings": "systemsettings.exe",
    "calculator": "calculatorapp.exe", "file explorer": "explorer.exe",
    "intellij": "idea64.exe", "microsoft edge": "msedge.exe", "brave": "brave.exe",
}
NAMES = {"vs code":"VS Code", "intellij":"IntelliJ", "file explorer":"File Explorer"}


def parse(text):
    cmd = normalize(text)
    if cmd in ("what apps are open", "what windows are open", "list open apps",
               "show open apps", "which apps are open", "what apps are running"):
        return ("list", "")
    match = re.fullmatch(r"(is|switch to|focus|bring up|open|launch|start) (?:my |the )?(.+)", cmd)
    if not match:
        return None
    verb, name = match.groups()
    if verb == "is":
        status = re.fullmatch(r"(.+?) (?:open|running)", name)
        if not status:
            return None
        name = status[1]
    name = ALIASES.get(name, name)
    if name not in APPS:
        return None
    if verb == "is":
        return ("check", name)
    if verb in ("switch to", "focus", "bring up"):
        return ("focus", name)
    # Preserve GWEN's own Calculator fallback and normal launches without UFO.
    if name != "calculator" and PYTHON.exists() and INSPECTOR.exists():
        return ("open", name)


def execute(task, cancel, timeout=12):
    try:
        with subprocess.Popen([str(PYTHON), str(ROOT / "windows_agent.py"), *task],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            deadline = time.monotonic() + timeout
            while proc.poll() is None:
                if cancel.wait(.05) or time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait()
                    return "Stopped. Earlier actions may still apply." if cancel.is_set() else "Desktop check timed out."
            if proc.returncode:
                raise RuntimeError("UFO worker failed")
            return json.loads(proc.stdout.read())["message"]
    except (OSError, RuntimeError, ValueError, KeyError):
        logging.exception("Desktop integration unavailable")
        return "I couldn't check Windows. Check the UFO installation."


def desktop_task(verb, name):
    import psutil
    import pywinauto  # Initializes the Windows COM bindings required by UFO.
    # Load only Microsoft's inspector, avoiding unrelated screenshot and ML imports.
    source = INSPECTOR.read_text(encoding="utf8")
    if hashlib.sha256(source.encode()).hexdigest() != DIGEST:
        raise RuntimeError("Unexpected UFO inspector revision")
    import importlib.util
    spec = importlib.util.spec_from_file_location("ufo_inspector", INSPECTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    inspector = module.ControlInspectorFacade("uia")
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = ctypes.c_void_p

    def windows():
        found = {}
        for window in inspector.get_desktop_windows():
            try:
                cls = window.class_name()
                if cls in ("CabinetWClass", "ExploreWClass"):
                    found.setdefault("file explorer", window)
                    continue
                try:
                    exe = psutil.Process(window.process_id()).name().lower()
                except (psutil.Error, OSError):
                    # Sandboxed Windows sessions may only expose accessibility data.
                    exe = {"Notepad":"notepad.exe", "MSPaintApp":"mspaint.exe",
                           "SpotifyMainWindow":"spotify.exe"}.get(cls)
                for key, process in APPS.items():
                    if key != "file explorer" and process == exe:
                        found.setdefault(key, window)
            except (OSError, COMError):
                continue
        return found

    def label(key):
        return NAMES.get(key, key.title())

    found = windows()
    if verb == "list":
        return ("Open apps I recognize: " + ", ".join(map(label, found)) + "."
                if found else "I don't see any supported app windows.")
    title = label(name)
    if verb == "open" and name not in found:
        result = local("open " + name)
        if not result or not result.startswith("Opening "):
            return result or f"I couldn't launch {title}."
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            time.sleep(.3)
            if name in windows():
                return f"{title} is open."
        return f"I requested {title}, but couldn't verify its window."
    if name not in found:
        return f"I don't see an open {title} window."
    if verb == "check":
        return f"{title} is open."
    window = found[name]
    if user.IsIconic(window.handle):
        user.ShowWindow(window.handle, 9)
    user.SetForegroundWindow(window.handle)
    for _ in range(8):
        if user.GetForegroundWindow() == window.handle:
            return f"Switched to {title}."
        time.sleep(.1)
    return f"{title} is open, but I couldn't bring it to the front."


if __name__ == "__main__":
    print(json.dumps({"message": desktop_task(*sys.argv[1:])}))
