"""Automated tests for Phase 7.2A: Hybrid Exams, Shared/Class Question Banks & Focal Oral Selection."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.core.auth import DEFAULT_DEMO_PASSWORD
from src.core.exam_engine import (
    CRITERION_HIGH_RISK_OR_WRONG_ESSAY,
    CRITERION_MANDATORY_TEACHER,
    CRITERION_OBJECTIVE_WEAK_TOPIC,
    ExamEngine,
)
from src.ui.api_client import SocraApiClient

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_DIR = REPO_ROOT / "src" / "ui"


# ---------------------------------------------------------------------------
# 1. Architecture Boundary Check
# ---------------------------------------------------------------------------

def test_phase72a_ui_pages_have_no_forbidden_direct_imports() -> None:
    """exam_flow.py and teacher_dashboard.py must talk to backend exclusively via SocraApiClient."""
    targets = [
        UI_DIR / "pages" / "exam_flow.py",
        UI_DIR / "pages" / "teacher_dashboard.py",
    ]
    forbidden = (
        "src.core",
        "src.ocr",
        "src.sympy_judge",
        "sqlite3",
        "google.genai",
        "openai",
    )
    for py_file in targets:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden), (
                        f"Forbidden import {alias.name!r} in {py_file.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden), (
                    f"Forbidden import from {node.module!r} in {py_file.name}"
                )


# ---------------------------------------------------------------------------
# 2. AC1: Objective Question Bank (>= 16 MCQ + T/F, both subjects) & Anti-Leak
# ---------------------------------------------------------------------------

def test_ac1_objective_bank_seeded_idempotently_and_never_leaks_answers_to_student(
    tmp_path: Path,
) -> None:
    client = SocraApiClient(db_path=tmp_path / "ac1_bank.db", llm_provider="mock")
    assert isinstance(client.exams, ExamEngine)

    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]

    # Idempotent reseeding keeps exact count
    first_all = client.exams.list_objective_questions(actor=gv, include_answers=True)
    client.exams.seed_objective_questions()
    second_all = client.exams.list_objective_questions(actor=gv, include_answers=True)
    assert len(first_all) == len(second_all)
    assert len(first_all) >= 20  # AC1 requires >= 16

    calc_qs = [q for q in first_all if q["subject"] == "calculus"]
    alg_qs = [q for q in first_all if q["subject"] == "algebra"]
    assert len(calc_qs) >= 10
    assert len(alg_qs) >= 10

    # Verify canonical original topic keys across both subjects
    assert {"limit", "derivative", "integral"}.issubset({q["topic"] for q in calc_qs})
    assert {"determinant", "linear_system", "matrix", "rank", "vector_space"}.issubset(
        {q["topic"] for q in alg_qs}
    )

    # Both MCQ (4 options) and True/False present in both subjects
    for group in (calc_qs, alg_qs):
        qtypes = {q["question_type"] for q in group}
        assert qtypes == {"mcq", "true_false"}
        for q in group:
            if q["question_type"] == "mcq":
                assert len(q["options"]) == 4
            else:
                assert {o["key"] for o in q["options"]} == {"True", "False"}
            assert q["correct_option"]
            assert q["explanation"]

    # Anti-leak: student MUST NEVER receive correct_option, explanation, or subtopic
    student_qs = client.exams.list_objective_questions(actor=sv_an, include_answers=True)
    assert len(student_qs) == len(first_all)
    for q in student_qs:
        assert "correct_option" not in q
        assert "explanation" not in q
        assert "subtopic" not in q

    # Default shared hybrid exams exist and strip ALL answers/rubrics/subtopics when taken
    exams = client.exams.list_exams_for_user(actor=sv_an)
    exam_ids = {e["exam_id"] for e in exams}
    assert {"EXAM_SHARED_CALC_01", "EXAM_SHARED_ALG_01"}.issubset(exam_ids)

    taking = client.exams.get_exam_for_taking("EXAM_SHARED_CALC_01", actor=sv_an)
    assert len(taking["items"]) >= 5
    for it in taking["items"]:
        q = it["question"]
        for forbidden_key in (
            "correct_option",
            "explanation",
            "expected_answer_latex",
            "expected_answer_sympy",
            "rubric",
            "variant_templates",
            "subtopic",
        ):
            assert forbidden_key not in q


# ---------------------------------------------------------------------------
# 3. AC2: Auto-Grading, Valid-Evidence Contract (7.2B), 3-Criteria Oral & E2E
# ---------------------------------------------------------------------------

def test_ac2_three_criteria_oral_selector_and_max_oral_cap(tmp_path: Path) -> None:
    client = SocraApiClient(db_path=tmp_path / "criteria.db", llm_provider="mock")
    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]

    # Build a 3-essay exam to exercise all 3 criteria and verify cap <= 2
    exam = client.exams.create_exam(
        actor=gv,
        title="Kiểm chứng 3 tiêu chí chọn lọc vấn đáp",
        subject="calculus",
        scope="shared",
        items=[
            {"item_type": "mcq", "question_ref_id": "OBJ_CALC_01", "points": 1.0},  # limit
            {"item_type": "true_false", "question_ref_id": "OBJ_CALC_07", "points": 1.0},  # derivative
            {"item_type": "essay", "question_ref_id": "CALC_01", "points": 3.0, "is_mandatory_oral": False},  # limit (easy)
            {"item_type": "essay", "question_ref_id": "CALC_04", "points": 3.0, "is_mandatory_oral": False},  # derivative (easy)
            {"item_type": "essay", "question_ref_id": "CALC_06", "points": 3.0, "is_mandatory_oral": True},  # integral (mandatory)
        ],
        config={"max_oral_items": 2},
    )

    attempt = client.exams.start_exam_attempt(exam["exam_id"], actor=sv_an)
    res = client.exams.submit_exam_written(
        attempt_id=attempt["attempt_id"],
        actor=sv_an,
        objective_answers={
            "OBJ_CALC_01": "A",  # WRONG (correct is C) -> makes 'limit' weak topic!
            "OBJ_CALC_07": "False",  # CORRECT -> 'derivative' not weak
        },
        essay_answers={
            "CALC_01": {"answer_latex": "999", "reasoning": "Sai đáp án."},  # wrong SymPy + weak topic
            "CALC_04": {"answer_latex": "2x e^{x^2}", "reasoning": "Đúng."},  # easy & correct
            "CALC_06": {"answer_latex": "", "reasoning": ""},  # mandatory + blank
        },
    )

    targets = res["oral_targets"]
    # Capped at <= 2 even though there are 3 essays
    assert len(targets) == 2
    by_pid = {t["problem_id"]: t for t in targets}
    assert "CALC_06" in by_pid
    assert "CALC_01" in by_pid
    assert "CALC_04" not in by_pid

    # Verify all 3 canonical criteria fired accurately
    assert CRITERION_MANDATORY_TEACHER in by_pid["CALC_06"]["criteria_codes"]
    assert CRITERION_HIGH_RISK_OR_WRONG_ESSAY in by_pid["CALC_06"]["criteria_codes"]
    assert CRITERION_OBJECTIVE_WEAK_TOPIC in by_pid["CALC_01"]["criteria_codes"]
    assert CRITERION_HIGH_RISK_OR_WRONG_ESSAY in by_pid["CALC_01"]["criteria_codes"]
    assert all(t["reason_vi"] for t in targets)


def test_ac2_hybrid_exam_e2e_valid_evidence_blank_parse_error_and_oral_sqlite(
    tmp_path: Path,
) -> None:
    client = SocraApiClient(
        db_path=tmp_path / "ac2_e2e.db",
        llm_provider="mock",
        variant_seed=42,
    )
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]

    attempt = client.exams.start_exam_attempt("EXAM_SHARED_ALG_01", actor=sv_an)
    assert attempt["status"] == "in_progress"

    # Submit written part with:
    # - 2 right objective, 1 wrong objective, 1 BLANK objective (must be is_valid_evidence=0, score_ratio=None)
    # - 1 essay with LaTeX parse_error (must be is_valid_evidence=0, score_ratio=None)
    # - 1 mandatory essay ALG_04 with valid LaTeX answer
    written = client.exams.submit_exam_written(
        attempt_id=attempt["attempt_id"],
        actor=sv_an,
        objective_answers={
            "OBJ_ALG_01": "C",       # correct (54)
            "OBJ_ALG_04": "A",       # wrong (correct C) -> linear_system weak
            "OBJ_ALG_03": "False",   # correct
            "OBJ_ALG_06": "",        # BLANK -> is_valid_evidence=0, score_ratio=None!
        },
        essay_answers={
            "ALG_01": {"answer_latex": r"\frac{1}{", "reasoning": "Lỗi cú pháp"},  # parse_error!
            "ALG_04": {"answer_latex": r"m \neq 2", "reasoning": "det(A) = m - 2 khác 0."},
        },
    )

    assert written["objective_score"] == pytest.approx(2.0)
    assert written["objective_max"] == pytest.approx(4.0)
    assert written["attempt"]["status"] == "objective_submitted"
    assert 1 <= len(written["oral_targets"]) <= 2

    # Check exam_item_responses contract for Phase 7.2B Mastery Gap Map!
    with client.db.connect() as conn:
        rows = {
            r["question_ref_id"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM exam_item_responses WHERE attempt_id = ?",
                (attempt["attempt_id"],),
            ).fetchall()
        }
    assert rows["OBJ_ALG_01"]["is_valid_evidence"] == 1
    assert rows["OBJ_ALG_01"]["score_ratio"] == pytest.approx(1.0)
    assert rows["OBJ_ALG_04"]["is_valid_evidence"] == 1
    assert rows["OBJ_ALG_04"]["score_ratio"] == pytest.approx(0.0)
    # Blank objective -> invalid evidence, None score_ratio
    assert rows["OBJ_ALG_06"]["is_valid_evidence"] == 0
    assert rows["OBJ_ALG_06"]["score_ratio"] is None
    assert rows["OBJ_ALG_06"]["is_correct"] is None
    # Parse-error essay -> invalid evidence, None score_ratio, sympy_status='parse_error'
    assert rows["ALG_01"]["sympy_status"] == "parse_error"
    assert rows["ALG_01"]["is_valid_evidence"] == 0
    assert rows["ALG_01"]["score_ratio"] is None

    # Complete oral defense (2-3 tiers) for every selected focal essay target
    for target in written["oral_targets"]:
        pid = target["problem_id"]
        oral_start = client.exams.start_oral_for_attempt_item(
            attempt_id=attempt["attempt_id"],
            problem_id=pid,
            actor=sv_an,
        )
        sid = oral_start.session_id

        # Session linked to exam_attempt_id in SQLite
        sess_row = client.db.get_session(sid)
        assert sess_row is not None
        assert sess_row["exam_attempt_id"] == attempt["attempt_id"]

        # Tier 1
        r1 = client.submit_answer(
            session_id=sid,
            reasoning_text=(
                "Áp dụng tính chất phần bù đại số (-1)^(i+j), định lý Cramer khi det(A) khác 0 "
                "thì ma trận khả nghịch và hệ có nghiệm duy nhất."
            ),
        )
        assert r1.next_variant is not None

        # Tier 2
        r2 = client.submit_answer(
            session_id=sid,
            answer_latex=r1.next_variant.expected_answer_latex,
            reasoning_text="Biến đổi sơ cấp hàng và tính định thức trực tiếp.",
        )
        # Tier 3 if triggered
        if not r2.ready_to_finish:
            assert r2.next_variant is not None
            r3 = client.submit_answer(
                session_id=sid,
                answer_latex=r2.next_variant.expected_answer_latex,
                reasoning_text="Kiểm tra hạng ma trận mở rộng theo định lý Kronecker-Capelli.",
            )
            assert r3.ready_to_finish is True

        comp = client.exams.complete_oral_for_attempt_item(
            attempt_id=attempt["attempt_id"],
            session_id=sid,
            actor=sv_an,
        )
        assert comp["final_score"] >= 0.0

    # After finishing all focal oral items, attempt is auto-finalized & persisted in SQLite
    detail = client.exams.get_attempt_detail(attempt["attempt_id"], actor=sv_an)
    assert detail is not None
    assert detail["attempt"]["status"] == "completed"
    assert detail["attempt"]["total_score"] is not None
    assert 0.0 <= float(detail["attempt"]["total_score"]) <= 10.0
    assert len(detail["oral_sessions"]) == len(written["oral_targets"])
    assert all(s["status"] == "completed" for s in detail["oral_sessions"])

    # Verify oral_session_id synced into exam_item_responses
    essay_resps = [r for r in detail["responses"] if r["item_type"] == "essay"]
    for target in written["oral_targets"]:
        matched = [r for r in essay_resps if r["question_ref_id"] == target["problem_id"]]
        assert len(matched) == 1
        assert matched[0]["oral_session_id"] is not None
        assert matched[0]["is_valid_evidence"] == 1


# ---------------------------------------------------------------------------
# 4. AC3: Shared vs Class-Private Bank & Strict Class Isolation
# ---------------------------------------------------------------------------

def test_ac3_class_private_questions_and_exams_isolated_between_classes(tmp_path: Path) -> None:
    client = SocraApiClient(db_path=tmp_path / "ac3_isolation.db", llm_provider="mock")
    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    sv_minh = client.login("sv_minh", DEFAULT_DEMO_PASSWORD)["user"]

    # Create Class A (An enrolled) and Class B (Minh enrolled)
    cls_a = client.create_class("CALC-A", "Giải tích 1 - Nhóm A", "calculus", actor=gv)
    cls_b = client.create_class("CALC-B", "Giải tích 1 - Nhóm B", "calculus", actor=gv)
    client.enroll_student(cls_a["class_id"], "SV2024_An", actor=gv)
    client.enroll_student(cls_b["class_id"], "SV2024_Minh", actor=gv)

    # Students CANNOT create class questions, essay problems, or exams
    with pytest.raises(PermissionError):
        client.exams.create_class_objective_question(
            actor=sv_an,
            class_id=cls_a["class_id"],
            subject="calculus",
            topic="limit",
            question_type="true_false",
            prompt_latex="Test hack",
            options=[{"key": "True", "label": "Đúng"}, {"key": "False", "label": "Sai"}],
            correct_option="True",
        )
    with pytest.raises(PermissionError):
        client.exams.create_class_essay_problem(
            actor=sv_an,
            class_id=cls_a["class_id"],
            subject="calculus",
            topic="limit",
            prompt_latex="Test hack",
            expected_answer_latex="1",
        )
    with pytest.raises(PermissionError):
        client.exams.create_exam(
            actor=sv_an,
            title="Hack Exam",
            subject="calculus",
            items=[{"item_type": "mcq", "question_ref_id": "OBJ_CALC_01"}],
        )

    # Teacher creates class-private MCQ, True/False, Essay, and Exam for Class A
    priv_mcq = client.exams.create_class_objective_question(
        actor=gv,
        class_id=cls_a["class_id"],
        subject="calculus",
        topic="limit",
        question_type="mcq",
        prompt_latex=r"Tính $\lim_{x \to 0} \frac{\sin(5x)}{x}$.",
        options=[
            {"key": "A", "label": "$1$"},
            {"key": "B", "label": "$5$"},
            {"key": "C", "label": "$0$"},
            {"key": "D", "label": "$\\frac{1}{5}$"},
        ],
        correct_option="B",
        explanation="Dùng giới hạn cơ bản sin(5x)/(5x) -> 1.",
    )
    priv_essay = client.exams.create_class_essay_problem(
        actor=gv,
        class_id=cls_a["class_id"],
        subject="calculus",
        topic="derivative",
        prompt_latex=r"Tính đạo hàm của $f(x) = 3x^{2} + 2$ tại $x = 1$.",
        expected_answer_latex="6",
        check_type="value",
        difficulty="medium",
    )

    # Original 16 shared problems MUST remain untouched (`scope='shared'`)
    shared_essays = client.exams.list_essay_problems(scope="shared", actor=gv)
    assert len(shared_essays) == 16

    # Cannot attach Class A's private question into a shared exam or Class B's exam
    with pytest.raises(ValueError):
        client.exams.create_exam(
            actor=gv,
            title="Leak Attempt Shared",
            subject="calculus",
            scope="shared",
            items=[{"item_type": "mcq", "question_ref_id": priv_mcq["question_id"]}],
        )
    with pytest.raises(ValueError):
        client.exams.create_exam(
            actor=gv,
            title="Leak Attempt Class B",
            subject="calculus",
            scope="class",
            class_id=cls_b["class_id"],
            items=[{"item_type": "mcq", "question_ref_id": priv_mcq["question_id"]}],
        )

    # Teacher creates Class A private hybrid exam using private MCQ + private Essay
    priv_exam = client.exams.create_exam(
        actor=gv,
        title="Đề kiểm tra riêng Nhóm A",
        subject="calculus",
        scope="class",
        class_id=cls_a["class_id"],
        items=[
            {"item_type": "mcq", "question_ref_id": priv_mcq["question_id"], "points": 2.0},
            {"item_type": "essay", "question_ref_id": priv_essay["problem_id"], "points": 8.0, "is_mandatory_oral": True},
        ],
    )

    # SV An (Class A) SEES private questions & private exam
    an_qids = {q["question_id"] for q in client.exams.list_objective_questions(actor=sv_an)}
    an_eids = {e["exam_id"] for e in client.exams.list_exams_for_user(actor=sv_an)}
    assert priv_mcq["question_id"] in an_qids
    assert priv_exam["exam_id"] in an_eids

    # SV Minh (Class B) DOES NOT SEE Class A's private questions or private exam
    minh_qids = {q["question_id"] for q in client.exams.list_objective_questions(actor=sv_minh)}
    minh_eids = {e["exam_id"] for e in client.exams.list_exams_for_user(actor=sv_minh)}
    assert priv_mcq["question_id"] not in minh_qids
    assert priv_exam["exam_id"] not in minh_eids

    # Direct access by SV Minh to Class A's bank or exam raises PermissionError!
    with pytest.raises(PermissionError):
        client.exams.list_objective_questions(class_id=cls_a["class_id"], actor=sv_minh)
    with pytest.raises(PermissionError):
        client.exams.list_exams_for_user(class_id=cls_a["class_id"], actor=sv_minh)
    with pytest.raises(PermissionError):
        client.exams.get_exam_for_taking(priv_exam["exam_id"], actor=sv_minh)
    with pytest.raises(PermissionError):
        client.exams.start_exam_attempt(priv_exam["exam_id"], actor=sv_minh)

    # SV An completes Class A's private exam including oral defense on the custom class essay!
    att = client.exams.start_exam_attempt(priv_exam["exam_id"], actor=sv_an)
    w = client.exams.submit_exam_written(
        attempt_id=att["attempt_id"],
        actor=sv_an,
        objective_answers={priv_mcq["question_id"]: "B"},
        essay_answers={priv_essay["problem_id"]: {"answer_latex": "6", "reasoning": "f'(x)=6x -> f'(1)=6"}},
    )
    assert w["objective_score"] == pytest.approx(2.0)
    assert w["oral_targets"][0]["problem_id"] == priv_essay["problem_id"]

    oral = client.exams.start_oral_for_attempt_item(att["attempt_id"], priv_essay["problem_id"], actor=sv_an)
    r1 = client.submit_answer(oral.session_id, reasoning_text="Đạo hàm của 3x^2 + 2 là 6x, điều kiện hàm đa thức khả vi mọi nơi.")
    r2 = client.submit_answer(
        oral.session_id,
        answer_latex=r1.next_variant.expected_answer_latex,
        reasoning_text="Thay x = 1 vào đạo hàm 6x thu được 6.",
    )
    if not r2.ready_to_finish:
        client.submit_answer(
            oral.session_id,
            answer_latex=r2.next_variant.expected_answer_latex,
            reasoning_text="Hàm đa thức khả vi tại mọi điểm.",
        )
    done = client.exams.complete_oral_for_attempt_item(att["attempt_id"], oral.session_id, actor=sv_an)
    assert done["all_orals_completed"] is True
    assert done["attempt"]["status"] == "completed"

    # Student Minh CANNOT read Student An's attempt history or attempt detail
    with pytest.raises(PermissionError):
        client.exams.list_student_attempts("SV2024_An", actor=sv_minh)
    with pytest.raises(PermissionError):
        client.exams.get_attempt_detail(att["attempt_id"], actor=sv_minh)

    # Student An & Teacher CAN read An's attempts
    assert len(client.exams.list_student_attempts("SV2024_An", actor=sv_an)) == 1
    assert len(client.exams.list_student_attempts("SV2024_An", actor=gv)) == 1


# ---------------------------------------------------------------------------
# 5. Streamlit UI AppTest: Teacher Bank Tab & Student Hybrid Exam Flow
# ---------------------------------------------------------------------------

def test_ui_teacher_bank_tab_creates_class_questions_and_private_exam(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Drive teacher_dashboard.py 'bank' tab to create class-private MCQ, Essay, and Hybrid Exam."""
    db_path = tmp_path / "ui_teacher_bank.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    # Pre-create one class so teacher can immediately author private items for it
    seed_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    gv = seed_client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    cls = seed_client.create_class("CALC1-72A", "Giải tích 1 - 7.2A", "calculus", actor=gv)
    seed_client.enroll_student(cls["class_id"], "SV2024_An", actor=gv)

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception
    at.button(key="btn_fill_gv_demo").click().run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception

    # Switch to Kho đề & Bài thi tab
    at.radio(key="td_active_view").set_value("bank").run()
    assert not at.exception

    # 1. Create a class-private MCQ question
    at.text_area(key="td_bank_obj_prompt").set_value(r"Tính $\lim_{x \to 0} \frac{\sin(4x)}{x}$.").run()
    at.text_input(key="td_bank_obj_opt_a").set_value("$1$").run()
    at.text_input(key="td_bank_obj_opt_b").set_value("$4$").run()
    at.text_input(key="td_bank_obj_opt_c").set_value("$0$").run()
    at.text_input(key="td_bank_obj_opt_d").set_value("$\\frac{1}{4}$").run()
    at.selectbox(key="td_bank_obj_correct_mcq").set_value("B").run()
    at.button(key="td_btn_create_class_obj").click().run()
    assert not at.exception
    assert any("CALC1-72A" in s.value for s in at.success)

    # 2. Create a class-private Essay problem
    at.text_area(key="td_bank_essay_prompt").set_value(r"Tính $\lim_{x \to 0} \frac{e^{2x} - 1}{x}$.").run()
    at.text_input(key="td_bank_essay_answer").set_value("2").run()
    at.button(key="td_btn_create_class_essay").click().run()
    assert not at.exception
    assert any("CALC1-72A" in s.value for s in at.success)

    # 3. Verify persisted in SQLite & isolated from SV2024_Minh
    verify_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    sv_an = verify_client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    sv_minh = verify_client.login("sv_minh", DEFAULT_DEMO_PASSWORD)["user"]

    cls_objs = verify_client.exams.list_objective_questions(scope="class", class_id=cls["class_id"], actor=gv)
    cls_essays = verify_client.exams.list_essay_problems(scope="class", class_id=cls["class_id"], actor=gv)
    assert len(cls_objs) == 1
    assert len(cls_essays) == 1
    assert cls_objs[0]["question_id"] in {q["question_id"] for q in verify_client.exams.list_objective_questions(actor=sv_an)}
    assert cls_objs[0]["question_id"] not in {q["question_id"] for q in verify_client.exams.list_objective_questions(actor=sv_minh)}

    # 4. Publish a class-private Hybrid Exam from the UI
    at.text_input(key="td_exam_title").set_value("Bài thi riêng lớp CALC1-72A").run()
    at.radio(key="td_exam_scope").set_value("class").run()
    at.multiselect(
        key=f"td_exam_obj_picks_class_calculus_{cls['class_id']}"
    ).set_value([cls_objs[0]["question_id"]]).run()
    at.multiselect(
        key=f"td_exam_essay_picks_class_calculus_{cls['class_id']}"
    ).set_value([cls_essays[0]["problem_id"]]).run()
    at.button(key="td_btn_create_exam").click().run()
    assert not at.exception
    assert any("Bài thi riêng lớp CALC1-72A" in s.value for s in at.success)

    an_exam_titles = {e["title"] for e in verify_client.exams.list_exams_for_user(actor=sv_an)}
    minh_exam_titles = {e["title"] for e in verify_client.exams.list_exams_for_user(actor=sv_minh)}
    assert "Bài thi riêng lớp CALC1-72A" in an_exam_titles
    assert "Bài thi riêng lớp CALC1-72A" not in minh_exam_titles


