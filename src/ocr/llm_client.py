"""Module gọi Vision LLM (Google Gemini qua SDK google-genai) để đọc bài giải viết tay."""

from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_THINKING_LEVEL = "low"
DEFAULT_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_HIGH"
REQUEST_TIMEOUT_MS = 90_000
MAX_RETRIES = 2
RETRY_BASE_DELAY_SEC = 1.0

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class _LlmStepSchema(BaseModel):
    """Schema một bước giải do Vision LLM trả về."""

    step_no: int
    text: str
    latex: str
    confidence: float


class _LlmResponseSchema(BaseModel):
    """Schema JSON gửi cho Gemini API (chỉ gồm steps và final_answer_latex)."""

    steps: list[_LlmStepSchema]
    final_answer_latex: str


def _load_env() -> None:
    """Nạp biến môi trường từ file .env ở thư mục gốc dự án (không ghi đè biến đã có)."""
    load_dotenv(dotenv_path=_PROJECT_ROOT / ".env", override=False)


def _mock_response(subject: str) -> str:
    """Trả về chuỗi JSON giả hợp lệ theo schema khi bật chế độ OCR_MOCK=1."""
    if subject.strip().lower() in {"algebra", "linear_algebra", "matrix"}:
        payload = {
            "steps": [
                {
                    "step_no": 1,
                    "text": "Tính định thức của ma trận hệ số A",
                    "latex": r"\det(A) = 2 \cdot 4 - 1 \cdot 3 = 5",
                    "confidence": 0.96,
                },
                {
                    "step_no": 2,
                    "text": "Giải hệ phương trình thu được nghiệm duy nhất",
                    "latex": r"x = 1,\; y = 2",
                    "confidence": 0.94,
                },
            ],
            "final_answer_latex": r"(x, y) = (1, 2)",
            "needs_manual_confirm": False,
            "sympy_unparseable": False,
            "error_flags": [],
        }
    else:
        payload = {
            "steps": [
                {
                    "step_no": 1,
                    "text": "Tìm nguyên hàm của biểu thức x^2 + 2x",
                    "latex": r"\int (x^2 + 2x)\,dx = \frac{x^3}{3} + x^2 + C",
                    "confidence": 0.95,
                },
                {
                    "step_no": 2,
                    "text": "Thay cận từ 0 đến 1 để tính tích phân xác định",
                    "latex": r"\left[\frac{x^3}{3} + x^2\right]_0^1 = \frac{1}{3} + 1 - 0 = \frac{4}{3}",
                    "confidence": 0.93,
                },
            ],
            "final_answer_latex": r"\frac{4}{3}",
            "needs_manual_confirm": False,
            "sympy_unparseable": False,
            "error_flags": [],
        }
    return json.dumps(payload, ensure_ascii=False)


def _build_prompt(subject: str) -> str:
    """Tạo prompt hướng dẫn Vision LLM trích xuất từng bước giải dạng LaTeX và JSON chuẩn."""
    return (
        f"Bạn là trợ lý OCR toán học chuyên môn '{subject}'. "
        "Hãy đọc ảnh bài giải viết tay và trích xuất từng bước giải theo đúng thứ tự.\n"
        "Trả về DUY NHẤT một đối tượng JSON hợp lệ theo cấu trúc sau (không kèm markdown):\n"
        "{\n"
        '  "steps": [\n'
        '    {"step_no": 1, "text": "mô tả ngắn gọn bước", "latex": "biểu thức LaTeX", "confidence": 0.95}\n'
        "  ],\n"
        '  "final_answer_latex": "đáp án cuối cùng dạng LaTeX",\n'
        '  "needs_manual_confirm": false,\n'
        '  "sympy_unparseable": false,\n'
        '  "error_flags": []\n'
        "}\n"
        "Nếu có đoạn viết tay mờ hoặc không chắc chắn, đặt confidence thấp (< 0.7) "
        "và đặt needs_manual_confirm = true."
    )


def _is_retryable_error(exc: Exception) -> bool:
    """Xác định lỗi có thuộc nhóm nên retry (lỗi mạng hoặc rate limit 429) hay không."""
    if isinstance(exc, errors.APIError):
        return exc.code == 429 or 500 <= exc.code < 600
    return isinstance(exc, (TimeoutError, ConnectionError, OSError, httpx.HTTPError))


def call_vision_llm(image_b64: str, subject: str, prompt: str | None = None) -> str:
    """Gọi Gemini Vision LLM với ảnh base64 và môn học, trả về chuỗi text thô của mô hình."""
    _load_env()

    if os.getenv("OCR_MOCK", "0").strip() == "1":
        return _mock_response(subject)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise EnvironmentError(
            "Thiếu biến môi trường GEMINI_API_KEY. Vui lòng thiết lập trong file .env hoặc môi trường."
        )

    model_name = os.getenv("OCR_MODEL", "").strip() or DEFAULT_MODEL
    thinking_level_raw = (
        os.getenv("OCR_THINKING_LEVEL", "").strip() or DEFAULT_THINKING_LEVEL
    )
    media_resolution_raw = (
        os.getenv("OCR_MEDIA_RESOLUTION", "").strip() or DEFAULT_MEDIA_RESOLUTION
    )
    max_retries_raw = os.getenv("OCR_MAX_RETRIES", "").strip()
    try:
        max_retries = int(max_retries_raw) if max_retries_raw else MAX_RETRIES
    except ValueError:
        max_retries = MAX_RETRIES
    max_retries = max(0, max_retries)

    try:
        image_bytes = base64.b64decode(image_b64, validate=True)
    except Exception as exc:
        raise ValueError(f"Chuỗi image_b64 không hợp lệ: {exc}") from exc

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
    )

    image_part = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
    config = types.GenerateContentConfig(
        temperature=0.1,
        response_mime_type="application/json",
        response_schema=_LlmResponseSchema,
        media_resolution=media_resolution_raw,
        thinking_config=types.ThinkingConfig(
            thinking_level=thinking_level_raw.upper()
        ),
    )
    effective_prompt = prompt if prompt is not None else _build_prompt(subject)

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[effective_prompt, image_part],
                config=config,
            )
            return response.text or ""
        except Exception as exc:
            last_exc = exc
            if not _is_retryable_error(exc) or attempt >= max_retries:
                raise
            time.sleep(RETRY_BASE_DELAY_SEC * (2**attempt))

    assert last_exc is not None
    raise last_exc
