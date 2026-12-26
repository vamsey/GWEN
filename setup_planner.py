"""Install the UFO host planning dependencies and verified local weights on Windows."""
import hashlib
import shutil
import subprocess
import sys
from planner import MODEL, HOST, SOURCE
from setup_ufo import ROOT, run, revision

URL = ("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/"
       "91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf")
SHA = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
REQUIRES = """rich==14.1.0 pydantic==2.11.7 PyYAML==6.0.1 colorama==0.4.6
psutil==5.9.8 art==6.1 requests pillow==11.3.0 openai==1.66.2 numpy==1.26.4
websockets==14.2 pydantic-settings==2.10.1 jinja2 diskcache pywin32
pywinauto==0.6.8 comtypes==1.4.11 uiautomation==2.0.18 fastmcp==2.11.3
mcp==1.13.1 fastapi==0.116.1 jsonschema==4.25.1 pandas==2.2.3""".split()


def verified(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == SHA


if __name__ == "__main__":
    if not SOURCE.exists():
        run(sys.executable, ROOT/"setup_ufo.py")
    if subprocess.check_output(["git","-C",SOURCE,"rev-parse","HEAD"], text=True).strip() != revision:
        raise SystemExit("Check the UFO checkout against setup_ufo.py.")
    uv = ROOT/".runtime/uv.exe"
    tool = str(uv) if uv.exists() else shutil.which("uv")
    if tool:
        if not HOST.exists():
            run(tool, "venv", "--python", sys.executable, HOST.parent.parent)
        run(tool, "pip", "install", "--python", HOST, *REQUIRES)
    else:
        run(sys.executable, "-m", "venv", HOST.parent.parent)
        run(HOST, "-m", "pip", "install", *REQUIRES)
    if not MODEL.exists():
        temp = MODEL.with_suffix(".download")
        run("curl.exe", "-fsSL", "--retry", "3", URL, "-o", temp)
        if not verified(temp):
            raise SystemExit("Model checksum mismatch")
        temp.rename(MODEL)
    elif not verified(MODEL):
        raise SystemExit("Existing model checksum mismatch")
    print("GWEN planner installed.")
