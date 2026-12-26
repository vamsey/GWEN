"""Per-user Groq credential storage. Only Windows-encrypted data reaches disk."""
import os
import win32crypt
from tools_gwen import ROOT

KEY = ROOT / ".runtime/groq.dpapi"
MODE = ROOT / ".runtime/ai-mode"
CHAT = "openai/gpt-oss-20b"
PLAN = "openai/gpt-oss-120b"


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def save(key):
    if not key.startswith("gsk_") or len(key)<20 or not key.isascii() or any(c.isspace() for c in key):
        raise ValueError("Expected a Groq API key starting with gsk_.")
    encrypted = win32crypt.CryptProtectData(key.encode(), "GWEN Groq", None, None, None, 1)
    write(KEY, encrypted)


def read():
    if not KEY.exists():
        return None
    return win32crypt.CryptUnprotectData(KEY.read_bytes(), None, None, None, 1)[1].decode()


def activate(online, remember=True):
    import planner
    key = read() if online else None
    if online and not key:
        raise ValueError("Save a Groq key first.")
    if remember:
        write(MODE, b"online" if online else b"offline")
    with planner.worker.lock:
        planner.worker.close()
        planner.session_key = key
        os.environ["GWEN_PROVIDER"] = "groq" if online else "local"


def restore():
    try:
        if MODE.exists():
            activate(MODE.read_bytes()==b"online", remember=False)
    except Exception:
        activate(False, remember=False)
        return False
    return True
