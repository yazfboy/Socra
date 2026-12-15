"""Phase 7.3 Full-System Integration & E2E Test Suite (7.1 -> 7.2A -> 7.2B -> Teacher).

Covers:
1. AST architecture boundary check for ALL `src/ui/**/*.py` files (excluding `api_client.py`).
2. Full backend cross-module E2E: Teacher class/private bank/hybrid exam -> Student hybrid exam
   (with wrong MCQ, blank T/F, focal 2-3 tier oral defense) -> Learning Hub Mastery Gap Map
   (`0%` vs `Chưa đủ dữ liệu`), FSRS card sync & 4-rating review + exam-date goal persistence,
   Mistake Bank & Unified History isolation -> 2-turn server-graded Comprehensive Test &
   Before/After comparison -> Teacher final grade decision -> Student 2 strict isolation.
3. Full Streamlit `AppTest` E2E driven strictly through `src/ui/app.py`:
   - 3-space Student navigation (`practice` [default] / `exams` / `learning`)
   - Seamless handoff from completed hybrid exam (7.2A) into Learning Hub (7.2B)
   - Reload persistence via `?auth=<token>` and full `query_params` + workspace cleanup on logout
   - Teacher view of hybrid-exam oral session & 10-point final grade decision
   - Student 2 isolation across all 3 student spaces
"""

from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from src.core.auth import DEFAULT_DEMO_PASSWORD
from src.core.learning_loop import INSUFFICIENT_DATA_LABEL
from src.ui.api_client import SocraApiClient

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_DIR = REPO_ROOT / "src" / "ui"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _lookup_comp_answer_keys(client: SocraApiClient, test_id: str) -> dict[str, str]:
    with client.db.connect() as conn:
        row = conn.execute(
            "SELECT questions_json FROM comprehensive_tests WHERE test_id = ?",
            (test_id,),
        ).fetchone()
    assert row is not None
    questions = json.loads(row["questions_json"] or "[]")
    return {str(q["question_id"]): str(q["correct_option"]) for q in questions}


def _login_ui(at: AppTest, identifier: str, password: str = DEFAULT_DEMO_PASSWORD) -> None:
    at.text_input(key="socra_login_identifier").set_value(identifier).run()
    at.text_input(key="socra_login_password").set_value(password).run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"] is not None


def _logout_ui(at: AppTest) -> None:
    at.sidebar.button(key="socra_btn_logout").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"] is None


# ---------------------------------------------------------------------------
# 1. Full AST Architecture Check across ALL `src/ui/**/*.py`
# ---------------------------------------------------------------------------

def test_all_ui_modules_strictly_respect_api_client_boundary() -> None:
    """Every UI module except `api_client.py` must never import core/OCR/SymPy/SQLite/LLM directly."""
    forbidden_prefixes = (
        "src.core",
        "src.ocr",
        "src.sympy_judge",
        "sqlite3",
        "google.genai",
        "openai",
    )
    checked_files: list[str] = []
    for py_file in sorted(UI_DIR.rglob("*.py")):
        if py_file.name in ("api_client.py", "__init__.py"):
            continue
        checked_files.append(py_file.name)
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"Forbidden direct import {alias.name!r} in {py_file.relative_to(REPO_ROOT)}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"Forbidden direct import from {node.module!r} in {py_file.relative_to(REPO_ROOT)}"
                )

    expected = {
        "app.py",
        "styles.py",
        "student_flow.py",
        "teacher_dashboard.py",
        "exam_flow.py",
        "learning_hub.py",
    }
    assert expected.issubset(set(checked_files))


# ---------------------------------------------------------------------------
# 2. Full Backend Cross-Module E2E: 7.1 -> 7.2A -> 7.2B -> Teacher -> SV2 Isolation
# ---------------------------------------------------------------------------

