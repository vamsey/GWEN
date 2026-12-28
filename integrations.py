"""Local-only Jarvis integrations. No account tokens or saved facts in model prompts."""
import json
import os
from approval import RequiredReview
import re
import time
import logging
from pathlib import Path

import win32crypt
import planner
from tools_gwen import ROOT, normalize
from setup_jarvis import SOURCE

DATA = ROOT / ".runtime"
EXTENSION = SOURCE / "extension/chrome"
DEFAULTS = {"coding mode":["open intellij","open chrome","open spotify"],
            "study mode":["open file explorer","open chrome","timer 50"]}
EXTRA = {"remember","forget","list_memories","chrome_tabs","chrome_tab","chrome_page",
         "chrome_video","chrome_read","spotify_play","spotify_control","spotify_playlist"}


class Vault(type(Path())):
    """Path adapter for Jarvis's JSON stores, encrypted for the current Windows user."""
    def write_text(self, data, encoding="utf-8"):
        encrypted=win32crypt.CryptProtectData(data.encode(encoding),"GWEN",None,None,None,1)
        temp=Path(str(self)+".part")
        temp.write_bytes(encrypted)
        temp.replace(self)
        return len(data)

    def read_text(self, encoding="utf-8"):
        return win32crypt.CryptUnprotectData(self.read_bytes(),None,None,None,1)[1].decode(encoding)


def configure(cfg):
    from jarvis import spotify, memory
    cfg["memory"]={"enabled":True,"facts_file":str(DATA/"facts.dpapi"),"restore_turns":0}
    cfg["spotify"]={"enabled":True}
    cfg["chrome"]={"enabled":True}
    if (DATA/"chrome.enabled").exists():
        from jarvis import chrome_bridge
        chrome_bridge.get(cfg)
    class PrivateMemory(memory.Memory):
        def _load_facts(self):
            self.facts_path=Vault(self.facts_path)
            if not self.facts_path.exists():
                return []
            return json.loads(self.facts_path.read_text())

    spotify.token_path=lambda cfg=None: Vault(DATA/"spotify.dpapi")
    spotify.client_id=lambda: ((DATA/"spotify.id").read_text().strip()
                               if (DATA/"spotify.id").exists() else os.getenv("SPOTIFY_CLIENT_ID",""))
    spotify.redirect_uri=lambda: spotify.DEFAULT_REDIRECT
    try:
        return PrivateMemory(cfg)
    except Exception:
        logging.warning("Saved memory unavailable")
        return None


def routines():
    from jarvis.routines import routines_from
    path=DATA/"routines.dpapi"
    custom=json.loads(Vault(path).read_text()) if path.exists() else {}
    return routines_from({"routines":{**DEFAULTS,**custom}})


def checked_steps(steps):
    if not 1<=len(steps)<=6:
        raise ValueError
    for step in steps:
        if step not in planner.COMMANDS and not re.fullmatch(r"timer [1-9]\d{0,2}",step):
            raise ValueError
    return steps


def routine(cmd,box,approve,notify,cancel,progress):
    plans=routines()
    if cmd in ("list routines","show routines"):
        return "\n".join(k+" — "+", ".join(v) for k,v in plans.items())
    m=re.fullmatch(r"save routine ([\w -]{1,40}) as (.+)",cmd)
    if m:
        name=m[1].strip()
        try:
            steps=checked_steps(re.split(r"\s+then\s+",m[2]))
        except ValueError:
            return "Use up to six steps such as open chrome then check notepad then timer 25."
        if not approve([f"Save routine {name}: "+", ".join(steps)]):
            return "Cancelled."
        plans[name]=steps
        Vault(DATA/"routines.dpapi").write_text(json.dumps(plans))
        return f"Saved {name}."
    name=re.sub(r"^(?:activate|run|start) (?:routine )?","",cmd)
    if name not in plans:
        return "Unknown routine. Try list routines."
    steps=checked_steps(plans[name])
    if not approve(steps):
        return "Cancelled."
    reports=[]
    for i,step in enumerate(steps,1):
        if cancel.is_set():
            reports.append("Stopped.")
            break
        progress(f"{i}/{len(steps)}  {step}")
        if step.startswith("timer "):
            box.context["notify"]=notify
            reports.append(box.run("set_timer",{"seconds":int(step.split()[1])*60}))
        else:
            task=planner.COMMANDS[step]
            result=planner.desktop.execute(task,cancel)
            reports.append(result)
            if not planner.desktop.verified(task,result):
                if i<len(steps):reports.append("Stopped before the next step.")
                break
    return " ".join(reports)


