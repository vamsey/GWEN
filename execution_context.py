"""Local target identities and bounded post-action decisions. Never send bindings to a provider."""
from hashlib import sha256
import json


def digest(*parts):
    return sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def required(steps):
    kinds = set()
    for step in steps:
        name = step["tool"] if isinstance(step, dict) else step.tool
        if name == "dev_project":
            kinds.add("project_root")
        if name in {"chrome_read_page", "chrome_video"}:
            kinds.add("active_tab")
    return kinds


def identities(kinds, box):
    """Opaque digests only. Missing evidence never compares equal on resume."""
    result = {}
    if "project_root" in kinds:
        try:
            import dev_assistant
            root = dev_assistant.resolve_project(box=box).root.resolve(strict=True)
            stat = root.stat()
            result["project_root"] = digest(str(root).casefold(), stat.st_dev, stat.st_ino)
        except Exception:
            pass
    if "active_tab" in kinds and box:
        try:
            import browser_control as browser
            from jarvis import chrome_bridge
            bridge = chrome_bridge.get(box.cfg)
            if bridge.connected:
                active = [t for t in bridge.call("tabs") if t.get("active") is True]
                if len(active) == 1:
                    b = browser.bind_tab(active[0])
                    if (not active[0].get("incognito") and not active[0].get("private")
                            and not browser.is_sensitive_page(b.url, b.title)):
                        result["active_tab"] = digest(b.tab_id, b.window_id, b.url)
        except Exception:
            pass
    return result


def consistent(step, data):
    """Contradictory adapter evidence takes precedence over a success flag."""
    if not isinstance(data, dict):
        return False
    args = step.args
    if step.tool in {"desktop_app", "window_action", "app_volume", "media_control"}:
        if "app" in data and "app" in args and args["app"] != data["app"]:
            return False
    if step.tool in {"system_volume", "app_volume"}:
        action = args["action"]
        if action == "set" and "percent" in data:
            return type(data["percent"]) is int and data["percent"] == args["percent"]
        if action in {"mute", "unmute"} and "muted" in data:
            return data["muted"] is (action == "mute")
    if step.tool == "theme_set" and "mode" in data:
        return data["mode"] == args["mode"]
    if step.tool == "timer_start" and "seconds" in data:
        return data["seconds"] == args["seconds"]
    if step.tool in {"chrome_video","media_control"}:
        key = {"pause":"paused", "play":"paused", "mute":"muted", "unmute":"muted"}.get(args["action"])
        if key and key in data:
            return data[key] is (args["action"] in {"pause","mute"})
    return True
