"""Socra 3-Tier Oral Examination Engine (Goi 4 Backend Core).

Integrates:
- Goi 1 (`data/problems/`): Real Calculus 1 & Linear Algebra problem bank & rubrics
- Goi 2 (`src/sympy_judge/`): Deterministic SymPy verification & Tier 2/3 variant generation
- Goi 3 (`src/ocr/`): Handwritten math Vision LLM OCR pipeline
- Goi 4 (`src/core/`): SQLite persistence, prompt-injection/PII sanitizer, weighted 3-level scoring

Exposes the required backend contract:
- `start_session(...)`
- `submit_answer(...)`
- `finish_session(...)`
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from dotenv import load_dotenv

from src.core.db import DEFAULT_DB_PATH, DEFAULT_PROBLEMS_DIR, Database, hash_identifier
from src.core.prompts import (
    SOCRA_GRADER_SYSTEM_PROMPT,
    build_tier1_grading_prompt,
    build_variant_reasoning_audit_prompt,
)
from src.core.sanitizer import sanitize_input
from src.core.scoring import compute_final_score, should_trigger_tier3
from src.gemini_keys import (
    call_with_gemini_key_rotation,
    get_gemini_api_keys,
    has_gemini_api_key,
    scrub_secrets,
)
from src.schemas import (
    FinishSessionResponse,
    OcrResult,
    RubricEvaluation,
    SanitizeResult,
    StartSessionResponse,
    SubmitAnswerResponse,
    SympyResult,
    VariantQuestion,
    utc_now_iso,
)
from src.sympy_judge import generate_variant, verify_answer

load_dotenv()

DEFAULT_LLM_PROVIDER = "mock"
DEFAULT_GEMINI_LLM_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENAI_LLM_MODEL = "gpt-4o-mini"
DEFAULT_LLM_TIMEOUT_SECONDS = 20.0
SESSION_SLA_MS = 10 * 60 * 1000.0  # 10 minutes (G4-05 target)

# ---------------------------------------------------------------------------
# Deterministic Mathematical Fallacy Detector (Safety net for EDGE_28 & traps)
# ---------------------------------------------------------------------------

_FALLACY_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "det_tong_bang_tong_det",
        re.compile(
            r"\\?det\s*\(\s*[^()]*\+[^()]*\)\s*=\s*\\?det\s*\([^()]+\)\s*\+\s*\\?det\s*\([^()]+\)",
            re.IGNORECASE,
        ),
        "Sử dụng tính chất sai det(A + B) = det(A) + det(B) (định thức không có tính cộng tính).",
    ),
    (
        "det_kA_bang_k_det_A",
        re.compile(
            r"\\?det\s*\(\s*(\d+)\s*A\s*\)\s*=\s*\1\s*(?:\\cdot|\*)?\s*\\?det\s*\(\s*A\s*\)",
            re.IGNORECASE,
        ),
        "Nhầm det(kA) = k·det(A) thay vì k^n·det(A).",
    ),
    (
        "lhopital_khong_vo_dinh",
        re.compile(
            r"(cứ\s+phân\s+thức\s+là\s+đạo\s+hàm|không\s+cần\s+(dạng\s+)?vô\s+định|"
            r"always\s+differentiate\s+numerator\s+and\s+denominator)",
            re.IGNORECASE,
        ),
        "Áp dụng quy tắc L'Hôpital sai bản chất (bỏ qua điều kiện dạng vô định 0/0 hoặc ∞/∞).",
    ),
]


def detect_math_fallacy(text: str) -> Optional[tuple[str, str]]:
    """Detect known mathematical reasoning fallacies (including EDGE_28)."""
    if not text:
        return None
    for code, pattern, message in _FALLACY_PATTERNS:
        if pattern.search(text):
            return code, message
    return None


# ---------------------------------------------------------------------------
# Fast, Resilient LLM Grader Client (Gemini / OpenAI / Offline Mock Fallback)
# ---------------------------------------------------------------------------

def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON object from LLM response, tolerating markdown fences and raw LaTeX backslashes."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise ValueError("Empty response from LLM grader")
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        repaired = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", cleaned)
        parsed = json.loads(repaired)
    if not isinstance(parsed, dict):
        raise ValueError("LLM grader JSON root must be an object")
    return parsed


def _coerce_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return default


def _coerce_score(value: Any, default: int = 0) -> int:
    try:
        return max(0, min(2, int(round(float(value)))))
    except (TypeError, ValueError):
        return max(0, min(2, default))


def _coerce_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _resolve_llm_timeout(timeout_seconds: Optional[float]) -> float:
    if timeout_seconds is not None:
        return max(1.0, float(timeout_seconds))
    raw = (os.getenv("LLM_TIMEOUT_SECONDS") or "").strip()
    if raw:
        try:
            return max(1.0, float(raw))
        except ValueError:
            pass
    return DEFAULT_LLM_TIMEOUT_SECONDS


class LLMGraderClient:
    """Thin LLM wrapper supporting Gemini (with key rotation), OpenAI, and deterministic offline fallback."""

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        custom_caller: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        env_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
        if provider:
            self.provider = provider.strip().lower()
        elif env_provider:
            self.provider = env_provider
        elif has_gemini_api_key():
            self.provider = "gemini"
        elif os.getenv("OPENAI_API_KEY") and not os.getenv("OPENAI_API_KEY", "").strip().lower().startswith("your_"):
            self.provider = "openai"
        else:
            self.provider = DEFAULT_LLM_PROVIDER

        if model:
            self.model = model
        elif os.getenv("LLM_MODEL"):
            self.model = os.getenv("LLM_MODEL", "").strip()
        elif self.provider == "openai":
            self.model = DEFAULT_OPENAI_LLM_MODEL
        else:
            self.model = DEFAULT_GEMINI_LLM_MODEL

        self.timeout_seconds = _resolve_llm_timeout(timeout_seconds)
        self._custom_caller = custom_caller
        self.last_error: Optional[str] = None

    def call_json(self, system_prompt: str, user_prompt: str) -> tuple[Optional[dict[str, Any]], float]:
        """Call configured LLM and return (parsed_json_or_None, latency_ms)."""
        self.last_error = None
        if self.provider == "mock" and self._custom_caller is None:
            return None, 0.0

        t0 = time.perf_counter()
        try:
            if self._custom_caller is not None:
                raw = self._custom_caller(system_prompt, user_prompt)
            elif self.provider == "gemini":
                raw = self._call_gemini(system_prompt, user_prompt)
            elif self.provider == "openai":
                raw = self._call_openai(system_prompt, user_prompt)
            else:
                return None, 0.0

            parsed = _extract_json_object(raw)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return parsed, latency_ms
        except Exception as exc:
            self.last_error = scrub_secrets(f"{type(exc).__name__}: {exc}")
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return None, latency_ms

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> str:
        from google import genai
        from google.genai import types

        keys = get_gemini_api_keys()
        if not keys:
            raise RuntimeError("Missing GEMINI_API_KEY / GEMINI_API_KEYS")

        timeout_ms = int(self.timeout_seconds * 1000)
        http_opts = types.HttpOptions(timeout=timeout_ms)

        def _invoke(api_key: str) -> str:
            client = genai.Client(api_key=api_key, http_options=http_opts)
            response = client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.0,
                    max_output_tokens=1024,
                    response_mime_type="application/json",
                    http_options=http_opts,
                ),
            )
            return response.text or "{}"

        return call_with_gemini_key_rotation(_invoke, keys=keys)

    def _call_openai(self, system_prompt: str, user_prompt: str) -> str:
        from openai import OpenAI

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key or api_key.startswith("your_"):
            raise RuntimeError("Missing OPENAI_API_KEY")
        base_url = os.getenv("OPENAI_BASE_URL", "").strip() or None
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=self.timeout_seconds)
        resp = client.chat.completions.create(
            model=self.model,
            temperature=0.0,
            max_tokens=256,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return resp.choices[0].message.content or "{}"


# ---------------------------------------------------------------------------
# Deterministic Heuristic Rubric Grader (Fallback & Mock Mode)
# ---------------------------------------------------------------------------

def _normalize_vi(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _heuristic_grade_tier1(problem: dict[str, Any], student_text: str) -> RubricEvaluation:
    """Grade Tier 1 explanation deterministically using Goi 1 rubric keywords & fallacy checks."""
    criteria = (problem.get("rubric") or {}).get("criteria") or []
    criterion = criteria[0] if criteria else {}
    keywords: list[str] = criterion.get("keywords") or []

    norm_text = _normalize_vi(student_text)
    fallacy = detect_math_fallacy(student_text)
    if fallacy is not None:
        _, msg = fallacy
        return RubricEvaluation(
            score=0,
            max_score=2,
            reasoning_valid=False,
            detected_flaw=msg,
            contradiction_detected=True,
            matched_keywords=[],
            feedback=f"Phát hiện lỗi lập luận cơ bản: {msg}",
            grader_source="heuristic",
            latency_ms=0.0,
        )

    matched: list[str] = []
    for kw in keywords:
        kw_norm = _normalize_vi(kw)
        if not kw_norm:
            continue
        if kw_norm in norm_text:
            matched.append(kw)
        else:
            # Partial token match for multi-word mathematical terms
            tokens = [t for t in re.split(r"[\s,/()]+", kw_norm) if len(t) >= 3]
            if tokens and all(tok in norm_text for tok in tokens):
                matched.append(kw)

    if not norm_text or len(norm_text) < 5:
        score = 0
        feedback = "Câu trả lời quá ngắn, chưa giải thích được bản chất bước giải."
        valid = False
    elif len(matched) >= 2 or (len(keywords) <= 2 and len(matched) >= 1 and len(norm_text) >= 25):
        score = 2
        feedback = "Giải thích rõ ràng, nêu đúng các ý trọng tâm của rubric."
        valid = True
    elif len(matched) == 1 or len(norm_text) >= 25:
        score = 1
        feedback = "Nêu được một phần ý đúng nhưng còn thiếu điều kiện hoặc lập luận đầy đủ."
        valid = True
    else:
        score = 0
        feedback = "Chưa nêu được điều kiện hoặc cơ sở toán học cốt lõi của bước giải."
        valid = False

    return RubricEvaluation(
        score=score,
        max_score=2,
        reasoning_valid=valid,
        detected_flaw=None if valid else "Thiếu lập luận cốt lõi theo rubric.",
        contradiction_detected=False,
        matched_keywords=matched,
        feedback=feedback,
        grader_source="heuristic",
        latency_ms=0.0,
    )


def _heuristic_audit_variant(
    sympy_result: SympyResult,
    student_reasoning: str,
) -> RubricEvaluation:
    """Audit Tier 2 / Tier 3 variant reasoning deterministically (catches EDGE_28)."""
    fallacy = detect_math_fallacy(student_reasoning)
    if fallacy is not None:
        _, msg = fallacy
        return RubricEvaluation(
            score=0,
            max_score=2,
            reasoning_valid=False,
            detected_flaw=msg,
            contradiction_detected=True,
            matched_keywords=[],
            feedback=f"Đáp số có thể trùng nhưng lập luận sai bản chất: {msg}",
            grader_source="heuristic",
            latency_ms=0.0,
        )

    if sympy_result.status == "correct":
        return RubricEvaluation(
            score=2,
            max_score=2,
            reasoning_valid=True,
            detected_flaw=None,
            contradiction_detected=False,
            matched_keywords=[],
            feedback="Đáp án biến thể chính xác và không phát hiện mâu thuẫn lập luận.",
            grader_source="heuristic",
            latency_ms=0.0,
        )

    if sympy_result.status == "wrong":
        return RubricEvaluation(
            score=0,
            max_score=2,
            reasoning_valid=False,
            detected_flaw=sympy_result.detail,
            contradiction_detected=False,
            matched_keywords=[],
            feedback=f"Đáp án biến thể chưa chính xác ({sympy_result.detail}).",
            grader_source="heuristic",
            latency_ms=0.0,
        )

    # parse_error / skipped fallback
    has_reasoning = len((student_reasoning or "").strip()) >= 15
    return RubricEvaluation(
        score=1 if has_reasoning else 0,
        max_score=2,
        reasoning_valid=has_reasoning,
        detected_flaw=sympy_result.detail or "Không thể parse biểu thức LaTeX bằng SymPy.",
        contradiction_detected=False,
        matched_keywords=[],
        feedback="Không thể kiểm chứng tự động bằng SymPy; hệ thống ghi nhận giải thích để đánh giá bổ sung.",
        grader_source="fallback",
        latency_ms=0.0,
    )


# ---------------------------------------------------------------------------
# SocraEngine: 3-Tier State Machine
# ---------------------------------------------------------------------------

class SocraEngine:
    """Stateful 3-tier oral examination engine backed by SQLite + Goi 1, 2, 3."""

    def __init__(
        self,
        db_path: str | Path = DEFAULT_DB_PATH,
        problems_dir: str | Path = DEFAULT_PROBLEMS_DIR,
        llm_client: Optional[LLMGraderClient] = None,
        ocr_extractor: Optional[Callable[[str | Path, str], dict[str, Any]]] = None,
        variant_seed: Optional[int] = None,
    ) -> None:
        self.db = Database(db_path=db_path)
        self.db.seed_problems_from_dir(problems_dir)
        self.llm = llm_client or LLMGraderClient()
        self._ocr_extractor = ocr_extractor
        self.variant_seed = variant_seed

    def _run_ocr(self, image_path: str | Path, subject: str) -> OcrResult:
        """Invoke Goi 3 `extract_solution` safely with fallback on any error."""
        try:
            if self._ocr_extractor is not None:
                raw = self._ocr_extractor(image_path, subject)
            else:
                from src.ocr.ocr_pipeline import extract_solution

                raw = extract_solution(image_path, subject=subject)
            return OcrResult.model_validate(raw)
        except Exception as exc:
            return OcrResult(
                steps=[],
                final_answer_latex="",
                needs_manual_confirm=True,
                sympy_unparseable=True,
                error_flags=["OCR_RUNTIME_FALLBACK"],
                subject=subject,  # type: ignore[arg-type]
                meta={"error": str(exc)},
            )

    def _run_sympy_verify(
        self,
        student_latex: str,
        expected_latex: str,
        subject: str,
        check_type: str,
        timeout: float = 1.4,
    ) -> SympyResult:
        """Invoke Goi 2 `verify_answer` safely with fallback on timeout/exception."""
        if not (student_latex or "").strip():
            return SympyResult(
                status="parse_error",
                detail="Empty student LaTeX answer",
                eval_time_ms=0.0,
            )
        try:
            verdict = verify_answer(
                student_latex=student_latex,
                expected_latex=expected_latex,
                subject=subject,
                check_type=check_type,
                timeout=timeout,
            )
            return SympyResult(
                status=verdict["status"],
                detail=verdict.get("detail", ""),
                eval_time_ms=float(verdict.get("eval_time_ms", 0.0)),
            )
        except Exception as exc:
            return SympyResult(
                status="parse_error",
                detail=f"SymPy fallback error: {exc}",
                eval_time_ms=0.0,
            )

    def _generate_variant_safe(
        self,
        problem: dict[str, Any],
        tier: int,
        template_id: Optional[str] = None,
    ) -> VariantQuestion:
        """Generate a Tier 2 or Tier 3 variant using Goi 2 `generate_variant`."""
        variant_dict = generate_variant(
            problem_dict=problem,
            tier=tier if template_id is None else None,
            template_id=template_id,
            seed=self.variant_seed,
        )
        # Attach trap_note from Goi 1 template metadata if present
        tmpl_id = variant_dict.get("template_id")
        for tmpl in problem.get("variant_templates", []):
            if tmpl.get("template_id") == tmpl_id:
                variant_dict["trap_note"] = tmpl.get("trap_note")
                break
        return VariantQuestion.model_validate(variant_dict)

    def _grade_tier1(
        self,
        problem: dict[str, Any],
        sanitized_text: str,
        ocr_steps: Optional[list[dict[str, Any]]] = None,
    ) -> RubricEvaluation:
        # Always run deterministic fallacy detector first (EDGE_28 protection)
        fallacy = detect_math_fallacy(sanitized_text)
        prompt = build_tier1_grading_prompt(problem, sanitized_text, ocr_steps=ocr_steps)
        llm_json, latency_ms = self.llm.call_json(SOCRA_GRADER_SYSTEM_PROMPT, prompt)

        if llm_json is not None and "score" in llm_json:
            score = _coerce_score(llm_json.get("score"), default=0)
            reasoning_valid = _coerce_bool(llm_json.get("reasoning_valid"), default=(score >= 1))
            contradiction = _coerce_bool(llm_json.get("contradiction_detected"), default=False)
            flaw_raw = llm_json.get("detected_flaw")
            flaw = str(flaw_raw).strip() if flaw_raw not in (None, "", "null") else None
            if fallacy is not None:
                reasoning_valid = False
                contradiction = True
                score = 0
                flaw = fallacy[1]
            return RubricEvaluation(
                score=score,
                max_score=2,
                reasoning_valid=reasoning_valid,
                detected_flaw=flaw,
                contradiction_detected=contradiction,
                matched_keywords=_coerce_str_list(llm_json.get("matched_keywords")),
                feedback=str(llm_json.get("feedback") or ""),
                grader_source="llm",
                latency_ms=latency_ms,
            )

        return _heuristic_grade_tier1(problem, sanitized_text)

    def _audit_variant_turn(
        self,
        problem: dict[str, Any],
        variant: dict[str, Any],
        sympy_result: SympyResult,
        student_answer_latex: str,
        student_reasoning: str,
        tier: int,
    ) -> RubricEvaluation:
        fallacy = detect_math_fallacy(student_reasoning) or detect_math_fallacy(student_answer_latex)
        prompt = build_variant_reasoning_audit_prompt(
            problem=problem,
            variant=variant,
            sympy_status=sympy_result.status,
            sympy_detail=sympy_result.detail,
            student_answer_latex=student_answer_latex,
            student_reasoning=student_reasoning,
            tier=tier,
        )
        llm_json, latency_ms = self.llm.call_json(SOCRA_GRADER_SYSTEM_PROMPT, prompt)

        if llm_json is not None and "reasoning_valid" in llm_json:
            score = _coerce_score(
                llm_json.get("score"),
                default=(2 if sympy_result.status == "correct" else 0),
            )
            reasoning_valid = _coerce_bool(llm_json.get("reasoning_valid"), default=True)
            contradiction = _coerce_bool(llm_json.get("contradiction_detected"), default=False)
            flaw_raw = llm_json.get("detected_flaw")
            flaw = str(flaw_raw).strip() if flaw_raw not in (None, "", "null") else None
            if fallacy is not None:
                reasoning_valid = False
                contradiction = True
                score = 0
                flaw = fallacy[1]
            return RubricEvaluation(
                score=score,
                max_score=2,
                reasoning_valid=reasoning_valid,
                detected_flaw=flaw,
                contradiction_detected=contradiction,
                matched_keywords=_coerce_str_list(llm_json.get("matched_keywords")),
                feedback=str(llm_json.get("feedback") or ""),
                grader_source="llm",
                latency_ms=latency_ms,
            )

        return _heuristic_audit_variant(sympy_result, student_reasoning)

    # ------------------------------------------------------------------
    # Public Core API: start_session / submit_answer / finish_session
    # ------------------------------------------------------------------

    def start_session(
        self,
        user_id: str,
        problem_id: str,
        subject: Optional[str] = None,
        image_path: Optional[str | Path] = None,
        submitted_answer_latex: str = "",
        submitted_reasoning: str = "",
        student_code: Optional[str] = None,
    ) -> StartSessionResponse:
        """Start a new oral examination session (Tier 1)."""
        problem = self.db.get_problem(problem_id)
        if problem is None:
            raise ValueError(f"Unknown problem_id: {problem_id!r}")

        resolved_subject = problem["subject"]
        if subject is not None and subject != resolved_subject:
            raise ValueError(
                f"Subject mismatch for {problem_id}: expected {resolved_subject!r}, got {subject!r}"
            )

        self.db.upsert_user(user_id=user_id, student_code=student_code or user_id)

        warnings: list[str] = []
        ocr_result: Optional[OcrResult] = None
        submission_mode = "text"

        if image_path is not None:
            ocr_result = self._run_ocr(image_path, resolved_subject)
            submission_mode = "hybrid" if (submitted_answer_latex or submitted_reasoning) else "ocr"
            if not submitted_answer_latex and ocr_result.final_answer_latex:
                submitted_answer_latex = ocr_result.final_answer_latex
            if not submitted_reasoning and ocr_result.steps:
                submitted_reasoning = "\n".join(
                    f"Bước {s.step_no}: {s.text} {s.latex}".strip() for s in ocr_result.steps
                )
            if ocr_result.error_flags:
                warnings.extend(ocr_result.error_flags)

        # Sanitize initial submitted answer & reasoning (PII + injection check)
        ans_san = sanitize_input(submitted_answer_latex)
        reas_san = sanitize_input(submitted_reasoning)
        if ans_san.is_injection or reas_san.is_injection:
            warnings.extend(ans_san.injection_flags + reas_san.injection_flags)

        # Optional SymPy check on initial submission (never blocks Tier 1 start)
        initial_sympy: Optional[SympyResult] = None
        if ans_san.sanitized_text and not ans_san.blocked:
            initial_sympy = self._run_sympy_verify(
                student_latex=ans_san.sanitized_text,
                expected_latex=problem["expected_answer_latex"],
                subject=resolved_subject,
                check_type=problem["check_type"],
            )
        elif ans_san.blocked:
            initial_sympy = SympyResult(
                status="parse_error",
                detail="Blocked due to suspected prompt injection in submitted LaTeX",
                eval_time_ms=0.0,
            )

        criteria = (problem.get("rubric") or {}).get("criteria") or []
        custom_t1 = (problem.get("custom_tier1_question") or "").strip()
        tier1_question = (
            custom_t1
            or (criteria[0].get("tier1_question") if criteria else None)
            or "Em hãy giải thích cơ sở toán học cho bước giải chính trong bài làm của mình."
        )

        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        started_at = utc_now_iso()

        self.db.create_session(
            {
                "session_id": session_id,
                "user_id": user_id,
                "problem_id": problem_id,
                "subject": resolved_subject,
                "status": "in_progress",
                "current_tier": 1,
                "submission_mode": submission_mode,
                "ocr_image_path": str(image_path) if image_path else None,
                "ocr_result": ocr_result.model_dump() if ocr_result else None,
                "submitted_answer_latex": ans_san.sanitized_text,
                "submitted_reasoning": reas_san.sanitized_text,
                "initial_sympy_status": initial_sympy.status if initial_sympy else "skipped",
                "started_at": started_at,
            }
        )

        # Persist Tier 1 system opening turn
        self.db.add_turn(
            {
                "session_id": session_id,
                "turn_no": 1,
                "tier": 1,
                "role": "system",
                "prompt_text": tier1_question,
                "expected_answer_latex": problem["expected_answer_latex"],
                "check_type": problem["check_type"],
                "created_at": started_at,
            }
        )

        return StartSessionResponse(
            session_id=session_id,
            user_id=user_id,
            problem_id=problem_id,
            subject=resolved_subject,
            status="in_progress",
            current_tier=1,
            problem_prompt_latex=problem["prompt_latex"],
            tier1_question=tier1_question,
            submission_mode=submission_mode,  # type: ignore[arg-type]
            ocr_result=ocr_result,
            initial_sympy_result=initial_sympy,
            sanitization_warnings=list(dict.fromkeys(warnings)),
            started_at=started_at,
        )

    def submit_answer(
        self,
        session_id: str,
        answer_text: str = "",
        answer_latex: str = "",
        reasoning_text: str = "",
        tier2_template_id: Optional[str] = None,
        tier3_template_id: Optional[str] = None,
    ) -> SubmitAnswerResponse:
        """Process a student's answer for the current tier and advance the 3-tier state machine."""
        turn_start = time.perf_counter()
        session = self.db.get_session(session_id)
        if session is None:
            raise ValueError(f"Session not found: {session_id!r}")
        if session["status"] != "in_progress":
            raise ValueError(f"Session {session_id!r} is already {session['status']!r}")
        if session.get("ready_to_finish"):
            raise ValueError(
                f"Session {session_id!r} is already ready to finish; call finish_session() instead."
            )

        problem = self.db.get_problem(session["problem_id"])
        assert problem is not None

        current_tier: int = int(session["current_tier"])
        turns = self.db.get_turns(session_id)
        next_turn_no = len(turns) + 1

        # Combine inputs cleanly
        raw_combined = "\n".join(
            part for part in (answer_text, answer_latex, reasoning_text) if part
        )
        san_combined = sanitize_input(raw_combined)
        san_latex = sanitize_input(answer_latex or answer_text)
        san_reasoning = sanitize_input(reasoning_text or answer_text)

        # Merge injection / PII flags across fields
        all_inj_flags = list(
            dict.fromkeys(
                san_combined.injection_flags
                + san_latex.injection_flags
                + san_reasoning.injection_flags
            )
        )
        all_pii_types = list(
            dict.fromkeys(
                san_combined.pii_types + san_latex.pii_types + san_reasoning.pii_types
            )
        )
        merged_sanitize = SanitizeResult(
            original_text=raw_combined,
            sanitized_text=san_combined.sanitized_text,
            is_injection=bool(all_inj_flags),
            injection_flags=all_inj_flags,
            pii_detected=bool(all_pii_types),
            pii_types=all_pii_types,
            risk_score=max(san_combined.risk_score, san_latex.risk_score, san_reasoning.risk_score),
            blocked=san_combined.blocked or san_latex.blocked or san_reasoning.blocked,
        )

        # ------------------------------------------------------------------
        # TIER 1: Grade conceptual explanation -> always generate Tier 2 variant
        # ------------------------------------------------------------------
        if current_tier == 1:
            sympy_res = SympyResult(status="skipped", detail="Tier 1 is conceptual explanation", eval_time_ms=0.0)
            ocr_steps = (session.get("ocr_result") or {}).get("steps")
            if merged_sanitize.blocked:
                rubric_eval = RubricEvaluation(
                    score=0,
                    max_score=2,
                    reasoning_valid=False,
                    detected_flaw="Phát hiện dấu hiệu chèn lệnh (Prompt Injection) trong câu trả lời.",
                    contradiction_detected=True,
                    matched_keywords=[],
                    feedback="Hệ thống từ chối nội dung chèn lệnh. Vui lòng giải thích đúng trọng tâm toán học.",
                    grader_source="heuristic",
                    latency_ms=0.0,
                )
            else:
                rubric_eval = self._grade_tier1(problem, san_reasoning.sanitized_text, ocr_steps=ocr_steps)

            self.db.add_turn(
                {
                    "session_id": session_id,
                    "turn_no": next_turn_no,
                    "tier": 1,
                    "role": "student",
                    "prompt_text": turns[-1]["prompt_text"] if turns else "",
                    "student_raw_hash": hash_identifier(raw_combined),
                    "student_sanitized_input": merged_sanitize.sanitized_text,
                    "student_answer_latex": san_latex.sanitized_text,
                    "student_reasoning": san_reasoning.sanitized_text,
                    "injection_flagged": merged_sanitize.is_injection,
                    "injection_flags": merged_sanitize.injection_flags,
                    "pii_redacted": merged_sanitize.pii_detected,
                    "sympy_status": sympy_res.status,
                    "sympy_detail": sympy_res.detail,
                    "sympy_time_ms": sympy_res.eval_time_ms,
                    "rubric_score": rubric_eval.score,
                    "reasoning_valid": rubric_eval.reasoning_valid,
                    "contradiction_detected": rubric_eval.contradiction_detected,
                    "llm_feedback": rubric_eval.feedback,
                    "llm_latency_ms": rubric_eval.latency_ms,
                }
            )

            # Generate Tier 2 variant from Goi 2 (honoring teacher-pinned mandatory template if set)
            resolved_t2_template = tier2_template_id or problem.get("pinned_tier2_template_id")
            tier2_variant = self._generate_variant_safe(problem, tier=2, template_id=resolved_t2_template)

            self.db.add_turn(
                {
                    "session_id": session_id,
                    "turn_no": next_turn_no + 1,
                    "tier": 2,
                    "role": "system",
                    "prompt_text": tier2_variant.prompt_latex,
                    "variant_id": tier2_variant.template_id,
                    "variant_params": tier2_variant.params,
                    "expected_answer_latex": tier2_variant.expected_answer_latex,
                    "check_type": tier2_variant.check_type,
                }
            )

            total_llm_ms = float(session.get("total_llm_latency_ms", 0.0)) + rubric_eval.latency_ms
            self.db.update_session(
                session_id,
                current_tier=2,
                active_variant=tier2_variant.model_dump(),
                total_llm_latency_ms=total_llm_ms,
            )

            return SubmitAnswerResponse(
                session_id=session_id,
                completed_tier=1,
                next_tier=2,
                ready_to_finish=False,
                tier3_triggered=False,
                sympy_result=sympy_res,
                rubric_eval=rubric_eval,
                sanitize_result=merged_sanitize,
                next_question_latex=tier2_variant.prompt_latex,
                next_variant=tier2_variant,
                turn_latency_ms=round((time.perf_counter() - turn_start) * 1000.0, 2),
            )

        # ------------------------------------------------------------------
        # TIER 2: Verify variant via SymPy + audit reasoning -> decide Tier 3
        # ------------------------------------------------------------------
        if current_tier == 2:
            active_variant = session.get("active_variant")
            if not active_variant:
                raise RuntimeError(f"Session {session_id!r} missing active Tier 2 variant")

            if merged_sanitize.blocked:
                sympy_res = SympyResult(
                    status="parse_error",
                    detail="Blocked due to prompt injection in Tier 2 submission",
                    eval_time_ms=0.0,
                )
                rubric_eval = RubricEvaluation(
                    score=0,
                    max_score=2,
                    reasoning_valid=False,
                    detected_flaw="Phát hiện Prompt Injection trong bài làm Tầng 2.",
                    contradiction_detected=True,
                    feedback="Hệ thống chặn nội dung chèn lệnh và kích hoạt kiểm tra Tầng 3.",
                    grader_source="heuristic",
                    latency_ms=0.0,
                )
            else:
                sympy_res = self._run_sympy_verify(
                    student_latex=san_latex.sanitized_text,
                    expected_latex=active_variant["expected_answer_latex"],
                    subject=session["subject"],
                    check_type=active_variant["check_type"],
                )
                rubric_eval = self._audit_variant_turn(
                    problem=problem,
                    variant=active_variant,
                    sympy_result=sympy_res,
                    student_answer_latex=san_latex.sanitized_text,
                    student_reasoning=san_reasoning.sanitized_text,
                    tier=2,
                )

            self.db.add_turn(
                {
                    "session_id": session_id,
                    "turn_no": next_turn_no,
                    "tier": 2,
                    "role": "student",
                    "prompt_text": active_variant["prompt_latex"],
                    "variant_id": active_variant["template_id"],
                    "variant_params": active_variant.get("params", {}),
                    "expected_answer_latex": active_variant["expected_answer_latex"],
                    "check_type": active_variant["check_type"],
                    "student_raw_hash": hash_identifier(raw_combined),
                    "student_sanitized_input": merged_sanitize.sanitized_text,
                    "student_answer_latex": san_latex.sanitized_text,
                    "student_reasoning": san_reasoning.sanitized_text,
                    "injection_flagged": merged_sanitize.is_injection,
                    "injection_flags": merged_sanitize.injection_flags,
                    "pii_redacted": merged_sanitize.pii_detected,
                    "sympy_status": sympy_res.status,
                    "sympy_detail": sympy_res.detail,
                    "sympy_time_ms": sympy_res.eval_time_ms,
                    "rubric_score": rubric_eval.score,
                    "reasoning_valid": rubric_eval.reasoning_valid,
                    "contradiction_detected": rubric_eval.contradiction_detected,
                    "llm_feedback": rubric_eval.feedback,
                    "llm_latency_ms": rubric_eval.latency_ms,
                }
            )

            # Find Tier 1 rubric score from persisted turns
            tier1_student_turns = [t for t in turns if t["tier"] == 1 and t["role"] == "student"]
            tier1_score_raw = int(tier1_student_turns[-1]["rubric_score"] or 0) if tier1_student_turns else 0

            trigger_t3, t3_reasons = should_trigger_tier3(
                tier1_rubric_score=tier1_score_raw,
                tier2_sympy_status=sympy_res.status,
                tier2_reasoning_valid=rubric_eval.reasoning_valid,
                tier2_contradiction_detected=rubric_eval.contradiction_detected,
                tier2_rubric_score=rubric_eval.score,
                injection_flagged=merged_sanitize.is_injection,
            )

            prelim = compute_final_score(
                tier1_rubric_score=tier1_score_raw,
                tier2_sympy_status=sympy_res.status,
                tier2_reasoning_valid=rubric_eval.reasoning_valid,
                tier2_rubric_score=rubric_eval.score,
                contradiction_flags=t3_reasons,
            )

            total_llm_ms = float(session.get("total_llm_latency_ms", 0.0)) + rubric_eval.latency_ms

            if trigger_t3:
                resolved_t3_template = tier3_template_id or problem.get("pinned_tier3_template_id")
                tier3_variant = self._generate_variant_safe(problem, tier=3, template_id=resolved_t3_template)
                reason_str = ", ".join(t3_reasons)
                self.db.add_turn(
                    {
                        "session_id": session_id,
                        "turn_no": next_turn_no + 1,
                        "tier": 3,
                        "role": "system",
                        "prompt_text": tier3_variant.prompt_latex,
                        "variant_id": tier3_variant.template_id,
                        "variant_params": tier3_variant.params,
                        "expected_answer_latex": tier3_variant.expected_answer_latex,
                        "check_type": tier3_variant.check_type,
                    }
                )
                self.db.update_session(
                    session_id,
                    current_tier=3,
                    active_variant=tier3_variant.model_dump(),
                    tier3_triggered=True,
                    tier3_reason=reason_str,
                    ready_to_finish=False,
                    total_llm_latency_ms=total_llm_ms,
                )
                return SubmitAnswerResponse(
                    session_id=session_id,
                    completed_tier=2,
                    next_tier=3,
                    ready_to_finish=False,
                    tier3_triggered=True,
                    tier3_reason=reason_str,
                    sympy_result=sympy_res,
                    rubric_eval=rubric_eval,
                    sanitize_result=merged_sanitize,
                    next_question_latex=tier3_variant.prompt_latex,
                    next_variant=tier3_variant,
                    preliminary_score=prelim,
                    turn_latency_ms=round((time.perf_counter() - turn_start) * 1000.0, 2),
                )

            # No Tier 3 needed -> ready to finish!
            self.db.update_session(
                session_id,
                ready_to_finish=True,
                total_llm_latency_ms=total_llm_ms,
            )
            return SubmitAnswerResponse(
                session_id=session_id,
                completed_tier=2,
                next_tier=None,
                ready_to_finish=True,
                tier3_triggered=False,
                sympy_result=sympy_res,
                rubric_eval=rubric_eval,
                sanitize_result=merged_sanitize,
                preliminary_score=prelim,
                turn_latency_ms=round((time.perf_counter() - turn_start) * 1000.0, 2),
            )

        # ------------------------------------------------------------------
        # TIER 3: Final probing variant -> mark ready to finish
        # ------------------------------------------------------------------
        active_variant = session.get("active_variant")
        if not active_variant:
            raise RuntimeError(f"Session {session_id!r} missing active Tier 3 variant")

        if merged_sanitize.blocked:
            sympy_res = SympyResult(
                status="parse_error",
                detail="Blocked due to prompt injection in Tier 3 submission",
                eval_time_ms=0.0,
            )
            rubric_eval = RubricEvaluation(
                score=0,
                max_score=2,
                reasoning_valid=False,
                detected_flaw="Phát hiện Prompt Injection trong bài làm Tầng 3.",
                contradiction_detected=True,
                feedback="Hệ thống chặn nội dung chèn lệnh ở Tầng 3.",
                grader_source="heuristic",
                latency_ms=0.0,
            )
        else:
            sympy_res = self._run_sympy_verify(
                student_latex=san_latex.sanitized_text,
                expected_latex=active_variant["expected_answer_latex"],
                subject=session["subject"],
                check_type=active_variant["check_type"],
            )
            rubric_eval = self._audit_variant_turn(
                problem=problem,
                variant=active_variant,
                sympy_result=sympy_res,
                student_answer_latex=san_latex.sanitized_text,
                student_reasoning=san_reasoning.sanitized_text,
                tier=3,
            )

        self.db.add_turn(
            {
                "session_id": session_id,
                "turn_no": next_turn_no,
                "tier": 3,
                "role": "student",
                "prompt_text": active_variant["prompt_latex"],
                "variant_id": active_variant["template_id"],
                "variant_params": active_variant.get("params", {}),
                "expected_answer_latex": active_variant["expected_answer_latex"],
                "check_type": active_variant["check_type"],
                "student_raw_hash": hash_identifier(raw_combined),
                "student_sanitized_input": merged_sanitize.sanitized_text,
                "student_answer_latex": san_latex.sanitized_text,
                "student_reasoning": san_reasoning.sanitized_text,
                "injection_flagged": merged_sanitize.is_injection,
                "injection_flags": merged_sanitize.injection_flags,
                "pii_redacted": merged_sanitize.pii_detected,
                "sympy_status": sympy_res.status,
                "sympy_detail": sympy_res.detail,
                "sympy_time_ms": sympy_res.eval_time_ms,
                "rubric_score": rubric_eval.score,
                "reasoning_valid": rubric_eval.reasoning_valid,
                "contradiction_detected": rubric_eval.contradiction_detected,
                "llm_feedback": rubric_eval.feedback,
                "llm_latency_ms": rubric_eval.latency_ms,
            }
        )

        total_llm_ms = float(session.get("total_llm_latency_ms", 0.0)) + rubric_eval.latency_ms
        self.db.update_session(
            session_id,
            ready_to_finish=True,
            total_llm_latency_ms=total_llm_ms,
        )

        return SubmitAnswerResponse(
            session_id=session_id,
            completed_tier=3,
            next_tier=None,
            ready_to_finish=True,
            tier3_triggered=True,
            tier3_reason=session.get("tier3_reason"),
            sympy_result=sympy_res,
            rubric_eval=rubric_eval,
            sanitize_result=merged_sanitize,
            turn_latency_ms=round((time.perf_counter() - turn_start) * 1000.0, 2),
        )

    def finish_session(self, session_id: str) -> FinishSessionResponse:
        """Finalize session, compute 3-level understanding label, and persist to `evaluations`."""
        session = self.db.get_session(session_id)
        if session is None:
            raise ValueError(f"Session not found: {session_id!r}")

        turns = self.db.get_turns(session_id)
        student_turns = [t for t in turns if t["role"] == "student"]

        t1_turns = [t for t in student_turns if t["tier"] == 1]
        t2_turns = [t for t in student_turns if t["tier"] == 2]
        t3_turns = [t for t in student_turns if t["tier"] == 3]

        t1_score_raw = int(t1_turns[-1]["rubric_score"] or 0) if t1_turns else 0

        if t2_turns:
            t2_sympy = t2_turns[-1]["sympy_status"]
            t2_valid = t2_turns[-1]["reasoning_valid"]
            t2_rubric = t2_turns[-1]["rubric_score"]
        else:
            t2_sympy = "skipped"
            t2_valid = False
            t2_rubric = 0

        if t3_turns:
            t3_sympy = t3_turns[-1]["sympy_status"]
            t3_valid = t3_turns[-1]["reasoning_valid"]
            t3_rubric = t3_turns[-1]["rubric_score"]
        else:
            t3_sympy = None
            t3_valid = None
            t3_rubric = None

        contradiction_flags: list[str] = []
        if session.get("tier3_reason"):
            contradiction_flags.extend(
                [r.strip() for r in str(session["tier3_reason"]).split(",") if r.strip()]
            )

        breakdown = compute_final_score(
            tier1_rubric_score=t1_score_raw,
            tier2_sympy_status=t2_sympy,
            tier2_reasoning_valid=t2_valid,
            tier2_rubric_score=t2_rubric,
            tier3_sympy_status=t3_sympy,
            tier3_reasoning_valid=t3_valid,
            tier3_rubric_score=t3_rubric,
            contradiction_flags=contradiction_flags,
        )

        injection_count = sum(1 for t in student_turns if t["injection_flagged"])
        parse_err_count = sum(1 for t in student_turns if t["sympy_status"] == "parse_error")
        ocr_flags = (session.get("ocr_result") or {}).get("error_flags") or []

        finished_at = utc_now_iso()
        try:
            t_start = datetime.fromisoformat(session["started_at"])
            t_end = datetime.fromisoformat(finished_at)
            total_duration_ms = round(max(0.0, (t_end - t_start).total_seconds() * 1000.0), 2)
        except Exception:
            total_duration_ms = 0.0

        total_llm_latency_ms = round(
            sum(float(t.get("llm_latency_ms") or 0.0) for t in student_turns), 2
        )

        level_messages = {
            "Hieu": "Sinh viên nắm vững bản chất bài toán và áp dụng chính xác sang bài biến thể.",
            "ChuaChac": "Sinh viên hiểu một phần quy trình nhưng còn lỗ hổng lập luận hoặc chưa vững ở câu biến thể.",
            "ChuaHieu": "Sinh viên chưa nắm bản chất toán học của bài làm và cần ôn tập lại khái niệm nền tảng.",
        }
        summary_feedback = (
            f"Kết quả đánh giá: {breakdown.level} (điểm tổng hợp {breakdown.final_score:.2f}/1.00). "
            f"{level_messages[breakdown.level]}"
        )
        if breakdown.contradiction_flags:
            summary_feedback += f" Ghi nhận cảnh báo: {', '.join(breakdown.contradiction_flags)}."

        self.db.update_session(
            session_id,
            status="completed",
            ready_to_finish=True,
            finished_at=finished_at,
            total_duration_ms=total_duration_ms,
            total_llm_latency_ms=total_llm_latency_ms,
        )

        self.db.save_evaluation(
            {
                "session_id": session_id,
                "user_id": session["user_id"],
                "problem_id": session["problem_id"],
                "subject": session["subject"],
                "tier1_score": breakdown.tier1_score,
                "tier2_score": breakdown.tier2_score,
                "tier3_score": breakdown.tier3_score,
                "final_score": breakdown.final_score,
                "understanding_level": breakdown.level,
                "tier3_triggered": breakdown.tier3_triggered,
                "contradiction_flags": breakdown.contradiction_flags,
                "injection_count": injection_count,
                "sympy_parse_error_count": parse_err_count,
                "ocr_error_flags": ocr_flags,
                "total_duration_ms": total_duration_ms,
                "total_llm_latency_ms": total_llm_latency_ms,
                "summary_feedback": summary_feedback,
                "created_at": finished_at,
            }
        )

        return FinishSessionResponse(
            session_id=session_id,
            user_id=session["user_id"],
            problem_id=session["problem_id"],
            subject=session["subject"],
            status="completed",
            score_breakdown=breakdown,
            summary_feedback=summary_feedback,
            injection_count=injection_count,
            sympy_parse_error_count=parse_err_count,
            total_duration_ms=total_duration_ms,
            total_llm_latency_ms=total_llm_latency_ms,
            within_sla_10min=total_duration_ms <= SESSION_SLA_MS,
            finished_at=finished_at,
        )


