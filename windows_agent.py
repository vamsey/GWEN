"""Small GWEN interface to UFO's Windows inspector. One worker per desktop task."""
import ctypes
from observation import observe
import hashlib
import json
import logging
from _ctypes import COMError

import re
import subprocess
import sys
import time

from app_registry import (
    APP_ALIASES as ALIASES,
    DISPLAY_NAMES as NAMES,
    MANAGED_PROCESSES as APPS,
    PRODUCT_LABELS as PRODUCTS,
    ROOT,
    display_name,
)
from tools_gwen import local, normalize

ENGINE = ROOT / ".runtime/phase1"
PYTHON = ENGINE / "venv/Scripts/python.exe"
INSPECTOR = ENGINE / "ufo-src/ufo/automator/ui_control/inspector.py"
DIGEST = "eb180763dd14948691bfeeff470fba3facd7b1c4bb3ea1b52086070cbcd87bb6"


def identify(cls, exe, title):
    if cls in ("CabinetWClass", "ExploreWClass"):
        return "file explorer"
    if cls in ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
        return None
    for key, process in APPS.items():
        if key != "file explorer" and process == exe:
            return key
    known = {"Notepad":"notepad", "MSPaintApp":"paint", "SpotifyMainWindow":"spotify",
             "CASCADIA_HOSTING_WINDOW_CLASS":"terminal", "MozillaWindowClass":"firefox"}
    if cls in known:
        return known[cls]
    # Some Windows sessions allow UIA but deny process queries. Match the product
    # suffix only, never arbitrary text inside a site title or document.
    suffix = re.split(r"\s+[-|–—]\s+", title.casefold().strip())[-1]
    suffix = re.sub(r"^\(\d+\)\s*", "", suffix)
    if cls.startswith("Qt") and title.startswith("GWEN"):
        return "gwen"
    if suffix in PRODUCTS:
        return PRODUCTS[suffix]
    if exe and exe.endswith(".exe") and exe not in (
            "explorer.exe","python.exe","pythonw.exe","applicationframehost.exe",
            "shellexperiencehost.exe","searchhost.exe","textinputhost.exe"):
        return exe[:-4]
    return None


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
    name = PRODUCTS.get(name, name)
    if name not in APPS and name not in PRODUCTS.values():
        return None
    if verb == "is":
        return ("check", name)
    if verb in ("switch to", "focus", "bring up"):
        return ("focus", name)
    # Preserve GWEN's own Calculator fallback and normal launches without UFO.
    if name in APPS and name != "calculator" and PYTHON.exists() and INSPECTOR.exists():
        return ("open", name)


def verified(task, report):
    verb, name = task
    title = display_name(name)
    if verb == "list":
        return report.startswith(("Open apps I recognize:", "I don't see any supported"))
    if verb in ("open", "check") and report == f"{title} is open.":
        return True
    return verb in ("open", "focus") and report == f"Switched to {title}."


def execute(task, cancel, timeout=12):
    if cancel.is_set():
        return "Stopped."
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


