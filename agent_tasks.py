# Direct dispatch adapted from Theycallmeinsane/jarvis f23879c. See jarvis_tools/LICENSE.
"""Reviewed cross-app plans. Models only propose text. Local adapters own execution."""
import re
import time
import logging
from dataclasses import dataclass

import capabilities
import integrations
import recovery
import task_context
import planner
import tool_bridge
from app_registry import APP_ALIASES as ALIASES, MIXER_APPS
from tools_gwen import normalize

LIMIT = 8
VERB = r"(?:open|launch|focus|check|switch|play|pause|resume|set|reduce|lower|turn|change|start|list|show|activate|mute|unmute|read|recall|bring|put|give|snap|maximize|minimize|restore)"
# Dangerous system/destructive actions are always blocked everywhere.
HARD_BLOCK = r"\b(?:delete|remove|send|purchase|pay|install|uninstall|shutdown|restart|format|erase|download|upload|execute|powershell|forget|cancel)\b"
_SAFE_TEST_EXEC_RE = re.compile(
    r"\bexecute\s+(?:the\s+|my\s+)?(?:(?:maven|gradle|project|unit|spring\s+boot)\s+)?tests?\b",
    re.I,
)
# Negations and "close" are blocked as commands, but permitted inside explicit media titles (e.g. "play Never Gonna Give You Up").
SOFT_BLOCK = r"\b(?:close|don't|never|do not)\b"
BLOCK = r"\b(?:delete|remove|send|purchase|pay|install|uninstall|shutdown|restart|format|erase|download|upload|close|execute|powershell|forget|cancel|don't|never|do not)\b"


def has_hard_block(text: str) -> bool:
    """Check only hard destructive/shell blocks while allowing safe test-suite phrasing."""
    sanitized = _SAFE_TEST_EXEC_RE.sub("run tests", text or "")
    return bool(re.search(HARD_BLOCK, sanitized, re.I))
_MIXER_APP_RE = "|".join(MIXER_APPS)
_EXTRA_JOIN = rf"(?:also|plus)\s+(?={VERB}\b)"
_CLAUSE_SPLIT = re.compile(rf"\s+(?:(?:and\s+)?{_EXTRA_JOIN}|(?:and then|and|then|afterwards|followed by)\s+)", re.I)


def has_blocked_clause(part: str) -> bool:
    """Reject destructive commands or negated intents while allowing title words in play clauses."""
    if re.search(HARD_BLOCK, part, re.I):
        return True
    cleaned = re.sub(r"^(?:hey gwen[, ]+)?(?:(?:plan|agent)[: ]+)?", "", part.strip(), flags=re.I)
    if re.match(r"^(?:close|don't|never|do not)\b", cleaned, re.I):
        return True
    if re.match(r"^play\s+\S", cleaned, re.I):
        return False
    return bool(re.search(SOFT_BLOCK, cleaned, re.I))


def has_blocked_request(text: str) -> bool:
    """Check a full user request clause-by-clause for disallowed operations."""
    if re.search(HARD_BLOCK, text, re.I):
        return True
    raw = re.sub(r"^(?:hey gwen[, ]+)?(?:(?:plan|agent)[: ]+)?", "", text.strip(), flags=re.I)
    raw = re.sub(r"[,;]\s*(?:(?:and )?then |and )?", " then ", raw, flags=re.I)
    raw = re.sub(r"(?<!and)(?<!then)(?<!also)(?<!plus) (?=(?:play |(?:reduce|set|lower) (?:spotify|chrome) |start a \d))", " then ", raw, flags=re.I)
    return any(has_blocked_clause(clause) for clause in _CLAUSE_SPLIT.split(raw) if clause.strip())


