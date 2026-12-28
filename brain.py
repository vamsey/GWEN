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
    def __init__(self, memory=None):
        from memory import MemoryManager
        from task_context import Targets
        from screen_context import ObservationCache
        self.memory = memory or MemoryManager()
        self.targets = Targets(memory=self.memory)
        self.targets.observations = ObservationCache()
        self.history = []

    def reset_session(self):
        self.targets.clear()
        self.history.clear()
        self.memory.clear_session()

    def on_provider_change(self, provider, *, reset_session=True):
        self.memory.on_provider_change(provider, reset_session=reset_session)
        if reset_session:
            self.targets.clear()
            self.history.clear()

    def _sync_history(self, provider):
        self.history = self.memory.conversation.recent_messages(
            max_exchanges=10 if provider != "local" else 3,
            target_provider=provider,
        )

    def _record_exchange(self, turn_id, text, reply, *, provider, tool_names=None, outcomes=None, cancel=None):
        if cancel is not None and cancel.is_set():
            self.memory.cancel_turn(turn_id, reason="Stopped.")
            return
        if turn_id:
            self.memory.complete_turn(
                turn_id,
                reply,
                route_kind="brain",
                provider=provider,
                tool_names=tool_names or [],
                verified_outcomes=outcomes or [],
            )
        else:
            rec = self.memory.begin_turn(text, route_kind="brain", provider=provider)
            self.memory.complete_turn(
                rec.turn_id,
                reply,
                route_kind="brain",
                provider=provider,
                tool_names=tool_names or [],
                verified_outcomes=outcomes or [],
            )
        self._sync_history(provider)

    def _classify_llm_task(self, text):
        from memory import LLMTaskKind
        low = normalize(text)
        if re.search(r"\b(?:fail|failed|error|exception|stack ?trace|broken|crash|why did|diagnos|debug)\b", low):
            return LLMTaskKind.FAILURE_DIAGNOSIS
        if re.search(r"\b(?:continue|resume|next step|finish|unfinished|remaining)\b", low):
            return LLMTaskKind.TASK_CONTINUATION
        if re.search(r"\b(?:it|that|those|them|previous|earlier|again|same)\b", low):
            return LLMTaskKind.FOLLOWUP_INTERPRETATION
        return LLMTaskKind.CONVERSATION

    def answer(self,text,on_text=None,approve=None,notify=None,cancel=None,progress=None,*,turn_id=None,chat_only=False):
        from ai_settings import PROVIDERS
        provider=os.getenv("GWEN_PROVIDER")
        if provider in PROVIDERS:
            label=PROVIDERS[provider][0]
            import planner
            if not (planner.session_key or os.getenv(provider.upper()+"_API_KEY")):
                return f"{label} needs an API key. Use the chat menu to connect.",""
            try:
                from jarvis_tools.cloud import ChatAgent
                import tool_bridge
                task_kind = self._classify_llm_task(text)
                tool_names = ["current_time", "current_date"] + [t["name"] for t in tool_bridge.schemas(text)]
                eng = self.memory.engineer_context(
                    text,
                    task_kind=task_kind,
                    provider=provider,
                    available_tools=tool_names,
                )
                prompt_history = eng.to_prompt_messages()
                context_block = eng.render_system_context()
                agent=ChatAgent(
                    prompt_history,
                    text,
                    approve,
                    notify,
                    cancel,
                    progress,
                    targets=self.targets,
                    context_block=context_block,
                    **({"chat_only":True} if chat_only else {}),
                )
                reply=agent._run(text, on_text).strip()
                if cancel is not None and cancel.is_set():
                    self.memory.cancel_turn(turn_id, reason="Stopped.")
                    return "Stopped.", ""
                if not reply:
                    return f"{label} returned no answer.",""
                self._record_exchange(
                    turn_id,
                    text,
                    reply,
                    provider=provider,
                    tool_names=list(agent.used_tool_names) if agent.used_tool else [],
                    outcomes=list(agent.tool_outcomes) if agent.used_tool else [],
                    cancel=cancel,
                )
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
                reply = "Suggested shortcut: " + choice + ". Press Enter to run it."
                self._record_exchange(turn_id, user, reply, provider="local", cancel=cancel)
                return reply, choice
        if re.match(r"^(?:change|switch|turn|delete|close|send|install|shutdown|set|restart|remove|move|download|write|type|mute|increase|decrease)\b",normalize(text)):
            reply = "I can't perform that action yet. Try help for supported commands."
            self._record_exchange(turn_id, user, reply, provider="local", cancel=cancel)
            return reply, ""
        eng = self.memory.engineer_context(
            user,
            task_kind=self._classify_llm_task(user),
            provider="local",
        )
        task = ("You are Gwen, a friendly offline desktop assistant. Give a short, direct answer in English. "
                "Use one sentence under 30 words. You cannot perform actions, access live information or see the screen. Never claim you did.")
        ctx_block = eng.render_system_context()
        if ctx_block:
            task = task + " Context: " + ctx_block[:240]
        reply = self.infer(task,user,eng.to_prompt_messages(),64)
        if len(reply)>215:
            reply = reply[:212].rsplit(" ",1)[0]+"..."
        final_reply = reply or "Could you rephrase that?"
        self._record_exchange(turn_id, user, final_reply, provider="local", cancel=cancel)
        return final_reply, ""

    def infer(self,system,user,history,limit,grammar=None):
        request = [{"role":"system","content":system}, *history, {"role":"user","content":user}]
        import run_scope
        scope = run_scope.current()
        if scope:
            scope.model()
        result = model().create_chat_completion(messages=request,temperature=0,
                   max_tokens=limit, grammar=grammar, repeat_penalty=1.1)
        if scope:
            scope.charge(result.get("usage"), (request, result.get("choices")), local=True)
            scope.checkpoint()
        return result["choices"][0]["message"]["content"].strip()
