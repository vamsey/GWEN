"""Headless UFO host planning only. No desktop or shell actions in this process."""
import asyncio
import contextlib
import json
import os
import sys
from urllib.parse import urlparse

import capabilities
from ai_settings import PROVIDERS, options
from planner import COMMANDS, MODEL, ROOT, SOURCE, validate

SYSTEM = """Make an ordered Windows plan. Return only JSON {"plan":["command",...]}.
Use 1-5 commands, exactly from the list. Never invent extra steps.
Understand slang and misspellings. Emit one command per explicit goal, in the requested order.
Open includes activation. Never add focus or check after open. Use focus only to switch to an existing app.
Use check for a named app's status, list apps for all running windows.
Browser means chrome. Code editor means vs code. Keep only the corrected choice.
For instructions about how to do something, negated commands, unclear references, conditional requests
or unsupported goals return an empty plan. Never guess a missing app.
Open A and B means launch BOTH.
launch settings then spotify -> {"plan":["open settings","open spotify"]}
which windows are running -> {"plan":["list apps"]}
do not start paint -> {"plan":[]}
how can I start spotify -> {"plan":[]}
bring that one up -> {"plan":[]}
Commands: """ + ", ".join(COMMANDS)


CROSS_SYSTEM = capabilities.PROMPT + """
Return only JSON. Example for 1. launch Chrome 2. give me a twenty minute timer
{"plan":[{"tool":"desktop","slot":1},{"tool":"timer","slot":2}]}"""


RECOVERY_SYSTEM = """Replan after a failed action. Return JSON {"plan":["1","2"]} with only the quoted indices
of independent pending actions still useful despite the failure, in original order. If option 0 is offered and repairs the failure, prefer ["0"] alone. Do not generate commands.
Return {"plan":[]} if nothing is safe. Never assume the failed action succeeded."""


PROJECT_SYSTEM = """Choose exactly one tool per clause in user order. No additional tools.
Tools: project (identify project), status (working tree or Git overview), diff (unstaged edits),
branch (current branch), log (recent commits), tests, diagnose, vscode, intellij.
Show git details -> {"plan":["status"]}
Show recent git activity -> {"plan":["log"]}
Unsupported -> {"plan":[]}"""


GOAL_TOOLS = capabilities.GOAL_IDS
GOAL_SYSTEM = """Map each clause separated by then to exactly one tool. Preserve explicit tool IDs.
No arguments. For a page summary use observe_page. For Git use branch (current branch),
status (working tree), log (history), diff (unstaged edits), project (project info).
Return JSON only. Example: show recent git activity then write_document
{"plan":["log","write_document"]}. Unsupported means {"plan":[]}."""


def complete(messages, *, mode=None):
    provider = os.getenv("GWEN_PROVIDER", "local").lower()
    if provider == "local":
        from llama_cpp import Llama, LlamaGrammar
        if not hasattr(complete, "model"):
            complete.model = Llama(model_path=str(MODEL), n_ctx=2048, n_threads=3,
                                   n_batch=192, verbose=False, chat_format="chatml")
        choices = " | ".join(json.dumps(json.dumps(key)) for key in COMMANDS)
        grammar = LlamaGrammar.from_string(
            'root ::= "{\\"plan\\":[" (item ("," item)? ("," item)? ("," item)? ("," item)?)? "]}"\nitem ::= ' + choices,
            verbose=False)
        sys_text = messages[0]["content"] if messages else ""
        resolved_mode = mode or (
            "goal" if sys_text.startswith(GOAL_SYSTEM)
            else "project" if sys_text.startswith(PROJECT_SYSTEM)
            else "recovery" if sys_text.startswith(RECOVERY_SYSTEM)
            else "cross_app" if sys_text.startswith(CROSS_SYSTEM)
            else "desktop"
        )
        cross = resolved_mode in ("cross_app", "recovery", "project", "goal")
        if resolved_mode == "cross_app":
            grammar = LlamaGrammar.from_string(capabilities.GRAMMAR, verbose=False)
        elif cross:
            tools = {"goal": GOAL_TOOLS, "project": capabilities.PROJECT_IDS,
                     "recovery": capabilities.RECOVERY_IDS}[resolved_mode]
            items = " | ".join(json.dumps(json.dumps(key)) for key in tools)
            grammar = LlamaGrammar.from_string(
                r'root ::= "{\"plan\":[" (item ("," item){0,7})? "]}"' + "\nitem ::= " + items,
                verbose=False)
        result = complete.model.create_chat_completion(messages=messages, temperature=0,
                    max_tokens=192 if cross else 48, grammar=grammar)
        complete.usage = result.get("usage")
        return result["choices"][0]["message"]["content"]
    import requests
    if provider in PROVIDERS:
        _,model,url,_=PROVIDERS[provider]
        response = requests.post(url+"/chat/completions",
            headers={"Authorization":"Bearer "+os.environ[provider.upper()+"_API_KEY"]},
            json={"model":model, "messages":messages, "temperature":0,
                  **options(provider), "response_format":{"type":"json_object"}},
            timeout=(5,35), allow_redirects=False)
        response.raise_for_status()
        data = response.json()
        complete.usage = data.get("usage")
        return data["choices"][0]["message"]["content"]
    model = os.environ["GWEN_MODEL"]
    if provider == "ollama":
        response = requests.post("http://127.0.0.1:11434/api/chat", timeout=(3,50),
            json={"model":model, "messages":messages, "stream":False,
                  "format":"json", "options":{"temperature":0,"num_predict":128}},
            allow_redirects=False)
        response.raise_for_status()
        return response.json()["message"]["content"]
    if provider == "remote":
        endpoint = os.environ["GWEN_BASE_URL"].rstrip("/")
        if urlparse(endpoint).scheme != "https":
            raise ValueError("HTTPS required")
        response = requests.post(endpoint+"/chat/completions", timeout=(5,45),
            headers={"Authorization":"Bearer "+os.environ["GWEN_API_KEY"]},
            json={"model":model, "messages":messages, "temperature":0, "max_tokens":128},
            allow_redirects=False)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    raise ValueError("Unknown provider")