def requested(text):
    cmd = normalize(text)
    if re.match(r"play .+ (?:reduce|set|lower) (?:spotify|chrome) volume to \d",cmd):
        return True
    if re.match(r"^(?:hey gwen,\s*)?(?:open|launch|play|set|pause|focus|check|start|switch)\b",text,re.I) and re.search(r"[,;]\s*(?:and )?(?:then )?"+VERB+r"\b",re.sub(r"^hey gwen,\s*","",text,flags=re.I),re.I):
        return True
    if cmd=="open my coding project":return True
    if cmd.startswith(("agent ", "plan ", "agent:", "plan:")):
        return True
    if cmd.startswith(("save routine ", "remember ", "type ", "copy ", "take a note ", "note ")):
        return False
    return bool(planner.requested(text) or (
        re.match(VERB+r"\b", cmd) and (
            re.search(r"\b(?:then|afterwards|followed by)\b", cmd)
            or re.search(rf"\b{_EXTRA_JOIN}", cmd)
            or re.search(r"(?:\band\b|[,;])\s*(?:and )?"+VERB+r"\b", text, re.I)
            or len(re.findall(r"\b"+VERB+r"\b", cmd)) >= 2 and
            re.search(r"\b(?:timer|volume|notepad|chrome|spotify)\b",cmd)
            and not cmd.startswith(("play ", "set ", "switch "))
        )))


@dataclass(frozen=True)
class Step:
    tool: str
    args: dict
    label: str


def compile_step(part, box):
    part = normalize(part)
    if part not in ("switch to dark mode","switch to light mode"):
        part = re.sub(r"^(?:switch to|bring up) ", "focus ", part)
    part = re.sub(r"^(?:start|launch) (?!a |an? timer|timer|\d)", "open ", part)
    verb, _, obj = part.partition(" ")
    if verb in ("open","focus","check"):
        part = verb+" "+ALIASES.get(obj,obj)
    if part in ("list open apps","show open apps","what apps are open"):
        part = "list apps"
    if part in planner.COMMANDS:
        return Step("desktop",{},part)
    if not box:
        raise ValueError
    if part=="open my coding project":
        folder=task_context.project_folder(box)
        return Step("project",{"folder":folder},f"Open project folder in Explorer: {folder}")
    if part in ("time","current time","what time is it","date","current date"):
        return Step("clock",{}, "date" if "date" in part else "time")
    m = re.fullmatch(r"(?:(?:start|set) )?(?:a )?(?:timer (?:for )?)?(\d{1,5})[- ](seconds?|minutes?|hours?)(?: timer)?", part)
    if m and "timer" in part:
        seconds = int(m[1])*{"s":1,"m":60,"h":3600}[m[2][0]]
        if 1 <= seconds <= 86400:
            return Step("timer",{"seconds":seconds},f"Set timer for {seconds} seconds" if seconds % 60 else f"Set timer for {seconds//60} min")
        raise ValueError("Invalid timer duration.")
    m = re.fullmatch(rf"(?:(?:reduce|lower|set|turn|change) )?(?:the )?({_MIXER_APP_RE})(?:'s)? (?:volume )?(?:down )?to (\d{{1,3}})(?:%| percent)?", part)
    if m and int(m[2]) > 100:
        raise ValueError("Invalid mixer volume.")
    if m and int(m[2]) <= 100:
        return Step("mixer",dict(app=m[1],action="set",percent=int(m[2])),f"Set {m[1]} volume to {m[2]}%")
    if part in ("list tabs","list chrome tabs","show tabs","show chrome tabs"):
        return Step("chrome_tabs",{},part)
    m = re.fullmatch(r"focus (?:the )?(.{1,64}) tab",part)
    if m:
        return Step("tab",{"name":m[1]},part)
    m=re.fullmatch(r"(?:set |raise |increase |change |reduce |lower )?(?:the )?(?:system )?volume to (\d{1,3})(?:%| percent)?",part)
    if m and int(m[1]) > 100:
        raise ValueError("Invalid system volume.")
    if m and int(m[1])<=100:
        return Step("volume",{"action":"set","percent":int(m[1])},f"Set system volume to {m[1]}%")
    from jarvis_tools import router
    media=router.route(part,{"media_control":True})
    if media and media[0][0]=="media_control" and "youtube" not in part and "video" not in part:
        return Step("media",media[0][1],part)
    task = integrations.route(part,box)
    if task:
        name,args = task
        if name=="spotify_play" and args.get("kind")!="liked" and args.get("query"):
            return Step(name,args,"Play on Spotify: "+args["query"]+" ("+args["kind"]+")")
        if name=="chrome_video" and args["action"] in ("pause","play"):
            return Step(name,args,part if args.get("youtube") else part+" in the active tab")
        if name=="spotify_playlist" and args.get("action")=="list":
            return Step(name,args,"List Spotify playlists")
        if name in ("recall","list_memories"):
            return Step(name,args,part)
    task = tool_bridge.route(part)
    if task:
        name,args = task
        if name in tool_bridge.READ or name in ("theme","volume","window_action"):
            if name=="window_action" and args["action"] not in ("maximize","minimize","restore"):
                raise ValueError
            if name=="volume" and args.get("action") not in ("get","set"):
                raise ValueError
            if not 0 <= args.get("percent",0) <= 100:
                raise ValueError
            return Step(name,args,part)
    raise ValueError