def route(text,box):
    from jarvis import router
    from jarvis.tools.spotify_tools import route_spotify
    cmd=normalize(text)
    raw=re.sub(r"^(?:hey gwen[, ]+)?(?:please )?","",text.strip(),flags=re.I)
    if cmd.startswith(("save routine ","activate ","run routine ","start routine ")) or cmd in (
            "list routines","show routines","coding mode","study mode","start coding mode","start study mode"):
        return "routine",{"cmd":cmd}
    m=re.fullmatch(r"remember(?: that)?[: ]+(.+)",raw,re.I)
    if m:return "remember",{"fact":m[1].strip()}
    m=re.fullmatch(r"forget(?: about)?[: ]+(.+)",raw,re.I)
    if m:return "forget",{"query":m[1].strip()}
    if cmd in ("list memories","show memories","what do you remember","what do you remember about me"):
        return "list_memories",{}
    m=re.fullmatch(r"(?:recall|what do you remember about|what is my|what's my) (.+)",cmd)
    if m and box.context.get("memory"):
        words=set(re.findall(r"\w+",m[1]))-{"my","the","is","a"}
        if words and any(words<=set(re.findall(r"\w+",x["fact"].lower())) for x in box.context["memory"].facts):
            return "recall",{"words":sorted(words)}
        if cmd.startswith(("recall ","what do you remember about ")):return "recall",{"words":sorted(words)}
    if cmd=="connect spotify":return "login",{}
    if cmd=="disconnect spotify":return "logout",{}
    if cmd in ("show tabs","list chrome tabs","show chrome tabs","show my tabs"):
        return "chrome_tabs",{}
    if cmd=="chrome status":return "chrome_status",{}
    m=re.fullmatch(r"(pause|play|resume|mute|unmute) (?:the )?(?:chrome |youtube )?video",cmd)
    if m and ("chrome" in cmd or "youtube" in cmd):
        return "chrome_video",{"youtube":"youtube" in cmd,"action":"play" if m[1]=="resume" else m[1]}
    if cmd in ("read this page","read chrome page","read selected text"):
        return "chrome_read",{"what":"selection" if "selected" in cmd else "page"}
    if re.search(r"\btabs?\b|^(?:scroll|reload|refresh) ",cmd):
        found=router.route(cmd,{k:True for k in EXTRA if k.startswith("chrome_")})
        if found and found[0][0].startswith("chrome_"):return found[0]
    if cmd in ("list my playlists","show my playlists","list spotify playlists"):
        return "spotify_playlist",{"action":"list"}
    if cmd in ("play next","play previous","play next track","play previous track"):
        return None
    found=route_spotify(cmd,lambda k:k in EXTRA)
    if found:
        if len(found)>1:return "shuffle_play",found[0][1]
        return found[0]
    if cmd.startswith("play ") and not re.search(r"\b(youtube|video|movie|vlc|chrome)\b",cmd):
        if re.fullmatch(r"play (?:some |my |the )?(?:music|spotify|it|song|track|audio|playback)(?: on spotify)?",cmd):
            return None
        return "spotify_play",{"query":cmd[5:].removesuffix(" on spotify"),"kind":"auto"}
    return None


def youtube_tab(tabs):
    from urllib.parse import urlsplit
    candidates=[]
    for tab in tabs:
        url=urlsplit(tab.get("url") or "")
        if url.scheme in ("https","http") and url.hostname in ("youtube.com","www.youtube.com","m.youtube.com","music.youtube.com"):
            candidates.append(tab)
    return max(candidates,key=lambda t:(bool(t.get("audible")),bool(t.get("active"))),default=None)


def youtube_video(bridge,action,cancel):
    from browser_control import control_video
    return control_video(bridge, action, cancel, youtube=True)


def _pick_spotify_device(devices):
    """Choose the best Spotify Connect device: active first, then idle local Computer, else any usable."""
    usable = [d for d in (devices or []) if isinstance(d, dict) and d.get("id") and not d.get("is_restricted")]
    if not usable:
        return None
    for d in usable:
        if d.get("is_active"):
            return d
    for d in usable:
        if str(d.get("type", "")).casefold() == "computer":
            return d
    return usable[0]


