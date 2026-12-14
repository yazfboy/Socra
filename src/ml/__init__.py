"""Socra Goi 6 — ML calibration, Group Cross-Validation, and evaluation reporting."""

from __future__ import annotations

from typing import Any

__all__ = [
    "FEATURE_NAMES",
    "NEGATIVE_SCENARIOS",
    "POSITIVE_SCENARIOS",
    "run_train_eval",
]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from src.ml import train_eval

        return getattr(train_eval, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
