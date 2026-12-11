"""Student end-to-end oral examination flow for Socra (Goi 5).

Stages:
1. select_submit  -> Choose subject & problem (16 real Goi 1 problems), submit LaTeX or handwritten photo
2. ocr_confirm    -> Review OCR steps/final LaTeX/warnings, edit & confirm before Tier 1
3. exam           -> 3-Tier oral exam (Tier 1 -> Tier 2 -> Tier 3 if triggered) with <= 600s timer
4. finished       -> Final understanding level, weighted score breakdown, and weakness feedback

All backend & OCR calls go strictly through `SocraApiClient`.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.styles import (
    DIFFICULTY_LABELS,
    LEVEL_META,
    SUBJECT_LABELS,
    format_math_markdown,
    humanize_flag,
    render_badge,
    render_kpi_card,
    render_latex_preview,
    render_level_badge,
    render_live_countdown,
    render_page_header,
    render_stepper,
    render_sympy_badge,
    sanitize_error_message,
    svg_icon,
)

SLA_SECONDS = 600

_LATEX_HINTS: dict[str, list[tuple[str, str]]] = {
    "calculus": [
        ("Phân số", r"\frac{1}{2}"),
        ("Hàm mũ", r"e^{2x}  hoặc  \exp(2)"),
        ("Logarit tự nhiên", r"\frac{1}{2}\ln 2"),
        ("Nguyên hàm", r"(x - 1)e^{x} + C"),
        ("Vô cùng / Không tồn tại", r"+\infty  hoặc  \text{DNE}"),
        ("Điều kiện hằng số", r"a = 3  hoặc  k = \sqrt{3}"),
    ],
    "algebra": [
        ("Điều kiện tham số", r"m \neq 2  hoặc  m \in \mathbb{R} \setminus \{2\}"),
        ("Cặp / Bộ nghiệm", r"(2, 8)  hoặc  (1, 2, 3)"),
        ("Ma trận 2x2", r"\begin{pmatrix} 3 & -1 \\ -5 & 2 \end{pmatrix}"),
        ("Cơ sở không gian nghiệm", r"\{(-2, 1, 0, 0), (-2, 0, -1, 1)\}"),
    ],
}


# ---------------------------------------------------------------------------
# Session state management (isolated under `sf_` prefix)
# ---------------------------------------------------------------------------

def _init_student_state() -> None:
    defaults: dict[str, Any] = {
        "sf_stage": "select_submit",  # select_submit | ocr_confirm | exam | finished
        "sf_user_id": "sv_001",
        "sf_subject": "calculus",
        "sf_problem_id": None,
        "sf_ocr_result": None,        # dict from OcrResult.model_dump()
        "sf_ocr_image_path": None,    # str path on disk
        "sf_ocr_edit_latex": "",
        "sf_ocr_edit_steps": "",
        "sf_session_id": None,
        "sf_started_at": None,
        "sf_problem_prompt_latex": "",
        "sf_submission_mode": "text",
        "sf_submitted_latex": "",
        "sf_initial_sympy": None,
        "sf_start_warnings": [],
        "sf_current_tier": 1,
        "sf_tier1_question": "",
        "sf_active_question_latex": "",
        "sf_active_variant": None,
        "sf_tier3_triggered": False,
        "sf_tier3_reason": None,
        "sf_ready_to_finish": False,
        "sf_turn_history": [],        # list of completed turn summaries
        "sf_finish_response": None,   # dict from FinishSessionResponse.model_dump()
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _reset_student_session(keep_identity: bool = True) -> None:
    user_id = st.session_state.get("sf_user_id", "sv_001") if keep_identity else "sv_001"
    subject = st.session_state.get("sf_subject", "calculus") if keep_identity else "calculus"
    for key in list(st.session_state.keys()):
        if key.startswith("sf_"):
            del st.session_state[key]
    _init_student_state()
    st.session_state["sf_user_id"] = user_id
    st.session_state["sf_subject"] = subject


def _remaining_sla_seconds(started_at_iso: Optional[str]) -> int:
    if not started_at_iso:
        return SLA_SECONDS
    try:
        t0 = datetime.fromisoformat(started_at_iso)
        if t0.tzinfo is None:
            t0 = t0.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
        return max(0, int(SLA_SECONDS - elapsed))
    except Exception:
        return SLA_SECONDS


def _render_pinned_problem_card(
    problem_id: str,
    subject: str,
    prompt_latex: str,
    submitted_latex: str = "",
    initial_sympy: Optional[dict[str, Any]] = None,
    warnings: Optional[list[str]] = None,
) -> None:
    """Always keep the original problem visible throughout Tier 1, Tier 2, and Tier 3 (AC2)."""
    subj_label = SUBJECT_LABELS.get(subject, subject)
    with st.container(border=True):
        st.markdown(
            f'<div class="socra-eyebrow">{svg_icon("book", "#1E3A5F", 14)} '
            f'Đề bài gốc đang giữ cố định &middot; {html.escape(problem_id)} ({html.escape(subj_label)})</div>',
            unsafe_allow_html=True,
        )
        st.markdown(format_math_markdown(prompt_latex))

        if submitted_latex or initial_sympy or warnings:
            with st.expander("Xem bài nộp ban đầu & trạng thái kiểm tra sơ bộ", expanded=False):
                if submitted_latex:
                    st.caption("Đáp án LaTeX sinh viên đã nộp:")
                    render_latex_preview(submitted_latex)
                    st.code(submitted_latex, language="latex")
                if initial_sympy:
                    badge = render_sympy_badge(initial_sympy.get("status", "skipped"))
                    detail = html.escape(str(initial_sympy.get("detail") or ""))
                    st.markdown(
                        f"{badge} <span style='font-size:0.84rem;color:#475569;margin-left:6px;'>{detail}</span>",
                        unsafe_allow_html=True,
                    )
                if warnings:
                    for flag in warnings:
                        st.warning(humanize_flag(flag))


def _start_exam_session(
    client: SocraApiClient,
    user_id: str,
    problem: dict[str, Any],
    submitted_answer_latex: str,
    submitted_reasoning: str,
    image_path: Optional[str] = None,
    precomputed_ocr: Optional[dict[str, Any]] = None,
) -> None:
    """Call Backend `start_session` via `SocraApiClient` and move into Tier 1."""
    clean_uid = (user_id or "").strip() or "sv_001"
    with st.spinner("Đang khởi tạo phiên vấn đáp Tầng 1 và lưu bài nộp..."):
        resp = client.start_session(
            user_id=clean_uid,
            problem_id=problem["problem_id"],
            subject=problem["subject"],
            image_path=image_path,
            precomputed_ocr=precomputed_ocr,
            submitted_answer_latex=submitted_answer_latex.strip(),
            submitted_reasoning=submitted_reasoning.strip(),
            student_code=clean_uid,
        )

    st.session_state["sf_session_id"] = resp.session_id
    st.session_state["sf_started_at"] = resp.started_at
    st.session_state["sf_problem_id"] = resp.problem_id
    st.session_state["sf_subject"] = resp.subject
    st.session_state["sf_problem_prompt_latex"] = resp.problem_prompt_latex
    st.session_state["sf_submission_mode"] = resp.submission_mode
    st.session_state["sf_submitted_latex"] = submitted_answer_latex.strip()
    st.session_state["sf_initial_sympy"] = (
        resp.initial_sympy_result.model_dump() if resp.initial_sympy_result else None
    )
    st.session_state["sf_start_warnings"] = list(resp.sanitization_warnings or [])
    st.session_state["sf_current_tier"] = resp.current_tier
    st.session_state["sf_tier1_question"] = resp.tier1_question
    st.session_state["sf_active_question_latex"] = resp.tier1_question
    st.session_state["sf_active_variant"] = None
    st.session_state["sf_tier3_triggered"] = False
    st.session_state["sf_tier3_reason"] = None
    st.session_state["sf_ready_to_finish"] = False
    st.session_state["sf_turn_history"] = []
    st.session_state["sf_finish_response"] = None
    st.session_state["sf_stage"] = "exam"


# ---------------------------------------------------------------------------
# Stage 1: Problem Selection & Submission (LaTeX or Handwritten Image)
# ---------------------------------------------------------------------------

def _render_stage_select_submit(client: SocraApiClient) -> None:
    render_stepper(
        [
            ("Chọn đề & Nộp bài", "active"),
            ("Xác nhận OCR", "pending"),
            ("Vấn đáp Tầng 1", "pending"),
            ("Biến thể Tầng 2", "pending"),
            ("Kết quả", "pending"),
        ]
    )

    col_left, col_right = st.columns([1.05, 1.35], gap="large")

    with col_left:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("user", "#1E3A5F", 14)} Thông tin bài làm</div>',
                unsafe_allow_html=True,
            )
            user_id = st.text_input(
                "Mã sinh viên / Định danh phiên",
                value=st.session_state["sf_user_id"],
                placeholder="Ví dụ: sv_001 hoặc 20240001",
                help="Mã sinh viên sẽ được băm một chiều (SHA-256) khi xuất log nghiên cứu.",
            )
            st.session_state["sf_user_id"] = user_id

            subject = st.radio(
                "Chọn môn học",
                options=["calculus", "algebra"],
                index=0 if st.session_state["sf_subject"] == "calculus" else 1,
                format_func=lambda s: SUBJECT_LABELS[s],
                horizontal=True,
            )
            st.session_state["sf_subject"] = subject

            problems = client.list_problems(subject=subject)
            if not problems:
                st.error("Chưa có ngân hàng đề trong cơ sở dữ liệu. Vui lòng kiểm tra `data/problems/`.")
                return

            prob_ids = [p["problem_id"] for p in problems]
            prob_map = {p["problem_id"]: p for p in problems}
            default_idx = 0
            if st.session_state.get("sf_problem_id") in prob_ids:
                default_idx = prob_ids.index(st.session_state["sf_problem_id"])

            selected_pid = st.selectbox(
                f"Chọn bài toán ({len(problems)} đề có sẵn)",
                options=prob_ids,
                index=default_idx,
                format_func=lambda pid: (
                    f"{pid} — {prob_map[pid].get('topic', '')} "
                    f"({DIFFICULTY_LABELS.get(prob_map[pid].get('difficulty', 'medium'), 'Trung bình')})"
                ),
            )
            st.session_state["sf_problem_id"] = selected_pid
            problem = prob_map[selected_pid]

        with st.container(border=True):
            diff_label = DIFFICULTY_LABELS.get(problem.get("difficulty", "medium"), "Trung bình")
            badges_html = " ".join(
                [
                    render_badge(problem["problem_id"], "#EFF6FF", "#BFDBFE", "#1E3A5F"),
                    render_badge(SUBJECT_LABELS[problem["subject"]], "#F1F5F9", "#CBD5E1", "#334155"),
                    render_badge(diff_label, "#F8FAFC", "#CBD5E1", "#475569"),
                ]
            )
            st.markdown(badges_html, unsafe_allow_html=True)
            st.markdown("#### Nội dung đề bài")
            st.markdown(format_math_markdown(problem["prompt_latex"]))
            if problem.get("subtopic"):
                st.caption(f"Chủ đề: {problem['subtopic']}")

    with col_right:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("edit", "#1E3A5F", 14)} Phương thức nộp bài</div>',
                unsafe_allow_html=True,
            )
            tab_latex, tab_ocr = st.tabs(["Nhập LaTeX trực tiếp", "Tải ảnh bài làm viết tay (OCR)"])

            # --- Method A: Direct LaTeX Submission ---
            with tab_latex:
                st.caption(
                    "Nhập đáp án cuối bằng cú pháp LaTeX thuần (không cần tiền tố như `f'(x) =` hay `\\det(A) =`) "
                    "và tóm tắt ngắn các bước giải nếu có."
                )
                latex_input = st.text_input(
                    "Đáp án cuối (LaTeX)",
                    key="sf_direct_latex_input",
                    placeholder="Ví dụ: 1  hoặc  \\frac{1}{2}\\ln 2  hoặc  m \\neq 2",
                )
                with st.container(border=True):
                    st.caption("Xem trước công thức (KaTeX):")
                    render_latex_preview(latex_input)

                reasoning_input = st.text_area(
                    "Các bước giải / tóm tắt lập luận ban đầu (tùy chọn)",
                    key="sf_direct_reasoning_input",
                    height=110,
                    placeholder="Ví dụ: Khi x -> 0, tử và mẫu đều tiến về 0 (dạng 0/0), áp dụng quy tắc L'Hôpital...",
                )

                with st.expander("Gợi ý cú pháp LaTeX thường dùng", expanded=False):
                    for desc, snippet in _LATEX_HINTS.get(subject, []):
                        st.markdown(f"- **{desc}:** `{snippet}`")

                if st.button(
                    "Bắt đầu phiên vấn đáp (Tầng 1)",
                    type="primary",
                    width="stretch",
                    key="btn_start_text_session",
                ):
                    if not (user_id or "").strip():
                        st.warning("Vui lòng nhập mã sinh viên trước khi bắt đầu phiên.")
                    elif not (latex_input or "").strip():
                        st.warning("Vui lòng nhập đáp án LaTeX trước khi bắt đầu phiên vấn đáp.")
                    else:
                        try:
                            _start_exam_session(
                                client=client,
                                user_id=user_id,
                                problem=problem,
                                submitted_answer_latex=latex_input,
                                submitted_reasoning=reasoning_input,
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))

            # --- Method B: Handwritten Photo Upload (OCR) ---
            with tab_ocr:
                st.caption(
                    "Tải ảnh chụp bài giải viết tay rõ nét (JPG/PNG). Hệ thống sẽ đọc tự động các bước giải "
                    "và cho phép bạn rà soát, chỉnh sửa trước khi vào Tầng 1."
                )
                uploaded = st.file_uploader(
                    "Chọn ảnh bài làm viết tay",
                    type=["jpg", "jpeg", "png"],
                    key="sf_ocr_uploader",
                )

                sample_images = client.list_sample_images(subject=subject)
                selected_sample: Optional[Path] = None
                if sample_images:
                    sample_options = ["(Không dùng ảnh mẫu — tải ảnh riêng ở trên)"] + [
                        p.name for p in sample_images
                    ]
                    chosen_sample_name = st.selectbox(
                        "Hoặc chọn nhanh ảnh bài làm mẫu có sẵn (phục vụ kiểm thử / Demo)",
                        options=sample_options,
                        key="sf_sample_image_select",
                    )
                    if chosen_sample_name != sample_options[0]:
                        selected_sample = next(
                            (p for p in sample_images if p.name == chosen_sample_name), None
                        )

                if uploaded is not None:
                    st.image(uploaded, caption=f"Ảnh đã chọn: {uploaded.name}", width="stretch")
                elif selected_sample is not None:
                    st.image(
                        str(selected_sample),
                        caption=f"Ảnh mẫu: {selected_sample.name}",
                        width="stretch",
                    )

                if st.button(
                    "Đọc ảnh viết tay (OCR) & Chuyển bước xác nhận",
                    type="primary",
                    width="stretch",
                    key="btn_run_ocr",
                ):
                    if not (user_id or "").strip():
                        st.warning("Vui lòng nhập mã sinh viên trước khi tiếp tục.")
                    elif uploaded is None and selected_sample is None:
                        st.warning("Vui lòng tải lên một tệp ảnh bài làm (hoặc chọn ảnh mẫu có sẵn).")
                    else:
                        try:
                            with st.spinner("Đang tiền xử lý ảnh và nhận diện bài giải viết tay (OCR)..."):
                                if uploaded is not None:
                                    ocr_res, saved_path = client.run_ocr_from_bytes(
                                        image_bytes=uploaded.getvalue(),
                                        filename=uploaded.name,
                                        subject=subject,
                                    )
                                else:
                                    assert selected_sample is not None
                                    saved_path = selected_sample
                                    ocr_res = client.run_ocr_preview(
                                        image_path=selected_sample,
                                        subject=subject,
                                    )

                            ocr_dict = ocr_res.model_dump()
                            steps_text = "\n".join(
                                f"Bước {s.step_no}: {s.text} {s.latex}".strip()
                                for s in ocr_res.steps
                            )
                            st.session_state["sf_ocr_result"] = ocr_dict
                            st.session_state["sf_ocr_image_path"] = str(saved_path)
                            st.session_state["sf_ocr_edit_latex"] = ocr_res.final_answer_latex or ""
                            st.session_state["sf_ocr_edit_steps"] = steps_text
                            st.session_state["sf_stage"] = "ocr_confirm"
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Stage 2: OCR Review & Manual Confirmation (AC1)
# ---------------------------------------------------------------------------

def _render_stage_ocr_confirm(client: SocraApiClient) -> None:
    render_stepper(
        [
            ("Chọn đề & Nộp bài", "done"),
            ("Xác nhận OCR", "active"),
            ("Vấn đáp Tầng 1", "pending"),
            ("Biến thể Tầng 2", "pending"),
            ("Kết quả", "pending"),
        ]
    )

    problem = client.get_problem(st.session_state["sf_problem_id"])
    ocr_dict: dict[str, Any] = st.session_state.get("sf_ocr_result") or {}
    img_path = st.session_state.get("sf_ocr_image_path")

    if problem is None:
        st.error("Không tìm thấy thông tin đề bài đã chọn.")
        if st.button("Quay lại chọn đề"):
            _reset_student_session()
            st.rerun()
        return

    _render_pinned_problem_card(
        problem_id=problem["problem_id"],
        subject=problem["subject"],
        prompt_latex=problem["prompt_latex"],
    )

    error_flags: list[str] = list(ocr_dict.get("error_flags") or [])
    needs_confirm: bool = bool(ocr_dict.get("needs_manual_confirm", False))
    sympy_unparseable: bool = bool(ocr_dict.get("sympy_unparseable", False))
    meta: dict[str, Any] = dict(ocr_dict.get("meta") or {})

    # Clear, actionable alerts for blurry image / manual confirm / SymPy unparseable / missing key
    if error_flags or needs_confirm or sympy_unparseable:
        alert_lines = [f"- **{flag}**: {humanize_flag(flag)}" for flag in error_flags]
        if sympy_unparseable and "SYMPY_UNPARSEABLE" not in error_flags:
            alert_lines.append(f"- **SYMPY_UNPARSEABLE**: {humanize_flag('SYMPY_UNPARSEABLE')}")
        if not alert_lines:
            alert_lines.append("- Hệ thống khuyến nghị sinh viên kiểm tra và xác nhận bản đọc OCR trước khi bắt đầu.")
        st.warning(
            "**Cần sinh viên kiểm tra & xác nhận kết quả OCR trước khi vào Tầng 1:**\n\n"
            + "\n".join(alert_lines)
        )
    else:
        st.success(
            "Máy đã đọc rõ bài làm viết tay và kiểm tra cú pháp LaTeX thành công. "
            "Vui lòng rà soát nhanh và nhấn xác nhận để bắt đầu Tầng 1."
        )

    col_img, col_edit = st.columns([0.95, 1.35], gap="large")

    with col_img:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("camera", "#1E3A5F", 14)} Ảnh bài làm đã tải lên</div>',
                unsafe_allow_html=True,
            )
            if img_path and Path(img_path).exists():
                st.image(img_path, width="stretch")
            else:
                st.info("Không tìm thấy tệp ảnh xem trước.")

            # Technical quality indicators
            m_cols = st.columns(2)
            blur_val = meta.get("blur_score")
            conf_val = meta.get("avg_confidence")
            with m_cols[0]:
                st.caption(f"Độ sắc nét (blur): **{blur_val if blur_val is not None else 'N/A'}**")
            with m_cols[1]:
                conf_pct = f"{float(conf_val) * 100:.0f}%" if conf_val is not None else "N/A"
                st.caption(f"Độ tin cậy TB: **{conf_pct}**")

    with col_edit:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("clipboard", "#1E3A5F", 14)} Các bước máy đã đọc (OCR)</div>',
                unsafe_allow_html=True,
            )
            steps: list[dict[str, Any]] = list(ocr_dict.get("steps") or [])
            if steps:
                for step in steps:
                    conf = float(step.get("confidence", 0.0))
                    conf_bg = "#ECFDF5" if conf >= 0.85 else "#FFFBEB"
                    conf_tx = "#065F46" if conf >= 0.85 else "#92400E"
                    conf_bd = "#A7F3D0" if conf >= 0.85 else "#FDE68A"
                    badge = render_badge(f"Độ tin cậy {conf * 100:.0f}%", conf_bg, conf_bd, conf_tx)
                    st.markdown(
                        f"**Bước {step.get('step_no', '?')}** &nbsp;{badge}",
                        unsafe_allow_html=True,
                    )
                    if step.get("text"):
                        st.markdown(step["text"])
                    if step.get("latex"):
                        render_latex_preview(step["latex"])
                    st.divider()
            else:
                st.info(
                    "Chưa trích xuất được bước giải nào từ ảnh (có thể do ảnh quá mờ hoặc thiếu API key OCR). "
                    "Bạn có thể tự nhập đáp án LaTeX và tóm tắt bước làm ngay bên dưới."
                )

            st.markdown("#### Chỉnh sửa & Xác nhận trước khi bắt đầu Tầng 1")
            edited_latex = st.text_input(
                "Đáp án cuối (LaTeX — có thể chỉnh sửa nếu máy đọc nhầm)",
                value=st.session_state["sf_ocr_edit_latex"],
                key="sf_ocr_confirm_latex_box",
                placeholder="Nhập hoặc sửa đáp án LaTeX chuẩn...",
            )
            st.session_state["sf_ocr_edit_latex"] = edited_latex

            with st.container(border=True):
                st.caption("Xem trước đáp án LaTeX sau khi chỉnh sửa:")
                render_latex_preview(edited_latex)

            edited_steps = st.text_area(
                "Nội dung các bước giải đã xác nhận",
                value=st.session_state["sf_ocr_edit_steps"],
                height=120,
                key="sf_ocr_confirm_steps_box",
            )
            st.session_state["sf_ocr_edit_steps"] = edited_steps

            btn_col1, btn_col2 = st.columns([1.4, 1.0])
            with btn_col1:
                if st.button(
                    "Xác nhận bản đọc & Bắt đầu Tầng 1",
                    type="primary",
                    width="stretch",
                    key="btn_confirm_ocr_start",
                ):
                    try:
                        _start_exam_session(
                            client=client,
                            user_id=st.session_state["sf_user_id"],
                            problem=problem,
                            submitted_answer_latex=edited_latex,
                            submitted_reasoning=edited_steps,
                            image_path=img_path,
                            precomputed_ocr=ocr_dict,
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(exc))
            with btn_col2:
                if st.button(
                    "Tải lại ảnh khác / Đổi đề",
                    width="stretch",
                    key="btn_back_from_ocr",
                ):
                    st.session_state["sf_stage"] = "select_submit"
                    st.rerun()


# ---------------------------------------------------------------------------
# Stage 3: 3-Tier Oral Examination with Live <= 600s Countdown (AC2)
# ---------------------------------------------------------------------------

def _render_completed_turn_card(turn: dict[str, Any]) -> None:
    tier = turn["tier"]
    title_map = {
        1: "Tầng 1 — Giải thích khái niệm & điều kiện áp dụng",
        2: "Tầng 2 — Biến thể kiểm tra hiểu sâu",
        3: "Tầng 3 — Câu hỏi đào sâu xác minh",
    }
    with st.container(border=True):
        header_badges: list[str] = [
            render_badge(f"Đã hoàn thành Tầng {tier}", "#ECFDF5", "#A7F3D0", "#065F46", "check")
        ]
        if tier in (2, 3):
            header_badges.append(render_sympy_badge(turn.get("sympy_status", "skipped")))
        rubric_score = turn.get("rubric_score")
        if rubric_score is not None:
            header_badges.append(
                render_badge(f"Rubric: {rubric_score}/2", "#EFF6FF", "#BFDBFE", "#1E3A5F")
            )
        st.markdown(
            f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:0.4rem;">'
            f'<strong>{html.escape(title_map.get(tier, f"Tầng {tier}"))}</strong>'
            f'<div style="display:flex;gap:6px;flex-wrap:wrap;">{"".join(header_badges)}</div></div>',
            unsafe_allow_html=True,
        )

        if turn.get("question_latex"):
            st.caption("Câu hỏi:")
            st.markdown(format_math_markdown(turn["question_latex"]))

        if turn.get("student_answer_latex"):
            st.caption("Đáp án LaTeX sinh viên đã nộp:")
            render_latex_preview(turn["student_answer_latex"])

        if turn.get("student_reasoning"):
            st.caption("Giải thích của sinh viên:")
            st.markdown(f"> {turn['student_reasoning']}")

        if turn.get("feedback"):
            st.info(f"**Nhận xét hệ thống:** {turn['feedback']}")

        if turn.get("injection_flagged"):
            st.error(
                "Hệ thống phát hiện dấu hiệu chèn lệnh (Prompt Injection) trong lượt trả lời này và đã gắn cờ kiểm soát."
            )

        if turn.get("tier3_triggered") and tier == 2:
            reasons = [r.strip() for r in str(turn.get("tier3_reason") or "").split(",") if r.strip()]
            reason_lines = "\n".join(f"- {humanize_flag(r)}" for r in reasons) or "- Cần kiểm tra bổ sung ở Tầng 3."
            st.warning(f"**Kích hoạt Tầng 3 (Đào sâu):**\n\n{reason_lines}")


def _render_stage_exam(client: SocraApiClient) -> None:
    session_id: str = st.session_state["sf_session_id"]
    current_tier: int = int(st.session_state["sf_current_tier"])
    tier3_triggered: bool = bool(st.session_state["sf_tier3_triggered"])
    ready_to_finish: bool = bool(st.session_state["sf_ready_to_finish"])
    started_at: str = st.session_state.get("sf_started_at") or ""

    remaining_s = _remaining_sla_seconds(started_at)
    time_expired = remaining_s <= 0

    # Dynamic stepper: Tier 3 step ONLY appears when backend triggered Tier 3 (AC2)
    step_items: list[tuple[str, str]] = [
        ("Nộp bài", "done"),
        ("Tầng 1 (Giải thích)", "active" if (current_tier == 1 and not ready_to_finish) else "done"),
        (
            "Tầng 2 (Biến thể)",
            "done"
            if (current_tier > 2 or (current_tier == 2 and ready_to_finish))
            else ("active" if current_tier == 2 else "pending"),
        ),
    ]
    if tier3_triggered:
        step_items.append(
            (
                "Tầng 3 (Đào sâu)",
                "done" if (current_tier == 3 and ready_to_finish) else "active",
            )
        )
    step_items.append(("Kết quả", "active" if ready_to_finish else "pending"))

    top_left, top_right = st.columns([1.85, 1.0], gap="medium")
    with top_left:
        render_stepper(step_items)
    with top_right:
        render_live_countdown(
            started_at_iso=started_at,
            total_seconds=SLA_SECONDS,
            stopped=ready_to_finish or time_expired,
        )

    # Pinned original problem card — ALWAYS visible in Tier 1, Tier 2, AND Tier 3 (AC2)
    _render_pinned_problem_card(
        problem_id=st.session_state["sf_problem_id"],
        subject=st.session_state["sf_subject"],
        prompt_latex=st.session_state["sf_problem_prompt_latex"],
        submitted_latex=st.session_state.get("sf_submitted_latex", ""),
        initial_sympy=st.session_state.get("sf_initial_sympy"),
        warnings=st.session_state.get("sf_start_warnings"),
    )

    # Completed turns history
    for completed_turn in st.session_state.get("sf_turn_history", []):
        _render_completed_turn_card(completed_turn)

    # Locked completion state (when Backend returns ready_to_finish=True OR SLA expired)
    if ready_to_finish or time_expired:
        with st.container(border=True):
            if time_expired and not ready_to_finish:
                st.error(
                    "Đã hết thời lượng 10 phút (600 giây) cho phiên vấn đáp này. "
                    "Hệ thống đã khóa nộp thêm câu trả lời để đảm bảo SLA."
                )
            else:
                st.success(
                    "Bạn đã hoàn thành toàn bộ các lượt hỏi đáp của phiên. "
                    "Ô nộp bài đã được khóa — nhấn nút bên dưới để chốt kết quả và xem nhận xét chi tiết."
                )

            if st.button(
                "Hoàn tất phiên & Xem kết quả đánh giá",
                type="primary",
                width="stretch",
                key="btn_finish_session",
            ):
                try:
                    with st.spinner("Đang tổng hợp điểm số đa tầng và lưu hồ sơ đánh giá..."):
                        fin = client.finish_session(session_id=session_id)
                    st.session_state["sf_finish_response"] = fin.model_dump()
                    st.session_state["sf_stage"] = "finished"
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))
        return

    # ------------------------------------------------------------------
    # Active Tier 1 Form
    # ------------------------------------------------------------------
    if current_tier == 1:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("layers", "#1E3A5F", 14)} '
                f'Tầng 1 &middot; Kiểm tra hiểu bản chất bước giải</div>',
                unsafe_allow_html=True,
            )
            st.markdown(f"#### {format_math_markdown(st.session_state['sf_tier1_question'])}")
            st.caption(
                "Hãy giải thích ngắn gọn bằng lời của bạn: điều kiện áp dụng định lý/quy tắc là gì và vì sao bước biến đổi đó hợp lệ."
            )

            t1_reasoning = st.text_area(
                "Câu trả lời giải thích (Tầng 1)",
                key=f"sf_t1_input_{session_id}",
                height=140,
                placeholder="Trình bày cơ sở toán học, điều kiện áp dụng và ý nghĩa các bước giải...",
            )

            if st.button(
                "Gửi giải thích Tầng 1",
                type="primary",
                width="stretch",
                key="btn_submit_tier1",
            ):
                if not (t1_reasoning or "").strip():
                    st.warning("Vui lòng nhập câu trả lời giải thích trước khi gửi.")
                else:
                    try:
                        with st.spinner("Đang chấm rubric Tầng 1 và sinh bài biến thể Tầng 2 bằng SymPy..."):
                            r1 = client.submit_answer(
                                session_id=session_id,
                                reasoning_text=t1_reasoning.strip(),
                            )
                        st.session_state["sf_turn_history"].append(
                            {
                                "tier": 1,
                                "question_latex": st.session_state["sf_tier1_question"],
                                "student_answer_latex": "",
                                "student_reasoning": t1_reasoning.strip(),
                                "sympy_status": r1.sympy_result.status,
                                "sympy_detail": r1.sympy_result.detail,
                                "rubric_score": r1.rubric_eval.score,
                                "reasoning_valid": r1.rubric_eval.reasoning_valid,
                                "feedback": r1.rubric_eval.feedback,
                                "injection_flagged": r1.sanitize_result.is_injection,
                                "tier3_triggered": False,
                            }
                        )
                        st.session_state["sf_current_tier"] = r1.next_tier or 2
                        st.session_state["sf_active_question_latex"] = r1.next_question_latex or ""
                        st.session_state["sf_active_variant"] = (
                            r1.next_variant.model_dump() if r1.next_variant else None
                        )
                        st.session_state["sf_ready_to_finish"] = bool(r1.ready_to_finish)
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(exc))
        return

    # ------------------------------------------------------------------
    # Active Tier 2 or Tier 3 Variant Form
    # ------------------------------------------------------------------
    is_tier3 = current_tier == 3
    variant = st.session_state.get("sf_active_variant") or {}
    variant_id = variant.get("template_id", "")
    change_type = variant.get("change_type", "")

    with st.container(border=True):
        tier_color = "#B45309" if is_tier3 else "#1E3A5F"
        tier_eyebrow = (
            f"Tầng 3 (Đào sâu xác minh) · Biến thể {variant_id}"
            if is_tier3
            else f"Tầng 2 (Kiểm tra biến thể) · Biến thể {variant_id}"
        )
        st.markdown(
            f'<div class="socra-eyebrow" style="color:{tier_color};">'
            f'{svg_icon("layers", tier_color, 14)} {html.escape(tier_eyebrow)}</div>',
            unsafe_allow_html=True,
        )

        if change_type:
            st.markdown(
                render_badge(f"Dạng biến thể: {change_type}", "#F8FAFC", "#CBD5E1", "#475569"),
                unsafe_allow_html=True,
            )

        st.markdown(format_math_markdown(st.session_state.get("sf_active_question_latex", "")))

        ans_latex = st.text_input(
            f"Đáp án cuối Tầng {current_tier} (LaTeX)",
            key=f"sf_t{current_tier}_latex_{session_id}",
            placeholder="Nhập đáp án LaTeX thuần (ví dụ: 3, \\frac{9}{2}, (2, 8), m \\neq 5, \\text{DNE})",
        )
        with st.container(border=True):
            st.caption("Xem trước đáp án LaTeX (KaTeX):")
            render_latex_preview(ans_latex)

        ans_reasoning = st.text_area(
            f"Giải thích cách làm Tầng {current_tier} (khuyến nghị nêu rõ quy tắc / tính chất đã dùng)",
            key=f"sf_t{current_tier}_reason_{session_id}",
            height=115,
            placeholder="Nêu ngắn gọn các bước biến đổi và tính chất toán học bạn áp dụng...",
        )

        btn_label = "Gửi bài làm Tầng 3" if is_tier3 else "Gửi bài làm Tầng 2"
        if st.button(
            btn_label,
            type="primary",
            width="stretch",
            key=f"btn_submit_tier{current_tier}",
        ):
            if not (ans_latex or "").strip():
                st.warning("Vui lòng nhập đáp án LaTeX trước khi gửi.")
            else:
                spinner_msg = (
                    "Đang kiểm chứng SymPy và thẩm định lập luận Tầng 3..."
                    if is_tier3
                    else "Đang kiểm chứng SymPy và thẩm định lập luận Tầng 2..."
                )
                try:
                    with st.spinner(spinner_msg):
                        resp = client.submit_answer(
                            session_id=session_id,
                            answer_latex=ans_latex.strip(),
                            reasoning_text=ans_reasoning.strip(),
                        )

                    st.session_state["sf_turn_history"].append(
                        {
                            "tier": current_tier,
                            "question_latex": st.session_state.get("sf_active_question_latex", ""),
                            "variant_id": variant_id,
                            "student_answer_latex": ans_latex.strip(),
                            "student_reasoning": ans_reasoning.strip(),
                            "sympy_status": resp.sympy_result.status,
                            "sympy_detail": resp.sympy_result.detail,
                            "rubric_score": resp.rubric_eval.score,
                            "reasoning_valid": resp.rubric_eval.reasoning_valid,
                            "feedback": resp.rubric_eval.feedback,
                            "injection_flagged": resp.sanitize_result.is_injection,
                            "tier3_triggered": resp.tier3_triggered,
                            "tier3_reason": resp.tier3_reason,
                        }
                    )

                    if resp.tier3_triggered:
                        st.session_state["sf_tier3_triggered"] = True
                        st.session_state["sf_tier3_reason"] = resp.tier3_reason

                    st.session_state["sf_ready_to_finish"] = bool(resp.ready_to_finish)

                    if resp.next_tier is not None and not resp.ready_to_finish:
                        st.session_state["sf_current_tier"] = resp.next_tier
                        st.session_state["sf_active_question_latex"] = resp.next_question_latex or ""
                        st.session_state["sf_active_variant"] = (
                            resp.next_variant.model_dump() if resp.next_variant else None
                        )
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Stage 4: Final Feedback & Weakness Summary (AC3)
# ---------------------------------------------------------------------------

def _render_stage_finished(client: SocraApiClient) -> None:
    fin: dict[str, Any] = st.session_state.get("sf_finish_response") or {}
    if not fin:
        st.warning("Chưa có dữ liệu kết quả phiên.")
        if st.button("Bắt đầu phiên mới", type="primary"):
            _reset_student_session()
            st.rerun()
        return

    breakdown: dict[str, Any] = fin.get("score_breakdown") or {}
    level: str = breakdown.get("level", "ChuaHieu")
    meta = LEVEL_META.get(level, LEVEL_META["ChuaHieu"])
    final_score = float(breakdown.get("final_score", 0.0))
    tier3_triggered = bool(breakdown.get("tier3_triggered", False))

    step_items = [
        ("Nộp bài", "done"),
        ("Tầng 1", "done"),
        ("Tầng 2", "done"),
    ]
    if tier3_triggered:
        step_items.append(("Tầng 3", "done"))
    step_items.append(("Kết quả", "done"))
    render_stepper(step_items)

    # Prominent Result Banner
    duration_s = float(fin.get("total_duration_ms", 0.0)) / 1000.0
    sla_text = (
        f"Hoàn tất trong {duration_s:.1f}s (Đạt SLA <= 600s)"
        if fin.get("within_sla_10min", True)
        else f"Thời lượng {duration_s:.1f}s (Vượt mốc 600s)"
    )
    st.markdown(
        f"""
        <div class="socra-card" style="background:{meta['bg']};border-color:{meta['border']};">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;">
                <div>
                    <div class="socra-eyebrow" style="color:{meta['text']};">
                        {svg_icon("graduation", meta['text'], 15)} Kết quả đánh giá mức độ hiểu
                    </div>
                    <h2 style="margin:0.15rem 0 0.35rem 0;color:{meta['text']};">
                        {html.escape(meta['label'])} &mdash; {final_score * 100:.0f}% ({final_score:.2f}/1.00)
                    </h2>
                    <p style="margin:0;color:{meta['text']};font-size:0.93rem;">
                        {html.escape(fin.get('summary_feedback') or meta['desc'])}
                    </p>
                </div>
                <div style="text-align:right;">
                    {render_level_badge(level)}
                    <div style="font-size:0.8rem;color:{meta['text']};margin-top:6px;">
                        {html.escape(sla_text)}
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Score Breakdown KPIs
    weights: dict[str, float] = breakdown.get("weights") or {}
    cols = st.columns(4 if tier3_triggered else 3, gap="medium")
    with cols[0]:
        w1 = int(round(weights.get("tier1", 0.4) * 100))
        render_kpi_card(
            "Điểm Tầng 1",
            f"{float(breakdown.get('tier1_score', 0.0)) * 100:.0f}%",
            f"Trọng số {w1}% · Giải thích bản chất",
            "#1E3A5F",
        )
    with cols[1]:
        w2 = int(round(weights.get("tier2", 0.6) * 100))
        render_kpi_card(
            "Điểm Tầng 2",
            f"{float(breakdown.get('tier2_score', 0.0)) * 100:.0f}%",
            f"Trọng số {w2}% · Biến thể SymPy",
            "#1E3A5F",
        )
    if tier3_triggered:
        with cols[2]:
            w3 = int(round(weights.get("tier3", 0.4) * 100))
            t3_val = breakdown.get("tier3_score")
            render_kpi_card(
                "Điểm Tầng 3",
                f"{float(t3_val or 0.0) * 100:.0f}%",
                f"Trọng số {w3}% · Đào sâu xác minh",
                "#B45309",
            )
        final_col = cols[3]
    else:
        final_col = cols[2]

    with final_col:
        render_kpi_card(
            "Điểm tổng hợp",
            f"{final_score:.2f} / 1.00",
            f"Phiên {fin.get('session_id', '')}",
            meta["text"],
        )

    st.markdown("")

    # Weakness Analysis & Study Guidance
    with st.container(border=True):
        st.markdown(
            f'<div class="socra-eyebrow">{svg_icon("clipboard", "#1E3A5F", 14)} '
            f'Phân tích chỗ chưa vững & Khuyến nghị ôn tập</div>',
            unsafe_allow_html=True,
        )
        weaknesses: list[str] = []
        for flag in breakdown.get("contradiction_flags") or []:
            weaknesses.append(humanize_flag(flag))

        for t in st.session_state.get("sf_turn_history", []):
            tier_no = t["tier"]
            if tier_no == 1 and int(t.get("rubric_score") or 0) < 2:
                weaknesses.append(f"**Tầng 1 (Giải thích):** {t.get('feedback') or 'Cần nêu đầy đủ điều kiện áp dụng định lý/quy tắc.'}")
            if tier_no in (2, 3):
                if t.get("sympy_status") == "wrong":
                    weaknesses.append(
                        f"**Tầng {tier_no} (Đáp án biến thể chưa đúng):** {t.get('feedback') or t.get('sympy_detail')}"
                    )
                elif t.get("sympy_status") == "parse_error":
                    weaknesses.append(
                        f"**Tầng {tier_no} (Lỗi cú pháp LaTeX):** Biểu thức chưa được SymPy đọc hợp lệ ({t.get('sympy_detail')})."
                    )
                elif t.get("reasoning_valid") is False:
                    weaknesses.append(
                        f"**Tầng {tier_no} (Lập luận chưa vững):** {t.get('feedback') or 'Phát hiện lỗi bản chất trong bước giải thích.'}"
                    )

        if int(fin.get("injection_count") or 0) > 0:
            weaknesses.append(
                f"**Cảnh báo bảo mật:** Ghi nhận {fin['injection_count']} lượt có nội dung nghi ngờ chèn lệnh (Prompt Injection)."
            )

        if weaknesses:
            for item in dict.fromkeys(weaknesses):
                st.markdown(f"- {item}")
        else:
            st.success(
                "Không phát hiện lỗ hổng lập luận hay sai sót tính toán nào trong phiên này. "
                "Bạn đã nắm chắc bản chất bài toán và áp dụng chính xác sang bài biến thể."
            )

        if breakdown.get("explanation"):
            st.caption(f"Công thức tính điểm: `{breakdown['explanation']}`")

    with st.expander("Xem lại toàn bộ diễn biến phiên hỏi-đáp", expanded=False):
        st.markdown("**Đề bài gốc:**")
        st.markdown(format_math_markdown(st.session_state.get("sf_problem_prompt_latex", "")))
        for completed_turn in st.session_state.get("sf_turn_history", []):
            _render_completed_turn_card(completed_turn)

    if st.button("Làm bài toán mới", type="primary", width="stretch", key="btn_new_student_session"):
        _reset_student_session(keep_identity=True)
        st.rerun()


