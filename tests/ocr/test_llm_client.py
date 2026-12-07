"""Unit test cho module gọi Vision LLM src.ocr.llm_client (không gọi API thật)."""

from __future__ import annotations

import base64
import json
from types import SimpleNamespace

import pytest
from google.genai import errors

from src.ocr import llm_client

REQUIRED_SCHEMA_KEYS = {
    "steps",
    "final_answer_latex",
    "needs_manual_confirm",
    "sympy_unparseable",
    "error_flags",
}
REQUIRED_STEP_KEYS = {"step_no", "text", "latex", "confidence"}
SAMPLE_B64 = base64.b64encode(b"fake-jpeg-bytes").decode("ascii")


def test_mock_mode_returns_valid_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chế độ OCR_MOCK=1 phải trả về JSON hợp lệ với đủ key schema và >= 2 step."""
    monkeypatch.setenv("OCR_MOCK", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    raw = llm_client.call_vision_llm("x", "calculus")
    data = json.loads(raw)

    assert REQUIRED_SCHEMA_KEYS.issubset(data.keys())
    assert isinstance(data["steps"], list)
    assert len(data["steps"]) >= 2
    for step in data["steps"]:
        assert REQUIRED_STEP_KEYS.issubset(step.keys())


def test_missing_api_key_raises_with_var_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Thiếu GEMINI_API_KEY khi OCR_MOCK=0 phải raise lỗi nêu rõ tên biến thiếu."""
    monkeypatch.setattr(llm_client, "_load_env", lambda: None)
    monkeypatch.setenv("OCR_MOCK", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(EnvironmentError) as exc_info:
        llm_client.call_vision_llm(SAMPLE_B64, "calculus")

    assert "GEMINI_API_KEY" in str(exc_info.value)


def test_retry_on_network_error_then_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lỗi mạng 2 lần rồi thành công ở lần thứ 3: tổng số lần gọi phải bằng 3."""
    monkeypatch.setattr(llm_client, "_load_env", lambda: None)
    monkeypatch.setattr(llm_client.time, "sleep", lambda _: None)
    monkeypatch.setenv("OCR_MOCK", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")

    call_count = 0

    class _FakeModels:
        def generate_content(self, **kwargs: object) -> SimpleNamespace:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ConnectionError("Mất kết nối mạng tạm thời")
            return SimpleNamespace(text='{"steps": [], "final_answer_latex": "1"}')

    class _FakeClient:
        def __init__(self, **kwargs: object) -> None:
            self.models = _FakeModels()

    monkeypatch.setattr(llm_client.genai, "Client", _FakeClient)

    result = llm_client.call_vision_llm(SAMPLE_B64, "algebra")
    assert call_count == 3
    assert "final_answer_latex" in result


def test_no_retry_on_invalid_key_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lỗi xác thực / key sai (401) không được retry, chỉ gọi đúng 1 lần."""
    monkeypatch.setattr(llm_client, "_load_env", lambda: None)
    monkeypatch.setattr(llm_client.time, "sleep", lambda _: None)
    monkeypatch.setenv("OCR_MOCK", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-invalid-key")

    call_count = 0

    class _FakeModels:
        def generate_content(self, **kwargs: object) -> SimpleNamespace:
            nonlocal call_count
            call_count += 1
            raise errors.APIError(401, {"error": {"message": "API key not valid"}})

    class _FakeClient:
        def __init__(self, **kwargs: object) -> None:
            self.models = _FakeModels()

    monkeypatch.setattr(llm_client.genai, "Client", _FakeClient)

    with pytest.raises(errors.APIError):
        llm_client.call_vision_llm(SAMPLE_B64, "calculus")

    assert call_count == 1


def test_config_reads_thinking_media_and_max_retries_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Đọc đúng OCR_THINKING_LEVEL, OCR_MEDIA_RESOLUTION và OCR_MAX_RETRIES từ env."""
    monkeypatch.setattr(llm_client, "_load_env", lambda: None)
    monkeypatch.setattr(llm_client.time, "sleep", lambda _: None)
    monkeypatch.setenv("OCR_MOCK", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.setenv("OCR_THINKING_LEVEL", "medium")
    monkeypatch.setenv("OCR_MEDIA_RESOLUTION", "MEDIA_RESOLUTION_MEDIUM")
    monkeypatch.setenv("OCR_MAX_RETRIES", "3")

    captured: dict[str, object] = {}
    call_count = 0

    class _FakeModels:
        def generate_content(self, **kwargs: object) -> SimpleNamespace:
            nonlocal call_count
            call_count += 1
            captured["config"] = kwargs.get("config")
            if call_count < 4:
                raise errors.APIError(503, {"error": {"message": "Unavailable"}})
            return SimpleNamespace(text='{"steps": [], "final_answer_latex": "1"}')

    class _FakeClient:
        def __init__(self, **kwargs: object) -> None:
            captured["http_options"] = kwargs.get("http_options")
            self.models = _FakeModels()

    monkeypatch.setattr(llm_client.genai, "Client", _FakeClient)

    result = llm_client.call_vision_llm(SAMPLE_B64, "calculus")
    assert call_count == 4
    assert "final_answer_latex" in result
    cfg = captured["config"]
    assert str(cfg.media_resolution).endswith("MEDIA_RESOLUTION_MEDIUM")
    assert str(cfg.thinking_config.thinking_level).endswith("MEDIUM")
    assert captured["http_options"].timeout == llm_client.REQUEST_TIMEOUT_MS