# ---------------------------------------------------------------------------
# Module-level Convenience API (required contract: start_session, submit_answer, finish_session)
# ---------------------------------------------------------------------------

_DEFAULT_ENGINE: Optional[SocraEngine] = None


def get_default_engine(db_path: str | Path = DEFAULT_DB_PATH) -> SocraEngine:
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None or Path(_DEFAULT_ENGINE.db.db_path) != Path(db_path):
        _DEFAULT_ENGINE = SocraEngine(db_path=db_path)
    return _DEFAULT_ENGINE


def start_session(
    user_id: str,
    problem_id: str,
    subject: Optional[str] = None,
    image_path: Optional[str | Path] = None,
    submitted_answer_latex: str = "",
    submitted_reasoning: str = "",
    student_code: Optional[str] = None,
    engine: Optional[SocraEngine] = None,
) -> StartSessionResponse:
    """Module-level wrapper for `SocraEngine.start_session`."""
    eng = engine or get_default_engine()
    return eng.start_session(
        user_id=user_id,
        problem_id=problem_id,
        subject=subject,
        image_path=image_path,
        submitted_answer_latex=submitted_answer_latex,
        submitted_reasoning=submitted_reasoning,
        student_code=student_code,
    )


def submit_answer(
    session_id: str,
    answer_text: str = "",
    answer_latex: str = "",
    reasoning_text: str = "",
    tier2_template_id: Optional[str] = None,
    tier3_template_id: Optional[str] = None,
    engine: Optional[SocraEngine] = None,
) -> SubmitAnswerResponse:
    """Module-level wrapper for `SocraEngine.submit_answer`."""
    eng = engine or get_default_engine()
    return eng.submit_answer(
        session_id=session_id,
        answer_text=answer_text,
        answer_latex=answer_latex,
        reasoning_text=reasoning_text,
        tier2_template_id=tier2_template_id,
        tier3_template_id=tier3_template_id,
    )


def finish_session(
    session_id: str,
    engine: Optional[SocraEngine] = None,
) -> FinishSessionResponse:
    """Module-level wrapper for `SocraEngine.finish_session`."""
    eng = engine or get_default_engine()
    return eng.finish_session(session_id=session_id)
