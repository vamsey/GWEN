"""Replay synthetic 100 ms frames, no microphone, model calls, or desktop actions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REV = "e05ef93ed01dafc335e453a5b37a380258fbfb48"
FILES = ("providers/base.py", "providers/schema.py", "providers/audio.py",
         "providers/llm_openai.py", "providers/engine_pipeline.py", "core/action_loader.py")
CASES = {"short": [1]*8, "long": [1]*22, "pause": [1]*8+[0]*8+[1]*9}

# Run only the pinned, dependency-free provider pipeline in a separate interpreter.
CHILD = """
import asyncio,json,sys,os,numpy
loop = asyncio.new_event_loop()
def guard(event,args):
    if event.startswith(('socket.', 'subprocess.', 'ctypes.')) or event in ('os.system','os.startfile'):
        raise PermissionError(event)
sys.addaudithook(guard)
sys.path.insert(0,os.getcwd())
from providers.engine_pipeline import PipelineEngine

class Model:
    caps = {}
    async def chat(self,*args,**kwargs):
        yield {'text':'Ready.'}

async def run(frames):
    ends=[]
    class STT:
        async def transcribe(self,*args):
            ends.append(index)
            return ''
    eng=PipelineEngine(Model(),stt=STT())
    eng.auto_turn=True
    for index,on in enumerate(frames,1):
        await eng.send_realtime_input(audio=(bytes([0,10,0,246]) if on else bytes(4))*800)
    await eng.close()
    return ends
print(json.dumps({name:loop.run_until_complete(run(frames+[0]*16)) for name,frames in json.loads(sys.stdin.read()).items()}))
loop.close()
"""


def jarvis(repo):
    with tempfile.TemporaryDirectory() as root:
        for f in FILES:
            out = Path(root, f)
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(subprocess.check_output(["git", "-C", repo, "show", REV+":"+f]))
        env = {k:os.environ[k] for k in ("SystemRoot","WINDIR","TEMP","TMP") if k in os.environ}
        child = subprocess.run([sys.executable,"-I","-B","-c",CHILD], cwd=root, env=env,
                               input=json.dumps(CASES), text=True, stdout=subprocess.PIPE,
                               timeout=20, check=True)
        return json.loads(child.stdout.splitlines()[-1])


def gwen(frames):
    from unittest.mock import Mock, patch
    import threading
    import core
    stop = threading.Event()
    window = core.FollowUp()
    clock = Mock()
    clock.monotonic.return_value = 0
    ends = []
    data = iter(enumerate(frames+[0]*16,1))
    index = 0

    def read(timeout):
        nonlocal index
        item = next(data,None)
        if item is None:
            stop.set()
            raise core.queue.Empty
        index,on = item
        clock.monotonic.return_value = index / 10
        return False, (bytes([0,10,0,246]) if on else bytes(4))*800

    def stt(*args, **kwargs):
        ends.append(index)
        stop.set()
        return "test"

    with (patch.dict(os.environ, GWEN_PROVIDER="groq", GWEN_TESTING="1"),
          patch("core.time",clock), patch("core.Session"),
          patch("core._input_settings", return_value=(None,16000)), patch("core.recognizer"),
          patch("personal_wake.load", return_value=None), patch("sounddevice.RawInputStream"),
          patch("core.queue.Queue") as queue, patch("core.transcribe",side_effect=stt)):
        queue.return_value.get.side_effect = read
        window.arm(window.token)
        core.listen(stop, threading.Event(), lambda _:None, lambda _:None, window)
    return ends


if __name__ == "__main__":
    peer = jarvis(sys.argv[1])
    for name,frames in CASES.items():
        ours = gwen(frames)
        if not ours or not peer[name]:
            raise RuntimeError("Missing endpoint for " + name)
        print(name, "ms from last active frame to first endpoint (negative = early cutoff)",
              {k:(v[0]-len(frames))*100 for k,v in (("Jarvis",peer[name]),("GWEN",ours))})
