"""Automated test suite for Phase 7.2B Post-Assessment Learning Loop.

Covers:
- AC1: Mastery Gap Map strictly distinguishes `0%` from `Chưa đủ dữ liệu`
       (unattempted, incomplete, and `parse_error` items never enter denominator).
- AC2: FSRS-4.5 only creates cards for topics with valid evidence, 4 ratings
       (`Quên/Khó/Tốt/Dễ`) update schedule, clamps to target exam date, and
       persists across DB reloads.
- AC3: Mistake Bank & Unified History strictly isolate per-student data and
       raise `PermissionError` on cross-student access.
- AC4: Comprehensive Test never exposes answer keys while `in_progress`, grades
       strictly server-side, and unlocks Before/After comparison ONLY at >= 2
       valid completed milestones.
- UI:  `learning_hub.py` respects strict `api_client.py` boundary and renders
       end-to-end via Streamlit `AppTest` without exceptions.
"""

from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from src.core.db import Database
from src.core.learning_loop import (
    INSUFFICIENT_DATA_LABEL,
    SUBJECT_TOPICS,
    LearningLoopService,
)
from src.schemas import utc_now_iso
from src.ui.api_client import SocraApiClient

REPO_ROOT = Path(__file__).resolve().parent.parent
LEARNING_HUB_PATH = REPO_ROOT / "src" / "ui" / "pages" / "learning_hub.py"


# ---------------------------------------------------------------------------
# Helpers to seed clean SQLite fixtures across all 3 assessment sources
# ---------------------------------------------------------------------------

def _make_service(tmp_path: Path, name: str = "learning_test.db") -> tuple[Database, LearningLoopService, Path]:
    db_path = tmp_path / name
    db = Database(db_path=db_path)
    db.seed_problems_from_dir()
    service = LearningLoopService(db=db)
    return db, service, db_path


def _seed_user(db: Database, user_id: str, role: str = "student") -> dict[str, Any]:
    rec = db.upsert_user(
        user_id=user_id,
        full_name=f"User {user_id}",
        role=role,
        username=user_id.lower(),
    )
    return {"user_id": rec["user_id"], "role": rec["role"], "is_active": True}


def _seed_exam_attempt(
    db: Database,
    attempt_id: str,
    user_id: str,
    subject: str,
    status: str = "completed",
    objective_score: float = 1.0,
    objective_max: float = 2.0,
    total_score: float | None = 0.5,
) -> None:
    now = utc_now_iso()
    exam_id = f"exam_{subject}_01"
    with db.connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO exams (exam_id, title, subject, scope, is_published, created_at)
            VALUES (?, ?, ?, 'shared', 1, ?)
            """,
            (exam_id, f"Đề mẫu {subject}", subject, now),
        )
        conn.execute(
            """
            INSERT INTO exam_attempts (
                attempt_id, exam_id, user_id, subject, status,
                objective_score, objective_max, total_score,
                started_at, submitted_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                exam_id,
                user_id,
                subject,
                status,
                objective_score,
                objective_max,
                total_score,
                now,
                now if status != "in_progress" else None,
                now if status == "completed" else None,
            ),
        )


def _seed_exam_response(
    db: Database,
    *,
    attempt_id: str,
    user_id: str,
    subject: str,
    topic: str,
    item_type: str = "mcq",
    question_ref_id: str = "Q_01",
    student_answer: str = "A",
    is_correct: int | None = 0,
    score_ratio: float | None = 0.0,
    sympy_status: str = "skipped",
    oral_session_id: str | None = None,
    is_valid_evidence: int = 1,
    created_at: str | None = None,
) -> None:
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO exam_item_responses (
                attempt_id, user_id, subject, topic, subtopic, item_type,
                question_ref_id, student_answer, is_correct, score_ratio,
                sympy_status, oral_session_id, is_valid_evidence, created_at
            ) VALUES (?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                user_id,
                subject,
                topic,
                item_type,
                question_ref_id,
                student_answer,
                is_correct,
                score_ratio,
                sympy_status,
                oral_session_id,
                is_valid_evidence,
                created_at or utc_now_iso(),
            ),
        )


