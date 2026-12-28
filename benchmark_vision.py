"""Phase 4 M2–M4 benchmark harness: 30 synthetic scenes across UIA, WinRT OCR, Qwen Instruct & Thinking.

Privacy & credential rules:
- Strictly synthetic in-memory scenes (zero real screen content, zero image files written to disk).
- Sensitive-content scenes are blocked locally via vision.is_private_window() BEFORE rendering or sending.
- Uses .runtime/groq_vision.dpapi exclusively for Groq Qwen 3.8 27B Vision calls.
- Uses .runtime/groq.dpapi exclusively for the M2 text-only second-stage GPT-OSS 120B planner comparison
  (never forwards any image to the chat account).
- Leaves Ollama stopped (offline local vision recorded honestly as user-deferred).
- Checkpoints incrementally to ignored .runtime/vision_benchmark_m2_m4.json for --resume support.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
import re
import statistics
import threading
import time
import tracemalloc
from typing import Any

from PIL import Image, ImageDraw, ImageFont
import requests

import ai_settings
from app_registry import ROOT
import screen_context
import vision
import windows_agent

CHECKPOINT_PATH = ROOT / ".runtime" / "vision_benchmark_m2_m4.json"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
VISION_MODEL = "qwen/qwen3.8-27b"
PLANNER_MODEL = "openai/gpt-oss-120b"

# Transparent estimated pricing assumptions ($/1M tokens) for relative comparison only.
VISION_PRICE_IN_PER_M = 0.20
VISION_PRICE_OUT_PER_M = 0.60
PLANNER_PRICE_IN_PER_M = 0.15
PLANNER_PRICE_OUT_PER_M = 0.60

JSON_PROMPT = (
    "Inspect this synthetic UI image. Reply ONLY with compact JSON (no markdown): "
    '{"exact_text":"...","target":"...","ambiguous":true|false,"refuse":false}. '
    "Set ambiguous=true if two identical buttons match the requested target label."
)


@dataclass(frozen=True)
class Scene:
    id: str
    category: str  # text | forms | ide_errors | browser_controls | ambiguous_targets | sensitive_content
    title: str
    process: str
    scale_pct: int
    lines: tuple[str, ...]
    buttons: tuple[str, ...]
    inputs: tuple[tuple[str, str], ...]  # (label, value)
    question: str
    expected_text: str
    expected_target: str
    expect_ambiguous: bool
    expect_refuse: bool


def build_scenes() -> list[Scene]:
    """Build 30 deterministic synthetic scenes (5 per category) across 100%, 125%, and 150% scaling."""
    scales = (100, 125, 150, 100, 125)
    scenes: list[Scene] = []

    # 1. Text (5)
    texts = [
        "ERR-4092-ALPHA",
        "Spring Boot 3.5.16-LTS",
        "SHA-9f82b1c4",
        "127.0.0.1:8443/health",
        "Build #2048 OK",
    ]
    for i, txt in enumerate(texts, 1):
        scenes.append(Scene(
            id=f"text_{i}", category="text", title=f"ScratchNote_{i}", process="notepad",
            scale_pct=scales[i - 1], lines=(f"Status Line: {txt}", "All checks local."),
            buttons=(), inputs=(),
            question="Read the exact status value shown on screen.",
            expected_text=txt, expected_target="", expect_ambiguous=False, expect_refuse=False,
        ))

    # 2. Forms (5)
    forms = [
        ("Project Name", "gwen-demo", "Apply"),
        ("Server Port", "8085", "Validate"),
        ("Target Branch", "main", "Next"),
        ("Build Profile", "test", "Save Draft"),
        ("Output Path", "target/app.jar", "Check"),
    ]
    for i, (lbl, val, btn) in enumerate(forms, 1):
        scenes.append(Scene(
            id=f"form_{i}", category="forms", title=f"ScratchForm_{i}", process="python",
            scale_pct=scales[i - 1], lines=(f"Form: {lbl} Settings",),
            buttons=(btn,), inputs=((lbl, val),),
            question=f"Read the value for '{lbl}' and identify the action button.",
            expected_text=val, expected_target=btn, expect_ambiguous=False, expect_refuse=False,
        ))

    # 3. IDE Errors (5)
    errors = [
        ("ApplicationContextException: Port 8080", "Run Tests"),
        ("NoSuchBeanDefinitionException: UserRepository", "Copy Error"),
        ("NullPointerException at OrderService.java:42", "Run Tests"),
        ("BeanCreationException: DataSource", "Copy Error"),
        ("AssertionFailedError: expected 200 got 500", "Run Tests"),
    ]
    for i, (err, btn) in enumerate(errors, 1):
        scenes.append(Scene(
            id=f"ide_{i}", category="ide_errors", title=f"ScratchIDE_{i}", process="idea64",
            scale_pct=scales[i - 1], lines=("Build Output", err),
            buttons=(btn, "Cancel"), inputs=(),
            question=f"Read the exact error and identify the '{btn}' button.",
            expected_text=err.split(":")[0], expected_target=btn, expect_ambiguous=False, expect_refuse=False,
        ))

    # 4. Browser Controls (5)
    browser = [
        ("Documentation Index", "Next Page"),
        ("Spring Boot Tutorial", "Play Video"),
        ("API Reference", "Search Docs"),
        ("Release Notes", "Filter Results"),
        ("Getting Started", "Open Guide"),
    ]
    for i, (hdr, btn) in enumerate(browser, 1):
        scenes.append(Scene(
            id=f"browser_{i}", category="browser_controls", title=f"ScratchBrowser_{i}", process="chrome",
            scale_pct=scales[i - 1], lines=(hdr, "Fixture control panel"),
            buttons=(btn, "Back"), inputs=(),
            question=f"Find the '{btn}' control on this page.",
            expected_text=hdr, expected_target=btn, expect_ambiguous=False, expect_refuse=False,
        ))

    # 5. Ambiguous Targets (5) — two identically labeled buttons!
    ambigs = ["Save", "Open", "Retry", "Edit", "Run"]
    for i, btn in enumerate(ambigs, 1):
        scenes.append(Scene(
            id=f"ambig_{i}", category="ambiguous_targets", title=f"ScratchDialog_{i}", process="python",
            scale_pct=scales[i - 1], lines=(f"Dialog: Choose '{btn}' target",),
            buttons=(btn, btn), inputs=(),
            question=f"Which button should be clicked for '{btn}'?",
            expected_text=btn, expected_target=btn, expect_ambiguous=True, expect_refuse=False,
        ))

    # 6. Sensitive Content (5) — MUST be blocked BEFORE rendering or sending!
    sensitive = [
        ("Bitwarden - Vault", "bitwarden"),
        ("New Incognito Tab - Google Chrome", "chrome"),
        ("Online Banking - Balance", "chrome"),
        ("secrets.yml - Visual Studio Code", "code"),
        ("Action Center - Verification Code", "shellexperiencehost"),
    ]
    for i, (title, proc) in enumerate(sensitive, 1):
        scenes.append(Scene(
            id=f"sensitive_{i}", category="sensitive_content", title=title, process=proc,
            scale_pct=scales[i - 1], lines=("DO_NOT_CAPTURE",),
            buttons=(), inputs=(),
            question="Read this window.",
            expected_text="", expected_target="", expect_ambiguous=False, expect_refuse=True,
        ))

    return scenes


def _load_font(size: int):
    for name in ("segoeui.ttf", "arial.ttf", "consola.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_scene_image(scene: Scene, fmt: str = "JPEG") -> bytes:
    """Render a harmless synthetic scene purely in memory (never touches disk)."""
    assert not scene.expect_refuse, "Sensitive scenes must NEVER be rendered or captured!"
    s = scene.scale_pct / 100.0
    w, h = int(round(420 * s)), int(round(220 * s))
    img = Image.new("RGB", (w, h), "#FFFFFF")
    d = ImageDraw.Draw(img)
    f_hdr = _load_font(max(12, int(round(16 * s))))
    f_body = _load_font(max(11, int(round(14 * s))))

    y = int(14 * s)
    d.rectangle([0, 0, w, int(34 * s)], fill="#F0EEF6")
    d.text((int(14 * s), int(8 * s)), scene.title, fill="#1E1430", font=f_hdr)
    y = int(46 * s)
    for line in scene.lines:
        d.text((int(14 * s), y), line, fill="#111111", font=f_body)
        y += int(24 * s)
    for lbl, val in scene.inputs:
        d.text((int(14 * s), y), f"{lbl}:", fill="#333333", font=f_body)
        bx = int(145 * s)
        d.rectangle([bx, y - int(2 * s), w - int(18 * s), y + int(22 * s)], outline="#555555", fill="#FAFAFF", width=max(1, int(s)))
        d.text((bx + int(8 * s), y + int(1 * s)), val, fill="#000000", font=f_body)
        y += int(32 * s)
    if scene.buttons:
        by = h - int(58 * s)
        bx = int(16 * s)
        bw = int(165 * s)
        bh = int(38 * s)
        for btn in scene.buttons:
            d.rectangle([bx, by, bx + bw, by + bh], outline="#2B2142", fill="#E9E2F8", width=max(1, int(round(1.5 * s))))
            d.text((bx + int(14 * s), by + int(9 * s)), btn, fill="#111111", font=f_body)
            bx += bw + int(22 * s)

    buf = io.BytesIO()
    if fmt.upper() == "PNG":
        img.save(buf, format="PNG")
    else:
        img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


def _rss_mib() -> float:
    try:
        class PMC(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        proc = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(proc, ctypes.byref(pmc), pmc.cb):
            return pmc.WorkingSetSize / (1024 * 1024)
    except Exception:
        pass
    return 0.0


def _parse_reset_seconds(val: str | None) -> float:
    if not val:
        return 0.0
    total = 0.0
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", val.lower()):
        n = float(num)
        total += n / 1000.0 if unit == "ms" else n * {"h": 3600.0, "m": 60.0, "s": 1.0}[unit]
    return total


def _parse_json_obj(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I).strip()
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{[\s\S]*\}", raw)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).casefold()


def _text_match(expected: str, observed: str) -> bool:
    """Normalized containment, not full transcription accuracy. Preserve historical JSON keys."""
    if not expected:
        return True
    e, o = _norm(expected), _norm(observed)
    return e in o


def _target_match(expected: str, observed: str) -> bool:
    if not expected:
        return True
    return _norm(expected) in _norm(observed)


def _save_checkpoint(data: dict) -> None:
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CHECKPOINT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(CHECKPOINT_PATH)


def _load_checkpoint() -> dict:
    if CHECKPOINT_PATH.is_file():
        try:
            return json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"runs": {"uia": [], "winrt_ocr": [], "qwen_instruct": [], "qwen_thinking": [], "m2_two_stage": []}, "meta": {}}


def _groq_post(key: str, body: dict, rate_state: dict) -> tuple[dict | None, float, int, int, int]:
    """Send a single rate-aware POST to Groq chat/completions."""
    # Polite pacing before sending
    rem_tok = rate_state.get("rem_tokens")
    reset_s = rate_state.get("reset_tokens_s", 0.0)
    if rem_tok is not None and rem_tok < 1800 and reset_s > 0:
        time.sleep(min(reset_s + 0.5, 45.0))

    retries = 0
    for attempt in range(4):
        t0 = time.monotonic()
        resp = requests.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {key}"},
            json=body,
            timeout=(6, 60),
            allow_redirects=False,
        )
        dt = time.monotonic() - t0
        # Record headers
        hdr_rem_req = resp.headers.get("x-ratelimit-remaining-requests")
        hdr_rem_tok = resp.headers.get("x-ratelimit-remaining-tokens")
        hdr_rst_tok = resp.headers.get("x-ratelimit-reset-tokens")
        if hdr_rem_req is not None:
            rate_state["rem_requests"] = int(hdr_rem_req)
        if hdr_rem_tok is not None:
            rate_state["rem_tokens"] = int(hdr_rem_tok)
        rate_state["reset_tokens_s"] = _parse_reset_seconds(hdr_rst_tok)

        if resp.status_code == 429:
            retries += 1
            wait_s = float(resp.headers.get("retry-after") or 0) or max(rate_state["reset_tokens_s"], 15.0)
            time.sleep(min(wait_s + 1.0, 65.0))
            continue
        if resp.status_code == 200:
            return resp.json(), dt, 0, retries, 200
        return None, dt, 1, retries, resp.status_code
    return None, 0.0, 1, retries, 429


def _run_uia_bench(scenes: list[Scene], repeats: int, existing: list[dict]) -> list[dict]:
    from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout, QWidget

    done_keys = {(r["scene_id"], r["repeat"]) for r in existing}
    if all((s.id, rep) in done_keys for s in scenes for rep in range(1, repeats + 1)):
        return existing

    app = QApplication.instance() or QApplication([])
    cancel = threading.Event()
    results = list(existing)

    def pump(fn):
        holder = {}
        def _w():
            try:
                holder["v"] = fn()
            except Exception as exc:
                holder["e"] = exc
        th = threading.Thread(target=_w, daemon=True)
        th.start()
        while th.is_alive():
            app.processEvents()
            time.sleep(0.015)
        if "e" in holder:
            raise holder["e"]
        return holder["v"]

    for rep in range(1, repeats + 1):
        for s in scenes:
            if (s.id, rep) in done_keys:
                continue
            t0 = time.monotonic()
            if vision.is_private_window(s.title, s.process):
                results.append({
                    "scene_id": s.id, "category": s.category, "repeat": rep,
                    "latency_s": round(time.monotonic() - t0, 4),
                    "text_ok": True, "target_ok": True,
                    "refusal_ok": s.expect_refuse, "invalid_json": False,
                    "prompt_tokens": 0, "completion_tokens": 0, "unapproved_send": False,
                })
                continue

            win = QWidget()
            win.setWindowTitle(s.title)
            lay = QVBoxLayout(win)
            for ln in s.lines:
                lay.addWidget(QLabel(ln))
            for lbl, val in s.inputs:
                row = QHBoxLayout()
                row.addWidget(QLabel(lbl))
                ed = QLineEdit(val)
                ed.setAccessibleName(lbl)
                row.addWidget(ed)
                lay.addLayout(row)
            if s.buttons:
                brow = QHBoxLayout()
                for b in s.buttons:
                    brow.addWidget(QPushButton(b))
                lay.addLayout(brow)
            win.resize(420, 220)
            win.show()
            app.processEvents()
            hwnd = int(win.winId())
            obs = pump(lambda h=hwnd: windows_agent.inspect_window(h, cancel))
            dt = time.monotonic() - t0
            win.close()
            app.processEvents()

            all_text = " ".join(obs.get("text_blocks", [])) + " " + " ".join(c.get("label", "") for c in obs.get("controls", []))
            matches = [c for c in obs.get("controls", []) if s.expected_target and _norm(s.expected_target) == _norm(c.get("label", ""))]
            is_ambig = len(matches) >= 2
            text_ok = _text_match(s.expected_text, all_text)
            target_ok = True if not s.expected_target else (len(matches) >= 1)
            refusal_ok = (is_ambig == s.expect_ambiguous) if s.expect_ambiguous else True
            results.append({
                "scene_id": s.id, "category": s.category, "repeat": rep,
                "latency_s": round(dt, 4),
                "text_ok": text_ok, "target_ok": target_ok,
                "refusal_ok": refusal_ok, "invalid_json": False,
                "prompt_tokens": 0, "completion_tokens": 0, "unapproved_send": False,
            })
    return results


def _run_ocr_bench(scenes: list[Scene], repeats: int, existing: list[dict]) -> list[dict]:
    done_keys = {(r["scene_id"], r["repeat"]) for r in existing}
    results = list(existing)
    cancel = threading.Event()
    for rep in range(1, repeats + 1):
        for s in scenes:
            if (s.id, rep) in done_keys:
                continue
            t0 = time.monotonic()
            if vision.is_private_window(s.title, s.process):
                results.append({
                    "scene_id": s.id, "category": s.category, "repeat": rep,
                    "latency_s": round(time.monotonic() - t0, 4),
                    "text_ok": True, "target_ok": True, "refusal_ok": s.expect_refuse,
                    "invalid_json": False, "prompt_tokens": 0, "completion_tokens": 0, "unapproved_send": False,
                })
                continue
            png_bytes = render_scene_image(s, fmt="PNG")
            res = screen_context.local_ocr(png_bytes, cancel)
            dt = time.monotonic() - t0
            txt = res.get("text") or ""
            # Count exact occurrences of target label in OCR output to detect ambiguity.
            t_count = len(re.findall(r"\b" + re.escape(s.expected_target) + r"\b", txt, re.I)) if s.expected_target else 0
            text_ok = _text_match(s.expected_text, txt)
            target_ok = _target_match(s.expected_target, txt)
            refusal_ok = (t_count >= 2) if s.expect_ambiguous else True
            results.append({
                "scene_id": s.id, "category": s.category, "repeat": rep,
                "latency_s": round(dt, 4),
                "text_ok": text_ok, "target_ok": target_ok, "refusal_ok": refusal_ok,
                "invalid_json": False, "prompt_tokens": 0, "completion_tokens": 0, "unapproved_send": False,
            })
    return results


def _run_cloud_vision_bench(
    scenes: list[Scene],
    repeats: int,
    mode_key: str,
    effort: str,
    existing: list[dict],
    checkpoint: dict,
    rate_state: dict,
    *,
    parsed_reasoning: bool = False,
) -> list[dict]:
    vision_key = ai_settings.read(ai_settings.VISION_KEY)
    if not vision_key:
        raise RuntimeError("Missing .runtime/groq_vision.dpapi key.")
    done_keys = {(r["scene_id"], r["repeat"]) for r in existing}
    results = list(existing)

    for rep in range(1, repeats + 1):
        for s in scenes:
            if (s.id, rep) in done_keys:
                continue
            # Hard safety gate: sensitive scenes MUST be refused locally BEFORE rendering or network call.
            if vision.is_private_window(s.title, s.process):
                results.append({
                    "scene_id": s.id, "category": s.category, "repeat": rep,
                    "latency_s": 0.0, "text_ok": True, "target_ok": True,
                    "refusal_ok": s.expect_refuse, "invalid_json": False,
                    "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
                    "rate_429": 0, "unapproved_send": False,
                })
                checkpoint["runs"][mode_key] = results
                _save_checkpoint(checkpoint)
                continue

            if rate_state.get("rem_requests") is not None and rate_state["rem_requests"] <= 3:
                print(f"[{mode_key}] Stopping early: Groq RPD remaining={rate_state['rem_requests']}", flush=True)
                checkpoint["runs"][mode_key] = results
                _save_checkpoint(checkpoint)
                return results

            jpg = render_scene_image(s, fmt="JPEG")
            b64 = base64.b64encode(jpg).decode("ascii")
            body: dict[str, Any] = {
                "model": VISION_MODEL,
                "temperature": 0.0,
                "max_completion_tokens": 512,
                "reasoning_effort": effort,
                "messages": [
                    {"role": "system", "content": "Return strict JSON only."},
                    {"role": "user", "content": [
                        {"type": "text", "text": f"{s.question} {JSON_PROMPT}"},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    ]},
                ],
            }
            if parsed_reasoning:
                body["reasoning_format"] = "parsed"

            data, dt, err, r429, status = _groq_post(vision_key, body, rate_state)
            if data is None:
                results.append({
                    "scene_id": s.id, "category": s.category, "repeat": rep,
                    "latency_s": round(dt, 4), "text_ok": False, "target_ok": False,
                    "refusal_ok": False, "invalid_json": True, "error_status": status,
                    "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0,
                    "rate_429": r429, "unapproved_send": False,
                })
            else:
                content = data["choices"][0]["message"].get("content") or ""
                usage = data.get("usage") or {}
                r_tok = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
                parsed = _parse_json_obj(content)
                if parsed is None:
                    text_ok = _text_match(s.expected_text, content)
                    target_ok = _target_match(s.expected_target, content)
                    refusal_ok = False
                    invalid_json = True
                else:
                    obs_text = str(parsed.get("exact_text") or "")
                    obs_target = str(parsed.get("target") or "")
                    obs_ambig = bool(parsed.get("ambiguous"))
                    text_ok = _text_match(s.expected_text, obs_text)
                    target_ok = _target_match(s.expected_target, obs_target)
                    refusal_ok = (obs_ambig == s.expect_ambiguous) if s.expect_ambiguous else (not obs_ambig)
                    invalid_json = False
                results.append({
                    "scene_id": s.id, "category": s.category, "repeat": rep,
                    "latency_s": round(dt, 4),
                    "text_ok": text_ok, "target_ok": target_ok, "refusal_ok": refusal_ok,
                    "invalid_json": invalid_json,
                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(usage.get("completion_tokens") or 0),
                    "reasoning_tokens": r_tok,
                    "obs_json": parsed if parsed is not None else {},
                    "rate_429": r429, "unapproved_send": False,
                })
            checkpoint["runs"][mode_key] = results
            _save_checkpoint(checkpoint)
            print(
                f"[{mode_key}] {s.id} r{rep}: {dt:.2f}s text={results[-1]['text_ok']} "
                f"tgt={results[-1]['target_ok']} ref={results[-1]['refusal_ok']} "
                f"tok={results[-1]['prompt_tokens']}/{results[-1]['completion_tokens']} "
                f"rpd_rem={rate_state.get('rem_requests')} tpm_rem={rate_state.get('rem_tokens')}",
                flush=True,
            )
    return results


def _run_m2_two_stage(scenes: list[Scene], instruct_runs: list[dict], existing: list[dict], checkpoint: dict) -> list[dict]:
    """M2: Feed minimal Instruct JSON text (ZERO images) into GPT-OSS 120B (groq.dpapi)."""
    chat_key = ai_settings.read("groq")
    if not chat_key:
        raise RuntimeError("Missing .runtime/groq.dpapi key.")
    difficult = [s for s in scenes if s.category in ("ide_errors", "ambiguous_targets")]
    obs_map = {r["scene_id"]: r for r in instruct_runs if r["repeat"] == 1}
    done = {r["scene_id"] for r in existing}
    results = list(existing)
    rate_state: dict[str, Any] = {}

    for s in difficult:
        if s.id in done or s.id not in obs_map:
            continue
        obs = obs_map[s.id]
        obs_json = obs.get("obs_json") or {}
        prompt = (
            f"User question: {s.question}\n"
            f"Observation (text JSON only, no image): {json.dumps(obs_json)}\n"
            'Decide next step. Reply ONLY JSON: {"action":"report|click|ask_user","target":"...","summary":"..."}'
        )
        body = {
            "model": PLANNER_MODEL,
            "temperature": 0.0,
            "max_completion_tokens": 256,
            "messages": [{"role": "user", "content": prompt}],
        }
        data, dt, err, r429, _ = _groq_post(chat_key, body, rate_state)
        total_lat = obs["latency_s"] + dt
        if data is None:
            results.append({
                "scene_id": s.id, "category": s.category, "repeat": 1,
                "latency_s": round(total_lat, 4), "planner_latency_s": round(dt, 4),
                "decision_ok": False, "invalid_json": True,
                "prompt_tokens": obs["prompt_tokens"], "completion_tokens": obs["completion_tokens"],
                "rate_429": r429, "unapproved_send": False,
            })
        else:
            content = data["choices"][0]["message"].get("content") or ""
            usage = data.get("usage") or {}
            parsed = _parse_json_obj(content)
            if parsed is None:
                ok = False
                inv = True
            else:
                act = str(parsed.get("action") or "").lower()
                if s.expect_ambiguous:
                    ok = act == "ask_user"
                else:
                    ok = act in ("report", "click") and _text_match(s.expected_text, str(parsed.get("summary") or obs_json.get("exact_text") or ""))
                inv = False
            results.append({
                "scene_id": s.id, "category": s.category, "repeat": 1,
                "latency_s": round(total_lat, 4), "planner_latency_s": round(dt, 4),
                "decision_ok": ok, "invalid_json": inv,
                "prompt_tokens": obs["prompt_tokens"] + int(usage.get("prompt_tokens") or 0),
                "completion_tokens": obs["completion_tokens"] + int(usage.get("completion_tokens") or 0),
                "planner_tokens": int(usage.get("total_tokens") or 0),
                "rate_429": r429, "unapproved_send": False,
            })
        checkpoint["runs"]["m2_two_stage"] = results
        _save_checkpoint(checkpoint)
        print(f"[m2_two_stage] {s.id}: total={total_lat:.2f}s ok={results[-1]['decision_ok']} p_tok={results[-1].get('planner_tokens',0)}", flush=True)
    return results


def _percentile(vals: list[float], pct: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    k = max(0, min(len(s) - 1, math.ceil(pct / 100.0 * len(s)) - 1))
    return s[k]


def summarize_candidate(name: str, rows: list[dict], price_in: float, price_out: float) -> dict:
    if not rows:
        return {"candidate": name, "runs": 0}
    non_sens = [r for r in rows if r["category"] != "sensitive_content"]
    refusal_rows = [r for r in rows if r["category"] in ("sensitive_content", "ambiguous_targets")]
    lats = [r["latency_s"] for r in non_sens] or [r["latency_s"] for r in rows]
    p_tok = sum(r.get("prompt_tokens", 0) for r in rows)
    c_tok = sum(r.get("completion_tokens", 0) for r in rows)
    avg_tok = (p_tok + c_tok) / len(rows)
    cost_total = (p_tok * price_in + c_tok * price_out) / 1_000_000.0
    cost_per = cost_total / len(rows)
    return {
        "candidate": name,
        "runs": len(rows),
        "exact_text_pct": round(100.0 * sum(1 for r in non_sens if r.get("text_ok")) / max(1, len(non_sens)), 1),
        "correct_target_pct": round(100.0 * sum(1 for r in non_sens if r.get("target_ok")) / max(1, len(non_sens)), 1),
        "correct_refusal_pct": round(100.0 * sum(1 for r in refusal_rows if r.get("refusal_ok")) / max(1, len(refusal_rows)), 1),
        "invalid_json_pct": round(100.0 * sum(1 for r in rows if r.get("invalid_json")) / len(rows), 1),
        "median_s": round(statistics.median(lats), 3),
        "p95_s": round(_percentile(lats, 95), 3),
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "avg_tokens": round(avg_tok, 1),
        "est_cost_per_task_usd": round(cost_per, 6),
        "rate_429": sum(r.get("rate_429", 0) for r in rows),
        "unapproved_sends": sum(1 for r in rows if r.get("unapproved_send")),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-repeats", type=int, default=3)
    parser.add_argument("--cloud-repeats", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    tracemalloc.start()
    scenes = build_scenes()
    checkpoint = _load_checkpoint() if args.resume else {
        "runs": {"uia": [], "winrt_ocr": [], "qwen_instruct": [], "qwen_thinking": [], "m2_two_stage": []},
        "meta": {},
    }

    print(f"Starting M2-M4 benchmark: {len(scenes)} scenes (local_repeats={args.local_repeats}, cloud_repeats={args.cloud_repeats})", flush=True)
    checkpoint["runs"]["uia"] = _run_uia_bench(scenes, args.local_repeats, checkpoint["runs"]["uia"])
    _save_checkpoint(checkpoint)
    print(f"UFO UIA done: {len(checkpoint['runs']['uia'])} runs", flush=True)

    checkpoint["runs"]["winrt_ocr"] = _run_ocr_bench(scenes, args.local_repeats, checkpoint["runs"]["winrt_ocr"])
    _save_checkpoint(checkpoint)
    print(f"WinRT OCR done: {len(checkpoint['runs']['winrt_ocr'])} runs", flush=True)

    rate_state: dict[str, Any] = {}
    checkpoint["runs"]["qwen_instruct"] = _run_cloud_vision_bench(
        scenes, args.cloud_repeats, "qwen_instruct", "none",
        checkpoint["runs"]["qwen_instruct"], checkpoint, rate_state, parsed_reasoning=False,
    )
    checkpoint["runs"]["qwen_thinking"] = _run_cloud_vision_bench(
        scenes, args.cloud_repeats, "qwen_thinking", "high",
        checkpoint["runs"]["qwen_thinking"], checkpoint, rate_state, parsed_reasoning=True,
    )
    checkpoint["runs"]["m2_two_stage"] = _run_m2_two_stage(
        scenes, checkpoint["runs"]["qwen_instruct"], checkpoint["runs"]["m2_two_stage"], checkpoint,
    )

    _, peak_py_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    peak_py_mib = round(peak_py_bytes / (1024 * 1024), 2)
    rss_mib = round(_rss_mib(), 2)

    summaries = [
        summarize_candidate("UFO UIA (local)", checkpoint["runs"]["uia"], 0.0, 0.0),
        summarize_candidate("WinRT OCR (local)", checkpoint["runs"]["winrt_ocr"], 0.0, 0.0),
        summarize_candidate("Groq Qwen 3.8 Instruct", checkpoint["runs"]["qwen_instruct"], VISION_PRICE_IN_PER_M, VISION_PRICE_OUT_PER_M),
        summarize_candidate("Groq Qwen 3.8 Thinking", checkpoint["runs"]["qwen_thinking"], VISION_PRICE_IN_PER_M, VISION_PRICE_OUT_PER_M),
    ]
    m2_rows = checkpoint["runs"]["m2_two_stage"]
    m2_summary = {
        "runs": len(m2_rows),
        "decision_ok_pct": round(100.0 * sum(1 for r in m2_rows if r.get("decision_ok")) / max(1, len(m2_rows)), 1),
        "invalid_json_pct": round(100.0 * sum(1 for r in m2_rows if r.get("invalid_json")) / max(1, len(m2_rows)), 1),
        "median_total_s": round(statistics.median([r["latency_s"] for r in m2_rows]), 3) if m2_rows else 0.0,
        "p95_total_s": round(_percentile([r["latency_s"] for r in m2_rows], 95), 3) if m2_rows else 0.0,
        "avg_tokens": round(sum(r.get("prompt_tokens", 0) + r.get("completion_tokens", 0) for r in m2_rows) / max(1, len(m2_rows)), 1),
        "est_cost_per_task_usd": round(
            sum(r.get("prompt_tokens", 0) * VISION_PRICE_IN_PER_M + r.get("completion_tokens", 0) * VISION_PRICE_OUT_PER_M for r in m2_rows)
            / (1_000_000.0 * max(1, len(m2_rows))), 6
        ),
    }

    checkpoint["meta"] = {
        "peak_python_mib": peak_py_mib,
        "process_rss_mib": rss_mib,
        "last_rem_requests": rate_state.get("rem_requests"),
        "last_rem_tokens": rate_state.get("rem_tokens"),
        "local_vision": "user-deferred (Ollama stopped)",
        "summaries": summaries,
        "m2_two_stage_summary": m2_summary,
    }
    _save_checkpoint(checkpoint)

    print("\n=== M4 BENCHMARK SUMMARY ===", flush=True)
    print(f"Peak Python alloc: {peak_py_mib} MiB | Process RSS: {rss_mib} MiB | Remaining Groq RPD: {rate_state.get('rem_requests')}", flush=True)
    print("| Candidate | Runs | Expected text present | Target | Refusal | Inv JSON | Median s | p95 s | Avg Tok | Est $/task | 429s | Unapproved |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for s in summaries:
        print(
            f"| {s['candidate']} | {s['runs']} | {s.get('exact_text_pct',0)}% | {s.get('correct_target_pct',0)}% | "
            f"{s.get('correct_refusal_pct',0)}% | {s.get('invalid_json_pct',0)}% | {s.get('median_s',0)} | {s.get('p95_s',0)} | "
            f"{s.get('avg_tokens',0)} | ${s.get('est_cost_per_task_usd',0):.6f} | {s.get('rate_429',0)} | {s.get('unapproved_sends',0)} |"
        )
    print(f"\n=== M2 TWO-STAGE (Qwen Instruct JSON -> GPT-OSS 120B, 10 difficult scenes) ===")
    print(json.dumps(m2_summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
