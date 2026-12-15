"""Automated tests for Phase 7.1: LMS Auth, RBAC, Course Classes, Migration & Reload Persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.core.auth import (
    DEFAULT_DEMO_PASSWORD,
    AuthService,
    can_access_student_data,
    hash_password,
    hash_token,
    require_role,
    verify_password,
)
from src.core.db import Database
from src.ui.api_client import SocraApiClient

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_DIR = REPO_ROOT / "src" / "ui"


# ---------------------------------------------------------------------------
# 1. Password hashing & Demo account seeding
# ---------------------------------------------------------------------------

def test_pbkdf2_password_hashing_uses_unique_salt_and_constant_time_verify() -> None:
    h1 = hash_password("Socra@2026")
    h2 = hash_password("Socra@2026")
    assert h1 != h2, "Each password hash must use an independent random salt"
    assert h1.startswith("pbkdf2_sha256$200000$")
    assert "Socra@2026" not in h1

    assert verify_password("Socra@2026", h1) is True
    assert verify_password("Socra@2026", h2) is True
    assert verify_password("wrong-pass", h1) is False
    assert verify_password("", h1) is False
    assert verify_password("Socra@2026", "") is False
    assert verify_password("Socra@2026", "malformed$hash") is False


def test_demo_accounts_seeded_idempotently_and_list_students_excludes_teachers(tmp_path: Path) -> None:
    db = Database(tmp_path / "auth_seed.db")
    auth = AuthService(db, auto_seed=True)
    first_gv_hash = db.get_user("GV_001")["password_hash"]

    # Calling seed_demo_accounts again must be idempotent and keep existing hashes
    seeded_again = auth.seed_demo_accounts()
    assert len(seeded_again) == 3
    assert db.get_user("GV_001")["password_hash"] == first_gv_hash

    # Authentication works by both username (case-insensitive) and user_id, never leaks password_hash
    gv = auth.authenticate("GV_DEMO", DEFAULT_DEMO_PASSWORD)
    an_by_username = auth.authenticate("sv_an", DEFAULT_DEMO_PASSWORD)
    minh_by_uid = auth.authenticate("SV2024_Minh", DEFAULT_DEMO_PASSWORD)
    assert gv is not None and gv["role"] == "teacher" and "password_hash" not in gv
    assert an_by_username is not None and an_by_username["user_id"] == "SV2024_An"
    assert "password_hash" not in an_by_username
    assert minh_by_uid is not None and minh_by_uid["role"] == "student"

    # Wrong password or unknown user must be rejected
    assert auth.authenticate("sv_an", "WrongPassword") is None
    assert auth.authenticate("nonexistent_user", DEFAULT_DEMO_PASSWORD) is None

    # Teacher accounts must NEVER be mixed into list_students()
    students = db.list_students()
    student_ids = {s["user_id"] for s in students}
    assert "SV2024_An" in student_ids
    assert "SV2024_Minh" in student_ids
    assert "GV_001" not in student_ids


# ---------------------------------------------------------------------------
# 2. Session tokens: hashed-only storage, validation, expiration & revocation
# ---------------------------------------------------------------------------

def test_login_tokens_stored_hashed_only_and_support_validate_expire_revoke(tmp_path: Path) -> None:
    db = Database(tmp_path / "auth_tokens.db")
    auth = AuthService(db, auto_seed=True)

    assert auth.login("sv_an", "wrong") is None

    login_res = auth.login("sv_an", DEFAULT_DEMO_PASSWORD)
    assert login_res is not None
    raw_token = login_res["token"]
    assert len(raw_token) >= 32
    assert "password_hash" not in login_res["user"]

    # Raw token MUST NOT be stored in SQLite; only SHA-256 digest is stored
    with db.connect() as conn:
        rows = conn.execute("SELECT token_hash, user_id, revoked FROM auth_sessions").fetchall()
    assert len(rows) == 1
    assert rows[0]["token_hash"] == hash_token(raw_token)
    assert rows[0]["token_hash"] != raw_token

    # Valid token restores sanitized user
    restored = auth.validate_session_token(raw_token)
    assert restored is not None
    assert restored["user_id"] == "SV2024_An"
    assert restored["role"] == "student"
    assert "password_hash" not in restored

    # Invalid token rejected
    assert auth.validate_session_token("invalid-token-value") is None

    # Expired token rejected
    expired_iso = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with db.connect() as conn:
        conn.execute(
            "UPDATE auth_sessions SET expires_at = ? WHERE token_hash = ?",
            (expired_iso, hash_token(raw_token)),
        )
    assert auth.validate_session_token(raw_token) is None

    # Fresh login -> logout revokes token permanently
    login_res2 = auth.login("gv_demo", DEFAULT_DEMO_PASSWORD)
    assert login_res2 is not None
    token2 = login_res2["token"]
    assert auth.validate_session_token(token2)["role"] == "teacher"
    auth.logout(token2)
    assert auth.validate_session_token(token2) is None


# ---------------------------------------------------------------------------
# 3. RBAC & Student Data Isolation (AC1 backend enforcement)
# ---------------------------------------------------------------------------

def test_rbac_and_student_data_isolation_raises_permission_error(tmp_path: Path) -> None:
    client = SocraApiClient(db_path=tmp_path / "rbac.db", llm_provider="mock")

    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    sv_minh = client.login("sv_minh", DEFAULT_DEMO_PASSWORD)["user"]

    # Helper checks
    assert require_role(gv, "teacher")["user_id"] == "GV_001"
    with pytest.raises(PermissionError):
        require_role(sv_an, "teacher")
    assert can_access_student_data(gv, "SV2024_An") is True
    assert can_access_student_data(sv_an, "SV2024_An") is True
    assert can_access_student_data(sv_an, "SV2024_Minh") is False

    # Student An creates a session
    sess_an = client.start_session(
        user_id="SV2024_An",
        problem_id="CALC_01",
        subject="calculus",
        submitted_answer_latex="1",
        actor=sv_an,
    )

    # Student Minh CANNOT impersonate An when starting a session
    with pytest.raises(PermissionError):
        client.start_session(
            user_id="SV2024_An",
            problem_id="CALC_01",
            subject="calculus",
            submitted_answer_latex="1",
            actor=sv_minh,
        )

    # Student Minh CANNOT read An's session evidence, session history, profile, or classes
    with pytest.raises(PermissionError):
        client.get_session_evidence(sess_an.session_id, actor=sv_minh)
    with pytest.raises(PermissionError):
        client.list_student_sessions("SV2024_An", actor=sv_minh)
    with pytest.raises(PermissionError):
        client.list_student_classes("SV2024_An", actor=sv_minh)
    with pytest.raises(PermissionError):
        client.get_student("SV2024_An", actor=sv_minh)

    # Student An CAN read her own session evidence & history; Teacher CAN read An's data
    own_ev = client.get_session_evidence(sess_an.session_id, actor=sv_an)
    assert own_ev is not None and "password_hash" not in own_ev["student"]
    gv_ev = client.get_session_evidence(sess_an.session_id, actor=gv)
    assert gv_ev is not None and gv_ev["session"]["user_id"] == "SV2024_An"

    # Student CANNOT call teacher-only management endpoints
    with pytest.raises(PermissionError):
        client.list_class_sessions(actor=sv_an)
    with pytest.raises(PermissionError):
        client.list_students(actor=sv_an)
    with pytest.raises(PermissionError):
        client.add_student("SV_HACK", full_name="Hacker", actor=sv_an)
    with pytest.raises(PermissionError):
        client.set_problem_question_policy("CALC_01", is_mandatory=True, actor=sv_an)
    with pytest.raises(PermissionError):
        client.create_class("HACK-01", "Lớp giả", "algebra", actor=sv_an)


# ---------------------------------------------------------------------------
# 4. Class & Enrollment CRUD
# ---------------------------------------------------------------------------

def test_class_and_enrollment_crud(tmp_path: Path) -> None:
    client = SocraApiClient(db_path=tmp_path / "classes.db", llm_provider="mock")
    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]

    cls = client.create_class(
        class_code="alg1-k69",
        class_name="Đại số tuyến tính - K69",
        subject="algebra",
        description="Lớp chuẩn",
        actor=gv,
    )
    assert cls["class_code"] == "ALG1-K69"
    assert cls["teacher_id"] == "GV_001"
    assert cls["student_count"] == 0

    # Duplicate class code rejected
    with pytest.raises(ValueError, match="tồn tại"):
        client.create_class("ALG1-K69", "Trùng mã", "algebra", actor=gv)

    # Cannot enroll teacher as student
    with pytest.raises(ValueError, match="sinh viên"):
        client.enroll_student(cls["class_id"], "GV_001", actor=gv)

    # Enroll SV2024_An (idempotent on repeat)
    client.enroll_student(cls["class_id"], "SV2024_An", actor=gv)
    client.enroll_student(cls["class_id"], "SV2024_An", actor=gv)

    enrolled_students = client.list_class_students(cls["class_id"], actor=gv)
    assert [s["user_id"] for s in enrolled_students] == ["SV2024_An"]
    assert all("password_hash" not in s for s in enrolled_students)

    an_classes = client.list_student_classes("SV2024_An", actor=sv_an)
    assert len(an_classes) == 1
    assert an_classes[0]["class_code"] == "ALG1-K69"
    assert an_classes[0]["teacher_name"] == "TS. Nguyễn Văn Giảng"

    # Remove enrollment
    assert client.remove_enrollment(cls["class_id"], "SV2024_An", actor=gv) is True
    assert client.list_student_classes("SV2024_An", actor=sv_an) == []


# ---------------------------------------------------------------------------
# 5. Legacy Goi-4 DB Migration & Phase 7.2 Schema/Lazy Facade Readiness
# ---------------------------------------------------------------------------

def test_legacy_goi4_db_migration_preserves_all_existing_data(tmp_path: Path) -> None:
    legacy_path = tmp_path / "legacy_goi4.db"
    conn = sqlite3.connect(str(legacy_path))
    conn.executescript(
        """
        CREATE TABLE users (
            user_id TEXT PRIMARY KEY,
            student_code_hash TEXT NOT NULL,
            display_name_redacted TEXT NOT NULL DEFAULT '[STUDENT]',
            created_at TEXT NOT NULL
        );
        CREATE TABLE problems (
            problem_id TEXT PRIMARY KEY,
            subject TEXT NOT NULL,
            topic TEXT NOT NULL,
            subtopic TEXT DEFAULT '',
            difficulty TEXT DEFAULT 'medium',
            prompt_latex TEXT NOT NULL,
            expected_answer_latex TEXT NOT NULL,
            expected_answer_sympy TEXT DEFAULT '',
            check_type TEXT NOT NULL,
            solution_steps_json TEXT NOT NULL DEFAULT '[]',
            rubric_json TEXT NOT NULL DEFAULT '{}',
            variant_templates_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE TABLE sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            problem_id TEXT NOT NULL,
            subject TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'completed',
            current_tier INTEGER NOT NULL DEFAULT 1,
            submission_mode TEXT NOT NULL DEFAULT 'text',
            ocr_image_path TEXT,
            ocr_result_json TEXT,
            submitted_answer_latex TEXT DEFAULT '',
            submitted_reasoning TEXT DEFAULT '',
            initial_sympy_status TEXT DEFAULT 'skipped',
            active_variant_json TEXT,
            tier3_triggered INTEGER NOT NULL DEFAULT 0,
            tier3_reason TEXT,
            ready_to_finish INTEGER NOT NULL DEFAULT 1,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            total_duration_ms REAL NOT NULL DEFAULT 0.0,
            total_llm_latency_ms REAL NOT NULL DEFAULT 0.0
        );
        CREATE TABLE turns (
            turn_id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            turn_no INTEGER NOT NULL,
            tier INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            prompt_text TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE evaluations (
            eval_id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL UNIQUE,
            user_id TEXT NOT NULL,
            problem_id TEXT NOT NULL,
            subject TEXT NOT NULL,
            tier1_score REAL NOT NULL DEFAULT 1.0,
            tier2_score REAL NOT NULL DEFAULT 1.0,
            tier3_score REAL,
            final_score REAL NOT NULL DEFAULT 1.0,
            understanding_level TEXT NOT NULL,
            tier3_triggered INTEGER NOT NULL DEFAULT 0,
            contradiction_flags_json TEXT NOT NULL DEFAULT '[]',
            injection_count INTEGER NOT NULL DEFAULT 0,
            sympy_parse_error_count INTEGER NOT NULL DEFAULT 0,
            ocr_error_flags_json TEXT NOT NULL DEFAULT '[]',
            total_duration_ms REAL NOT NULL DEFAULT 0.0,
            total_llm_latency_ms REAL NOT NULL DEFAULT 0.0,
            summary_feedback TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        INSERT INTO users (user_id, student_code_hash, created_at)
        VALUES ('SV_LEGACY_01', 'abc123hash', '2026-01-01T00:00:00+00:00');
        INSERT INTO problems (problem_id, subject, topic, prompt_latex, expected_answer_latex, check_type, created_at)
        VALUES ('CALC_01', 'calculus', 'limit', 'x', '1', 'limit', '2026-01-01T00:00:00+00:00');
        INSERT INTO sessions (session_id, user_id, problem_id, subject, started_at)
        VALUES ('sess_legacy_1', 'SV_LEGACY_01', 'CALC_01', 'calculus', '2026-01-01T00:00:00+00:00');
        INSERT INTO evaluations (session_id, user_id, problem_id, subject, understanding_level, created_at)
        VALUES ('sess_legacy_1', 'SV_LEGACY_01', 'CALC_01', 'calculus', 'Hieu', '2026-01-01T00:05:00+00:00');
        """
    )
    conn.commit()
    conn.close()

    # Opening with Database must migrate cleanly without losing legacy rows
    migrated_db = Database(legacy_path)
    legacy_user = migrated_db.get_user("SV_LEGACY_01")
    assert legacy_user is not None
    assert legacy_user["role"] == "student"
    assert legacy_user["is_active"] == 1
    assert legacy_user["password_hash"] == ""
    assert migrated_db.get_session("sess_legacy_1") is not None
    assert migrated_db.get_evaluation("sess_legacy_1")["understanding_level"] == "Hieu"

    # AuthService can seed demo accounts alongside preserved legacy rows
    auth = AuthService(migrated_db, auto_seed=True)
    assert auth.authenticate("gv_demo", DEFAULT_DEMO_PASSWORD) is not None
    assert migrated_db.get_user("SV_LEGACY_01") is not None


def test_schema_precreates_phase72_tables_and_lazy_facades_return_none(tmp_path: Path) -> None:
    client = SocraApiClient(db_path=tmp_path / "schema_check.db", llm_provider="mock")
    with client.db.connect() as conn:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    expected_tables = {
        "users",
        "problems",
        "sessions",
        "turns",
        "evaluations",
        "auth_sessions",
        "classes",
        "class_enrollments",
        "objective_questions",
        "exams",
        "exam_items",
        "exam_attempts",
        "exam_item_responses",
        "fsrs_cards",
        "study_goals",
        "comprehensive_tests",
    }
    assert expected_tables.issubset(tables)
    # After Phase 7.2A & 7.2B installation, lazy facades instantiate real ExamEngine & LearningLoopService
    from src.core.exam_engine import ExamEngine
    from src.core.learning_loop import LearningLoopService

    assert isinstance(client.exams, ExamEngine)
    assert isinstance(client.learning, LearningLoopService)


# ---------------------------------------------------------------------------
# 6. Streamlit AppTest E2E: AC1 & AC2 (including real reload via ?auth=)
# ---------------------------------------------------------------------------

def test_ui_ac1_login_rejection_role_isolation_and_logout_revocation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC1: Wrong password rejected, invalid token rejected, student isolated from teacher view."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "ac1_ui.db"))

    # 1. Invalid ?auth= token stays on login screen
    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25)
    at.query_params["auth"] = "invalid_forged_token"
    at.run()
    assert not at.exception
    assert at.session_state["socra_current_user"] is None
    assert any(b.key == "socra_btn_login" for b in at.button)

    # 2. Wrong password rejected
    at.text_input(key="socra_login_identifier").set_value("sv_an").run()
    at.text_input(key="socra_login_password").set_value("WrongPass!").run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"] is None
    assert any("không đúng" in e.value for e in at.error)

    # 3. Quick-fill SV Demo (An) and log in
    at.button(key="btn_fill_sv_an").click().run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"]["user_id"] == "SV2024_An"
    assert at.session_state["socra_current_user"]["role"] == "student"
    token = at.session_state["socra_auth_token"]
    assert token

    # No role-switch radio exists in sidebar, and spoofed ?role=teacher cannot unlock teacher dashboard
    assert not any(r.key == "socra_nav_role" for r in at.sidebar.radio)
    assert not any(r.key == "td_active_view" for r in at.radio)

    at_spoof = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25)
    at_spoof.query_params["auth"] = token
    at_spoof.query_params["role"] = "teacher"
    at_spoof.run()
    assert not at_spoof.exception
    assert at_spoof.session_state["socra_current_user"]["role"] == "student"
    assert not any(r.key == "td_active_view" for r in at_spoof.radio)
    assert any(r.key == "sf_subject_tabs" for r in at_spoof.radio)

    # 4. Logout revokes token -> reloading with old ?auth=token returns to login page
    at_spoof.sidebar.button(key="socra_btn_logout").click().run()
    assert not at_spoof.exception
    assert at_spoof.session_state["socra_current_user"] is None

    at_after_logout = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25)
    at_after_logout.query_params["auth"] = token
    at_after_logout.run()
    assert not at_after_logout.exception
    assert at_after_logout.session_state["socra_current_user"] is None
    assert any(b.key == "socra_btn_login" for b in at_after_logout.button)


def test_ui_ac2_teacher_class_enroll_student_alg04_and_reload_persistence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC2: Teacher creates class & enrolls SV; SV sees class, finishes ALG_04, reloads & keeps session + DB data."""
    db_path = tmp_path / "ac2_ui.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    # 1. Teacher logs in, creates class ALG1-K69, enrolls SV2024_An
    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    at.button(key="btn_fill_gv_demo").click().run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"]["role"] == "teacher"

    at.radio(key="td_active_view").set_value("classes").run()
    at.text_input(key="td_class_code").set_value("ALG1-K69").run()
    at.text_input(key="td_class_name").set_value("Đại số tuyến tính K69").run()
    at.selectbox(key="td_class_subject").set_value("algebra").run()
    at.button(key="td_btn_create_class").click().run()
    assert not at.exception
    assert any("ALG1-K69" in s.value for s in at.success)

    at.selectbox(key="td_enroll_student_id").set_value("SV2024_An").run()
    at.button(key="td_btn_enroll_student").click().run()
    assert not at.exception
    assert any("SV2024_An" in s.value for s in at.success)

    # 2. Teacher logs out; Student An logs in and sees ALG1-K69
    at.sidebar.button(key="socra_btn_logout").click().run()
    at.button(key="btn_fill_sv_an").click().run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception
    saved_token = at.session_state["socra_auth_token"]
    assert saved_token
    assert any("ALG1-K69" in h.value for h in at.html)

    # 3. Student An completes ALG_04 (Tier 1 -> Tier 2 -> Finish)
    at.radio(key="sf_subject_tabs").set_value("algebra").run()
    at.radio(key="sf_problem_list_algebra").set_value("ALG_04").run()
    at.text_input(key="sf_direct_latex_input").set_value(r"m \neq 2").run()
    at.button(key="btn_start_text_session").click().run()
    assert not at.exception
    sid = at.session_state["sf_session_id"]

    at.text_area(key=f"sf_t1_input_{sid}").set_value(
        "Ma trận vuông A khả nghịch khi det(A) khác 0 nên tồn tại A^-1 và hệ có nghiệm duy nhất A^-1 B."
    ).run()
    at.button(key="btn_submit_tier1").click().run()
    assert not at.exception
    variant = at.session_state["sf_active_variant"]
    assert variant is not None

    at.text_input(key=f"sf_t2_latex_{sid}").set_value(variant["expected_answer_latex"]).run()
    at.text_area(key=f"sf_t2_reason_{sid}").set_value(
        "Áp dụng đúng định lý Kronecker-Capelli và tính định thức trực tiếp theo biến đổi hàng."
    ).run()
    at.button(key="btn_submit_tier2").click().run()
    assert not at.exception

    # If Tier 3 triggered, finish it too so the session completes cleanly
    if not at.session_state["sf_ready_to_finish"]:
        v3 = at.session_state["sf_active_variant"]
        at.text_input(key=f"sf_t3_latex_{sid}").set_value(v3["expected_answer_latex"]).run()
        at.text_area(key=f"sf_t3_reason_{sid}").set_value(
            "Xét điều kiện hạng ma trận mở rộng bằng hạng ma trận hệ số."
        ).run()
        at.button(key="btn_submit_tier3").click().run()
        assert not at.exception

    at.button(key="btn_finish_session").click().run()
    assert not at.exception
    assert at.session_state["sf_stage"] == "finished"

    # 4. Simulate full browser reload (brand new AppTest with only ?auth=<token>)
    at_reloaded = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25)
    at_reloaded.query_params["auth"] = saved_token
    at_reloaded.run()
    assert not at_reloaded.exception

    # Session restored from SQLite, enrolled class still visible, completed ALG_04 persisted & displayed!
    assert at_reloaded.session_state["socra_current_user"]["user_id"] == "SV2024_An"
    assert at_reloaded.session_state["socra_current_user"]["role"] == "student"
    assert any("ALG1-K69" in h.value for h in at_reloaded.html)
    assert any("ALG_04" in h.value and sid in h.value for h in at_reloaded.html)

    # Verify SQLite directly holds class_id and completed evaluation for SV2024_An
    verify_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    persisted_session = verify_client.db.get_session(sid)
    assert persisted_session is not None
    assert persisted_session["status"] == "completed"
    assert persisted_session["class_id"] is not None
    assert verify_client.db.get_evaluation(sid) is not None