async def plan(request):
    if os.getenv("GWEN_PROVIDER") in PROVIDERS:
        messages = [{"role":"system","content":SYSTEM},{"role":"user","content":request}]
        return json.loads(complete(messages))["plan"]
    sys.path.insert(0, str(SOURCE))
    # Reuse the app's llama.cpp bindings, with the host environment taking priority.
    sys.path.append(str(ROOT/".venv/Lib/site-packages"))
    from ufo.agents.processors.strategies.host_agent_processing_strategy import (
        HostLLMInteractionStrategy, ProcessingContext, HostAgentProcessorContext, ufo_config)
    from ufo.agents.memory.blackboard import Blackboard
    from ufo.agents.memory.memory import Memory
    from ufo.module.context import Context

    class GwenHost:
        memory = Memory()
        blackboard = Blackboard()

        def message_constructor(self, request, **context):
            return [{"role":"system","content":SYSTEM}, {"role":"user","content":request}]

        def get_response(self, messages, *args):
            return complete(messages), 0

        def response_to_dict(self, value):
            steps = json.loads(value)["plan"]
            if steps != []:
                validate(steps)
            return dict(plan=steps, observation="User request", thought="Plan review",
                        status="CONFIRM" if steps else "ERROR")

        def print_response(self, response):
            pass

    ufo_config.system.json_parsing_retry = 2 if os.getenv("GWEN_PROVIDER","local") == "local" else 1
    context = ProcessingContext(global_context=Context(),
                                local_context=HostAgentProcessorContext(request=request))
    result = await HostLLMInteractionStrategy().execute(GwenHost(), context)
    if not result.success:
        raise RuntimeError("Planning failed")
    return result.data["parsed_response"].plan


if __name__ == "__main__":
    for line in sys.stdin:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                complete.usage = None
                payload=json.loads(line)
                ctx_note = str(payload.get("context") or "").strip()[:1200]
                if payload.get("goal") or payload.get("project") or payload.get("cross_app") or payload.get("recovery"):
                    if os.getenv("GWEN_PROVIDER","local")=="local":
                        sys.path.append(str(ROOT/".venv/Lib/site-packages"))
                    mode_key = "goal" if payload.get("goal") else "project" if payload.get("project") else "recovery" if payload.get("recovery") else "cross_app"
                    base_sys = GOAL_SYSTEM if mode_key == "goal" else PROJECT_SYSTEM if mode_key == "project" else RECOVERY_SYSTEM if mode_key == "recovery" else CROSS_SYSTEM
                    sys_content = f"{base_sys}\n\n{ctx_note}" if ctx_note else base_sys
                    messages=[{"role":"system","content":sys_content},
                              {"role":"user","content":payload["request"]}]
                    data = json.loads(complete(messages, mode=mode_key))
                    if type(data) is not dict or set(data) != {"plan"} or type(data["plan"]) is not list:
                        raise ValueError("Invalid plan envelope")
                    output = {"steps": data["plan"]}
                else:
                    output={"steps":asyncio.run(plan(payload["request"]))}
            except Exception:
                if os.getenv("GWEN_DEBUG_PLANNER"):
                    raise
                output = {"error":"Planning failed. Check the selected provider and model."}
        if complete.usage:
            output["usage"] = {k: complete.usage[k] for k in ("total_tokens", "cost") if k in complete.usage}
        print("GWEN_RESULT " + json.dumps(output), flush=True)
