"""Automated architecture, E2E client, and Streamlit AppTest suite for Goi 5 UI."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.schemas import OcrResult, OcrStep
from src.ui.api_client import SocraApiClient
from src.ui.pages.student_flow import _collect_weaknesses
from src.ui.styles import SYMPY_STATUS_META, format_math_markdown, plain_markdown, student_feedback

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_DIR = REPO_ROOT / "src" / "ui"


# ---------------------------------------------------------------------------
# 1. Architecture boundary checks (AC5: strict separation via api_client.py)
# ---------------------------------------------------------------------------

def test_ui_pages_only_call_backend_via_api_client():
    """Ensure app.py and pages/*.py never import src.core, src.ocr, src.sympy_judge, or sqlite3 directly."""
    ui_view_files = [
        UI_DIR / "app.py",
        UI_DIR / "styles.py",
        UI_DIR / "pages" / "student_flow.py",
        UI_DIR / "pages" / "teacher_dashboard.py",
    ]
    forbidden_prefixes = (
        "src.core",
        "src.ocr",
        "src.sympy_judge",
        "sqlite3",
        "google.genai",
        "openai",
    )

    for py_file in ui_view_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"Forbidden direct import {alias.name!r} in {py_file.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"Forbidden direct import from {node.module!r} in {py_file.name}"
                )


# ---------------------------------------------------------------------------
# 2. SocraApiClient E2E Demo Chung Ket tests (CALC_01 & ALG_04) + OCR Confirm
# ---------------------------------------------------------------------------

def test_api_client_lists_all_16_real_problems(tmp_path: Path):
    client = SocraApiClient(db_path=tmp_path / "test.db", llm_provider="mock")
    all_probs = client.list_problems()
    calc_probs = client.list_problems("calculus")
    alg_probs = client.list_problems("algebra")

    assert len(all_probs) == 16
    assert len(calc_probs) == 8
    assert len(alg_probs) == 8
    assert {p["problem_id"] for p in calc_probs} == {f"CALC_0{i}" for i in range(1, 9)}
    assert {p["problem_id"] for p in alg_probs} == {f"ALG_0{i}" for i in range(1, 9)}


def test_e2e_demo_calc01_two_tier_hieu_and_teacher_evidence(tmp_path: Path):
    """Demo Chung ket Phu luc B (CALC_01): 2-tier flow -> Hieu -> visible on Teacher Dashboard."""
    client = SocraApiClient(db_path=tmp_path / "calc01.db", llm_provider="mock", variant_seed=42)

    s = client.start_session(
        user_id="sv_calc_01",
        problem_id="CALC_01",
        subject="calculus",
        submitted_answer_latex="1",
        submitted_reasoning="Dạng vô định 0/0, dùng L'Hôpital được e^0 = 1.",
    )
    assert s.current_tier == 1
    assert s.initial_sympy_result is not None
    assert s.initial_sympy_result.status == "correct"

    r1 = client.submit_answer(
        session_id=s.session_id,
        reasoning_text=(
            "Giới hạn có dạng vô định 0/0, tử và mẫu khả vi gần 0, "
            "đạo hàm mẫu khác 0 và giới hạn tỉ số đạo hàm tồn tại."
        ),
    )
    assert r1.completed_tier == 1
    assert r1.next_tier == 2
    assert r1.rubric_eval.score == 2
    assert r1.next_variant is not None

    r2 = client.submit_answer(
        session_id=s.session_id,
        answer_latex=r1.next_variant.expected_answer_latex,
        reasoning_text="Áp dụng đúng điều kiện dạng vô định và quy tắc L'Hôpital.",
    )
    assert r2.completed_tier == 2
    assert r2.sympy_result.status == "correct"
    assert r2.tier3_triggered is False
    assert r2.ready_to_finish is True

    fin = client.finish_session(s.session_id)
    assert fin.score_breakdown.level == "Hieu"
    assert fin.score_breakdown.final_score >= 0.75
    assert fin.within_sla_10min is True

    rows = client.list_class_sessions(subject="calculus", level="Hieu")
    assert len(rows) == 1
    assert rows[0]["session_id"] == s.session_id
    assert rows[0]["problem_id"] == "CALC_01"

    evidence = client.get_session_evidence(s.session_id)
    assert evidence is not None
    assert evidence["evaluation"]["understanding_level"] == "Hieu"
    assert len([t for t in evidence["turns"] if t["role"] == "student"]) == 2


def test_e2e_demo_alg04_edge28_triggers_tier3_and_shows_flags(tmp_path: Path):
    """Demo Chung ket Phu luc A (ALG_04 EDGE_28): wrong reasoning triggers Tier 3 & Teacher alert."""
    client = SocraApiClient(db_path=tmp_path / "alg04.db", llm_provider="mock", variant_seed=7)

    s = client.start_session(
        user_id="sv_alg_04",
        problem_id="ALG_04",
        subject="algebra",
        submitted_answer_latex=r"m \neq 2",
        submitted_reasoning="det(A) = m - 2 khác 0 nên m khác 2.",
    )
    assert s.initial_sympy_result is not None
    assert s.initial_sympy_result.status == "correct"

    r1 = client.submit_answer(
        session_id=s.session_id,
        reasoning_text="Ma trận vuông A khả nghịch khi det(A) khác 0 nên theo định lý Cramer hệ có nghiệm duy nhất A^-1 B.",
        tier2_template_id="ALG_04_V1",
    )
    assert r1.next_variant is not None
    assert r1.next_variant.template_id == "ALG_04_V1"

    # EDGE_28: right answer (2, 8) but wrong reasoning det(A + 2I) = det(A) + det(2I)
    r2 = client.submit_answer(
        session_id=s.session_id,
        answer_latex="(2, 8)",
        reasoning_text="rank(A) = 2; det(A + 2I) = det(A) + det(2I) = 0 + 8 = 8.",
        tier3_template_id="ALG_04_V3",
    )
    assert r2.sympy_result.status == "correct"
    assert r2.rubric_eval.reasoning_valid is False
    assert r2.tier3_triggered is True
    assert r2.ready_to_finish is False
    assert r2.next_tier == 3

    r3 = client.submit_answer(
        session_id=s.session_id,
        answer_latex="(2, 2)",
        reasoning_text="Hạng ma trận mở rộng bằng 2.",
    )
    assert r3.completed_tier == 3
    assert r3.ready_to_finish is True

    fin = client.finish_session(s.session_id)
    assert fin.score_breakdown.tier3_triggered is True
    assert fin.score_breakdown.level in ("ChuaChac", "ChuaHieu")
    assert "RIGHT_ANSWER_WRONG_REASONING" in fin.score_breakdown.contradiction_flags

    flagged = client.list_class_sessions(subject="algebra", only_flagged=True)
    assert len(flagged) == 1
    assert flagged[0]["session_id"] == s.session_id
    assert flagged[0]["has_alert"] is True


def test_api_client_ocr_precomputed_confirm_persists_without_second_ocr_call(tmp_path: Path):
    """Confirming edited OCR output persists OCR audit in SQLite cleanly."""
    client = SocraApiClient(
        db_path=tmp_path / "ocr.db",
        uploads_dir=tmp_path / "uploads",
        llm_provider="mock",
    )
    saved_img = client.save_uploaded_image(b"\xff\xd8\xff\xe0fakejpg", "calc_test.jpg")
    precomputed = OcrResult(
        steps=[
            OcrStep(
                step_no=1,
                text="Dạng 0/0, dùng L'Hôpital",
                latex=r"\lim_{x\to 0}\frac{e^x}{1}",
                confidence=0.82,
            )
        ],
        final_answer_latex="1",
        needs_manual_confirm=True,
        sympy_unparseable=False,
        error_flags=["LOW_CONFIDENCE"],
        subject="calculus",
        meta={"blur_score": 140.0, "avg_confidence": 0.82},
    )

    s = client.start_session(
        user_id="sv_ocr_01",
        problem_id="CALC_01",
        subject="calculus",
        image_path=saved_img,
        precomputed_ocr=precomputed,
        submitted_answer_latex="1",
        submitted_reasoning="Bước 1: Dạng 0/0, dùng L'Hôpital",
    )
    assert s.submission_mode == "hybrid"
    assert s.ocr_result is not None
    assert s.ocr_result.error_flags == ["LOW_CONFIDENCE"]
    assert "LOW_CONFIDENCE" in s.sanitization_warnings


# ---------------------------------------------------------------------------
# 3. Streamlit AppTest Widget-Level E2E Tests (AC1, AC2, AC3, AC4)
# ---------------------------------------------------------------------------

def _login_ui(at: AppTest, identifier: str, password: str = "Socra@2026") -> None:
    """Authenticate through the real LMS login form."""
    at.text_input(key="socra_login_identifier").set_value(identifier).run()
    at.text_input(key="socra_login_password").set_value(password).run()
    at.button(key="socra_btn_login").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"] is not None


def _logout_ui(at: AppTest) -> None:
    """Sign out via the real header logout button."""
    at.sidebar.button(key="socra_btn_logout").click().run()
    assert not at.exception
    assert at.session_state["socra_current_user"] is None


def test_streamlit_e2e_student_calc01_and_teacher_dashboard(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Drive actual Streamlit UI widgets end-to-end: CALC_01 -> Finish -> Teacher Dashboard."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "ui_e2e.db"))

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception
    _login_ui(at, "sv_an")

    # Step 1: Enter LaTeX answer for CALC_01 and start Tier 1
    at.text_input(key="sf_direct_latex_input").set_value("1").run()
    at.button(key="btn_start_text_session").click().run()
    assert not at.exception
    assert at.session_state["sf_stage"] == "exam"
    assert at.session_state["sf_current_tier"] == 1

    # Step 2: Submit strong Tier 1 explanation
    sid = at.session_state["sf_session_id"]
    at.text_area(key=f"sf_t1_input_{sid}").set_value(
        "Giới hạn có dạng vô định 0/0, tử và mẫu khả vi quanh 0, đạo hàm mẫu khác 0 và giới hạn tỉ số đạo hàm tồn tại."
    ).run()
    at.button(key="btn_submit_tier1").click().run()
    assert not at.exception
    assert at.session_state["sf_current_tier"] == 2
    variant = at.session_state["sf_active_variant"]
    assert variant is not None

    # Step 3: Submit correct Tier 2 variant answer -> ready_to_finish=True & locked
    at.text_input(key=f"sf_t2_latex_{sid}").set_value(variant["expected_answer_latex"]).run()
    at.text_area(key=f"sf_t2_reason_{sid}").set_value(
        "Áp dụng đúng điều kiện vô định và biến đổi giới hạn chuẩn."
    ).run()
    at.button(key="btn_submit_tier2").click().run()
    assert not at.exception
    assert at.session_state["sf_ready_to_finish"] is True
    assert at.session_state["sf_tier3_triggered"] is False
    # Verify submit button for Tier 2 is now locked (absent) and finish button is shown
    assert not any(b.key == "btn_submit_tier2" for b in at.button)
    assert any(b.key == "btn_finish_session" for b in at.button)

    # Step 4: Finish session -> student result screen shows level & score
    at.button(key="btn_finish_session").click().run()
    assert not at.exception
    assert at.session_state["sf_stage"] == "finished"
    assert at.session_state["sf_finish_response"]["score_breakdown"]["level"] == "Hieu"

    # Step 5: Log out student and log in as Teacher -> real SQLite session appears with evidence
    _logout_ui(at)
    _login_ui(at, "gv_demo")
    assert not at.exception
    assert len(at.dataframe) == 1
    assert len(at.dataframe[0].value) == 1
    assert at.dataframe[0].value.iloc[0]["Mã đề"] == "CALC_01"
    assert at.dataframe[0].value.iloc[0]["Mức độ"] == "Hiểu"


def test_streamlit_ui_ocr_confirm_and_sla_timeout_lock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Verify OCR confirmation alerts (blurry/missing key) & 600s SLA timeout lock work safely."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "ui_edge.db"))

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception
    _login_ui(at, "sv_an")

    # Simulate landing on OCR confirm stage with blurry + unparseable flags
    at.session_state["sf_problem_id"] = "CALC_01"
    at.session_state["sf_subject"] = "calculus"
    at.session_state["sf_ocr_result"] = {
        "steps": [],
        "final_answer_latex": r"\frac{1}{0",
        "needs_manual_confirm": True,
        "sympy_unparseable": True,
        "error_flags": ["BLURRY_IMAGE", "SYMPY_UNPARSEABLE"],
        "subject": "calculus",
        "meta": {"blur_score": 22.5, "avg_confidence": 0.4},
    }
    at.session_state["sf_ocr_edit_latex"] = "1"
    at.session_state["sf_ocr_edit_steps"] = "Bước 1: Dùng L'Hôpital"
    at.session_state["sf_stage"] = "ocr_confirm"
    at.run()
    assert not at.exception
    assert len(at.warning) >= 1  # Shows clear OCR warning banner

    # Confirm edited LaTeX -> enters Tier 1 cleanly
    at.button(key="btn_confirm_ocr_start").click().run()
    assert not at.exception
    assert at.session_state["sf_stage"] == "exam"

    # Simulate SLA expired (> 600s elapsed) -> Tier 1 submit locked, finish allowed
    expired_iso = (datetime.now(timezone.utc) - timedelta(seconds=610)).isoformat()
    at.session_state["sf_started_at"] = expired_iso
    at.run()
    assert not at.exception
    assert not any(b.key == "btn_submit_tier1" for b in at.button)
    assert any(b.key == "btn_finish_session" for b in at.button)


@pytest.mark.parametrize("machine_read", ["", "2"])
def test_ocr_confirm_without_an_answer_does_not_start_the_clock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, machine_read: str
):
    """Nothing read (no API key) or a wrong reading deleted: an empty box is never a submission."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "ui_ocr_empty.db"))

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    _login_ui(at, "sv_an")
    at.session_state["sf_problem_id"] = "CALC_01"
    at.session_state["sf_subject"] = "calculus"
    at.session_state["sf_ocr_result"] = {
        "steps": [],
        "final_answer_latex": machine_read,
        "needs_manual_confirm": True,
        "sympy_unparseable": not machine_read,
        "error_flags": ["LOW_CONFIDENCE"] if machine_read else ["MISSING_API_KEY", "SYMPY_UNPARSEABLE"],
        "subject": "calculus",
        "meta": {},
    }
    at.session_state["sf_ocr_edit_latex"] = machine_read
    at.session_state["sf_stage"] = "ocr_confirm"
    at.run()
    assert not at.exception
    assert "sai cú pháp" not in at.warning[0].value  # an empty box has no syntax to correct

    at.text_input(key="sf_ocr_confirm_latex_box").set_value("").run()
    at.button(key="btn_confirm_ocr_start").click().run()
    assert at.session_state["sf_stage"] == "ocr_confirm"
    assert any("Nhập đáp án cuối" in w.value for w in at.warning)

    at.text_input(key="sf_ocr_confirm_latex_box").set_value("1").run()
    at.button(key="btn_confirm_ocr_start").click().run()
    assert not at.exception
    assert at.session_state["sf_stage"] == "exam"
    assert at.session_state["sf_submitted_latex"] == "1"
    assert at.session_state["sf_start_warnings"] == []  # photo advice is no use once the exam runs


def test_a_refused_click_is_explained_above_the_button(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Below the button the message falls off a 768px-high screen and the click looks dead."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "ui_refused.db"))

    def assert_message_above(key: str, text: str) -> None:
        at.button(key=key).click().run()
        nodes = list(at.main)
        message = next(i for i, n in enumerate(nodes) if n.type == "warning" and text in n.value)
        button = next(i for i, n in enumerate(nodes) if getattr(n, "key", None) == key)
        assert message < button, key

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    _login_ui(at, "sv_an")
    assert_message_above("btn_start_text_session", "Nhập đáp án cuối")
    assert_message_above("btn_run_ocr", "Chọn một ảnh")

    at.text_input(key="sf_direct_latex_input").set_value("1").run()
    at.button(key="btn_start_text_session").click().run()
    assert_message_above("btn_submit_tier1", "Viết câu trả lời")

    at.text_area(key=f"sf_t1_input_{at.session_state['sf_session_id']}").set_value("Dạng vô định 0/0.").run()
    at.button(key="btn_submit_tier1").click().run()
    assert_message_above("btn_submit_tier2", "Nhập đáp án cuối")


# ---------------------------------------------------------------------------
# 4. Presentation helpers (G5.2 redesign)
# ---------------------------------------------------------------------------

def test_every_icon_named_in_python_is_drawn_in_theme_css():
    """A name without a CSS mask would show up as a solid square."""
    used = {icon for _, _, icon in SYMPY_STATUS_META.values()} | {"clock"}  # clock: a variable in _render_locked
    icon_argument = {"icon_html": 0, "chip": 2}
    for py_file in UI_DIR.rglob("*.py"):
        for node in ast.walk(ast.parse(py_file.read_text(encoding="utf-8"))):
            position = icon_argument.get(getattr(getattr(node, "func", None), "id", ""))
            if position is not None and len(node.args) > position:
                argument = node.args[position]
                if isinstance(argument, ast.Constant):
                    used.add(argument.value)

    css = (UI_DIR / "theme.css").read_text(encoding="utf-8")
    assert "lock" in used
    assert [name for name in sorted(used) if f".sc-ico-{name} {{" not in css] == []


def test_math_text_keeps_punctuation_with_formula_and_student_text_literal():
    assert format_math_markdown("Tính $x^2$.") == r"Tính $x^2\mathclose{\text{.}}$"
    assert format_math_markdown("Cho $a$ và $b$ khác 0.") == "Cho $a$ và $b$ khác 0."
    assert plain_markdown("x_1 * x_2 ![a](b)") == r"x\_1 \* x\_2 \!\[a\]\(b\)"
    assert plain_markdown("vì $x_1 > 0$") == "vì $x_1 > 0$"


def test_student_feedback_hides_the_expected_answer():
    """During the exam the grader's note must not quote what the answer should be."""
    note = "Đáp án biến thể chưa chính xác (Expression mismatch: student=3, expected=7)."
    assert student_feedback(note) == "Đáp án chưa đúng."
    assert student_feedback("Giải thích rõ ràng.") == "Giải thích rõ ràng."


def test_result_page_explains_tiers_left_unanswered():
    breakdown = {"weights": {"tier1": 0.4, "tier2": 0.6}, "contradiction_flags": []}
    items = _collect_weaknesses({"injection_count": 0}, breakdown, turns=[])
    assert len(items) == 2
    assert all("chưa trả lời" in item for item in items)


def test_runtime_status_reads_plural_gemini_keys_and_sanitizes_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    from src.ui.styles import sanitize_error_message

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OCR_PROVIDER", raising=False)
    fake_key_1 = "AIza" + "SyUiTestKeyOne1234567890"
    fake_key_2 = "AIza" + "SyUiTestKeyTwo1234567890"
    monkeypatch.setenv("GEMINI_API_KEYS", f"{fake_key_1},{fake_key_2}")

    client = SocraApiClient(db_path=tmp_path / "runtime.db", llm_provider="mock")
    status = client.get_runtime_status()
    assert status["ocr_provider"] == "gemini"
    assert status["ocr_api_ready"] is True

    msg_429 = sanitize_error_message(RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert "429" in msg_429 or "giới hạn" in msg_429

    msg_dup = sanitize_error_message(ValueError("Session 's1' is already ready to finish"))
    assert "Xem kết quả" in msg_dup

    msg_secret = sanitize_error_message(
        RuntimeError(f"Unexpected failure using key={fake_key_1}")
    )
    assert fake_key_1 not in msg_secret


def test_teacher_dashboard_add_student_pin_question_and_final_grade_decision(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """E2E UI test for the 3 teacher features: add student, pin mandatory question, decide final grade."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "ui_teacher_ctrl.db"))

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception

    # 1. Log in as Teacher -> Danh sách sinh viên -> validate empty & add SV2024_Bao
    _login_ui(at, "gv_demo")
    assert not at.exception
    at.radio(key="td_active_view").set_value("students").run()
    assert not at.exception

    at.button(key="td_btn_add_student").click().run()
    assert any("Nhập mã sinh viên" in w.value for w in at.warning)

    at.text_input(key="td_add_student_id").set_value("SV2024_Bao").run()
    at.text_input(key="td_add_student_name").set_value("Phạm Gia Bảo").run()
    at.text_input(key="td_add_student_class").set_value("K69-CNTT01").run()
    at.button(key="td_btn_add_student").click().run()
    assert not at.exception
    assert len(at.dataframe) == 1
    assert "SV2024_Bao" in list(at.dataframe[0].value["Mã sinh viên"])

    # 2. Switch to Câu hỏi bắt buộc -> Algebra -> ALG_04 -> pin ALG_04_V1 & ALG_04_V3
    at.radio(key="td_active_view").set_value("questions").run()
    assert not at.exception
    at.radio(key="td_pin_subject").set_value("algebra").run()
    at.radio(key="td_pin_problem_list_algebra").set_value("ALG_04").run()
    at.checkbox(key="td_pin_mandatory_ALG_04").set_value(True).run()
    at.selectbox(key="td_pin_t2_ALG_04").set_value("ALG_04_V1").run()
    at.selectbox(key="td_pin_t3_ALG_04").set_value("ALG_04_V3").run()
    at.button(key="td_btn_save_pin_ALG_04").click().run()
    assert not at.exception
    assert len(at.dataframe) == 1
    assert "ALG_04" in list(at.dataframe[0].value["Mã đề"])

    # 3. Log out Teacher & log in as Student SV2024_Bao -> see roster recognition & mandatory badge -> take ALG_04
    _logout_ui(at)
    _login_ui(at, "SV2024_Bao")
    assert any("Phạm Gia Bảo" in c.value for c in at.caption)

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
    # Must honor teacher-pinned Tier 2 variant ALG_04_V1 deterministically!
    assert at.session_state["sf_active_variant"]["template_id"] == "ALG_04_V1"

    at.text_input(key=f"sf_t2_latex_{sid}").set_value("(2, 8)").run()
    at.text_area(key=f"sf_t2_reason_{sid}").set_value(
        "Khi m = 2 hai hàng giống nhau nên rank(A) = 2; tính trực tiếp A + 2I rồi khai triển được det = 8."
    ).run()
    at.button(key="btn_submit_tier2").click().run()
    at.button(key="btn_finish_session").click().run()
    assert not at.exception

    # 4. Log out Student & log in as Teacher -> Kết quả & chốt điểm -> override final grade to 8.5/10 ChuaChac
    _logout_ui(at)
    _login_ui(at, "gv_demo")
    at.radio(key="td_active_view").set_value("sessions").run()
    assert not at.exception
    assert len(at.dataframe) == 1

    at.radio(key=f"td_decision_level_{sid}").set_value("ChuaChac").run()
    at.number_input(key=f"td_decision_score_{sid}").set_value(8.5).run()
    at.text_area(key=f"td_decision_note_{sid}").set_value("Đã kiểm tra minh chứng, chốt 8.5/10.").run()
    at.button(key=f"td_btn_save_decision_{sid}").click().run()
    assert not at.exception
    assert at.dataframe[0].value.iloc[0]["Mức độ"] == "Chưa chắc"
    assert "8.5/10 ✓" == at.dataframe[0].value.iloc[0]["Điểm"]
    assert any("Giảng viên đã chốt" in h.value for h in at.html)


# ---------------------------------------------------------------------------
# 5. G7-HOTFIX Regression & Teacher Bulk Question Upload Tests
# ---------------------------------------------------------------------------

def test_teacher_dashboard_renders_duplicate_tier_turns_without_key_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """AC1 regression: sessions with 2+ student turns at the same tier must never crash."""
    db_path = tmp_path / "dup_turns.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    client = SocraApiClient(db_path=db_path, llm_provider="mock", variant_seed=42)
    s = client.start_session(
        user_id="SV2024_An",
        problem_id="CALC_01",
        subject="calculus",
        submitted_answer_latex="1",
    )
    r1 = client.submit_answer(
        s.session_id,
        reasoning_text="Dạng vô định 0/0, tử mẫu khả vi gần 0, đạo hàm mẫu khác 0.",
    )
    # Simulate legacy/race-condition duplicate student turns at Tier 1 and Tier 2
    client.db.add_turn(
        {
            "session_id": s.session_id,
            "turn_no": 91,
            "tier": 1,
            "role": "student",
            "prompt_text": s.tier1_question,
            "student_reasoning": "Lượt gửi trùng Tầng 1 từ bấm đúp.",
            "rubric_score": 2,
            "reasoning_valid": True,
            "llm_feedback": "Lượt trùng Tầng 1.",
        }
    )
    client.submit_answer(
        s.session_id,
        answer_latex=r1.next_variant.expected_answer_latex,
        reasoning_text="Áp dụng quy tắc L'Hôpital hợp lệ.",
    )
    client.db.add_turn(
        {
            "session_id": s.session_id,
            "turn_no": 92,
            "tier": 2,
            "role": "student",
            "prompt_text": r1.next_variant.prompt_latex,
            "variant_id": r1.next_variant.template_id,
            "student_answer_latex": r1.next_variant.expected_answer_latex,
            "expected_answer_latex": r1.next_variant.expected_answer_latex,
            "student_reasoning": "Lượt gửi trùng Tầng 2 từ bấm đúp.",
            "sympy_status": "correct",
            "rubric_score": 2,
            "reasoning_valid": True,
            "llm_feedback": "Lượt trùng Tầng 2.",
        }
    )
    client.finish_session(s.session_id)

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception
    _login_ui(at, "gv_demo")
    assert not at.exception
    rendered_html = "\n".join(h.value for h in at.html)
    assert "Tầng 1" in rendered_html
    assert "Tầng 2" in rendered_html
    assert "Lượt #1" in rendered_html
    assert "Lượt #2" in rendered_html

    # Also verify theme.css selector prefix `sc_turn_` is preserved on every container key
    source = (UI_DIR / "pages" / "teacher_dashboard.py").read_text(encoding="utf-8")
    assert 'key=f"sc_turn_{tier}_{key_suffix}"' in source
    assert 'f"sc_read_turn_{tier}_{key_suffix}"' in source


def test_ocr_confirm_duplicate_step_numbers_render_without_key_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """AC1 regression: OCR output returning duplicate step_no must not trigger DuplicateElementKey."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(tmp_path / "dup_ocr_steps.db"))

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    _login_ui(at, "sv_an")
    at.session_state["sf_problem_id"] = "CALC_01"
    at.session_state["sf_subject"] = "calculus"
    at.session_state["sf_ocr_result"] = {
        "steps": [
            {"step_no": 1, "text": "Nhận diện dạng vô định", "latex": r"\frac{0}{0}", "confidence": 0.92},
            {"step_no": 1, "text": "Áp dụng L'Hôpital", "latex": r"\lim_{x\to 0} e^x", "confidence": 0.78},
            {"step_no": "?", "text": "Kết luận", "latex": "1", "confidence": 0.90},
            {"step_no": "?", "text": "Kiểm tra lại", "latex": "1", "confidence": 0.88},
        ],
        "final_answer_latex": "1",
        "needs_manual_confirm": True,
        "sympy_unparseable": False,
        "error_flags": ["LOW_CONFIDENCE"],
        "subject": "calculus",
        "meta": {},
    }
    at.session_state["sf_ocr_edit_latex"] = "1"
    at.session_state["sf_stage"] = "ocr_confirm"
    at.run()
    assert not at.exception
    rendered_html = "\n".join(h.value for h in at.html)
    assert rendered_html.count("Bước 1") == 2
    assert rendered_html.count("Bước ?") == 2


def test_double_submit_guard_serial_and_concurrent_race(tmp_path: Path):
    """Double-submit guard prevents duplicate student turns at the same tier."""
    import threading
    from src.ui.api_client import DuplicateTurnError

    client = SocraApiClient(db_path=tmp_path / "race.db", llm_provider="mock", variant_seed=7)
    s = client.start_session(
        user_id="SV2024_An",
        problem_id="CALC_01",
        subject="calculus",
        submitted_answer_latex="1",
    )

    # Serial duplicate click at Tier 1
    client.submit_answer(
        s.session_id,
        reasoning_text="Dạng vô định 0/0, tử và mẫu khả vi gần 0.",
        expected_tier=1,
    )
    with pytest.raises(DuplicateTurnError):
        client.submit_answer(
            s.session_id,
            reasoning_text="Click đúp lần hai ở Tầng 1.",
            expected_tier=1,
        )
    t1_students = [
        t for t in client.db.get_turns(s.session_id) if t["role"] == "student" and t["tier"] == 1
    ]
    assert len(t1_students) == 1

    # Concurrent 2-thread race at Tier 2
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    outcomes_lock = threading.Lock()

    def worker(ans: str) -> None:
        barrier.wait()
        try:
            client.submit_answer(
                s.session_id,
                answer_latex=ans,
                reasoning_text="Áp dụng quy tắc L'Hôpital.",
                expected_tier=2,
            )
            with outcomes_lock:
                outcomes.append("ok")
        except DuplicateTurnError:
            with outcomes_lock:
                outcomes.append("dup")

    th1 = threading.Thread(target=worker, args=("2",))
    th2 = threading.Thread(target=worker, args=("3",))
    th1.start()
    th2.start()
    th1.join()
    th2.join()

    assert sorted(outcomes) == ["dup", "ok"]
    t2_students = [
        t for t in client.db.get_turns(s.session_id) if t["role"] == "student" and t["tier"] == 2
    ]
    assert len(t2_students) == 1


def test_exam_flow_duplicate_oral_history_renders_safely(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """exam_flow.py oral history notices must use unique keys even if tier repeats."""
    db_path = tmp_path / "ef_dup_hist.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    harness = """
import streamlit as st
from src.ui.api_client import SocraApiClient
from src.ui.pages.exam_flow import render_exam_flow

client = SocraApiClient(llm_provider="mock")
user = client.login("sv_an", "Socra@2026")["user"]
if "seeded" not in st.session_state:
    st.session_state["seeded"] = True
    st.session_state["ef_owner_user_id"] = user["user_id"]
    st.session_state["ef_attempt_id"] = "att_dup_01"
    st.session_state["ef_active_oral_problem_id"] = "CALC_01"
    st.session_state["ef_oral_session_id"] = "sess_dup_01"
    st.session_state["ef_oral_started_at"] = "2099-01-01T00:00:00+00:00"
    st.session_state["ef_oral_problem_prompt"] = r"Tính $\\lim_{x\\to 0}\\frac{e^x-1}{x}$."
    st.session_state["ef_oral_current_tier"] = 2
    st.session_state["ef_oral_question_latex"] = r"Tính $\\lim_{x\\to 0}\\frac{e^{2x}-1}{x}$."
    st.session_state["ef_oral_turn_history"] = [
        {"tier": 1, "rubric_score": 2, "feedback": "Tốt lần 1.", "sympy_status": "skipped"},
        {"tier": 1, "rubric_score": 1, "feedback": "Lượt trùng Tầng 1.", "sympy_status": "skipped"},
    ]
    st.session_state["ef_stage"] = "oral"
render_exam_flow(client, current_user=user)
"""
    at = AppTest.from_string(harness, default_timeout=25).run()
    assert not at.exception
    md_text = "\n".join(m.value for m in at.markdown)
    assert "Tốt lần 1" in md_text
    assert "Lượt trùng Tầng 1" in md_text


def test_bulk_upload_templates_json_and_csv_shared_and_class_banks(tmp_path: Path):
    """AC2: sample JSON/CSV templates validate 0 errors, upload into shared/class banks, and work in exams/oral."""
    import json

    client = SocraApiClient(db_path=tmp_path / "bulk_ok.db", llm_provider="mock", variant_seed=11)
    gv = client.login("gv_demo", "Socra@2026")["user"]
    sv_an = client.login("sv_an", "Socra@2026")["user"]
    sv_minh = client.login("sv_minh", "Socra@2026")["user"]

    cls_a = client.create_class("CALC-UPL-A", "Giải tích 1 - Upload A", "calculus", actor=gv)
    cls_b = client.create_class("CALC-UPL-B", "Giải tích 1 - Upload B", "calculus", actor=gv)
    client.enroll_student(cls_a["class_id"], "SV2024_An", actor=gv)
    client.enroll_student(cls_b["class_id"], "SV2024_Minh", actor=gv)

    # 1. Shared bank upload from JSON sample (MCQ + T/F + Essay for both subjects)
    shared_tpl = client.get_question_upload_templates(subject=None)
    preview_shared = client.preview_question_upload(
        file_bytes=shared_tpl["json"],
        filename="sample_shared.json",
        scope="shared",
        actor=gv,
    )
    assert preview_shared["ok"] is True
    assert preview_shared["errors"] == []
    assert preview_shared["counts"] == {"mcq": 2, "true_false": 2, "essay": 2}

    imported_shared = client.import_questions(
        items=preview_shared["valid_items"],
        scope="shared",
        actor=gv,
    )
    assert imported_shared["imported_count"] == 6
    shared_objs = client.exams.list_objective_questions(scope="shared", actor=gv, include_answers=True)
    shared_essays = client.exams.list_essay_problems(scope="shared", actor=gv, include_answers=True)
    assert len(shared_objs) == 24 + 4
    assert len(shared_essays) == 16 + 2

    # Shared uploaded essay works in oral exam!
    uploaded_shared_essay_id = next(
        cid for cid in imported_shared["created_ids"] if cid.startswith("PROB_SHD_")
    )
    sess = client.start_session(
        user_id="SV2024_An",
        problem_id=uploaded_shared_essay_id,
        submitted_answer_latex="8",
        actor=sv_an,
    )
    assert sess.initial_sympy_result is not None
    assert sess.initial_sympy_result.status == "correct"

    # 2. Class-private bank upload from CSV sample (UTF-8-BOM) -> isolated to Class A
    cls_tpl = client.get_question_upload_templates(subject="calculus")
    assert cls_tpl["csv"].startswith(b"\xef\xbb\xbf")  # Excel-friendly BOM
    preview_cls = client.preview_question_upload(
        file_bytes=cls_tpl["csv"],
        filename="sample_calc.csv",
        scope="class",
        class_id=cls_a["class_id"],
        actor=gv,
    )
    assert preview_cls["ok"] is True
    assert preview_cls["counts"] == {"mcq": 1, "true_false": 1, "essay": 1}
    imported_cls = client.import_questions(
        items=preview_cls["valid_items"],
        scope="class",
        class_id=cls_a["class_id"],
        actor=gv,
    )
    assert imported_cls["imported_count"] == 3

    an_qids = {q["question_id"] for q in client.exams.list_objective_questions(actor=sv_an)}
    minh_qids = {q["question_id"] for q in client.exams.list_objective_questions(actor=sv_minh)}
    cls_obj_ids = [cid for cid in imported_cls["created_ids"] if cid.startswith("OBJ_CLS_")]
    cls_essay_id = next(cid for cid in imported_cls["created_ids"] if cid.startswith("PROB_CLS_"))
    for qid in cls_obj_ids:
        assert qid in an_qids
        assert qid not in minh_qids

    # Custom ID preserved through preview -> import, and duplicate ID rejected afterwards
    custom_payload = json.dumps(
        {
            "items": [
                {
                    "question_id": "OBJ_CUSTOM_UPL_01",
                    "question_type": "true_false",
                    "subject": "calculus",
                    "topic": "limit",
                    "difficulty": "easy",
                    "prompt_latex": r"$\lim_{x\to 0} x = 0$",
                    "correct_option": "Đúng",
                }
            ]
        },
        ensure_ascii=False,
    ).encode("utf-8")
    p_custom = client.preview_question_upload(
        custom_payload, "custom.json", scope="class", class_id=cls_a["class_id"], actor=gv
    )
    assert p_custom["ok"] is True
    res_custom = client.import_questions(
        p_custom["valid_items"], scope="class", class_id=cls_a["class_id"], actor=gv
    )
    assert res_custom["created_ids"] == ["OBJ_CUSTOM_UPL_01"]

    p_dup = client.preview_question_upload(
        custom_payload, "custom.json", scope="class", class_id=cls_a["class_id"], actor=gv
    )
    assert p_dup["ok"] is False
    assert any("OBJ_CUSTOM_UPL_01" in e["error"] for e in p_dup["errors"])

    # Uploaded class questions can build a hybrid exam for Class A!
    exam = client.exams.create_exam(
        actor=gv,
        title="Đề thi từ câu hỏi Upload",
        subject="calculus",
        scope="class",
        class_id=cls_a["class_id"],
        items=[
            {"item_type": "mcq", "question_ref_id": cls_obj_ids[0], "points": 2.0},
            {"item_type": "true_false", "question_ref_id": "OBJ_CUSTOM_UPL_01", "points": 2.0},
            {"item_type": "essay", "question_ref_id": cls_essay_id, "points": 6.0, "is_mandatory_oral": True},
        ],
    )
    assert exam["exam_id"] in {e["exam_id"] for e in client.exams.list_exams_for_user(actor=sv_an)}
    assert exam["exam_id"] not in {e["exam_id"] for e in client.exams.list_exams_for_user(actor=sv_minh)}


def test_bulk_upload_validation_errors_and_rbac_student_blocked(tmp_path: Path):
    """AC2: malformed files report friendly row errors without crashing; students are blocked."""
    client = SocraApiClient(db_path=tmp_path / "bulk_err.db", llm_provider="mock")
    gv = client.login("gv_demo", "Socra@2026")["user"]
    sv_an = client.login("sv_an", "Socra@2026")["user"]
    cls_calc = client.create_class("CALC-ERR", "Giải tích 1 - Err", "calculus", actor=gv)
    sample = client.get_question_upload_templates(subject="calculus")

    # RBAC: student & anonymous CANNOT preview or import
    for bad_actor in (sv_an, None):
        with pytest.raises(PermissionError):
            client.preview_question_upload(sample["json"], "x.json", scope="shared", actor=bad_actor)
        with pytest.raises(PermissionError):
            client.import_questions([], scope="shared", actor=bad_actor)
        with pytest.raises(PermissionError):
            client.upload_questions_from_file(sample["csv"], "x.csv", scope="shared", actor=bad_actor)

    # Fatal file errors return structured fatal_error without crashing
    fatal_cases = [
        (b"hello", "questions.txt"),
        (b"", "empty.csv"),
        (b"\xff\xfe\x00\x01", "bad_utf8.csv"),
        (b"{not valid json", "broken.json"),
        (b'"just a string"', "str.json"),
        (b'{"foo": []}', "missing_key.json"),
        (b"col1,col2\n1,2\n", "bad_headers.csv"),
        (b"question_type,subject,topic,prompt_latex\n", "header_only.csv"),
    ]
    for payload, fname in fatal_cases:
        res = client.preview_question_upload(payload, fname, scope="shared", actor=gv)
        assert res["ok"] is False
        assert res["fatal_error"]

    # Row-by-row validation on mixed CSV (1 valid + multiple invalid rows)
    mixed_csv = (
        "question_id,question_type,subject,topic,difficulty,prompt_latex,"
        "option_a,option_b,option_c,option_d,correct_option,explanation,"
        "expected_answer_latex,check_type\n"
        "OBJ_MIX_OK,mcq,calculus,limit,easy,Tính lim x->0 sin(x)/x,0,1,2,3,B,Chuẩn,,\n"
        "CALC_01,essay,calculus,limit,easy,Trùng mã đề gốc,,,,,,1,value\n"
        ",mcq,algebra,determinant,easy,Sai môn lớp GT,1,2,3,4,A,,,\n"
        ",mcq,calculus,matrix,easy,Sai chuyên đề,1,2,3,4,A,,,\n"
        ",mcq,calculus,limit,easy,Thiếu đáp án đúng,1,2,3,4,Z,,,\n"
        ",true_false,calculus,derivative,easy,Sai Đúng/Sai,,,,,MAYBE,,,\n"
        ",essay,calculus,integral,easy,LaTeX hỏng,,,,,,\\frac{1}{,value\n"
        ",essay,calculus,integral,easy,Check type lạ,,,,,,1,unknown_check\n"
    ).encode("utf-8")

    prev = client.preview_question_upload(
        mixed_csv, "mixed.csv", scope="class", class_id=cls_calc["class_id"], actor=gv
    )
    assert prev["ok"] is False
    assert prev["fatal_error"] == ""
    assert len(prev["valid_items"]) == 1
    assert len(prev["errors"]) >= 7
    err_rows = {e["row"] for e in prev["errors"]}
    assert {"Dòng 3", "Dòng 4", "Dòng 5", "Dòng 6", "Dòng 7", "Dòng 8", "Dòng 9"}.issubset(err_rows)

    # Strict upload rejects without writing anything
    with pytest.raises(ValueError):
        client.upload_questions_from_file(
            mixed_csv, "mixed.csv", scope="class", class_id=cls_calc["class_id"], actor=gv, skip_invalid=False
        )
    assert client.exams.list_objective_questions(scope="class", class_id=cls_calc["class_id"], actor=gv) == []

    # Explicit skip_invalid imports only the valid row
    imported = client.upload_questions_from_file(
        mixed_csv, "mixed.csv", scope="class", class_id=cls_calc["class_id"], actor=gv, skip_invalid=True
    )
    assert imported["imported_count"] == 1
    assert imported["created_ids"] == ["OBJ_MIX_OK"]
    assert imported["skipped_error_count"] >= 7


def test_ui_teacher_quick_upload_button_and_bank_upload_panel(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """AC2 UI: Teacher sees quick upload CTA immediately on login and template buttons in Bank tab."""
    db_path = tmp_path / "ui_upload_panel.db"
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("SOCRA_DB_PATH", str(db_path))

    seed_client = SocraApiClient(db_path=db_path, llm_provider="mock")
    gv = seed_client.login("gv_demo", "Socra@2026")["user"]
    seed_client.create_class("CALC1-UPL-UI", "Giải tích 1 - UI Upload", "calculus", actor=gv)

    at = AppTest.from_file(str(UI_DIR / "app.py"), default_timeout=25).run()
    assert not at.exception
    _login_ui(at, "gv_demo")
    assert not at.exception

    # Grader selector popover removed; quick-access button labeled "Tải đề lên" visible immediately
    assert not any(s.key == "socra_llm_mode_select" for s in at.selectbox)
    quick_btn = next(b for b in at.button if b.key == "td_btn_quick_open_bank_upload")
    assert quick_btn.label == "Tải đề lên"
    quick_btn.click().run()
    assert not at.exception
    assert at.radio(key="td_active_view").value == "bank"

    # Upload panel controls are immediately visible above sub-tabs
    assert any(r.key == "td_bank_upload_scope" for r in at.radio)
    assert any("Tải câu hỏi hàng loạt" in h.value for h in at.html)
    dl_buttons = at.get("download_button")
    assert len(dl_buttons) == 2
    dl_labels = {b.proto.label for b in dl_buttons}
    assert "Mẫu .json" in dl_labels
    assert "Mẫu .csv (Excel)" in dl_labels
    # Existing manual creation forms remain intact
    assert any(r.key == "td_bank_obj_type" for r in at.radio)
    assert any(b.key == "td_btn_create_exam" for b in at.button)
