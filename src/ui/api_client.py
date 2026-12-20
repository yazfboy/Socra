"""Dedicated backend communication layer for Socra Web UI (Goi 5).

This module is the ONLY UI-side bridge to:
- Goi 4 Backend Core (`src/core/engine.py`, `src/core/db.py`)
- Goi 3 Handwritten OCR (`src/ocr/ocr_pipeline.py`)

No Streamlit page file may execute SQL queries, call SymPy directly, or invoke
LLM/Vision APIs directly. All such operations pass through `SocraApiClient`.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

from src.core.auth import (
    DEFAULT_DEMO_PASSWORD,
    AuthService,
    hash_password,
    require_role,
    require_student_data_access,
    sanitize_user,
)
from src.core.db import DEFAULT_DB_PATH, DEFAULT_PROBLEMS_DIR, Database
from src.core.engine import LLMGraderClient, SocraEngine
from src.gemini_keys import has_gemini_api_key, scrub_secrets
from src.ocr.ocr_pipeline import extract_solution
from src.schemas import (
    FinishSessionResponse,
    OcrResult,
    StartSessionResponse,
    SubmitAnswerResponse,
    VALID_SUBJECTS,
    utc_now_iso,
)

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_UPLOADS_DIR = REPO_ROOT / "data" / "uploads"
DEFAULT_SAMPLES_DIR = REPO_ROOT / "data" / "handwritten_samples"

MAX_UPLOAD_FILE_BYTES = 2 * 1024 * 1024  # 2 MB safety cap for CSV/JSON uploads
_CUSTOM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,48}$")
_CANONICAL_SUBJECT_TOPICS: dict[str, tuple[str, ...]] = {
    "calculus": ("limit", "derivative", "integral"),
    "algebra": ("determinant", "linear_system", "matrix", "rank", "vector_space"),
}
_SUBJECT_ALIASES: dict[str, str] = {
    "calculus": "calculus",
    "giai_tich": "calculus",
    "giai_tich_1": "calculus",
    "giải tích": "calculus",
    "giải tích 1": "calculus",
    "calc": "calculus",
    "algebra": "algebra",
    "dai_so": "algebra",
    "đại số": "algebra",
    "đại số tuyến tính": "algebra",
    "dstt": "algebra",
    "alg": "algebra",
}
_ITEM_TYPE_ALIASES: dict[str, str] = {
    "mcq": "mcq",
    "trac_nghiem": "mcq",
    "trắc nghiệm": "mcq",
    "multiple_choice": "mcq",
    "true_false": "true_false",
    "true/false": "true_false",
    "tf": "true_false",
    "t/f": "true_false",
    "dung_sai": "true_false",
    "đúng/sai": "true_false",
    "đúng sai": "true_false",
    "essay": "essay",
    "tu_luan": "essay",
    "tự luận": "essay",
}

_SESSION_LOCKS_GUARD = threading.Lock()
_SESSION_LOCKS: dict[str, threading.Lock] = {}


def _get_session_lock(session_id: str) -> threading.Lock:
    """Serialize concurrent submit_answer calls for the same session_id."""
    with _SESSION_LOCKS_GUARD:
        lock = _SESSION_LOCKS.get(session_id)
        if lock is None:
            lock = threading.Lock()
            _SESSION_LOCKS[session_id] = lock
        return lock


class DuplicateTurnError(ValueError):
    """Raised when a student double-submits a turn for a tier already recorded."""


def _csv_sample_bytes(rows: list[dict[str, Any]]) -> bytes:
    fieldnames = [
        "question_type",
        "subject",
        "topic",
        "difficulty",
        "prompt_latex",
        "option_a",
        "option_b",
        "option_c",
        "option_d",
        "correct_option",
        "explanation",
        "expected_answer_latex",
        "expected_answer_sympy",
        "check_type",
        "subtopic",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({col: row.get(col, "") for col in fieldnames})
    # UTF-8 with BOM so Microsoft Excel opens Vietnamese text cleanly
    return buf.getvalue().encode("utf-8-sig")


def build_question_upload_templates(subject: Optional[str] = None) -> dict[str, bytes]:
    """Generate ready-to-upload `.json` and `.csv` sample templates (MCQ, T/F, Essay)."""
    calc_rows: list[dict[str, Any]] = [
        {
            "question_type": "mcq",
            "subject": "calculus",
            "topic": "limit",
            "difficulty": "easy",
            "prompt_latex": r"Tính giới hạn $\lim_{x \to 0} \frac{\sin(6x)}{x}$.",
            "option_a": "$1$",
            "option_b": "$6$",
            "option_c": "$0$",
            "option_d": r"$\frac{1}{6}$",
            "correct_option": "B",
            "explanation": r"Đặt $t = 6x \to 0$, suy ra kết quả bằng $6$.",
            "expected_answer_latex": "",
            "expected_answer_sympy": "",
            "check_type": "",
            "subtopic": "giới hạn lượng giác",
        },
        {
            "question_type": "true_false",
            "subject": "calculus",
            "topic": "derivative",
            "difficulty": "medium",
            "prompt_latex": r"Hàm số $f(x) = x^{3}$ khả vi tại mọi điểm $x \in \mathbb{R}$.",
            "option_a": "",
            "option_b": "",
            "option_c": "",
            "option_d": "",
            "correct_option": "True",
            "explanation": r"Hàm đa thức khả vi trên toàn bộ $\mathbb{R}$.",
            "expected_answer_latex": "",
            "expected_answer_sympy": "",
            "check_type": "",
            "subtopic": "tính khả vi đa thức",
        },
        {
            "question_type": "essay",
            "subject": "calculus",
            "topic": "integral",
            "difficulty": "medium",
            "prompt_latex": r"Tính tích phân xác định $\int_{0}^{2} 3x^{2}\,dx$.",
            "option_a": "",
            "option_b": "",
            "option_c": "",
            "option_d": "",
            "correct_option": "",
            "explanation": "",
            "expected_answer_latex": "8",
            "expected_answer_sympy": "8",
            "check_type": "definite_integral",
            "subtopic": "tích phân đa thức",
        },
    ]
    alg_rows: list[dict[str, Any]] = [
        {
            "question_type": "mcq",
            "subject": "algebra",
            "topic": "determinant",
            "difficulty": "easy",
            "prompt_latex": r"Cho ma trận $A$ cấp $2$ có $\det(A) = 3$. Giá trị $\det(2A)$ là:",
            "option_a": "$6$",
            "option_b": "$12$",
            "option_c": "$9$",
            "option_d": "$3$",
            "correct_option": "B",
            "explanation": r"Ma trận cấp $2$: $\det(2A) = 2^{2}\det(A) = 4 \cdot 3 = 12$.",
            "expected_answer_latex": "",
            "expected_answer_sympy": "",
            "check_type": "",
            "subtopic": "định thức det(kA)",
        },
        {
            "question_type": "true_false",
            "subject": "algebra",
            "topic": "matrix",
            "difficulty": "medium",
            "prompt_latex": r"Ma trận đơn vị $I_{n}$ luôn khả nghịch và có $I_{n}^{-1} = I_{n}$.",
            "option_a": "",
            "option_b": "",
            "option_c": "",
            "option_d": "",
            "correct_option": "True",
            "explanation": r"Vì $I_{n} \cdot I_{n} = I_{n}$ nên $I_{n}$ khả nghịch và tự nghịch đảo.",
            "expected_answer_latex": "",
            "expected_answer_sympy": "",
            "check_type": "",
            "subtopic": "ma trận đơn vị",
        },
        {
            "question_type": "essay",
            "subject": "algebra",
            "topic": "determinant",
            "difficulty": "medium",
            "prompt_latex": r"Tính định thức của ma trận $A = \begin{pmatrix} 3 & 1 \\ 2 & 4 \end{pmatrix}$.",
            "option_a": "",
            "option_b": "",
            "option_c": "",
            "option_d": "",
            "correct_option": "",
            "explanation": "",
            "expected_answer_latex": "10",
            "expected_answer_sympy": "10",
            "check_type": "value",
            "subtopic": "định thức cấp 2",
        },
    ]

    if subject == "calculus":
        rows = calc_rows
    elif subject == "algebra":
        rows = alg_rows
    else:
        rows = [calc_rows[0], calc_rows[1], calc_rows[2], alg_rows[0], alg_rows[1], alg_rows[2]]

    json_items: list[dict[str, Any]] = []
    for r in rows:
        if r["question_type"] == "mcq":
            json_items.append(
                {
                    "question_type": "mcq",
                    "subject": r["subject"],
                    "topic": r["topic"],
                    "subtopic": r["subtopic"],
                    "difficulty": r["difficulty"],
                    "prompt_latex": r["prompt_latex"],
                    "options": [
                        {"key": "A", "label": r["option_a"]},
                        {"key": "B", "label": r["option_b"]},
                        {"key": "C", "label": r["option_c"]},
                        {"key": "D", "label": r["option_d"]},
                    ],
                    "correct_option": r["correct_option"],
                    "explanation": r["explanation"],
                }
            )
        elif r["question_type"] == "true_false":
            json_items.append(
                {
                    "question_type": "true_false",
                    "subject": r["subject"],
                    "topic": r["topic"],
                    "subtopic": r["subtopic"],
                    "difficulty": r["difficulty"],
                    "prompt_latex": r["prompt_latex"],
                    "options": [
                        {"key": "True", "label": "Đúng"},
                        {"key": "False", "label": "Sai"},
                    ],
                    "correct_option": r["correct_option"],
                    "explanation": r["explanation"],
                }
            )
        else:
            json_items.append(
                {
                    "question_type": "essay",
                    "subject": r["subject"],
                    "topic": r["topic"],
                    "subtopic": r["subtopic"],
                    "difficulty": r["difficulty"],
                    "prompt_latex": r["prompt_latex"],
                    "expected_answer_latex": r["expected_answer_latex"],
                    "expected_answer_sympy": r["expected_answer_sympy"],
                    "check_type": r["check_type"],
                }
            )

    json_payload = {
        "schema_version": "1.0.0",
        "description": "Mẫu tải câu hỏi hàng loạt Socra LMS (question_id/problem_id tùy chọn — để trống để tự sinh mã).",
        "items": json_items,
    }
    return {
        "json": json.dumps(json_payload, ensure_ascii=False, indent=2).encode("utf-8"),
        "csv": _csv_sample_bytes(rows),
    }


def _safe_filename(filename: str) -> str:
    stem = Path(filename or "submission.jpg").stem
    suffix = Path(filename or "submission.jpg").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        suffix = ".jpg"
    clean_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_") or "handwritten"
    return f"{clean_stem}_{uuid.uuid4().hex[:8]}{suffix}"


_UNSET = object()


class SocraApiClient:
    """Thin, UI-safe facade over Goi 4 (`SocraEngine`, `Database`), Auth/LMS, and Goi 3 OCR."""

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
        self._auth = AuthService(db=self._engine.db, auto_seed=True)
        self._exams_facade: Any = _UNSET
        self._learning_facade: Any = _UNSET

    @property
    def db(self) -> Database:
        return self._engine.db

    @property
    def auth(self) -> AuthService:
        return self._auth

    @property
    def exams(self) -> Any:
        """Lazy facade for Phase 7.2A ExamEngine (returns None if module is not installed)."""
        if self._exams_facade is _UNSET:
            try:
                from src.core.exam_engine import ExamEngine

                self._exams_facade = ExamEngine(db=self.db, engine=self._engine)
            except ImportError:
                self._exams_facade = None
        return self._exams_facade

    @property
    def learning(self) -> Any:
        """Lazy facade for Phase 7.2B LearningLoopService (returns None if module is not installed)."""
        if self._learning_facade is _UNSET:
            try:
                from src.core.learning_loop import LearningLoopService

                self._learning_facade = LearningLoopService(db=self.db)
            except ImportError:
                self._learning_facade = None
        return self._learning_facade

    # ------------------------------------------------------------------
    # Phase 7.1: LMS Authentication & Session Tokens
    # ------------------------------------------------------------------

    def login(self, identifier: str, password: str) -> Optional[dict[str, Any]]:
        """Authenticate username/user_id + password and return {token, user, expires_at} or None."""
        return self._auth.login(identifier=identifier, password=password)

    def validate_auth_token(self, token: str) -> Optional[dict[str, Any]]:
        """Validate a persisted session token from URL/session state against SQLite."""
        return self._auth.validate_session_token(token)

    def logout(self, token: str) -> None:
        """Revoke the active authentication token in SQLite."""
        self._auth.logout(token)

    def get_demo_accounts(self) -> list[dict[str, str]]:
        """Return safe demo credentials metadata for quick-fill buttons on the login screen."""
        return self._auth.get_demo_presets()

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

    def list_problems(
        self,
        subject: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """List problems from SQLite respecting class-scope isolation for students.

        - `actor is None`: returns only `scope='shared'` problems (preserves legacy 16-problem contract).
        - `actor['role'] == 'teacher'`: returns both shared and class-private problems.
        - `actor['role'] == 'student'`: returns `scope='shared'` plus `scope='class'` for classes
          the student is enrolled in.
        """
        if actor is None:
            return self.db.list_problems(subject=subject, include_class_scope=False)
        role = str(actor.get("role") or "")
        if role == "teacher":
            return self.db.list_problems(subject=subject, include_class_scope=True)
        enrolled_ids = [
            str(c["class_id"])
            for c in self.db.list_student_classes(str(actor.get("user_id") or ""))
            if c.get("class_id")
        ]
        return self.db.list_problems(
            subject=subject,
            include_class_scope=False,
            class_ids=enrolled_ids,
        )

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
        class_id: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> StartSessionResponse:
        """Start a Tier 1 oral-exam session via Goi 4 `SocraEngine`.

        When `precomputed_ocr` is supplied (after the student reviews/edits OCR
        output), passes a one-shot extractor returning that OCR payload so the
        Vision API is never called twice while preserving full SQLite OCR audit.
        """
        if actor is not None:
            require_student_data_access(actor, user_id)

        problem_rec = self.db.get_problem(problem_id)
        if problem_rec is not None and str(problem_rec.get("scope") or "shared") == "class":
            is_teacher = bool(actor is not None and str(actor.get("role") or "") == "teacher")
            if not is_teacher:
                target_cid = str(problem_rec.get("class_id") or "")
                enrolled_ids = {
                    str(c["class_id"])
                    for c in self.db.list_student_classes(str(user_id))
                    if c.get("class_id")
                }
                if not target_cid or target_cid not in enrolled_ids:
                    raise PermissionError("Bạn không thuộc lớp học phần sở hữu đề tự luận này.")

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
            resp = scoped_engine.start_session(
                user_id=user_id,
                problem_id=problem_id,
                subject=subject,
                image_path=image_path,
                submitted_answer_latex=submitted_answer_latex,
                submitted_reasoning=submitted_reasoning,
                student_code=student_code,
            )
        else:
            resp = self._engine.start_session(
                user_id=user_id,
                problem_id=problem_id,
                subject=subject,
                image_path=image_path,
                submitted_answer_latex=submitted_answer_latex,
                submitted_reasoning=submitted_reasoning,
                student_code=student_code,
            )

        if class_id:
            self.db.update_session(resp.session_id, class_id=class_id)
        return resp

    def submit_answer(
        self,
        session_id: str,
        answer_text: str = "",
        answer_latex: str = "",
        reasoning_text: str = "",
        tier2_template_id: Optional[str] = None,
        tier3_template_id: Optional[str] = None,
        expected_tier: Optional[int] = None,
    ) -> SubmitAnswerResponse:
        """Submit student response for the active tier (Tier 1, 2, or 3).

        Serialized per `session_id` to prevent duplicate student turns at the
        same tier when a user double-clicks the submit button.
        """
        lock = _get_session_lock(str(session_id))
        with lock:
            session = self.db.get_session(session_id)
            if session is None:
                raise ValueError(f"Session not found: {session_id!r}")
            if session.get("ready_to_finish"):
                raise DuplicateTurnError(
                    f"Phiên {session_id!r} đã hoàn tất các lượt trả lời; bấm Xem kết quả."
                )
            current_tier = int(session["current_tier"])
            if expected_tier is not None and current_tier != int(expected_tier):
                raise DuplicateTurnError(
                    f"Câu trả lời Tầng {expected_tier} của phiên {session_id!r} đã được ghi nhận."
                )
            existing_turns = self.db.get_turns(session_id)
            if any(
                t.get("role") == "student" and int(t.get("tier", 0)) == current_tier
                for t in existing_turns
            ):
                raise DuplicateTurnError(
                    f"Câu trả lời Tầng {current_tier} của phiên {session_id!r} đã được ghi nhận."
                )
            return self._engine.submit_answer(
                session_id=session_id,
                answer_text=answer_text,
                answer_latex=answer_latex,
                reasoning_text=reasoning_text,
                tier2_template_id=tier2_template_id,
                tier3_template_id=tier3_template_id,
            )

    def finish_session(self, session_id: str) -> FinishSessionResponse:
        """Finalize session, compute final 3-level understanding label, and persist.

        Also synchronizes FSRS cards in the Learning Loop when valid evidence was recorded.
        """
        resp = self._engine.finish_session(session_id=session_id)
        session = self.db.get_session(session_id)
        if session is not None and session.get("user_id"):
            self.sync_learning_loop(
                user_id=str(session["user_id"]),
                subject=str(session.get("subject") or "") or None,
            )
        return resp

    def sync_learning_loop(
        self,
        user_id: str,
        subject: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Synchronize FSRS cards after an oral session or hybrid exam completes.

        Only topics with valid evidence (`valid_attempts >= 1`) receive cards.
        """
        svc = self.learning
        if svc is None:
            return []
        try:
            return svc.sync_fsrs_cards(
                user_id=user_id,
                subject=subject,
                actor=actor,
            )
        except Exception:
            return []

    # ------------------------------------------------------------------
    # Teacher Management: Student Roster, Classes, Mandatory Questions & Final Grade
    # ------------------------------------------------------------------

    def add_student(
        self,
        user_id: str,
        full_name: str = "",
        class_name: str = "",
        password: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Register or update a student in the Teacher class roster."""
        if actor is not None:
            require_role(actor, "teacher")
        existing = self.db.get_user(user_id)
        rec = self.db.register_student(
            user_id=user_id,
            full_name=full_name,
            class_name=class_name,
        )
        updates: dict[str, Any] = {}
        if not rec.get("username"):
            updates["username"] = rec["user_id"].lower()
        if password:
            updates["password_hash"] = hash_password(password)
        elif not (existing and existing.get("password_hash")):
            updates["password_hash"] = hash_password(DEFAULT_DEMO_PASSWORD)
        if updates:
            rec = self.db.upsert_user(user_id=rec["user_id"], **updates)
        return sanitize_user(rec) or {}

    def get_student(
        self,
        user_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        """Look up a registered student profile by ID (never exposes password_hash)."""
        if actor is not None:
            require_student_data_access(actor, user_id)
        return sanitize_user(self.db.get_user(user_id))

    def list_students(
        self,
        class_name: Optional[str] = None,
        search_query: str = "",
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """List registered students with their latest session outcomes."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.list_students(class_name=class_name, search_query=search_query)

    def create_class(
        self,
        class_code: str,
        class_name: str,
        subject: str,
        teacher_id: Optional[str] = None,
        description: str = "",
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Create a course class (teacher only when actor is supplied)."""
        if actor is not None:
            require_role(actor, "teacher")
            resolved_teacher = teacher_id or str(actor["user_id"])
        else:
            resolved_teacher = teacher_id or "GV_001"
        return self.db.create_class(
            class_code=class_code,
            class_name=class_name,
            subject=subject,
            teacher_id=resolved_teacher,
            description=description,
        )

    def list_classes(
        self,
        teacher_id: Optional[str] = None,
        subject: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """List course classes (teacher only when actor is supplied)."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.list_classes(teacher_id=teacher_id, subject=subject)

    def get_class(self, class_id: str) -> Optional[dict[str, Any]]:
        """Fetch one course class by class_id."""
        return self.db.get_class(class_id)

    def enroll_student(
        self,
        class_id: str,
        student_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Enroll a student into a course class (teacher only when actor is supplied)."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.enroll_student(class_id=class_id, student_id=student_id)

    def remove_enrollment(
        self,
        class_id: str,
        student_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> bool:
        """Remove a student's enrollment from a class (teacher only when actor is supplied)."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.remove_enrollment(class_id=class_id, student_id=student_id)

    def list_class_students(
        self,
        class_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """List students enrolled in a course class (teacher only when actor is supplied)."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.list_class_students(class_id=class_id)

    def list_student_classes(
        self,
        student_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """List course classes a student is enrolled in (enforces student isolation)."""
        if actor is not None:
            require_student_data_access(actor, student_id)
        return self.db.list_student_classes(student_id=student_id)

    def list_student_sessions(
        self,
        user_id: str,
        actor: Optional[dict[str, Any]] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List oral-exam sessions for one student (enforces student isolation)."""
        if actor is not None:
            require_student_data_access(actor, user_id)
        return self.db.list_user_sessions(user_id=user_id, limit=limit)

    def set_problem_question_policy(
        self,
        problem_id: str,
        is_mandatory: bool = False,
        pinned_tier2_template_id: Optional[str] = None,
        pinned_tier3_template_id: Optional[str] = None,
        custom_tier1_question: str = "",
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Mark a problem as mandatory and/or pin specific Tier 1/2/3 questions to always ask."""
        if actor is not None:
            require_role(actor, "teacher")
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
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Save the teacher's authoritative final understanding level and 10-point score."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.set_teacher_decision(
            session_id=session_id,
            teacher_level=teacher_level,
            teacher_score_10=teacher_score_10,
            teacher_note=teacher_note,
        )

    def clear_teacher_decision(
        self,
        session_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Reset a session's teacher override back to the AI recommendation."""
        if actor is not None:
            require_role(actor, "teacher")
        return self.db.clear_teacher_decision(session_id=session_id)

    # ------------------------------------------------------------------
    # Teacher Bulk Question Upload (.json / .csv) — Shared or Class Bank
    # ------------------------------------------------------------------

    def get_question_upload_templates(self, subject: Optional[str] = None) -> dict[str, bytes]:
        """Return UTF-8 JSON and UTF-8-BOM CSV sample templates for teacher upload."""
        return build_question_upload_templates(subject=subject)

    def _default_essay_rubric(self, pid: str, topic: str) -> dict[str, Any]:
        return {
            "scale": [0, 2],
            "criteria": [
                {
                    "criterion_id": f"{pid}_R1",
                    "tier1_question": (
                        "Em hãy giải thích cơ sở toán học, điều kiện áp dụng và các bước biến đổi chính "
                        "để đi tới đáp số của bài toán này."
                    ),
                    "score_2": "Giải thích đúng bản chất toán học, nêu đầy đủ điều kiện áp dụng và biến đổi chính xác.",
                    "score_1": "Nêu được hướng làm nhưng thiếu điều kiện áp dụng hoặc lập luận chưa chặt chẽ.",
                    "score_0": "Không giải thích được hoặc dùng tính chất toán học sai.",
                    "keywords": [topic, "điều kiện", "biến đổi", "bản chất"],
                }
            ],
        }

    def _default_essay_variants(
        self,
        pid: str,
        prompt_latex: str,
        expected_latex: str,
        safe_sympy: str,
        check_type: str,
    ) -> list[dict[str, Any]]:
        return [
            {
                "template_id": f"{pid}_V1",
                "tier": 2,
                "change_type": "doi_tham_so",
                "prompt_template_latex": (
                    f"Kiểm chứng lại kết quả và nêu rõ bước biến đổi tương đương cho bài toán: {prompt_latex}"
                ),
                "params": {},
                "constraints": [],
                "answer_template_latex": expected_latex,
                "answer_template_sympy": safe_sympy,
                "check_type": check_type,
            },
            {
                "template_id": f"{pid}_V2",
                "tier": 3,
                "change_type": "xet_truong_hop_suy_bien",
                "prompt_template_latex": (
                    f"Đào sâu điều kiện áp dụng: hãy xác nhận lại đáp số chính xác và chỉ rõ giả thiết nào "
                    f"không được bỏ qua trong bài toán: {prompt_latex}"
                ),
                "params": {},
                "constraints": [],
                "answer_template_latex": expected_latex,
                "answer_template_sympy": safe_sympy,
                "check_type": check_type,
            },
        ]

    def _existing_question_ids(self) -> tuple[set[str], set[str]]:
        with self.db.connect() as conn:
            obj_ids = {
                str(r["question_id"])
                for r in conn.execute("SELECT question_id FROM objective_questions").fetchall()
            }
            prob_ids = {
                str(r["problem_id"])
                for r in conn.execute("SELECT problem_id FROM problems").fetchall()
            }
        return obj_ids, prob_ids

    def _extract_raw_upload_rows(
        self,
        file_bytes: bytes,
        filename: str,
    ) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
        """Decode raw `.json` or `.csv` upload bytes into `(row_label, raw_dict)` pairs."""
        ext = Path(filename or "").suffix.lower()
        if ext not in (".json", ".csv"):
            raise ValueError(
                f"Định dạng file '{ext or 'không rõ'}' chưa được hỗ trợ. Vui lòng dùng file .json hoặc .csv."
            )
        if not file_bytes:
            raise ValueError("File tải lên đang rỗng (0 byte).")
        if len(file_bytes) > MAX_UPLOAD_FILE_BYTES:
            raise ValueError("Dung lượng file vượt quá giới hạn 2 MB.")
        try:
            text = file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(
                "Không đọc được bảng mã file. Vui lòng lưu file theo chuẩn UTF-8 (CSV UTF-8 hoặc JSON UTF-8)."
            ) from exc

        if not text.strip():
            raise ValueError("File tải lên không chứa dữ liệu.")

        if ext == ".json":
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Cú pháp JSON không hợp lệ (dòng {exc.lineno}, cột {exc.colno}): {exc.msg}."
                ) from exc

            entries: list[tuple[str, dict[str, Any]]] = []
            if isinstance(parsed, list):
                raw_list = parsed
                for i, obj in enumerate(raw_list, start=1):
                    if not isinstance(obj, dict):
                        entries.append((f"Mục #{i}", {"__invalid_entry__": f"Phần tử phải là object JSON, nhận được {type(obj).__name__}."}))
                    else:
                        entries.append((f"Mục #{i}", obj))
            elif isinstance(parsed, dict):
                collected = False
                for key_name, default_type in (("items", ""), ("questions", ""), ("problems", "essay")):
                    bucket = parsed.get(key_name)
                    if bucket is None:
                        continue
                    collected = True
                    if not isinstance(bucket, list):
                        raise ValueError(f"Trường '{key_name}' trong file JSON phải là một mảng danh sách [...].")
                    for i, obj in enumerate(bucket, start=1):
                        label = f"{key_name}[{i}]"
                        if not isinstance(obj, dict):
                            entries.append((label, {"__invalid_entry__": f"Phần tử phải là object JSON, nhận được {type(obj).__name__}."}))
                        else:
                            copied = dict(obj)
                            if default_type and not (copied.get("item_type") or copied.get("question_type")):
                                copied["question_type"] = default_type
                            entries.append((label, copied))
                if not collected:
                    raise ValueError(
                        "File JSON phải là danh sách [...] hoặc có trường 'items', 'questions' hoặc 'problems'."
                    )
            else:
                raise ValueError("Gốc của file JSON phải là danh sách [...] hoặc object {...}.")

            if not entries:
                raise ValueError("File JSON không có câu hỏi nào.")
            return "json", entries

        # CSV parsing
        sample_head = text.splitlines()[0] if text.splitlines() else ""
        delimiter = ";" if (";" in sample_head and "," not in sample_head) else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if not reader.fieldnames:
            raise ValueError("File CSV thiếu dòng tiêu đề cột (header).")
        clean_headers = {str(h or "").strip().lower() for h in reader.fieldnames if str(h or "").strip()}
        if not clean_headers.intersection({"subject", "topic", "prompt_latex", "prompt"}):
            raise ValueError(
                "Tiêu đề cột CSV không đúng mẫu (thiếu các cột cơ bản như 'subject', 'topic', 'prompt_latex'). "
                "Hãy tải file mẫu CSV để xem cấu trúc chuẩn."
            )
        entries = []
        for line_no, row in enumerate(reader, start=2):
            norm_row: dict[str, Any] = {}
            for k, v in row.items():
                if k is None:
                    continue
                norm_row[str(k).strip().lower()] = str(v).strip() if v is not None else ""
            # Ignore completely blank trailing rows
            if not any(val for val in norm_row.values()):
                continue
            entries.append((f"Dòng {line_no}", norm_row))
        if not entries:
            raise ValueError("File CSV chỉ có dòng tiêu đề, chưa có dòng câu hỏi nào.")
        return "csv", entries

    def _validate_upload_row(
        self,
        raw: dict[str, Any],
        row_label: str,
        *,
        scope: str,
        class_info: Optional[dict[str, Any]],
        existing_obj_ids: set[str],
        existing_prob_ids: set[str],
        seen_ids: set[str],
    ) -> tuple[Optional[dict[str, Any]], list[dict[str, str]]]:
        from src.core.exam_engine import (
            VALID_CHECK_TYPES,
            VALID_DIFFICULTIES,
            _derive_safe_sympy_expr,
            _normalize_objective_options,
            _normalize_option_key,
        )

        errors: list[dict[str, str]] = []

        def fail(field: str, msg: str) -> None:
            errors.append({"row": row_label, "field": field, "error": msg})

        if "__invalid_entry__" in raw:
            fail("json", str(raw["__invalid_entry__"]))
            return None, errors

        # 1. Item type
        raw_type = str(raw.get("item_type") or raw.get("question_type") or raw.get("type") or "").strip().lower()
        if not raw_type:
            if str(raw.get("expected_answer_latex") or "").strip():
                item_type = "essay"
            elif raw.get("options") or str(raw.get("option_a") or "").strip():
                item_type = "mcq"
            else:
                item_type = ""
        else:
            item_type = _ITEM_TYPE_ALIASES.get(raw_type, "")

        if item_type not in ("mcq", "true_false", "essay"):
            fail(
                "question_type",
                f"Loại câu hỏi '{raw_type or '(trống)'}' không hợp lệ (chấp nhận: mcq, true_false, essay).",
            )

        # 2. Subject
        raw_subj = str(raw.get("subject") or "").strip()
        subj_key = _SUBJECT_ALIASES.get(raw_subj.lower(), "")
        if not subj_key and scope == "class" and class_info is not None:
            subj_key = str(class_info["subject"])
        if subj_key not in VALID_SUBJECTS:
            fail(
                "subject",
                f"Môn học '{raw_subj or '(trống)'}' không hợp lệ (chấp nhận: calculus, algebra).",
            )
        elif scope == "class" and class_info is not None and subj_key != str(class_info["subject"]):
            fail(
                "subject",
                f"Môn '{subj_key}' không khớp với môn '{class_info['subject']}' của lớp {class_info['class_code']}.",
            )

        # 3. Topic
        topic = str(raw.get("topic") or "").strip().lower()
        allowed_topics = _CANONICAL_SUBJECT_TOPICS.get(subj_key, ())
        if not topic:
            fail("topic", "Chuyên đề (topic) không được để trống.")
        elif allowed_topics and topic not in allowed_topics:
            fail(
                "topic",
                f"Chuyên đề '{topic}' không thuộc môn '{subj_key}' (hợp lệ: {', '.join(allowed_topics)}).",
            )

        # 4. Difficulty
        raw_diff = str(raw.get("difficulty") or "medium").strip().lower() or "medium"
        if raw_diff not in VALID_DIFFICULTIES:
            fail(
                "difficulty",
                f"Độ khó '{raw_diff}' không hợp lệ (chấp nhận: easy, medium, hard).",
            )

        # 5. Prompt
        prompt_latex = str(raw.get("prompt_latex") or raw.get("prompt") or "").strip()
        if not prompt_latex:
            fail("prompt_latex", "Nội dung câu hỏi (prompt_latex) không được để trống.")

        # 6. Optional custom ID (never overwrite existing items!)
        custom_id = str(
            raw.get("problem_id")
            or raw.get("question_id")
            or raw.get("custom_id")
            or raw.get("id")
            or ""
        ).strip()
        if custom_id:
            if not _CUSTOM_ID_RE.match(custom_id):
                fail(
                    "id",
                    f"Mã '{custom_id}' không hợp lệ (3–48 ký tự gồm chữ, số, '_', '-').",
                )
            elif custom_id in seen_ids:
                fail("id", f"Mã '{custom_id}' bị trùng ngay trong file tải lên.")
            elif item_type == "essay" and custom_id in existing_prob_ids:
                fail("id", f"Mã đề tự luận '{custom_id}' đã tồn tại trong cơ sở dữ liệu.")
            elif item_type in ("mcq", "true_false") and custom_id in existing_obj_ids:
                fail("id", f"Mã câu hỏi '{custom_id}' đã tồn tại trong cơ sở dữ liệu.")

        subtopic = str(raw.get("subtopic") or "").strip()
        explanation = str(raw.get("explanation") or "").strip()

        if item_type == "mcq":
            raw_opts = raw.get("options")
            if isinstance(raw_opts, list) and raw_opts:
                candidate_opts = raw_opts
            else:
                candidate_opts = []
                for letter in ("a", "b", "c", "d", "e", "f"):
                    val = str(raw.get(f"option_{letter}") or "").strip()
                    if val:
                        candidate_opts.append({"key": letter.upper(), "label": val})
            try:
                norm_options = _normalize_objective_options("mcq", candidate_opts)
            except Exception as exc:
                fail("options", str(exc))
                norm_options = []
            raw_correct = str(raw.get("correct_option") or raw.get("answer") or "").strip()
            norm_correct = _normalize_option_key("mcq", raw_correct)
            valid_keys = {o["key"] for o in norm_options}
            if not raw_correct:
                fail("correct_option", "Thiếu đáp án đúng (correct_option) cho câu trắc nghiệm.")
            elif valid_keys and norm_correct not in valid_keys:
                fail(
                    "correct_option",
                    f"Đáp án đúng '{raw_correct}' không khớp tập lựa chọn {sorted(valid_keys)}.",
                )
            if errors:
                return None, errors
            if custom_id:
                seen_ids.add(custom_id)
            return (
                {
                    "row": row_label,
                    "item_type": "mcq",
                    "custom_id": custom_id,
                    "subject": subj_key,
                    "topic": topic,
                    "subtopic": subtopic,
                    "difficulty": raw_diff,
                    "prompt_latex": prompt_latex,
                    "options": norm_options,
                    "correct_option": norm_correct,
                    "explanation": explanation,
                },
                [],
            )

        if item_type == "true_false":
            raw_opts = raw.get("options")
            try:
                norm_options = _normalize_objective_options(
                    "true_false", raw_opts if isinstance(raw_opts, list) else []
                )
            except Exception as exc:
                fail("options", str(exc))
                norm_options = [
                    {"key": "True", "label": "Đúng"},
                    {"key": "False", "label": "Sai"},
                ]
            raw_correct = str(raw.get("correct_option") or raw.get("answer") or "").strip()
            norm_correct = _normalize_option_key("true_false", raw_correct)
            if not raw_correct or norm_correct not in ("True", "False"):
                fail(
                    "correct_option",
                    f"Đáp án Đúng/Sai '{raw_correct or '(trống)'}' không hợp lệ (chấp nhận: True/False/Đúng/Sai).",
                )
            if errors:
                return None, errors
            if custom_id:
                seen_ids.add(custom_id)
            return (
                {
                    "row": row_label,
                    "item_type": "true_false",
                    "custom_id": custom_id,
                    "subject": subj_key,
                    "topic": topic,
                    "subtopic": subtopic,
                    "difficulty": raw_diff,
                    "prompt_latex": prompt_latex,
                    "options": norm_options,
                    "correct_option": norm_correct,
                    "explanation": explanation,
                },
                [],
            )

        if item_type == "essay":
            expected_latex = str(raw.get("expected_answer_latex") or raw.get("answer") or "").strip()
            expected_sympy = str(raw.get("expected_answer_sympy") or "").strip()
            check_type = str(raw.get("check_type") or "value").strip() or "value"
            if check_type not in VALID_CHECK_TYPES:
                fail(
                    "check_type",
                    f"Kiểu chấm SymPy '{check_type}' không hợp lệ (hợp lệ: {', '.join(VALID_CHECK_TYPES)}).",
                )
            if not expected_latex:
                fail("expected_answer_latex", "Thiếu đáp án chuẩn LaTeX cho đề tự luận.")
            safe_sympy = ""
            if expected_latex and check_type in VALID_CHECK_TYPES:
                try:
                    safe_sympy = _derive_safe_sympy_expr(
                        expected_latex, expected_sympy, check_type=check_type
                    )
                except Exception as exc:
                    fail("expected_answer_latex", str(exc))
            rubric = raw.get("rubric") if isinstance(raw.get("rubric"), dict) else None
            variant_templates = (
                raw.get("variant_templates") if isinstance(raw.get("variant_templates"), list) else None
            )
            if errors:
                return None, errors
            if custom_id:
                seen_ids.add(custom_id)
            return (
                {
                    "row": row_label,
                    "item_type": "essay",
                    "custom_id": custom_id,
                    "subject": subj_key,
                    "topic": topic,
                    "subtopic": subtopic,
                    "difficulty": raw_diff,
                    "prompt_latex": prompt_latex,
                    "expected_answer_latex": expected_latex,
                    "expected_answer_sympy": safe_sympy,
                    "check_type": check_type,
                    "rubric": rubric,
                    "variant_templates": variant_templates,
                },
                [],
            )

        return None, errors

    def preview_question_upload(
        self,
        file_bytes: bytes,
        filename: str,
        scope: str = "class",
        class_id: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Teacher-only: parse and row-validate a `.json` or `.csv` question upload without writing DB."""
        require_role(actor, "teacher")
        if self.exams is None:
            raise RuntimeError("Phân hệ Kho đề & Bài thi hỗn hợp hiện chưa sẵn sàng.")
        clean_scope = (scope or "").strip()
        if clean_scope not in ("shared", "class"):
            raise ValueError(f"Phạm vi kho đề không hợp lệ: {scope!r}")

        class_info: Optional[dict[str, Any]] = None
        if clean_scope == "class":
            if not class_id:
                return {
                    "ok": False,
                    "fatal_error": "Vui lòng chọn lớp học phần đích trước khi kiểm tra file tải lên.",
                    "filename": filename,
                    "file_format": Path(filename or "").suffix.lower().lstrip("."),
                    "scope": clean_scope,
                    "class_id": None,
                    "total_rows": 0,
                    "valid_items": [],
                    "errors": [],
                    "counts": {"mcq": 0, "true_false": 0, "essay": 0},
                }
            class_info = self.db.get_class(class_id)
            if class_info is None:
                return {
                    "ok": False,
                    "fatal_error": f"Không tìm thấy lớp học phần: {class_id!r}",
                    "filename": filename,
                    "file_format": Path(filename or "").suffix.lower().lstrip("."),
                    "scope": clean_scope,
                    "class_id": class_id,
                    "total_rows": 0,
                    "valid_items": [],
                    "errors": [],
                    "counts": {"mcq": 0, "true_false": 0, "essay": 0},
                }

        try:
            file_format, raw_entries = self._extract_raw_upload_rows(file_bytes, filename)
        except ValueError as exc:
            return {
                "ok": False,
                "fatal_error": str(exc),
                "filename": filename,
                "file_format": Path(filename or "").suffix.lower().lstrip("."),
                "scope": clean_scope,
                "class_id": class_info["class_id"] if class_info else None,
                "total_rows": 0,
                "valid_items": [],
                "errors": [],
                "counts": {"mcq": 0, "true_false": 0, "essay": 0},
            }

        existing_obj_ids, existing_prob_ids = self._existing_question_ids()
        seen_ids: set[str] = set()
        valid_items: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        counts = {"mcq": 0, "true_false": 0, "essay": 0}

        for row_label, raw_row in raw_entries:
            parsed_item, row_errors = self._validate_upload_row(
                raw_row,
                row_label,
                scope=clean_scope,
                class_info=class_info,
                existing_obj_ids=existing_obj_ids,
                existing_prob_ids=existing_prob_ids,
                seen_ids=seen_ids,
            )
            if row_errors:
                errors.extend(row_errors)
            elif parsed_item is not None:
                valid_items.append(parsed_item)
                counts[parsed_item["item_type"]] += 1

        return {
            "ok": bool(valid_items) and not errors,
            "fatal_error": "",
            "filename": filename,
            "file_format": file_format,
            "scope": clean_scope,
            "class_id": class_info["class_id"] if class_info else None,
            "total_rows": len(raw_entries),
            "valid_items": valid_items,
            "errors": errors,
            "counts": counts,
        }

    def import_questions(
        self,
        items: list[dict[str, Any]],
        scope: str = "class",
        class_id: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Teacher-only: re-validate and persist bulk-uploaded questions into class or shared bank."""
        teacher = require_role(actor, "teacher")
        if self.exams is None:
            raise RuntimeError("Phân hệ Kho đề & Bài thi hỗn hợp hiện chưa sẵn sàng.")
        clean_scope = (scope or "").strip()
        if clean_scope not in ("shared", "class"):
            raise ValueError(f"Phạm vi kho đề không hợp lệ: {scope!r}")
        if not items:
            raise ValueError("Không có câu hỏi hợp lệ nào để nạp vào kho đề.")

        class_info: Optional[dict[str, Any]] = None
        if clean_scope == "class":
            if not class_id:
                raise ValueError("Vui lòng chọn lớp học phần khi nạp vào kho đề riêng.")
            class_info = self.db.get_class(class_id)
            if class_info is None:
                raise ValueError(f"Không tìm thấy lớp học phần: {class_id!r}")

        existing_obj_ids, existing_prob_ids = self._existing_question_ids()
        seen_ids: set[str] = set()
        validated: list[dict[str, Any]] = []
        for idx, raw_item in enumerate(items, start=1):
            label = str(raw_item.get("row") or f"Mục #{idx}")
            parsed_item, row_errors = self._validate_upload_row(
                raw_item,
                label,
                scope=clean_scope,
                class_info=class_info,
                existing_obj_ids=existing_obj_ids,
                existing_prob_ids=existing_prob_ids,
                seen_ids=seen_ids,
            )
            if row_errors:
                first = row_errors[0]
                raise ValueError(f"{first['row']} ({first['field']}): {first['error']}")
            if parsed_item is not None:
                validated.append(parsed_item)

        created_ids: list[str] = []
        counts = {"mcq": 0, "true_false": 0, "essay": 0}
        now = utc_now_iso()
        teacher_uid = str(teacher["user_id"])

        for item in validated:
            itype = item["item_type"]
            custom_id = str(item.get("custom_id") or "").strip()

            if clean_scope == "class":
                target_cid = str(class_info["class_id"])  # type: ignore[index]
                if itype in ("mcq", "true_false"):
                    if not custom_id:
                        rec = self.exams.create_class_objective_question(
                            actor=teacher,
                            class_id=target_cid,
                            subject=item["subject"],
                            topic=item["topic"],
                            question_type=itype,
                            prompt_latex=item["prompt_latex"],
                            options=item["options"],
                            correct_option=item["correct_option"],
                            explanation=item["explanation"],
                            difficulty=item["difficulty"],
                            subtopic=item["subtopic"],
                        )
                        created_ids.append(str(rec["question_id"]))
                    else:
                        with self.db.connect() as conn:
                            conn.execute(
                                """
                                INSERT INTO objective_questions (
                                    question_id, subject, topic, subtopic, difficulty, question_type,
                                    prompt_latex, options_json, correct_option, explanation,
                                    scope, class_id, created_by, created_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'class', ?, ?, ?)
                                """,
                                (
                                    custom_id,
                                    item["subject"],
                                    item["topic"],
                                    item["subtopic"],
                                    item["difficulty"],
                                    itype,
                                    item["prompt_latex"],
                                    json.dumps(item["options"], ensure_ascii=False),
                                    item["correct_option"],
                                    item["explanation"],
                                    target_cid,
                                    teacher_uid,
                                    now,
                                ),
                            )
                        created_ids.append(custom_id)
                else:
                    if not custom_id:
                        rec = self.exams.create_class_essay_problem(
                            actor=teacher,
                            class_id=target_cid,
                            subject=item["subject"],
                            topic=item["topic"],
                            prompt_latex=item["prompt_latex"],
                            expected_answer_latex=item["expected_answer_latex"],
                            check_type=item["check_type"],
                            difficulty=item["difficulty"],
                            expected_answer_sympy=item["expected_answer_sympy"],
                            rubric=item["rubric"],
                            variant_templates=item["variant_templates"],
                            subtopic=item["subtopic"],
                        )
                        created_ids.append(str(rec["problem_id"]))
                    else:
                        rubric = item["rubric"] or self._default_essay_rubric(custom_id, item["topic"])
                        variants = item["variant_templates"] or self._default_essay_variants(
                            custom_id,
                            item["prompt_latex"],
                            item["expected_answer_latex"],
                            item["expected_answer_sympy"],
                            item["check_type"],
                        )
                        with self.db.connect() as conn:
                            conn.execute(
                                """
                                INSERT INTO problems (
                                    problem_id, subject, topic, subtopic, difficulty,
                                    prompt_latex, expected_answer_latex, expected_answer_sympy,
                                    check_type, solution_steps_json, rubric_json,
                                    variant_templates_json, is_mandatory, scope, class_id, created_by, created_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, 0, 'class', ?, ?, ?)
                                """,
                                (
                                    custom_id,
                                    item["subject"],
                                    item["topic"],
                                    item["subtopic"],
                                    item["difficulty"],
                                    item["prompt_latex"],
                                    item["expected_answer_latex"],
                                    item["expected_answer_sympy"],
                                    item["check_type"],
                                    json.dumps(rubric, ensure_ascii=False),
                                    json.dumps(variants, ensure_ascii=False),
                                    target_cid,
                                    teacher_uid,
                                    now,
                                ),
                            )
                        created_ids.append(custom_id)
            else:
                # Shared bank (scope='shared', class_id=NULL)
                if itype in ("mcq", "true_false"):
                    qid = custom_id or f"OBJ_SHD_{uuid.uuid4().hex[:8].upper()}"
                    with self.db.connect() as conn:
                        conn.execute(
                            """
                            INSERT INTO objective_questions (
                                question_id, subject, topic, subtopic, difficulty, question_type,
                                prompt_latex, options_json, correct_option, explanation,
                                scope, class_id, created_by, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'shared', NULL, ?, ?)
                            """,
                            (
                                qid,
                                item["subject"],
                                item["topic"],
                                item["subtopic"],
                                item["difficulty"],
                                itype,
                                item["prompt_latex"],
                                json.dumps(item["options"], ensure_ascii=False),
                                item["correct_option"],
                                item["explanation"],
                                teacher_uid,
                                now,
                            ),
                        )
                    created_ids.append(qid)
                else:
                    pid = custom_id or f"PROB_SHD_{uuid.uuid4().hex[:8].upper()}"
                    rubric = item["rubric"] or self._default_essay_rubric(pid, item["topic"])
                    variants = item["variant_templates"] or self._default_essay_variants(
                        pid,
                        item["prompt_latex"],
                        item["expected_answer_latex"],
                        item["expected_answer_sympy"],
                        item["check_type"],
                    )
                    with self.db.connect() as conn:
                        conn.execute(
                            """
                            INSERT INTO problems (
                                problem_id, subject, topic, subtopic, difficulty,
                                prompt_latex, expected_answer_latex, expected_answer_sympy,
                                check_type, solution_steps_json, rubric_json,
                                variant_templates_json, is_mandatory, scope, class_id, created_by, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, 0, 'shared', NULL, ?, ?)
                            """,
                            (
                                pid,
                                item["subject"],
                                item["topic"],
                                item["subtopic"],
                                item["difficulty"],
                                item["prompt_latex"],
                                item["expected_answer_latex"],
                                item["expected_answer_sympy"],
                                item["check_type"],
                                json.dumps(rubric, ensure_ascii=False),
                                json.dumps(variants, ensure_ascii=False),
                                teacher_uid,
                                now,
                            ),
                        )
                    created_ids.append(pid)

            counts[itype] += 1

        return {
            "imported_count": len(created_ids),
            "created_ids": created_ids,
            "counts": counts,
            "scope": clean_scope,
            "class_id": class_info["class_id"] if class_info else None,
            "class_code": class_info["class_code"] if class_info else None,
        }

    def upload_questions_from_file(
        self,
        file_bytes: bytes,
        filename: str,
        scope: str = "class",
        class_id: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
        skip_invalid: bool = False,
    ) -> dict[str, Any]:
        """Teacher-only convenience helper: validate then import a `.json` / `.csv` question file."""
        preview = self.preview_question_upload(
            file_bytes=file_bytes,
            filename=filename,
            scope=scope,
            class_id=class_id,
            actor=actor,
        )
        if preview["fatal_error"]:
            raise ValueError(preview["fatal_error"])
        if preview["errors"] and not skip_invalid:
            first = preview["errors"][0]
            raise ValueError(f"{first['row']} ({first['field']}): {first['error']}")
        if not preview["valid_items"]:
            raise ValueError("File không có câu hỏi hợp lệ nào để nạp.")
        result = self.import_questions(
            items=preview["valid_items"],
            scope=scope,
            class_id=class_id,
            actor=actor,
        )
        result["skipped_error_count"] = len(preview["errors"])
        result["errors"] = preview["errors"]
        return result

    # ------------------------------------------------------------------
    # Teacher Dashboard Read Queries (via Goi 4 Database API only)
    # ------------------------------------------------------------------

    def list_class_sessions(
        self,
        subject: Optional[str] = None,
        level: Optional[str] = None,
        only_flagged: bool = False,
        search_query: str = "",
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Fetch completed sessions from SQLite for the Teacher Dashboard."""
        if actor is not None:
            require_role(actor, "teacher")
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

    def get_session_evidence(
        self,
        session_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        """Fetch full auditable evidence for one session (enforces student isolation when actor is set)."""
        session = self.db.get_session(session_id)
        if session is None:
            return None
        if actor is not None:
            require_student_data_access(actor, str(session["user_id"]))
        turns = self.db.get_turns(session_id)
        evaluation = self.db.get_evaluation(session_id)
        problem = self.db.get_problem(session["problem_id"])
        student = sanitize_user(self.db.get_user(session["user_id"])) or {}
        return {
            "session": session,
            "problem": problem,
            "turns": turns,
            "evaluation": evaluation,
            "student": student,
        }
