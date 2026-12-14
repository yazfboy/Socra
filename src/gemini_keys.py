"""Shared Gemini API key pool, rotation on quota/429 errors, and secret scrubbing.

Supports both singular (`GEMINI_API_KEY`, `GOOGLE_API_KEY`) and plural
(`GEMINI_API_KEYS`) environment variables without ever printing or logging raw keys.
"""

from __future__ import annotations

import json
import os
import re
import threading
from typing import Callable, Optional, TypeVar

T = TypeVar("T")

_LOCK = threading.Lock()
_ACTIVE_KEY_INDEX = 0

_PLACEHOLDER_PREFIXES = ("your_", "placeholder", "replace_", "changeme")

# Patterns that may contain raw API keys if an upstream SDK embeds them in errors
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[REDACTED_KEY]"),
    (re.compile(r"sk-[0-9A-Za-z_\-]{16,}"), "[REDACTED_KEY]"),
    (re.compile(r"([?&]key=)[^&\s\"']+"), r"\1[REDACTED_KEY]"),
)


def _is_valid_key_value(value: str) -> bool:
    cleaned = value.strip().strip('"').strip("'")
    if not cleaned:
        return False
    low = cleaned.lower()
    if any(low.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
        return False
    return True


def parse_api_key_list(raw: Optional[str]) -> list[str]:
    """Parse one or more API keys from a string (single, comma/semicolon/newline, or JSON list)."""
    text = (raw or "").strip()
    if not text:
        return []

    candidates: list[str] = []
    if text.startswith("[") and text.endswith("]"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                candidates = [str(item) for item in parsed]
        except Exception:
            candidates = []

    if not candidates:
        candidates = re.split(r"[\s,;]+", text)

    seen: set[str] = set()
    result: list[str] = []
    for item in candidates:
        cleaned = item.strip().strip('"').strip("'")
        if _is_valid_key_value(cleaned) and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def get_gemini_api_keys() -> list[str]:
    """Return deduplicated Gemini API keys from GEMINI_API_KEY, GEMINI_API_KEYS, GOOGLE_API_KEY."""
    ordered: list[str] = []
    seen: set[str] = set()
    for var_name in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GOOGLE_API_KEY"):
        for key in parse_api_key_list(os.getenv(var_name)):
            if key not in seen:
                seen.add(key)
                ordered.append(key)
    return ordered


def has_gemini_api_key() -> bool:
    """Return True if at least one non-placeholder Gemini API key is configured."""
    return bool(get_gemini_api_keys())


def is_rotatable_gemini_error(exc: Exception) -> bool:
    """Return True if switching to a backup Gemini API key may resolve the error."""
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code in (429, 401, 403, 503):
        return True

    msg = str(exc or "").lower()
    if "404" in msg or "not_found" in msg or "not found" in msg:
        return False

    rotatable_tokens = (
        "429",
        "resource_exhausted",
        "resource exhausted",
        "quota",
        "rate limit",
        "rate_limit",
        "too many requests",
        "api_key_invalid",
        "api key not valid",
        "api key expired",
        "permission_denied",
        "unauthenticated",
        "401",
        "403",
        "503",
        "unavailable",
        "overloaded",
    )
    return any(tok in msg for tok in rotatable_tokens)


def scrub_secrets(text: str) -> str:
    """Mask any raw API key values or key-like tokens in error/log strings."""
    cleaned = str(text or "")
    for pattern, repl in _SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)

    # Also scrub any exact active key currently loaded in environment variables
    active_keys = get_gemini_api_keys()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if _is_valid_key_value(openai_key):
        active_keys.append(openai_key)
    for secret in active_keys:
        if len(secret) >= 8 and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED_KEY]")
    return cleaned


def reset_rotation_state() -> None:
    """Reset the module-level active key pointer (intended for unit tests)."""
    global _ACTIVE_KEY_INDEX
    with _LOCK:
        _ACTIVE_KEY_INDEX = 0


def call_with_gemini_key_rotation(
    caller: Callable[[str], T],
    keys: Optional[list[str]] = None,
) -> T:
    """Invoke `caller(api_key)` rotating across configured Gemini keys on 429/quota errors."""
    global _ACTIVE_KEY_INDEX
    key_pool = list(keys) if keys is not None else get_gemini_api_keys()
    if not key_pool:
        raise EnvironmentError(
            "Missing GEMINI_API_KEY / GEMINI_API_KEYS (or GOOGLE_API_KEY) environment variable."
        )

    n = len(key_pool)
    with _LOCK:
        start_idx = _ACTIVE_KEY_INDEX % n

    last_exc: Optional[Exception] = None
    for offset in range(n):
        idx = (start_idx + offset) % n
        api_key = key_pool[idx]
        try:
            result = caller(api_key)
            with _LOCK:
                _ACTIVE_KEY_INDEX = idx
            return result
        except Exception as exc:
            last_exc = exc
            if offset < n - 1 and is_rotatable_gemini_error(exc):
                with _LOCK:
                    _ACTIVE_KEY_INDEX = (idx + 1) % n
                continue
            raise

    assert last_exc is not None
    raise last_exc