def _wake_spotify_device(client, cancel=None):
    """Return (device_id, was_active) for Spotify, waking/launching local desktop Spotify if idle/absent."""
    if not hasattr(client, "devices"):
        return None, False
    try:
        dev = _pick_spotify_device(client.devices())
    except Exception:
        return None, False
    if dev is not None:
        return dev["id"], bool(dev.get("is_active"))

    # No Connect device registered yet — wake or launch local Windows / Store Spotify
    try:
        import windows_agent
        windows_agent.execute(("open", "spotify"), cancel)
    except Exception:
        pass
    try:
        import recovery
        recovery.alternative_launch("spotify")
    except Exception:
        pass

    for delay in (0.8, 1.0, 1.2, 1.5, 1.5, 2.0):
        if cancel is None:
            time.sleep(delay)
        elif cancel.wait(delay):
            return None, False
        try:
            dev = _pick_spotify_device(client.devices())
        except Exception:
            dev = None
        if dev is not None:
            return dev["id"], bool(dev.get("is_active"))
    return None, False


def _norm_track_title(name):
    cleaned = re.sub(r"\s*(?:\([^)]*\)|\[[^\]]*\]|\s+-\s+.*$)", "", str(name or "")).strip()
    return " ".join(re.findall(r"[a-z0-9]+", cleaned.casefold()))


def _matches_playback(state, expected, item, kind):
    """Verify Spotify playback state, including regional/relinked track URIs."""
    if not state or not state.get("is_playing"):
        return False
    if kind == "liked":
        return True
    actual = state.get("item" if kind == "track" else "context") or {}
    if expected and actual.get("uri") == expected:
        return True
    linked = actual.get("linked_from") or {}
    if expected and linked.get("uri") == expected:
        return True
    if kind == "track" and item:
        want_title = _norm_track_title(item.get("name"))
        got_title = _norm_track_title(actual.get("name"))
        if want_title and want_title == got_title:
            want_artists = {str(a.get("name", "")).casefold() for a in (item.get("artists") or []) if a.get("name")}
            got_artists = {str(a.get("name", "")).casefold() for a in (actual.get("artists") or []) if a.get("name")}
            if not want_artists or not got_artists or (want_artists & got_artists):
                return True
    return False


def _start_playback_on_device(client, body, dev_id, was_active, cancel=None):
    """Send PUT /me/player/play targeting an idle desktop device reliably when needed."""
    if dev_id and not was_active and hasattr(client, "call"):
        try:
            client.call("PUT", "/me/player/play", {"device_id": dev_id}, body)
            return
        except Exception:
            # Some idle desktop sessions need an explicit transfer wake before /play succeeds
            try:
                client.call("PUT", "/me/player", None, {"device_ids": [dev_id], "play": True})
                if cancel is None:
                    time.sleep(0.4)
                elif cancel.wait(0.4):
                    return
                client.call("PUT", "/me/player/play", {"device_id": dev_id}, body)
                return
            except Exception:
                pass
    client._player("PUT", "/me/player/play", body=body)


def playback(client,args,cancel=None):
    query=args.get("query","")
    kind=args.get("kind","auto")
    item=None
    if kind=="liked":
        dev_id, was_active = _wake_spotify_device(client, cancel)
        if dev_id and not was_active and hasattr(client, "call"):
            try:
                client.call("PUT", "/me/player", None, {"device_ids": [dev_id], "play": False})
            except Exception:
                pass
        client.play_liked()
        expected=None
    else:
        if kind=="auto":kind=client._guess_kind(query)
        item=client.find(query,kind)
        if not item:return "No matching Spotify item."
        if kind=="playlist":
            # Jarvis can return a short title contained inside the request.
            # Require the requested phrase in the title, in that direction.
            def phrase(value):
                return " ".join(re.findall(r"\w+",value.casefold()))
            wanted=phrase(query)
            title=item.get("name") or ""
            if not (query.strip() and query.strip().casefold()==title.strip().casefold()):
                if not wanted or f" {wanted} " not in f" {phrase(title)} ":
                    return "No matching Spotify item."
        expected=item["uri"]
        body={"uris":[expected]} if kind=="track" else {"context_uri":expected}
        if cancel is not None and cancel.is_set():return "Stopped."
        dev_id, was_active = _wake_spotify_device(client, cancel)
        if cancel is not None and cancel.is_set():return "Stopped."
        _start_playback_on_device(client, body, dev_id, was_active, cancel)
    for delay in (.5,1.0,1.5,2.0):
        if cancel is None:time.sleep(delay)
        elif cancel.wait(delay):return "Stopped."
        state=client.state() or {}
        if _matches_playback(state, expected, item, kind):
            if kind=="liked":
                return "Playback is active. I couldn't verify the Liked Songs queue."
            return "Playing "+item.get("name",query)+" on Spotify."
    return "Playback requested. I couldn't verify the requested item."


