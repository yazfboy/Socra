"""SQLite persistence layer for Socra Backend Core (Goi 4).

Manages the 5 tables defined in ``src/core/schema.sql``:
``users``, ``problems``, ``sessions``, ``turns``, and ``evaluations``.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from src.schemas import VALID_SUBJECTS, utc_now_iso

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "socra.db"
DEFAULT_PROBLEMS_DIR = Path(__file__).resolve().parents[2] / "data" / "problems"


def hash_identifier(raw_value: str) -> str:
    """One-way SHA-256 hash for anonymizing student IDs or raw inputs."""
    return hashlib.sha256(raw_value.strip().encode("utf-8")).hexdigest()[:24]


class Database:
    """Thin, safe SQLite repository for Socra sessions, turns, and evaluations."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: Optional[sqlite3.Connection] = None
        if str(db_path) == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
            self._memory_conn.execute("PRAGMA foreign_keys = ON;")
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self._memory_conn is not None:
            try:
                yield self._memory_conn
                self._memory_conn.commit()
            except Exception:
                self._memory_conn.rollback()
                raise
            return

        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def close(self) -> None:
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None

    def init_db(self, schema_path: Path = SCHEMA_PATH) -> None:
        """Create all 5 tables and indexes from schema.sql, and migrate legacy DBs safely."""
        sql = Path(schema_path).read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.executescript(sql)
            self._migrate_columns(conn)

    @staticmethod
    def _migrate_columns(conn: sqlite3.Connection) -> None:
        """Idempotently add new columns when opening an older SQLite database."""
        migrations: list[tuple[str, str, str]] = [
            ("users", "full_name", "TEXT NOT NULL DEFAULT ''"),
            ("users", "class_name", "TEXT NOT NULL DEFAULT ''"),
            ("users", "username", "TEXT"),
            ("users", "role", "TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'teacher'))"),
            ("users", "password_hash", "TEXT NOT NULL DEFAULT ''"),
            ("users", "is_active", "INTEGER NOT NULL DEFAULT 1"),
            ("problems", "is_mandatory", "INTEGER NOT NULL DEFAULT 0"),
            ("problems", "pinned_tier2_template_id", "TEXT"),
            ("problems", "pinned_tier3_template_id", "TEXT"),
            ("problems", "custom_tier1_question", "TEXT NOT NULL DEFAULT ''"),
            ("problems", "scope", "TEXT NOT NULL DEFAULT 'shared' CHECK (scope IN ('shared', 'class'))"),
            ("problems", "class_id", "TEXT"),
            ("problems", "created_by", "TEXT"),
            ("sessions", "class_id", "TEXT"),
            ("sessions", "exam_attempt_id", "TEXT"),
            (
                "evaluations",
                "teacher_level",
                "TEXT CHECK (teacher_level IS NULL OR teacher_level IN ('Hieu', 'ChuaChac', 'ChuaHieu'))",
            ),
            ("evaluations", "teacher_score_10", "REAL"),
            ("evaluations", "teacher_note", "TEXT NOT NULL DEFAULT ''"),
            ("evaluations", "teacher_decided_at", "TEXT"),
        ]
        existing_cache: dict[str, set[str]] = {}
        for table, column, ddl in migrations:
            if table not in existing_cache:
                cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
                existing_cache[table] = {str(r["name"]) for r in cols}
            if column not in existing_cache[table]:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                existing_cache[table].add(column)

        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower "
            "ON users(LOWER(username)) WHERE username IS NOT NULL AND username != ''"
        )

    # ------------------------------------------------------------------
    # Users & Student Roster (PII-safe for ML export)
    # ------------------------------------------------------------------

    def upsert_user(
        self,
        user_id: str,
        student_code: Optional[str] = None,
        display_name_redacted: str = "[STUDENT]",
        full_name: Optional[str] = None,
        class_name: Optional[str] = None,
        username: Optional[str] = None,
        role: Optional[str] = None,
        password_hash: Optional[str] = None,
        is_active: Optional[int] = None,
    ) -> dict[str, Any]:
        """Insert or return a user record (preserves existing roster/auth metadata if omitted)."""
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            raise ValueError("user_id must be non-empty")
        if role is not None and role not in ("student", "teacher"):
            raise ValueError(f"Invalid role: {role!r}")
        clean_username = username.strip() if isinstance(username, str) and username.strip() else None
        code_hash = hash_identifier(student_code or clean_uid)
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (
                    user_id, student_code_hash, display_name_redacted, full_name, class_name,
                    username, role, password_hash, is_active, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_uid,
                    code_hash,
                    display_name_redacted,
                    (full_name or "").strip(),
                    (class_name or "").strip(),
                    clean_username,
                    role or "student",
                    password_hash if password_hash is not None else "",
                    1 if is_active is None else int(bool(is_active)),
                    now,
                ),
            )
            updates: list[str] = []
            params: list[Any] = []
            if full_name is not None:
                updates.append("full_name = ?")
                params.append(full_name.strip())
            if class_name is not None:
                updates.append("class_name = ?")
                params.append(class_name.strip())
            if username is not None:
                updates.append("username = ?")
                params.append(clean_username)
            if role is not None:
                updates.append("role = ?")
                params.append(role)
            if password_hash is not None:
                updates.append("password_hash = ?")
                params.append(password_hash)
            if is_active is not None:
                updates.append("is_active = ?")
                params.append(int(bool(is_active)))
            if updates:
                params.append(clean_uid)
                conn.execute(
                    f"UPDATE users SET {', '.join(updates)} WHERE user_id = ?",
                    params,
                )
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (clean_uid,)
            ).fetchone()
        return dict(row) if row else {}

    def get_user(self, user_id: str) -> Optional[dict[str, Any]]:
        """Fetch a registered user record by user_id."""
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (clean_uid,)
            ).fetchone()
        return dict(row) if row else None

    def get_user_by_identifier(self, identifier: str) -> Optional[dict[str, Any]]:
        """Fetch a user by exact user_id or case-insensitive username."""
        ident = (identifier or "").strip()
        if not ident:
            return None
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM users
                WHERE user_id = ? OR (username IS NOT NULL AND LOWER(username) = LOWER(?))
                LIMIT 1
                """,
                (ident, ident),
            ).fetchone()
        return dict(row) if row else None

    def register_student(
        self,
        user_id: str,
        full_name: str = "",
        class_name: str = "",
        student_code: Optional[str] = None,
    ) -> dict[str, Any]:
        """Register or update a student in the class roster."""
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            raise ValueError("Mã sinh viên không được để trống.")
        return self.upsert_user(
            user_id=clean_uid,
            student_code=student_code or clean_uid,
            full_name=full_name,
            class_name=class_name,
        )

    def list_students(
        self,
        class_name: Optional[str] = None,
        search_query: str = "",
    ) -> list[dict[str, Any]]:
        """List all registered students with their latest oral exam summary."""
        sql = """
        SELECT
            u.user_id,
            u.student_code_hash,
            u.full_name,
            u.class_name,
            u.created_at,
            COUNT(e.session_id) AS completed_sessions,
            (
                SELECT e2.problem_id FROM evaluations e2
                WHERE e2.user_id = u.user_id
                ORDER BY e2.created_at DESC LIMIT 1
            ) AS latest_problem_id,
            (
                SELECT COALESCE(e2.teacher_level, e2.understanding_level) FROM evaluations e2
                WHERE e2.user_id = u.user_id
                ORDER BY e2.created_at DESC LIMIT 1
            ) AS latest_level,
            (
                SELECT e2.final_score FROM evaluations e2
                WHERE e2.user_id = u.user_id
                ORDER BY e2.created_at DESC LIMIT 1
            ) AS latest_ai_score,
            (
                SELECT e2.teacher_score_10 FROM evaluations e2
                WHERE e2.user_id = u.user_id
                ORDER BY e2.created_at DESC LIMIT 1
            ) AS latest_teacher_score_10
        FROM users u
        LEFT JOIN evaluations e ON e.user_id = u.user_id
        WHERE COALESCE(u.role, 'student') = 'student'
        GROUP BY u.user_id
        ORDER BY u.created_at DESC, u.user_id ASC
        """
        with self.connect() as conn:
            rows = [dict(r) for r in conn.execute(sql).fetchall()]

        q = (search_query or "").strip().lower()
        cls_filter = (class_name or "").strip()
        filtered: list[dict[str, Any]] = []
        for row in rows:
            if cls_filter and cls_filter != "all" and row.get("class_name", "") != cls_filter:
                continue
            if q:
                hay = " ".join(
                    str(row.get(k) or "") for k in ("user_id", "full_name", "class_name", "latest_problem_id")
                ).lower()
                if q not in hay:
                    continue
            filtered.append(row)
        return filtered

    # ------------------------------------------------------------------
    # Problems (synced from Goi 1 JSON banks)
    # ------------------------------------------------------------------

    def upsert_problem(self, problem: dict[str, Any]) -> None:
        """Insert or update a Goi 1 problem into the `problems` table."""
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO problems (
                    problem_id, subject, topic, subtopic, difficulty,
                    prompt_latex, expected_answer_latex, expected_answer_sympy,
                    check_type, solution_steps_json, rubric_json,
                    variant_templates_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(problem_id) DO UPDATE SET
                    subject = excluded.subject,
                    topic = excluded.topic,
                    subtopic = excluded.subtopic,
                    difficulty = excluded.difficulty,
                    prompt_latex = excluded.prompt_latex,
                    expected_answer_latex = excluded.expected_answer_latex,
                    expected_answer_sympy = excluded.expected_answer_sympy,
                    check_type = excluded.check_type,
                    solution_steps_json = excluded.solution_steps_json,
                    rubric_json = excluded.rubric_json,
                    variant_templates_json = excluded.variant_templates_json
                """,
                (
                    problem["problem_id"],
                    problem["subject"],
                    problem.get("topic", ""),
                    problem.get("subtopic", ""),
                    problem.get("difficulty", "medium"),
                    problem["prompt_latex"],
                    problem["expected_answer_latex"],
                    problem.get("expected_answer_sympy", ""),
                    problem["check_type"],
                    json.dumps(problem.get("solution_steps_latex", []), ensure_ascii=False),
                    json.dumps(problem.get("rubric", {}), ensure_ascii=False),
                    json.dumps(problem.get("variant_templates", []), ensure_ascii=False),
                    now,
                ),
            )

    def seed_problems_from_dir(self, problems_dir: str | Path = DEFAULT_PROBLEMS_DIR) -> int:
        """Load `problems_calculus.json` and `problems_algebra.json` into SQLite."""
        base = Path(problems_dir)
        count = 0
        for filename in ("problems_calculus.json", "problems_algebra.json"):
            fpath = base / filename
            if not fpath.exists():
                continue
            payload = json.loads(fpath.read_text(encoding="utf-8"))
            for prob in payload.get("problems", []):
                self.upsert_problem(prob)
                count += 1
        return count

    def get_problem(self, problem_id: str) -> Optional[dict[str, Any]]:
        """Fetch a full problem dict (with parsed JSON fields) by problem_id."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM problems WHERE problem_id = ?", (problem_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["solution_steps_latex"] = json.loads(d.pop("solution_steps_json") or "[]")
        d["rubric"] = json.loads(d.pop("rubric_json") or "{}")
        d["variant_templates"] = json.loads(d.pop("variant_templates_json") or "[]")
        d["is_mandatory"] = bool(d.get("is_mandatory", 0))
        d["custom_tier1_question"] = d.get("custom_tier1_question") or ""
        return d

    def list_problems(
        self,
        subject: Optional[str] = None,
        *,
        include_class_scope: bool = False,
        class_ids: Optional[Iterable[str]] = None,
    ) -> list[dict[str, Any]]:
        """List problems filtered by subject and class-scope isolation.

        By default (`include_class_scope=False, class_ids=None`) returns only
        `scope='shared'` problems so class-private essays never leak.
        """
        clauses: list[str] = []
        params: list[Any] = []
        if subject:
            clauses.append("subject = ?")
            params.append(subject)

        if not include_class_scope:
            clean_cids = [str(cid).strip() for cid in (class_ids or []) if str(cid).strip()]
            if clean_cids:
                placeholders = ", ".join("?" for _ in clean_cids)
                clauses.append(
                    f"(COALESCE(scope, 'shared') = 'shared' OR (scope = 'class' AND class_id IN ({placeholders})))"
                )
                params.extend(clean_cids)
            else:
                clauses.append("COALESCE(scope, 'shared') = 'shared'")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM problems {where_sql} ORDER BY problem_id"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            d["solution_steps_latex"] = json.loads(d.pop("solution_steps_json") or "[]")
            d["rubric"] = json.loads(d.pop("rubric_json") or "{}")
            d["variant_templates"] = json.loads(d.pop("variant_templates_json") or "[]")
            d["is_mandatory"] = bool(d.get("is_mandatory", 0))
            d["custom_tier1_question"] = d.get("custom_tier1_question") or ""
            results.append(d)
        return results

    def set_problem_question_policy(
        self,
        problem_id: str,
        is_mandatory: bool = False,
        pinned_tier2_template_id: Optional[str] = None,
        pinned_tier3_template_id: Optional[str] = None,
        custom_tier1_question: str = "",
    ) -> dict[str, Any]:
        """Pin mandatory question settings for a problem (teacher control)."""
        problem = self.get_problem(problem_id)
        if problem is None:
            raise ValueError(f"Unknown problem_id: {problem_id!r}")

        templates = problem.get("variant_templates") or []
        t2_ids = {t["template_id"] for t in templates if int(t.get("tier", 0)) == 2}
        t3_ids = {t["template_id"] for t in templates if int(t.get("tier", 0)) == 3}

        clean_t2 = (pinned_tier2_template_id or "").strip() or None
        clean_t3 = (pinned_tier3_template_id or "").strip() or None
        clean_t1 = (custom_tier1_question or "").strip()

        if clean_t2 is not None and clean_t2 not in t2_ids:
            raise ValueError(f"Invalid Tier 2 template_id {clean_t2!r} for {problem_id}")
        if clean_t3 is not None and clean_t3 not in t3_ids:
            raise ValueError(f"Invalid Tier 3 template_id {clean_t3!r} for {problem_id}")

        with self.connect() as conn:
            conn.execute(
                """
                UPDATE problems
                SET is_mandatory = ?,
                    pinned_tier2_template_id = ?,
                    pinned_tier3_template_id = ?,
                    custom_tier1_question = ?
                WHERE problem_id = ?
                """,
                (int(bool(is_mandatory)), clean_t2, clean_t3, clean_t1, problem_id),
            )
        return self.get_problem(problem_id) or {}

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    def create_session(self, session_data: dict[str, Any]) -> dict[str, Any]:
        """Insert a new oral examination session."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    session_id, user_id, problem_id, subject, status,
                    current_tier, submission_mode, ocr_image_path, ocr_result_json,
                    submitted_answer_latex, submitted_reasoning, initial_sympy_status,
                    active_variant_json, tier3_triggered, tier3_reason,
                    ready_to_finish, class_id, exam_attempt_id, started_at, finished_at,
                    total_duration_ms, total_llm_latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_data["session_id"],
                    session_data["user_id"],
                    session_data["problem_id"],
                    session_data["subject"],
                    session_data.get("status", "in_progress"),
                    session_data.get("current_tier", 1),
                    session_data.get("submission_mode", "text"),
                    session_data.get("ocr_image_path"),
                    json.dumps(session_data["ocr_result"], ensure_ascii=False)
                    if session_data.get("ocr_result") is not None
                    else None,
                    session_data.get("submitted_answer_latex", ""),
                    session_data.get("submitted_reasoning", ""),
                    session_data.get("initial_sympy_status", "skipped"),
                    json.dumps(session_data["active_variant"], ensure_ascii=False)
                    if session_data.get("active_variant") is not None
                    else None,
                    int(bool(session_data.get("tier3_triggered", False))),
                    session_data.get("tier3_reason"),
                    int(bool(session_data.get("ready_to_finish", False))),
                    session_data.get("class_id"),
                    session_data.get("exam_attempt_id"),
                    session_data.get("started_at", utc_now_iso()),
                    session_data.get("finished_at"),
                    float(session_data.get("total_duration_ms", 0.0)),
                    float(session_data.get("total_llm_latency_ms", 0.0)),
                ),
            )
        return self.get_session(session_data["session_id"]) or {}

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]:
        """Retrieve a session record with decoded JSON fields."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["ocr_result"] = (
            json.loads(d["ocr_result_json"]) if d.get("ocr_result_json") else None
        )
        d["active_variant"] = (
            json.loads(d["active_variant_json"]) if d.get("active_variant_json") else None
        )
        d["tier3_triggered"] = bool(d.get("tier3_triggered", 0))
        d["ready_to_finish"] = bool(d.get("ready_to_finish", 0))
        return d

    def update_session(self, session_id: str, **fields: Any) -> Optional[dict[str, Any]]:
        """Update allowed fields on a session."""
        if not fields:
            return self.get_session(session_id)

        allowed = {
            "status",
            "current_tier",
            "active_variant",
            "tier3_triggered",
            "tier3_reason",
            "ready_to_finish",
            "class_id",
            "exam_attempt_id",
            "finished_at",
            "total_duration_ms",
            "total_llm_latency_ms",
        }
        assignments: list[str] = []
        values: list[Any] = []
        for key, val in fields.items():
            if key not in allowed:
                raise ValueError(f"Unsupported session field: {key!r}")
            if key == "active_variant":
                assignments.append("active_variant_json = ?")
                values.append(
                    json.dumps(val, ensure_ascii=False) if val is not None else None
                )
            elif key in ("tier3_triggered", "ready_to_finish"):
                assignments.append(f"{key} = ?")
                values.append(int(bool(val)))
            else:
                assignments.append(f"{key} = ?")
                values.append(val)

        values.append(session_id)
        sql = f"UPDATE sessions SET {', '.join(assignments)} WHERE session_id = ?"
        with self.connect() as conn:
            conn.execute(sql, values)
        return self.get_session(session_id)

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    def add_turn(self, turn_data: dict[str, Any]) -> int:
        """Insert a turn into `turns` and return its autoincrement turn_id."""
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO turns (
                    session_id, turn_no, tier, role, prompt_text,
                    variant_id, variant_params_json, expected_answer_latex, check_type,
                    student_raw_hash, student_sanitized_input, student_answer_latex,
                    student_reasoning, injection_flagged, injection_flags_json,
                    pii_redacted, sympy_status, sympy_detail, sympy_time_ms,
                    rubric_score, reasoning_valid, contradiction_detected,
                    llm_feedback, llm_latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn_data["session_id"],
                    int(turn_data["turn_no"]),
                    int(turn_data["tier"]),
                    turn_data.get("role", "student"),
                    turn_data.get("prompt_text", ""),
                    turn_data.get("variant_id"),
                    json.dumps(turn_data.get("variant_params") or {}, ensure_ascii=False),
                    turn_data.get("expected_answer_latex"),
                    turn_data.get("check_type"),
                    turn_data.get("student_raw_hash", ""),
                    turn_data.get("student_sanitized_input", ""),
                    turn_data.get("student_answer_latex", ""),
                    turn_data.get("student_reasoning", ""),
                    int(bool(turn_data.get("injection_flagged", False))),
                    json.dumps(turn_data.get("injection_flags") or [], ensure_ascii=False),
                    int(bool(turn_data.get("pii_redacted", False))),
                    turn_data.get("sympy_status", "skipped"),
                    turn_data.get("sympy_detail", ""),
                    float(turn_data.get("sympy_time_ms", 0.0)),
                    turn_data.get("rubric_score"),
                    None
                    if turn_data.get("reasoning_valid") is None
                    else int(bool(turn_data["reasoning_valid"])),
                    int(bool(turn_data.get("contradiction_detected", False))),
                    turn_data.get("llm_feedback", ""),
                    float(turn_data.get("llm_latency_ms", 0.0)),
                    turn_data.get("created_at", utc_now_iso()),
                ),
            )
            return int(cur.lastrowid)

    def get_turns(self, session_id: str) -> list[dict[str, Any]]:
        """Return ordered turns for a session with decoded JSON fields."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM turns WHERE session_id = ? ORDER BY turn_no ASC, turn_id ASC",
                (session_id,),
            ).fetchall()
        turns: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            d["variant_params"] = json.loads(d.pop("variant_params_json") or "{}")
            d["injection_flags"] = json.loads(d.pop("injection_flags_json") or "[]")
            d["injection_flagged"] = bool(d.get("injection_flagged", 0))
            d["pii_redacted"] = bool(d.get("pii_redacted", 0))
            d["reasoning_valid"] = (
                None if d.get("reasoning_valid") is None else bool(d["reasoning_valid"])
            )
            d["contradiction_detected"] = bool(d.get("contradiction_detected", 0))
            turns.append(d)
        return turns

    # ------------------------------------------------------------------
    # Evaluations & ML Export Query
    # ------------------------------------------------------------------

    def save_evaluation(self, eval_data: dict[str, Any]) -> dict[str, Any]:
        """Insert or update a session evaluation in `evaluations`."""
        now = eval_data.get("created_at", utc_now_iso())
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO evaluations (
                    session_id, user_id, problem_id, subject,
                    tier1_score, tier2_score, tier3_score, final_score,
                    understanding_level, tier3_triggered, contradiction_flags_json,
                    injection_count, sympy_parse_error_count, ocr_error_flags_json,
                    total_duration_ms, total_llm_latency_ms, summary_feedback, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    tier1_score = excluded.tier1_score,
                    tier2_score = excluded.tier2_score,
                    tier3_score = excluded.tier3_score,
                    final_score = excluded.final_score,
                    understanding_level = excluded.understanding_level,
                    tier3_triggered = excluded.tier3_triggered,
                    contradiction_flags_json = excluded.contradiction_flags_json,
                    injection_count = excluded.injection_count,
                    sympy_parse_error_count = excluded.sympy_parse_error_count,
                    ocr_error_flags_json = excluded.ocr_error_flags_json,
                    total_duration_ms = excluded.total_duration_ms,
                    total_llm_latency_ms = excluded.total_llm_latency_ms,
                    summary_feedback = excluded.summary_feedback
                """,
                (
                    eval_data["session_id"],
                    eval_data["user_id"],
                    eval_data["problem_id"],
                    eval_data["subject"],
                    float(eval_data.get("tier1_score", 0.0)),
                    float(eval_data.get("tier2_score", 0.0)),
                    None
                    if eval_data.get("tier3_score") is None
                    else float(eval_data["tier3_score"]),
                    float(eval_data.get("final_score", 0.0)),
                    eval_data["understanding_level"],
                    int(bool(eval_data.get("tier3_triggered", False))),
                    json.dumps(eval_data.get("contradiction_flags") or [], ensure_ascii=False),
                    int(eval_data.get("injection_count", 0)),
                    int(eval_data.get("sympy_parse_error_count", 0)),
                    json.dumps(eval_data.get("ocr_error_flags") or [], ensure_ascii=False),
                    float(eval_data.get("total_duration_ms", 0.0)),
                    float(eval_data.get("total_llm_latency_ms", 0.0)),
                    eval_data.get("summary_feedback", ""),
                    now,
                ),
            )
        return self.get_evaluation(eval_data["session_id"]) or {}

    def get_evaluation(self, session_id: str) -> Optional[dict[str, Any]]:
        """Fetch an evaluation row by session_id."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM evaluations WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["tier3_triggered"] = bool(d.get("tier3_triggered", 0))
        d["contradiction_flags"] = json.loads(d.pop("contradiction_flags_json") or "[]")
        d["ocr_error_flags"] = json.loads(d.pop("ocr_error_flags_json") or "[]")
        d["teacher_note"] = d.get("teacher_note") or ""
        return d

    def set_teacher_decision(
        self,
        session_id: str,
        teacher_level: str,
        teacher_score_10: float,
        teacher_note: str = "",
    ) -> dict[str, Any]:
        """Persist the teacher's authoritative final understanding level and 10-point score."""
        if teacher_level not in ("Hieu", "ChuaChac", "ChuaHieu"):
            raise ValueError(f"Invalid teacher_level: {teacher_level!r}")
        try:
            score_val = round(float(teacher_score_10), 2)
        except (TypeError, ValueError) as exc:
            raise ValueError("Điểm cuối phải là số hợp lệ trong khoảng 0 đến 10.") from exc
        if score_val < 0.0 or score_val > 10.0:
            raise ValueError("Điểm cuối phải nằm trong khoảng từ 0.0 đến 10.0.")

        existing = self.get_evaluation(session_id)
        if existing is None:
            raise ValueError(f"Evaluation not found for session_id: {session_id!r}")

        decided_at = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE evaluations
                SET teacher_level = ?,
                    teacher_score_10 = ?,
                    teacher_note = ?,
                    teacher_decided_at = ?
                WHERE session_id = ?
                """,
                (teacher_level, score_val, (teacher_note or "").strip(), decided_at, session_id),
            )
        return self.get_evaluation(session_id) or {}

    def clear_teacher_decision(self, session_id: str) -> dict[str, Any]:
        """Revert teacher override back to the system's automatic evaluation."""
        existing = self.get_evaluation(session_id)
        if existing is None:
            raise ValueError(f"Evaluation not found for session_id: {session_id!r}")
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE evaluations
                SET teacher_level = NULL,
                    teacher_score_10 = NULL,
                    teacher_note = '',
                    teacher_decided_at = NULL
                WHERE session_id = ?
                """,
                (session_id,),
            )
        return self.get_evaluation(session_id) or {}

    def fetch_ml_export_rows(self) -> list[dict[str, Any]]:
        """Query joined, anonymized session+evaluation+problem+turn metrics for Goi 6 ML."""
        sql = """
        SELECT
            e.session_id,
            u.student_code_hash,
            e.problem_id,
            e.subject,
            p.topic,
            p.difficulty,
            s.submission_mode,
            s.initial_sympy_status,
            e.tier1_score,
            e.tier2_score,
            e.tier3_score,
            e.final_score,
            e.understanding_level,
            e.tier3_triggered,
            s.tier3_reason,
            e.contradiction_flags_json,
            e.injection_count,
            e.sympy_parse_error_count,
            e.ocr_error_flags_json,
            e.total_duration_ms,
            e.total_llm_latency_ms,
            s.started_at,
            s.finished_at,
            (SELECT COUNT(*) FROM turns t WHERE t.session_id = e.session_id AND t.role = 'student') AS student_turn_count,
            (SELECT MAX(t.sympy_status) FROM turns t WHERE t.session_id = e.session_id AND t.tier = 2 AND t.role = 'student') AS tier2_sympy_status,
            (SELECT MIN(t.reasoning_valid) FROM turns t WHERE t.session_id = e.session_id AND t.tier = 2 AND t.role = 'student') AS tier2_reasoning_valid,
            (SELECT MAX(t.sympy_status) FROM turns t WHERE t.session_id = e.session_id AND t.tier = 3 AND t.role = 'student') AS tier3_sympy_status,
            (SELECT MIN(t.reasoning_valid) FROM turns t WHERE t.session_id = e.session_id AND t.tier = 3 AND t.role = 'student') AS tier3_reasoning_valid
        FROM evaluations e
        JOIN sessions s ON s.session_id = e.session_id
        JOIN users u ON u.user_id = e.user_id
        JOIN problems p ON p.problem_id = e.problem_id
        ORDER BY e.created_at ASC
        """
        with self.connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]

    def list_user_sessions(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """List oral-exam sessions belonging to a single student (newest first)."""
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            return []
        sql = """
        SELECT
            s.session_id,
            s.user_id,
            s.problem_id,
            s.subject,
            s.status,
            s.class_id,
            s.submission_mode,
            s.started_at,
            s.finished_at,
            s.total_duration_ms,
            p.topic,
            e.final_score,
            e.understanding_level AS ai_understanding_level,
            COALESCE(e.teacher_level, e.understanding_level) AS understanding_level,
            e.teacher_level,
            e.teacher_score_10,
            e.teacher_note,
            e.summary_feedback
        FROM sessions s
        JOIN problems p ON p.problem_id = s.problem_id
        LEFT JOIN evaluations e ON e.session_id = s.session_id
        WHERE s.user_id = ?
        ORDER BY COALESCE(s.finished_at, s.started_at) DESC
        LIMIT ?
        """
        with self.connect() as conn:
            rows = conn.execute(sql, (clean_uid, int(limit))).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Phase 7.1: Auth Sessions Persistence (token_hash only)
    # ------------------------------------------------------------------

    def create_auth_session(
        self,
        token_hash: str,
        user_id: str,
        role: str,
        created_at: str,
        expires_at: str,
    ) -> None:
        """Persist a hashed authentication session token in SQLite."""
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO auth_sessions (token_hash, user_id, role, created_at, expires_at, revoked)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (token_hash, user_id, role, created_at, expires_at),
            )

    def get_auth_session(self, token_hash: str) -> Optional[dict[str, Any]]:
        """Look up an auth session record by its SHA-256 token hash."""
        if not token_hash:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM auth_sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        return dict(row) if row else None

    def revoke_auth_session(self, token_hash: str) -> None:
        """Mark an auth session token hash as revoked."""
        if not token_hash:
            return
        with self.connect() as conn:
            conn.execute(
                "UPDATE auth_sessions SET revoked = 1 WHERE token_hash = ?",
                (token_hash,),
            )

    def revoke_user_auth_sessions(self, user_id: str) -> None:
        """Revoke all active auth sessions for a given user_id."""
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            return
        with self.connect() as conn:
            conn.execute(
                "UPDATE auth_sessions SET revoked = 1 WHERE user_id = ?",
                (clean_uid,),
            )

    # ------------------------------------------------------------------
    # Phase 7.1: Course Classes & Student Enrollments
    # ------------------------------------------------------------------

    def create_class(
        self,
        class_code: str,
        class_name: str,
        subject: str,
        teacher_id: str,
        description: str = "",
        class_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create a new course class owned by a teacher."""
        clean_code = (class_code or "").strip().upper()
        clean_name = (class_name or "").strip()
        clean_teacher = (teacher_id or "").strip()
        if not clean_code:
            raise ValueError("Mã lớp học phần không được để trống.")
        if not clean_name:
            raise ValueError("Tên lớp học phần không được để trống.")
        if subject not in VALID_SUBJECTS:
            raise ValueError(f"Môn học không hợp lệ: {subject!r}")
        if not clean_teacher:
            raise ValueError("Thiếu mã giảng viên phụ trách lớp.")

        teacher = self.get_user(clean_teacher)
        if teacher is None:
            raise ValueError(f"Không tìm thấy giảng viên: {clean_teacher!r}")
        if self.get_class_by_code(clean_code) is not None:
            raise ValueError(f"Mã lớp học phần {clean_code!r} đã tồn tại.")

        cid = (class_id or "").strip() or f"CLS_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO classes (
                    class_id, class_code, class_name, subject, teacher_id, description, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (cid, clean_code, clean_name, subject, clean_teacher, (description or "").strip(), now),
            )
        return self.get_class(cid) or {}

    def get_class(self, class_id: str) -> Optional[dict[str, Any]]:
        """Fetch one course class with teacher name and enrolled student count."""
        clean_cid = (class_id or "").strip()
        if not clean_cid:
            return None
        sql = """
        SELECT
            c.*,
            COALESCE(u.full_name, c.teacher_id) AS teacher_name,
            (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id = c.class_id) AS student_count
        FROM classes c
        LEFT JOIN users u ON u.user_id = c.teacher_id
        WHERE c.class_id = ?
        """
        with self.connect() as conn:
            row = conn.execute(sql, (clean_cid,)).fetchone()
        return dict(row) if row else None

    def get_class_by_code(self, class_code: str) -> Optional[dict[str, Any]]:
        """Fetch one course class by its unique class_code (case-insensitive)."""
        clean_code = (class_code or "").strip().upper()
        if not clean_code:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT class_id FROM classes WHERE UPPER(class_code) = ?",
                (clean_code,),
            ).fetchone()
        return self.get_class(str(row["class_id"])) if row else None

    def list_classes(
        self,
        teacher_id: Optional[str] = None,
        subject: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """List course classes with teacher metadata and student enrollment counts."""
        clauses: list[str] = []
        params: list[Any] = []
        if teacher_id:
            clauses.append("c.teacher_id = ?")
            params.append(teacher_id.strip())
        if subject:
            clauses.append("c.subject = ?")
            params.append(subject)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
        SELECT
            c.*,
            COALESCE(NULLIF(u.full_name, ''), c.teacher_id) AS teacher_name,
            (SELECT COUNT(*) FROM class_enrollments ce WHERE ce.class_id = c.class_id) AS student_count
        FROM classes c
        LEFT JOIN users u ON u.user_id = c.teacher_id
        {where_sql}
        ORDER BY c.created_at DESC, c.class_code ASC
        """
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def enroll_student(self, class_id: str, student_id: str) -> dict[str, Any]:
        """Idempotently enroll a student into a course class."""
        cls = self.get_class(class_id)
        if cls is None:
            raise ValueError(f"Không tìm thấy lớp học phần: {class_id!r}")
        student = self.get_user(student_id)
        if student is None:
            raise ValueError(f"Không tìm thấy sinh viên: {student_id!r}")
        if (student.get("role") or "student") != "student":
            raise ValueError("Chỉ có thể ghi danh tài khoản có vai trò sinh viên vào lớp.")

        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO class_enrollments (class_id, student_id, enrolled_at)
                VALUES (?, ?, ?)
                """,
                (cls["class_id"], student["user_id"], now),
            )
            row = conn.execute(
                """
                SELECT * FROM class_enrollments
                WHERE class_id = ? AND student_id = ?
                """,
                (cls["class_id"], student["user_id"]),
            ).fetchone()
        return dict(row) if row else {}

    def remove_enrollment(self, class_id: str, student_id: str) -> bool:
        """Remove a student's enrollment from a course class."""
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM class_enrollments WHERE class_id = ? AND student_id = ?",
                ((class_id or "").strip(), (student_id or "").strip()),
            )
        return cur.rowcount > 0

    def list_class_students(self, class_id: str) -> list[dict[str, Any]]:
        """List all students enrolled in a course class (never exposes password_hash)."""
        sql = """
        SELECT
            u.user_id,
            u.username,
            u.full_name,
            u.class_name,
            u.role,
            ce.enrolled_at,
            (SELECT COUNT(*) FROM evaluations e WHERE e.user_id = u.user_id) AS completed_sessions
        FROM class_enrollments ce
        JOIN users u ON u.user_id = ce.student_id
        WHERE ce.class_id = ?
        ORDER BY ce.enrolled_at DESC, u.user_id ASC
        """
        with self.connect() as conn:
            rows = conn.execute(sql, ((class_id or "").strip(),)).fetchall()
        return [dict(r) for r in rows]

    def list_student_classes(self, student_id: str) -> list[dict[str, Any]]:
        """List all course classes a student is enrolled in."""
        sql = """
        SELECT
            c.*,
            COALESCE(NULLIF(t.full_name, ''), c.teacher_id) AS teacher_name,
            ce.enrolled_at,
            (SELECT COUNT(*) FROM class_enrollments ce2 WHERE ce2.class_id = c.class_id) AS student_count
        FROM class_enrollments ce
        JOIN classes c ON c.class_id = ce.class_id
        LEFT JOIN users t ON t.user_id = c.teacher_id
        WHERE ce.student_id = ?
        ORDER BY ce.enrolled_at DESC, c.class_code ASC
        """
        with self.connect() as conn:
            rows = conn.execute(sql, ((student_id or "").strip(),)).fetchall()
        return [dict(r) for r in rows]
