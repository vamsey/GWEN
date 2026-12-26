# GWEN 0.3 for Windows 11

Double-click Start-GWEN.cmd on the configured laptop. Hover at the top center,
click to type, use Enter to submit and Escape to fold. Closing chat leaves the
notch running. The compact dot is green while listening and gray otherwise.
Use the expanded microphone button to mute or unmute. Turn off notch hides
only the overlay and leaves voice settings unchanged. Restore it from Show
notch in chat or the GWEN tray menu. Quit GWEN stops the assistant completely.
Run gwen.py with --notch-only to start without opening chat. No automatic startup.

Say "Hey Gwen, could you open Discord for me?" or say "Hey Gwen" and finish
a command within seven seconds. Try "open VS Code", "search YouTube for Java",
"what time is it", "I need something to do calculations", or a short question.
If a suggested command appears, click the text field and press Enter to run it.
Direct commands launch immediately. Spotify opens search. Wallpaper and theme
commands open Windows settings. They do not change preferences automatically.

Vosk listens locally. Whisper base.en transcribes after wake detection, with tiny.en as an installation fallback.
For unclear commands, repeat the command within seven seconds of the retry prompt.
GWEN keeps up to 12 seconds of recent microphone input in memory for recognition.
The app does not save recordings or transcript history to disk. Search requests
go to the selected service. Qwen2.5 0.5B Instruct Q4_K_M runs locally and
remembers the previous Q&A in memory. Answers may be inaccurate. AI shortcuts
come from a fixed menu. AI text is never treated as a shell command.

Click the notch mask to restore chat. Closing chat keeps the notch running. Use Quit GWEN to exit. A built-in calculator opens when Windows Calculator is unavailable.

## Reinstall from source in PowerShell with Python 3.12 x64

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m pip install --only-binary llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.2
    New-Item -ItemType Directory -Force .runtime\whisper
    curl.exe -fL https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip -o .runtime\model.zip
    tar.exe -xf .runtime\model.zip -C .runtime
    foreach($name in 'config.json','tokenizer.json','vocabulary.txt','model.bin'){curl.exe -fL "https://huggingface.co/Systran/faster-whisper-tiny.en/resolve/main/$name" -o ".runtime\whisper\$name"}
    New-Item -ItemType Directory -Force .runtime\whisper-base.en
    foreach($name in 'config.json','tokenizer.json','vocabulary.txt','model.bin'){curl.exe -fL "https://huggingface.co/Systran/faster-whisper-base.en/resolve/3d3d5dee26484f91867d81cb899cfcf72b96be6c/$name" -o ".runtime\whisper-base.en\$name"}
    .\.venv\Scripts\python.exe setup_ufo.py
    curl.exe -fL https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf -o .runtime\qwen.gguf
    .\.venv\Scripts\python.exe checks.py
    .\Start-GWEN.cmd

For troubleshooting run .\.venv\Scripts\python.exe gwen.py and inspect
.runtime\gwen.log. Source archive excludes dependencies, generated audio
fixtures and models. Speech tests skip absent fixtures.

