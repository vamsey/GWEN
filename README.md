# GWEN 0.1 for Windows 11

On the configured laptop double-click Start-GWEN.cmd. Hover at the top center,
click the field and type a command. Enter submits, Escape collapses, X quits.
Click the microphone status to turn voice activation off or on. The microphone
runs locally while enabled. There is no audio recording or transcript log.
Voice commands use a small English vocabulary. Say "Hey Gwen, open Settings"
or say "Hey Gwen", pause until Listening appears and speak within 7 seconds.
Try open Notepad, open Spotify, open Calculator, change my wallpaper,
open themes, what time is it. Wallpaper and themes open their Settings pages.
Typed "play <song>" opens Spotify search. Voice search vocabulary is limited.
No automatic playback, arbitrary shell execution, cloud chat or startup task.

## Fresh setup from source
Use Python 3.12 x64 on Windows. From the extracted directory run in PowerShell

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    New-Item -ItemType Directory -Force .runtime
    curl.exe -fL https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip -o .runtime\model.zip
    tar.exe -xf .runtime\model.zip -C .runtime
    .\.venv\Scripts\python.exe checks.py
    .\Start-GWEN.cmd

For troubleshooting run .\.venv\Scripts\python.exe gwen.py in PowerShell
and inspect .runtime\gwen.log. The source archive excludes dependencies and model.
