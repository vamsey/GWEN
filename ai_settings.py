"""Per-provider credential storage. Only Windows-encrypted data reaches disk."""
import os
import win32crypt
from tools_gwen import ROOT

KEY = ROOT / ".runtime/groq.dpapi"
MODE = ROOT / ".runtime/ai-mode"
PLAN = "openai/gpt-oss-120b"


CHAT = PLAN
PROVIDERS = {
    "groq": ("Groq GPT-OSS 120B", PLAN, "https://api.groq.com/openai/v1", "console.groq.com/keys"),
    "gemini": ("Gemini 3.6 Flash", "gemini-3.6-flash", "https://generativelanguage.googleapis.com/v1beta/openai", "aistudio.google.com/apikey"),
    "deepseek": ("DeepSeek V4.1 Flash", "deepseek-flash", "https://api.deepseek.com", "platform.deepseek.com/api_keys"),
}


def key_path(provider):
    if provider not in PROVIDERS:
        raise ValueError("Unknown provider.")
    return KEY if provider=="groq" else KEY.with_name(provider+".dpapi")


def options(provider):
    if provider=="groq":
        return {"max_completion_tokens":1024}
    if provider=="deepseek":
        return {"max_tokens":2048,"thinking":{"type":"disabled"}}
    return {"max_tokens":2048}


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def save(key, provider="groq"):
    if len(key)<20 or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Check your API key.")
    if (provider=="groq") != key.startswith("gsk_") or (provider=="deepseek") != key.startswith("sk-"):
        raise ValueError("Check that your API key matches the selected provider.")
    encrypted=win32crypt.CryptProtectData(key.encode(),"GWEN "+provider,None,None,None,1)
    write(key_path(provider),encrypted)


def read(provider="groq"):
    path=key_path(provider)
    if not path.exists():
        return None
    return win32crypt.CryptUnprotectData(path.read_bytes(),None,None,None,1)[1].decode()


def activate(online, remember=True, provider="groq"):
    import planner
    key=read(provider) if online else None
    if online and not key:
        raise ValueError("Save a key for this provider first.")
    selected=provider if online else "local"
    with planner.worker.lock:
        if remember:
            write(MODE,selected.encode())
        planner.worker.close()
        planner.session_key=key
        os.environ["GWEN_PROVIDER"]=selected


def restore():
    try:
        if MODE.exists():
            value=MODE.read_text().strip()
            provider={"online":"groq","offline":"local"}.get(value,value)
            activate(provider!="local",remember=False,provider=provider)
    except Exception:
        activate(False,remember=False)
        return False
    return True
