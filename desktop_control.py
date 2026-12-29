"""Phase 4.2 typed, validated, UIA-first mouse and keyboard control for GWEN.

Security & reliability contract:
- Prefers Microsoft UFO / UI Automation invoke, select, and set_value over raw coordinates.
- Coordinate input requires exact hwnd foreground focus, unchanged bounds & display topology,
  and WindowFromPoint(GA_ROOT) == expected_hwnd immediately before acting.
- Supports 100%, 125%, 150%, mixed-DPI, and negative virtual-desktop coordinates.
- Rejects private/sensitive windows, password controls, non-printable text, disallowed shortcuts,
  and arbitrary shell commands.
- Always releases held modifiers and mouse buttons on error or cancellation.
- Never blindly retries an uncertain click or input.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import math
import re
import time
from typing import Callable

import display_manager
import vision
import windows_agent

ALLOWED_ACTIONS = frozenset({
    "focus",
    "click",
    "double_click",
    "right_click",
    "scroll",
    "type_text",
    "shortcut",
    "select_text",
    "drag_drop",
})

ALLOWED_SHORTCUTS = frozenset({
    "ctrl+a",
    "ctrl+c",
    "ctrl+v",
    "ctrl+x",
    "ctrl+z",
    "ctrl+y",
    "ctrl+s",
    "ctrl+f",
    "ctrl+l",
    "ctrl+home",
    "ctrl+end",
    "escape",
    "enter",
    "tab",
    "shift+tab",
    "up",
    "down",
    "left",
    "right",
    "home",
    "end",
    "pageup",
    "pagedown",
    "backspace",
    "f5",
})

BLOCKED_SHORTCUTS = frozenset({
    "alt+f4",
    "win+r",
    "win+x",
    "ctrl+alt+delete",
    "ctrl+alt+del",
    "ctrl+shift+esc",
    "win+l",
    "win+d",
})

VK_MAP = {
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "tab": 0x09,
    "enter": 0x0D,
    "escape": 0x1B,
    "backspace": 0x08,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "f5": 0x74,
}

_SHELL_HINT_RE = re.compile(
    r"\b(?:powershell|cmd\.exe|wscript|cscript|mshta|rundll32|regedit|format\s+[a-z]:|rm\s+-rf|del\s+/[sqf])\b",
    re.I,
)

# Win32 SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
GA_ROOT = 2

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class ControlError(RuntimeError):
    """Expected refusal, interference, or validation failure during desktop control."""


@dataclass(frozen=True)
class ActionScope:
    """Bound target window identity, geometry, and display topology for an action."""

    hwnd: int
    pid: int
    process: str
    title: str
    bounds: tuple[int, int, int, int]
    topology: tuple


@dataclass(frozen=True)
class DesktopAction:
    """Typed, locally validated desktop action."""

    action: str
    selector_label: str = ""
    selector_role: str = ""
    x: int | None = None
    y: int | None = None
    end_x: int | None = None
    end_y: int | None = None
    text: str = ""
    shortcut: str = ""
    scroll_delta: int = 0
    uia_action: str = ""  # "invoke" | "select" | "set_value"


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def _send_inputs(items: list[_INPUT]) -> None:
    arr = (_INPUT * len(items))(*items)
    ctypes.windll.user32.SendInput(len(items), arr, ctypes.sizeof(_INPUT))


def image_to_desktop_coords(
    ix: int,
    iy: int,
    target_bounds: tuple[int, int, int, int],
    image_size: tuple[int, int],
) -> tuple[int, int]:
    """Map image/screenshot pixel coordinates back to virtual-desktop coordinates (supports negative origins & mixed DPI)."""
    left, top, right, bottom = target_bounds
    tw = max(1, right - left)
    th = max(1, bottom - top)
    iw = max(1, image_size[0])
    ih = max(1, image_size[1])
    dx = round(left + ix * tw / iw)
    dy = round(top + iy * th / ih)
    return dx, dy


def _to_virtual_absolute(x: int, y: int) -> tuple[int, int]:
    u = ctypes.windll.user32
    vx = u.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = u.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = max(1, u.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    vh = max(1, u.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    ax = round((x - vx) * 65535 / max(1, vw - 1))
    ay = round((y - vy) * 65535 / max(1, vh - 1))
    return max(0, min(65535, ax)), max(0, min(65535, ay))


def _cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def _point_root_hwnd(x: int, y: int) -> int:
    u = ctypes.windll.user32
    pt = wintypes.POINT(int(x), int(y))
    hwnd = u.WindowFromPoint(pt)
    if not hwnd:
        return 0
    root = u.GetAncestor(hwnd, GA_ROOT)
    return int(root or hwnd)


def _move_pointer(x: int, y: int) -> None:
    ax, ay = _to_virtual_absolute(x, y)
    inp = _INPUT(type=INPUT_MOUSE)
    inp.u.mi = _MOUSEINPUT(
        dx=ax,
        dy=ay,
        mouseData=0,
        dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
        time=0,
        dwExtraInfo=0,
    )
    _send_inputs([inp])


def _mouse_flag(flags: int, data: int = 0) -> None:
    inp = _INPUT(type=INPUT_MOUSE)
    inp.u.mi = _MOUSEINPUT(dx=0, dy=0, mouseData=data, dwFlags=flags, time=0, dwExtraInfo=0)
    _send_inputs([inp])


def _send_vk_combo(combo: str) -> None:
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    vks = []
    for p in parts:
        if p in VK_MAP:
            vks.append(VK_MAP[p])
        elif len(p) == 1 and p.isalnum():
            vks.append(ord(p.upper()))
        else:
            raise ControlError(f"Unsupported key in shortcut: {p}")
    downs = []
    for vk in vks:
        inp = _INPUT(type=INPUT_KEYBOARD)
        inp.u.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        downs.append(inp)
    ups = []
    for vk in reversed(vks):
        inp = _INPUT(type=INPUT_KEYBOARD)
        inp.u.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        ups.append(inp)
    _send_inputs(downs)
    time.sleep(0.02)
    _send_inputs(ups)


def _type_unicode_text(text: str, cancel=None, scope=None) -> None:
    for ch in text:
        if cancel is not None and cancel.is_set():
            raise ControlError("Stopped during typing.")
        if scope is not None and (int(ctypes.windll.user32.GetForegroundWindow() or 0) != scope.hwnd
                                  or vision._pid_for_hwnd(scope.hwnd) != scope.pid):
            raise ControlError("Focus changed during typing.")
        code = ord(ch)
        if code > 0xFFFF:
            raise ControlError("Use a UI Automation text field for supplementary Unicode.")
        down = _INPUT(type=INPUT_KEYBOARD)
        down.u.ki = _KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
        up = _INPUT(type=INPUT_KEYBOARD)
        up.u.ki = _KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        _send_inputs([down, up])
        time.sleep(0.008)


def release_held_inputs() -> None:
    """Guarantee no modifier key or mouse button remains stuck down after error/cancel."""
    items: list[_INPUT] = []
    for vk in (0x11, 0x10, 0x12, 0x5B, 0x5C):  # Ctrl, Shift, Alt, LWin, RWin
        inp = _INPUT(type=INPUT_KEYBOARD)
        inp.u.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        items.append(inp)
    for flag in (MOUSEEVENTF_LEFTUP, MOUSEEVENTF_RIGHTUP):
        inp = _INPUT(type=INPUT_MOUSE)
        inp.u.mi = _MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flag, time=0, dwExtraInfo=0)
        items.append(inp)
    try:
        _send_inputs(items)
    except Exception:
        pass


def validate_action(action: DesktopAction, scope: ActionScope) -> None:
    """Strictly validate action type, target safety, shortcuts, text, and bounds before execution."""
    if not scope.process or vision.is_private_window(scope.title, scope.process):
        raise ControlError("Blocked: target window appears private, sensitive, or unidentified.")
    if action.action not in ALLOWED_ACTIONS:
        raise ControlError(f"Unsupported desktop action: {action.action}")

    if action.action in ("click", "double_click", "right_click", "scroll", "drag_drop") and not action.selector_label:
        if action.x is None or action.y is None:
            raise ControlError("Coordinate action requires x and y.")
        l, t, r, b = scope.bounds
        if not (l <= action.x < r and t <= action.y < b):
            raise ControlError("Target coordinates are outside the approved window bounds.")
        if action.action == "drag_drop":
            if action.end_x is None or action.end_y is None:
                raise ControlError("drag_drop requires end_x and end_y.")
            if not (l <= action.end_x < r and t <= action.end_y < b):
                raise ControlError("Drop coordinates are outside the approved window bounds.")

    if action.action == "type_text":
        if not action.text or not action.text.isprintable() or (not action.selector_label and not all(ord(ch) <= 0xFFFF for ch in action.text)):
            raise ControlError("Only non-empty printable text is permitted.")
        if _SHELL_HINT_RE.search(action.text):
            raise ControlError("Arbitrary shell command text is blocked.")

    if action.action == "shortcut":
        combo = action.shortcut.strip().lower().replace("control", "ctrl").replace(" ", "")
        if combo in BLOCKED_SHORTCUTS or combo not in ALLOWED_SHORTCUTS:
            raise ControlError(f"Keyboard shortcut '{action.shortcut}' is not allowlisted.")


def revalidate_scope(scope: ActionScope, *, require_foreground: bool = True) -> None:
    """Abort if window closed, minimized, moved/resized, topology changed, or lost focus."""
    u = ctypes.windll.user32
    if not u.IsWindow(scope.hwnd) or not u.IsWindowVisible(scope.hwnd) or u.IsIconic(scope.hwnd):
        raise ControlError("Target window is closed, hidden, or minimized.")
    if vision._pid_for_hwnd(scope.hwnd) != scope.pid:
        raise ControlError("Target window process changed.")
    if vision._window_bounds(scope.hwnd) != scope.bounds:
        raise ControlError("Target window moved or resized. Re-observe before acting.")
    if display_manager.topology_fingerprint() != scope.topology:
        raise ControlError("Display layout changed. Re-observe before acting.")
    if require_foreground and int(u.GetForegroundWindow() or 0) != scope.hwnd:
        raise ControlError("Focus changed away from the approved window. No input sent.")

    if (scope.hwnd, scope.title, scope.process) not in vision.enumerate_windows():
        raise ControlError("Target window identity changed.")

def describe_action(action: DesktopAction, scope: ActionScope) -> str:
    if action.selector_label:
        verb = action.uia_action or action.action
        extra = f" = '{action.text}'" if action.text else ""
        return f"UIA {verb} '{action.selector_label}' ({action.selector_role or 'auto'}){extra} in {scope.title}"
    if action.action == "type_text":
        return f"Type '{action.text}' into {scope.title}"
    if action.action == "shortcut":
        return f"Press {action.shortcut} in {scope.title}"
    if action.action == "drag_drop":
        return f"Drag ({action.x},{action.y}) -> ({action.end_x},{action.end_y}) in {scope.title}"
    if action.action == "scroll":
        return f"Scroll ({action.scroll_delta}) at ({action.x},{action.y}) in {scope.title}"
    return f"{action.action.replace('_', ' ').title()} at ({action.x},{action.y}) in {scope.title}"


def execute_action(
    action: DesktopAction,
    scope: ActionScope,
    *,
    approve: Callable[[list[str]], bool],
    cancel,
    require_approval: bool = True,
) -> dict:
    """Validate, approve, revalidate, execute once (UIA-first), and clean up held inputs."""
    if cancel.is_set():
        return {"ok": False, "error": "Stopped."}
    validate_action(action, scope)

    if require_approval and not approve([describe_action(action, scope)]):
        return {"ok": False, "error": "Cancelled. No input sent."}
    if cancel.is_set():
        return {"ok": False, "error": "Stopped."}

    u = ctypes.windll.user32
    try:
        if action.action == "focus":
            revalidate_scope(scope, require_foreground=False)
            if u.IsIconic(scope.hwnd):
                u.ShowWindow(scope.hwnd, 9)
            u.SetForegroundWindow(scope.hwnd)
            if int(u.GetForegroundWindow() or 0) != scope.hwnd:
                # Windows restricts SetForegroundWindow from background processes; briefly attach threads.
                fg = u.GetForegroundWindow()
                fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
                cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
                attached = bool(fg_tid and fg_tid != cur_tid and u.AttachThreadInput(fg_tid, cur_tid, True))
                try:
                    u.BringWindowToTop(scope.hwnd)
                    u.SetForegroundWindow(scope.hwnd)
                finally:
                    if attached:
                        u.AttachThreadInput(fg_tid, cur_tid, False)
            for _ in range(8):
                if cancel.is_set():
                    return {"ok": False, "error": "Stopped."}
                if int(u.GetForegroundWindow() or 0) == scope.hwnd:
                    revalidate_scope(scope)
                    return {"ok": True, "source": "win32", "verified": True, "action": "focus"}
                time.sleep(0.08)
            return {"ok": False, "source": "win32", "verified": False, "error": "Could not verify focus."}

        # I2: Prefer UI Automation invoke / select / set_value before any coordinate input.
        if action.selector_label:
            revalidate_scope(scope, require_foreground=False)
            uia_op = action.uia_action or ("set_value" if action.action == "type_text" else "invoke")
            res = windows_agent.invoke_control(
                scope.hwnd, action.selector_label, action.selector_role, uia_op, action.text, cancel,
                expected_pid=scope.pid,
            )
            # An invocation timeout may mean the control acted. Never repeat by coordinates.
            if res.get("ok"):
                try:
                    revalidate_scope(scope, require_foreground=False)
                except ControlError:
                    return {"ok": True, "verified": False, "stale": True,
                            "detail": "Window changed after input. Effect unverified."}
                confirmed = ((uia_op == "set_value" and res.get("readback") == action.text)
                             or (uia_op == "select" and res.get("selected") is True))
                res["verified"] = confirmed and not cancel.is_set()
            return res

        # Coordinate/keyboard fallback requires exact foreground window & unchanged geometry.
        revalidate_scope(scope, require_foreground=True)

        if action.action in ("click", "double_click", "right_click", "scroll", "drag_drop"):
            assert action.x is not None and action.y is not None
            hit_hwnd = _point_root_hwnd(action.x, action.y)
            if hit_hwnd != scope.hwnd:
                raise ControlError("Another window is covering the target point. No input sent.")

            _move_pointer(action.x, action.y)
            time.sleep(0.04)
            revalidate_scope(scope, require_foreground=True)
            px, py = _cursor_pos()
            if math.hypot(px - action.x, py - action.y) > 25:
                raise ControlError("User pointer movement detected. Paused safely.")

            if cancel.is_set() or _point_root_hwnd(action.x, action.y) != scope.hwnd:
                raise ControlError("Stopped or target covered. No click sent.")
            if action.action == "click":
                _mouse_flag(MOUSEEVENTF_LEFTDOWN)
                time.sleep(0.025)
                _mouse_flag(MOUSEEVENTF_LEFTUP)
            elif action.action == "double_click":
                for _ in range(2):
                    revalidate_scope(scope)
                    if cancel.is_set() or _point_root_hwnd(action.x, action.y) != scope.hwnd:
                        raise ControlError("Double click interrupted.")
                    _mouse_flag(MOUSEEVENTF_LEFTDOWN)
                    time.sleep(0.02)
                    _mouse_flag(MOUSEEVENTF_LEFTUP)
                    time.sleep(0.04)
            elif action.action == "right_click":
                _mouse_flag(MOUSEEVENTF_RIGHTDOWN)
                time.sleep(0.025)
                _mouse_flag(MOUSEEVENTF_RIGHTUP)
            elif action.action == "scroll":
                _mouse_flag(MOUSEEVENTF_WHEEL, data=(int(action.scroll_delta) & 0xFFFFFFFF))
            elif action.action == "drag_drop":
                assert action.end_x is not None and action.end_y is not None
                if _point_root_hwnd(action.end_x, action.end_y) != scope.hwnd:
                    raise ControlError("Drop target is covered by another window.")
                _mouse_flag(MOUSEEVENTF_LEFTDOWN)
                time.sleep(0.06)
                steps = 12
                for i in range(1, steps + 1):
                    if cancel.is_set():
                        raise ControlError("Stopped during drag.")
                    revalidate_scope(scope, require_foreground=True)
                    nx = round(action.x + (action.end_x - action.x) * i / steps)
                    ny = round(action.y + (action.end_y - action.y) * i / steps)
                    _move_pointer(nx, ny)
                    time.sleep(0.02)
                _mouse_flag(MOUSEEVENTF_LEFTUP)
            return {"ok": True, "source": "win32_pointer", "verified": False, "action": action.action}

        if action.action == "select_text":
            _send_vk_combo("ctrl+a")
            return {"ok": True, "source": "win32_keyboard", "verified": False, "action": "select_text"}

        if action.action == "shortcut":
            combo = action.shortcut.strip().lower().replace("control", "ctrl").replace(" ", "")
            _send_vk_combo(combo)
            return {"ok": True, "source": "win32_keyboard", "verified": False, "action": "shortcut"}

        if action.action == "type_text":
            _type_unicode_text(action.text, cancel, scope)
            return {"ok": True, "source": "win32_keyboard", "verified": False, "action": "type_text"}

        raise ControlError(f"Unhandled action: {action.action}")
    except ControlError as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        # I4: Always release modifiers and mouse buttons on exit/error/cancel.
        release_held_inputs()


def invoke_named_button(label, app, approve, cancel):
    """Use a unique, enabled UIA button. Never guess a position or repeat an invoke."""
    from approval import RequiredReview
    hwnd, title, process = vision.select_window(app)
    pid = vision._pid_for_hwnd(hwnd)
    if not pid or cancel.is_set():
        raise ControlError("No stable target window.")
    scope = ActionScope(hwnd, pid, process, title, vision._window_bounds(hwnd),
                        display_manager.topology_fingerprint())
    before = windows_agent.inspect_window(hwnd, cancel)
    matches = [c for c in before.get("controls", []) if c.get("enabled")
               and c.get("role") == "Button" and c["label"].casefold() == label.casefold()]
    if len(matches) != 1:
        raise ControlError("I need exactly one visible button with that name. Nothing clicked.")
    action = DesktopAction("click", selector_label=matches[0]["label"], selector_role="Button")
    if app not in {"notepad","calculator","paint"} or label.casefold() not in {"find", "zoom in", "zoom out", "history", "help", "copy"}:
        if not approve(RequiredReview("button effect", [describe_action(action, scope)])):
            return "Cancelled. Nothing clicked."
    if cancel.is_set() or vision.select_window(app) != (hwnd, title, process):
        return "Stopped or window changed. Nothing clicked."
    result = execute_action(action, scope, approve=approve, cancel=cancel, require_approval=False)
    if not result.get("ok"):
        return result.get("error") or "Button action unverified. I did not retry."
    if result.get("stale") or cancel.is_set() or vision._pid_for_hwnd(hwnd) != pid or (hwnd, title, process) not in vision.enumerate_windows():
        return "Button invoked. Window changed, so the outcome is unverified."
    after = windows_agent.inspect_window(hwnd, cancel)
    if cancel.is_set() or vision._pid_for_hwnd(hwnd) != pid or (hwnd, title, process) not in vision.enumerate_windows():
        return "Button invoked. Window changed, so the outcome is unverified."
    changed = before.get("ok") and after.get("ok") and any(
        k in before and k in after and after[k] != before[k] for k in ("controls", "text_blocks"))
    return f"Invoked {label} in {app}. " + (
        "The window content changed." if changed else "I couldn't verify the effect. I did not retry."
    )