def compile_plan(parts,box):
    if not isinstance(parts,list) or not 1 <= len(parts) <= LIMIT:
        raise ValueError
    steps=[]
    implied=task_context.Targets()
    for part in parts:
        if not isinstance(part, str) or not 1 <= len(part) <= 160 or has_blocked_clause(part):
            raise ValueError
        if steps and steps[-1].label.startswith("open ") and normalize(part) in planner.TARGETS:
            part="open "+part
        if part.startswith("activate ") and box:
            routine=integrations.routines().get(part[9:])
            if not routine:
                raise ValueError
            for command in integrations.checked_steps(routine):
                if command.startswith("timer "):
                    command+=" minutes"
                steps.append(compile_step(command,box))
        else:
            resolved=implied.resolve(part)
            step=compile_step(resolved,box)
            steps.append(step)
            # A later clause is reachable only if its prerequisite verifies.
            if step.tool=="spotify_play":
                implied.record("spotify",True)
            elif step.tool=="chrome_video":
                implied.record("youtube" if step.args.get("youtube") else "chrome",True)
            else:
                implied.observed(step.tool,step.args,step.label)
    if len(steps)>LIMIT:
        raise ValueError
    return steps


def clauses(text):
    raw=re.sub(r"^(?:hey gwen[, ]+)?(?:(?:plan|agent)[: ]+)?","",text.strip(),flags=re.I)
    raw=re.sub(r"[,;]\s*(?:(?:and )?(?:then|plus|also) |and )?"," then ",raw,flags=re.I)
    cmd=normalize(raw)
    # Recognizers often omit commas between commands.
    cmd=re.sub(r"(?<!and)(?<!then)(?<!also)(?<!plus) (?=(?:play |(?:reduce|set|lower) (?:spotify|chrome) |start a \d))"," then ",cmd)
    return _CLAUSE_SPLIT.split(cmd)


def propose(text,box,cancel,*,memory=None):
    if re.search(r"(?<!\d)(?:10[1-9]|1[1-9]\d|[2-9]\d\d|\d{4,})\s*(?:%|percent)",text,re.I):
        raise ValueError
    if len(text) > 450 or has_blocked_request(text):
        raise ValueError
    parts=clauses(text)
    cmd=normalize(text)
    try:
        return compile_plan(parts,box)
    except task_context.Clarify:
        raise
    except ValueError:
        if len(parts)>LIMIT or re.search(r"\b(?:recall|memories|remember|clipboard|password|secret|routine|project)\b",cmd):
            raise
        # The coordinator already handles unknown clauses with the active cloud
        # reasoner. Avoid launching a second planner before that fallback.
        import general_reasoner
        if general_reasoner.is_available():
            raise
    if cancel.is_set():
        raise InterruptedError
    ask_kw = {"cross_app": True}
    if memory is not None:
        import os
        from memory import LLMTaskKind
        ctx_str = memory.engineer_context(
            text,
            task_kind=LLMTaskKind.COMPOUND_PLANNING,
            provider=os.getenv("GWEN_PROVIDER", "local"),
        ).render_planner_context()
        if ctx_str:
            ask_kw["context"] = ctx_str
    indexed = "\n".join(f"{i}. {part}" for i, part in enumerate(parts, 1))
    if len(indexed) > 450:
        raise ValueError
    result=planner.worker.ask(indexed,cancel,60,**ask_kw)
    if result.get("error"):
        raise RuntimeError
    return validate_proposal(result["steps"],text,box,len(parts))


