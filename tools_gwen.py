"""GWEN's local tools. Only predefined destinations or installed shortcuts can run."""
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from app_registry import APP_ALIASES as ALIASES
from app_registry import LAUNCH_TARGETS as APPS
from app_registry import ROOT

_UNSAFE_SHORTCUT = re.compile(
    r"uninstall|remove|setup|installer|powershell|command prompt|terminal|"
    r"administrative tools|python|script|reset|shutdown|restart|repair",
    re.I,
)


def clean(text):
    return " ".join(text.lower().strip(" .?!").replace(",", " ").split())


def key(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _walk_links(root: Path):
    """Yield .lnk files under root, safely skipping directories denied by Windows ACLs."""
    try:
        if not root.is_dir():
            return
    except OSError:
        return
    for current, _, filenames in os.walk(root, onerror=lambda _err: None):
        for filename in filenames:
            if filename.lower().endswith(".lnk"):
                yield Path(current) / filename


@lru_cache(maxsize=1)
def shortcuts():
    found = {}
    program_data = os.environ.get("ProgramData")
    roots = [Path.home() / "AppData/Roaming"]
    if program_data:
        roots.insert(0, Path(program_data))
    for folder in roots:
        for link in _walk_links(folder / "Microsoft/Windows/Start Menu/Programs"):
            if not _UNSAFE_SHORTCUT.search(str(link)):
                found[key(link.stem)] = str(link)
    return found

def normalize(text):
    cmd = re.sub(r"^(?:(?:hey |hi )?gwen |please |(?:can|could|would|will) you |i (?:want|need) you to |you (?=open |launch |start ))+", "", clean(text))
    return re.sub(r"(?: (?:please|for me|right now|thanks|on my (?:laptop|computer|pc)))+$", "",cmd)

def local(text, launch=os.startfile):
    cmd = normalize(text)
    if cmd in ("hello","hi","hey gwen","gwen","hello gwen"):
        return "Hi! How can I help?"
    if cmd in ("time","what time is it","what is the time","what's the time","tell me the time","tell me what time it is","what time is it now","what is the current time"):
        return time.strftime("It's %#I:%M %p.")
    if cmd in ("date","what day is it","what's the date","what is today's date","what is the date today","today's date"):
        return time.strftime("Today is %A, %B %#d.")
    if cmd in ("help","what can you do"):
        return "Try open Discord, search YouTube for jazz, play After Hours, or ask a question."
    if re.fullmatch(r"(?:change|switch|set)(?: my| the)? (?:wallpaper|background)",cmd):
        cmd = "open wallpaper"
    if re.fullmatch(r"(?:switch|change|set|turn on|enable).* (?:light|dark) (?:mode|theme)",cmd):
        cmd = "open themes"
    match = re.fullmatch(r"(?:search (google|youtube|you tube|spotify) for|google|search for|play) (.+)",cmd)
    if match:
        target = match[1] or ("spotify" if cmd.startswith("play ") else "google")
        query = match[2]
        suffix = re.search(r" on (spotify|youtube|you tube|google)$",query)
        if suffix:
            target,query = suffix[1],query[:suffix.start()]
        term = quote(query,safe="")
        if target == "spotify":
            try:
                launch("spotify:search:"+term)
            except OSError:
                launch("https://open.spotify.com/search/"+term)
            return "Opening Spotify search. Choose a result to play."
        if target in ("youtube","you tube"):
            launch("https://www.youtube.com/results?search_query="+term)
            return "Opening YouTube results."
        launch("https://www.google.com/search?q="+term)
        return "Opening Google results."
    name = re.sub(r"^(?:open up|open|start|launch|bring up|go to|take me to|show me|pull up|run) (?:my |the )?", "",cmd)
    name = re.sub(r" (application|app|folder)$","",name)
    name = ALIASES.get(name,name)
    link = shortcuts().get(key({"chrome":"google chrome","vs code":"visual studio code"}.get(name,name)))
    if name in APPS and name not in ("chrome","vs code","spotify","whatsapp"):
        link = None
    if name not in APPS and name == cmd and not re.fullmatch(r"[a-z0-9 ]+", name):
        return None
    dest = link or APPS.get(name)
    if dest:
        try:
            launch(dest)
        except OSError:
            if name != "spotify":
                raise
            launch("https://open.spotify.com/")
        if name in ("themes","wallpaper"):
            return "Opening personalization settings. Choose your preferred option there."
        return "Opening " + name.title() + "."
    if re.match(r"^(?:open|launch|start|run) ",cmd):
        return "I couldn't find that app. Try its exact Start menu name."
    return None

def execute(text, launch=os.startfile):
    return local(text,launch) or "No matching shortcut."

