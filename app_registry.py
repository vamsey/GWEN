"""Single source of truth for GWEN's known apps, aliases, processes, and display labels."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Predefined launch URIs, executables, and user folders for local direct launching.
LAUNCH_TARGETS = {
    "settings": "ms-settings:",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "spotify": "spotify:",
    "chrome": "chrome.exe",
    "file explorer": "explorer.exe",
    "wallpaper": "ms-settings:personalization-background",
    "themes": "ms-settings:colors",
    "youtube": "https://www.youtube.com/",
    "vs code": "vscode://",
    "paint": "mspaint.exe",
    "wifi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth",
    "sound": "ms-settings:sound",
    "display": "ms-settings:display",
    "google": "https://www.google.com/",
    "gmail": "https://mail.google.com/",
    "github": "https://github.com/",
    "chatgpt": "https://chatgpt.com/",
    "camera": "microsoft.windows.camera:",
    "photos": "ms-photos:",
    "clock": "ms-clock:",
    "store": "ms-windows-store:",
    "whatsapp": "whatsapp:",
    "downloads": str(Path.home() / "Downloads"),
    "documents": str(Path.home() / "Documents"),
}

# Spoken / typed variations normalized to canonical app keys.
APP_ALIASES = {
    "note pad": "notepad",
    "you tube": "youtube",
    "v s code": "vs code",
    "visual studio code": "vs code",
    "vs code editor": "vs code",
    "vscode": "vs code",
    "spot if i": "spotify",
    "spot a fly": "spotify",
    "spot i fy": "spotify",
    "spot a fi": "spotify",
    "google chrome": "chrome",
    "browser": "chrome",
    "code editor": "vs code",
    "windows settings": "settings",
    "explorer": "file explorer",
    "files": "file explorer",
    "background": "wallpaper",
    "wallpaper settings": "wallpaper",
    "dark mode": "themes",
    "light mode": "themes",
    "wi fi": "wifi",
    "microsoft store": "store",
    "git hub": "github",
    "chat gpt": "chatgpt",
    "word": "word",
    "edge": "microsoft edge",
    "power point": "powerpoint",
}

# Desktop apps managed by the UFO inspector and planner (order preserved for prompts).
MANAGED_PROCESSES = {
    "notepad": "notepad.exe",
    "chrome": "chrome.exe",
    "file explorer": "explorer.exe",
    "paint": "mspaint.exe",
    "settings": "systemsettings.exe",
    "vs code": "code.exe",
    "spotify": "spotify.exe",
    "calculator": "calculatorapp.exe",
    "intellij": "idea64.exe",
    "brave": "brave.exe",
    "microsoft edge": "msedge.exe",
    "discord": "discord.exe",
}

PLANNER_TARGETS = tuple(MANAGED_PROCESSES.keys())

# Human-readable labels when title-casing is inaccurate.
DISPLAY_NAMES = {
    "vs code": "VS Code",
    "intellij": "IntelliJ",
    "file explorer": "File Explorer",
    "chatgpt": "ChatGPT",
    "gwen": "GWEN",
    "whatsapp": "WhatsApp",
    "docker": "Docker Desktop",
    "microsoft edge": "Microsoft Edge",
}

# Known product window title suffixes (never expose private document or tab titles).
PRODUCT_LABELS = {
    "google chrome": "chrome",
    "microsoft edge": "microsoft edge",
    "brave": "brave",
    "chatgpt": "chatgpt",
    "visual studio code": "vs code",
    "intellij idea": "intellij",
    "spotify": "spotify",
    "discord": "discord",
    "whatsapp": "whatsapp",
    "telegram": "telegram",
    "telegram desktop": "telegram",
    "cursor": "cursor",
    "slack": "slack",
    "zoom": "zoom",
    "firefox": "firefox",
    "mozilla firefox": "firefox",
    "calculator": "calculator",
    "settings": "settings",
    "microsoft teams": "teams",
    "steam": "steam",
    "windows terminal": "terminal",
    "microsoft word": "word",
    "excel": "excel",
    "paint": "paint",
    "notepad": "notepad",
    "gwen": "gwen",
    "codex": "codex",
    "postman": "postman",
    "docker desktop": "docker",
}

# Apps supported in compound mixer commands and media follow-up context.
MIXER_APPS = ("spotify", "chrome", "vlc", "discord", "firefox", "edge")
MEDIA_FOLLOWUP_APPS = ("spotify", "chrome", "youtube", "vlc", "discord", "edge", "firefox")
DESKTOP_MEDIA_APPS = ("spotify", "chrome", "vlc", "edge", "firefox")


def canonical_app(name: str) -> str:
    """Resolve an alias or product label to its canonical app key."""
    resolved = APP_ALIASES.get(name, name)
    return PRODUCT_LABELS.get(resolved, resolved)


def display_name(key: str) -> str:
    """Return the user-facing title for a canonical app key."""
    return DISPLAY_NAMES.get(key, key.title())
