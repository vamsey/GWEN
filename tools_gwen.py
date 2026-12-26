"""GWEN's local tools. Only predefined destinations or installed shortcuts can run."""
import os, re, time, threading, logging
from pathlib import Path
from urllib.parse import quote
from functools import lru_cache

ROOT = Path(__file__).resolve().parent
APPS = {
    "settings":"ms-settings:", "notepad":"notepad.exe", "calculator":"calc.exe",
    "spotify":"spotify:", "chrome":"chrome.exe", "file explorer":"explorer.exe",
    "wallpaper":"ms-settings:personalization-background", "themes":"ms-settings:colors",
    "youtube":"https://www.youtube.com/", "vs code":"vscode://", "paint":"mspaint.exe",
    "wifi":"ms-settings:network-wifi", "bluetooth":"ms-settings:bluetooth",
    "sound":"ms-settings:sound", "display":"ms-settings:display",
    "google":"https://www.google.com/", "gmail":"https://mail.google.com/",
    "github":"https://github.com/", "chatgpt":"https://chatgpt.com/",
    "camera":"microsoft.windows.camera:", "photos":"ms-photos:",
    "clock":"ms-clock:", "store":"ms-windows-store:", "whatsapp":"whatsapp:",
    "downloads":str(Path.home() / "Downloads"), "documents":str(Path.home() / "Documents")
}
ALIASES = {"note pad":"notepad", "you tube":"youtube","v s code":"vs code",
    "visual studio code":"vs code","vs code editor":"vs code","vscode":"vs code",
    "spot if i":"spotify","spot a fly":"spotify","spot i fy":"spotify",
    "spot a fi":"spotify","google chrome":"chrome","browser":"chrome","code editor":"vs code",
    "windows settings":"settings","explorer":"file explorer","files":"file explorer",
    "background":"wallpaper","wallpaper settings":"wallpaper","dark mode":"themes",
    "light mode":"themes","wi fi":"wifi","microsoft store":"store","git hub":"github",
    "chat gpt":"chatgpt","word":"word","edge":"microsoft edge","power point":"powerpoint"}
def clean(text):
    return " ".join(text.lower().strip(" .?!").replace(",", " ").split())

def key(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())

@lru_cache(maxsize=1)
def shortcuts():
    found = {}
    for folder in (Path(os.environ["ProgramData"]), Path.home()/"AppData/Roaming"):
        for link in (folder/"Microsoft/Windows/Start Menu/Programs").rglob("*.lnk"):
            if not re.search(r"uninstall|remove|setup|installer|powershell|command prompt|terminal|administrative tools|python|script|reset|shutdown|restart|repair", str(link), re.I):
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

