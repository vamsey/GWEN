"""Session-only targets. Never insert remembered paths into a model prompt."""
import os
import re
import time
from pathlib import Path
from app_registry import DESKTOP_MEDIA_APPS, MEDIA_FOLLOWUP_APPS
from tools_gwen import normalize


class Clarify(ValueError):
    pass


class Targets:
    def __init__(self, memory=None):
        self.observations = None
        self.memory = memory
        self.clear()

    def clear(self):
        self.recent = {}
        if self.observations is not None:
            self.observations.clear()

    def record(self,app,media=False):
        if not app:
            return
        now=time.monotonic()
        self.recent["app"]=(app,now)
        if media:
            self.recent["media"]=(app,now)
        if self.memory is not None:
            self.memory.record_app(app, media=media)

    def target(self,kind):
        name,when=self.recent.get(kind,(None,0))
        if name and time.monotonic()-when<600:
            return name

    def observed(self,tool,args,label="",report=""):
        if tool=="desktop" and label.startswith(("open ","focus ")):
            app=label.partition(" ")[2]
            self.record(app, app in DESKTOP_MEDIA_APPS)
        elif tool=="store_spotify":
            self.record("spotify",True)
        elif tool=="spotify_play" and report.startswith("Playing "):
            self.record("spotify",True)
        elif tool in ("mixer","media","app_volume","media_control"):
            self.record(args.get("app"),True)
        elif tool=="chrome_video" and report.startswith("Video "):
            self.record("youtube" if args.get("youtube") else "chrome",True)
        elif tool=="tab":
            self.record("youtube" if args["name"] in ("youtube","you tube") else "chrome",True)
        elif tool=="window_action":
            self.record(args.get("app") or args.get("name"))

    def resolve(self,text):
        cmd=re.sub(r"^(?:now |and |then )+","",normalize(text))
        volume=re.fullmatch(r"(?:reduce|lower|set|turn|change|raise|increase) (?:its volume|it|the volume of (?:it|that app))(?: down| up)? to (\d{1,3})(?:%| percent)?",cmd)
        mute=re.fullmatch(r"(mute|unmute) (?:it|that app)",cmd)
        playback=re.fullmatch(r"(pause|resume|play) (?:it|that|that video|the same video)",cmd)
        window=re.fullmatch(r"(maximize|minimize|restore|switch to|focus|open) (?:it|that app|that window)",cmd)
        if window:
            app=self.target("app")
            if app=="youtube":app="chrome"
            if not app:raise Clarify("Which app do you mean?")
            return window[1]+" "+app
        if volume or mute or playback:
            app=self.target("media") or self.target("app")
            if app not in MEDIA_FOLLOWUP_APPS:
                raise Clarify("Which media app do you mean?")
            if playback:
                if app in ("youtube","chrome"):
                    return playback[1]+" "+app+" video"
                if app!="spotify":
                    raise Clarify("Which player should I control?")
                return ("resume" if playback[1]=="play" else playback[1])+" spotify"
            if app=="youtube":app="chrome"
            if mute:return mute[1]+" "+app
            if int(volume[1])>100:raise Clarify("Choose a volume from 0 to 100%.")
            return f"{app} volume to {volume[1]}%"
        if re.fullmatch(r"(?:open|show|launch) (?:my |the )?(?:coding |current |main )?project(?: folder)?",cmd):
            return "open my coding project"
        return text


def project_folder(box):
    memory=box.context.get("memory") if box else None
    matches=set()
    for fact in memory.facts if memory else []:
        m=re.fullmatch(r"(?:my )?(?:coding |current |main )?project(?: folder)? (?:is(?: in| at)?|at|in) (.+)",fact["fact"],re.I)
        if not m:continue
        value=m[1].strip(' "')
        if re.fullmatch(r"[A-Za-z]:[\\/].+",value):
            matches.add(Path(value))
    if len(matches)>1:
        raise Clarify("Several project folders are saved. Forget the outdated entry first.")
    if not matches:
        raise Clarify(r"Tell me the folder first. Try 'Remember that my coding project is C:\Projects\PlacementSheet'.")
    folder=matches.pop()
    if not folder.is_dir():
        raise Clarify("Your saved project folder is unavailable. Check its location.")
    return folder.resolve()


def open_project(folder,cancel):
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitialize()
    try:
        shell=Dispatch("Shell.Application")
        if cancel.is_set() or not folder.is_dir():
            return False,"Project folder unavailable or cancelled."
        os.startfile(str(folder))
        for _ in range(12):
            if cancel.wait(.25):return False,"Stopped."
            for window in shell.Windows():
                try:
                    if Path(window.Document.Folder.Self.Path)==folder:
                        return True,f"Opened {folder.name} in File Explorer."
                except Exception:
                    continue
        return False,"I couldn't verify the project folder in Explorer."
    finally:
        pythoncom.CoUninitialize()
