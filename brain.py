"""Local dialogue and bounded tool suggestions. No model-generated code or paths."""
from functools import lru_cache
import re
import os
from tools_gwen import ROOT, normalize

@lru_cache(maxsize=1)
def model():
    from llama_cpp import Llama
    return Llama(model_path=str(ROOT/".runtime/qwen.gguf"), n_ctx=1536,
                 n_threads=3, n_batch=128, verbose=False, chat_format="chatml")

OPTIONS = ["open calculator","open notepad","open settings","open spotify",
           "open vs code","open chrome","open file explorer","open wallpaper",
           "open themes","open sound","open bluetooth","open wifi","open youtube"]

class Brain:
    def __init__(self):
        from task_context import Targets
        from screen_context import ObservationCache
        self.targets=Targets()
        self.targets.observations=ObservationCache()
        self.history = []

    def answer(self,text,on_text=None,approve=None,notify=None,cancel=None,progress=None):
        from ai_settings import PROVIDERS
        provider=os.getenv("GWEN_PROVIDER")
        if provider in PROVIDERS:
            label=PROVIDERS[provider][0]
            import planner
            if not (planner.session_key or os.getenv(provider.upper()+"_API_KEY")):
                return f"{label} needs an API key. Use the chat menu to connect.",""
            try:
                from jarvis_tools.cloud import ChatAgent
                agent=ChatAgent(self.history,text,approve,notify,cancel,progress,targets=self.targets)
                reply=agent._run(text, on_text).strip()
                if agent.used_tool:return reply,""
                if not reply:
                    return f"{label} returned no answer.",""
                self.history=self.history[-6:]+[{"role":"user","content":text},{"role":"assistant","content":reply}]
                return reply,""
            except Exception:
                return f"{label} couldn't reply. Check the connection, key and rate limit.",""
        user = re.sub(r"<\|.*?\|>","",text)[:450]
        if re.search(r"\b(want|need|let's|let me|like to|help me|start|switch|change|launch|take me|show me|bring|go to|use)\b",user,re.I):
            from llama_cpp import LlamaGrammar
            choices = " | ".join('"'+s+'"' for s in OPTIONS+["none"])
            grammar = LlamaGrammar.from_string("root ::= "+choices,verbose=False)
            task = "Select the best Windows shortcut from this list, or none if unrelated. Answer only with the shortcut. " + ", ".join(OPTIONS)
            choice = self.infer(task,user,[],14,grammar)
            if choice in OPTIONS:
                return "Suggested shortcut: " + choice + ". Press Enter to run it.",choice
        if re.match(r"^(?:change|switch|turn|delete|close|send|install|shutdown|set|restart|remove|move|download|write|type|mute|increase|decrease)\b",normalize(text)):
            return "I can't perform that action yet. Try help for supported commands.",""
        task = ("You are Gwen, a friendly offline desktop assistant. Give a short, direct answer in English. "
                "Use one sentence under 30 words. You cannot perform actions, access live information or see the screen. Never claim you did.")
        reply = self.infer(task,user,self.history,64)
        if len(reply)>215:
            reply = reply[:212].rsplit(" ",1)[0]+"..."
        self.history = [{"role":"user","content":user},{"role":"assistant","content":reply}]
        return reply or "Could you rephrase that?",""

    def infer(self,system,user,history,limit,grammar=None):
        request = [{"role":"system","content":system}, *history, {"role":"user","content":user}]
        result = model().create_chat_completion(messages=request,temperature=0,
                   max_tokens=limit, grammar=grammar, repeat_penalty=1.1)
        return result["choices"][0]["message"]["content"].strip()
