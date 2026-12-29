"""Live per-model usage and remaining-quota tracker for GWEN's Antigravity-style UX.

Tracks real provider rate limits and credit usage without storing any API keys or prompts:
- Groq (`groq`) & Groq Vision (`groq_vision`): passively captures `x-ratelimit-*` headers
  from every HTTP response (and supports an explicit user-triggered refresh).
- OpenRouter (`openrouter`): queries the free, zero-token `/api/v1/credits` and
  `/api/v1/auth/key` endpoints.
- DeepSeek Direct (`deepseek`): tracks session calls/tokens and configured key status.
- Offline Local Qwen (`local`): always unlimited on local CPU.

Persists non-secret numeric quota snapshots to `.runtime/model-usage.json`.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
import threading
import time
from typing import Any

import requests

import ai_settings
from app_registry import ROOT

USAGE_FILE = ROOT / ".runtime" / "model-usage.json"
_LOCK = threading.Lock()
_CACHE: dict[str, dict[str, Any]] | None = None


@dataclass(frozen=True)
class ModelUsageSnapshot:
    slot: str  # "groq" | "groq_vision" | "openrouter" | "deepseek" | "local"
    label: str
    configured: bool
    percent_remaining: float | None  # 0.0..100.0, or None when unknown/unbounded
    headline: str  # e.g. "36 / 100 reqs left" or "$4.82 left" or "Unlimited"
    detail: str  # e.g. "Resets in 14h 10m · 12 calls today"
    status: str  # "ok" | "warn" | "low" | "unconfigured" | "unlimited"


def _load_locked() -> dict[str, dict[str, Any]]:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    if USAGE_FILE.exists():
        try:
            raw = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _CACHE = {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
                return _CACHE
        except Exception:
            pass
    _CACHE = {}
    return _CACHE


def _save_locked(data: dict[str, dict[str, Any]]) -> None:
    try:
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = USAGE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=True), encoding="utf-8")
        tmp.replace(USAGE_FILE)
    except OSError:
        pass


def _to_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(float(str(val).strip()))
    except (ValueError, TypeError):
        return None


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(str(val).strip())
    except (ValueError, TypeError):
        return None


def record_http_response(provider_slot: str, headers: Any, *, tokens: int = 0) -> None:
    """Passively record real rate-limit headers from any provider HTTP response (never logs secrets)."""
    if not provider_slot:
        return
    hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    now = time.time()
    with _LOCK:
        data = _load_locked()
        entry = dict(data.get(provider_slot) or {})
        entry["updated_at"] = now
        entry["session_calls"] = int(entry.get("session_calls", 0)) + 1
        if tokens > 0:
            entry["session_tokens"] = int(entry.get("session_tokens", 0)) + int(tokens)
        lim_req = _to_int(hdrs.get("x-ratelimit-limit-requests"))
        rem_req = _to_int(hdrs.get("x-ratelimit-remaining-requests"))
        rst_req = hdrs.get("x-ratelimit-reset-requests")
        lim_tok = _to_int(hdrs.get("x-ratelimit-limit-tokens"))
        rem_tok = _to_int(hdrs.get("x-ratelimit-remaining-tokens"))
        if lim_req is not None:
            entry["limit_requests"] = lim_req
        if rem_req is not None:
            entry["remaining_requests"] = rem_req
        if rst_req:
            entry["reset_requests"] = rst_req[:32]
        if lim_tok is not None:
            entry["limit_tokens"] = lim_tok
        if rem_tok is not None:
            entry["remaining_tokens"] = rem_tok
        data[provider_slot] = entry
        _save_locked(data)


def refresh_openrouter(*, timeout: float = 6.0) -> None:
    """Query OpenRouter's free, zero-token /credits and /auth/key endpoints."""
    if not ai_settings.key_path("openrouter").exists():
        return
    try:
        key = ai_settings.read("openrouter")
    except Exception:
        return
    if not key:
        return
    headers = {"Authorization": f"Bearer {key}"}
    entry_updates: dict[str, Any] = {"updated_at": time.time()}
    try:
        r = requests.get("https://openrouter.ai/api/v1/credits", headers=headers, timeout=timeout)
        if r.status_code == 200:
            d = (r.json() or {}).get("data") or {}
            tc = _to_float(d.get("total_credits"))
            tu = _to_float(d.get("total_usage"))
            if tc is not None:
                entry_updates["total_credits"] = tc
            if tu is not None:
                entry_updates["total_usage"] = tu
    except Exception:
        pass
    try:
        r2 = requests.get("https://openrouter.ai/api/v1/auth/key", headers=headers, timeout=timeout)
        if r2.status_code == 200:
            d2 = (r2.json() or {}).get("data") or {}
            for src, dst in (
                ("limit", "credit_limit"),
                ("limit_remaining", "credit_remaining"),
                ("usage", "total_usage"),
                ("usage_daily", "usage_daily"),
                ("usage_weekly", "usage_weekly"),
            ):
                val = _to_float(d2.get(src))
                if val is not None:
                    entry_updates[dst] = val
            if "is_free_tier" in d2:
                entry_updates["is_free_tier"] = bool(d2.get("is_free_tier"))
    except Exception:
        pass
    if len(entry_updates) > 1:
        with _LOCK:
            data = _load_locked()
            cur = dict(data.get("openrouter") or {})
            cur.update(entry_updates)
            data["openrouter"] = cur
            _save_locked(data)


