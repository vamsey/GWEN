"""GWEN's bounded interface between a planning worker and verified desktop tools."""
import json
import logging
import os
import re
import subprocess
import time
import threading
import queue
import run_scope
from app_registry import PLANNER_TARGETS as TARGETS
from tools_gwen import ROOT, normalize
import windows_agent as desktop

session_key = None
HOST = desktop.ENGINE / "host/Scripts/python.exe"
SOURCE = desktop.ENGINE / "ufo-src"
MODEL = ROOT / ".runtime/qwen-1.5b.gguf"
COMMANDS = {"list apps": ("list", "")}
for name in TARGETS:
    for verb in ("open", "focus", "check"):
        COMMANDS[f"{verb} {name}"] = (verb, name)


def requested(text):
    cmd = normalize(text)
    return (cmd.startswith(("plan ", "agent ", "plan:", "agent:")) or
            bool(re.search(r"\b(open|launch|start|switch to|focus|check|list|show|bring up)\b", cmd)
                 and re.search(r"\b(and|then|afterwards|followed by)\b", cmd)))


def direct_plan(text):
    """Bypass model startup only when every clause maps to an exact tool."""
    parts = re.split(r"\s+(?:and then|and|then|followed by)\s+", normalize(text))
    if not 2 <= len(parts) <= 5:
        return None
    steps = []
    for part in parts:
        if part in ("list apps", "list open apps", "show open apps", "what apps are open"):
            steps.append("list apps")
            continue
        part = re.sub(r"^(?:switch to|bring up) ", "focus ", part)
        part = re.sub(r"^(?:start|launch) ", "open ", part)
        if part not in COMMANDS:
            return None
        steps.append(part)
    return steps


def validate(steps):
    if (not isinstance(steps, list) or not 1 <= len(steps) <= 5 or
            any(type(step) is not str or step not in COMMANDS for step in steps)):
        raise ValueError("Unsupported plan")
    return tuple(steps)


def idle_seconds():
    """Release local model weights sooner when Windows has little available RAM."""
    if os.getenv("GWEN_PROVIDER","local").lower() != "local":
        return 120
    try:
        import psutil
        available = psutil.virtual_memory().available
        if available < 768 * 1024**2:
            return 5
        if available < 1536 * 1024**2:
            return 25
    except (ImportError, OSError, AttributeError):
        pass
    return 120


class PlanningWorker:
    """Serialize requests and reuse warmed weights for up to two minutes."""
    def __init__(self):
        self.lock = threading.Lock()
        self.child = None
        self.timer = None

    @staticmethod
    def read(child, replies):
        for line in child.stdout:
            if line.startswith(b"GWEN_RESULT "):
                replies.put(line[12:])
        replies.put(None)

    def close(self):
        if self.child:
            self.child.kill()
            self.child.wait()
            self.child.stdin.close()
            self.child.stdout.close()
            self.child = None

    def expire(self):
        with self.lock:
            if self.timer is threading.current_thread():
                self.close()

    def ask(self, text, cancel, timeout, *, cross_app=False, recovery=False, project=False, goal=False, context=""):
        scope = run_scope.current()
        if scope:
            scope.model()
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if not self.child or self.child.poll() is not None:
                self.close()
                self.child = subprocess.Popen([str(HOST), str(ROOT / "planner_worker.py")],
                    cwd=SOURCE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                    env={**os.environ, **({os.environ["GWEN_PROVIDER"].upper()+"_API_KEY":session_key} if session_key else {}), "PYTHONUTF8":"1", "HF_HUB_OFFLINE":"1"})
                self.replies = queue.Queue()
                threading.Thread(target=self.read,args=(self.child,self.replies),daemon=True).start()
            try:
                if scope:
                    scope.checkpoint()
                    timeout = min(timeout, scope.remaining())
                payload = {"request":text[:450],"cross_app":cross_app,"recovery":recovery,"project":project,"goal":goal}
                if context:
                    payload["context"] = str(context)[:1200]
                self.child.stdin.write(json.dumps(payload).encode()+b"\n")
                self.child.stdin.flush()
                end = time.monotonic()+timeout
                while not cancel.is_set():
                    if time.monotonic() >= end:
                        raise TimeoutError
                    try:
                        output = self.replies.get(timeout=.15)
                    except queue.Empty:
                        continue
                    if not output:
                        raise RuntimeError("Planner unavailable. Check setup_planner.py.")
                    result = json.loads(output)
                    if scope:
                        scope.charge(result.get("usage"), (payload, output),
                                     os.getenv("GWEN_PROVIDER", "local") == "local")
                        scope.checkpoint()
                    self.timer = threading.Timer(idle_seconds(), self.expire)
                    self.timer.daemon = True
                    self.timer.start()
                    return result
                raise InterruptedError
            except Exception:
                self.close()
                raise


worker = PlanningWorker()


def propose(text, cancel, timeout=90):
    direct = direct_plan(text)
    if direct:
        return direct
    if not HOST.exists():
        raise RuntimeError("Planner setup is missing. Run setup_planner.py.")
    if cancel.is_set():
        raise InterruptedError
    if re.search(r"\b(delete|remove|close|send|purchase|pay|install|uninstall|shutdown|restart|format|erase|download|upload)\b", text, re.I):
        raise ValueError("Unsupported operation")
    result = worker.ask(text, cancel, timeout)
    if result.get("error"):
        raise RuntimeError(result["error"])
    proposed = list(validate(result["steps"]))
    # A desktop enum is not sufficient authorization to launch a different app.
    import agent_tasks
    source = agent_tasks.clauses(text)
    expected = agent_tasks.compile_plan(source, None)
    if (any(step.tool != "desktop" for step in expected)
            or proposed != [step.label for step in expected]):
        raise ValueError("Desktop proposal changed the request")
    return proposed


def run(text, cancel, progress, approve, provider=propose, execute=desktop.execute):
    try:
        progress("Planning desktop steps...")
        plan = validate(provider(text, cancel))
        if cancel.is_set() or not approve(plan):
            return "Cancelled. No steps ran."
        reports = []
        scope = run_scope.current()
        if scope and len(plan) > scope.budget.max_steps:
            return "Action limit exceeded. No steps ran."
        for i, step in enumerate(plan, 1):
            if cancel.is_set():
                reports.append("Stopped.")
                break
            progress(f"{i}/{len(plan)}  {step.capitalize()}")
            run_scope.action()
            task = COMMANDS[step]
            report = execute(task, cancel)
            if not cancel.is_set() and task[0] in ("check", "list") and report.startswith(
                    ("Desktop check timed out", "I couldn't check Windows")):
                report = execute(task, cancel)
            reports.append(report)
            if not desktop.verified(task, report):
                if i < len(plan):
                    reports.append("Stopped before the next step.")
                break
        return " ".join(reports)
    except InterruptedError:
        return "Stopped before execution."
    except TimeoutError:
        return "Planning timed out. No steps ran."
    except ValueError:
        return "I couldn't plan that safely. Try opening, switching or checking apps."
    except RuntimeError as error:
        return str(error)
    except Exception:
        logging.exception("Planner failure")
        return "The planner stopped unexpectedly."
