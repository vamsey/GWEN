"""GWEN policy and UI adapter for the upstream Jarvis registry."""
from approval import RequiredReview
import ctypes
import json
import logging
import re
import sys
import time
from functools import lru_cache
from pathlib import Path

from setup_jarvis import SOURCE
from tools_gwen import ROOT, normalize

READ = set("get_datetime system_status system_stats list_timers".split())
SUPPORTED = READ | set("""theme brightness volume radio audio_output wifi open_settings
open_folder desktop_action window_action close_window top_processes find_process
set_timer cancel_timer take_note read_notes find_files take_screenshot
read_clipboard copy_to_clipboard""".split())
DIRECT_ONLY = {"press_keys", "type_text"}
SHORTCUTS = {"ctrl+s","ctrl+a","ctrl+c","ctrl+z","ctrl+y","ctrl+f","f5"}
DESKTOP = {"show_desktop","task_view","next_desktop","previous_desktop","task_manager",
           "notifications","quick_settings","minimize_all","restore_all","file_explorer"}


@lru_cache(maxsize=1)
def registry():
    if not (SOURCE/"jarvis/tools/registry.py").exists():
        return None
    sys.path.insert(0,str(SOURCE))
    try:
        import yaml
        from jarvis.config import Section
        from jarvis.tools import ToolBox, builtin, windows, system_ext
        cfg = Section(yaml.safe_load((SOURCE/"config.yaml").read_text(encoding="utf-8-sig")))
        cfg["mcp_servers"] = []

        cfg["tools"].update(notes_file=str(ROOT/".runtime/notes.md"),
                            screenshots_dir=str(ROOT/".runtime/screenshots"),
                            search_dirs=[str(Path.home()/x) for x in
                                         ("Desktop","Documents","Downloads","OneDrive/Documents")])
        from jarvis.tools import chrome, memory_tools, spotify_tools
        import integrations
        box = ToolBox(cfg,context={"memory":integrations.configure(cfg)})
        box.tools = {k:v for k,v in box.tools.items() if k in SUPPORTED|DIRECT_ONLY|integrations.EXTRA}
        return box
    except Exception:
        logging.exception("Jarvis integration unavailable")
        return None
    finally:
        sys.path.remove(str(SOURCE))


def schemas(text):
    box=registry()
    if not box:
        return []
    return [t.schema(box.cfg) for name,t in box.tools.items()
            if name in SUPPORTED and t.allowed_for(text) and
            (t.triggers or name in READ or re.search(name.split("_")[-1],text,re.I))]


def route(text):
    box=registry()
    if not box:
        return None
    from jarvis import router
    from jarvis.tools import windows
    cmd=normalize(text)
    m=re.fullmatch(r"(maximize|minimize|restore|close) (.+)",cmd)
    if m:
        return ("close_window",dict(name=m[2])) if m[1]=="close" else ("window_action",dict(name=m[2],action=m[1]))
    m=re.fullmatch(r"snap (.+?) (?:to the )?(left|right)",cmd)
    if m:return "window_action",dict(name=m[1],action="snap_"+m[2])
    m=re.fullmatch(r"(?:(?:switch|change|set|turn on|enable) (?:to )?)?(dark|light) (?:mode|theme)(?: on)?",cmd)
    if m:return "theme",dict(mode=m[1])
    m=re.fullmatch(r"press (.+?) in (.+)",cmd)
    if m:return "press_keys",dict(keys=m[1].replace("control","ctrl").replace(" ","+"),target=m[2])
    for pattern,name in [(r"type (.+) (?:in|into) notepad","type_text"),
                         (r"(?:take a note|note)[: ]+(.+)","take_note"),
                         (r"copy (.+) to (?:my |the )?clipboard","copy_to_clipboard")]:
        m=re.fullmatch(pattern,text.strip(),re.I)
        if m:return name,dict(text=m[1])
    if cmd in ("read my notes","show notes"):return "read_notes",{}
    if cmd in ("read clipboard","read my clipboard","what's on my clipboard"):return "read_clipboard",{}
    if cmd in ("what is my volume","what's my volume","system volume"):return "volume",dict(action="get")
    m=re.fullmatch(r"open (.+) settings",cmd)
    if m and m[1] in windows.SETTINGS:return "open_settings",dict(page=m[1])
    m=re.fullmatch(r"open (?:my )?(.+)",cmd)
    if m and m[1] in windows.FOLDERS:return "open_folder",dict(folder=m[1])
    m=re.fullmatch(r"find (?:my |file )?(.+)",cmd)
    if m:return "find_files",dict(name=m[1])
    if cmd.startswith(("switch to ","open ","launch ","start ","play ")):return None
    if cmd in ("list timers","show timers","my timers"):return "list_timers",{}
    if cmd.startswith(("set ","turn ","mute ","unmute ","increase ","decrease ")) and re.search(r"\b(spotify|chrome|discord|vlc|firefox|edge|music)\b",cmd):
        return None
    plan=router.route(cmd,{k:True for k in SUPPORTED})
    if plan and plan[0][0]=="get_datetime":return None
    if plan and len(plan)==1 and plan[0][0] in box.tools:
        return plan[0]


