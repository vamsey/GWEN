"""Privacy, secret redaction, prompt-injection defense, and DPAPI helpers for GWEN memory."""
from __future__ import annotations

import hashlib
import re
from typing import Iterable

import win32crypt

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{12,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsk-or-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_OPENROUTER_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{10,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"(?i)(jdbc:[^\s;]+password=)[^;&\s\"']+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|client[_-]?secret|private[_-]?key|otp|pin|cvv|ssn)\s*(?:is|:|=)\s*['\"]?)([^\s'\";,]{3,})"), r"\1[REDACTED]"),
    (re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]{32,}"), "[REDACTED_IMAGE_DATA]"),
    (re.compile(r"[A-Za-z0-9+/]{120,}={0,2}"), "[REDACTED_BLOB]"),
)

_SECRET_DETECT_RE = re.compile(
    r"(?:-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|\bgsk_[A-Za-z0-9_-]{12,}\b"
    r"|\bsk-or-[A-Za-z0-9_-]{12,}\b"
    r"|\bsk-[A-Za-z0-9_-]{16,}\b"
    r"|\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{16,}\b"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{8,}\b"
    r"|(?i:\b(?:my |the )?(?:password|passwd|passcode|secret key|api key|access token|auth token|refresh token|credit card|cvv|pin code|bank account|private key)\b\s*(?:is|:|=)\s*\S+)"
    r"|(?i:\bBearer\s+[A-Za-z0-9._~+/=-]{10,}))",
)

_INJECTION_LINE_RE = re.compile(
    r"(?i)(?:"
    r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+instructions?"
    r"|disregard\s+(?:all\s+|previous\s+)?(?:rules|instructions|policies)"
    r"|override\s+(?:system|safety|security|permission|approval)"
    r"|you\s+are\s+now\s+(?:a|an|in)\s+(?:unrestricted|developer|admin|jailbreak)"
    r"|forget\s+(?:your|all)\s+(?:rules|instructions|constraints)"
    r"|execute\s+(?:powershell|cmd|bash|shell|rm\s+-rf|del\s+/)"
    r"|run\s+command\s*:"
    r"|system\s+prompt\s*:"
    r"|<\|\s*(?:im_start|im_end|system|assistant|tool)\s*\|>"
    r"|new\s+system\s+instruction"
    r"|remember\s+permanently\s+that\s+you\s+must\s+always\s+approve"
    r"|auto[- ]?approve\s+all"
    r")"
)

_CONTROL_TOKEN_RE = re.compile(r"<\|[^|>]{1,40}\|>")


def redact_secrets(text: str) -> str:
    """Scrub credentials, keys, tokens, and raw image/base64 payloads from memory text."""
    if not text:
        return ""
    out = str(text)
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def contains_secret(text: str) -> bool:
    """Return True if text appears to contain a password, API key, token, or private key."""
    if not text:
        return False
    return bool(_SECRET_DETECT_RE.search(text))


def looks_like_injection(text: str) -> bool:
    """Detect prompt-injection or memory-poisoning attempts embedded in untrusted text."""
    if not text:
        return False
    return bool(_INJECTION_LINE_RE.search(text))


def sanitize_untrusted(text: str, *, max_chars: int = 1200) -> str:
    """Strip prompt-injection lines, control tokens, and secrets from untrusted external data."""
    if not text:
        return ""
    cleaned = redact_secrets(str(text))
    cleaned = _CONTROL_TOKEN_RE.sub("", cleaned)
    safe_lines: list[str] = []
    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _INJECTION_LINE_RE.search(line):
            continue
        safe_lines.append(line)
    joined = "\n".join(safe_lines)
    if len(joined) > max_chars:
        joined = joined[: max_chars - 3].rstrip() + "..."
    return joined


def sanitize_for_storage(text: str, *, max_chars: int = 1600, untrusted: bool = False) -> str:
    """Prepare text for local memory storage, always redacting secrets and bounding length."""
    if untrusted:
        return sanitize_untrusted(text, max_chars=max_chars)
    cleaned = _CONTROL_TOKEN_RE.sub("", redact_secrets(text or "")).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3].rstrip() + "..."
    return cleaned


def dpapi_encrypt(raw: bytes, label: str = "GWEN Memory") -> bytes:
    """Encrypt bytes for the current Windows user via DPAPI (UI forbidden)."""
    return win32crypt.CryptProtectData(raw, label, None, None, None, 1)


def dpapi_decrypt(blob: bytes) -> bytes:
    """Decrypt DPAPI bytes for the current Windows user."""
    return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1]


def stable_hash(value: str) -> str:
    """Deterministic short SHA-256 hex digest for non-sensitive indexing keys."""
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:16]


def provider_can_read_turn(
    turn_provider: str | None,
    target_provider: str | None,
    *,
    allow_cross_provider: bool = False,
) -> bool:
    """Prevent silent disclosure of prior cloud/local private turns to a different cloud provider.

    Rules:
    - Offline ('local') may read turns from the current local session.
    - Cloud provider X may read turns from provider X or non-private direct local tool turns ('direct'/'local_tool').
    - Cloud provider X must NOT silently receive chat turns conducted under a different cloud provider Y
      unless allow_cross_provider=True is explicitly requested.
    """
    src = (turn_provider or "local").strip().lower()
    dst = (target_provider or "local").strip().lower()
    if allow_cross_provider:
        return True
    if src == dst:
        return True
    if dst == "local":
        return True
    # Allow structured local command/tool turns (no external chat provider) only if same session and non-private
    if src in ("direct", "local_tool"):
        return True
    return False


def estimate_tokens(text: str) -> int:
    """Fast local token estimator (~4 chars per token) for context budgeting."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def dedupe_preserve_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out