# ---------------------------------------------------------------------------
# Entrypoint called from `src/ui/app.py`
# ---------------------------------------------------------------------------

def render_student_flow(client: SocraApiClient) -> None:
    """Render the complete Student Flow inside the Socra Streamlit application."""
    _init_student_state()

    render_page_header(
        eyebrow="Cổng Sinh viên · Vấn đáp toán học 3 tầng",
        title="Nộp bài & Kiểm tra hiểu sâu",
        subtitle="Chọn bài Giải tích 1 hoặc Đại số, nộp đáp án LaTeX hoặc ảnh viết tay, và hoàn tất phiên vấn đáp trong tối đa 10 phút.",
        icon="graduation",
    )

    stage = st.session_state["sf_stage"]
    if stage == "select_submit":
        _render_stage_select_submit(client)
    elif stage == "ocr_confirm":
        _render_stage_ocr_confirm(client)
    elif stage == "exam":
        _render_stage_exam(client)
    elif stage == "finished":
        _render_stage_finished(client)
    else:
        _reset_student_session()
        _render_stage_select_submit(client)


if __name__ == "__main__":  # pragma: no cover - direct run safety
    from src.ui.styles import inject_academic_css

    st.set_page_config(page_title="Socra — Sinh viên", layout="wide")
    inject_academic_css()
    render_student_flow(SocraApiClient())