def window_tool(name,args,approve):
    from jarvis.tools import windows
    query=args.get("target") or args.get("name") or "notepad"
    if not query.strip():return "Name a window first."
    hit=windows.find_window(query)
    if not hit:return "I couldn't find a matching window."
    hwnd,title=hit
    import os,win32process
    identity = win32process.GetWindowThreadProcessId(hwnd)
    def current():
        return ((hwnd, title) in windows._visible_windows()
                and win32process.GetWindowThreadProcessId(hwnd) == identity)
    if identity[1]==os.getpid():
        return "Use the GWEN menu to manage this window."
    action=args.get("action",name)
    if name=="press_keys" and args["keys"] not in SHORTCUTS:
        return "That keyboard shortcut isn't enabled."
    if name=="type_text":
        import win32gui
        if win32gui.GetClassName(hwnd)!="Notepad" or not args["text"].isprintable():
            return "I need an open Notepad window and plain text."
    detail=args.get("text") or args.get("keys") or ""
    if not approve((f"{action} {detail} — {title}",)):return "Cancelled."
    if not current():return "The window changed. Please try again."
    user=ctypes.windll.user32
    if name=="close_window":
        user.PostMessageW(hwnd,0x10,0,0)
        time.sleep(.4)
        return "Window closed." if not user.IsWindow(hwnd) else "Close requested. The window is still open."
    if action in ("minimize","maximize","restore"):
        was_iconic=bool(user.IsIconic(hwnd))
        user.ShowWindow(hwnd,{"minimize":6,"maximize":3,"restore":9}[action])
        time.sleep(.2)
        if action=="restore" and was_iconic and current() and user.IsZoomed(hwnd):
            user.ShowWindow(hwnd,9)
            time.sleep(.2)
        state="minimize" if user.IsIconic(hwnd) else "maximize" if user.IsZoomed(hwnd) else "restore"
        return "Window updated." if state==action and current() else "Window change not confirmed."
    windows._focus(hwnd)
    time.sleep(.15)
    if user.GetForegroundWindow()!=hwnd or not current():return "Could not verify focus. No keys sent."
    if action=="focus":return "Window focused."
    if action in ("snap_left","snap_right"):
        windows.send_keys("win+"+action[5:])
    elif name in DIRECT_ONLY:
        registry().run(name,args)
    else:return "Unsupported window action."
    return "Input sent. I couldn't verify the result."