def _seed_oral_evaluation(
    db: Database,
    *,
    session_id: str,
    user_id: str,
    problem_id: str,
    subject: str,
    final_score: float,
    understanding_level: str,
    session_status: str = "completed",
    sympy_parse_error_count: int = 0,
    tier1_score: float = 0.5,
    tier2_score: float = 0.5,
    turn_sympy_status: str = "correct",
    summary_feedback: str = "Nhận xét thử nghiệm.",
) -> None:
    now = utc_now_iso()
    db.create_session(
        {
            "session_id": session_id,
            "user_id": user_id,
            "problem_id": problem_id,
            "subject": subject,
            "status": session_status,
            "initial_sympy_status": turn_sympy_status,
            "submitted_answer_latex": "x",
            "started_at": now,
            "finished_at": now if session_status == "completed" else None,
        }
    )
    db.add_turn(
        {
            "session_id": session_id,
            "turn_no": 1,
            "tier": 2,
            "role": "student",
            "sympy_status": turn_sympy_status,
            "rubric_score": 0 if final_score == 0.0 else 2,
            "created_at": now,
        }
    )
    db.save_evaluation(
        {
            "session_id": session_id,
            "user_id": user_id,
            "problem_id": problem_id,
            "subject": subject,
            "tier1_score": tier1_score,
            "tier2_score": tier2_score,
            "final_score": final_score,
            "understanding_level": understanding_level,
            "sympy_parse_error_count": sympy_parse_error_count,
            "summary_feedback": summary_feedback,
            "created_at": now,
        }
    )


