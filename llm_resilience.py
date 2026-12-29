"""Resilient HTTP retry/backoff (429/503) and user-approved cloud provider fallback.

Shared by general_reasoner.py and jarvis_tools/cloud.py so transient Groq/OpenRouter
rate limits recover automatically with bounded jittered backoff, and any cross-provider
fallback requires explicit user approval (never silent switching or persisting mode change).
"""
from __future__ import annotations

import logging
import random
import time
from typing import Any, Callable

import requests

import ai_settings
import model_usage
import run_scope
from safety_guard import RequiredReview


class RateLimitError(RuntimeError):
    """Raised when HTTP 429 retries are exhausted for a cloud provider."""

    def __init__(self, provider_id: str, retry_after: float | None = None) -> None:
        self.provider_id = provider_id
        self.retry_after = retry_after
        super().__init__(f"{provider_id} rate limit (HTTP 429) exhausted.")


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        val = float(str(header_value).strip())
        if val > 0:
            return min(3.0, max(0.5, val))
    except ValueError:
        pass
    return None


def _sleep_cancelable(seconds: float, cancel=None) -> bool:
    """Sleep up to `seconds`, returning True if cancelled before completion."""
    end = time.monotonic() + max(0.0, seconds)
    while True:
        rem = end - time.monotonic()
        if rem <= 0:
            return False
        chunk = min(0.25, rem)
        if cancel is not None:
            if cancel.is_set():
                return True
            if hasattr(cancel, "wait"):
                if cancel.wait(chunk):
                    return True
            else:
                time.sleep(chunk)
        else:
            time.sleep(chunk)
        scope = run_scope.current()
        if scope:
            scope.checkpoint()


def post_with_retry(
    url: str,
    *,
    json_body: dict[str, Any],
    headers: dict[str, str],
    timeout: tuple[float, float] | float = (6, 25),
    cancel=None,
    stream: bool = False,
    max_retries: int = 2,
    provider_id: str = "groq",
    base_delays: tuple[float, ...] = (0.8, 1.8),
) -> requests.Response:
    """POST with bounded exponential backoff + jitter on HTTP 429 / 503.

    Preserves `allow_redirects=False` and cooperative cancellation.
    """
    last_retry_after: float | None = None
    attempts = max(1, int(max_retries) + 1)
    for attempt in range(attempts):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Stopped.")
        scope = run_scope.current()
        if scope:
            scope.checkpoint()

        resp = requests.post(
            url,
            json=json_body,
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
            stream=stream,
        )
        try:
            model_usage.record_http_response(provider_id, resp.headers)
        except Exception:
            pass
        if resp.status_code not in (429, 503):
            return resp

        status = resp.status_code
        raw_retry_after = resp.headers.get("Retry-After")
        should_retry_hdr = str(resp.headers.get("x-should-retry", "")).strip().lower()
        retry_after = _parse_retry_after(raw_retry_after)
        last_retry_after = retry_after
        long_quota_wait = False
        if raw_retry_after:
            try:
                long_quota_wait = float(str(raw_retry_after).strip()) > 15.0
            except ValueError:
                pass
        try:
            resp.close()
        except Exception:
            pass

        if status == 429 and (should_retry_hdr == "false" or long_quota_wait):
            raise RateLimitError(provider_id, retry_after=last_retry_after)

        if attempt >= attempts - 1:
            if status == 429:
                raise RateLimitError(provider_id, retry_after=last_retry_after)
            resp.raise_for_status()

        base = retry_after if retry_after is not None else base_delays[min(attempt, len(base_delays) - 1)]
        jitter = random.uniform(0.1, 0.5)
        delay = min(8.5, base + jitter)
        logging.info(
            "Provider %s returned HTTP %s; backing off %.2fs (attempt %d/%d)",
            provider_id,
            status,
            delay,
            attempt + 1,
            attempts - 1,
        )
        if _sleep_cancelable(delay, cancel=cancel):
            raise InterruptedError("Stopped.")

    raise RateLimitError(provider_id, retry_after=last_retry_after)


def approved_turn_target(provider: str):
    """Reuse only the provider consent granted in this bound run, never its key."""
    scope = run_scope.current()
    if provider != "groq" or not scope or scope.fallback_provider != "openrouter":
        return None
    pid = scope.fallback_provider
    _, model, url, _ = ai_settings.PROVIDERS[pid]
    key = ai_settings.read(pid)
    if not key:
        raise RuntimeError("Approved fallback unavailable.")
    return pid, model, url, key


def resolve_approved_fallback(
    failed_provider: str,
    *,
    approve: Callable[[Any], bool] | None = None,
) -> tuple[str, str, str, str] | None:
    """Ask the user for explicit one-turn approval before falling back to OpenRouter.

    Never switches providers silently and never alters the user's saved default mode.
    Returns (provider_id, model_id, base_url, api_key) if approved, else None.
    """
    scope = run_scope.current()
    if scope and approve is None:
        approve = scope.fallback_approval
    if failed_provider != "groq" or approve is None:
        return None
    fallback_id = "openrouter"
    if fallback_id not in ai_settings.PROVIDERS:
        return None
    api_key = ai_settings.read(fallback_id)
    if not api_key:
        return None
    label, model_id, base_url, _ = ai_settings.PROVIDERS[fallback_id]
    review = RequiredReview(
        "provider_fallback",
        [
            "Groq is temporarily rate-limited (HTTP 429).",
            f"Use {label} for the remaining reasoning calls in this turn? Your default provider stays Groq.",
        ],
    )
    try:
        if not approve(review):
            return None
    except Exception:
        return None
    if scope:
        scope.fallback_provider = fallback_id
    return fallback_id, model_id, base_url, api_key