def validate_proposal(proposed,text,box,minimum=1):
    parts = clauses(text)
    if (len(text) > 450 or has_blocked_request(text) or len(parts) < minimum
            or any(c.startswith("activate ") for c in parts)):
        raise ValueError
    return capabilities.bind(proposed, parts, lambda items: compile_plan(items, box))


def perform(step,box,cancel,approve,notify):
    name,args=step.tool,step.args
    if name=="project":
        return task_context.open_project(args["folder"],cancel)
    if name=="store_spotify":
        return recovery.alternative_launch(cancel)
    if name=="clock":
        from tools_gwen import local
        return True,local(step.label)
    if name=="desktop":
        task=planner.COMMANDS[step.label]
        report=planner.desktop.execute(task,cancel)
        ok=planner.desktop.verified(task,report)
        if not ok and task[0] in ("open","check","list") and not cancel.wait(.45):
            # Observe again without repeating the launch.
            check=("check",task[1]) if task[0]=="open" else task
            observed=planner.desktop.execute(check,cancel)
            if planner.desktop.verified(check,observed):
                return True,observed
        if not ok and task[0]=="focus" and not cancel.is_set():
            check=("check",task[1])
            observed=planner.desktop.execute(check,cancel)
            if observed.startswith("I don't see an open ") and not cancel.is_set():
                if not approve([f"{task[1]} is not open. Launch it and retry focus?"]) or cancel.is_set():
                    return False,"Cancelled recovery."
                launch=("open",task[1])
                observed=planner.desktop.execute(launch,cancel)
                if not planner.desktop.verified(launch,observed):
                    return False,observed
                if observed.startswith("Switched to "):
                    return True,observed
            if planner.desktop.verified(check,observed):
                if cancel.is_set():return False,"Stopped."
                report=planner.desktop.execute(task,cancel)
                return planner.desktop.verified(task,report),report
        return ok,report
    if name=="timer":
        from jarvis.tools import builtin
        box.context["notify"]=notify
        report=box.run("set_timer",args)
        match=re.match(r"Timer (\d+) set",report)
        entry=builtin._timers.get(int(match[1])) if match else None
        return bool(entry and entry[0].is_alive()),report if entry else "Timer could not be verified."
    if name=="mixer":
        from jarvis_tools import appvolume
        for delay in (0,.4,1):
            if cancel.wait(delay):
                return False,"Stopped."
            ready,report=appvolume.control(args["app"],"get")
            if ready:
                return appvolume.control(**args)
        return False,"No mixer session. "+report
    if name=="media":
        from jarvis_tools import media
        return media.control(**args)
    if name=="spotify_playlist":
        from jarvis import spotify
        client=spotify.client(box.cfg)
        if not client.connected():
            return False,"Connect Spotify in GWEN first."
        return True,str(client.list_playlists())[:800]
    if name=="spotify_play":
        from jarvis import spotify
        client=spotify.client(box.cfg)
        if not client.connected():
            return False,"Connect Spotify in GWEN first."
        report=integrations.playback(client,args,cancel=cancel)
        return report.startswith("Playing "),report
    if name in ("chrome_tabs","tab","chrome_video","ensure_youtube"):
        from jarvis import chrome_bridge
        from jarvis.tools.chrome import find_tab
        bridge=chrome_bridge.get(box.cfg)
        for delay in (0,.5,1,2):
            if cancel.wait(delay):
                return False,"Stopped."
            if bridge.connected:
                break
        if not bridge.connected:
            return False,"Chrome extension isn't connected."
        if name=="chrome_tabs":
            return True,str(box.run(name,args))[:600]
        if name=="ensure_youtube":
            from reasoning_agent import ensure_youtube
            return ensure_youtube(bridge, cancel)
        if name=="tab":
            tabs=bridge.call("tabs")
            if args["name"] in ("youtube","you tube"):
                tab=integrations.youtube_tab(tabs)
                if not tab:
                    return False,"YouTube isn't open in Chrome. No video was changed."
            else:
                tab=find_tab(tabs,args["name"])
            if tab and not cancel.is_set():
                import browser_control
                if browser_control.activate(bridge, tab, cancel):
                    return True,"Activated "+args["name"]+" tab."
            return False,"Could not verify the requested tab."
        import browser_control
        return browser_control.control_video(bridge, args["action"], cancel,
                                             youtube=bool(args.get("youtube")))
    if name in ("recall","list_memories"):
        if not approve(["Display saved memories locally"]):
            return False,"Cancelled."
        report=integrations.run((name,args),box,approve,notify,cancel,lambda _:None)
        return not report.startswith(("No matching","Memory unavailable","I couldn't")),report
    if name in tool_bridge.READ:
        return True,str(box.run(name,args))[:600]
    report=tool_bridge.run(name,args,approve,notify,step.label)
    if name=="theme":
        return report=="Windows is in "+args["mode"]+" mode.",report
    if name=="volume":
        if tool_bridge.verified(name, args, report):
            return True, report
        return False, "Could not verify system volume. " + report
    return name=="window_action" and report=="Window updated.",report