def _lookup_answer_key(db: Database, test_id: str) -> dict[str, str]:
    """Read server-stored answer keys directly from SQLite for test assertions."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT questions_json FROM comprehensive_tests WHERE test_id = ?",
            (test_id,),
        ).fetchone()
    assert row is not None
    questions = json.loads(row["questions_json"])
    return {q["question_id"]: q["correct_option"] for q in questions}


# ---------------------------------------------------------------------------
# 0. Architecture boundary & API Client facade integration
# ---------------------------------------------------------------------------

def test_learning_hub_has_no_forbidden_backend_imports():
    """Ensure `learning_hub.py` strictly goes through `SocraApiClient` (zero direct core/SQL imports)."""
    forbidden_prefixes = (
        "src.core",
        "src.ocr",
        "src.sympy_judge",
        "sqlite3",
        "google.genai",
        "openai",
    )
    tree = ast.parse(LEARNING_HUB_PATH.read_text(encoding="utf-8"), filename=str(LEARNING_HUB_PATH))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden_prefixes), f"Forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden_prefixes), f"Forbidden import from: {node.module}"


def test_api_client_exposes_learning_service(tmp_path: Path):
    client = SocraApiClient(db_path=tmp_path / "facade.db", llm_provider="mock")
    assert isinstance(client.learning, LearningLoopService)
    assert client.learning.db is client.db


# ---------------------------------------------------------------------------
# 1. AC1: Mastery Gap Map (`0%` != `Chưa đủ dữ liệu`, parse_error/skipped out)
# ---------------------------------------------------------------------------

def test_ac1_mastery_gap_map_distinguishes_zero_percent_from_insufficient_data(tmp_path: Path):
    db, svc, _ = _make_service(tmp_path)
    sv = _seed_user(db, "SV_AC1")

    # Fresh user: every canonical topic must be Chưa đủ dữ liệu (mastery_pct is None, NEVER 0.0)
    empty_map = svc.get_mastery_gap_map("SV_AC1", actor=sv)
    assert len(empty_map["topics"]) == len(SUBJECT_TOPICS["calculus"]) + len(SUBJECT_TOPICS["algebra"])
    for item in empty_map["topics"]:
        assert item["valid_attempts"] == 0
        assert item["mastery_pct"] is None
        assert item["status"] == "insufficient_data"
        assert item["display_label"] == INSUFFICIENT_DATA_LABEL
    assert empty_map["summary"]["overall_mastery_pct"] is None

    # Seed exam attempt for Calculus
    _seed_exam_attempt(db, "att_ac1", "SV_AC1", "calculus", status="completed")

    # Topic 1: `limit` -> ONLY invalid evidence (parse_error + skipped + pure parse_error oral + incomplete oral)
    _seed_exam_response(
        db,
        attempt_id="att_ac1",
        user_id="SV_AC1",
        subject="calculus",
        topic="limit",
        item_type="essay",
        student_answer=r"\frac{1}{",
        is_correct=0,
        score_ratio=0.0,
        sympy_status="parse_error",
        is_valid_evidence=1,  # even if caller mistakenly marked 1, parse_error MUST be excluded
    )
    _seed_exam_response(
        db,
        attempt_id="att_ac1",
        user_id="SV_AC1",
        subject="calculus",
        topic="limit",
        item_type="mcq",
        student_answer="",
        is_correct=None,
        score_ratio=None,
        sympy_status="skipped",
        is_valid_evidence=0,
    )
    _seed_oral_evaluation(
        db,
        session_id="sess_parse_only",
        user_id="SV_AC1",
        problem_id="CALC_01",  # topic='limit'
        subject="calculus",
        final_score=0.0,
        understanding_level="ChuaHieu",
        sympy_parse_error_count=1,
        tier1_score=0.0,
        tier2_score=0.0,
        turn_sympy_status="parse_error",
    )
    # Incomplete oral session (no evaluation)
    db.create_session(
        {
            "session_id": "sess_incomplete",
            "user_id": "SV_AC1",
            "problem_id": "CALC_02",  # topic='limit'
            "subject": "calculus",
            "status": "in_progress",
            "started_at": utc_now_iso(),
        }
    )

    # Topic 2: `derivative` -> 2 VALID wrong attempts (0.0) => MUST be `0%` (gap), NOT insufficient_data!
    _seed_exam_response(
        db,
        attempt_id="att_ac1",
        user_id="SV_AC1",
        subject="calculus",
        topic="derivative",
        item_type="mcq",
        student_answer="A",
        is_correct=0,
        score_ratio=0.0,
        sympy_status="skipped",
        is_valid_evidence=1,
    )
    _seed_exam_response(
        db,
        attempt_id="att_ac1",
        user_id="SV_AC1",
        subject="calculus",
        topic="derivative",
        item_type="essay",
        student_answer="2x",
        is_correct=0,
        score_ratio=0.0,
        sympy_status="wrong",
        is_valid_evidence=1,
    )

    # Topic 3: `integral` -> 1 valid correct (1.0) + 1 skipped (excluded) => MUST be 100%, NOT 50%!
    _seed_exam_response(
        db,
        attempt_id="att_ac1",
        user_id="SV_AC1",
        subject="calculus",
        topic="integral",
        item_type="mcq",
        student_answer="B",
        is_correct=1,
        score_ratio=1.0,
        sympy_status="skipped",
        is_valid_evidence=1,
    )
    _seed_exam_response(
        db,
        attempt_id="att_ac1",
        user_id="SV_AC1",
        subject="calculus",
        topic="integral",
        item_type="mcq",
        student_answer="",
        is_correct=None,
        score_ratio=None,
        sympy_status="skipped",
        is_valid_evidence=0,
    )

    calc_map = svc.get_mastery_gap_map("SV_AC1", subject="calculus", actor=sv)
    by_topic = {t["topic"]: t for t in calc_map["topics"]}

    # `limit` MUST remain Chưa đủ dữ liệu, recording 4 invalid/skipped items transparently
    assert by_topic["limit"]["valid_attempts"] == 0
    assert by_topic["limit"]["invalid_or_skipped_count"] == 4
    assert by_topic["limit"]["mastery_pct"] is None
    assert by_topic["limit"]["status"] == "insufficient_data"
    assert by_topic["limit"]["display_label"] == INSUFFICIENT_DATA_LABEL

    # `derivative` MUST be exact 0.0% gap
    assert by_topic["derivative"]["valid_attempts"] == 2
    assert by_topic["derivative"]["mastery_pct"] == 0.0
    assert by_topic["derivative"]["status"] == "gap"
    assert by_topic["derivative"]["display_label"] == "0%"

    # `integral` MUST be 100% mastered (skipped item excluded from denominator)
    assert by_topic["integral"]["valid_attempts"] == 1
    assert by_topic["integral"]["invalid_or_skipped_count"] == 1
    assert by_topic["integral"]["mastery_pct"] == 100.0
    assert by_topic["integral"]["status"] == "mastered"
    assert by_topic["integral"]["display_label"] == "100%"

    assert calc_map["summary"]["evaluated_topics"] == 2
    assert calc_map["summary"]["insufficient_topics"] == 1
    assert calc_map["summary"]["gap_topics"] == 1
    assert calc_map["summary"]["mastered_topics"] == 1
    assert calc_map["summary"]["overall_mastery_pct"] == 50.0


def test_ac1_aggregates_all_three_sources_without_double_counting_linked_oral(tmp_path: Path):
    db, svc, _ = _make_service(tmp_path)
    sv = _seed_user(db, "SV_3SRC")

    # Source 1: Standalone oral evaluation on ALG_01 (topic='determinant'), score=0.6
    _seed_oral_evaluation(
        db,
        session_id="sess_det_standalone",
        user_id="SV_3SRC",
        problem_id="ALG_01",
        subject="algebra",
        final_score=0.6,
        understanding_level="ChuaChac",
    )
    # Linked oral session referenced from exam_item_responses -> should NOT be double-counted
    _seed_exam_attempt(db, "att_alg", "SV_3SRC", "algebra", status="completed")
    _seed_oral_evaluation(
        db,
        session_id="sess_det_linked",
        user_id="SV_3SRC",
        problem_id="ALG_01",
        subject="algebra",
        final_score=0.8,
        understanding_level="Hieu",
    )
    _seed_exam_response(
        db,
        attempt_id="att_alg",
        user_id="SV_3SRC",
        subject="algebra",
        topic="determinant",
        item_type="essay",
        question_ref_id="ALG_01",
        student_answer="1",
        is_correct=1,
        score_ratio=0.8,
        sympy_status="correct",
        oral_session_id="sess_det_linked",
        is_valid_evidence=1,
    )

    # Source 3: Completed comprehensive test answering determinant correctly (1/1 -> 1.0)
    started = svc.start_comprehensive_test("SV_3SRC", "algebra", num_questions=5, actor=sv)
    key_map = _lookup_answer_key(db, started["test_id"])
    det_qids = [q["question_id"] for q in started["questions"] if q["topic"] == "determinant"]
    assert len(det_qids) == 1
    svc.submit_comprehensive_test(
        started["test_id"],
        {det_qids[0]: key_map[det_qids[0]]},
        actor=sv,
    )

    alg_map = svc.get_mastery_gap_map("SV_3SRC", subject="algebra", actor=sv)
    det = next(t for t in alg_map["topics"] if t["topic"] == "determinant")
    # Valid evidence: 0.6 (standalone oral) + 0.8 (linked exam) + 1.0 (comp) => avg 0.8 (80%)
    assert det["valid_attempts"] == 3
    assert det["sources"] == {"oral": 1, "exam": 1, "comprehensive": 1}
    assert det["mastery_pct"] == 80.0
    assert det["status"] == "mastered"


# ---------------------------------------------------------------------------
# 2. AC2: FSRS-4.5 Scheduling, 4 Ratings, Exam Goal Clamping & Reload Persistence
# ---------------------------------------------------------------------------

def test_ac2_fsrs_only_creates_cards_for_valid_topics_and_handles_all_4_ratings(tmp_path: Path):
    db, svc, db_path = _make_service(tmp_path, name="fsrs_persist.db")
    sv = _seed_user(db, "SV_FSRS")
    t0 = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)

    # Seed ONLY parse_error on `limit` -> MUST NOT create an FSRS card
    _seed_exam_attempt(db, "att_fsrs", "SV_FSRS", "calculus")
    _seed_exam_response(
        db,
        attempt_id="att_fsrs",
        user_id="SV_FSRS",
        subject="calculus",
        topic="limit",
        sympy_status="parse_error",
        score_ratio=0.0,
        is_valid_evidence=1,
    )
    # Seed valid evidence on `derivative` (0%) and `integral` (100%)
    _seed_exam_response(
        db,
        attempt_id="att_fsrs",
        user_id="SV_FSRS",
        subject="calculus",
        topic="derivative",
        student_answer="A",
        is_correct=0,
        score_ratio=0.0,
        is_valid_evidence=1,
    )
    _seed_exam_response(
        db,
        attempt_id="att_fsrs",
        user_id="SV_FSRS",
        subject="calculus",
        topic="integral",
        student_answer="B",
        is_correct=1,
        score_ratio=1.0,
        is_valid_evidence=1,
    )

    cards = svc.sync_fsrs_cards("SV_FSRS", subject="calculus", actor=sv, now=t0)
    topics_with_cards = {c["topic"] for c in cards}
    assert "limit" not in topics_with_cards
    assert topics_with_cards == {"derivative", "integral"}

    card_by_topic = {c["topic"]: c for c in cards}
    der_id = card_by_topic["derivative"]["card_id"]
    int_id = card_by_topic["integral"]["card_id"]

    # Rating 1 (Quên / Again) -> lapses++, relearning, early due (<= 1 day)
    r1 = svc.review_fsrs_card(der_id, rating=1, now=t0, actor=sv)
    assert r1["lapses"] == 1
    assert r1["reps"] == 1
    assert r1["state"] == "relearning"
    assert r1["scheduled_days"] <= 1.0
    assert r1["last_rating"] == 1

    # Rating 2 (Khó / Hard) -> stability grows modestly, difficulty increases vs Good
    t1 = t0 + timedelta(hours=6)
    r2 = svc.review_fsrs_card(der_id, rating=2, now=t1, actor=sv)
    assert r2["reps"] == 2
    assert r2["stability"] > r1["stability"]
    assert r2["difficulty"] > r1["difficulty"] - 0.5

    # Rating 3 (Tốt / Good) -> state='review', stability grows solidly
    t2 = t1 + timedelta(days=1)
    r3 = svc.review_fsrs_card(der_id, rating=3, now=t2, actor=sv)
    assert r3["state"] == "review"
    assert r3["stability"] > r2["stability"]
    assert r3["scheduled_days"] >= 1.0

    # Rating 4 (Dễ / Easy) -> state='review', strong stability jump, difficulty decreases
    t3 = t2 + timedelta(days=2)
    r4 = svc.review_fsrs_card(der_id, rating=4, now=t3, actor=sv)
    assert r4["state"] == "review"
    assert r4["stability"] > r3["stability"]
    assert r4["difficulty"] < r3["difficulty"]

    # Target exam date clamping: set exam 3 days after t0; Easy on `integral` (~15.47d) MUST clamp <= 3 days!
    goal = svc.set_study_goal(
        "SV_FSRS",
        "calculus",
        target_exam_date="2026-12-18",
        daily_limit=8,
        actor=sv,
        now=t0,
    )
    assert goal["target_exam_date"] == "2026-12-18"
    assert goal["days_remaining"] == 3
    assert goal["daily_limit"] == 8

    r_easy_clamped = svc.review_fsrs_card(int_id, rating=4, now=t0, actor=sv)
    assert r_easy_clamped["clamped_by_goal"] is True
    assert r_easy_clamped["scheduled_days"] <= 3.0
    assert r_easy_clamped["due_at"][:10] <= "2026-12-18"

    # Persistence across full DB/Service reload (simulating browser refresh / restart)
    db2 = Database(db_path=db_path)
    svc2 = LearningLoopService(db=db2)
    reloaded_goal = svc2.get_study_goal("SV_FSRS", "calculus", actor=sv, now=t0)
    assert reloaded_goal is not None
    assert reloaded_goal["target_exam_date"] == "2026-12-18"
    assert reloaded_goal["daily_limit"] == 8

    reloaded_sched = svc2.get_fsrs_schedule("SV_FSRS", subject="calculus", now=t0, actor=sv)
    reloaded_by_topic = {c["topic"]: c for c in reloaded_sched["cards"]}
    assert set(reloaded_by_topic.keys()) == {"derivative", "integral"}
    assert reloaded_by_topic["derivative"]["reps"] == 4
    assert reloaded_by_topic["derivative"]["lapses"] == 1
    assert reloaded_by_topic["derivative"]["last_rating"] == 4
    assert reloaded_by_topic["integral"]["due_at"] == r_easy_clamped["due_at"]


# ---------------------------------------------------------------------------
# 3. AC3: Mistake Bank & Unified History Isolation + PermissionError RBAC
# ---------------------------------------------------------------------------

def test_ac3_mistake_bank_and_history_strictly_isolated_per_student(tmp_path: Path):
    db, svc, _ = _make_service(tmp_path)
    sv_a = _seed_user(db, "SV_A", role="student")
    sv_b = _seed_user(db, "SV_B", role="student")
    gv = _seed_user(db, "GV_01", role="teacher")

    # Seed SV_A data (oral ChuaHieu + exam mistake + comp test with 1 wrong answer)
    _seed_oral_evaluation(
        db,
        session_id="sess_a_1",
        user_id="SV_A",
        problem_id="CALC_01",
        subject="calculus",
        final_score=0.35,
        understanding_level="ChuaHieu",
        summary_feedback="SV_A chưa nắm điều kiện L'Hôpital.",
    )
    _seed_exam_attempt(db, "att_a_1", "SV_A", "calculus", status="completed")
    _seed_exam_response(
        db,
        attempt_id="att_a_1",
        user_id="SV_A",
        subject="calculus",
        topic="derivative",
        question_ref_id="Q_A_DER",
        student_answer="C",
        is_correct=0,
        score_ratio=0.0,
        is_valid_evidence=1,
    )
    t_a = svc.start_comprehensive_test("SV_A", "calculus", num_questions=3, actor=sv_a)
    keys_a = _lookup_answer_key(db, t_a["test_id"])
    wrong_choice_a = next(o["key"] for o in t_a["questions"][0]["options"] if o["key"] != keys_a[t_a["questions"][0]["question_id"]])
    svc.submit_comprehensive_test(t_a["test_id"], {t_a["questions"][0]["question_id"]: wrong_choice_a}, actor=sv_a)

    # Seed SV_B data (oral ChuaChac + exam mistake + comp test)
    _seed_oral_evaluation(
        db,
        session_id="sess_b_1",
        user_id="SV_B",
        problem_id="CALC_04",
        subject="calculus",
        final_score=0.55,
        understanding_level="ChuaChac",
        summary_feedback="SV_B nhầm đạo hàm hàm hợp.",
    )
    _seed_exam_attempt(db, "att_b_1", "SV_B", "calculus", status="completed")
    _seed_exam_response(
        db,
        attempt_id="att_b_1",
        user_id="SV_B",
        subject="calculus",
        topic="integral",
        question_ref_id="Q_B_INT",
        student_answer="D",
        is_correct=0,
        score_ratio=0.0,
        is_valid_evidence=1,
    )

    # SV_A sees ONLY SV_A's mistakes and history
    mistakes_a = svc.get_mistake_bank("SV_A", subject="calculus", actor=sv_a)
    assert len(mistakes_a) == 3  # oral + exam + comprehensive
    assert all(m["user_id"] == "SV_A" for m in mistakes_a)
    assert all("SV_B" not in str(m) for m in mistakes_a)

    history_a = svc.get_unified_history("SV_A", subject="calculus", actor=sv_a)
    assert {h["entry_type"] for h in history_a} == {"oral", "exam", "comprehensive"}
    assert all(h["user_id"] == "SV_A" for h in history_a)

    # SV_B sees ONLY SV_B's mistakes and history
    mistakes_b = svc.get_mistake_bank("SV_B", subject="calculus", actor=sv_b)
    assert len(mistakes_b) == 2
    assert all(m["user_id"] == "SV_B" for m in mistakes_b)

    history_b = svc.get_unified_history("SV_B", subject="calculus", actor=sv_b)
    assert all(h["user_id"] == "SV_B" for h in history_b)
    assert len(history_b) == 2

    # Strict RBAC: SV_A MUST be blocked from every SV_B operation with PermissionError
    cards_b = svc.sync_fsrs_cards("SV_B", subject="calculus", actor=sv_b)
    assert len(cards_b) >= 1
    t_b_live = svc.start_comprehensive_test("SV_B", "calculus", num_questions=3, actor=sv_b)

    with pytest.raises(PermissionError):
        svc.get_mastery_gap_map("SV_B", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.sync_fsrs_cards("SV_B", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.get_fsrs_schedule("SV_B", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.review_fsrs_card(cards_b[0]["card_id"], rating=3, actor=sv_a)
    with pytest.raises(PermissionError):
        svc.set_study_goal("SV_B", "calculus", "2026-12-30", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.get_study_goal("SV_B", "calculus", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.get_mistake_bank("SV_B", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.get_unified_history("SV_B", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.start_comprehensive_test("SV_B", "calculus", actor=sv_a)
    with pytest.raises(PermissionError):
        svc.get_comprehensive_test(t_b_live["test_id"], actor=sv_a)
    with pytest.raises(PermissionError):
        svc.submit_comprehensive_test(t_b_live["test_id"], {}, actor=sv_a)
    with pytest.raises(PermissionError):
        svc.get_before_after_comparison("SV_B", "calculus", actor=sv_a)

    # Teacher actor CAN inspect student progress legitimately
    assert len(svc.get_mistake_bank("SV_B", actor=gv)) == 2


# ---------------------------------------------------------------------------
# 4. AC4: Server-Graded Comprehensive Tests & Before/After Threshold (>= 2)
# ---------------------------------------------------------------------------

def test_ac4_comprehensive_test_server_grading_and_before_after_unlock(tmp_path: Path):
    db, svc, _ = _make_service(tmp_path)
    sv = _seed_user(db, "SV_COMP")

    # 0 completed tests -> Before/After LOCKED
    ba0 = svc.get_before_after_comparison("SV_COMP", "calculus", actor=sv)
    assert ba0["available"] is False
    assert ba0["valid_test_count"] == 0
    assert ba0["before"] is None
    assert ba0["after"] is None
    assert ba0["delta_pct"] is None

    # Start Test #1: must cover all 3 Calculus topics and NEVER leak correct_option / explanation
    t1 = svc.start_comprehensive_test("SV_COMP", "calculus", num_questions=6, actor=sv)
    assert t1["status"] == "in_progress"
    assert len(t1["questions"]) == 6
    assert {q["topic"] for q in t1["questions"]} == set(SUBJECT_TOPICS["calculus"])
    for q in t1["questions"]:
        assert "correct_option" not in q
        assert "explanation" not in q

    # Fetching while in_progress must also strip answer keys
    fetched_t1 = svc.get_comprehensive_test(t1["test_id"], actor=sv)
    assert fetched_t1 is not None
    for q in fetched_t1["questions"]:
        assert "correct_option" not in q
        assert "explanation" not in q

    # Submit Test #1: answer 3/6 correctly, 3/6 wrongly, PLUS spoofed client score_ratio=1.0
    keys1 = _lookup_answer_key(db, t1["test_id"])
    ans1: dict[str, Any] = {"score_ratio": 1.0, "score_pct": 100.0}  # malicious client fields ignored
    for idx, q in enumerate(t1["questions"]):
        qid = q["question_id"]
        if idx < 3:
            ans1[qid] = keys1[qid]
        else:
            wrong = next(o["key"] for o in q["options"] if o["key"] != keys1[qid])
            ans1[qid] = wrong

    g1 = svc.submit_comprehensive_test(
        t1["test_id"],
        ans1,
        actor=sv,
        now=datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert g1["valid_count"] == 6
    assert g1["correct_count"] == 3
    assert g1["score_pct"] == 50.0
    assert g1["display_label"] == "50%"

    # Resubmission must be rejected
    with pytest.raises(ValueError):
        svc.submit_comprehensive_test(t1["test_id"], ans1, actor=sv)

    # After 1 valid test -> Before/After STILL LOCKED
    ba1 = svc.get_before_after_comparison("SV_COMP", "calculus", actor=sv)
    assert ba1["available"] is False
    assert ba1["valid_test_count"] == 1
    assert ba1["before"] is None

    # Submit an ALL-BLANK test -> valid_count == 0, score_ratio is None (NOT 0%), STILL LOCKED!
    t_blank = svc.start_comprehensive_test("SV_COMP", "calculus", num_questions=3, actor=sv)
    g_blank = svc.submit_comprehensive_test(
        t_blank["test_id"],
        {},
        actor=sv,
        now=datetime(2026, 12, 11, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert g_blank["valid_count"] == 0
    assert g_blank["score_ratio"] is None
    assert g_blank["display_label"] == INSUFFICIENT_DATA_LABEL

    ba_still_1 = svc.get_before_after_comparison("SV_COMP", "calculus", actor=sv)
    assert ba_still_1["available"] is False
    assert ba_still_1["valid_test_count"] == 1

    # Start & submit Test #2: answer all 6/6 correctly -> 100% -> unlocks Before/After!
    t2 = svc.start_comprehensive_test("SV_COMP", "calculus", num_questions=6, actor=sv)
    keys2 = _lookup_answer_key(db, t2["test_id"])
    g2 = svc.submit_comprehensive_test(
        t2["test_id"],
        keys2,
        actor=sv,
        now=datetime(2026, 12, 12, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert g2["score_pct"] == 100.0
    assert g2["valid_count"] == 6

    ba2 = svc.get_before_after_comparison("SV_COMP", "calculus", actor=sv)
    assert ba2["available"] is True
    assert ba2["valid_test_count"] == 2
    assert ba2["before"]["test_id"] == t1["test_id"]
    assert ba2["before"]["score_pct"] == 50.0
    assert ba2["after"]["test_id"] == t2["test_id"]
    assert ba2["after"]["score_pct"] == 100.0
    assert ba2["delta_pct"] == 50.0
    assert len(ba2["topic_comparisons"]) == 3
    assert len(ba2["timeline"]) == 2


def test_ac4_comprehensive_test_uses_shared_objective_questions_when_seeded(tmp_path: Path):
    db, svc, _ = _make_service(tmp_path)
    sv = _seed_user(db, "SV_OBJ")

    # Seed a shared row into `objective_questions` (simulating Phase 7.2A bank)
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO objective_questions (
                question_id, subject, topic, subtopic, difficulty, question_type,
                prompt_latex, options_json, correct_option, explanation, scope, created_at
            ) VALUES (?, 'algebra', 'determinant', '', 'easy', 'mcq', ?, ?, 'A', ?, 'shared', ?)
            """,
            (
                "OBJ_72A_DET_01",
                r"Tính $\det(I_2)$.",
                json.dumps([{"key": "A", "label": "1"}, {"key": "B", "label": "0"}]),
                "Định thức ma trận đơn vị luôn bằng 1.",
                utc_now_iso(),
            ),
        )

    started = svc.start_comprehensive_test("SV_OBJ", "algebra", num_questions=5, actor=sv)
    qids = {q["question_id"] for q in started["questions"]}
    assert "OBJ_72A_DET_01" in qids
    assert {q["topic"] for q in started["questions"]} == set(SUBJECT_TOPICS["algebra"])


