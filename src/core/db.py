"""SQLite persistence layer for Socra Backend Core (Goi 4).

Manages the 5 tables defined in ``src/core/schema.sql``:
``users``, ``problems``, ``sessions``, ``turns``, and ``evaluations``.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from src.schemas import utc_now_iso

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
        """Create all 5 tables and indexes from schema.sql."""
        sql = Path(schema_path).read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.executescript(sql)

    # ------------------------------------------------------------------
    # Users (PII-safe)
    # ------------------------------------------------------------------

    def upsert_user(
        self,
        user_id: str,
        student_code: Optional[str] = None,
        display_name_redacted: str = "[STUDENT]",
    ) -> dict[str, Any]:
        """Insert or return an anonymized user record."""
        code_hash = hash_identifier(student_code or user_id)
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (user_id, student_code_hash, display_name_redacted, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, code_hash, display_name_redacted, now),
            )
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return dict(row) if row else {}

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
        return d

    def list_problems(self, subject: Optional[str] = None) -> list[dict[str, Any]]:
        """List problems, optionally filtered by subject."""
        with self.connect() as conn:
            if subject:
                rows = conn.execute(
                    "SELECT * FROM problems WHERE subject = ? ORDER BY problem_id",
                    (subject,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM problems ORDER BY problem_id"
                ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            d["solution_steps_latex"] = json.loads(d.pop("solution_steps_json") or "[]")
            d["rubric"] = json.loads(d.pop("rubric_json") or "{}")
            d["variant_templates"] = json.loads(d.pop("variant_templates_json") or "[]")
            results.append(d)
        return results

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
                    ready_to_finish, started_at, finished_at,
                    total_duration_ms, total_llm_latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        return d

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