def run(name,args,approve,notify,request,*,model=False):
    try:
        import jsonschema
        from jarvis.tools import windows
        box=registry()
        tool=box.get(name)
        if name not in SUPPORTED|DIRECT_ONLY or not tool or (model and (name in DIRECT_ONLY or not tool.allowed_for(request))):
            return "That tool isn't enabled for this request."
        args=dict(args)
        target=args.pop("target",None) if name=="press_keys" else None
        jsonschema.validate(args,{**tool.parameters,"additionalProperties":False})
        if target:args["target"]=target
        if name in DIRECT_ONLY|{"window_action","close_window"}:
            return window_tool(name,args,approve)
        if name=="desktop_action" and args["action"] not in DESKTOP:return "Desktop action unavailable."
        if name=="open_folder" and args["folder"] not in windows.FOLDERS:return "Choose a standard Windows folder."
        if name=="open_settings" and args["page"] not in windows.SETTINGS:return "Unknown Settings page."
        if name=="set_timer" and not 1<=args["seconds"]<=86400:return "Choose 1 second to 24 hours."
        if not 0<=args.get("percent",0)<=100:return "Use a percentage from 0 to 100."
        if name == "take_screenshot":
            # A manual PNG export is independent of the in-memory vision pipeline.
            import display_manager as dm
            import vision
            if model:
                return "Request a screenshot directly."
            monitors = dm.list_monitors()
            topology = dm.topology_fingerprint(monitors)
            if not approve(RequiredReview("manual export", [
                "Save a PNG of all displays, including visible windows.",
                f"Destination: {ROOT / '.runtime' / 'screenshots'} (local only)",
            ])):
                return "Cancelled."
            if not dm.is_display_enabled() or not monitors or topology != dm.topology_fingerprint():
                return "Display capture is off or the layout changed. Nothing saved."
            windows = vision.enumerate_windows()
            if not windows or dm.private_windows_on_monitors(
                    monitors, windows, vision.is_private_window, vision._window_bounds):
                return "Cannot safely export the desktop. Nothing saved."
        elif name not in READ:
            detail=json.dumps(args,ensure_ascii=False)
            lines = [f"{name.replace('_',' ')} {detail}"]
            if name in {"read_clipboard", "copy_to_clipboard"}:
                lines = RequiredReview("clipboard", lines)
            if not approve(lines):return "Cancelled."
        box.context["notify"]=notify
        result=box.run(name,args)
        if name in ("open_settings","open_folder","desktop_action"):
            return "Windows received the request. I couldn't verify the result."
        if name=="volume" and args.get("action")!="get":
            from observation import observe
            def read_volume():
                return box.run(name, {"action": "get"})
            if args.get("action") == "set":
                return observe(read_volume, lambda reply: verified(name, args, reply)) or "Volume change unverified."
            return read_volume()
        if name=="theme":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,windows.THEME_KEY) as key:
                modes=[winreg.QueryValueEx(key,k)[0] for k in ("AppsUseLightTheme","SystemUsesLightTheme")]
            return ("Windows is in "+("light" if modes[0] else "dark")+" mode.") if modes[0]==modes[1] else "Mixed Windows theme."
        return str(result)[:1200]
    except Exception as error:
        logging.warning("Tool %s failed (%s)",name,type(error).__name__)
        if isinstance(error,PermissionError) or getattr(error,"hresult",None)==-2147024891:
            return "Windows denied access. Quit GWEN from its tray menu and relaunch normally from the desktop."
        return "I couldn't complete that tool request."

def diagnostics():
    import win32api,win32security
    from jarvis_tools import media,appvolume
    levels={4096:"Low (restricted)",8192:"Medium",12288:"High"}
    try:
        token=win32security.OpenProcessToken(win32api.GetCurrentProcess(),8)
        sid=win32security.GetTokenInformation(token,25)[0]
        level=levels.get(int(str(sid).split("-")[-1]),"Other")
    except Exception:
        level="Unknown"
    lines=["Windows integrity: "+level, "Jarvis tools: "+str(len(registry().tools) if registry() else 0)]
    for label,check in [("Media sessions",media.sessions),("Audio mixer",appvolume._sessions)]:
        try:
            check()
            state="Available"
        except Exception as exc:
            state="Access denied" if isinstance(exc,PermissionError) or getattr(exc,"hresult",None)==-2147024891 else "Unavailable"
        lines.append(label+": "+state)
    return "\n".join(lines)


def verified(name, args, reply):
    """Positive evidence only. A dispatch acknowledgment is not a readback."""
    if not isinstance(reply, str) or not reply:
        return False
    if name == "volume":
        m = re.fullmatch(r"Volume is (\d{1,3})%(?: \(muted\))?\.?", reply)
        if not (m and int(m[1]) <= 100):
            return False
        act = args.get("action")
        if act == "get":
            return True
        if act == "set":
            return int(m[1]) == args.get("percent")
        if act == "mute":
            return "(muted)" in reply
        if act == "unmute":
            return "(muted)" not in reply
        if act in ("up", "down"):
            return True
        return False
    if name == "theme":
        return reply == f"Windows is in {args.get('mode')} mode."
    if name == "window_action":
        return reply == ("Window focused." if args.get("action") == "focus" else "Window updated.")
    if name == "close_window":
        return reply == "Window closed."
    if name in READ:
        return not reply.startswith(("That tool isn't", "Windows denied", "I couldn't", "Unavailable"))
    return False
