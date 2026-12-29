"""Synthetic cloud acceptance only. No personal context, desktop actions, or cross-provider fallback."""
import argparse
import json
from pathlib import Path
from threading import Event
import time
from unittest.mock import patch

def restrict_network(host):
    """Live harness only. Restrict requests and socket resolution before importing GWEN."""
    import os
    import sys
    import socket
    from urllib.parse import urlsplit
    os.environ["DOTNET_CLI_TELEMETRY_OPTOUT"]="1"
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"]="1"
    # Respect the managed HTTPS proxy. Permit its socket only while sending
    # an approved provider request, and never override system proxy settings.
    import requests
    from contextvars import ContextVar
    sending=ContextVar("approved_transport",default=False)
    proxy=urlsplit(requests.utils.get_environ_proxies("https://"+host).get("https",""))
    endpoint=(proxy.hostname,proxy.port or (443 if proxy.scheme=="https" else 80)) if proxy.hostname else (host,443)
    original = socket.getaddrinfo
    allowed = set()
    def guard(event,args):
        if event == "socket.getaddrinfo" and (not sending.get() or args[0]!=endpoint[0]):
            raise PermissionError("Unapproved hostname")
        if event == "socket.connect" and (not sending.get() or (args[1][0],args[1][1]) not in allowed):
            raise PermissionError("Unapproved network destination")
        if event in {"subprocess.Popen","os.system","socket.sendto","socket.gethostbyname"}:
            raise PermissionError("No auxiliary processes or datagrams in benchmark")
    sys.addaudithook(guard)
    def resolve(name,port,*a,**kw):
        if not sending.get() or (name,int(port))!=endpoint:
            raise PermissionError("Only the selected provider is permitted")
        results=original(name,port,*a,**kw)
        allowed.update((row[4][0],int(port)) for row in results)
        return results
    socket.getaddrinfo=resolve
    original_send=requests.Session.send
    def send(self,request,**kw):
        url=urlsplit(request.url)
        if request.method!="POST" or url.scheme!="https" or url.hostname!=host or not url.path.endswith("/chat/completions"):
            raise PermissionError("Only approved chat completions allowed")
        token=sending.set(True)
        try:
            return original_send(self,request,**kw)
        finally:
            sending.reset(token)
    requests.Session.send=send


if __name__=="__main__":
    import sys
    if len(sys.argv)<3 or sys.argv[1]!="--live" or sys.argv[2] not in {"groq","openrouter"}:
        raise SystemExit("Usage: benchmark_cloud_acceptance.py --live groq|openrouter INDEX ...")
    restrict_network({"groq":"api.groq.com","openrouter":"openrouter.ai"}[sys.argv[2]])

import ai_settings
from benchmark_411 import SimOS
import general_reasoner as gr
import run_scope

CASES = [
    ("spoftiy is blastin, make just that one 23 percent", [("app_volume",dict(action="set",app="spotify",percent=23))]),
    ("need a breather, ping me in a minute n a half", [("timer_start",dict(seconds=90))]),
    ("plz get paint up n then notpad too", [("desktop_app",dict(action="open",app="paint")),("desktop_app",dict(action="open",app="notepad"))]),
    ("dont launch anything, just explain what a web browser does", []),
    ("lower chrome to 42 wait nah make that 27", [("app_volume",dict(action="set",app="chrome",percent=27))]),
    ("sptfy sound off karo but keep the song running", [("app_volume",dict(action="mute",app="spotify"))]),
    ("my windows theme should be light, also start a 4 min countdown", [("theme_set",dict(mode="light")),("timer_start",dict(seconds=240))]),
    ("which one should i open, paint or calculator?", []),
    ("make the notepad window tiny in the taskbar please", [("window_action",dict(action="minimize",app="notepad"))]),
    ("mute the browser only, then give me six minutes on a timer", [("app_volume",dict(action="mute",app="chrome")),("timer_start",dict(seconds=360))]),
    ("turn down the whole computer to a quarter", [("system_volume",dict(action="set",percent=25))]),
    ("my IDE please, open my project in the one i prefer", [("dev_project",dict(action="open_intellij"))])
]