def refresh_groq_slot(slot: str, *, timeout: float = 8.0) -> None:
    """Explicit user-triggered lightweight rate-limit check for groq or groq_vision."""
    if not ai_settings.key_path(slot).exists():
        return
    try:
        key = ai_settings.read(slot)
    except Exception:
        return
    if not key:
        return
    if slot == ai_settings.VISION_KEY:
        _, model_id, base_url, _ = ai_settings.VISION_MODELS["groq"]
    elif slot in ai_settings.PROVIDERS:
        _, model_id, base_url, _ = ai_settings.PROVIDERS[slot]
    else:
        return
    try:
        resp = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": model_id, "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1},
            timeout=timeout,
            allow_redirects=False,
        )
        record_http_response(slot, resp.headers)
        try:
            resp.close()
        except Exception:
            pass
    except Exception as exc:
        logging.debug("Quota check for %s skipped (%s)", slot, type(exc).__name__)


def refresh_all(*, probe_groq: bool = False) -> list[ModelUsageSnapshot]:
    """Refresh live quotas safely (OpenRouter free endpoints always; Groq probe only when requested)."""
    refresh_openrouter()
    if probe_groq:
        for slot in ("groq", ai_settings.VISION_KEY):
            # Avoid burning a Groq request if we already captured fresh headers in the last 90 seconds
            with _LOCK:
                entry = _load_locked().get(slot) or {}
                age = time.time() - float(entry.get("updated_at", 0.0) or 0.0)
                has_hdr = entry.get("remaining_requests") is not None
            if not has_hdr or age > 90.0:
                refresh_groq_slot(slot)
    return get_snapshots()