def test_backend_e2e_cross_flow_71_72a_72b_and_teacher_final_grade(tmp_path: Path) -> None:
    db_path = tmp_path / "phase73_backend_e2e.db"
    client = SocraApiClient(db_path=db_path, llm_provider="mock", variant_seed=42)

    gv = client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    sv_an = client.login("sv_an", DEFAULT_DEMO_PASSWORD)["user"]
    sv_minh = client.login("sv_minh", DEFAULT_DEMO_PASSWORD)["user"]

    # 1. Phase 7.1: Teacher creates class & enrolls SV2024_An (NOT SV2024_Minh)
    cls = client.create_class(
        class_code="CALC-73-E2E",
        class_name="Giải tích 1 - Tích hợp 7.3",
        subject="calculus",
        description="Lớp kiểm thử liên hoàn",
        actor=gv,
    )
    client.enroll_student(cls["class_id"], "SV2024_An", actor=gv)

    # 2. Phase 7.2A: Teacher creates class-private MCQ (limit), T/F (derivative) & hybrid exam
    priv_mcq = client.exams.create_class_objective_question(
        actor=gv,
        class_id=cls["class_id"],
        subject="calculus",
        topic="limit",
        question_type="mcq",
        prompt_latex=r"Tính $\lim_{x \to 0} \frac{e^{2x}-1}{x}$.",
        options=[
            {"key": "A", "label": "$1$"},
            {"key": "B", "label": "$2$"},
            {"key": "C", "label": "$0$"},
            {"key": "D", "label": "$e$"},
        ],
        correct_option="B",
        explanation=r"Dùng L'Hôpital: $\lim_{x \to 0} \frac{2e^{2x}}{1} = 2$.",
    )
    priv_tf = client.exams.create_class_objective_question(
        actor=gv,
        class_id=cls["class_id"],
        subject="calculus",
        topic="derivative",
        question_type="true_false",
        prompt_latex=r"Hàm $f(x)=|x|$ khả vi tại $x=0$.",
        options=[{"key": "True", "label": "Đúng"}, {"key": "False", "label": "Sai"}],
        correct_option="False",
        explanation=r"Đạo hàm trái bằng $-1$, đạo hàm phải bằng $1$ nên không khả vi tại $0$.",
    )
    priv_exam = client.exams.create_exam(
        actor=gv,
        title="Kiểm tra giữa kỳ Giải tích 1 (Lớp 7.3)",
        subject="calculus",
        scope="class",
        class_id=cls["class_id"],
        items=[
            {"item_type": "mcq", "question_ref_id": priv_mcq["question_id"], "points": 2.0},
            {"item_type": "true_false", "question_ref_id": priv_tf["question_id"], "points": 2.0},
            {"item_type": "essay", "question_ref_id": "CALC_01", "points": 6.0, "is_mandatory_oral": True},
        ],
        config={"max_oral_items": 1},
    )

    # Isolation: SV2024_Minh cannot see or take Class A's private exam
    assert priv_exam["exam_id"] not in {e["exam_id"] for e in client.exams.list_exams_for_user(actor=sv_minh)}
    with pytest.raises(PermissionError):
        client.exams.get_exam_for_taking(priv_exam["exam_id"], actor=sv_minh)

    # 3. SV2024_An takes the hybrid exam:
    #    - MCQ (limit): WRONG ('A' != 'B') -> valid 0%
    #    - T/F (derivative): BLANK ('') -> is_valid_evidence=0 -> Chưa đủ dữ liệu
    #    - Essay CALC_01 (limit): mandatory oral -> 2-3 tier oral defense via SocraEngine
    attempt = client.exams.start_exam_attempt(priv_exam["exam_id"], actor=sv_an)
    written = client.exams.submit_exam_written(
        attempt_id=attempt["attempt_id"],
        actor=sv_an,
        objective_answers={
            priv_mcq["question_id"]: "A",  # WRONG
            priv_tf["question_id"]: "",    # BLANK -> must NOT become 0%
        },
        essay_answers={
            "CALC_01": {
                "answer_latex": "1",
                "reasoning": "Dạng 0/0, áp dụng L'Hôpital cho e^x - 1 trên x.",
            }
        },
    )
    assert written["objective_score"] == 0.0
    assert [t["problem_id"] for t in written["oral_targets"]] == ["CALC_01"]

    oral_start = client.exams.start_oral_for_attempt_item(
        attempt_id=attempt["attempt_id"],
        problem_id="CALC_01",
        actor=sv_an,
    )
    r1 = client.submit_answer(
        session_id=oral_start.session_id,
        reasoning_text="Giới hạn dạng vô định 0/0, tử và mẫu khả vi quanh 0, đạo hàm mẫu khác 0.",
    )
    assert r1.next_variant is not None
    r2 = client.submit_answer(
        session_id=oral_start.session_id,
        answer_latex=r1.next_variant.expected_answer_latex,
        reasoning_text="Áp dụng quy tắc L'Hôpital chuẩn xác.",
    )
    if not r2.ready_to_finish and r2.next_variant is not None:
        client.submit_answer(
            session_id=oral_start.session_id,
            answer_latex=r2.next_variant.expected_answer_latex,
            reasoning_text="Kiểm tra lại điều kiện tồn tại giới hạn.",
        )

    oral_done = client.exams.complete_oral_for_attempt_item(
        attempt_id=attempt["attempt_id"],
        session_id=oral_start.session_id,
        actor=sv_an,
    )
    assert oral_done["all_orals_completed"] is True
    assert oral_done["attempt"]["status"] == "completed"
    client.sync_learning_loop(user_id="SV2024_An", subject="calculus", actor=sv_an)

    # 4. Phase 7.2B immediately reflects 7.2A data for SV2024_An
    gap = client.learning.get_mastery_gap_map("SV2024_An", subject="calculus", actor=sv_an)
    by_topic = {t["topic"]: t for t in gap["topics"]}
    assert by_topic["limit"]["valid_attempts"] == 2  # wrong MCQ + completed oral essay
    assert by_topic["limit"]["mastery_pct"] is not None
    assert by_topic["derivative"]["valid_attempts"] == 0
    assert by_topic["derivative"]["status"] == "insufficient_data"
    assert by_topic["derivative"]["display_label"] == INSUFFICIENT_DATA_LABEL
    assert by_topic["derivative"]["invalid_or_skipped_count"] == 1  # blank T/F excluded from denominator
    assert by_topic["integral"]["status"] == "insufficient_data"
    assert by_topic["integral"]["display_label"] == INSUFFICIENT_DATA_LABEL

    # FSRS creates card ONLY for `limit` (NEVER for insufficient_data `derivative` / `integral`)
    sched = client.learning.get_fsrs_schedule("SV2024_An", subject="calculus", actor=sv_an)
    assert [c["topic"] for c in sched["cards"]] == ["limit"]

    # Set target exam date + review card across ratings and verify reload persistence
    target_date = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat()
    client.learning.set_study_goal("SV2024_An", "calculus", target_date, daily_limit=8, actor=sv_an)
    cid = sched["cards"][0]["card_id"]
    rev = client.learning.review_fsrs_card(cid, rating=3, actor=sv_an)
    assert rev["reps"] == 1 and rev["last_rating"] == 3

    # Reload via fresh client instance -> persisted cleanly
    reloaded_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    reloaded_sched = reloaded_client.learning.get_fsrs_schedule("SV2024_An", subject="calculus", actor=sv_an)
    assert reloaded_sched["goal"]["target_exam_date"] == target_date
    assert reloaded_sched["cards"][0]["reps"] == 1
    assert reloaded_sched["cards"][0]["last_rating"] == 3

    # Mistake Bank & Unified History show SV2024_An's wrong MCQ & hybrid exam, isolated from SV2024_Minh
    mistakes_an = reloaded_client.learning.get_mistake_bank("SV2024_An", subject="calculus", actor=sv_an)
    assert any(m["question_id"] == priv_mcq["question_id"] for m in mistakes_an)
    history_an = reloaded_client.learning.get_unified_history("SV2024_An", subject="calculus", actor=sv_an)
    assert any(h["entry_type"] == "exam" and h["entry_id"] == attempt["attempt_id"] for h in history_an)
    assert any(h["entry_type"] == "oral" and h["entry_id"] == oral_start.session_id for h in history_an)

    assert reloaded_client.learning.get_mistake_bank("SV2024_Minh", subject="calculus", actor=sv_minh) == []
    with pytest.raises(PermissionError):
        reloaded_client.learning.get_mistake_bank("SV2024_An", subject="calculus", actor=sv_minh)

    # Comprehensive Test (2 valid turns -> unlocks Before/After)
    t1 = reloaded_client.learning.start_comprehensive_test("SV2024_An", "calculus", num_questions=3, actor=sv_an)
    k1 = _lookup_comp_answer_keys(reloaded_client, t1["test_id"])
    wrong_map = {qid: ("Z" if ans != "Z" else "Y") for qid, ans in k1.items()}
    reloaded_client.learning.submit_comprehensive_test(
        t1["test_id"],
        wrong_map,
        actor=sv_an,
        now=datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc),
    )
    assert reloaded_client.learning.get_before_after_comparison("SV2024_An", "calculus", actor=sv_an)["available"] is False

    t2 = reloaded_client.learning.start_comprehensive_test("SV2024_An", "calculus", num_questions=3, actor=sv_an)
    k2 = _lookup_comp_answer_keys(reloaded_client, t2["test_id"])
    reloaded_client.learning.submit_comprehensive_test(
        t2["test_id"],
        k2,
        actor=sv_an,
        now=datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc),
    )
    ba = reloaded_client.learning.get_before_after_comparison("SV2024_An", "calculus", actor=sv_an)
    assert ba["available"] is True
    assert ba["before"]["score_pct"] == 0.0
    assert ba["after"]["score_pct"] == 100.0
    assert ba["delta_pct"] == 100.0

    # 5. Teacher sees hybrid-exam oral session & records final 10-point grade
    teacher_sessions = reloaded_client.list_class_sessions(subject="calculus", actor=gv)
    assert any(s["session_id"] == oral_start.session_id for s in teacher_sessions)
    reloaded_client.set_teacher_decision(
        session_id=oral_start.session_id,
        teacher_level="Hieu",
        teacher_score_10=9.0,
        teacher_note="Vấn đáp bài thi hỗn hợp vững bản chất.",
        actor=gv,
    )
    updated_ev = reloaded_client.get_session_evidence(oral_start.session_id, actor=gv)
    assert updated_ev is not None
    assert updated_ev["evaluation"]["teacher_score_10"] == 9.0
    assert updated_ev["evaluation"]["teacher_level"] == "Hieu"


