"""Unit test cho pipeline OCR src.ocr.ocr_pipeline (không gọi API thật)."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.ocr import ocr_pipeline

REQUIRED_SCHEMA_KEYS = {
    "steps",
    "final_answer_latex",
    "needs_manual_confirm",
    "sympy_unparseable",
    "error_flags",
}


def _create_sample_image(path: Path, blurry: bool = False) -> Path:
    """Tạo ảnh tạm rõ nét hoặc bị làm mờ mạnh để kiểm thử pipeline."""
    img = np.full((600, 800, 3), 255, dtype=np.uint8)
    lines = [
        "int x dx = x^2 / 2 + C",
        "det(A) = a*d - b*c != 0",
        "lim_{x -> 0} sin(x)/x = 1",
        "dy/dx = 2x + 3y",
    ]
    for idx, text in enumerate(lines):
        cv2.putText(
            img,
            text,
            (50, 110 + idx * 110),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.1,
            (10, 10, 10),
            2,
            cv2.LINE_AA,
        )
    if blurry:
        img = cv2.GaussianBlur(img, (45, 45), sigmaX=15.0)
    cv2.imwrite(str(path), img)
    return path


def test_invalid_subject_raises_value_error(tmp_path: Path) -> None:
    """Subject không hợp lệ phải raise ValueError."""
    img_path = _create_sample_image(tmp_path / "sample.jpg")
    with pytest.raises(ValueError):
        ocr_pipeline.extract_solution(str(img_path), "physics")


def test_parse_json_inside_markdown_fence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LLM trả JSON bọc trong ```json fence vẫn phải parse thành công."""
    img_path = _create_sample_image(tmp_path / "sharp.jpg")
    payload = {
        "steps": [
            {"step_no": 1, "text": "Tính đạo hàm", "latex": "2x", "confidence": 0.9}
        ],
        "final_answer_latex": "2x",
        "needs_manual_confirm": False,
        "sympy_unparseable": True,
        "error_flags": [],
    }
    fenced_response = f"```json\n{json.dumps(payload, ensure_ascii=False)}\n```"

    monkeypatch.setattr(
        ocr_pipeline, "call_vision_llm", lambda *_args, **_kwargs: fenced_response
    )

    result = ocr_pipeline.extract_solution(str(img_path), "calculus")
    assert REQUIRED_SCHEMA_KEYS.issubset(result.keys())
    assert len(result["steps"]) == 1
    assert result["final_answer_latex"] == "2x"
    assert result["sympy_unparseable"] is False


def test_garbage_llm_output_sets_invalid_json_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LLM trả chuỗi rác phải trả đủ key schema và gắn cờ llm_invalid_json."""
    img_path = _create_sample_image(tmp_path / "sharp.jpg")
    monkeypatch.setattr(
        ocr_pipeline,
        "call_vision_llm",
        lambda *_args, **_kwargs: "Day khong phai JSON hop le!!!",
    )

    result = ocr_pipeline.extract_solution(str(img_path), "algebra")
    assert REQUIRED_SCHEMA_KEYS.issubset(result.keys())
    assert "llm_invalid_json" in result["error_flags"]
    assert result["steps"] == []
    assert result["sympy_unparseable"] is False


def test_blurry_image_sets_flag_and_manual_confirm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ảnh bị GaussianBlur mạnh phải có image_too_blurry và needs_manual_confirm=True."""
    blurry_path = _create_sample_image(tmp_path / "blurry.jpg", blurry=True)
    monkeypatch.setenv("OCR_MOCK", "1")

    result = ocr_pipeline.extract_solution(str(blurry_path), "calculus")
    assert "image_too_blurry" in result["error_flags"]
    assert result["needs_manual_confirm"] is True
    assert result["sympy_unparseable"] is False


