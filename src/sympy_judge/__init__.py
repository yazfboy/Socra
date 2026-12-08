"""Socra Goi 2: Safe LaTeX parser, SymPy math judge, and variant generator."""

from .judge import verify_answer
from .safe_parser import DNE, LatexParseError, parse_latex_safe
from .variant_gen import generate_variant, instantiate_template

__all__ = [
    "DNE",
    "LatexParseError",
    "parse_latex_safe",
    "verify_answer",
    "generate_variant",
    "instantiate_template",
]