# ---------------------------------------------------------------------------
# 3. Full Streamlit AppTest E2E through `src/ui/app.py`
# ---------------------------------------------------------------------------

def test_streamlit_app_e2e_navigation_71_72a_72b_teacher_and_sv2_isolation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Drive the real integrated `src/ui/app.py` across 7.1 -> 7.2A -> 7.2B -> Teacher -> SV2."""
    db_path = tmp_path / "phase73_app_e2e.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    # Prepare class-private exam via Teacher UI + API
    setup_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    gv = setup_client.login("gv_demo", DEFAULT_DEMO_PASSWORD)["user"]
    cls = setup_client.create_class("ALG-73-UI", "Đại số tuyến tính 7.3", "algebra", actor=gv)
    setup_client.enroll_student(cls["class_id"], "SV2024_An", actor=gv)

    priv_mcq = setup_client.exams.create_class_objective_question(
        actor=gv,
        class_id=cls["class_id"],
        subject="algebra",
        topic="determinant",
        question_type="mcq",
        prompt_latex=r"Tính $\det\begin{pmatrix} 2 & 1 \\ 0 & 3 \end{pmatrix}$.",
        options=[
            {"key": "A", "label": "$5$"},
            {"key": "B", "label": "$6$"},
            {"key": "C", "label": "$1$"},
            {"key": "D", "label": "$0$"},
        ],
        correct_option="B",
        explanation=r"Ma trận tam giác trên có định thức bằng tích đường chéo chính $2 \cdot 3 = 6$.",
    )
    priv_tf = setup_client.exams.create_class_objective_question(
        actor=gv,
        class_id=cls["class_id"],
        subject="algebra",
        topic="matrix",
        question_type="true_false",
        prompt_latex=r"Phép nhân ma trận luôn có tính giao hoán.",
        options=[{"key": "True", "label": "Đúng"}, {"key": "False", "label": "Sai"}],
        correct_option="False",
        explanation=r"Nhìn chung $AB \neq BA$.",
    )
    priv_exam = setup_client.exams.create_exam(
        actor=gv,
        title="Đề hỗn hợp riêng lớp ALG-73-UI",
        subject="algebra",
        scope="class",
        class_id=cls["class_id"],
        items=[
            {"item_type": "mcq", "question_ref_id": priv_mcq["question_id"], "points": 2.0},
            {"item_type": "true_false", "question_ref_id": priv_tf["question_id"], "points": 2.0},
            {"item_type": "essay", "question_ref_id": "ALG_04", "points": 6.0, "is_mandatory_oral": True},
        ],
        config={"max_oral_items": 1},
    )
    eid = priv_exam["exam_id"]

    # 1. Student An logs in through `app.py`
    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception
    _login_ui(at, "sv_an")
    saved_token = at.session_state["socra_auth_token"]

    # Verify default student nav is "practice" & teacher dashboard is never exposed
    assert at.radio(key="socra_student_nav").value == "practice"
    assert list(at.radio(key="socra_student_nav").options) == [
        "Vấn đáp từng bài",
        "Bài kiểm tra đa định dạng",
        "Ôn tập & Lỗ hổng",
    ]
    assert any(r.key == "sf_subject_tabs" for r in at.radio)
    assert not any(r.key == "td_active_view" for r in at.radio)

    # 2. Switch to "exams" (Phase 7.2A) -> take class-private hybrid exam
    at.radio(key="socra_student_nav").set_value("exams").run()
    assert not at.exception
    assert any(b.key == f"ef_btn_start_{eid}" for b in at.button)

    at.button(key=f"ef_btn_start_{eid}").click().run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "taking"
    att_id = at.session_state["ef_attempt_id"]

    # Answer MCQ WRONG ('A' != 'B' -> determinant = 0%), leave T/F BLANK (matrix = Chưa đủ dữ liệu), fill essay ALG_04
    at.radio(key=f"ef_ans_mcq_{att_id}_{priv_mcq['question_id']}").set_value("A").run()
    at.text_input(key=f"ef_essay_latex_{att_id}_ALG_04").set_value(r"m \neq 2").run()
    at.text_area(key=f"ef_essay_reason_{att_id}_ALG_04").set_value(
        "det(A) = m - 2 khác 0 nên m khác 2."
    ).run()
    at.button(key="ef_btn_submit_written").click().run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "written_review"

    # Launch focal oral for ALG_04 & complete 2-3 tiers
    at.button(key="ef_btn_start_oral_ALG_04").click().run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "oral"
    oral_sid = at.session_state["ef_oral_session_id"]

    at.text_area(key=f"ef_oral_reason_{oral_sid}_1").set_value(
        "Ma trận vuông khả nghịch khi định thức khác 0 nên hệ có nghiệm duy nhất A^-1 B."
    ).run()
    at.button(key="ef_btn_submit_oral_t1").click().run()
    assert not at.exception

    v2 = at.session_state["ef_oral_active_variant"]
    assert v2 is not None
    at.text_input(key=f"ef_oral_latex_{oral_sid}_2").set_value(v2["expected_answer_latex"]).run()
    at.text_area(key=f"ef_oral_reason_{oral_sid}_2").set_value(
        "Áp dụng định lý Kronecker-Capelli và tính định thức chuẩn."
    ).run()
    at.button(key="ef_btn_submit_oral_t2").click().run()
    assert not at.exception

    if not at.session_state["ef_oral_ready_to_finish"]:
        v3 = at.session_state["ef_oral_active_variant"]
        at.text_input(key=f"ef_oral_latex_{oral_sid}_3").set_value(v3["expected_answer_latex"]).run()
        at.text_area(key=f"ef_oral_reason_{oral_sid}_3").set_value(
            "Xét hạng ma trận hệ số và ma trận mở rộng."
        ).run()
        at.button(key="ef_btn_submit_oral_t3").click().run()
        assert not at.exception

    at.button(key=f"ef_btn_complete_oral_{oral_sid}").click().run()
    assert not at.exception
    assert at.session_state["ef_stage"] == "completed"

    # 3. Seamless CTA jump from completed exam -> Learning Hub (7.2B) on Algebra
    at.button(key="ef_btn_open_learning_hub").click().run()
    assert not at.exception
    assert at.radio(key="socra_student_nav").value == "learning"
    assert at.radio(key="lh_subject_tabs").value == "algebra"

    rendered_lh = "\n".join(h.value for h in at.html)
    assert "0%" in rendered_lh  # determinant MCQ was wrong (0%)
    assert INSUFFICIENT_DATA_LABEL in rendered_lh  # matrix (blank) & untouched topics

    # Save goal & click FSRS rating 'Tốt' (rating=3) on the `determinant` card
    at.button(key="lh_btn_save_goal_algebra").click().run()
    assert not at.exception

    check_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    sched = check_client.learning.get_fsrs_schedule("SV2024_An", subject="algebra")
    det_card = next(c for c in sched["cards"] if c["topic"] == "determinant")
    assert all(c["topic"] != "matrix" for c in sched["cards"])  # blank T/F never gets FSRS card
    at.button(key=f"lh_fsrs_r3_{det_card['card_id']}").click().run()
    assert not at.exception

    # Complete 2 valid Comprehensive Test turns via UI -> unlock Before/After comparison
    for turn_idx in (1, 2):
        at.button(key="lh_btn_start_comp_algebra").click().run()
        assert not at.exception
        active_test = at.session_state["lh_active_tests"]["algebra"]
        tid = active_test["test_id"]
        keys = _lookup_comp_answer_keys(check_client, tid)
        for q in active_test["questions"]:
            qid = q["question_id"]
            if turn_idx == 1:
                # Pick first wrong option
                pick = next((o["key"] for o in q["options"] if o["key"] != keys[qid]), q["options"][0]["key"])
            else:
                pick = keys[qid]
            at.radio(key=f"lh_comp_ans_{tid}_{qid}").set_value(pick).run()
        at.button(key="lh_btn_submit_comp_algebra").click().run()
        assert not at.exception

    rendered_after_ba = "\n".join(h.value for h in at.html)
    assert "Chênh lệch tiến bộ" in rendered_after_ba
    assert "+100.0%" in rendered_after_ba

    # 4. Simulate reload with ?auth=token & spoofed ?role=teacher -> stays Student & keeps FSRS state
    at_reload = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25)
    at_reload.query_params["auth"] = saved_token
    at_reload.query_params["role"] = "teacher"
    at_reload.run()
    assert not at_reload.exception
    assert at_reload.session_state["socra_current_user"]["user_id"] == "SV2024_An"
    assert not any(r.key == "td_active_view" for r in at_reload.radio)

    # Logout clears ALL query_params (both auth & spoofed role) and workspace keys
    _logout_ui(at_reload)
    assert dict(at_reload.query_params) == {}
    assert not any(k.startswith(("sf_", "ef_", "lh_", "td_")) for k in at_reload.session_state)

    # 5. Teacher logs in -> sees hybrid-exam oral session & saves 10-point final grade
    _login_ui(at_reload, "gv_demo")
    assert not any(r.key == "socra_student_nav" for r in at_reload.radio)
    assert len(at_reload.dataframe) == 1
    assert at_reload.dataframe[0].value.iloc[0]["Mã đề"] == "ALG_04"

    at_reload.radio(key=f"td_decision_level_{oral_sid}").set_value("Hieu").run()
    at_reload.number_input(key=f"td_decision_score_{oral_sid}").set_value(8.5).run()
    at_reload.button(key=f"td_btn_save_decision_{oral_sid}").click().run()
    assert not at_reload.exception
    assert at_reload.dataframe[0].value.iloc[0]["Điểm"] == "8.5/10 ✓"

    # 6. Student Minh logs in -> strict isolation across exams & learning hub
    _logout_ui(at_reload)
    _login_ui(at_reload, "sv_minh")
    at_reload.radio(key="socra_student_nav").set_value("exams").run()
    assert not at_reload.exception
    assert not any(b.key == f"ef_btn_start_{eid}" for b in at_reload.button)

    at_reload.radio(key="socra_student_nav").set_value("learning").run()
    assert not at_reload.exception
    at_reload.radio(key="lh_subject_tabs").set_value("algebra").run()
    assert not at_reload.exception
    minh_html = "\n".join(h.value for h in at_reload.html)
    assert "Đề hỗn hợp riêng lớp ALG-73-UI" not in minh_html
    assert "Chênh lệch tiến bộ" not in minh_html