def run(task,box,approve,notify,cancel,progress):
    from jarvis import spotify, chrome_bridge
    name,args=task
    try:
        if name=="routine":return routine(args["cmd"],box,approve,notify,cancel,progress)
        if name in ("remember","forget","list_memories","recall"):
            mem=box.context.get("memory")
            if mem is None:return "Memory unavailable for this Windows account."
            if name=="recall":
                hits=[f["fact"] for f in mem.facts if args["words"] and
                      set(args["words"])<=set(re.findall(r"\w+",f["fact"].lower()))]
                return "\n".join(hits) or "No matching memory."
            if name=="forget":
                q=args["query"].strip().lower()
                hits=[f["fact"] for f in mem.facts if q and q in f["fact"].lower()]
                if not hits:return "No matching memory."
                if not approve(RequiredReview("forget", ["Forget "+fact for fact in hits])):return "Cancelled."
            if name=="remember":
                fact_text = args["fact"].strip(". ")
                if not fact_text:return "What should I remember?"
                from memory.privacy import contains_secret
                if contains_secret(args["fact"]):
                    return "I can't save passwords, API keys, or authentication tokens as memory."
            return box.run(name,args)
        if name.startswith("chrome_"):
            bridge=chrome_bridge.get(box.cfg)
            if not bridge.listening:return "Chrome bridge couldn't start. Check local port 47815."
            if not bridge.connected:return "Chrome isn't linked. Choose Chrome setup from the GWEN menu."
            if name=="chrome_video":
                if args.get("youtube"):
                    return youtube_video(bridge,args["action"],cancel)[1]
                from browser_control import control_video
                return control_video(bridge,args["action"],cancel)[1]
            if name=="chrome_read" and args.get("what")=="selection":
                data=bridge.call("run",{"fn":"read","args":{"maxChars":8000}})
                return (data.get("selection") or "No text selected.")[:1200]
            if name=="chrome_status":return "Chrome extension connected."
            if name=="chrome_tab" and args.get("action")=="close" and not approve(
                    ["Close Chrome tab "+args.get("name","current")]):return "Cancelled."
            return str(box.run(name,args))[:1200]
        if name=="logout":
            if not approve(RequiredReview("disconnect", ["Remove GWEN's saved Spotify login on this PC"])):return "Cancelled."
            spotify.token_path().unlink(missing_ok=True)
            spotify.client(box.cfg)._tok=None
            return "Removed local Spotify login."
        if name=="spotify_play" and args.get("kind")=="auto" and not spotify.client(box.cfg).connected():
            from tools_gwen import local
            return local("play "+args["query"])
        if not spotify.client_id():return "Choose Connect Spotify from the GWEN menu first."
        client=spotify.client(box.cfg)
        if name=="login" or args.get("action")=="connect":
            progress("Waiting for Spotify sign-in...")
            spotify.login(box.cfg)
            client._tok=None
            return "Spotify connected." if client.connected() else "Spotify sign-in was not verified."
        if not client.connected():return "Choose Connect Spotify from the GWEN menu first."
        if name=="spotify_play":return playback(client,args,cancel=cancel)
        if name=="shuffle_play":
            result=playback(client,args,cancel=cancel)
            if result.startswith(("Playing ","Playback is active")):
                result+=" "+str(client.shuffle("on"))
            return result
        if args.get("action") in ("create","add","remove","like","unlike","transfer"):
            if not approve([name+" "+json.dumps(args,ensure_ascii=False)]):return "Cancelled."
        return str(box.run(name,args))[:1200]
    except Exception as e:
        logging.warning("Integration %s failed (%s)",name,type(e).__name__)
        if isinstance(e,spotify.NoDevice):return "Open Spotify on a playback device and try again."
        if isinstance(e,spotify.PremiumRequired):return "Spotify requires Premium for that control."
        if isinstance(e,spotify.NotConnected):return "Please reconnect Spotify."
        return "I couldn't complete that request. Check the connection or try again."
