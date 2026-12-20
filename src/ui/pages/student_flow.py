"""Student end-to-end oral examination flow for Socra (Goi 5).

Stages:
1. select_submit  -> Choose subject & problem (16 real Goi 1 problems), submit LaTeX or handwritten photo
2. ocr_confirm    -> Compare the OCR reading with the photo, fix it & confirm before Tier 1
3. exam           -> 3-Tier oral exam (Tier 1 -> Tier 2 -> Tier 3 if triggered) with <= 600s timer
4. finished       -> Final understanding level, weighted score breakdown, and weakness feedback

All backend & OCR calls go strictly through `SocraApiClient`.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from src.ui.api_client import DuplicateTurnError, SocraApiClient
from src.ui.styles import (
    DIFFICULTY_LABELS,
    SUBJECT_LABELS,
    TIER_LABELS,
    TOPIC_LABELS,
    chip,
    chip_row,
    format_duration,
    format_math_markdown,
    format_percent,
    humanize_flag,
    icon_html,
    inline_math,
    level_of,
    level_scale_html,
    plain_markdown,
    quote_markdown,
    render_latex_preview,
    render_live_countdown,
    render_notice,
    render_page_header,
    sanitize_error_message,
    score_table_html,
    scroll_to_top,
    steps_html,
    student_feedback,
    sympy_chip,
)

SLA_SECONDS = 600

# Rubric score (0-2) -> notice tone
_RUBRIC_TONES = {2: "hieu", 1: "chuachac", 0: "chuahieu"}

# Flags that explain why Tier 3 was asked, or repeat what a tier's own line says:
# nothing to revise, so the results page leaves them out.
_NOT_A_WEAKNESS = {"PRELIMINARY_CHUA_CHAC", "TIER2_SYMPY_PARSE_ERROR", "TIER2_PROMPT_INJECTION"}

_ANSWER_HINTS = {
    "calculus": "Chỉ gõ kết quả, không gõ f'(x) = ở đầu.",
    "algebra": "Chỉ gõ kết quả, không gõ det(A) = ở đầu.",
}

# Examples deliberately differ from every answer in the problem bank.
_LATEX_HINTS: dict[str, list[tuple[str, str]]] = {
    "calculus": [
        ("Phân số", r"\frac{3}{4}"),
        ("Số mũ", r"e^{5x}"),
        ("Căn bậc hai", r"\sqrt{7}"),
        ("Logarit tự nhiên", r"3\ln 5"),
        ("Họ nguyên hàm", r"x^{4} + C"),
        ("Vô cùng", r"+\infty"),
        ("Giới hạn không tồn tại", r"\text{DNE}"),
    ],
    "algebra": [
        ("Phân số", r"\frac{3}{4}"),
        ("Điều kiện tham số", r"k \neq 7"),
        ("Bộ nghiệm, tọa độ", r"(4, 0, -9)"),
        ("Ma trận", r"\begin{pmatrix} 1 & 0 \\ 6 & 1 \end{pmatrix}"),
        ("Tập vectơ cơ sở", r"\{(1, 0, 8), (0, 1, 8)\}"),
    ],
}


# ---------------------------------------------------------------------------
# Session state management (isolated under `sf_` prefix)
# ---------------------------------------------------------------------------

def _init_student_state() -> None:
    defaults: dict[str, Any] = {
        "sf_stage": "select_submit",  # select_submit | ocr_confirm | exam | finished
        "sf_user_id": "sv_001",
        "sf_owner_user_id": None,
        "sf_class_id": None,
        "sf_subject": "calculus",
        "sf_problem_id": None,
        "sf_problem_topic": "",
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
        "sf_turn_history": [],        # list of completed turns, see _submit_turn
        "sf_finish_response": None,   # dict from FinishSessionResponse.model_dump()
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _reset_student_session(keep_identity: bool = True) -> None:
    user_id = st.session_state.get("sf_user_id", "sv_001") if keep_identity else "sv_001"
    owner_uid = st.session_state.get("sf_owner_user_id") if keep_identity else None
    class_id = st.session_state.get("sf_class_id") if keep_identity else None
    subject = st.session_state.get("sf_subject", "calculus") if keep_identity else "calculus"
    for key in list(st.session_state.keys()):
        if key.startswith("sf_"):
            del st.session_state[key]
    _init_student_state()
    st.session_state["sf_user_id"] = user_id
    st.session_state["sf_owner_user_id"] = owner_uid
    st.session_state["sf_class_id"] = class_id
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


def _start_exam_session(
    client: SocraApiClient,
    user_id: str,
    problem: dict[str, Any],
    submitted_answer_latex: str,
    submitted_reasoning: str,
    image_path: Optional[str] = None,
    precomputed_ocr: Optional[dict[str, Any]] = None,
    current_user: Optional[dict[str, Any]] = None,
    class_id: Optional[str] = None,
) -> None:
    """Call Backend `start_session` via `SocraApiClient` and move into Tier 1."""
    clean_uid = (
        str(current_user["user_id"]).strip()
        if current_user is not None and current_user.get("user_id")
        else ((user_id or "").strip() or "sv_001")
    )
    with st.spinner("Đang lưu bài nộp và chuẩn bị câu hỏi Tầng 1..."):
        resp = client.start_session(
            user_id=clean_uid,
            problem_id=problem["problem_id"],
            subject=problem["subject"],
            image_path=image_path,
            precomputed_ocr=precomputed_ocr,
            submitted_answer_latex=submitted_answer_latex.strip(),
            submitted_reasoning=submitted_reasoning.strip(),
            student_code=clean_uid,
            class_id=class_id,
            actor=current_user,
        )

    st.session_state["sf_session_id"] = resp.session_id
    st.session_state["sf_started_at"] = resp.started_at
    st.session_state["sf_problem_id"] = resp.problem_id
    st.session_state["sf_problem_topic"] = problem.get("topic", "")
    st.session_state["sf_subject"] = resp.subject
    st.session_state["sf_problem_prompt_latex"] = resp.problem_prompt_latex
    st.session_state["sf_submission_mode"] = resp.submission_mode
    st.session_state["sf_submitted_latex"] = submitted_answer_latex.strip()
    st.session_state["sf_initial_sympy"] = (
        resp.initial_sympy_result.model_dump() if resp.initial_sympy_result else None
    )
    # Advice about reading the photo was for the previous page; only new warnings go on.
    photo_flags = (precomputed_ocr or {}).get("error_flags") or []
    st.session_state["sf_start_warnings"] = [w for w in resp.sanitization_warnings if w not in photo_flags]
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
# Shared pieces
# ---------------------------------------------------------------------------

def _feedback_slot() -> DeltaGenerator:
    """Place for the spinner, warning or error of a click, right above its button.

    Under the button it would fall off a 768px-high screen and the click would look dead.
    """
    return st.container()


def _flow_steps(current: str) -> list[tuple[str, str]]:
    """Step circles before the exam. Checking the photo is a step only on the photo route."""
    if current == "ocr_confirm":
        return [("Nộp bài", "done"), ("Kiểm tra", "active"), ("Vấn đáp", "pending"), ("Kết quả", "pending")]
    return [("Nộp bài", "active"), ("Vấn đáp", "pending"), ("Kết quả", "pending")]


def _render_statement(prompt_latex: str, key: str) -> None:
    with st.container(key=f"sc_statement_{key}"):
        st.markdown(format_math_markdown(prompt_latex))


def _render_answer_field(label: str, key: str, hint: str, value: Optional[str] = None) -> str:
    """Formula input on the left, what the app understood on the right."""
    col_in, col_out = st.columns(2, gap="medium")
    with col_in:
        options = {} if value is None else {"value": value}
        latex = st.text_input(label, key=key, placeholder=r"Ví dụ: \frac{3}{4}", **options)
        st.caption(hint)
    with col_out:
        st.html('<p class="sc-fieldlabel">Công thức sẽ hiện như sau</p>')
        render_latex_preview(latex, key=key)
    return latex or ""


def _render_latex_hints(subject: str) -> None:
    with st.expander("Cách gõ các công thức thường gặp"):
        rows = "\n".join(
            f"| {name} | `{code}` | ${code}$ |" for name, code in _LATEX_HINTS.get(subject, [])
        )
        st.markdown(f"| Cần viết | Gõ | Hiện ra |\n| --- | --- | --- |\n{rows}")


# ---------------------------------------------------------------------------
# Stage 1: Problem Selection & Submission (LaTeX or Handwritten Image)
# ---------------------------------------------------------------------------

def _render_student_classes_strip(
    enrolled_classes: list[dict[str, Any]],
    active_subject: str,
) -> Optional[str]:
    """Show course classes the authenticated student is enrolled in and return matched class_id."""
    if not enrolled_classes:
        st.caption("Bạn chưa được ghi danh vào lớp học phần nào. Bạn vẫn có thể luyện tập ngân hàng đề chung.")
        return None

    cards = []
    matched_class_id: Optional[str] = None
    for cls in enrolled_classes:
        subj_label = SUBJECT_LABELS.get(str(cls.get("subject") or ""), str(cls.get("subject") or ""))
        is_match = cls.get("subject") == active_subject
        if is_match and matched_class_id is None:
            matched_class_id = str(cls["class_id"])
        active_cls = " is-active" if is_match else ""
        cards.append(
            f'<div class="sc-class-card{active_cls}">'
            f'<div class="sc-class-code">{html.escape(str(cls.get("class_code", "")))}</div>'
            f'<div class="sc-class-name">{html.escape(str(cls.get("class_name", "")))}</div>'
            f'<div class="sc-class-meta">{html.escape(subj_label)} · '
            f'GV: {html.escape(str(cls.get("teacher_name") or cls.get("teacher_id") or ""))}</div>'
            "</div>"
        )
    st.html(
        '<div class="sc-class-strip">'
        '<p class="sc-subhead">Lớp học phần của bạn</p>'
        f'<div class="sc-class-grid">{"".join(cards)}</div>'
        "</div>"
    )
    return matched_class_id or str(enrolled_classes[0]["class_id"])


def _render_student_history(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    """Show the authenticated student's own completed oral sessions persisted in SQLite."""
    sessions = client.list_student_sessions(
        user_id=str(current_user["user_id"]),
        actor=current_user,
        limit=10,
    )
    completed = [s for s in sessions if s.get("status") == "completed"]
    if not completed:
        return

    st.divider()
    st.html(
        f'<div class="sc-titleline"><h2>Bài vấn đáp đã hoàn tất của bạn</h2>'
        f"<span>{len(completed)} phiên đã lưu trên SQLite</span></div>"
    )
    rows_html = []
    for item in completed:
        level_code = str(item.get("understanding_level") or "ChuaHieu")
        meta = level_of(level_code)
        if item.get("teacher_score_10") is not None:
            score_text = f"{round(float(item['teacher_score_10']), 1):g}/10 (GV chốt)"
        else:
            score_text = format_percent(item.get("final_score"))
        topic_name = TOPIC_LABELS.get(str(item.get("topic") or ""), str(item.get("topic") or ""))
        rows_html.append(
            "<tr>"
            f"<td><strong>{html.escape(str(item.get('problem_id', '')))}</strong></td>"
            f"<td>{html.escape(topic_name)}</td>"
            f"<td>{chip(meta.label, meta.tone)}</td>"
            f'<td class="num">{html.escape(score_text)}</td>'
            f"<td><code>{html.escape(str(item.get('session_id', '')))}</code></td>"
            "</tr>"
        )
    st.html(
        '<table class="sc-meters"><thead><tr>'
        '<th scope="col">Mã đề</th><th scope="col">Chủ đề</th>'
        '<th scope="col">Mức độ</th><th scope="col" class="num">Điểm</th>'
        '<th scope="col">Mã phiên</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )


def _render_stage_select_submit(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    render_page_header(
        "Chọn đề và nộp bài",
        "Nộp đáp án trước, rồi trả lời hai đến ba câu hỏi về chính bài đó trong 10 phút.",
        _flow_steps("select_submit"),
    )

    subjects = list(SUBJECT_LABELS)
    with st.container(key="sc_toolbar", horizontal=True, vertical_alignment="bottom"):
        with st.container(key="sc_tabs_subject", width="content"):
            subject = st.radio(
                "Môn học",
                options=subjects,
                index=subjects.index(st.session_state["sf_subject"]),
                format_func=SUBJECT_LABELS.__getitem__,
                horizontal=True,
                label_visibility="collapsed",
                key="sf_subject_tabs",
            )
        with st.container(key="sc_student_id", width="content"):
            if current_user is not None:
                user_id = str(current_user["user_id"])
                full_name = (current_user.get("full_name") or "").strip()
                class_name = (current_user.get("class_name") or "").strip()
                st.html(
                    '<div class="sc-id-locked">'
                    f'{icon_html("lock", "var(--sc-blue)", 15)}'
                    f"<span>Mã SV: <strong>{html.escape(user_id)}</strong></span>"
                    "</div>"
                )
                meta = " · ".join(filter(None, [full_name, class_name]))
                if meta:
                    st.caption(f"Đã ghi danh: {meta}")
            else:
                user_id = st.text_input(
                    "Mã sinh viên",
                    value=st.session_state["sf_user_id"],
                    placeholder="Ví dụ: 20240001",
                    key="sf_user_id_input",
                )
                registered = client.get_student(user_id) if (user_id or "").strip() else None
                if registered and (registered.get("full_name") or registered.get("class_name")):
                    meta = " · ".join(filter(None, [registered.get("full_name"), registered.get("class_name")]))
                    st.caption(f"Đã ghi danh: {meta}")
    st.session_state["sf_subject"] = subject
    st.session_state["sf_user_id"] = user_id

    if current_user is not None:
        enrolled_classes = client.list_student_classes(user_id, actor=current_user)
        st.session_state["sf_class_id"] = _render_student_classes_strip(enrolled_classes, subject)

    problems = {p["problem_id"]: p for p in client.list_problems(subject=subject, actor=current_user)}
    if not problems:
        st.error("Chưa có đề nào trong cơ sở dữ liệu. Kiểm tra thư mục `data/problems/` rồi tải lại trang.")
        return

    col_list, col_work = st.columns([1, 2.2], gap="large")
    with col_list, st.container(key="sc_options"):
        ids = list(problems)
        previous = st.session_state.get("sf_problem_id")
        selected_pid = st.radio(
            f"Chọn một trong {len(ids)} đề",
            options=ids,
            index=ids.index(previous) if previous in ids else 0,
            format_func=lambda pid: f"**{pid}**  {TOPIC_LABELS.get(problems[pid]['topic'], '')}",
            captions=[
                (
                    f"{DIFFICULTY_LABELS.get(p['difficulty'], '')} · Bắt buộc"
                    if p.get("is_mandatory")
                    else DIFFICULTY_LABELS.get(p["difficulty"], "")
                )
                for p in problems.values()
            ],
            key=f"sf_problem_list_{subject}",
        )
    st.session_state["sf_problem_id"] = selected_pid
    problem = problems[selected_pid]

    with col_work:
        with st.container(key="sc_read_problem"):
            badge = chip("Bắt buộc hỏi", "blue", "check") if problem.get("is_mandatory") else ""
            st.html(
                f'<div class="sc-titleline"><h2>Đề bài {html.escape(selected_pid)}</h2>'
                f"<span>{html.escape(TOPIC_LABELS.get(problem['topic'], ''))}</span></div>"
                + (chip_row([badge]) if badge else "")
            )
            _render_statement(problem["prompt_latex"], "pick")

        tab_latex, tab_photo = st.tabs(["Nhập đáp án LaTeX", "Tải ảnh viết tay"])
        with tab_latex:
            _render_latex_submission(client, user_id, problem, current_user=current_user)
        with tab_photo:
            _render_photo_submission(client, user_id, subject)

    if current_user is not None:
        _render_student_history(client, current_user)


def _render_latex_submission(
    client: SocraApiClient,
    user_id: str,
    problem: dict[str, Any],
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    latex_input = _render_answer_field(
        "Đáp án cuối",
        key="sf_direct_latex_input",
        hint=_ANSWER_HINTS[problem["subject"]],
    )
    reasoning_input = st.text_area(
        "Cách làm (không bắt buộc)",
        key="sf_direct_reasoning_input",
        height=120,
        placeholder="Tóm tắt các bước bạn đã làm.",
    )
    _render_latex_hints(problem["subject"])

    feedback = _feedback_slot()
    with st.container(key="sc_actions_text", horizontal=True):
        st.html('<p class="sc-note">Đồng hồ 10 phút chạy ngay khi bạn bấm nút này.</p>')
        start = st.button("Bắt đầu vấn đáp", type="primary", key="btn_start_text_session")

    if not start:
        return
    with feedback:
        if not (user_id or "").strip():
            st.warning("Nhập mã sinh viên trước khi bắt đầu.")
        elif not latex_input.strip():
            st.warning("Nhập đáp án cuối trước khi bắt đầu.")
        else:
            try:
                _start_exam_session(
                    client=client,
                    user_id=user_id,
                    problem=problem,
                    submitted_answer_latex=latex_input,
                    submitted_reasoning=reasoning_input or "",
                    current_user=current_user,
                    class_id=st.session_state.get("sf_class_id"),
                )
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


def _render_photo_submission(client: SocraApiClient, user_id: str, subject: str) -> None:
    if not client.get_runtime_status()["ocr_api_ready"]:
        render_notice(
            "ocr_key",
            "chuachac",
            "Chưa có API key để đọc ảnh.",
            "Ảnh vẫn được lưu làm minh chứng, nhưng bạn sẽ phải tự gõ đáp án ở bước sau.",
        )

    uploaded = st.file_uploader(
        "Ảnh bài làm (JPG hoặc PNG)",
        type=["jpg", "jpeg", "png"],
        key="sf_ocr_uploader",
    )

    sample: Optional[Path] = None
    samples = {p.name: p for p in client.list_sample_images(subject=subject)}
    if samples:
        choice = st.selectbox(
            "Hoặc dùng ảnh mẫu có sẵn",
            options=["", *samples],
            format_func=lambda name: name or "Không dùng ảnh mẫu",
            key="sf_sample_image_select",
        )
        sample = samples.get(choice)

    preview = uploaded or (str(sample) if sample else None)
    if preview is not None:
        with st.container(key="sc_photo"):
            st.image(preview, width="stretch")

    feedback = _feedback_slot()
    with st.container(key="sc_actions_photo", horizontal=True):
        st.html('<p class="sc-note">Bạn sẽ xem lại và sửa bản máy đọc trước khi vào vấn đáp.</p>')
        read = st.button("Đọc ảnh", type="primary", key="btn_run_ocr")

    if not read:
        return
    with feedback:
        if not (user_id or "").strip():
            st.warning("Nhập mã sinh viên trước khi đọc ảnh.")
        elif uploaded is None and sample is None:
            st.warning("Chọn một ảnh bài làm, hoặc dùng ảnh mẫu, trước khi đọc.")
        else:
            try:
                with st.spinner("Đang đọc ảnh, thường mất 5 đến 15 giây..."):
                    if uploaded is not None:
                        ocr_res, saved_path = client.run_ocr_from_bytes(
                            image_bytes=uploaded.getvalue(),
                            filename=uploaded.name,
                            subject=subject,
                        )
                    else:
                        saved_path = sample
                        ocr_res = client.run_ocr_preview(image_path=sample, subject=subject)

                st.session_state["sf_ocr_result"] = ocr_res.model_dump()
                st.session_state["sf_ocr_image_path"] = str(saved_path)
                st.session_state["sf_ocr_edit_latex"] = ocr_res.final_answer_latex or ""
                st.session_state["sf_ocr_edit_steps"] = "\n".join(
                    f"Bước {s.step_no}: {s.text} {s.latex}".strip() for s in ocr_res.steps
                )
                st.session_state["sf_stage"] = "ocr_confirm"
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Stage 2: OCR Review & Manual Confirmation
# ---------------------------------------------------------------------------

def _render_stage_ocr_confirm(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    render_page_header(
        "Kiểm tra bản máy đọc",
        "So với ảnh và sửa những chỗ sai. Phần bạn xác nhận ở đây là bài nộp chính thức.",
        _flow_steps("ocr_confirm"),
    )

    problem = client.get_problem(st.session_state["sf_problem_id"])
    if problem is None:
        st.error("Không tìm thấy đề đã chọn. Hãy chọn lại đề.")
        if st.button("Chọn lại đề"):
            _reset_student_session()
            st.rerun()
        return

    ocr: dict[str, Any] = st.session_state.get("sf_ocr_result") or {}
    read_answer = bool((ocr.get("final_answer_latex") or "").strip())
    flags = [f for f in ocr.get("error_flags") or [] if f != "SYMPY_UNPARSEABLE"]
    if read_answer and (ocr.get("sympy_unparseable") or "SYMPY_UNPARSEABLE" in (ocr.get("error_flags") or [])):
        flags.append("SYMPY_UNPARSEABLE")

    if flags or ocr.get("needs_manual_confirm"):
        reasons = [humanize_flag(f) for f in flags] or ["Máy đọc chưa chắc chắn ở vài chỗ."]
        st.warning("**Cần bạn kiểm tra trước khi vào vấn đáp**\n\n" + "\n".join(f"- {r}" for r in reasons))
    else:
        st.success("Máy đọc rõ bài này. Bạn xem lại một lượt rồi xác nhận.")

    col_read, col_write = st.columns([1, 1.25], gap="large")
    with col_read, st.container(key="sc_read_photo"):
        st.html(
            f'<div class="sc-titleline"><h2>Đề bài {html.escape(problem["problem_id"])}</h2>'
            f"<span>{html.escape(TOPIC_LABELS.get(problem['topic'], ''))}</span></div>"
        )
        _render_statement(problem["prompt_latex"], "confirm")
        image_path = st.session_state.get("sf_ocr_image_path")
        if image_path and Path(image_path).exists():
            st.image(image_path, width="stretch")
        else:
            st.caption("Không mở được ảnh xem trước.")

    with col_write:
        _render_ocr_steps(ocr.get("steps") or [])

        st.html("<h2>Bài nộp của bạn</h2>")
        edited_latex = _render_answer_field(
            "Đáp án cuối",
            key="sf_ocr_confirm_latex_box",
            hint="Sửa lại nếu máy đọc nhầm ký hiệu." if read_answer else _ANSWER_HINTS[problem["subject"]],
            value=st.session_state["sf_ocr_edit_latex"],
        )
        edited_steps = st.text_area(
            "Các bước làm",
            value=st.session_state["sf_ocr_edit_steps"],
            height=160,
            key="sf_ocr_confirm_steps_box",
        )
        st.session_state["sf_ocr_edit_latex"] = edited_latex
        st.session_state["sf_ocr_edit_steps"] = edited_steps
        _render_latex_hints(problem["subject"])

        feedback = _feedback_slot()
        with st.container(key="sc_actions_confirm", horizontal=True):
            back = st.button("Chọn ảnh khác", key="btn_back_from_ocr")
            confirm = st.button("Xác nhận và bắt đầu", type="primary", key="btn_confirm_ocr_start")
        st.html('<p class="sc-note">Đồng hồ 10 phút chạy ngay khi bạn xác nhận.</p>')

        if back:
            st.session_state["sf_stage"] = "select_submit"
            st.rerun()
        if not confirm:
            return
        with feedback:
            if not edited_latex.strip():
                # Sent empty, the backend would fall back to the reading the student just deleted.
                st.warning("Nhập đáp án cuối trước khi bắt đầu.")
                return
            try:
                _start_exam_session(
                    client=client,
                    user_id=st.session_state["sf_user_id"],
                    problem=problem,
                    submitted_answer_latex=edited_latex,
                    submitted_reasoning=edited_steps or "",
                    image_path=image_path,
                    precomputed_ocr=ocr,
                    current_user=current_user,
                    class_id=st.session_state.get("sf_class_id"),
                )
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


def _render_ocr_steps(steps: list[dict[str, Any]]) -> None:
    st.html("<h2>Máy đọc được</h2>")
    if not steps:
        st.markdown("Chưa đọc được bước nào từ ảnh. Bạn tự gõ đáp án và các bước làm ở phần dưới.")
        return
    for idx, step in enumerate(steps, start=1):
        number = step.get("step_no", "?")
        safe_number = re.sub(r"[^A-Za-z0-9_-]+", "_", str(number)).strip("_") or str(idx)
        confidence = float(step.get("confidence", 0.0))
        sure = confidence >= 0.85
        verdict = "Đọc rõ" if sure else "Nên kiểm tra lại"
        line = [plain_markdown(step.get("text") or ""), inline_math(step.get("latex") or "")]
        with st.container(key=f"sc_step_{safe_number}_{idx}"):
            st.html(
                f'<div class="sc-titleline"><p class="sc-subhead">Bước {html.escape(str(number))}</p>'
                f"{chip(f'{verdict}, {confidence * 100:.0f}%', 'hieu' if sure else 'chuachac')}</div>"
            )
            st.markdown("&ensp;".join(filter(None, line)))


# ---------------------------------------------------------------------------
# Stage 3: 3-Tier Oral Examination with Live <= 600s Countdown
# ---------------------------------------------------------------------------

def _sync_student_state_from_db(client: SocraApiClient, session_id: str) -> None:
    """Rehydrate student exam state from SQLite after a duplicate-submit guard triggers."""
    evidence = client.get_session_evidence(session_id)
    if not evidence:
        return
    session = evidence.get("session") or {}
    turns = evidence.get("turns") or []
    student_turns = [t for t in turns if t.get("role") == "student"]
    rebuilt: list[dict[str, Any]] = []
    for t in student_turns:
        t_no = int(t["tier"])
        rebuilt.append(
            {
                "tier": t_no,
                "question_latex": t.get("prompt_text") or "",
                "variant_id": t.get("variant_id") or "",
                "expected_answer_latex": t.get("expected_answer_latex") or "",
                "student_answer_latex": t.get("student_answer_latex") or "",
                "student_reasoning": t.get("student_reasoning") or "",
                "sympy_status": t.get("sympy_status") or "skipped",
                "sympy_detail": t.get("sympy_detail") or "",
                "rubric_score": int(t.get("rubric_score") or 0),
                "reasoning_valid": bool(t.get("reasoning_valid")),
                "feedback": t.get("llm_feedback") or "",
                "grader_source": "db_sync",
                "api_fallback": False,
                "injection_flagged": bool(t.get("injection_flagged")),
                "tier3_triggered": bool(session.get("tier3_triggered")) if t_no == 2 else False,
                "tier3_reason": session.get("tier3_reason") if t_no == 2 else None,
                "next_tier": int(session.get("current_tier") or t_no),
                "next_question_latex": (session.get("active_variant") or {}).get("prompt_latex", ""),
                "next_variant": session.get("active_variant"),
                "ready_to_finish": bool(session.get("ready_to_finish")),
            }
        )
    st.session_state["sf_turn_history"] = rebuilt
    st.session_state["sf_current_tier"] = int(session.get("current_tier") or 1)
    st.session_state["sf_tier3_triggered"] = bool(session.get("tier3_triggered"))
    st.session_state["sf_tier3_reason"] = session.get("tier3_reason")
    st.session_state["sf_ready_to_finish"] = bool(session.get("ready_to_finish"))
    active_variant = session.get("active_variant")
    st.session_state["sf_active_variant"] = active_variant
    if active_variant:
        st.session_state["sf_active_question_latex"] = active_variant.get("prompt_latex", "")


def _submit_turn(client: SocraApiClient, answer_latex: str, reasoning: str, spinner: str) -> None:
    """Send the active tier's answer and record the outcome in one step.

    A second click reruns the script and cuts this run at its next Streamlit
    call, which includes writing to `st.session_state`. The history list is
    therefore fetched first and appended to straight after the backend returns,
    so a saved turn is never lost and the next run moves on from it.
    """
    tier = int(st.session_state["sf_current_tier"])
    question = st.session_state["sf_active_question_latex"]
    variant = st.session_state.get("sf_active_variant") or {}
    session_id = st.session_state["sf_session_id"]
    history: list[dict[str, Any]] = st.session_state["sf_turn_history"]

    # Double-submit guard (UI layer): skip if this tier is already recorded locally.
    if any(int(t["tier"]) == tier for t in history):
        st.rerun()
        return

    try:
        with st.spinner(spinner):
            resp = client.submit_answer(
                session_id=session_id,
                answer_latex=answer_latex.strip(),
                reasoning_text=reasoning.strip(),
                expected_tier=tier,
            )
            is_live_fallback = (
                not client.get_runtime_status()["is_mock"]
                and resp.rubric_eval.grader_source != "llm"
                and not resp.sanitize_result.blocked
            )
            history.append(
                {
                    "tier": tier,
                    "question_latex": question,
                    "variant_id": variant.get("template_id", ""),
                    "expected_answer_latex": variant.get("expected_answer_latex", ""),
                    "student_answer_latex": answer_latex.strip(),
                    "student_reasoning": reasoning.strip(),
                    "sympy_status": resp.sympy_result.status,
                    "sympy_detail": resp.sympy_result.detail,
                    "rubric_score": resp.rubric_eval.score,
                    "reasoning_valid": resp.rubric_eval.reasoning_valid,
                    "feedback": resp.rubric_eval.feedback,
                    "grader_source": resp.rubric_eval.grader_source,
                    "api_fallback": is_live_fallback,
                    "injection_flagged": resp.sanitize_result.is_injection,
                    "tier3_triggered": resp.tier3_triggered,
                    "tier3_reason": resp.tier3_reason,
                    "next_tier": resp.next_tier,
                    "next_question_latex": resp.next_question_latex or "",
                    "next_variant": resp.next_variant.model_dump() if resp.next_variant else None,
                    "ready_to_finish": bool(resp.ready_to_finish),
                }
            )
    except DuplicateTurnError:
        _sync_student_state_from_db(client, session_id)
        st.rerun()
        return
    except Exception as exc:
        st.error(sanitize_error_message(exc))
        return
    st.rerun()


def _advance_from_history() -> None:
    """Set the active tier, question and lock from the last recorded turn."""
    history: list[dict[str, Any]] = st.session_state["sf_turn_history"]
    if not history:
        return
    last = history[-1]
    if last["tier3_triggered"]:
        st.session_state["sf_tier3_triggered"] = True
        st.session_state["sf_tier3_reason"] = last["tier3_reason"]
    st.session_state["sf_ready_to_finish"] = last["ready_to_finish"]
    if not last["ready_to_finish"]:
        st.session_state["sf_current_tier"] = last["next_tier"] or last["tier"] + 1
        st.session_state["sf_active_question_latex"] = last["next_question_latex"]
        st.session_state["sf_active_variant"] = last["next_variant"]


def _lock_when_time_is_up(remaining_s: int) -> None:
    """Rerun the page just after 0:00 so the form locks without waiting for a click."""

    @st.fragment(run_every=remaining_s + 1)
    def check() -> None:
        if _remaining_sla_seconds(st.session_state.get("sf_started_at")) <= 0:
            st.rerun()

    check()


def _render_stage_exam(client: SocraApiClient) -> None:
    _advance_from_history()
    current_tier = int(st.session_state["sf_current_tier"])
    ready_to_finish = bool(st.session_state["sf_ready_to_finish"])
    remaining_s = _remaining_sla_seconds(st.session_state.get("sf_started_at"))
    locked = ready_to_finish or remaining_s <= 0

    _render_exam_bar(current_tier, ready_to_finish, locked)

    with st.container(key="sc_exam_body"):
        col_main, col_aside = st.columns([1.75, 1], gap="large")
        with col_aside:
            _render_reference_aside()
        with col_main:
            if locked:
                _render_locked(client, finished=ready_to_finish)
            elif current_tier == 1:
                _render_tier1_form(client)
            else:
                _render_variant_form(client, current_tier)

    if not locked:
        _lock_when_time_is_up(remaining_s)


def _render_exam_bar(current_tier: int, ready_to_finish: bool, locked: bool) -> None:
    """Sticky bar: which problem, which tier, how much time."""
    # Tier 3 appears only after the backend has triggered it.
    tiers = [1, 2, 3] if st.session_state["sf_tier3_triggered"] else [1, 2]
    steps = [
        (
            f"Tầng {t}",
            "done" if t < current_tier or ready_to_finish else "active" if t == current_tier else "pending",
        )
        for t in tiers
    ]
    topic = TOPIC_LABELS.get(st.session_state.get("sf_problem_topic", ""), "")
    subject = SUBJECT_LABELS.get(st.session_state["sf_subject"], "")
    with st.container(key="sc_exambar", horizontal=True, vertical_alignment="center"):
        st.html(
            f'<div class="sc-exambar"><h1>{html.escape(st.session_state["sf_problem_id"])}'
            f"<small>{html.escape(', '.join(filter(None, [topic, subject])))}</small></h1>"
            f"{steps_html(steps, 'Các tầng vấn đáp')}</div>"
        )
        render_live_countdown(
            started_at_iso=st.session_state.get("sf_started_at") or "",
            total_seconds=SLA_SECONDS,
            stopped=locked,
        )


def _render_original_problem() -> None:
    with st.container(key="sc_pinned"):
        st.html("<h2>Đề gốc</h2>")
        _render_statement(st.session_state["sf_problem_prompt_latex"], "aside")


def _render_reference_aside() -> None:
    """Original problem, always visible in every tier, then what was submitted so far.

    On a narrow screen theme.css moves the recap below the question.
    """
    with st.container(key="sc_read_aside"):
        _render_original_problem()
        with st.container(key="sc_recap"):
            st.divider()
            st.html('<p class="sc-subhead">Đáp án bạn đã nộp</p>')
            st.markdown(inline_math(st.session_state.get("sf_submitted_latex", "")) or "Chưa nhập đáp án.")
            initial = st.session_state.get("sf_initial_sympy")
            if initial:
                st.html(chip_row([sympy_chip(initial.get("status", "skipped"))]))
            for flag in st.session_state.get("sf_start_warnings") or []:
                st.caption(humanize_flag(flag))

            history = st.session_state["sf_turn_history"]
            if history:
                st.divider()
                st.html('<p class="sc-subhead">Câu đã trả lời</p>')
            tier_counts = Counter(int(t["tier"]) for t in history)
            seen_tier: Counter[int] = Counter()
            for turn in history:
                t_no = int(turn["tier"])
                seen_tier[t_no] += 1
                dup = f" (lượt {seen_tier[t_no]})" if tier_counts[t_no] > 1 else ""
                with st.expander(f"Tầng {t_no}{dup}, {turn['rubric_score']}/2 điểm"):
                    _render_turn(turn, reveal=False)


def _render_turn(turn: dict[str, Any], reveal: bool) -> None:
    """One answered question. `reveal` adds the correct answer (results page only)."""
    st.markdown(format_math_markdown(turn["question_latex"]))
    if turn["student_answer_latex"]:
        st.html('<p class="sc-subhead">Đáp án của bạn</p>')
        st.markdown(inline_math(turn["student_answer_latex"]))
        st.html(chip_row([sympy_chip(turn["sympy_status"])]))
        if reveal and turn["sympy_status"] != "correct" and turn["expected_answer_latex"]:
            st.html('<p class="sc-subhead">Đáp án đúng</p>')
            st.markdown(inline_math(turn["expected_answer_latex"]))
    if turn["student_reasoning"]:
        st.html('<p class="sc-subhead">Giải thích của bạn</p>')
        st.markdown(quote_markdown(turn["student_reasoning"]))
    if turn["feedback"]:
        st.html('<p class="sc-subhead">Nhận xét</p>')
        st.markdown(plain_markdown(student_feedback(turn["feedback"])))


def _render_last_outcome() -> None:
    """Short result of the tier just answered, above the next question."""
    history = st.session_state["sf_turn_history"]
    if not history:
        return
    turn = history[-1]
    if turn.get("api_fallback"):
        st.info(
            "Kết nối AI tạm gián đoạn ở lượt vừa rồi — hệ thống đã chuyển sang bộ chấm dự phòng "
            "để phiên vấn đáp không bị mất dữ liệu."
        )
    if turn["tier"] == 2 and turn["tier3_triggered"]:
        reasons = [r.strip() for r in str(turn["tier3_reason"] or "").split(",") if r.strip()]
        render_notice(
            "t2", "chuachac", "Cần thêm một câu ở Tầng 3 để kết luận.",
            items=[humanize_flag(r) for r in reasons],
        )
    else:
        score = int(turn["rubric_score"] or 0)
        render_notice(
            f"t{turn['tier']}", _RUBRIC_TONES.get(score, "info"), f"Tầng {turn['tier']} được {score}/2 điểm.",
            plain_markdown(student_feedback(turn["feedback"])),
        )


def _render_question(tier: int) -> None:
    st.html(f'<p class="sc-tierlabel">Tầng {tier}: {TIER_LABELS[tier].lower()}</p>')
    with st.container(key=f"sc_question_t{tier}"):
        st.markdown(format_math_markdown(st.session_state["sf_active_question_latex"]))


def _render_tier1_form(client: SocraApiClient) -> None:
    session_id = st.session_state["sf_session_id"]
    _render_question(1)
    answer = st.text_area(
        "Câu trả lời của bạn",
        key=f"sf_t1_input_{session_id}",
        height=200,
        placeholder="Nêu điều kiện áp dụng và vì sao từng bước biến đổi hợp lệ.",
    )
    feedback = _feedback_slot()
    with st.container(key="sc_actions_tier1", horizontal=True):
        st.html('<p class="sc-note">Viết bằng lời của bạn. Công thức đặt giữa hai dấu $.</p>')
        send = st.button("Gửi câu trả lời", type="primary", key="btn_submit_tier1")
    if not send:
        return
    with feedback:
        if not (answer or "").strip():
            st.warning("Viết câu trả lời trước khi gửi.")
        else:
            _submit_turn(client, "", answer, "Đang chấm Tầng 1 và tạo bài biến thể...")


def _render_variant_form(client: SocraApiClient, tier: int) -> None:
    session_id = st.session_state["sf_session_id"]
    _render_last_outcome()
    _render_question(tier)
    answer = _render_answer_field(
        "Đáp án cuối",
        key=f"sf_t{tier}_latex_{session_id}",
        hint=_ANSWER_HINTS[st.session_state["sf_subject"]],
    )
    reasoning = st.text_area(
        "Giải thích cách làm",
        key=f"sf_t{tier}_reason_{session_id}",
        height=140,
        placeholder="Nêu quy tắc hoặc tính chất bạn đã dùng ở từng bước.",
    )
    _render_latex_hints(st.session_state["sf_subject"])
    feedback = _feedback_slot()
    with st.container(key=f"sc_actions_tier{tier}", horizontal=True):
        st.html('<p class="sc-note">Phần giải thích được chấm cùng với đáp án.</p>')
        send = st.button("Gửi câu trả lời", type="primary", key=f"btn_submit_tier{tier}")
    if not send:
        return
    with feedback:
        if not answer.strip():
            st.warning("Nhập đáp án cuối trước khi gửi.")
        else:
            _submit_turn(client, answer, reasoning or "", f"Đang kiểm tra đáp án và lập luận Tầng {tier}...")


def _render_locked(client: SocraApiClient, finished: bool) -> None:
    """Answers are closed (all tiers done, or time is up); only finishing is left."""
    history = st.session_state.get("sf_turn_history") or []
    if history and history[-1].get("api_fallback"):
        st.info(
            "Kết nối AI tạm gián đoạn ở lượt vừa rồi — hệ thống đã chuyển sang bộ chấm dự phòng "
            "để phiên vấn đáp không bị mất dữ liệu."
        )
    if finished:
        icon, title = "check", "Bạn đã trả lời xong"
        text = "Bài đã khóa. Xem kết quả để biết mức độ hiểu và phần cần ôn lại."
    else:
        icon, title = "clock", "Đã hết 10 phút"
        text = "Bài đã khóa nên không gửi thêm được. Những câu bạn đã gửi vẫn được chấm."
    with st.container(key="sc_lockcard"):
        st.html(
            f'<div class="sc-lock">{icon_html(icon, "var(--sc-blue)", 44)}<h2>{title}</h2><p>{text}</p></div>'
        )
        feedback = _feedback_slot()
        if not st.button("Xem kết quả", type="primary", key="btn_finish_session"):
            return
        with feedback:
            try:
                with st.spinner("Đang tổng hợp điểm..."):
                    fin = client.finish_session(session_id=st.session_state["sf_session_id"])
                st.session_state["sf_finish_response"] = fin.model_dump()
                st.session_state["sf_stage"] = "finished"
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Stage 4: Final Feedback & Weakness Summary
# ---------------------------------------------------------------------------

def _collect_weaknesses(fin: dict[str, Any], breakdown: dict[str, Any], turns: list[dict[str, Any]]) -> list[str]:
    """Markdown bullets: what to review, most general first."""
    flags = breakdown.get("contradiction_flags") or []
    items = [humanize_flag(flag) for flag in flags if flag not in _NOT_A_WEAKNESS]
    for turn in turns:
        tier, feedback = turn["tier"], plain_markdown(student_feedback(turn["feedback"] or ""))
        if tier == 1:
            if int(turn["rubric_score"] or 0) < 2:
                items.append(f"**Tầng 1:** {feedback or 'Cần nêu đủ điều kiện áp dụng.'}")
        elif turn["sympy_status"] == "wrong":
            items.append(f"**Tầng {tier}:** Đáp án chưa đúng. Đáp án đúng là {inline_math(turn['expected_answer_latex'])}.")
        elif turn["sympy_status"] == "parse_error":
            items.append(f"**Tầng {tier}:** Đáp án sai cú pháp LaTeX nên không chấm được.")
        elif turn["reasoning_valid"] is False:
            items.append(f"**Tầng {tier}:** {feedback or 'Lập luận có lỗi bản chất.'}")
    # Time can run out before every scored tier is answered.
    answered = {f"tier{turn['tier']}" for turn in turns}
    for name in breakdown.get("weights") or {}:
        if name not in answered:
            items.append(f"**Tầng {name.removeprefix('tier')}:** Bạn chưa trả lời nên được 0 điểm.")
    injections = int(fin.get("injection_count") or 0)
    if injections:
        items.append(f"Có {injections} câu trả lời bị từ chối vì chứa nội dung ra lệnh cho máy chấm.")
    return list(dict.fromkeys(items))


def _render_stage_finished(client: SocraApiClient) -> None:
    fin: dict[str, Any] = st.session_state.get("sf_finish_response") or {}
    if not fin:
        st.warning("Chưa có kết quả của phiên nào.")
        if st.button("Làm bài mới", type="primary"):
            _reset_student_session()
            st.rerun()
        return

    breakdown: dict[str, Any] = fin.get("score_breakdown") or {}
    level = breakdown.get("level", "ChuaHieu")
    meta = level_of(level)
    turns: list[dict[str, Any]] = st.session_state["sf_turn_history"]
    flags = breakdown.get("contradiction_flags") or []

    st.html(
        f'<div class="sc-result is-{meta.tone}"><div>'
        f'<p>Kết quả bài {html.escape(str(st.session_state["sf_problem_id"]))}</p>'
        f"<h1>{html.escape(meta.label)}</h1>"
        f'<p class="sc-lead">{html.escape(meta.student_text)}</p></div>'
        f"{level_scale_html(level)}</div>"
    )

    with st.container(key="sc_exam_body"):
        col_main, col_aside = st.columns([1.75, 1], gap="large")

        with col_main:
            st.html("<h2>Cần ôn lại</h2>")
            weaknesses = _collect_weaknesses(fin, breakdown, turns)
            if weaknesses:
                st.markdown("\n".join(f"- {item}" for item in weaknesses))
            else:
                st.markdown("Không có lỗi nào trong phiên này, cả ở phần giải thích lẫn bài biến thể.")

            st.html("<h2>Điểm từng phần</h2>")
            st.html(score_table_html(breakdown))
            if level == "ChuaChac" and "RIGHT_ANSWER_WRONG_REASONING" in flags:
                st.caption("Lập luận ở Tầng 2 sai bản chất, nên kết luận cao nhất chỉ là Chưa chắc dù điểm cao hơn.")

            if turns:
                st.html("<h2>Xem lại từng câu</h2>")
            tier_counts = Counter(int(t["tier"]) for t in turns)
            seen_tier: Counter[int] = Counter()
            for turn in turns:
                t_no = int(turn["tier"])
                seen_tier[t_no] += 1
                dup = f" (lượt {seen_tier[t_no]})" if tier_counts[t_no] > 1 else ""
                label = f"Tầng {t_no}{dup}: {TIER_LABELS[t_no].lower()}, {turn['rubric_score']}/2 điểm"
                with st.expander(label):
                    _render_turn(turn, reveal=True)

        with col_aside, st.container(key="sc_read_aside"):
            _render_original_problem()
            st.divider()
            on_time = "trong giới hạn 10 phút" if fin.get("within_sla_10min", True) else "quá giới hạn 10 phút"
            st.html(
                '<dl class="sc-facts">'
                f"<div><dt>Thời gian làm bài</dt><dd>{format_duration(fin.get('total_duration_ms'))}, {on_time}</dd></div>"
                f"<div><dt>Mã phiên</dt><dd>{html.escape(str(fin.get('session_id', '')))}</dd></div></dl>"
            )
            if st.button("Làm bài khác", type="primary", width="stretch", key="btn_new_student_session"):
                _reset_student_session(keep_identity=True)
                st.rerun()


# ---------------------------------------------------------------------------
# Entrypoint called from `src/ui/app.py`
# ---------------------------------------------------------------------------

def render_student_flow(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    """Render the complete Student Flow inside the Socra Streamlit application."""
    _init_student_state()
    if current_user is not None and current_user.get("user_id"):
        authed_uid = str(current_user["user_id"])
        if st.session_state.get("sf_owner_user_id") not in (None, authed_uid):
            _reset_student_session(keep_identity=False)
        st.session_state["sf_owner_user_id"] = authed_uid
        st.session_state["sf_user_id"] = authed_uid

    stage = st.session_state["sf_stage"]
    if stage == "select_submit":
        _render_stage_select_submit(client, current_user=current_user)
    elif stage == "ocr_confirm":
        _render_stage_ocr_confirm(client, current_user=current_user)
    elif stage == "exam":
        _render_stage_exam(client)
    elif stage == "finished":
        _render_stage_finished(client)
    else:
        _reset_student_session(keep_identity=True)
        stage = "select_submit"
        _render_stage_select_submit(client, current_user=current_user)
    scroll_to_top(f"{stage} {len(st.session_state['sf_turn_history'])}")


if __name__ == "__main__":  # pragma: no cover - direct run safety
    from src.ui.styles import inject_academic_css

    st.set_page_config(page_title="Socra, sinh viên", layout="wide")
    inject_academic_css()
    render_student_flow(SocraApiClient())