def _age_label(ts: float | None) -> str:
    if not ts:
        return ""
    mins = int(max(0, time.time() - ts) // 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins}m ago"
    hrs = mins // 60
    return f"{hrs}h ago"


def _status_from_pct(pct: float | None) -> str:
    if pct is None:
        return "ok"
    if pct <= 15.0:
        return "low"
    if pct <= 35.0:
        return "warn"
    return "ok"


def get_snapshots() -> list[ModelUsageSnapshot]:
    """Return ordered ModelUsageSnapshot cards for all configured GWEN models."""
    with _LOCK:
        data = {k: dict(v) for k, v in _load_locked().items()}

    out: list[ModelUsageSnapshot] = []

    # 1. Groq GPT-OSS 120B (Chat & Reasoning)
    groq_cfg = ai_settings.key_path("groq").exists()
    g = data.get("groq") or {}
    if not groq_cfg:
        out.append(ModelUsageSnapshot("groq", "Groq GPT-OSS 120B", False, 0.0, "Key not set", "Add key in Model menu", "unconfigured"))
    elif g.get("limit_requests") is not None and g.get("remaining_requests") is not None:
        lim, rem = int(g["limit_requests"]), int(g["remaining_requests"])
        pct = max(0.0, min(100.0, 100.0 * rem / max(1, lim)))
        rst = g.get("reset_requests") or ""
        det_parts = []
        if rst:
            det_parts.append(f"Resets {rst}")
        if g.get("remaining_tokens") is not None and g.get("limit_tokens"):
            det_parts.append(f"TPM {int(g['remaining_tokens'])}/{int(g['limit_tokens'])}")
        age = _age_label(g.get("updated_at"))
        if age:
            det_parts.append(age)
        out.append(ModelUsageSnapshot("groq", "Groq GPT-OSS 120B", True, pct, f"{rem} / {lim} reqs left", " · ".join(det_parts) or "Live quota", _status_from_pct(pct)))
    else:
        calls = int(g.get("session_calls", 0))
        out.append(ModelUsageSnapshot("groq", "Groq GPT-OSS 120B", True, None, "Key saved · click Refresh", f"{calls} calls recorded" if calls else "100 RPD free tier", "ok"))

    # 2. Groq Qwen 3.8 27B Vision
    vis_slot = ai_settings.VISION_KEY
    vis_cfg = ai_settings.key_path(vis_slot).exists()
    gv = data.get(vis_slot) or {}
    vis_label = ai_settings.VISION_MODELS["groq"][0]
    if not vis_cfg:
        out.append(ModelUsageSnapshot(vis_slot, vis_label, False, 0.0, "Key not set", "Separate Groq vision slot", "unconfigured"))
    elif gv.get("limit_requests") is not None and gv.get("remaining_requests") is not None:
        lim, rem = int(gv["limit_requests"]), int(gv["remaining_requests"])
        pct = max(0.0, min(100.0, 100.0 * rem / max(1, lim)))
        rst = gv.get("reset_requests") or ""
        det = f"Resets {rst}" if rst else "Live vision quota"
        age = _age_label(gv.get("updated_at"))
        if age:
            det += f" · {age}"
        out.append(ModelUsageSnapshot(vis_slot, vis_label, True, pct, f"{rem} / {lim} reqs left", det, _status_from_pct(pct)))
    else:
        out.append(ModelUsageSnapshot(vis_slot, vis_label, True, None, "Key saved · Ready", "Pre-capture approval only", "ok"))

    # 3. OpenRouter DeepSeek V4.1 Flash
    or_cfg = ai_settings.key_path("openrouter").exists()
    o = data.get("openrouter") or {}
    if not or_cfg:
        out.append(ModelUsageSnapshot("openrouter", "OpenRouter DeepSeek V4.1", False, 0.0, "Key not set", "Fallback & autonomous tier", "unconfigured"))
    else:
        lim_c = _to_float(o.get("credit_limit"))
        rem_c = _to_float(o.get("credit_remaining"))
        tot_c = _to_float(o.get("total_credits"))
        tot_u = _to_float(o.get("total_usage"))
        day_u = _to_float(o.get("usage_daily"))
        if lim_c is not None and lim_c > 0 and rem_c is not None:
            pct = max(0.0, min(100.0, 100.0 * rem_c / lim_c))
            head = f"${rem_c:.3f} / ${lim_c:.2f} left"
        elif tot_c is not None and tot_c > 0 and tot_u is not None:
            rem_bal = max(0.0, tot_c - tot_u)
            pct = max(0.0, min(100.0, 100.0 * rem_bal / tot_c))
            head = f"${rem_bal:.3f} / ${tot_c:.2f} left"
        elif tot_u is not None:
            pct = None
            head = f"Used ${tot_u:.4f} total"
        else:
            pct = None
            head = "Key saved · click Refresh"
        det_parts = []
        if day_u is not None:
            det_parts.append(f"Today ${day_u:.4f}")
        if o.get("is_free_tier"):
            det_parts.append("Free/PayG tier")
        age = _age_label(o.get("updated_at"))
        if age:
            det_parts.append(age)
        out.append(ModelUsageSnapshot("openrouter", "OpenRouter DeepSeek V4.1", True, pct, head, " · ".join(det_parts) or "Live OpenRouter credits", _status_from_pct(pct)))

    # 4. DeepSeek Direct (show compactly if configured)
    ds_cfg = ai_settings.key_path("deepseek").exists()
    if ds_cfg:
        ds = data.get("deepseek") or {}
        calls = int(ds.get("session_calls", 0))
        out.append(ModelUsageSnapshot("deepseek", "DeepSeek Direct", True, None, "Key saved", f"{calls} calls tracked", "ok"))

    # 5. Offline Local Qwen
    out.append(ModelUsageSnapshot("local", "Offline Qwen (Local CPU)", True, 100.0, "Unlimited · 100%", "0.5B chat + 1.5B planner · Local", "unlimited"))
    return out
