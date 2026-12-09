"""Socra Goi 4: Backend Core (SQLite + Sanitizer + Scoring + 3-Tier LLM Engine)."""

from src.core.db import Database
from src.core.engine import (
    LLMGraderClient,
    SocraEngine,
    detect_math_fallacy,
    finish_session,
    start_session,
    submit_answer,
)
from src.core.sanitizer import (
    anonymize_pii,
    detect_prompt_injection,
    sanitize_input,
    wrap_untrusted_input,
)
from src.core.scoring import (
    classify_level,
    compute_final_score,
    should_trigger_tier3,
)

__all__ = [
    "Database",
    "LLMGraderClient",
    "SocraEngine",
    "anonymize_pii",
    "classify_level",
    "compute_final_score",
    "detect_math_fallacy",
    "detect_prompt_injection",
    "finish_session",
    "sanitize_input",
    "should_trigger_tier3",
    "start_session",
    "submit_answer",
    "wrap_untrusted_input",
]
