"""Kiểm tra PROMPT_CALCULUS không làm rò rỉ biểu thức cụ thể từ 8 đề Giải tích 1."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.ocr.eval_ocr import normalize_latex
from src.ocr.ocr_pipeline import PROMPT_CALCULUS

PROBLEMS_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "problems" / "problems_calculus.json"
)
_INLINE_MATH_RE = re.compile(r"\$([^$]+)\$")


def _extract_latex_snippets(text: str) -> list[str]:
    """Trích các đoạn LaTeX trong $...$; nếu không có $...$ thì lấy nguyên chuỗi."""
    matches = _INLINE_MATH_RE.findall(text)
    return matches if matches else [text]


@pytest.mark.skipif(not PROBLEMS_PATH.is_file(), reason="Khong co data/problems/problems_calculus.json tren may local")
def test_prompt_calculus_does_not_leak_problem_latex() -> None:
    """Không chuỗi >= 8 ký tự hoặc đoạn >= 20 ký tự nào của 8 đề xuất hiện trong PROMPT_CALCULUS."""
    with open(PROBLEMS_PATH, encoding="utf-8") as f:
        problems = json.load(f)["problems"]

    norm_prompt = normalize_latex(PROMPT_CALCULUS)
    candidate_strings: list[tuple[str, str]] = []

    for prob in problems:
        pid = prob["problem_id"]
        for sn in _extract_latex_snippets(prob["prompt_latex"]):
            candidate_strings.append((f"{pid}:prompt", normalize_latex(sn)))
        for idx, step in enumerate(prob["solution_steps_latex"], start=1):
            for sn in _extract_latex_snippets(step):
                candidate_strings.append((f"{pid}:step{idx}", normalize_latex(sn)))
        candidate_strings.append(
            (f"{pid}:ans", normalize_latex(prob["expected_answer_latex"]))
        )

    for loc, norm_expr in candidate_strings:
        if len(norm_expr) >= 8:
            assert norm_expr not in norm_prompt, (
                f"Rò rỉ chuỗi >= 8 ký tự từ {loc}: {norm_expr}"
            )
        if len(norm_expr) >= 20:
            for start in range(0, len(norm_expr) - 19):
                chunk = norm_expr[start : start + 20]
                assert chunk not in norm_prompt, (
                    f"Rò rỉ đoạn 20 ký tự từ {loc}: {chunk}"
                )