# ---------------------------------------------------------------------------
# 5. Streamlit UI Smoke & Interaction Test for `learning_hub.py`
# ---------------------------------------------------------------------------

def _run_learning_hub_app() -> None:
    import os
    from src.ui.api_client import SocraApiClient
    from src.ui.pages.learning_hub import render_learning_hub

    client = SocraApiClient(db_path=os.environ["SOCRA_DB_PATH"], llm_provider="mock")
    user = client.get_student("SV2024_An")
    render_learning_hub(client, current_user=user)


def test_learning_hub_streamlit_ui_renders_and_updates_fsrs_and_goal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    db_path = tmp_path / "ui_learning_hub.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    # Pre-seed 1 valid wrong attempt on `derivative` (0%) so FSRS card exists,
    # while `limit` and `integral` remain `Chưa đủ dữ liệu`.
    client = SocraApiClient(db_path=db_path, llm_provider="mock")
    _seed_exam_attempt(client.db, "att_ui_1", "SV2024_An", "calculus", status="completed")
    _seed_exam_response(
        client.db,
        attempt_id="att_ui_1",
        user_id="SV2024_An",
        subject="calculus",
        topic="derivative",
        question_ref_id="Q_UI_DER",
        student_answer="A",
        is_correct=0,
        score_ratio=0.0,
        is_valid_evidence=1,
    )

    at = AppTest.from_function(_run_learning_hub_app, default_timeout=25).run()
    assert not at.exception

    # Verify both `0%` and `Chưa đủ dữ liệu` appear in rendered HTML
    rendered_html = "\n".join(h.value for h in at.html)
    assert "0%" in rendered_html
    assert INSUFFICIENT_DATA_LABEL in rendered_html

    # Save study goal via UI button and verify persistence in SQLite
    at.button(key="lh_btn_save_goal_calculus").click().run()
    assert not at.exception
    saved_goal = client.learning.get_study_goal("SV2024_An", "calculus")
    assert saved_goal is not None

    # Click FSRS rating 'Tốt' (rating=3) on the `derivative` card and verify persisted update
    sched = client.learning.get_fsrs_schedule("SV2024_An", subject="calculus")
    assert len(sched["cards"]) == 1
    cid = sched["cards"][0]["card_id"]
    at.button(key=f"lh_fsrs_r3_{cid}").click().run()
    assert not at.exception

    sched_after = client.learning.get_fsrs_schedule("SV2024_An", subject="calculus")
    assert sched_after["cards"][0]["reps"] == 1
    assert sched_after["cards"][0]["last_rating"] == 3

    # Start a comprehensive test via UI, verify questions render without exceptions, then submit
    at.button(key="lh_btn_start_comp_calculus").click().run()
    assert not at.exception
    assert "calculus" in at.session_state["lh_active_tests"]
    at.button(key="lh_btn_submit_comp_calculus").click().run()
    assert not at.exception
    assert "calculus" in at.session_state["lh_last_results"]