def test_mock_mode_returns_full_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chế độ mock trả về kết quả đủ key schema."""
    img_path = _create_sample_image(tmp_path / "sharp.jpg")
    monkeypatch.setenv("OCR_MOCK", "1")

    result = ocr_pipeline.extract_solution(str(img_path), "algebra")
    assert REQUIRED_SCHEMA_KEYS.issubset(result.keys())
    assert len(result["steps"]) >= 2
    assert result["sympy_unparseable"] is False


def test_latex_commands_and_escapes_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chuỗi JSON chứa \\frac, \\begin{bmatrix}, \\neq, \\right sau parse vẫn giữ nguyên lệnh LaTeX."""
    img_path = _create_sample_image(tmp_path / "sharp.jpg")
    # Trường hợp 1: JSON chuẩn có \\frac, \\begin{bmatrix}, \\neq, \\right
    # Trường hợp 2: JSON bị LLM viết \ đơn (\f, \b, \t, \n, \r)
    raw_json = (
        r'{"steps": ['
        r'{"step_no": 1, "text": "Ma trận", '
        r'"latex": "\\frac{1}{2} \\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix} \\neq \\right)", '
        r'"confidence": 0.95}, '
        r'{"step_no": 2, "text": "Vá escape đơn", '
        r'"latex": "\frac{a}{b} \begin{bmatrix} \times \\end{bmatrix} \neq \right]", '
        r'"confidence": 0.90}'
        r'], "final_answer_latex": "\\frac{1}{2}"}'
    )
    monkeypatch.setattr(
        ocr_pipeline, "call_vision_llm", lambda *_args, **_kwargs: raw_json
    )

    result = ocr_pipeline.extract_solution(str(img_path), "algebra")
    latex_1 = result["steps"][0]["latex"]
    latex_2 = result["steps"][1]["latex"]

    for cmd in (r"\frac", r"\begin{bmatrix}", r"\neq", r"\right"):
        assert cmd in latex_1
        assert cmd in latex_2
    assert r"\times" in latex_2
    assert result["final_answer_latex"] == r"\frac{1}{2}"


def test_question_mark_overrides_llm_manual_confirm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LLM tự trả needs_manual_confirm=false nhưng có [?] thì kết quả vẫn là True."""
    img_path = _create_sample_image(tmp_path / "sharp.jpg")
    payload = {
        "steps": [
            {
                "step_no": 1,
                "text": "Đặt u = [?]",
                "latex": "u = [?]",
                "confidence": 0.95,
            }
        ],
        "final_answer_latex": "",
        "needs_manual_confirm": False,
        "sympy_unparseable": True,
        "error_flags": ["fake_flag"],
    }
    monkeypatch.setattr(
        ocr_pipeline,
        "call_vision_llm",
        lambda *_args, **_kwargs: json.dumps(payload, ensure_ascii=False),
    )

    result = ocr_pipeline.extract_solution(str(img_path), "calculus")
    assert result["needs_manual_confirm"] is True
    assert result["sympy_unparseable"] is False
    assert result["error_flags"] == []


def test_prompt_constants_raw_strings_and_format() -> None:
    """Kiểm tra hai hằng số prompt là raw string đúng nội dung và không có tiền tố thừa."""
    assert r"\\frac{a}{b}" in ocr_pipeline.PROMPT_CALCULUS
    assert r"\xrightarrow" in ocr_pipeline.PROMPT_ALGEBRA
    assert not ocr_pipeline.PROMPT_CALCULUS.startswith("text")
    assert ocr_pipeline.PROMPT_CALCULUS.startswith("Bạn là hệ thống OCR")
    assert ocr_pipeline.PROMPT_ALGEBRA.startswith("Bạn là hệ thống OCR")
    assert '"Ta có", "Nhân dòng 1 với 2"' in ocr_pipeline.PROMPT_ALGEBRA
    assert ocr_pipeline.PROMPT_VERSION.startswith("calc-v")


def test_extract_solution_enhance_default_false_and_toggle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mặc định enhance=False gửi ảnh gốc từ load_image; enhance=True gửi ảnh đã enhance."""
    img_path = _create_sample_image(tmp_path / "raw_check.jpg")
    captured_b64: list[str] = []

    def fake_call(image_b64: str, subject: str, prompt: str | None = None) -> str:
        captured_b64.append(image_b64)
        return json.dumps(
            {
                "steps": [{"step_no": 1, "text": "", "latex": "x=1", "confidence": 0.9}],
                "final_answer_latex": "1",
            }
        )

    monkeypatch.setattr(ocr_pipeline, "call_vision_llm", fake_call)

    ocr_pipeline.extract_solution(str(img_path), "calculus")
    ocr_pipeline.extract_solution(str(img_path), "calculus", enhance=True)
    ocr_pipeline.extract_solution(str(img_path), "calculus", enhance=False)

    assert len(captured_b64) == 3
    expected_raw_b64 = ocr_pipeline.to_base64(ocr_pipeline.load_image(img_path))
    assert captured_b64[0] == expected_raw_b64
    assert captured_b64[2] == expected_raw_b64


