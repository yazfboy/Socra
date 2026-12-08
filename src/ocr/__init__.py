"""Socra - Gói 3: Handwritten Math OCR Module (Vision LLM + Image Preprocessing).

Uses lazy attribute loading (PEP 562) so running `python -m src.ocr.ocr_pipeline`
or `python -m src.ocr.eval_ocr` does not emit a `runpy` RuntimeWarning.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "extract_solution": ("src.ocr.ocr_pipeline", "extract_solution"),
    "PreprocessResult": ("src.ocr.preprocess", "PreprocessResult"),
    "detect_blur": ("src.ocr.preprocess", "detect_blur"),
    "preprocess_image": ("src.ocr.preprocess", "preprocess_image"),
    "check_latex_equivalence": ("src.ocr.sympy_validator", "check_latex_equivalence"),
    "validate_latex_sympy": ("src.ocr.sympy_validator", "validate_latex_sympy"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        module_name, attr_name = _EXPORTS[name]
        module = import_module(module_name)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