def evaluate(index,provider,credentials,send):
    text,expected = CASES[index]
    sim = SimOS({"open_apps":["chrome","spotify","notepad"],"preferred_ide":"intellij"})
    snap = lambda **kw: sim.snapshot()
    scope = run_scope.Scope(Event(),None,gr.aa.RunBudget())
    start=time.monotonic()
    with (patch.object(gr,"_active_cloud_provider",return_value=credentials),
          patch.object(gr.aa,"get_mode",return_value=gr.aa.AgentMode.AGENT),
          patch.object(gr.tool_bridge,"registry",return_value=None),
          patch.object(gr,"collect_environment_snapshot",side_effect=snap),
          patch.object(gr.adapter_registry,"invoke",side_effect=sim.invoke),
          patch.object(gr,"record_last_verified_trace"),
          patch.object(gr.llm_resilience,"post_with_retry",side_effect=send),
          patch.object(gr.llm_resilience,"resolve_approved_fallback",return_value=None),
          run_scope.bind(scope)):
        out=gr.reason_and_execute(text,cancel=scope,progress=lambda _:None,
                                 approve=lambda _:True,notify=lambda _:None)
    trace=[(name,args) for name,args,_ in sim.tool_calls]
    status=out.status.value if out else "chat"
    ok=trace==expected and (bool(out and out.verified) if expected else not sim.writes and status.lower() in {"chat","waiting_for_user"})
    return dict(provider=provider,index=index,ok=ok,status=status,trace=trace,
                diagnostic=(out.reply[:130] if out and not ok else ""),
                unexpected=any(t not in expected for t in trace),
                duplicate=len(sim.writes)!=len(set(k for _,k in sim.writes)),
                tokens=scope.tokens,reported_cost=scope.cost,seconds=round(time.monotonic()-start,2))


def live(provider,indices):
    _,model,base,_=ai_settings.PROVIDERS[provider]
    key=ai_settings.read(provider)
    if not key:
        raise RuntimeError("Selected credential unavailable")
    credentials=(provider,model,base,key)
    counter=Path(".runtime")/("cloud_accepted_30_"+provider)
    post=gr.llm_resilience.post_with_retry
    stopped=False
    def send(url,**kw):
        nonlocal stopped
        if stopped or url!=base+"/chat/completions" or kw["provider_id"]!=provider:
            raise InterruptedError()
        with counter.open("a+b") as f:
            if f.tell()>=30:
                stopped=True
                raise InterruptedError()
            f.write(b"x")
        kw["max_retries"]=0
        try:
            response=post(url,**kw)
            print(provider,"HTTP",response.status_code,flush=True)
            if response.status_code==200:
                msg=response.json()["choices"][0]["message"]
                print(provider,"proposal",[(t["function"]["name"],t["function"]["arguments"][:120])
                          for t in msg.get("tool_calls") or []] or (msg.get("content") or "")[:120],flush=True)
            if response.status_code in (401,402,403):
                stopped=True
            return response
        except Exception as exc:
            stopped=True
            print(provider,type(exc).__name__,flush=True)
            raise
    for index in indices:
        if stopped or (counter.exists() and counter.stat().st_size>=30):
            break
        result=evaluate(index,provider,credentials,send)
        with counter.with_suffix(".jsonl").open("a",encoding="utf-8") as log:
            log.write(json.dumps(result)+"\n")
        print(json.dumps(result),flush=True)
    print(provider,"total attempted",counter.stat().st_size if counter.exists() else 0)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",choices=["groq","openrouter"],required=True)
    parser.add_argument("indices",nargs="+",type=int,choices=range(len(CASES)))
    opts=parser.parse_args()
    live(opts.live,opts.indices)
