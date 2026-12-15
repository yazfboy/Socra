"""Phase 7.2A: Multi-format Hybrid Exams, Shared/Class Question Banks & Oral Target Selection.

Supports:
- Seeded shared objective question bank (MCQ & True/False across Calculus 1 and Linear Algebra)
- Teacher-created class-private objective questions & essay problems with strict class isolation
- Hybrid exams combining MCQ, True/False, and Essay items (shared or class-scoped)
- Anti-leak stripping of answers, explanations, rubrics, and subtopics for students
- Automatic backend grading of objective items + preliminary SymPy check for essays
- Structured `exam_item_responses` persistence (with `is_valid_evidence=0` & `score_ratio=None`
  for blank / `parse_error` items so downstream Mastery Gap Map never counts them as 0%)
- Transparent 3-criteria oral target selector (`<= 2` items per exam to preserve <= 10 min SLA)
- Full 2-3 tier oral defense integration with `SocraEngine`
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Iterable, Optional

import sympy as sp
from sympy.core.relational import Relational

from src.core.auth import require_role, require_student_data_access
from src.core.db import Database
from src.core.engine import SocraEngine
from src.schemas import StartSessionResponse, VALID_SUBJECTS, utc_now_iso
from src.sympy_judge import DNE, parse_latex_safe, verify_answer
from src.sympy_judge.safe_parser import CompoundCondition, MembershipCondition, VectorBasis
from src.sympy_judge.variant_gen import eval_sympy_template

DEFAULT_OBJECTIVE_BANK_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "problems" / "objective_questions.json"
)

VALID_OBJECTIVE_TYPES = ("mcq", "true_false")
VALID_ITEM_TYPES = ("mcq", "true_false", "essay")
VALID_DIFFICULTIES = ("easy", "medium", "hard")
VALID_SCOPES = ("shared", "class")
VALID_CHECK_TYPES = (
    "value",
    "limit",
    "derivative",
    "antiderivative",
    "definite_integral",
    "matrix",
    "condition",
    "vector",
    "tuple_values",
    "nullspace_basis",
)

# Canonical 3 criteria for selecting focal essay questions for 2-3 tier oral defense
CRITERION_MANDATORY_TEACHER = "MANDATORY_TEACHER"
CRITERION_OBJECTIVE_WEAK_TOPIC = "OBJECTIVE_WEAK_TOPIC"
CRITERION_HIGH_RISK_OR_WRONG_ESSAY = "HIGH_RISK_OR_WRONG_ESSAY"

ORAL_SELECTION_CRITERIA: tuple[str, ...] = (
    CRITERION_MANDATORY_TEACHER,
    CRITERION_OBJECTIVE_WEAK_TOPIC,
    CRITERION_HIGH_RISK_OR_WRONG_ESSAY,
)

TOPIC_LABELS_VI: dict[str, str] = {
    "limit": "Giới hạn",
    "derivative": "Đạo hàm",
    "integral": "Tích phân",
    "determinant": "Định thức",
    "matrix": "Ma trận",
    "rank": "Hạng ma trận",
    "linear_system": "Hệ phương trình",
    "vector_space": "Không gian vectơ",
}

DEFAULT_MAX_ORAL_ITEMS = 2

_OBJECTIVE_SECRET_KEYS = ("correct_option", "explanation", "subtopic")
_ESSAY_SECRET_KEYS = (
    "expected_answer_latex",
    "expected_answer_sympy",
    "solution_steps_latex",
    "solution_steps_json",
    "rubric",
    "rubric_json",
    "variant_templates",
    "variant_templates_json",
    "subtopic",
    "pinned_tier2_template_id",
    "pinned_tier3_template_id",
    "custom_tier1_question",
)


def _normalize_objective_options(
    question_type: str,
    options: Iterable[Any],
) -> list[dict[str, str]]:
    """Normalize MCQ or True/False options into [{'key': ..., 'label': ...}]."""
    raw_list = list(options or [])
    if question_type == "true_false":
        if not raw_list:
            return [
                {"key": "True", "label": "Đúng"},
                {"key": "False", "label": "Sai"},
            ]
        normalized: list[dict[str, str]] = []
        for idx, opt in enumerate(raw_list):
            if isinstance(opt, dict):
                key = str(opt.get("key") or ("True" if idx == 0 else "False")).strip()
                label = str(opt.get("label") or ("Đúng" if key.lower() == "true" else "Sai")).strip()
            else:
                text = str(opt).strip()
                key = "True" if idx == 0 else "False"
                label = text or ("Đúng" if idx == 0 else "Sai")
            if key.lower() == "true":
                key = "True"
            elif key.lower() == "false":
                key = "False"
            normalized.append({"key": key, "label": label})
        return normalized

    # MCQ (expect at least 2 options, typically A/B/C/D)
    default_keys = ["A", "B", "C", "D", "E", "F"]
    normalized = []
    for idx, opt in enumerate(raw_list):
        fallback_key = default_keys[idx] if idx < len(default_keys) else str(idx + 1)
        if isinstance(opt, dict):
            key = str(opt.get("key") or fallback_key).strip().upper()
            label = str(opt.get("label") or "").strip()
        else:
            key = fallback_key
            label = str(opt).strip()
        if not label:
            raise ValueError(f"Nội dung lựa chọn {key} không được để trống.")
        normalized.append({"key": key, "label": label})

    if len(normalized) < 2:
        raise ValueError("Câu hỏi trắc nghiệm cần ít nhất 2 lựa chọn.")
    return normalized


def _normalize_option_key(question_type: str, raw_key: str) -> str:
    val = (raw_key or "").strip()
    if not val:
        return ""
    if question_type == "true_false":
        low = val.lower()
        if low in ("true", "đúng", "dung", "t", "1"):
            return "True"
        if low in ("false", "sai", "f", "0"):
            return "False"
        return val
    return val.upper()


def _strip_objective_secrets(question: dict[str, Any]) -> dict[str, Any]:
    clean = dict(question)
    for k in _OBJECTIVE_SECRET_KEYS:
        clean.pop(k, None)
    return clean


def _strip_essay_secrets(problem: dict[str, Any]) -> dict[str, Any]:
    clean = dict(problem)
    for k in _ESSAY_SECRET_KEYS:
        clean.pop(k, None)
    return clean


_REL_FUNC_NAMES: dict[type, str] = {
    sp.Eq: "Eq",
    sp.Ne: "Ne",
    sp.Gt: "Gt",
    sp.Lt: "Lt",
    sp.Ge: "Ge",
    sp.Le: "Le",
}


def _membership_to_template_str(expr: MembershipCondition) -> Optional[str]:
    v = expr.variable
    s = sp.Complement(sp.S.Reals, expr.set_expr) if expr.negated else expr.set_expr
    comp = sp.Complement(sp.S.Reals, s)
    if isinstance(comp, sp.FiniteSet) and len(comp) > 0:
        vals = sorted(comp, key=str)
        if len(vals) == 1:
            return f"Ne({v}, {sp.simplify(vals[0])})"
        return "And(" + ", ".join(f"Ne({v}, {sp.simplify(x)})" for x in vals) + ")"
    if isinstance(s, sp.FiniteSet) and len(s) > 0:
        vals = sorted(s, key=str)
        if len(vals) == 1:
            return f"Eq({v}, {sp.simplify(vals[0])})"
        return "Or(" + ", ".join(f"Eq({v}, {sp.simplify(x)})" for x in vals) + ")"
    if isinstance(s, sp.Interval):
        conds: list[str] = []
        if s.start != -sp.oo:
            op = "Gt" if s.left_open else "Ge"
            conds.append(f"{op}({v}, {sp.simplify(s.start)})")
        if s.end != sp.oo:
            op = "Lt" if s.right_open else "Le"
            conds.append(f"{op}({v}, {sp.simplify(s.end)})")
        if len(conds) == 1:
            return conds[0]
        if len(conds) == 2:
            return f"And({conds[0]}, {conds[1]})"
    return None


def _sympy_obj_to_template_str(expr: Any, check_type: str = "value") -> str:
    """Convert a parsed SymPy / safe_parser object into an `eval_sympy_template`-safe string."""
    if expr is DNE:
        return "DNE"
    if expr == sp.oo:
        return "oo"
    if expr == -sp.oo:
        return "-oo"
    if isinstance(expr, VectorBasis):
        vecs: list[str] = []
        for vec in expr.vectors:
            elems = ", ".join(str(sp.simplify(el)) for el in vec)
            vecs.append(f"({elems})")
        return "[" + ", ".join(vecs) + "]"
    if isinstance(expr, sp.MatrixBase):
        rows: list[str] = []
        for r in range(expr.rows):
            row_str = ", ".join(str(sp.simplify(expr[r, c])) for c in range(expr.cols))
            rows.append(f"[{row_str}]")
        return "Matrix([" + ", ".join(rows) + "])"
    if isinstance(expr, (tuple, sp.Tuple)):
        elems = ", ".join(str(sp.simplify(el)) for el in expr)
        if check_type == "nullspace_basis":
            return f"[({elems})]"
        return f"({elems})"
    if isinstance(expr, list) and check_type == "nullspace_basis":
        vecs = []
        for item in expr:
            if isinstance(item, sp.MatrixBase):
                elems = ", ".join(str(sp.simplify(el)) for el in item)
                vecs.append(f"({elems})")
            elif isinstance(item, (tuple, sp.Tuple)):
                elems = ", ".join(str(sp.simplify(el)) for el in item)
                vecs.append(f"({elems})")
        if vecs:
            return "[" + ", ".join(vecs) + "]"
    if isinstance(expr, Relational):
        fname = _REL_FUNC_NAMES.get(type(expr))
        if fname:
            return f"{fname}({sp.simplify(expr.lhs)}, {sp.simplify(expr.rhs)})"
    if isinstance(expr, MembershipCondition):
        converted = _membership_to_template_str(expr)
        if converted:
            return converted
    if isinstance(expr, CompoundCondition):
        op = "And" if expr.op == "and" else "Or"
        parts = [_sympy_obj_to_template_str(o, check_type=check_type) for o in expr.operands]
        return f"{op}(" + ", ".join(parts) + ")"
    return str(expr)


def _derive_safe_sympy_expr(
    expected_answer_latex: str,
    expected_answer_sympy: str = "",
    check_type: str = "value",
) -> str:
    """Resolve a SymPy-evaluable answer expression for default Tier 2/3 variant templates.

    Supports all 10 `check_type` values (`value`, `limit`, `derivative`,
    `definite_integral`, `antiderivative`, `condition`, `matrix`, `vector`,
    `tuple_values`, `nullspace_basis`).
    """
    candidate = (expected_answer_sympy or "").strip()
    if candidate:
        try:
            evaluated = eval_sympy_template(candidate, {})
            if check_type == "nullspace_basis" and isinstance(evaluated, list):
                normalized = _sympy_obj_to_template_str(evaluated, check_type=check_type)
                eval_sympy_template(normalized, {})
                return normalized
            return candidate
        except Exception:
            pass

    parsed = parse_latex_safe(expected_answer_latex)
    if parsed.get("status") == "ok" and parsed.get("expr") is not None:
        expr_str = _sympy_obj_to_template_str(parsed["expr"], check_type=check_type)
        try:
            eval_sympy_template(expr_str, {})
            return expr_str
        except Exception as exc:
            raise ValueError(
                f"Không thể chuyển đáp án LaTeX {expected_answer_latex!r} sang biểu thức SymPy hợp lệ: {exc}"
            ) from exc

    err = parsed.get("error") or "không đọc được cú pháp LaTeX"
    raise ValueError(
        f"Đáp án chuẩn LaTeX {expected_answer_latex!r} không hợp lệ với SymPy ({err}). "
        "Hãy kiểm tra lại công thức hoặc nhập thêm biểu thức SymPy."
    )


class ExamEngine:
    """Backend service for Phase 7.2A hybrid exams, shared/class banks, and oral selection."""

    def __init__(
        self,
        db: Database,
        engine: SocraEngine,
        objective_bank_path: Optional[Path] = None,
    ) -> None:
        self.db = db
        self.engine = engine
        self.objective_bank_path = (
            Path(objective_bank_path) if objective_bank_path is not None else DEFAULT_OBJECTIVE_BANK_PATH
        )
        self.seed_objective_questions()
        self.seed_default_exams()

    # ------------------------------------------------------------------
    # Seeding (idempotent)
    # ------------------------------------------------------------------

    def seed_objective_questions(self) -> int:
        """Idempotently load shared MCQ & True/False questions from JSON into SQLite."""
        if not self.objective_bank_path.exists():
            return 0
        payload = json.loads(self.objective_bank_path.read_text(encoding="utf-8"))
        questions = payload.get("questions") or []
        now = utc_now_iso()
        count = 0
        with self.db.connect() as conn:
            for q in questions:
                qtype = str(q["question_type"])
                opts = _normalize_objective_options(qtype, q.get("options") or [])
                correct = _normalize_option_key(qtype, str(q["correct_option"]))
                conn.execute(
                    """
                    INSERT INTO objective_questions (
                        question_id, subject, topic, subtopic, difficulty, question_type,
                        prompt_latex, options_json, correct_option, explanation,
                        scope, class_id, created_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'shared', NULL, 'SYSTEM', ?)
                    ON CONFLICT(question_id) DO UPDATE SET
                        subject = excluded.subject,
                        topic = excluded.topic,
                        subtopic = excluded.subtopic,
                        difficulty = excluded.difficulty,
                        question_type = excluded.question_type,
                        prompt_latex = excluded.prompt_latex,
                        options_json = excluded.options_json,
                        correct_option = excluded.correct_option,
                        explanation = excluded.explanation
                    WHERE objective_questions.scope = 'shared'
                    """,
                    (
                        str(q["question_id"]),
                        str(q["subject"]),
                        str(q["topic"]),
                        str(q.get("subtopic") or ""),
                        str(q.get("difficulty") or "medium"),
                        qtype,
                        str(q["prompt_latex"]),
                        json.dumps(opts, ensure_ascii=False),
                        correct,
                        str(q.get("explanation") or ""),
                        now,
                    ),
                )
                count += 1
        return count

    def seed_default_exams(self) -> int:
        """Idempotently create 2 shared sample hybrid exams (Calculus 1 & Linear Algebra)."""
        defaults = [
            {
                "exam_id": "EXAM_SHARED_CALC_01",
                "title": "Kiểm tra hỗn hợp Giải tích 1 (Đề mẫu dùng chung)",
                "subject": "calculus",
                "config": {
                    "max_oral_items": DEFAULT_MAX_ORAL_ITEMS,
                    "oral_sla_minutes": 10,
                    "description": "Kết hợp Trắc nghiệm, Đúng/Sai và Tự luận Giới hạn – Đạo hàm – Tích phân.",
                },
                "items": [
                    {"item_type": "mcq", "question_ref_id": "OBJ_CALC_01", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "mcq", "question_ref_id": "OBJ_CALC_05", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "true_false", "question_ref_id": "OBJ_CALC_03", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "true_false", "question_ref_id": "OBJ_CALC_11", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "essay", "question_ref_id": "CALC_01", "points": 3.0, "is_mandatory_oral": False},
                    {"item_type": "essay", "question_ref_id": "CALC_04", "points": 3.0, "is_mandatory_oral": True},
                ],
            },
            {
                "exam_id": "EXAM_SHARED_ALG_01",
                "title": "Kiểm tra hỗn hợp Đại số tuyến tính (Đề mẫu dùng chung)",
                "subject": "algebra",
                "config": {
                    "max_oral_items": DEFAULT_MAX_ORAL_ITEMS,
                    "oral_sla_minutes": 10,
                    "description": "Kết hợp Trắc nghiệm, Đúng/Sai và Tự luận Định thức – Hệ phương trình tuyến tính.",
                },
                "items": [
                    {"item_type": "mcq", "question_ref_id": "OBJ_ALG_01", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "mcq", "question_ref_id": "OBJ_ALG_04", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "true_false", "question_ref_id": "OBJ_ALG_03", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "true_false", "question_ref_id": "OBJ_ALG_06", "points": 1.0, "is_mandatory_oral": False},
                    {"item_type": "essay", "question_ref_id": "ALG_01", "points": 3.0, "is_mandatory_oral": False},
                    {"item_type": "essay", "question_ref_id": "ALG_04", "points": 3.0, "is_mandatory_oral": True},
                ],
            },
        ]

        created = 0
        now = utc_now_iso()
        with self.db.connect() as conn:
            for spec in defaults:
                existing = conn.execute(
                    "SELECT exam_id FROM exams WHERE exam_id = ?",
                    (spec["exam_id"],),
                ).fetchone()
                if existing is not None:
                    continue

                valid_items: list[dict[str, Any]] = []
                for it in spec["items"]:
                    if it["item_type"] == "essay":
                        found = conn.execute(
                            "SELECT problem_id FROM problems WHERE problem_id = ?",
                            (it["question_ref_id"],),
                        ).fetchone()
                    else:
                        found = conn.execute(
                            "SELECT question_id FROM objective_questions WHERE question_id = ?",
                            (it["question_ref_id"],),
                        ).fetchone()
                    if found is not None:
                        valid_items.append(it)

                if not valid_items:
                    continue

                conn.execute(
                    """
                    INSERT INTO exams (
                        exam_id, title, subject, scope, class_id, created_by,
                        config_json, is_published, created_at
                    ) VALUES (?, ?, ?, 'shared', NULL, 'SYSTEM', ?, 1, ?)
                    """,
                    (
                        spec["exam_id"],
                        spec["title"],
                        spec["subject"],
                        json.dumps(spec["config"], ensure_ascii=False),
                        now,
                    ),
                )
                for order_idx, it in enumerate(valid_items, start=1):
                    conn.execute(
                        """
                        INSERT INTO exam_items (
                            exam_id, item_order, item_type, question_ref_id,
                            points, is_mandatory_oral
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            spec["exam_id"],
                            order_idx,
                            it["item_type"],
                            it["question_ref_id"],
                            float(it["points"]),
                            int(bool(it["is_mandatory_oral"])),
                        ),
                    )
                created += 1
        return created

    # ------------------------------------------------------------------
    # Internal RBAC & Class Isolation Helpers
    # ------------------------------------------------------------------

    def _get_enrolled_class_ids(self, student_id: str) -> set[str]:
        clean_sid = (student_id or "").strip()
        if not clean_sid:
            return set()
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT class_id FROM class_enrollments WHERE student_id = ?",
                (clean_sid,),
            ).fetchall()
        return {str(r["class_id"]) for r in rows}

    def _require_class_access(
        self,
        actor: Optional[dict[str, Any]],
        scope: str,
        class_id: Optional[str],
    ) -> None:
        if scope == "shared":
            return
        if not actor or not isinstance(actor, dict):
            raise PermissionError("Cần đăng nhập để truy cập kho đề riêng theo lớp.")
        role = str(actor.get("role") or "")
        if role == "teacher":
            return
        if role == "student":
            enrolled = self._get_enrolled_class_ids(str(actor.get("user_id") or ""))
            if class_id and str(class_id) in enrolled:
                return
            raise PermissionError("Bạn không thuộc lớp học phần sở hữu câu hỏi/đề thi này.")
        raise PermissionError("Tài khoản không có quyền truy cập kho đề riêng theo lớp.")

    @staticmethod
    def _decode_objective_row(row: Any) -> dict[str, Any]:
        d = dict(row)
        d["options"] = json.loads(d.pop("options_json") or "[]")
        return d

    @staticmethod
    def _decode_problem_row(row: Any) -> dict[str, Any]:
        d = dict(row)
        d["solution_steps_latex"] = json.loads(d.pop("solution_steps_json") or "[]")
        d["rubric"] = json.loads(d.pop("rubric_json") or "{}")
        d["variant_templates"] = json.loads(d.pop("variant_templates_json") or "[]")
        d["is_mandatory"] = bool(d.get("is_mandatory", 0))
        d["custom_tier1_question"] = d.get("custom_tier1_question") or ""
        return d

    # ------------------------------------------------------------------
    # Shared & Class-Private Question Banks
    # ------------------------------------------------------------------

    def list_objective_questions(
        self,
        subject: Optional[str] = None,
        scope: Optional[str] = None,
        class_id: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
        include_answers: bool = False,
    ) -> list[dict[str, Any]]:
        """List objective questions respecting class isolation and student anti-leak rules."""
        is_student = bool(actor and str(actor.get("role") or "") == "student")
        enrolled_ids: set[str] = set()
        if is_student:
            include_answers = False
            enrolled_ids = self._get_enrolled_class_ids(str(actor.get("user_id") or ""))
            if class_id and str(class_id) not in enrolled_ids:
                raise PermissionError("Bạn không có quyền xem kho câu hỏi của lớp học phần khác.")

        clauses: list[str] = []
        params: list[Any] = []
        if subject:
            clauses.append("q.subject = ?")
            params.append(subject)
        if scope:
            clauses.append("q.scope = ?")
            params.append(scope)
        if class_id:
            clauses.append("q.class_id = ?")
            params.append(class_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
        SELECT q.*, c.class_code, c.class_name
        FROM objective_questions q
        LEFT JOIN classes c ON c.class_id = q.class_id
        {where_sql}
        ORDER BY CASE WHEN q.scope = 'shared' THEN 0 ELSE 1 END, q.question_id ASC
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = self._decode_objective_row(row)
            if is_student and item.get("scope") == "class":
                if str(item.get("class_id") or "") not in enrolled_ids:
                    continue
            if not include_answers:
                item = _strip_objective_secrets(item)
            results.append(item)
        return results

    def get_objective_question(
        self,
        question_id: str,
        actor: Optional[dict[str, Any]] = None,
        include_answers: bool = False,
    ) -> Optional[dict[str, Any]]:
        """Fetch a single objective question by ID with strict class isolation and anti-leak rules."""
        clean_qid = (question_id or "").strip()
        if not clean_qid:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT q.*, c.class_code, c.class_name
                FROM objective_questions q
                LEFT JOIN classes c ON c.class_id = q.class_id
                WHERE q.question_id = ?
                """,
                (clean_qid,),
            ).fetchone()
        if row is None:
            return None
        item = self._decode_objective_row(row)
        self._require_class_access(actor, str(item.get("scope") or "shared"), item.get("class_id"))
        is_student = bool(actor and str(actor.get("role") or "") == "student")
        if is_student or not include_answers:
            item = _strip_objective_secrets(item)
        return item

    def list_essay_problems(
        self,
        subject: Optional[str] = None,
        scope: Optional[str] = None,
        class_id: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
        include_answers: bool = False,
    ) -> list[dict[str, Any]]:
        """List essay problems (shared 16 Goi 1 bank + class-private problems) with isolation."""
        is_student = bool(actor and str(actor.get("role") or "") == "student")
        enrolled_ids: set[str] = set()
        if is_student:
            include_answers = False
            enrolled_ids = self._get_enrolled_class_ids(str(actor.get("user_id") or ""))
            if class_id and str(class_id) not in enrolled_ids:
                raise PermissionError("Bạn không có quyền xem kho đề tự luận của lớp học phần khác.")

        clauses: list[str] = []
        params: list[Any] = []
        if subject:
            clauses.append("p.subject = ?")
            params.append(subject)
        if scope:
            clauses.append("p.scope = ?")
            params.append(scope)
        if class_id:
            clauses.append("p.class_id = ?")
            params.append(class_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
        SELECT p.*, c.class_code, c.class_name
        FROM problems p
        LEFT JOIN classes c ON c.class_id = p.class_id
        {where_sql}
        ORDER BY CASE WHEN p.scope = 'shared' THEN 0 ELSE 1 END, p.problem_id ASC
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            item = self._decode_problem_row(row)
            if is_student and item.get("scope") == "class":
                if str(item.get("class_id") or "") not in enrolled_ids:
                    continue
            if not include_answers:
                item = _strip_essay_secrets(item)
            results.append(item)
        return results

    def create_class_objective_question(
        self,
        actor: dict[str, Any],
        class_id: str,
        subject: str,
        topic: str,
        question_type: str,
        prompt_latex: str,
        options: Iterable[Any],
        correct_option: str,
        explanation: str = "",
        difficulty: str = "medium",
        subtopic: str = "",
    ) -> dict[str, Any]:
        """Teacher-only: create a class-private MCQ or True/False question."""
        teacher = require_role(actor, "teacher")
        cls = self.db.get_class(class_id)
        if cls is None:
            raise ValueError(f"Không tìm thấy lớp học phần: {class_id!r}")
        if subject not in VALID_SUBJECTS:
            raise ValueError(f"Môn học không hợp lệ: {subject!r}")
        if question_type not in VALID_OBJECTIVE_TYPES:
            raise ValueError(f"Loại câu hỏi không hợp lệ: {question_type!r}")
        clean_topic = (topic or "").strip()
        clean_prompt = (prompt_latex or "").strip()
        if not clean_topic:
            raise ValueError("Chuyên đề (topic) không được để trống.")
        if not clean_prompt:
            raise ValueError("Nội dung câu hỏi không được để trống.")
        clean_diff = (difficulty or "medium").strip().lower()
        if clean_diff not in VALID_DIFFICULTIES:
            clean_diff = "medium"

        norm_options = _normalize_objective_options(question_type, options)
        valid_keys = {o["key"] for o in norm_options}
        norm_correct = _normalize_option_key(question_type, correct_option)
        if norm_correct not in valid_keys:
            raise ValueError(
                f"Đáp án đúng {correct_option!r} phải thuộc tập lựa chọn {sorted(valid_keys)}."
            )

        qid = f"OBJ_CLS_{uuid.uuid4().hex[:8].upper()}"
        now = utc_now_iso()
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
                    qid,
                    subject,
                    clean_topic,
                    (subtopic or "").strip(),
                    clean_diff,
                    question_type,
                    clean_prompt,
                    json.dumps(norm_options, ensure_ascii=False),
                    norm_correct,
                    (explanation or "").strip(),
                    cls["class_id"],
                    str(teacher["user_id"]),
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT q.*, c.class_code, c.class_name
                FROM objective_questions q
                LEFT JOIN classes c ON c.class_id = q.class_id
                WHERE q.question_id = ?
                """,
                (qid,),
            ).fetchone()
        return self._decode_objective_row(row)

    def create_class_essay_problem(
        self,
        actor: dict[str, Any],
        class_id: str,
        subject: str,
        topic: str,
        prompt_latex: str,
        expected_answer_latex: str,
        check_type: str = "value",
        difficulty: str = "medium",
        expected_answer_sympy: str = "",
        rubric: Optional[dict[str, Any]] = None,
        variant_templates: Optional[list[dict[str, Any]]] = None,
        subtopic: str = "",
    ) -> dict[str, Any]:
        """Teacher-only: create a class-private essay problem in `problems` (never touches shared 16)."""
        teacher = require_role(actor, "teacher")
        cls = self.db.get_class(class_id)
        if cls is None:
            raise ValueError(f"Không tìm thấy lớp học phần: {class_id!r}")
        if subject not in VALID_SUBJECTS:
            raise ValueError(f"Môn học không hợp lệ: {subject!r}")
        clean_topic = (topic or "").strip()
        clean_prompt = (prompt_latex or "").strip()
        clean_expected = (expected_answer_latex or "").strip()
        if not clean_topic:
            raise ValueError("Chuyên đề (topic) không được để trống.")
        if not clean_prompt:
            raise ValueError("Đề bài tự luận không được để trống.")
        if not clean_expected:
            raise ValueError("Đáp án chuẩn LaTeX không được để trống.")
        clean_check = (check_type or "value").strip()
        if clean_check not in VALID_CHECK_TYPES:
            raise ValueError(f"Kiểu chấm SymPy không hợp lệ: {clean_check!r}")
        clean_diff = (difficulty or "medium").strip().lower()
        if clean_diff not in VALID_DIFFICULTIES:
            clean_diff = "medium"

        pid = f"PROB_CLS_{uuid.uuid4().hex[:8].upper()}"
        safe_sympy = _derive_safe_sympy_expr(
            clean_expected,
            expected_answer_sympy,
            check_type=clean_check,
        )

        resolved_rubric = rubric or {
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
                    "keywords": [clean_topic, "điều kiện", "biến đổi", "bản chất"],
                }
            ],
        }

        resolved_variants = variant_templates or [
            {
                "template_id": f"{pid}_V1",
                "tier": 2,
                "change_type": "doi_tham_so",
                "prompt_template_latex": (
                    f"Kiểm chứng lại kết quả và nêu rõ bước biến đổi tương đương cho bài toán: {clean_prompt}"
                ),
                "params": {},
                "constraints": [],
                "answer_template_latex": clean_expected,
                "answer_template_sympy": safe_sympy,
                "check_type": clean_check,
            },
            {
                "template_id": f"{pid}_V2",
                "tier": 3,
                "change_type": "xet_truong_hop_suy_bien",
                "prompt_template_latex": (
                    f"Đào sâu điều kiện áp dụng: hãy xác nhận lại đáp số chính xác và chỉ rõ giả thiết nào "
                    f"không được bỏ qua trong bài toán: {clean_prompt}"
                ),
                "params": {},
                "constraints": [],
                "answer_template_latex": clean_expected,
                "answer_template_sympy": safe_sympy,
                "check_type": clean_check,
            },
        ]

        now = utc_now_iso()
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
                    pid,
                    subject,
                    clean_topic,
                    (subtopic or "").strip(),
                    clean_diff,
                    clean_prompt,
                    clean_expected,
                    safe_sympy,
                    clean_check,
                    json.dumps(resolved_rubric, ensure_ascii=False),
                    json.dumps(resolved_variants, ensure_ascii=False),
                    cls["class_id"],
                    str(teacher["user_id"]),
                    now,
                ),
            )
        return self.db.get_problem(pid) or {}

    # ------------------------------------------------------------------
    # Hybrid Exam Management
    # ------------------------------------------------------------------

    def create_exam(
        self,
        actor: dict[str, Any],
        title: str,
        subject: str,
        items: list[dict[str, Any]],
        scope: str = "shared",
        class_id: Optional[str] = None,
        config: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Teacher-only: create and publish a hybrid exam (MCQ + True/False + Essay)."""
        teacher = require_role(actor, "teacher")
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("Tiêu đề bài thi không được để trống.")
        if subject not in VALID_SUBJECTS:
            raise ValueError(f"Môn học không hợp lệ: {subject!r}")
        if scope not in VALID_SCOPES:
            raise ValueError(f"Phạm vi bài thi không hợp lệ: {scope!r}")
        if not items:
            raise ValueError("Bài thi cần có ít nhất 1 câu hỏi.")

        resolved_class_id: Optional[str] = None
        if scope == "class":
            if not class_id:
                raise ValueError("Bài thi riêng theo lớp cần chọn lớp học phần.")
            cls = self.db.get_class(class_id)
            if cls is None:
                raise ValueError(f"Không tìm thấy lớp học phần: {class_id!r}")
            resolved_class_id = str(cls["class_id"])

        validated_items: list[dict[str, Any]] = []
        with self.db.connect() as conn:
            for idx, raw_item in enumerate(items, start=1):
                item_type = str(raw_item.get("item_type") or "").strip()
                ref_id = str(raw_item.get("question_ref_id") or "").strip()
                if item_type not in VALID_ITEM_TYPES:
                    raise ValueError(f"Loại câu hỏi mục #{idx} không hợp lệ: {item_type!r}")
                if not ref_id:
                    raise ValueError(f"Thiếu mã câu hỏi ở mục #{idx}.")

                if item_type == "essay":
                    row = conn.execute(
                        "SELECT problem_id, scope, class_id FROM problems WHERE problem_id = ?",
                        (ref_id,),
                    ).fetchone()
                    if row is None:
                        raise ValueError(f"Không tìm thấy đề tự luận: {ref_id!r}")
                else:
                    row = conn.execute(
                        "SELECT question_id, question_type, scope, class_id FROM objective_questions WHERE question_id = ?",
                        (ref_id,),
                    ).fetchone()
                    if row is None:
                        raise ValueError(f"Không tìm thấy câu hỏi khách quan: {ref_id!r}")
                    if str(row["question_type"]) != item_type:
                        item_type = str(row["question_type"])

                # Prevent leaking a class-private question into a shared exam or another class's exam
                q_scope = str(row["scope"] or "shared")
                q_class_id = row["class_id"]
                if q_scope == "class":
                    if scope == "shared" or str(q_class_id) != str(resolved_class_id):
                        raise ValueError(
                            f"Câu hỏi riêng {ref_id!r} thuộc lớp khác, không thể gắn vào bài thi này."
                        )

                points = float(raw_item.get("points", 3.0 if item_type == "essay" else 1.0))
                if points <= 0:
                    raise ValueError("Điểm mỗi câu hỏi phải lớn hơn 0.")
                validated_items.append(
                    {
                        "item_order": idx,
                        "item_type": item_type,
                        "question_ref_id": ref_id,
                        "points": points,
                        "is_mandatory_oral": bool(raw_item.get("is_mandatory_oral", False))
                        if item_type == "essay"
                        else False,
                    }
                )

            exam_id = f"EXAM_{'CLS' if scope == 'class' else 'SHD'}_{uuid.uuid4().hex[:8].upper()}"
            cfg = dict(config or {})
            max_oral = int(cfg.get("max_oral_items", DEFAULT_MAX_ORAL_ITEMS))
            cfg["max_oral_items"] = max(1, min(DEFAULT_MAX_ORAL_ITEMS, max_oral))
            cfg.setdefault("oral_sla_minutes", 10)
            now = utc_now_iso()

            conn.execute(
                """
                INSERT INTO exams (
                    exam_id, title, subject, scope, class_id, created_by,
                    config_json, is_published, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    exam_id,
                    clean_title,
                    subject,
                    scope,
                    resolved_class_id,
                    str(teacher["user_id"]),
                    json.dumps(cfg, ensure_ascii=False),
                    now,
                ),
            )
            for it in validated_items:
                conn.execute(
                    """
                    INSERT INTO exam_items (
                        exam_id, item_order, item_type, question_ref_id,
                        points, is_mandatory_oral
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        exam_id,
                        it["item_order"],
                        it["item_type"],
                        it["question_ref_id"],
                        it["points"],
                        int(bool(it["is_mandatory_oral"])),
                    ),
                )

        return self.get_exam_detail_for_teacher(exam_id, actor=teacher)

    def _get_exam_row(self, exam_id: str) -> Optional[dict[str, Any]]:
        clean_eid = (exam_id or "").strip()
        if not clean_eid:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT e.*, c.class_code, c.class_name
                FROM exams e
                LEFT JOIN classes c ON c.class_id = e.class_id
                WHERE e.exam_id = ?
                """,
                (clean_eid,),
            ).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["config"] = json.loads(d.pop("config_json") or "{}")
        d["is_published"] = bool(d.get("is_published", 1))
        return d

    def _get_exam_items_raw(self, exam_id: str) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM exam_items WHERE exam_id = ? ORDER BY item_order ASC, item_id ASC",
                (exam_id,),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["is_mandatory_oral"] = bool(d.get("is_mandatory_oral", 0))
            items.append(d)
        return items

    def list_exams_for_user(
        self,
        actor: dict[str, Any],
        subject: Optional[str] = None,
        class_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """List exams visible to `actor` (teacher sees all; student sees shared + enrolled classes)."""
        user = require_role(actor, ("student", "teacher"))
        is_student = user["role"] == "student"
        enrolled_ids: set[str] = set()
        if is_student:
            enrolled_ids = self._get_enrolled_class_ids(str(user["user_id"]))
            if class_id and str(class_id) not in enrolled_ids:
                raise PermissionError("Bạn không có quyền xem danh sách bài thi của lớp học phần khác.")

        clauses = ["e.is_published = 1"]
        params: list[Any] = []
        if subject:
            clauses.append("e.subject = ?")
            params.append(subject)
        if class_id:
            clauses.append("e.class_id = ?")
            params.append(class_id)

        where_sql = f"WHERE {' AND '.join(clauses)}"
        sql = f"""
        SELECT e.*, c.class_code, c.class_name
        FROM exams e
        LEFT JOIN classes c ON c.class_id = e.class_id
        {where_sql}
        ORDER BY CASE WHEN e.scope = 'class' THEN 0 ELSE 1 END, e.created_at DESC, e.exam_id ASC
        """
        with self.db.connect() as conn:
            exam_rows = conn.execute(sql, params).fetchall()
            counts_rows = conn.execute(
                """
                SELECT exam_id, item_type, COUNT(*) AS cnt, SUM(points) AS pts
                FROM exam_items
                GROUP BY exam_id, item_type
                """
            ).fetchall()

        counts_by_exam: dict[str, dict[str, int]] = {}
        points_by_exam: dict[str, float] = {}
        for cr in counts_rows:
            eid = str(cr["exam_id"])
            counts_by_exam.setdefault(eid, {"mcq": 0, "true_false": 0, "essay": 0})
            counts_by_exam[eid][str(cr["item_type"])] = int(cr["cnt"])
            points_by_exam[eid] = points_by_exam.get(eid, 0.0) + float(cr["pts"] or 0.0)

        results: list[dict[str, Any]] = []
        for row in exam_rows:
            d = dict(row)
            if is_student and d.get("scope") == "class":
                if str(d.get("class_id") or "") not in enrolled_ids:
                    continue
            d["config"] = json.loads(d.pop("config_json") or "{}")
            d["is_published"] = bool(d.get("is_published", 1))
            ic = dict(counts_by_exam.get(d["exam_id"], {"mcq": 0, "true_false": 0, "essay": 0}))
            ic["total"] = ic["mcq"] + ic["true_false"] + ic["essay"]
            d["item_counts"] = ic
            d["total_points"] = round(points_by_exam.get(d["exam_id"], 0.0), 2)
            results.append(d)
        return results

    def get_exam_detail_for_teacher(self, exam_id: str, actor: dict[str, Any]) -> dict[str, Any]:
        """Teacher-only full exam view including answer keys & item metadata."""
        require_role(actor, "teacher")
        exam = self._get_exam_row(exam_id)
        if exam is None:
            raise ValueError(f"Không tìm thấy bài thi: {exam_id!r}")
        raw_items = self._get_exam_items_raw(exam_id)
        hydrated: list[dict[str, Any]] = []
        with self.db.connect() as conn:
            for it in raw_items:
                entry = dict(it)
                if it["item_type"] == "essay":
                    prob = self.db.get_problem(it["question_ref_id"])
                    entry["question"] = prob or {}
                else:
                    qrow = conn.execute(
                        "SELECT * FROM objective_questions WHERE question_id = ?",
                        (it["question_ref_id"],),
                    ).fetchone()
                    entry["question"] = self._decode_objective_row(qrow) if qrow else {}
                hydrated.append(entry)
        exam["items"] = hydrated
        return exam

    def get_exam_for_taking(self, exam_id: str, actor: dict[str, Any]) -> dict[str, Any]:
        """Fetch an exam payload safe for taking — ALWAYS strips answers, explanations, rubrics, subtopics."""
        user = require_role(actor, ("student", "teacher"))
        exam = self._get_exam_row(exam_id)
        if exam is None:
            raise ValueError(f"Không tìm thấy bài thi: {exam_id!r}")
        self._require_class_access(user, str(exam.get("scope") or "shared"), exam.get("class_id"))

        raw_items = self._get_exam_items_raw(exam_id)
        safe_items: list[dict[str, Any]] = []
        with self.db.connect() as conn:
            for it in raw_items:
                entry = dict(it)
                if it["item_type"] == "essay":
                    prob = self.db.get_problem(it["question_ref_id"]) or {}
                    entry["question"] = _strip_essay_secrets(prob)
                else:
                    qrow = conn.execute(
                        "SELECT * FROM objective_questions WHERE question_id = ?",
                        (it["question_ref_id"],),
                    ).fetchone()
                    decoded = self._decode_objective_row(qrow) if qrow else {}
                    entry["question"] = _strip_objective_secrets(decoded)
                safe_items.append(entry)

        exam["items"] = safe_items
        return exam

    # ------------------------------------------------------------------
    # Exam Attempt Lifecycle & 3-Criteria Oral Selection
    # ------------------------------------------------------------------

    def start_exam_attempt(
        self,
        exam_id: str,
        actor: dict[str, Any],
        class_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create a new `exam_attempts` row for the authenticated user."""
        user = require_role(actor, ("student", "teacher"))
        exam = self._get_exam_row(exam_id)
        if exam is None:
            raise ValueError(f"Không tìm thấy bài thi: {exam_id!r}")
        self._require_class_access(user, str(exam.get("scope") or "shared"), exam.get("class_id"))

        resolved_class_id = exam.get("class_id")
        if resolved_class_id is None and class_id:
            if user["role"] == "student":
                enrolled = self._get_enrolled_class_ids(str(user["user_id"]))
                if str(class_id) not in enrolled:
                    raise PermissionError("Bạn không thuộc lớp học phần này.")
            resolved_class_id = str(class_id)

        attempt_id = f"att_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_attempts (
                    attempt_id, exam_id, user_id, class_id, subject, status,
                    answers_json, objective_score, objective_max,
                    oral_selection_json, oral_session_ids_json, total_score,
                    started_at, submitted_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, 'in_progress', '{}', 0.0, 0.0, '[]', '[]', NULL, ?, NULL, NULL)
                """,
                (
                    attempt_id,
                    exam["exam_id"],
                    str(user["user_id"]),
                    resolved_class_id,
                    exam["subject"],
                    now,
                ),
            )
        return self._get_attempt_row(attempt_id) or {}

    def _get_attempt_row(self, attempt_id: str) -> Optional[dict[str, Any]]:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT a.*, e.title AS exam_title, e.scope AS exam_scope,
                       c.class_code, c.class_name
                FROM exam_attempts a
                JOIN exams e ON e.exam_id = a.exam_id
                LEFT JOIN classes c ON c.class_id = a.class_id
                WHERE a.attempt_id = ?
                """,
                ((attempt_id or "").strip(),),
            ).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["answers"] = json.loads(d.pop("answers_json") or "{}")
        d["oral_selection"] = json.loads(d.pop("oral_selection_json") or "[]")
        d["oral_session_ids"] = json.loads(d.pop("oral_session_ids_json") or "[]")
        return d

    def select_oral_targets(
        self,
        exam_items: list[dict[str, Any]],
        objective_results: list[dict[str, Any]],
        essay_results: dict[str, dict[str, Any]],
        max_oral_items: int = DEFAULT_MAX_ORAL_ITEMS,
    ) -> list[dict[str, Any]]:
        """Select focal essay questions for 2-3 tier oral defense using exactly 3 criteria.

        Criteria (transparent & auditable):
        1. `MANDATORY_TEACHER`: Essay flagged `is_mandatory_oral` on exam item or `problems.is_mandatory = 1`.
        2. `OBJECTIVE_WEAK_TOPIC`: Essay belongs to a `topic` where student missed >= 1 MCQ/T-F question.
        3. `HIGH_RISK_OR_WRONG_ESSAY`: Essay failed SymPy / parse_error / blank, or has medium/hard difficulty.

        Capped at `<= 2` items (`max_oral_items`) to preserve the <= 10 minute oral SLA.
        """
        essay_items = [it for it in exam_items if it.get("item_type") == "essay"]
        if not essay_items:
            return []

        cap = max(1, min(DEFAULT_MAX_ORAL_ITEMS, int(max_oral_items or DEFAULT_MAX_ORAL_ITEMS)))
        weak_topics = {
            str(r["topic"])
            for r in objective_results
            if r.get("is_valid_evidence") and r.get("is_correct") is False
        }

        scored_candidates: list[dict[str, Any]] = []
        for it in essay_items:
            pid = str(it["question_ref_id"])
            prob = self.db.get_problem(pid) or {}
            topic = str(prob.get("topic") or "")
            topic_vi = TOPIC_LABELS_VI.get(topic, topic)
            difficulty = str(prob.get("difficulty") or "medium")
            essay_res = essay_results.get(pid) or {}
            sympy_status = str(essay_res.get("sympy_status") or "skipped")
            is_blank = not str(essay_res.get("student_answer") or "").strip()

            criteria_codes: list[str] = []
            reasons: list[str] = []
            priority = 0

            # Criterion 1: Teacher mandatory oral
            if bool(it.get("is_mandatory_oral")) or bool(prob.get("is_mandatory")):
                criteria_codes.append(CRITERION_MANDATORY_TEACHER)
                reasons.append("Câu tự luận bắt buộc vấn đáp theo cấu hình giảng viên.")
                priority += 100

            # Criterion 2: Objective weak topic in the same exam
            if topic and topic in weak_topics:
                criteria_codes.append(CRITERION_OBJECTIVE_WEAK_TOPIC)
                reasons.append(
                    f"Chuyên đề '{topic_vi}' có câu sai ở phần Trắc nghiệm/Đúng-Sai nên cần vấn đáp đào sâu."
                )
                priority += 60

            # Criterion 3: High-risk / wrong / unparseable / blank essay or medium/hard verification
            if is_blank or sympy_status in ("wrong", "parse_error"):
                criteria_codes.append(CRITERION_HIGH_RISK_OR_WRONG_ESSAY)
                if is_blank:
                    reasons.append("Bài tự luận còn bỏ trống đáp số, cần vấn đáp để kiểm tra mức hiểu.")
                elif sympy_status == "parse_error":
                    reasons.append("Đáp án LaTeX chưa đọc được bằng SymPy, cần vấn đáp xác minh.")
                else:
                    reasons.append("Kết quả tự luận chưa khớp SymPy, cần vấn đáp kiểm tra bản chất.")
                priority += 40
            elif difficulty in ("hard", "medium"):
                criteria_codes.append(CRITERION_HIGH_RISK_OR_WRONG_ESSAY)
                reasons.append("Câu tự luận trọng tâm (mức trung bình/nâng cao) cần xác minh hiểu bản chất.")
                priority += 20

            scored_candidates.append(
                {
                    "problem_id": pid,
                    "topic": topic,
                    "difficulty": difficulty,
                    "item_order": int(it.get("item_order") or 0),
                    "criteria_codes": criteria_codes,
                    "reason_vi": " ".join(reasons),
                    "priority": priority,
                }
            )

        matched = [c for c in scored_candidates if c["criteria_codes"]]
        if matched:
            matched.sort(key=lambda c: (-c["priority"], c["item_order"]))
            chosen = matched[:cap]
        else:
            # All objective correct, essay easy & SymPy correct, none mandatory -> verify 1 primary essay
            scored_candidates.sort(key=lambda c: c["item_order"])
            top = dict(scored_candidates[0])
            top["criteria_codes"] = [CRITERION_HIGH_RISK_OR_WRONG_ESSAY]
            top["reason_vi"] = "Xác minh hiểu bản chất cho câu tự luận trọng tâm trong bài thi."
            top["priority"] = 10
            chosen = [top]

        return [
            {
                "problem_id": c["problem_id"],
                "topic": c["topic"],
                "difficulty": c["difficulty"],
                "criteria_codes": list(c["criteria_codes"]),
                "reason_vi": c["reason_vi"],
                "priority": c["priority"],
            }
            for c in chosen
        ]

    def submit_exam_written(
        self,
        attempt_id: str,
        actor: dict[str, Any],
        objective_answers: dict[str, str],
        essay_answers: dict[str, Any],
    ) -> dict[str, Any]:
        """Grade MCQ/True-False on backend, check essays via SymPy, persist item responses & select oral targets."""
        attempt = self._get_attempt_row(attempt_id)
        if attempt is None:
            raise ValueError(f"Không tìm thấy lượt làm bài: {attempt_id!r}")
        require_student_data_access(actor, str(attempt["user_id"]))
        if attempt["status"] != "in_progress":
            raise ValueError(f"Lượt làm bài {attempt_id!r} đã nộp phần viết (trạng thái: {attempt['status']}).")

        exam = self._get_exam_row(attempt["exam_id"])
        assert exam is not None
        raw_items = self._get_exam_items_raw(exam["exam_id"])

        obj_map = dict(objective_answers or {})
        essay_map: dict[str, dict[str, str]] = {}
        for k, v in (essay_answers or {}).items():
            if isinstance(v, dict):
                essay_map[str(k)] = {
                    "answer_latex": str(v.get("answer_latex") or "").strip(),
                    "reasoning": str(v.get("reasoning") or "").strip(),
                }
            else:
                essay_map[str(k)] = {"answer_latex": str(v or "").strip(), "reasoning": ""}

        objective_score = 0.0
        objective_max = 0.0
        objective_results: list[dict[str, Any]] = []
        essay_preliminary: dict[str, dict[str, Any]] = {}
        now = utc_now_iso()

        with self.db.connect() as conn:
            conn.execute("DELETE FROM exam_item_responses WHERE attempt_id = ?", (attempt_id,))

            for it in raw_items:
                item_type = str(it["item_type"])
                ref_id = str(it["question_ref_id"])
                points = float(it["points"])

                if item_type in ("mcq", "true_false"):
                    qrow = conn.execute(
                        "SELECT * FROM objective_questions WHERE question_id = ?",
                        (ref_id,),
                    ).fetchone()
                    if qrow is None:
                        continue
                    q = self._decode_objective_row(qrow)
                    objective_max += points

                    raw_ans = str(obj_map.get(ref_id, "") or "").strip()
                    norm_ans = _normalize_option_key(item_type, raw_ans)
                    expected = _normalize_option_key(item_type, str(q["correct_option"]))

                    if not norm_ans:
                        # Unanswered: NOT valid evidence, score_ratio MUST be None (0% != no data)
                        is_correct_db: Optional[int] = None
                        is_correct_bool: Optional[bool] = None
                        score_ratio: Optional[float] = None
                        is_valid_evidence = 0
                    else:
                        correct = norm_ans == expected
                        is_correct_db = 1 if correct else 0
                        is_correct_bool = correct
                        score_ratio = 1.0 if correct else 0.0
                        is_valid_evidence = 1
                        if correct:
                            objective_score += points

                    conn.execute(
                        """
                        INSERT INTO exam_item_responses (
                            attempt_id, user_id, subject, topic, subtopic, item_type,
                            question_ref_id, student_answer, is_correct, score_ratio,
                            sympy_status, oral_session_id, is_valid_evidence, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'skipped', NULL, ?, ?)
                        """,
                        (
                            attempt_id,
                            str(attempt["user_id"]),
                            str(q["subject"]),
                            str(q["topic"]),
                            str(q.get("subtopic") or ""),
                            item_type,
                            ref_id,
                            norm_ans,
                            is_correct_db,
                            score_ratio,
                            is_valid_evidence,
                            now,
                        ),
                    )
                    objective_results.append(
                        {
                            "question_id": ref_id,
                            "item_type": item_type,
                            "topic": str(q["topic"]),
                            "prompt_latex": str(q["prompt_latex"]),
                            "options": q["options"],
                            "student_answer": norm_ans,
                            "correct_option": expected,
                            "explanation": str(q.get("explanation") or ""),
                            "is_correct": is_correct_bool,
                            "score_ratio": score_ratio,
                            "is_valid_evidence": bool(is_valid_evidence),
                            "points": points,
                        }
                    )
                else:
                    prob = self.db.get_problem(ref_id)
                    if prob is None:
                        continue
                    payload = essay_map.get(ref_id) or {"answer_latex": "", "reasoning": ""}
                    ans_latex = payload["answer_latex"]

                    if not ans_latex:
                        sympy_status = "skipped"
                        sympy_detail = "Sinh viên để trống đáp số."
                        is_correct_db = None
                        score_ratio = None
                        is_valid_evidence = 0
                    else:
                        try:
                            verdict = verify_answer(
                                student_latex=ans_latex,
                                expected_latex=str(prob["expected_answer_latex"]),
                                subject=str(prob["subject"]),
                                check_type=str(prob["check_type"]),
                                timeout=1.4,
                            )
                            sympy_status = str(verdict.get("status") or "parse_error")
                            sympy_detail = str(verdict.get("detail") or "")
                        except Exception as exc:
                            sympy_status = "parse_error"
                            sympy_detail = f"SymPy error: {exc}"

                        if sympy_status == "parse_error":
                            # parse_error MUST NOT be counted as 0% evidence!
                            is_correct_db = None
                            score_ratio = None
                            is_valid_evidence = 0
                        else:
                            is_correct_db = 1 if sympy_status == "correct" else 0
                            score_ratio = 1.0 if sympy_status == "correct" else 0.0
                            is_valid_evidence = 1

                    conn.execute(
                        """
                        INSERT INTO exam_item_responses (
                            attempt_id, user_id, subject, topic, subtopic, item_type,
                            question_ref_id, student_answer, is_correct, score_ratio,
                            sympy_status, oral_session_id, is_valid_evidence, created_at
                        ) VALUES (?, ?, ?, ?, ?, 'essay', ?, ?, ?, ?, ?, NULL, ?, ?)
                        """,
                        (
                            attempt_id,
                            str(attempt["user_id"]),
                            str(prob["subject"]),
                            str(prob["topic"]),
                            str(prob.get("subtopic") or ""),
                            ref_id,
                            ans_latex,
                            is_correct_db,
                            score_ratio,
                            sympy_status,
                            is_valid_evidence,
                            now,
                        ),
                    )
                    essay_preliminary[ref_id] = {
                        "problem_id": ref_id,
                        "topic": str(prob["topic"]),
                        "difficulty": str(prob.get("difficulty") or "medium"),
                        "student_answer": ans_latex,
                        "student_reasoning": payload["reasoning"],
                        "sympy_status": sympy_status,
                        "sympy_detail": sympy_detail,
                        "is_valid_evidence": bool(is_valid_evidence),
                        "points": points,
                    }

        max_oral = int((exam.get("config") or {}).get("max_oral_items", DEFAULT_MAX_ORAL_ITEMS))
        oral_targets = self.select_oral_targets(
            exam_items=raw_items,
            objective_results=objective_results,
            essay_results=essay_preliminary,
            max_oral_items=max_oral,
        )

        answers_blob = {"objective": obj_map, "essay": essay_map}
        new_status = "objective_submitted" if oral_targets else "completed"
        total_score: Optional[float] = None
        completed_at: Optional[str] = None
        if not oral_targets:
            total_score = round((objective_score / objective_max) * 10.0, 2) if objective_max > 0 else 0.0
            completed_at = now

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE exam_attempts
                SET status = ?,
                    answers_json = ?,
                    objective_score = ?,
                    objective_max = ?,
                    oral_selection_json = ?,
                    total_score = ?,
                    submitted_at = ?,
                    completed_at = ?
                WHERE attempt_id = ?
                """,
                (
                    new_status,
                    json.dumps(answers_blob, ensure_ascii=False),
                    round(objective_score, 2),
                    round(objective_max, 2),
                    json.dumps(oral_targets, ensure_ascii=False),
                    total_score,
                    now,
                    completed_at,
                    attempt_id,
                ),
            )

        updated_attempt = self._get_attempt_row(attempt_id) or {}
        return {
            "attempt": updated_attempt,
            "objective_score": round(objective_score, 2),
            "objective_max": round(objective_max, 2),
            "objective_results": objective_results,
            "essay_preliminary": essay_preliminary,
            "oral_targets": oral_targets,
        }

    def start_oral_for_attempt_item(
        self,
        attempt_id: str,
        problem_id: str,
        actor: dict[str, Any],
    ) -> StartSessionResponse:
        """Launch a real 2-3 tier `SocraEngine` oral session for a selected focal essay item."""
        attempt = self._get_attempt_row(attempt_id)
        if attempt is None:
            raise ValueError(f"Không tìm thấy lượt làm bài: {attempt_id!r}")
        require_student_data_access(actor, str(attempt["user_id"]))
        if attempt["status"] not in ("objective_submitted", "oral_in_progress"):
            raise ValueError(
                f"Không thể bắt đầu vấn đáp khi lượt làm bài ở trạng thái {attempt['status']!r}."
            )

        selected_ids = {str(t["problem_id"]) for t in attempt.get("oral_selection") or []}
        if selected_ids and problem_id not in selected_ids:
            raise ValueError(f"Câu {problem_id!r} không nằm trong danh sách trọng tâm cần vấn đáp.")

        essay_answers = (attempt.get("answers") or {}).get("essay") or {}
        sub = essay_answers.get(problem_id) or {}
        submitted_latex = str(sub.get("answer_latex") or "").strip()
        submitted_reasoning = str(sub.get("reasoning") or "").strip()

        resp = self.engine.start_session(
            user_id=str(attempt["user_id"]),
            problem_id=problem_id,
            subject=str(attempt["subject"]),
            submitted_answer_latex=submitted_latex,
            submitted_reasoning=submitted_reasoning,
            student_code=str(attempt["user_id"]),
        )
        self.db.update_session(
            resp.session_id,
            exam_attempt_id=attempt_id,
            class_id=attempt.get("class_id"),
        )

        oral_ids = list(attempt.get("oral_session_ids") or [])
        if resp.session_id not in oral_ids:
            oral_ids.append(resp.session_id)

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE exam_attempts
                SET status = 'oral_in_progress',
                    oral_session_ids_json = ?
                WHERE attempt_id = ?
                """,
                (json.dumps(oral_ids, ensure_ascii=False), attempt_id),
            )
            conn.execute(
                """
                UPDATE exam_item_responses
                SET oral_session_id = ?
                WHERE attempt_id = ? AND question_ref_id = ? AND item_type = 'essay'
                """,
                (resp.session_id, attempt_id, problem_id),
            )

        return resp

    def complete_oral_for_attempt_item(
        self,
        attempt_id: str,
        session_id: str,
        actor: dict[str, Any],
    ) -> dict[str, Any]:
        """Finalize one oral session, sync its score into `exam_item_responses`, and auto-finalize attempt if done."""
        attempt = self._get_attempt_row(attempt_id)
        if attempt is None:
            raise ValueError(f"Không tìm thấy lượt làm bài: {attempt_id!r}")
        require_student_data_access(actor, str(attempt["user_id"]))

        session = self.db.get_session(session_id)
        if session is None:
            raise ValueError(f"Không tìm thấy phiên vấn đáp: {session_id!r}")
        if (
            session.get("exam_attempt_id") != attempt_id
            and session_id not in (attempt.get("oral_session_ids") or [])
        ):
            raise ValueError("Phiên vấn đáp này không thuộc lượt làm bài đang xét.")

        finish_payload: Optional[dict[str, Any]] = None
        if session["status"] != "completed":
            fin = self.engine.finish_session(session_id)
            finish_payload = fin.model_dump()
            final_score = float(fin.score_breakdown.final_score)
            understanding_level = str(fin.score_breakdown.level)
        else:
            ev = self.db.get_evaluation(session_id) or {}
            final_score = float(ev.get("final_score") or 0.0)
            understanding_level = str(ev.get("understanding_level") or "ChuaHieu")

        problem_id = str(session["problem_id"])
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE exam_item_responses
                SET oral_session_id = ?,
                    score_ratio = ?,
                    is_correct = ?,
                    is_valid_evidence = 1
                WHERE attempt_id = ? AND question_ref_id = ? AND item_type = 'essay'
                """,
                (
                    session_id,
                    round(final_score, 4),
                    1 if understanding_level == "Hieu" else 0,
                    attempt_id,
                    problem_id,
                ),
            )

        # Check if every selected oral target now has a completed oral evaluation
        refreshed = self._get_attempt_row(attempt_id) or {}
        selected_pids = [str(t["problem_id"]) for t in refreshed.get("oral_selection") or []]
        completed_pids: set[str] = set()
        for sid in refreshed.get("oral_session_ids") or []:
            srow = self.db.get_session(str(sid))
            if srow and srow.get("status") == "completed":
                completed_pids.add(str(srow["problem_id"]))

        all_completed = bool(selected_pids) and all(pid in completed_pids for pid in selected_pids)
        if all_completed:
            finalized = self.finalize_exam_attempt(attempt_id, actor=actor)
            refreshed = finalized["attempt"]

        return {
            "attempt": refreshed,
            "session_id": session_id,
            "problem_id": problem_id,
            "final_score": round(final_score, 4),
            "understanding_level": understanding_level,
            "finish_response": finish_payload,
            "all_orals_completed": all_completed,
        }

    def finalize_exam_attempt(
        self,
        attempt_id: str,
        actor: dict[str, Any],
    ) -> dict[str, Any]:
        """Compute final 10-point exam score across objective + essay/oral items and mark completed."""
        attempt = self._get_attempt_row(attempt_id)
        if attempt is None:
            raise ValueError(f"Không tìm thấy lượt làm bài: {attempt_id!r}")
        require_student_data_access(actor, str(attempt["user_id"]))

        raw_items = self._get_exam_items_raw(attempt["exam_id"])
        with self.db.connect() as conn:
            resp_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM exam_item_responses WHERE attempt_id = ? ORDER BY response_id ASC",
                    (attempt_id,),
                ).fetchall()
            ]
        resp_by_key = {(str(r["item_type"]), str(r["question_ref_id"])): r for r in resp_rows}

        earned_points = 0.0
        total_max_points = 0.0
        for it in raw_items:
            pts = float(it["points"])
            total_max_points += pts
            r = resp_by_key.get((str(it["item_type"]), str(it["question_ref_id"])))
            if r is not None and r.get("score_ratio") is not None:
                earned_points += pts * max(0.0, min(1.0, float(r["score_ratio"])))

        total_score_10 = round((earned_points / total_max_points) * 10.0, 2) if total_max_points > 0 else 0.0
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE exam_attempts
                SET status = 'completed',
                    total_score = ?,
                    completed_at = COALESCE(completed_at, ?)
                WHERE attempt_id = ?
                """,
                (total_score_10, now, attempt_id),
            )

        return self.get_attempt_detail(attempt_id, actor=actor) or {}

    def get_attempt_detail(
        self,
        attempt_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        """Fetch full exam attempt detail including item responses and oral evaluations."""
        attempt = self._get_attempt_row(attempt_id)
        if attempt is None:
            return None
        if actor is not None:
            require_student_data_access(actor, str(attempt["user_id"]))

        with self.db.connect() as conn:
            responses = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM exam_item_responses WHERE attempt_id = ? ORDER BY response_id ASC",
                    (attempt_id,),
                ).fetchall()
            ]

        oral_sessions: list[dict[str, Any]] = []
        for sid in attempt.get("oral_session_ids") or []:
            srow = self.db.get_session(str(sid))
            if srow is None:
                continue
            ev = self.db.get_evaluation(str(sid))
            oral_sessions.append(
                {
                    "session_id": str(sid),
                    "problem_id": str(srow["problem_id"]),
                    "status": str(srow["status"]),
                    "final_score": float(ev["final_score"]) if ev else None,
                    "understanding_level": str(ev["understanding_level"]) if ev else None,
                    "summary_feedback": str(ev.get("summary_feedback") or "") if ev else "",
                }
            )

        return {
            "attempt": attempt,
            "responses": responses,
            "oral_sessions": oral_sessions,
        }

    def list_student_attempts(
        self,
        user_id: str,
        actor: Optional[dict[str, Any]] = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """List exam attempts for a single student (enforces student data isolation)."""
        if actor is not None:
            require_student_data_access(actor, user_id)
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            return []
        sql = """
        SELECT a.*, e.title AS exam_title, e.scope AS exam_scope,
               c.class_code, c.class_name
        FROM exam_attempts a
        JOIN exams e ON e.exam_id = a.exam_id
        LEFT JOIN classes c ON c.class_id = a.class_id
        WHERE a.user_id = ?
        ORDER BY COALESCE(a.completed_at, a.submitted_at, a.started_at) DESC
        LIMIT ?
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, (clean_uid, int(limit))).fetchall()
        results: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["answers"] = json.loads(d.pop("answers_json") or "{}")
            d["oral_selection"] = json.loads(d.pop("oral_selection_json") or "[]")
            d["oral_session_ids"] = json.loads(d.pop("oral_session_ids_json") or "[]")
            results.append(d)
        return results