def model_steps(calls,text,box):
    """Validate a whole Jarvis tool turn before dispatching even its first call."""
    import jsonschema
    if has_blocked_request(text) or not 1 <= len(calls) <= LIMIT:
        raise ValueError
    steps=[]
    for call in calls:
        name,args=call.name,call.arguments
        if name=="plan_actions" and len(calls)==1:
            jsonschema.validate(args, capabilities.PLAN_SCHEMA)
            return validate_proposal(args["steps"],text,box)
        if name in ("current_time","current_date") and not args:
            steps.append(Step("clock",{},name.split("_")[1]))
            continue
        if name not in tool_bridge.READ|{"set_timer","theme","volume","window_action"}:
            raise ValueError
        tool=box.get(name)
        if not tool.allowed_for(text):
            raise ValueError
        jsonschema.validate(args,{**tool.parameters,"additionalProperties":False})
        if name=="set_timer":
            if "message" in args or not 1<=args["seconds"]<=86400:
                raise ValueError
            name="timer"
        if name=="volume" and (args["action"] not in ("get","set") or not 0<=args.get("percent",0)<=100):
            raise ValueError
        if name=="window_action" and args["action"] not in ("maximize","minimize","restore"):
            raise ValueError
        steps.append(Step(name,args,name.replace("_"," ")+": "+str(args)))
    if any(s.tool not in capabilities.READ for s in steps):
        expected = compile_plan([capabilities.grounded_clause(c) for c in clauses(text)], box)
        if (len(expected) != len(steps)
                or any((s.tool, s.args) != (e.tool, e.args) for s, e in zip(steps, expected))):
            raise ValueError("Model changed the requested effects")
        return expected
    return steps


def run(text,cancel,progress,approve,notify,*,calls=None,targets=None):
    """Compatibility entry point for chat tool batches and existing callers."""
    from reasoning_agent import execute
    return execute(text, cancel, progress, approve, notify, calls=calls, targets=targets).reply
