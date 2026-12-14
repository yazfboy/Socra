"""Dedicated backend communication layer for Socra Web UI (Goi 5).

This module is the ONLY UI-side bridge to:
- Goi 4 Backend Core (`src/core/engine.py`, `src/core/db.py`)
- Goi 3 Handwritten OCR (`src/ocr/ocr_pipeline.py`)

No Streamlit page file may execute SQL queries, call SymPy directly, or invoke
LLM/Vision APIs directly. All such operations pass through `SocraApiClient`.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

from src.core.db import DEFAULT_DB_PATH, DEFAULT_PROBLEMS_DIR, Database
from src.core.engine import LLMGraderClient, SocraEngine
from src.gemini_keys import has_gemini_api_key, scrub_secrets
from src.ocr.ocr_pipeline import extract_solution
from src.schemas import (
    FinishSessionResponse,
    OcrResult,
    StartSessionResponse,
    SubmitAnswerResponse,
)

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_UPLOADS_DIR = REPO_ROOT / "data" / "uploads"
DEFAULT_SAMPLES_DIR = REPO_ROOT / "data" / "handwritten_samples"


def _safe_filename(filename: str) -> str:
    stem = Path(filename or "submission.jpg").stem
    suffix = Path(filename or "submission.jpg").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        suffix = ".jpg"
    clean_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_") or "handwritten"
    return f"{clean_stem}_{uuid.uuid4().hex[:8]}{suffix}"


class SocraApiClient:
    """Thin, UI-safe facade over Goi 4 (`SocraEngine`, `Database`) and Goi 3 OCR."""

    def __init__(
        self,
        db_path: Optional[str | Path] = None,
        problems_dir: str | Path = DEFAULT_PROBLEMS_DIR,
        uploads_dir: str | Path = DEFAULT_UPLOADS_DIR,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
        variant_seed: Optional[int] = None,
    ) -> None:
        resolved_db = db_path if db_path is not None else (os.getenv("SOCRA_DB_PATH") or DEFAULT_DB_PATH)
        self.db_path = Path(resolved_db)
        self.problems_dir = Path(problems_dir)
        self.uploads_dir = Path(uploads_dir)
        self.llm_provider = llm_provider
        self.llm_model = llm_model
        self.variant_seed = variant_seed

        self._llm_client = LLMGraderClient(provider=llm_provider, model=llm_model)
        self._engine = SocraEngine(
            db_path=self.db_path,
            problems_dir=self.problems_dir,
            llm_client=self._llm_client,
            variant_seed=self.variant_seed,
        )

    @property
    def db(self) -> Database:
        return self._engine.db

    # ------------------------------------------------------------------
    # Runtime & Configuration Info (read-only, never leaks raw keys)
    # ------------------------------------------------------------------

    def get_runtime_status(self) -> dict[str, Any]:
        """Return non-sensitive runtime status for UI header badges."""
        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        has_gemini = has_gemini_api_key()
        has_openai = bool(openai_key and not openai_key.lower().startswith("your_"))

        ocr_provider = (os.getenv("OCR_PROVIDER") or "").strip().lower()
        if not ocr_provider:
            ocr_provider = "gemini" if has_gemini else ("openai" if has_openai else "gemini")

        return {
            "llm_provider": self._llm_client.provider,
            "llm_model": self._llm_client.model,
            "ocr_provider": ocr_provider,
            "ocr_api_ready": has_gemini if ocr_provider in ("gemini", "google") else has_openai,
            "db_path": str(self.db_path),
            "is_mock": self._llm_client.provider == "mock",
        }

    # ------------------------------------------------------------------
    # Problem Bank (Goi 1 via Goi 4 Database)
    # ------------------------------------------------------------------

    def list_problems(self, subject: Optional[str] = None) -> list[dict[str, Any]]:
        """List seeded Goi 1 problems from SQLite, optionally filtered by subject."""
        return self.db.list_problems(subject=subject)

    def get_problem(self, problem_id: str) -> Optional[dict[str, Any]]:
        """Fetch a single problem record by ID."""
        return self.db.get_problem(problem_id)

    def list_sample_images(self, subject: Optional[str] = None) -> list[Path]:
        """List available real handwritten sample photos in `data/handwritten_samples/`."""
        if not DEFAULT_SAMPLES_DIR.exists():
            return []
        files = sorted(
            p
            for p in DEFAULT_SAMPLES_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
        )
        if subject == "calculus":
            return [p for p in files if p.name.lower().startswith("calc")]
        if subject == "algebra":
            return [p for p in files if p.name.lower().startswith("alg")]
        return files

    # ------------------------------------------------------------------
    # Goi 3 OCR Preview (called before student confirms & starts Tier 1)
    # ------------------------------------------------------------------

    def save_uploaded_image(self, image_bytes: bytes, filename: str) -> Path:
        """Persist uploaded handwritten image bytes safely inside `data/uploads/`."""
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        dest = self.uploads_dir / _safe_filename(filename)
        dest.write_bytes(image_bytes)
        return dest

    def run_ocr_preview(
        self,
        image_path: str | Path,
        subject: str,
    ) -> OcrResult:
        """Run Goi 3 `extract_solution` safely and return a normalized `OcrResult`.

        Never raises on missing API key, network error, or unreadable image;
        instead populates `error_flags` and `needs_manual_confirm=True`.
        """
        try:
            raw = extract_solution(image_path=image_path, subject=subject)
            return OcrResult.model_validate(raw)
        except Exception as exc:
            return OcrResult(
                steps=[],
                final_answer_latex="",
                needs_manual_confirm=True,
                sympy_unparseable=True,
                error_flags=["API_ERROR"],
                subject=subject,  # type: ignore[arg-type]
                meta={"error": scrub_secrets(str(exc))},
            )

    def run_ocr_from_bytes(
        self,
        image_bytes: bytes,
        filename: str,
        subject: str,
    ) -> tuple[OcrResult, Path]:
        """Save uploaded bytes and run Goi 3 OCR preview."""
        saved_path = self.save_uploaded_image(image_bytes, filename)
        ocr_result = self.run_ocr_preview(saved_path, subject=subject)
        return ocr_result, saved_path

    # ------------------------------------------------------------------
    # Goi 4 3-Tier Oral Examination Lifecycle
    # ------------------------------------------------------------------

    def start_session(
        self,
        user_id: str,
        problem_id: str,
        subject: Optional[str] = None,
        image_path: Optional[str | Path] = None,
        precomputed_ocr: Optional[OcrResult | dict[str, Any]] = None,
        submitted_answer_latex: str = "",
        submitted_reasoning: str = "",
        student_code: Optional[str] = None,
    ) -> StartSessionResponse:
        """Start a Tier 1 oral-exam session via Goi 4 `SocraEngine`.

        When `precomputed_ocr` is supplied (after the student reviews/edits OCR
        output), passes a one-shot extractor returning that OCR payload so the
        Vision API is never called twice while preserving full SQLite OCR audit.
        """
        if image_path is not None and precomputed_ocr is not None:
            ocr_dict = (
                precomputed_ocr.model_dump()
                if isinstance(precomputed_ocr, OcrResult)
                else dict(precomputed_ocr)
            )
            scoped_engine = SocraEngine(
                db_path=self.db_path,
                problems_dir=self.problems_dir,
                llm_client=self._llm_client,
                ocr_extractor=lambda _p, _s: ocr_dict,
                variant_seed=self.variant_seed,
            )
            return scoped_engine.start_session(
                user_id=user_id,
                problem_id=problem_id,
                subject=subject,
                image_path=image_path,
                submitted_answer_latex=submitted_answer_latex,
                submitted_reasoning=submitted_reasoning,
                student_code=student_code,
            )

        return self._engine.start_session(
            user_id=user_id,
            problem_id=problem_id,
            subject=subject,
            image_path=image_path,
            submitted_answer_latex=submitted_answer_latex,
            submitted_reasoning=submitted_reasoning,
            student_code=student_code,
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
        """Submit student response for the active tier (Tier 1, 2, or 3)."""
        return self._engine.submit_answer(
            session_id=session_id,
            answer_text=answer_text,
            answer_latex=answer_latex,
            reasoning_text=reasoning_text,
            tier2_template_id=tier2_template_id,
            tier3_template_id=tier3_template_id,
        )

    def finish_session(self, session_id: str) -> FinishSessionResponse:
        """Finalize session, compute final 3-level understanding label, and persist."""
        return self._engine.finish_session(session_id=session_id)

    # ------------------------------------------------------------------
    # Teacher Management: Student Roster, Mandatory Questions & Final Grade
    # ------------------------------------------------------------------

    def add_student(
        self,
        user_id: str,
        full_name: str = "",
        class_name: str = "",
    ) -> dict[str, Any]:
        """Register or update a student in the Teacher class roster."""
        return self.db.register_student(
            user_id=user_id,
            full_name=full_name,
            class_name=class_name,
        )

    def get_student(self, user_id: str) -> Optional[dict[str, Any]]:
        """Look up a registered student profile by ID."""
        return self.db.get_user(user_id)

    def list_students(
        self,
        class_name: Optional[str] = None,
        search_query: str = "",
    ) -> list[dict[str, Any]]:
        """List registered students with their latest session outcomes."""
        return self.db.list_students(class_name=class_name, search_query=search_query)

    def set_problem_question_policy(
        self,
        problem_id: str,
        is_mandatory: bool = False,
        pinned_tier2_template_id: Optional[str] = None,
        pinned_tier3_template_id: Optional[str] = None,
        custom_tier1_question: str = "",
    ) -> dict[str, Any]:
        """Mark a problem as mandatory and/or pin specific Tier 1/2/3 questions to always ask."""
        return self.db.set_problem_question_policy(
            problem_id=problem_id,
            is_mandatory=is_mandatory,
            pinned_tier2_template_id=pinned_tier2_template_id,
            pinned_tier3_template_id=pinned_tier3_template_id,
            custom_tier1_question=custom_tier1_question,
        )

    def set_teacher_decision(
        self,
        session_id: str,
        teacher_level: str,
        teacher_score_10: float,
        teacher_note: str = "",
    ) -> dict[str, Any]:
        """Save the teacher's authoritative final understanding level and 10-point score."""
        return self.db.set_teacher_decision(
            session_id=session_id,
            teacher_level=teacher_level,
            teacher_score_10=teacher_score_10,
            teacher_note=teacher_note,
        )

    def clear_teacher_decision(self, session_id: str) -> dict[str, Any]:
        """Reset a session's teacher override back to the AI recommendation."""
        return self.db.clear_teacher_decision(session_id=session_id)

    # ------------------------------------------------------------------
    # Teacher Dashboard Read Queries (via Goi 4 Database API only)
    # ------------------------------------------------------------------

    def list_class_sessions(
        self,
        subject: Optional[str] = None,
        level: Optional[str] = None,
        only_flagged: bool = False,
        search_query: str = "",
    ) -> list[dict[str, Any]]:
        """Fetch completed sessions from SQLite for the Teacher Dashboard."""
        rows = self.db.fetch_ml_export_rows()
        enriched: list[dict[str, Any]] = []

        q = (search_query or "").strip().lower()

        for row in rows:
            if subject and row.get("subject") != subject:
                continue

            eval_row = self.db.get_evaluation(row["session_id"]) or {}
            ai_level = row.get("understanding_level")
            teacher_level = eval_row.get("teacher_level")
            effective_level = teacher_level or ai_level
            if level and effective_level != level:
                continue

            contradiction_flags = json.loads(row.get("contradiction_flags_json") or "[]")
            ocr_error_flags = json.loads(row.get("ocr_error_flags_json") or "[]")
            injection_count = int(row.get("injection_count") or 0)
            parse_err_count = int(row.get("sympy_parse_error_count") or 0)
            has_alert = bool(
                contradiction_flags
                or ocr_error_flags
                or injection_count > 0
                or parse_err_count > 0
            )
            if only_flagged and not has_alert:
                continue

            user_id = eval_row.get("user_id") or row.get("student_code_hash", "")[:10]
            user_row = self.db.get_user(user_id) or {}

            item = dict(row)
            item["user_id"] = user_id
            item["student_full_name"] = user_row.get("full_name", "")
            item["student_class_name"] = user_row.get("class_name", "")
            item["ai_understanding_level"] = ai_level
            item["understanding_level"] = effective_level
            item["teacher_level"] = teacher_level
            item["teacher_score_10"] = eval_row.get("teacher_score_10")
            item["teacher_note"] = eval_row.get("teacher_note", "")
            item["teacher_decided_at"] = eval_row.get("teacher_decided_at")
            item["is_teacher_decided"] = bool(teacher_level)
            item["contradiction_flags"] = contradiction_flags
            item["ocr_error_flags"] = ocr_error_flags
            item["tier3_triggered"] = bool(row.get("tier3_triggered"))
            item["has_alert"] = has_alert
            item["summary_feedback"] = eval_row.get("summary_feedback", "")

            if q:
                haystack = " ".join(
                    str(item.get(k) or "")
                    for k in (
                        "session_id",
                        "user_id",
                        "student_full_name",
                        "student_class_name",
                        "student_code_hash",
                        "problem_id",
                        "topic",
                    )
                ).lower()
                if q not in haystack:
                    continue

            enriched.append(item)

        # Newest completed sessions first
        enriched.sort(
            key=lambda r: str(r.get("finished_at") or r.get("started_at") or ""),
            reverse=True,
        )
        return enriched

    def get_session_evidence(self, session_id: str) -> Optional[dict[str, Any]]:
        """Fetch full auditable evidence for one session (session + problem + turns + evaluation)."""
        session = self.db.get_session(session_id)
        if session is None:
            return None
        turns = self.db.get_turns(session_id)
        evaluation = self.db.get_evaluation(session_id)
        problem = self.db.get_problem(session["problem_id"])
        student = self.db.get_user(session["user_id"]) or {}
        return {
            "session": session,
            "problem": problem,
            "turns": turns,
            "evaluation": evaluation,
            "student": student,
        }