def inspect_window(hwnd, cancel, timeout=10, *, youtube_page=None):
    """Run read-only UFO UIA control/text extraction for one hwnd in the isolated worker."""
    if cancel.is_set():
        return {"ok": False, "source": "ufo_uia", "error": "Stopped.", "uncertainty": "high"}
    try:
        operation = ["inspect", str(int(hwnd))]
        if youtube_page:
            digest = hashlib.sha256(youtube_page.encode()).hexdigest()
            operation = ["youtube_links", f"{int(hwnd)}:{digest}"]
        with subprocess.Popen(
            [str(PYTHON), str(ROOT / "windows_agent.py"), *operation],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as proc:
            deadline = time.monotonic() + timeout
            # A full pipe blocks the child before it can exit. Drain it while waiting.
            while True:
                if cancel.is_set() or time.monotonic() >= deadline:
                    proc.kill()
                    proc.communicate()
                    return {
                        "ok": False,
                        "source": "ufo_uia",
                        "error": "Stopped." if cancel.is_set() else "UI inspection timed out.",
                        "uncertainty": "high",
                    }
                try:
                    output, _ = proc.communicate(timeout=.1)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if proc.returncode:
                raise RuntimeError("UFO inspect worker failed")
            return json.loads(output)
    except (OSError, RuntimeError, ValueError, KeyError):
        logging.exception("UFO UIA inspection unavailable")
        return {"ok": False, "source": "ufo_uia", "error": "UI inspection unavailable.", "uncertainty": "high"}


_SENSITIVE_CONTROL_RE = re.compile(
    r"\b(?:password|passkey|secret|api[- ]?key|otp|pin|token|private[- ]?key|credential)\b",
    re.I,
)


def invoke_control(hwnd, label, role, action, value="", cancel=None, timeout=10, *, expected_pid=None):
    """Invoke, select, or set_value on a single non-sensitive UIA control via isolated UFO worker."""
    if cancel is not None and cancel.is_set():
        return {"ok": False, "source": "ufo_uia", "error": "Stopped."}
    payload = json.dumps({
        "hwnd": int(hwnd),
        "expected_pid": expected_pid,
        "label": str(label),
        "role": str(role or ""),
        "action": str(action),
        "value": str(value or ""),
    })
    try:
        with subprocess.Popen(
            [str(PYTHON), str(ROOT / "windows_agent.py"), "invoke", payload],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as proc:
            deadline = time.monotonic() + timeout
            while proc.poll() is None:
                if (cancel is not None and cancel.wait(.05)) or time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait()
                    return {
                        "ok": False,
                        "source": "ufo_uia",
                        "error": "Stopped." if (cancel is not None and cancel.is_set()) else "Control action timed out.",
                    }
            if proc.returncode:
                raise RuntimeError("UFO invoke worker failed")
            return json.loads(proc.stdout.read())
    except (OSError, RuntimeError, ValueError, KeyError):
        logging.exception("UFO UIA invoke unavailable")
        return {"ok": False, "source": "ufo_uia", "error": "Control invocation unavailable."}


def _invoke_control_uia(inspector, payload_json):
    import psutil
    from pywinauto.controls.hwndwrapper import InvalidWindowHandle
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_element_info import UIAElementInfo

    req = json.loads(payload_json)
    hwnd = int(req["hwnd"])
    label = req["label"].strip()
    role = req.get("role", "").strip()
    action = req["action"].strip().lower()
    value = req.get("value", "")

    if action not in ("invoke", "select", "set_value"):
        return {"ok": False, "source": "ufo_uia", "error": "Unsupported control action."}
    if not label or _SENSITIVE_CONTROL_RE.search(label) or _SENSITIVE_CONTROL_RE.search(role):
        return {"ok": False, "source": "ufo_uia", "error": "Sensitive or empty control target blocked."}

    user = ctypes.windll.user32
    if not user.IsWindow(hwnd) or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
        return {"ok": False, "source": "ufo_uia", "error": "Window is hidden, closed, or minimized."}

    win = UIAWrapper(UIAElementInfo(handle_or_elem=hwnd))
    try:
        proc = psutil.Process(int(win.process_id())).name().lower().removesuffix(".exe")
    except (psutil.Error, OSError):
        proc = ""
    if not proc:
        return {"ok": False, "source": "ufo_uia", "error": "Process identity unavailable."}

    control_types = [role] if role else [
        "Button", "Edit", "Document", "ListItem", "MenuItem",
        "TabItem", "Hyperlink", "ComboBox", "CheckBox", "RadioButton",
    ]
    elements = inspector.find_control_elements_in_descendants(
        win, control_type_list=control_types, is_visible=True, is_enabled=True
    )
    matches = []
    for elem in elements:
        try:
            info = elem.element_info
            if (info.name or "").strip().casefold() != label.casefold():
                continue
            raw_com = getattr(info, "_element", None)
            if raw_com is not None:
                try:
                    if raw_com.CurrentIsPassword:
                        return {"ok": False, "source": "ufo_uia", "error": "Password control blocked."}
                except Exception:
                    pass
            matches.append(elem)
        except (OSError, COMError, RuntimeError, InvalidWindowHandle):
            continue

    if not matches:
        return {"ok": False, "source": "ufo_uia", "error": f"Control '{label}' not found."}
    if len(matches) > 1:
        return {"ok": False, "source": "ufo_uia", "error": f"Multiple controls match '{label}'."}

    ctrl = matches[0]
    if req.get("expected_pid") and win.process_id() != req["expected_pid"]:
        return {"ok": False, "source": "ufo_uia", "error": "Window process changed."}
    if action == "invoke":
        # A failed invocation may already have taken effect. Never invoke twice.
        ctrl.invoke()
        return {"ok": True, "source": "ufo_uia", "verified": False, "action": "invoke", "label": label}

    if action == "select":
        ctrl.select()
        selected = None
        try:
            selected = observe(ctrl.is_selected, lambda x: x is True)
        except Exception:
            pass
        return {
            "ok": True,
            "source": "ufo_uia",
            "verified": selected is True,
            "action": "select",
            "label": label,
            "selected": selected,
        }

    # Only trust the value property, never a control caption.
    if not isinstance(value, str) or not value.isprintable():
        return {"ok": False, "source": "ufo_uia", "error": "Only printable text values are allowed."}
    # Select the setter before dispatch. A throwing setter may already have acted.
    setter = getattr(ctrl, "set_edit_text", None)
    if not callable(setter):
        setter = ctrl.iface_value.SetValue
    setter(value)

    def read_value():
        try:
            return ctrl.iface_value.CurrentValue
        except Exception:
            return None
    readback = observe(read_value, lambda x: x == value)
    verified = (readback == value) if isinstance(readback, str) else False
    return {
        "ok": verified,
        "source": "ufo_uia",
        "verified": verified,
        "action": "set_value",
        "label": label,
        "readback": readback,
    }


def _inspect_window_uia(inspector, module, hwnd):
    import psutil
    from pywinauto.controls.hwndwrapper import InvalidWindowHandle
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_element_info import UIAElementInfo

    user = ctypes.windll.user32
    if not user.IsWindow(hwnd) or not user.IsWindowVisible(hwnd):
        return {"ok": False, "source": "ufo_uia", "error": "Window is no longer visible.", "uncertainty": "high"}
    if user.IsIconic(hwnd):
        return {"ok": False, "source": "ufo_uia", "error": "Window is minimized.", "uncertainty": "high"}

    win = UIAWrapper(UIAElementInfo(handle_or_elem=hwnd))
    title = (win.window_text() or "").strip()
    pid = int(win.process_id())
    try:
        proc = psutil.Process(pid).name().lower().removesuffix(".exe")
    except (psutil.Error, OSError):
        proc = ""
    if not proc:
        return {"ok": False, "source": "ufo_uia", "error": "Process identity unavailable.", "uncertainty": "high"}

    rect = win.rectangle()
    bounds = [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]

    controls = []
    text_blocks = []
    seen_text = set()
    control_types = [
        "Button", "Edit", "Document", "Text", "ListItem", "MenuItem",
        "TabItem", "Hyperlink", "ComboBox", "CheckBox", "RadioButton",
        "TreeItem", "DataItem",
    ]
    try:
        elements = inspector.find_control_elements_in_descendants(
            win,
            control_type_list=control_types,
            is_visible=True,
            is_enabled=True,
        )
    except (OSError, COMError, RuntimeError, InvalidWindowHandle):
        elements = []

    for elem in elements:
        if len(controls) >= 80 and len(text_blocks) >= 24:
            break
        try:
            info = elem.element_info
            raw_com = getattr(info, "_element", None)
            if raw_com is not None:
                try:
                    if raw_com.CurrentIsPassword:
                        continue
                except Exception:
                    pass
            role = (info.control_type or "").strip()
            label = (info.name or "").strip()
            if _SENSITIVE_CONTROL_RE.search(role) or _SENSITIVE_CONTROL_RE.search(label):
                continue
            r = info.rectangle
            cbounds = [int(r.left), int(r.top), int(r.right), int(r.bottom)]
            if role in ("Document", "Edit", "Text") and len(text_blocks) < 24:
                text_val = label
                if role in ("Document", "Edit") and raw_com is not None:
                    # Extract live Value/Text pattern content safely for editors/documents.
                    try:
                        iface = elem.iface_value
                        val = iface.CurrentValue if iface else ""
                        if isinstance(val, str) and val.strip():
                            text_val = val.strip()
                    except Exception:
                        pass
                text_val = re.sub(r"\s+", " ", text_val).strip()[:400]
                if text_val and not _SENSITIVE_CONTROL_RE.search(text_val) and text_val not in seen_text:
                    seen_text.add(text_val)
                    text_blocks.append(text_val)
            if role and label and len(controls) < 80:
                controls.append({
                    "label": label[:120],
                    "role": role,
                    "bounds": cbounds,
                    "enabled": True,
                })
        except (OSError, COMError, RuntimeError, InvalidWindowHandle):
            continue

    total_chars = sum(len(t) for t in text_blocks)
    uncertainty = "low" if (total_chars >= 12 or len(controls) >= 2) else "high"
    return {
        "ok": True,
        "source": "ufo_uia",
        "hwnd": int(hwnd),
        "pid": pid,
        "process": proc,
        "title": title,
        "bounds": bounds,
        "controls": controls,
        "text_blocks": text_blocks,
        "uncertainty": uncertainty,
    }


def _youtube_links(request):
    """Read only watch IDs from the exact visible Chrome document selected by the bridge."""
    import psutil
    from pywinauto.controls.uiawrapper import UIAWrapper
    from pywinauto.uia_element_info import UIAElementInfo
    from urllib.parse import urlsplit, parse_qs
    from pywinauto.uia_defines import NoPatternInterfaceError

    hwnd, expected = request.split(":")
    window = UIAWrapper(UIAElementInfo(handle_or_elem=int(hwnd)))
    if (not window.is_visible() or ctypes.windll.user32.IsIconic(int(hwnd))
            or psutil.Process(window.process_id()).name().lower() != "chrome.exe"):
        return {"ok": False}

    def url(element):
        try:
            value = element.iface_value.CurrentValue
            if value:
                return value
        except (AttributeError, COMError, RuntimeError, NoPatternInterfaceError):
            pass
        try:
            return element.legacy_properties().get("Value") or ""
        except (AttributeError, COMError, RuntimeError, NoPatternInterfaceError):
            return ""

    docs = [doc for doc in window.descendants(control_type="Document")
            if doc.is_visible() and hashlib.sha256(url(doc).encode()).hexdigest() == expected]
    if len(docs) != 1:
        return {"ok": False}
    ids = []
    for link in docs[0].descendants(control_type="Hyperlink")[:200]:
        if not link.is_visible():
            continue
        parsed = urlsplit(url(link))
        if (parsed.scheme != "https" or parsed.netloc not in {"www.youtube.com","youtube.com","m.youtube.com"}
                or parsed.path != "/watch"):
            continue
        video = parse_qs(parsed.query).get("v", [""])[0]
        if re.fullmatch(r"[a-zA-Z0-9_-]{11}", video) and video not in ids:
            ids.append(video)
            if len(ids) == 5:
                break
    return {"ok": True, "ids": ids}


def desktop_task(verb, name):
    import psutil
    from pywinauto.controls.hwndwrapper import InvalidWindowHandle
    import pywinauto  # Initializes the Windows COM bindings required by UFO.
    if verb == "youtube_links":
        return _youtube_links(name)
    # Load only Microsoft's inspector, avoiding unrelated screenshot and ML imports.
    source = INSPECTOR.read_text(encoding="utf8")
    if hashlib.sha256(source.encode()).hexdigest() != DIGEST:
        raise RuntimeError("Unexpected UFO inspector revision")
    import importlib.util
    spec = importlib.util.spec_from_file_location("ufo_inspector", INSPECTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    inspector = module.ControlInspectorFacade("uia")
    if verb == "inspect":
        return _inspect_window_uia(inspector, module, int(name))
    if verb == "invoke":
        return _invoke_control_uia(inspector, name)
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = ctypes.c_void_p

    def windows():
        found = {}
        try:
            visible = inspector.get_desktop_windows()
        except (OSError, COMError, RuntimeError, InvalidWindowHandle):
            # A window can close while UFO converts desktop handles to UIA elements.
            visible = module.BackendFactory.create_backend("win32").get_desktop_windows(True)
        for window in visible:
            try:
                cls = window.class_name()
                try:
                    exe = psutil.Process(window.process_id()).name().lower()
                except (psutil.Error, OSError):
                    exe = None
                key = identify(cls, exe, window.window_text())
                if key:
                    found.setdefault(key, window)
            except (OSError, COMError, RuntimeError, InvalidWindowHandle):
                continue
        return found

    found = windows()
    if verb == "list":
        return ("Open apps I recognize: " + ", ".join(map(display_name, found)) + "."
                if found else "I don't see any supported app windows.")
    title = display_name(name)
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
    pid = window.process_id()
    if user.IsIconic(window.handle):
        user.ShowWindow(window.handle, 9)
    user.SetForegroundWindow(window.handle)
    for _ in range(8):
        if user.GetForegroundWindow() == window.handle:
            current = windows().get(name)
            if current and current.handle == window.handle and current.process_id() == pid:
                return f"Switched to {title}."
            return "Window changed during focus. The result is unverified."
        time.sleep(.1)
    return f"{title} is open, but I couldn't bring it to the front."


if __name__ == "__main__":
    result = desktop_task(*sys.argv[1:])
    print(json.dumps(result if isinstance(result, dict) else {"message": result}))
