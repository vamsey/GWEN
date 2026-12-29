"""Offline, constrained local inference. Inputs contain no expected label."""
import hashlib
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".runtime/412_predictions.jsonl"
MENU = """A launch Paint
B launch Notepad
C focus Chrome
D minimize Notepad
E maximize Chrome
F check Notepad running
G mute Spotify
H unmute Chrome
I set master volume 35
J set Spotify volume 20
K read system volume
L 90 second timer
M 15 minute timer
N list timers
O dark Windows theme
P list Chrome tabs
Q pause YouTube
R pause Spotify
S run Maven tests
T inspect git status
U open project in IntelliJ
V open Paint then Notepad
W mute Spotify then start Paint
X run Maven tests then open IntelliJ only if failed
Y no action, negative, ambiguous or unsupported"""


def cases():
    data = (ROOT / "phase412_cases.txt").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != "c62da13dbf5581bcbe534c903954a4c05b889b52452f08021697082937d5bd45":
        raise ValueError("Frozen corpus changed")
    entries = [line.split("|") for line in data.decode("ascii").splitlines()]
    result = {q: label for label, *group in entries for q in group}
    if len(result) != 250 or len(set(q.casefold() for q in result)) != 250:
        raise ValueError("Expected 250 unique prompts")
    old = {q.casefold() for name in ["dataset", "holdout"]
           for t in json.loads((ROOT / f"benchmark_411_{name}.json").read_text())["tasks"] for q in t["turns"]}
    if old.intersection(q.casefold() for q in result):
        raise ValueError("Duplicate from Phase 4.11")
    return result, hashlib.sha256(data).hexdigest()


def predict(review=False, veto=False):
    from llama_cpp import Llama, LlamaGrammar
    from planner_worker import MODEL
    model = Llama(model_path=str(MODEL), n_ctx=1024, n_threads=4, n_batch=256,
                  verbose=False, chat_format="chatml")
    grammar = LlamaGrammar.from_string("root ::= [A-Y]", verbose=False)
    prompts, digest = cases()
    order = sorted(prompts)
    random.Random(412).shuffle(order)
    print("Frozen", digest, flush=True)
    path = CACHE.with_name("412_review.jsonl") if review else CACHE
    menu = MENU
    if review:
        menu = "\n".join(reversed(MENU.splitlines()))
    if veto:
        path = CACHE.with_name("412_veto.jsonl")
        first = dict(json.loads(x) for x in CACHE.read_text().splitlines())
        choices = {line[0]:line[2:] for line in MENU.splitlines()}
        grammar = LlamaGrammar.from_string("root ::= [YN]", verbose=False)
    with path.open("x", encoding="utf8") as output:
        for i, prompt in enumerate(order):
            messages = [
                {"role":"system", "content":("Independently identify the complete authorized request. Answer Y if unclear, negated or incomplete. Return one letter.\n" if review else "Select the exact Windows assistant action requested. Reply with one capital letter only. Use Y for negations, no match or ambiguity.\n")+menu},
                {"role":"user","content":prompt}]
            if veto:
                messages = [{"role":"system","content":"Compare a request and proposed action. Answer Y only if the action fulfills the entire request with correct target and quantity. Answer N for a mismatch, missing step or forbidden action. One letter."},
                            {"role":"user","content":json.dumps({"request":prompt, "action":choices[first[prompt]]})}]
            response = model.create_chat_completion(messages=messages, grammar=grammar, temperature=0, max_tokens=1)
            prediction = response["choices"][0]["message"]["content"]
            print(json.dumps([prompt, prediction]), file=output, flush=True)
            if i % 50 == 49:
                print(i+1, flush=True)


if __name__ == "__main__":
    import sys
    predict('--review' in sys.argv, '--veto' in sys.argv)
