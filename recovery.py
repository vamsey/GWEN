"""Build revised plans from unexecuted actions and local observations only."""
import os
import time
import planner


def resource(step):
    if step.tool=="store_spotify":return "spotify"
    if step.tool=="desktop":
        return planner.COMMANDS[step.label][1] or "desktop"
    if step.tool in ("window_action","mixer"):
        return step.args.get("app") or step.args.get("name","").lower()
    if step.tool.startswith("spotify"):
        return "spotify"
    if step.tool in ("tab","chrome_tabs","chrome_video"):
        return "chrome"
    if step.tool=="media":
        return step.args.get("app") or "media"
    if step.tool in ("list_timers","timer"):
        return "timer"
    return step.tool


def independent(failed,step):
    key=resource(failed)
    if key==resource(step) or "media" in (key,resource(step)):
        return False
    # Never detach a dependent action from its target after an earlier failure.
    return (step.tool in ("clock","timer","system_stats","system_status","list_timers")
            or step.tool=="desktop" and step.label.startswith(("open ","check ")))


def alternative_launch(cancel):
    """Windows Store identity only, never execute a model-supplied path."""
    check=("check","spotify")
    result=planner.desktop.execute(check,cancel)
    if planner.desktop.verified(check,result):
        return True,result
    if not result.startswith("I don't see an open ") or cancel.is_set():
        return False,"Could not confirm Spotify is closed."
    os.startfile(r"shell:AppsFolder\SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify")
    for _ in range(3):
        if cancel.wait(.7):break
        result=planner.desktop.execute(check,cancel)
        if planner.desktop.verified(check,result):
            return True,result
    return False,"Windows Store launch could not be verified."


def revise(failed,report,pending,completed,cancel,deadline,approve,*,memory=None):
    from agent_tasks import Step
    if cancel.is_set() or report.startswith(("Cancelled","Stopped","YouTube isn't open")):
        return None
    replacement=[]
    reason="Could not verify "+failed.label+"."
    if failed.tool=="desktop" and failed.label=="open spotify":
        if any(s.label=="open spotify" for s in completed):
            return None
        replacement=[Step("store_spotify",{},"Check Spotify again and try its Windows Store shortcut if closed")]
    elif report=="Chrome extension isn't connected." and failed.tool in ("chrome_tabs","tab","chrome_video"):
        if not any(s.label=="open chrome" for s in completed):
            observed=planner.desktop.execute(("check","chrome"),cancel)
            if observed.startswith("I don't see an open "):
                replacement=[Step("desktop",{},"open chrome"),failed]
                reason="Chrome appears closed. Open it and reconnect the extension?"
    elif failed.tool=="mixer" and report.startswith("No mixer session"):
        # Windows creates an app mixer session only after playback begins.
        if failed.args["app"]=="spotify" and pending and pending[0].tool=="spotify_play":
            replacement=[pending[0],failed]
            pending=pending[1:]
            reason="Spotify has no mixer session. Audio may start at the previous volume."
    elif failed.tool=="desktop" and failed.label.startswith("check "):
        app=resource(failed)
        if report.startswith("I don't see an open ") and pending and pending[0].label=="open "+app:
            replacement=[pending[0],failed]
            pending=pending[1:]
    if replacement:
        plan=replacement+pending
    else:
        # Ask the selected reasoning model which unrelated steps can still run.
        # Opaque indices prevent it from changing arguments or introducing tools.
        choices={str(i):s for i,s in enumerate(pending,1) if independent(failed,s)}
        repair=None
        if failed.tool=="window_action" and report=="I couldn't find a matching window.":
            launch="open "+resource(failed)
            if launch in planner.COMMANDS and all(s.label!=launch for s in completed):
                repair=Step("desktop",{},launch)
        if not choices and not repair:return None
        describe=lambda s:s.label if s.tool=="desktop" else s.tool
        summary=" ".join(k+"="+describe(s) for k,s in choices.items())
        if repair:
            summary="0="+repair.label+" then retry window action and resume all pending steps. Choose 0 alone to repair. "+summary
        prompt=f"Failed: {describe(failed)}. Completed count: {len(completed)}. Pending: {summary}"
        remaining=deadline-time.monotonic()
        if remaining<1:return None
        ctx_str = ""
        if memory is not None:
            from memory import LLMTaskKind
            provider = os.getenv("GWEN_PROVIDER", "local")
            ctx_str = memory.engineer_context(
                prompt,
                task_kind=LLMTaskKind.RECOVERY_PLANNING,
                provider=provider,
            ).render_planner_context()
        ask_kw = {"recovery": True}
        if ctx_str:
            ask_kw["context"] = ctx_str
        answer=planner.worker.ask(prompt,cancel,min(remaining,25),**ask_kw)
        ids=answer.get("steps")
        if repair and ids==["0"]:
            plan=[repair,failed]+pending
            if cancel.is_set() or time.monotonic()>=deadline:return None
            if not approve([reason+" Open the missing app first?"]+[s.label for s in plan]):return None
            return plan if not cancel.is_set() and time.monotonic()<deadline else None
        if not isinstance(ids,list) or not ids or any(type(k)!=str or k not in choices for k in ids):
            return None
        if ids!=sorted(set(ids),key=int):return None
        plan=[choices[k] for k in ids]
        skipped=[failed.label]+[s.label for i,s in enumerate(pending,1) if str(i) not in ids]
        reason+=" Skip "+", ".join(skipped)+" and continue only with the following?"
    if cancel.is_set() or time.monotonic()>=deadline:return None
    if not approve([reason]+[s.label for s in plan]):return None
    return plan if not cancel.is_set() and time.monotonic()<deadline else None