def test_ui_exam_flow_end_to_end_taking_auto_grade_and_oral(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Drive src/ui/pages/exam_flow.py end-to-end as SV2024_An via a minimal Streamlit harness."""
    db_path = tmp_path / "ui_exam_flow.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    harness = """
import streamlit as st
from src.ui.api_client import SocraApiClient
from src.ui.pages.exam_flow import render_exam_flow

client = SocraApiClient(llm_provider="mock")
user = client.login("sv_an", "Socra@2026")["user"]
render_exam_flow(client, current_user=user)
"""
    at = AppTest.from_string(harness, default_timeout=25).run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "select"

    # Start shared Calculus hybrid exam
    at.button(key="ef_btn_start_EXAM_SHARED_CALC_01").click().run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "taking"
    att_id = at.session_state["ef_attempt_id"]

    # Anti-leak check on rendered taking screen: explanation text MUST NOT appear
    rendered_text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "Đáp án đúng" not in rendered_text
    assert "Đặt $t = 3x" not in rendered_text

    # Fill objective answers (leave OBJ_CALC_11 blank on purpose) + essay answers
    at.radio(key=f"ef_ans_mcq_{att_id}_OBJ_CALC_01").set_value("C").run()
    at.radio(key=f"ef_ans_mcq_{att_id}_OBJ_CALC_05").set_value("B").run()
    at.radio(key=f"ef_ans_tf_{att_id}_OBJ_CALC_03").set_value("True").run()  # wrong -> limit weak
    at.text_input(key=f"ef_essay_latex_{att_id}_CALC_01").set_value("1").run()
    at.text_input(key=f"ef_essay_latex_{att_id}_CALC_04").set_value(r"2x e^{x^2}").run()
    at.button(key="ef_btn_submit_written").click().run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "written_review"

    targets = at.session_state["ef_written_result"]["oral_targets"]
    assert 1 <= len(targets) <= 2

    # Run oral defense for each selected focal target
    for target in targets:
        pid = target["problem_id"]
        at.button(key=f"ef_btn_start_oral_{pid}").click().run()
        assert not at.exception
        assert at.session_state["ef_stage"] == "oral"
        sid = at.session_state["ef_oral_session_id"]

        # Tier 1
        at.text_area(key=f"ef_oral_reason_{sid}_1").set_value(
            "Dạng vô định 0/0, tử và mẫu khả vi quanh 0, đạo hàm mẫu khác 0 và áp dụng quy tắc hàm hợp chuẩn."
        ).run()
        at.button(key="ef_btn_submit_oral_t1").click().run()
        assert not at.exception

        # Tier 2
        v2 = at.session_state["ef_oral_active_variant"]
        assert v2 is not None
        at.text_input(key=f"ef_oral_latex_{sid}_2").set_value(v2["expected_answer_latex"]).run()
        at.text_area(key=f"ef_oral_reason_{sid}_2").set_value(
            "Áp dụng đúng điều kiện vô định và quy tắc đạo hàm hàm hợp."
        ).run()
        at.button(key="ef_btn_submit_oral_t2").click().run()
        assert not at.exception

        # Tier 3 if triggered
        if not at.session_state["ef_oral_ready_to_finish"]:
            v3 = at.session_state["ef_oral_active_variant"]
            assert v3 is not None
            at.text_input(key=f"ef_oral_latex_{sid}_3").set_value(v3["expected_answer_latex"]).run()
            at.text_area(key=f"ef_oral_reason_{sid}_3").set_value(
                "Kiểm tra điều kiện tồn tại và đạo hàm hợp lệ."
            ).run()
            at.button(key="ef_btn_submit_oral_t3").click().run()
            assert not at.exception

        at.button(key=f"ef_btn_complete_oral_{sid}").click().run()
        assert not at.exception

    assert at.session_state["ef_stage"] == "completed"

    # Confirm final completed attempt persisted in SQLite
    verify_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    sv_an = verify_client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    saved = verify_client.exams.get_attempt_detail(att_id, actor=sv_an)
    assert saved is not None
    assert saved["attempt"]["status"] == "completed"
    assert saved["attempt"]["total_score"] is not None


# ---------------------------------------------------------------------------
# 6. Regression Tests for QA-7.2A Bug Report (Fix Round 2)
# ---------------------------------------------------------------------------

def test_bug1_class_essay_all_10_check_types_preserve_sympy_and_self_verify_on_tier2_tier3(
    tmp_path: Path,
) -> None:
    """Bug #1 regression: create_class_essay_problem preserves exact SymPy expr across all 10 check_types."""
    from src.sympy_judge import generate_variant, verify_answer

    client = SocraApiClient(db_path=tmp_path / "bug1_sympy.db", llm_provider="mock")
    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    cls_calc = client.create_class("CALC-10CT", "Giải tích 1 - 10CT", "calculus", actor=gv)
    cls_alg = client.create_class("ALG-10CT", "Đại số - 10CT", "algebra", actor=gv)

    cases = [
        ("value", "algebra", cls_alg["class_id"], "determinant", "5"),
        ("limit", "calculus", cls_calc["class_id"], "limit", r"\frac{1}{2}"),
        ("limit", "calculus", cls_calc["class_id"], "limit", r"\text{DNE}"),
        ("derivative", "calculus", cls_calc["class_id"], "derivative", r"2x\ln x + x"),
        ("definite_integral", "calculus", cls_calc["class_id"], "integral", r"\frac{1}{2}\ln 2"),
        ("antiderivative", "calculus", cls_calc["class_id"], "integral", r"(x - 1)e^{x} + C"),
        ("condition", "algebra", cls_alg["class_id"], "linear_system", r"m \neq 2"),
        ("condition", "algebra", cls_alg["class_id"], "linear_system", r"m \in \mathbb{R} \setminus \{2\}"),
        ("matrix", "algebra", cls_alg["class_id"], "matrix", r"\begin{pmatrix} 3 & -1 \\ -5 & 2 \end{pmatrix}"),
        ("vector", "algebra", cls_alg["class_id"], "vector_space", r"(1, 2, 3)"),
        ("tuple_values", "algebra", cls_alg["class_id"], "linear_system", r"(2, 8)"),
        ("nullspace_basis", "algebra", cls_alg["class_id"], "vector_space", r"\{(-2, 1, 0, 0), (-2, 0, -1, 1)\}"),
    ]

    for check_type, subject, cid, topic, expected_latex in cases:
        prob = client.exams.create_class_essay_problem(
            actor=gv,
            class_id=cid,
            subject=subject,
            topic=topic,
            prompt_latex=f"Đề mẫu cho {check_type}: đáp án là ${expected_latex}$.",
            expected_answer_latex=expected_latex,
            check_type=check_type,
        )
        assert prob["expected_answer_sympy"] != "0", f"Fell back to '0' for {check_type} / {expected_latex}"

        for tier in (2, 3):
            variant = generate_variant(prob, tier=tier, seed=42)
            verdict = verify_answer(
                student_latex=expected_latex,
                expected_latex=variant["expected_answer_latex"],
                subject=subject,
                check_type=check_type,
            )
            assert verdict["status"] == "correct", (
                f"Self-verify failed for {check_type} tier {tier}: "
                f"saved_sympy={prob['expected_answer_sympy']!r}, "
                f"variant_expected={variant['expected_answer_latex']!r}, verdict={verdict}"
            )

    # Unparseable LaTeX without fallback SymPy expression MUST raise ValueError (never silently save '0')
    with pytest.raises(ValueError):
        client.exams.create_class_essay_problem(
            actor=gv,
            class_id=cls_alg["class_id"],
            subject="algebra",
            topic="determinant",
            prompt_latex="Broken answer test",
            expected_answer_latex=r"\frac{1}{",
            check_type="value",
        )


def test_bug2_class_private_essay_never_leaks_in_student_flow_list_problems_or_start_session(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Bug #2 regression: Class A private essay MUST NOT appear in student_flow/list_problems or start_session for Class B."""
    db_path = tmp_path / "bug2_isolation.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    client = SocraApiClient(db_path=db_path, llm_provider="mock")
    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    sv_minh = client.login("sv_minh", DEFAULT_DEMO_PASSWORD)["user"]

    cls_a = client.create_class("ALG-A", "Đại số Nhóm A", "algebra", actor=gv)
    cls_b = client.create_class("ALG-B", "Đại số Nhóm B", "algebra", actor=gv)
    client.enroll_student(cls_a["class_id"], "SV2024_An", actor=gv)
    client.enroll_student(cls_b["class_id"], "SV2024_Minh", actor=gv)

    secret_marker = "BI_MAT_LOP_A_999"
    priv_prob = client.exams.create_class_essay_problem(
        actor=gv,
        class_id=cls_a["class_id"],
        subject="algebra",
        topic="determinant",
        prompt_latex=f"Đề riêng {secret_marker}: tính định thức bằng 7.",
        expected_answer_latex="7",
        check_type="value",
    )
    priv_pid = priv_prob["problem_id"]

    # Backend API isolation checks
    assert priv_pid not in {p["problem_id"] for p in client.list_problems()}
    assert len(client.list_problems()) == 16  # Shared Goi 1 bank unchanged
    assert priv_pid not in {p["problem_id"] for p in client.list_problems(subject="algebra", actor=sv_minh)}
    assert priv_pid in {p["problem_id"] for p in client.list_problems(subject="algebra", actor=sv_an)}
    assert priv_pid in {p["problem_id"] for p in client.list_problems(subject="algebra", actor=gv)}

    # start_session MUST block student from Class B with PermissionError (both with and without actor)
    with pytest.raises(PermissionError):
        client.start_session(
            user_id="SV2024_Minh",
            problem_id=priv_pid,
            subject="algebra",
            submitted_answer_latex="7",
            actor=sv_minh,
        )
    with pytest.raises(PermissionError):
        client.start_session(
            user_id="SV2024_Minh",
            problem_id=priv_pid,
            subject="algebra",
            submitted_answer_latex="7",
        )

    # Enrolled Student An CAN start a session on Class A's private problem
    sess_an = client.start_session(
        user_id="SV2024_An",
        problem_id=priv_pid,
        subject="algebra",
        submitted_answer_latex="7",
        actor=sv_an,
    )
    assert sess_an.problem_id == priv_pid
    assert sess_an.initial_sympy_result is not None
    assert sess_an.initial_sympy_result.status == "correct"

    # Full Streamlit app.py UI check: SV Minh (Class B) MUST NOT see Class A's private problem
    at_minh = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    at_minh.button(key="btn_fill_sv_minh").click().run()
    at_minh.button(key="socra_btn_login").click().run()
    assert not at_minh.exception
    at_minh.radio(key="sf_subject_tabs").set_value("algebra").run()
    assert not at_minh.exception
    minh_options = list(at_minh.radio(key="sf_problem_list_algebra").options)
    assert not any(priv_pid in str(opt) for opt in minh_options)
    rendered_minh = " ".join(m.value for m in at_minh.markdown) + " ".join(h.value for h in at_minh.html)
    assert secret_marker not in rendered_minh

    # Full Streamlit app.py UI check: SV An (Class A) DOES see Class A's private problem
    at_an = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    at_an.button(key="btn_fill_sv_an").click().run()
    at_an.button(key="socra_btn_login").click().run()
    assert not at_an.exception
    at_an.radio(key="sf_subject_tabs").set_value("algebra").run()
    assert not at_an.exception
    an_options = list(at_an.radio(key="sf_problem_list_algebra").options)
    assert any(priv_pid in str(opt) for opt in an_options)
    at_an.radio(key="sf_problem_list_algebra").set_value(priv_pid).run()
    assert not at_an.exception
    assert any(secret_marker in m.value for m in at_an.markdown)


def test_ac3_get_objective_question_enforces_class_isolation_and_anti_leak(tmp_path: Path) -> None:
    """AC3 supplement: single-question lookup get_objective_question enforces class isolation & anti-leak."""
    client = SocraApiClient(db_path=tmp_path / "single_obj_q.db", llm_provider="mock")
    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    sv_minh = client.login("sv_minh", DEFAULT_DEMO_PASSWORD)["user"]

    cls_a = client.create_class("CALC-SINGLE-A", "Giải tích A", "calculus", actor=gv)
    client.enroll_student(cls_a["class_id"], "SV2024_An", actor=gv)

    priv_q = client.exams.create_class_objective_question(
        actor=gv,
        class_id=cls_a["class_id"],
        subject="calculus",
        topic="limit",
        question_type="true_false",
        prompt_latex=r"Nhận định riêng Lớp A: $\lim_{x \to 0} \frac{\sin x}{x} = 1$.",
        options=[{"key": "True", "label": "Đúng"}, {"key": "False", "label": "Sai"}],
        correct_option="True",
        explanation="Giới hạn cơ bản.",
        subtopic="giới hạn lượng giác",
    )
    qid = priv_q["question_id"]

    # Unknown ID returns None
    assert client.exams.get_objective_question("OBJ_NONEXISTENT", actor=gv) is None

    # Teacher sees full question with answers when requested, stripped when include_answers=False
    gv_full = client.exams.get_objective_question(qid, actor=gv, include_answers=True)
    assert gv_full is not None and gv_full["correct_option"] == "True" and gv_full["explanation"] == "Giới hạn cơ bản."
    gv_safe = client.exams.get_objective_question(qid, actor=gv, include_answers=False)
    assert gv_safe is not None and "correct_option" not in gv_safe

    # Enrolled student An can fetch it, but secrets are ALWAYS stripped even if include_answers=True
    an_q = client.exams.get_objective_question(qid, actor=sv_an, include_answers=True)
    assert an_q is not None and an_q["question_id"] == qid
    assert "correct_option" not in an_q
    assert "explanation" not in an_q
    assert "subtopic" not in an_q

    # Unenrolled student Minh and unauthenticated actor MUST receive PermissionError
    with pytest.raises(PermissionError):
        client.exams.get_objective_question(qid, actor=sv_minh)
    with pytest.raises(PermissionError):
        client.exams.get_objective_question(qid, actor=None)

    # Shared question is readable by any student without leaking secrets
    shared_q = client.exams.get_objective_question("OBJ_CALC_01", actor=sv_minh, include_answers=True)
    assert shared_q is not None and shared_q["question_id"] == "OBJ_CALC_01"
    assert "correct_option" not in shared_q
    assert "explanation" not in shared_q
    assert "subtopic" not in shared_q
