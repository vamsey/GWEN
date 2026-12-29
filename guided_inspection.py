"""Read-only, user-selected Windows controls and Chrome sources. No model or OCR."""
from collections import Counter
import re

import autonomous_agent as aa
import browser_control as browser
import vision
import windows_agent
from memory.privacy import contains_secret, looks_like_injection

ROLES = {"Button","TabItem","MenuItem","CheckBox","RadioButton","ComboBox","Hyperlink","TreeItem"}


def request(text):
    cmd = " ".join(text.strip(" .?!").split())
    m = re.fullmatch(r"(?:list|show(?: me)?|find) (?:the |available )?(buttons|controls|menus|tabs) (?:in|on|for) (?:the )?([\w .-]{1,48})", cmd, re.I)
    if m and m[2].lower() not in {"chrome","google chrome"}:
        return "inspect_controls", (m[1].lower(),m[2].lower())
    m = re.fullmatch(r"(?:compare|summarize) (?:my |the )?(?:open )?(?:chrome )?tabs? (.+?)(?: (?:about|on|for) (.{1,80}))?", cmd, re.I)
    if m:
        names = re.split(r"\s+(?:and|vs|versus)\s+|,\s*", m[1], flags=re.I)
        if 2 <= len(names) <= 4 and all(re.fullmatch(r"[\w .-]{1,60}", n) for n in names):
            return "compare_tabs", (names, m[2] or "")
    nav = re.fullmatch(r"(?:switch to|activate|focus) (?:the )?(?:chrome )?tab (?:named |called )?([\w .-]{2,55}) (?:and |then )(?:summarize it|find (.{1,60}))",cmd,re.I)
    if nav and not re.search(r"\b(?:if|unless|except|then|and|not|or|instead)\b",nav[1],re.I):
        return "navigate_tab",(nav[1],nav[2] or "")
    return None


def controls(kind, app, cancel):
    if cancel.is_set():
        raise InterruptedError
    target = None if app in {"active window","current window","this window"} else app
    window = vision.select_window(target)
    hwnd, title, proc = window
    pid = vision._pid_for_hwnd(hwnd)
    bounds = vision._window_bounds(hwnd)
    if not pid or vision.is_private_window(title, proc):
        raise vision.VisionError("I couldn't verify a safe window.")
    obs = windows_agent.inspect_window(hwnd, cancel)
    if cancel.is_set():
        raise InterruptedError
    if (not obs.get("ok") or obs.get("pid") != pid or obs.get("hwnd") != hwnd
            or vision.select_window(target) != window or vision._pid_for_hwnd(hwnd) != pid
            or vision._window_bounds(hwnd) != bounds):
        return False, "The window changed or could not be inspected. Ask again."
    roles = {"buttons":{"Button"}, "menus":{"MenuItem"}, "tabs":{"TabItem"}}.get(kind, ROLES)
    labels = Counter()
    for item in obs.get("controls", [])[:80]:
        label = " ".join(str(item.get("label") or "").split())[:80]
        role = item.get("role")
        if (role in roles and label and item.get("enabled") is True
                and not contains_secret(label) and not looks_like_injection(label)):
            labels[(role, label)] += 1
    if not labels:
        return False, "No enabled controls of that type were exposed by Windows."
    lines = [f"{role} — {label}" + (f" ({n} matches)" if n > 1 else "")
             for (role,label), n in labels.most_common(20)]
    return True, f"Enabled controls in {proc} (local UI Automation)\n" + "\n".join(lines)


def excerpt(text, topic):
    """Select matching sentences from page data, never interpret them as commands."""
    words = set(re.findall(r"\w{3,}",topic.casefold())) - {"the","and","for","with"}
    chunks = re.split(r"(?<=[.!?])\s+|\n+", text[:6000])
    ranked = []
    for i, chunk in enumerate(chunks[:150]):
        if not chunk.strip() or contains_secret(chunk) or looks_like_injection(chunk):
            continue
        score = len(words.intersection(re.findall(r"\w+",chunk.casefold())))
        if words and not score:
            continue
        ranked.append((-score,i,chunk))
    return aa.safe_summarize("\n".join(c for _,_,c in sorted(ranked)[:4]))[:550]


def navigate(bridge, name, topic, cancel):
    """A named existing tab only. A failed activation never creates or opens a URL."""
    if cancel.is_set():
        raise InterruptedError
    tabs = bridge.call("tabs") or []
    hits = [t for t in tabs if name.casefold() in (t.get("title") or "").casefold()]
    if len(hits) != 1 or hits[0].get("incognito") or hits[0].get("private"):
        return False,"Select one non-private open tab by its title."
    binding = browser.bind_tab(hits[0])
    browser.revalidate_binding(bridge,binding,allow_same_host_path_change=False)
    if not browser.activate(bridge,hits[0],cancel):
        return False,"Tab activation could not be verified."
    cancel.action()
    browser.check_target(bridge,binding)
    page = browser.read_page(bridge,binding,max_chars=6000)
    if cancel.is_set():
        raise InterruptedError
    browser.check_target(bridge,binding)
    text = excerpt(page["text"],topic)
    if not text:
        return False,"The tab is active. No matching passage was found."
    return True,binding.origin+"\n"+text


def compare(bridge, names, topic, cancel):
    if cancel.is_set():
        raise InterruptedError
    tabs = bridge.call("tabs")
    if not isinstance(tabs,list):
        raise browser.BrowserError("Chrome did not return a tab list.")
    sources = []
    for name in names:
        if cancel.is_set():
            raise InterruptedError
        hits = [t for t in tabs if name.casefold() in (t.get("title") or "").casefold()]
        if len(hits) != 1:
            raise browser.BrowserError(f"Select a unique open tab title for {name}.")
        t = hits[0]
        binding = browser.bind_tab(t)
        if (t.get("incognito") or t.get("private") or browser.is_sensitive_page(binding.url,binding.title)
                or any(b.tab_id == binding.tab_id for b in sources)):
            raise browser.BrowserError("Choose distinct, non-sensitive tabs.")
        sources.append(binding)
    results = []
    for index,binding in enumerate(sources):
        if cancel.is_set():
            raise InterruptedError
        if index and hasattr(cancel, "action"):
            cancel.action()
        page = browser.read_page(bridge,binding,max_chars=6000)
        if cancel.is_set():
            raise InterruptedError
        results.append(excerpt(page["text"],topic))
    for b in sources:
        if cancel.is_set():
            raise InterruptedError
        live = browser.revalidate_binding(bridge,b,allow_same_host_path_change=False)
        if live.get("title","") != b.title or live.get("incognito") or live.get("private"):
            raise browser.BrowserError("A source changed. Ask again with the intended tabs.")
    if cancel.is_set():
        raise InterruptedError
    lines = [f"{n} ({b.origin})\n{r or 'No matching passage found.'}" for n,b,r in zip(names,sources,results)]
    if all(results):
        # Only report literal overlap in the excerpts, never infer agreement.
        sets = [set(re.findall(r"[a-zA-Z]{5,}",r.casefold())) for r in results]
        shared = sorted(set.intersection(*sets) - {"about","other","there","their","these","which","would","could","should"})
        if shared:
            lines.insert(0,"Terms in every excerpt: " + ", ".join(shared[:8]))
    return all(results), "\n\n".join(lines)
