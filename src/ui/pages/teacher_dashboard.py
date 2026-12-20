"""Teacher Dashboard for Socra (Goi 5 + Teacher Management Controls).

Reads and persists real data in SQLite exclusively via `SocraApiClient`:
- Class-wide overview segmented by 3 understanding levels (Hiểu / Chưa chắc / Chưa hiểu)
- View 1 (`Kết quả & chốt điểm`): Filter sessions, inspect full auditable evidence
  (Tier 1/2/3 turns, SymPy verdicts, OCR) and record the teacher's authoritative final grade
- View 2 (`Danh sách sinh viên`): Add students to the class roster and track progress
- View 3 (`Câu hỏi bắt buộc`): Mark mandatory problems and pin specific Tier 1/2/3 questions
"""

from __future__ import annotations

import html
import re
from collections import Counter
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.styles import (
    DIFFICULTY_LABELS,
    FLAG_META,
    LEVEL_META,
    SUBJECT_LABELS,
    TIER_LABELS,
    TOPIC_LABELS,
    chip,
    chip_row,
    clean_summary,
    flag_title,
    format_duration,
    format_math_markdown,
    format_percent,
    humanize_sympy_detail,
    icon_html,
    inline_math,
    level_of,
    level_table_html,
    level_tag,
    plain_markdown,
    quote_markdown,
    sanitize_error_message,
    score_table_html,
    scroll_to_top,
    student_feedback,
    sympy_chip,
)

_SUBMISSION_MODE_LABELS: dict[str, str] = {
    "text": "Nộp bằng LaTeX",
    "ocr": "Nộp ảnh viết tay",
    "hybrid": "Nộp ảnh, có sửa bản đọc",
}

_TEACHER_VIEWS: dict[str, str] = {
    "sessions": "Kết quả & chốt điểm",
    "students": "Danh sách sinh viên",
    "classes": "Lớp học phần",
    "bank": "Kho đề & Bài thi",
    "questions": "Câu hỏi bắt buộc",
}

_SUBJECT_TOPICS: dict[str, list[str]] = {
    "calculus": ["limit", "derivative", "integral"],
    "algebra": ["determinant", "linear_system", "matrix", "rank", "vector_space"],
}

_CHECK_TYPE_LABELS: dict[str, str] = {
    "value": "Giá trị số / biểu thức (value)",
    "limit": "Giới hạn (limit)",
    "derivative": "Đạo hàm (derivative)",
    "antiderivative": "Nguyên hàm (antiderivative)",
    "definite_integral": "Tích phân xác định (definite_integral)",
    "matrix": "Ma trận (matrix)",
    "condition": "Điều kiện tham số (condition)",
    "vector": "Bộ số / vectơ (vector)",
    "tuple_values": "Bộ giá trị số (tuple_values)",
    "nullspace_basis": "Cơ sở không gian nghiệm (nullspace_basis)",
}

_CHANGE_TYPE_LABELS: dict[str, str] = {
    "xet_truong_hop_suy_bien": "Xét trường hợp suy biến (bẫy EDGE_28)",
    "mat_dang_vo_dinh": "Làm mất dạng vô định 0/0",
    "kronecker_capelli": "Định lý Kronecker–Capelli",
    "doi_tham_so": "Đổi tham số",
    "bai_toan_nguoc": "Bài toán ngược tìm tham số",
    "doi_phan_tu": "Đổi phần tử ma trận",
    "tinh_chat_dinh_thuc": "Tính chất định thức det(kA)",
    "ket_hop_bien_doi_hang_va_chuyen_vi": "Biến đổi hàng & chuyển vị",
    "dieu_kien_suy_bien": "Điều kiện suy biến",
    "phuong_trinh_ma_tran": "Phương trình ma trận",
    "doi_phan_tu_lam_tang_hang": "Đổi phần tử làm tăng hạng",
    "doi_bac_mau": "Đổi bậc mẫu số",
    "doi_bac": "Đổi bậc biểu thức",
    "tinh_gia_tri_dao_ham": "Tính giá trị đạo hàm tại điểm",
    "tiep_tuyen_ngang_bai_toan_nguoc": "Tiếp tuyến ngang (bài toán ngược)",
    "dao_thu_tu_ham_hop": "Đảo thứ tự hàm hợp",
    "bai_toan_nguoc_tai_diem": "Bài toán ngược tại điểm",
    "tang_bac": "Tăng bậc tích phân",
    "nguyen_ham_co_dieu_kien_dau": "Nguyên hàm có điều kiện đầu",
    "doi_can": "Đổi cận tích phân",
    "tim_can_tich_phan": "Tìm cận tích phân",
    "chuyen_sang_phan_ky": "Chuyển sang tích phân phân kỳ",
    "doi_loai_suy_rong": "Đổi sang suy rộng loại 2",
    "doi_he_co_det_bang_1": "Đổi hệ số (det = 1)",
    "lam_he_suy_bien": "Làm hệ suy biến",
    "nghiem_rieng_he_vo_so_nghiem": "Nghiệm riêng hệ vô số nghiệm",
    "bieu_dien_tuyen_tinh": "Biểu diễn tổ hợp tuyến tính",
    "dieu_kien_so_chieu": "Điều kiện số chiều không gian nghiệm",
    "toa_do_trong_co_so_nghiem": "Tọa độ trong cơ sở nghiệm",
    "doi_vecto": "Đổi vectơ mục tiêu",
    "doi_thu_tu_co_so": "Đổi thứ tự cơ sở",
    "bai_toan_nguoc_toa_do": "Bài toán ngược tọa độ",
}


def _change_type_label(code: str) -> str:
    return _CHANGE_TYPE_LABELS.get(code, (code or "").replace("_", " ").capitalize())

# Dark enough to read as text on white; theme.css holds the same values.
_LEVEL_TEXT_COLORS = {"Hiểu": "#0E6447", "Chưa chắc": "#7A4D00", "Chưa hiểu": "#8E1717"}

_HEADER_HEIGHT = 38  # 36px header row and 1px border on each side
_ROW_HEIGHT = 40
_MAX_VISIBLE_ROWS = 12  # the whole list stays on a 768px-high laptop screen
_PLACEHOLDER_RE = re.compile(r"\[\[([A-Za-z_][A-Za-z0-9_]*)\]\]")


def _format_score_10(value: object) -> str:
    val = round(float(value or 0.0), 1)
    return f"{val:g}/10"


def _default_score_10(ai_final_score: object) -> float:
    raw = max(0.0, min(1.0, float(ai_final_score or 0.0)))
    return round(raw * 20.0) / 2.0  # nearest 0.5 on 0..10 scale


def _format_variant_preview(prompt_template_latex: str) -> str:
    """Replace [[param]] placeholders cleanly so KaTeX renders template previews smoothly."""
    cleaned = _PLACEHOLDER_RE.sub(r"\1", prompt_template_latex or "")
    return format_math_markdown(cleaned)


def _count_configured_problems(problems: list[dict[str, Any]]) -> int:
    return sum(
        1
        for p in problems
        if p.get("is_mandatory")
        or p.get("pinned_tier2_template_id")
        or p.get("pinned_tier3_template_id")
        or (p.get("custom_tier1_question") or "").strip()
    )


# ---------------------------------------------------------------------------
# Overview and mode navigation
# ---------------------------------------------------------------------------

def _open_bank_upload_view() -> None:
    st.session_state["td_active_view"] = "bank"


def _render_overview(
    sessions: list[dict[str, Any]],
    student_count: int,
    mandatory_count: int,
) -> None:
    flagged = sum(bool(s["has_alert"]) for s in sessions)
    decided = sum(bool(s.get("is_teacher_decided")) for s in sessions)
    note = (
        f'<p class="sc-flagline">{icon_html("alert", "var(--sc-chuachac-ink)")}'
        f"<span>{flagged} phiên có cảnh báo, nên xem lại minh chứng</span></p>"
        if flagged
        else ""
    )
    meta_parts = [
        f"{decided}/{len(sessions)} phiên đã chốt điểm cuối" if sessions else "Chưa có phiên chấm",
        f"{student_count} sinh viên trong lớp",
        f"{mandatory_count} đề đã cấu hình bắt buộc hỏi",
    ]
    st.html(
        '<div class="sc-overview"><div><h1>Kết quả vấn đáp của lớp</h1>'
        f'<p class="sc-total"><b>{len(sessions)}</b> phiên đã hoàn tất</p>{note}'
        f'<p class="sc-meta-row">{html.escape(" · ".join(meta_parts))}</p></div>'
        f"{level_table_html(Counter(s['understanding_level'] for s in sessions))}</div>"
    )


def _render_teacher_nav(
    session_count: int,
    student_count: int,
    class_count: int,
    exam_count: int,
    mandatory_count: int,
) -> str:
    captions = [
        str(session_count),
        str(student_count),
        str(class_count),
        str(exam_count),
        str(mandatory_count),
    ]
    with st.container(key="sc_tabs_teacher_nav", width="content"):
        view = st.radio(
            "Chức năng giảng viên",
            options=list(_TEACHER_VIEWS),
            format_func=_TEACHER_VIEWS.__getitem__,
            captions=captions,
            horizontal=True,
            label_visibility="collapsed",
            key="td_active_view",
        )
    return view or "sessions"


# ---------------------------------------------------------------------------
# View 1: Class sessions, filters, evidence & teacher final grade decision
# ---------------------------------------------------------------------------

def _clear_filters() -> None:
    st.session_state["td_filter_level"] = "all"
    st.session_state["td_filter_subject"] = "all"
    st.session_state["td_filter_search"] = ""
    st.session_state["td_filter_flags"] = False


def _render_filters(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> tuple[list[dict[str, Any]], str]:
    """Draw the filter row. Returns the matching sessions and a key naming the filter."""
    with st.container(key="sc_filters", horizontal=True, vertical_alignment="bottom"):
        level_slot = st.container(key="sc_tabs_level", width="content")
        subject = st.selectbox(
            "Môn học",
            options=["all", *SUBJECT_LABELS],
            format_func=lambda s: SUBJECT_LABELS.get(s, "Tất cả môn"),
            key="td_filter_subject",
            width=188,
        )
        query = st.text_input(
            "Tìm kiếm",
            placeholder="Mã sinh viên, họ tên, mã đề",
            key="td_filter_search",
        )
        only_flagged = st.checkbox("Có cảnh báo", key="td_filter_flags")
        st.button("Tải lại", icon=":material/refresh:", key="td_refresh_btn")

    in_scope = client.list_class_sessions(
        subject=None if subject == "all" else subject,
        only_flagged=only_flagged,
        search_query=query or "",
        actor=current_user,
    )
    # Each tab shows how many sessions it holds under the other filters.
    counts = Counter(s["understanding_level"] for s in in_scope)
    with level_slot:
        level = st.radio(
            "Mức độ hiểu",
            options=["all", *LEVEL_META],
            format_func=lambda lv: LEVEL_META[lv].label if lv in LEVEL_META else "Tất cả",
            captions=[str(len(in_scope)), *(str(counts.get(lv, 0)) for lv in LEVEL_META)],
            horizontal=True,
            key="td_filter_level",
        )
    rows = [s for s in in_scope if level in ("all", s["understanding_level"])]
    return rows, f"{level}_{subject}_{only_flagged}_{query}"


def _warning_titles(session: dict[str, Any]) -> list[str]:
    titles = [flag_title(f) for f in session["contradiction_flags"] + session["ocr_error_flags"]]
    if int(session.get("injection_count") or 0) and "TIER2_PROMPT_INJECTION" not in session["contradiction_flags"]:
        titles.append("Chèn lệnh")
    if (
        int(session.get("sympy_parse_error_count") or 0)
        and "TIER2_SYMPY_PARSE_ERROR" not in session["contradiction_flags"]
    ):
        titles.append("Đáp án sai cú pháp")
    return list(dict.fromkeys(titles))


def _warning_cell(session: dict[str, Any]) -> str:
    """First warning, then how many more; the full list is in the evidence panel."""
    titles = _warning_titles(session)
    return f"{titles[0]} +{len(titles) - 1}" if len(titles) > 1 else "".join(titles)


def _score_cell(session: dict[str, Any]) -> str:
    if session.get("is_teacher_decided") and session.get("teacher_score_10") is not None:
        return f"{_format_score_10(session['teacher_score_10'])} ✓"
    return format_percent(session.get("final_score"))


def _open_clicked_row(table_key: str) -> None:
    """A click on any cell opens that row, not only a click on its radio button."""
    cells = st.session_state[table_key]["selection"]["cells"]
    if cells:
        st.session_state[table_key] = {"selection": {"rows": [cells[0][0]]}}


def _render_session_list(rows: list[dict[str, Any]], filter_key: str) -> str:
    """Draw the table and return the session id of the selected row."""
    table_key = f"td_sessions_{filter_key}"
    table = pd.DataFrame(
        {
            "Sinh viên": [r["user_id"] for r in rows],
            "Mã đề": [r["problem_id"] for r in rows],
            "Mức độ": [level_of(r["understanding_level"]).label for r in rows],
            "Điểm": [_score_cell(r) for r in rows],
            "Cảnh báo": [_warning_cell(r) for r in rows],
        }
    )
    styled = table.style.map(
        lambda label: f"color: {_LEVEL_TEXT_COLORS.get(label, '#1C1D1F')}; font-weight: 600",
        subset=["Mức độ"],
    )
    event = st.dataframe(
        styled,
        hide_index=True,
        width="stretch",
        height=_HEADER_HEIGHT + min(len(rows), _MAX_VISIBLE_ROWS) * _ROW_HEIGHT,
        row_height=_ROW_HEIGHT,
        column_config={
            "Sinh viên": st.column_config.TextColumn(width=96),
            "Mã đề": st.column_config.TextColumn(width=76),
            "Mức độ": st.column_config.TextColumn(width=92),
            "Điểm": st.column_config.TextColumn(width=78, alignment="right"),
            "Cảnh báo": st.column_config.TextColumn(width=185),
        },
        on_select=lambda: _open_clicked_row(table_key),
        selection_mode=["single-row-required", "single-cell"],
        key=table_key,
    )
    picked = event.selection.rows
    index = picked[0] if picked and picked[0] < len(rows) else 0
    return rows[index]["session_id"]


def _render_session_evidence(
    client: SocraApiClient,
    evidence: dict[str, Any],
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    session: dict[str, Any] = evidence.get("session") or {}
    problem: dict[str, Any] = evidence.get("problem") or {}
    evaluation: dict[str, Any] = evidence.get("evaluation") or {}
    student: dict[str, Any] = evidence.get("student") or {}

    ai_level = evaluation.get("understanding_level", "ChuaHieu")
    teacher_level = evaluation.get("teacher_level")
    teacher_score_10 = evaluation.get("teacher_score_10")
    effective_level = teacher_level or ai_level

    title_name = str(session.get("user_id", ""))
    student_extra = " · ".join(filter(None, [student.get("full_name"), student.get("class_name")]))
    facts = [
        f"{session.get('problem_id', '')}, {TOPIC_LABELS.get(problem.get('topic', ''), '').lower()}",
        _SUBMISSION_MODE_LABELS.get(session.get("submission_mode", ""), ""),
        f"Làm trong {format_duration(evaluation.get('total_duration_ms'))}",
    ]
    headline_score = (
        _format_score_10(teacher_score_10)
        if teacher_level and teacher_score_10 is not None
        else format_percent(evaluation.get("final_score"))
    )
    score_badge = (
        chip("Giảng viên đã chốt", "blue", "check")
        if teacher_level
        else chip("AI đề xuất")
    )
    st.html(
        '<div class="sc-evidence-head"><div>'
        f"<h2>{html.escape(title_name)}</h2>"
        + (f"<p><strong>{html.escape(student_extra)}</strong></p>" if student_extra else "")
        + f"<p>{html.escape('. '.join(filter(None, facts)))}.</p>"
        f"<p>Mã phiên {html.escape(str(session.get('session_id', '')))}</p></div>"
        f'<div class="sc-evidence-score"><b>{html.escape(headline_score)}</b>'
        f"{level_tag(effective_level)}"
        f'<div style="margin-top:6px">{score_badge}</div></div></div>'
    )

    if teacher_level and teacher_score_10 is not None:
        note_html = (
            f"<span>{html.escape(evaluation.get('teacher_note') or '')}</span>"
            if evaluation.get("teacher_note")
            else ""
        )
        ai_ref = f"AI ước lượng ban đầu: {level_of(ai_level).label} ({format_percent(evaluation.get('final_score'))})"
        st.html(
            '<div class="sc-decision-banner">'
            f"<strong>Quyết định cuối của giảng viên: {html.escape(level_of(teacher_level).label)} · "
            f"{html.escape(_format_score_10(teacher_score_10))}</strong>"
            f"{note_html}<small>{html.escape(ai_ref)}</small></div>"
        )

    summary = clean_summary(evaluation.get("summary_feedback") or "")
    if summary:
        st.markdown(plain_markdown(summary))
    _render_flags(evaluation)

    tab_turns, tab_submission, tab_photo, tab_decision = st.tabs(
        ["Các lượt hỏi đáp", "Đề và bài nộp", "Ảnh và OCR", "Chốt điểm cuối"]
    )
    with tab_turns:
        st.html(score_table_html(evaluation))
        _render_turns(evidence.get("turns") or [], session_id=str(session.get("session_id", "")))
    with tab_submission:
        _render_submission(session, problem)
    with tab_photo:
        _render_ocr(session)
    with tab_decision:
        _render_teacher_decision(client, session, evaluation, current_user=current_user)


def _render_teacher_decision(
    client: SocraApiClient,
    session: dict[str, Any],
    evaluation: dict[str, Any],
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    sid = str(session.get("session_id", ""))
    ai_level = evaluation.get("understanding_level", "ChuaHieu")
    ai_score = float(evaluation.get("final_score") or 0.0)
    current_level = evaluation.get("teacher_level") or ai_level
    current_score_10 = (
        float(evaluation["teacher_score_10"])
        if evaluation.get("teacher_score_10") is not None
        else _default_score_10(ai_score)
    )
    current_note = evaluation.get("teacher_note") or ""

    st.caption(
        "Hệ thống chỉ ước lượng mức độ hiểu từ SymPy và Rubric; giảng viên xem minh chứng và quyết định kết luận cùng điểm cuối."
    )
    st.html(
        chip_row(
            [
                chip(f"AI đề xuất: {level_of(ai_level).label} ({format_percent(ai_score)})"),
                chip("Giảng viên đã chốt", "blue", "check")
                if evaluation.get("teacher_level")
                else chip("Chờ giảng viên chốt", "chuachac"),
            ]
        )
    )

    levels = list(LEVEL_META)
    decided_level = st.radio(
        "Kết luận cuối của giảng viên",
        options=levels,
        index=levels.index(current_level) if current_level in levels else 0,
        format_func=lambda lv: LEVEL_META[lv].label,
        horizontal=True,
        key=f"td_decision_level_{sid}",
    )
    decided_score = st.number_input(
        "Điểm cuối cùng (thang 10)",
        min_value=0.0,
        max_value=10.0,
        value=float(current_score_10),
        step=0.5,
        format="%.1f",
        key=f"td_decision_score_{sid}",
    )
    decided_note = st.text_area(
        "Nhận xét quyết định của giảng viên",
        value=current_note,
        height=96,
        placeholder="Ví dụ: Đã kiểm tra minh chứng OCR và Tầng 3, chốt điểm cuối 7.0/10.",
        key=f"td_decision_note_{sid}",
    )

    feedback = st.container()
    with st.container(key=f"sc_actions_decision_{sid}", horizontal=True):
        save = st.button("Lưu quyết định cuối", type="primary", key=f"td_btn_save_decision_{sid}")
        reset = (
            st.button("Khôi phục gợi ý AI", key=f"td_btn_clear_decision_{sid}")
            if evaluation.get("teacher_level")
            else False
        )

    if save:
        with feedback:
            try:
                client.set_teacher_decision(
                    session_id=sid,
                    teacher_level=decided_level,
                    teacher_score_10=float(decided_score),
                    teacher_note=decided_note,
                    actor=current_user,
                )
                st.session_state["td_flash_msg"] = (
                    f"Đã lưu quyết định cuối cho {session.get('user_id')}: "
                    f"{level_of(decided_level).label} ({_format_score_10(decided_score)})."
                )
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))
    elif reset:
        with feedback:
            try:
                client.clear_teacher_decision(session_id=sid, actor=current_user)
                st.session_state["td_flash_msg"] = f"Đã khôi phục kết quả gợi ý AI cho {session.get('user_id')}."
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


def _render_flags(evaluation: dict[str, Any]) -> None:
    """Every warning of the session: plain name and meaning, the stored code on hover."""
    codes = list(
        dict.fromkeys([*(evaluation.get("contradiction_flags") or []), *(evaluation.get("ocr_error_flags") or [])])
    )
    items = [(flag_title(c), FLAG_META.get(c, ("", ""))[1], c) for c in codes]
    injections = int(evaluation.get("injection_count") or 0)
    if injections and "TIER2_PROMPT_INJECTION" not in codes:
        items.append(("Chèn lệnh", f"Có {injections} câu trả lời chứa nội dung ra lệnh cho máy chấm.", "injection_count"))
    parse_errors = int(evaluation.get("sympy_parse_error_count") or 0)
    if parse_errors and "TIER2_SYMPY_PARSE_ERROR" not in codes:
        items.append(("Đáp án sai cú pháp", f"Có {parse_errors} đáp án không đọc được công thức.", "parse_error"))

    if not items:
        st.html(f'<p class="sc-flagline">{icon_html("check", "var(--sc-hieu)")}<span>Phiên này không có cảnh báo.</span></p>')
        return
    rows = "".join(
        f'<li title="{html.escape(code)}">{icon_html("alert", "var(--sc-chuachac-ink)")}'
        f"<div><strong>{html.escape(title)}</strong><br><span>{html.escape(meaning)}</span></div></li>"
        for title, meaning, code in items
    )
    st.html(f'<ul class="sc-flags" aria-label="Cảnh báo">{rows}</ul>')


def _render_turns(turns: list[dict[str, Any]], session_id: str = "") -> None:
    answers = [t for t in turns if t.get("role") == "student"]
    questions = {t["tier"]: t for t in turns if t.get("role") == "system"}
    if not answers:
        st.markdown("Sinh viên chưa trả lời câu nào trong phiên này.")
    tier_counts = Counter(t["tier"] for t in answers)
    for idx, turn in enumerate(answers, start=1):
        tier = turn["tier"]
        raw_sid = str(turn.get("session_id") or session_id or "")
        safe_sid = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_sid).strip("_")
        turn_uid = turn.get("turn_id")
        if turn_uid is None:
            turn_uid = turn.get("turn_no")
        safe_uid = (
            re.sub(r"[^A-Za-z0-9_-]+", "_", str(turn_uid if turn_uid is not None else "t")).strip("_")
            or "t"
        )
        key_suffix = f"{safe_sid}_{safe_uid}_{idx}" if safe_sid else f"{safe_uid}_{idx}"
        turn_label = f"Lượt #{idx}" if tier_counts[tier] > 1 else ""
        with st.container(key=f"sc_turn_{tier}_{key_suffix}"):
            _render_turn(turn, questions.get(tier, {}), key_suffix=key_suffix, turn_label=turn_label)


def _render_turn(
    turn: dict[str, Any],
    question: dict[str, Any],
    key_suffix: str = "",
    turn_label: str = "",
) -> None:
    tier = turn["tier"]
    meta_text = " · ".join(filter(None, [turn_label, turn.get("variant_id") or ""]))
    st.html(
        f'<div class="sc-titleline"><h3>Tầng {tier}: {html.escape(TIER_LABELS.get(tier, "").lower())}</h3>'
        f"<span>{html.escape(meta_text)}</span></div>"
    )
    prompt = turn.get("prompt_text") or question.get("prompt_text") or ""
    if prompt:
        read_key = f"sc_read_turn_{tier}_{key_suffix}" if key_suffix else f"sc_read_turn_{tier}"
        with st.container(key=read_key):
            st.markdown(format_math_markdown(prompt))

    if tier > 1:
        col_student, col_key = st.columns(2, gap="medium")
        with col_student:
            st.html('<p class="sc-subhead">Đáp án của sinh viên</p>')
            st.markdown(inline_math(turn.get("student_answer_latex") or "") or "Để trống")
        with col_key:
            st.html('<p class="sc-subhead">Đáp án chuẩn</p>')
            st.markdown(inline_math(turn.get("expected_answer_latex") or "") or "Không có")

    if turn.get("student_reasoning"):
        st.html('<p class="sc-subhead">Giải thích của sinh viên</p>')
        st.markdown(quote_markdown(turn["student_reasoning"]))

    chips = []
    if tier > 1:
        chips.append(sympy_chip(turn.get("sympy_status", "skipped"), prefix="SymPy: "))
    if turn.get("rubric_score") is not None:
        score = int(turn["rubric_score"])
        chips.append(chip(f"Rubric {score}/2", ("chuahieu", "chuachac", "hieu")[max(0, min(2, score))]))
    if turn.get("reasoning_valid") is False:
        chips.append(chip("Lập luận sai", "chuahieu", "cross"))
    if turn.get("contradiction_detected"):
        chips.append(chip("Có mâu thuẫn", "chuachac", "alert"))
    if turn.get("injection_flagged"):
        chips.append(chip("Chèn lệnh", "chuahieu", "alert"))
    if turn.get("pii_redacted"):
        chips.append(chip("Đã ẩn thông tin cá nhân", "", "lock"))
    if chips:
        st.html(chip_row(chips))

    notes = []
    if tier > 1 and turn.get("sympy_detail"):
        notes.append(
            f"**SymPy** ({float(turn.get('sympy_time_ms') or 0.0):.0f} ms): "
            f"{plain_markdown(humanize_sympy_detail(turn['sympy_detail']))}"
        )
    if turn.get("llm_feedback"):
        notes.append(f"**Nhận xét:** {plain_markdown(student_feedback(turn['llm_feedback']))}")
    if turn.get("injection_flags"):
        notes.append(f"**Kiểu chèn lệnh:** {', '.join(flag_title(f) for f in turn['injection_flags'])}")
    if notes:
        st.markdown("\n\n".join(notes))


def _render_submission(session: dict[str, Any], problem: dict[str, Any]) -> None:
    with st.container(key="sc_read_submission"):
        st.markdown(format_math_markdown(problem.get("prompt_latex", "")))
    col_student, col_key = st.columns(2, gap="medium")
    with col_student:
        st.html('<p class="sc-subhead">Đáp án của sinh viên</p>')
        st.markdown(inline_math(session.get("submitted_answer_latex") or "") or "Để trống")
        st.html(chip_row([sympy_chip(session.get("initial_sympy_status") or "skipped", prefix="SymPy: ")]))
    with col_key:
        st.html('<p class="sc-subhead">Đáp án chuẩn</p>')
        st.markdown(inline_math(problem.get("expected_answer_latex") or "") or "Không có")
    if session.get("submitted_answer_latex"):
        st.html('<p class="sc-subhead">LaTeX đã nộp</p>')
        st.code(session["submitted_answer_latex"], language="latex")
    if session.get("submitted_reasoning"):
        st.html('<p class="sc-subhead">Cách làm đã nộp</p>')
        st.markdown(quote_markdown(session["submitted_reasoning"]))


def _render_ocr(session: dict[str, Any]) -> None:
    ocr = session.get("ocr_result")
    if not ocr:
        st.markdown("Sinh viên gõ LaTeX trực tiếp nên phiên này không có ảnh.")
        return
    image_path = session.get("ocr_image_path")
    if image_path and Path(image_path).exists():
        st.image(image_path, caption=Path(image_path).name, width="stretch")
    else:
        st.caption("Không mở được file ảnh đã lưu.")

    st.html('<p class="sc-subhead">Đáp án máy đọc được</p>')
    st.markdown(inline_math(ocr.get("final_answer_latex") or "") or "Không đọc được đáp án.")
    for step in ocr.get("steps") or []:
        confidence = float(step.get("confidence", 0.0))
        st.html(
            f'<div class="sc-titleline"><p class="sc-subhead">Bước {html.escape(str(step.get("step_no", "?")))}</p>'
            + chip(f"Tin cậy {confidence * 100:.0f}%", "hieu" if confidence >= 0.85 else "chuachac")
            + "</div>"
        )
        st.markdown(f"{plain_markdown(step.get('text') or '')}\n\n{inline_math(step.get('latex') or '')}")


def _render_sessions_view(
    client: SocraApiClient,
    all_sessions: list[dict[str, Any]],
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    if not all_sessions:
        st.info(
            "Chưa có phiên nào hoàn tất. Khi sinh viên làm xong một bài và bấm **Xem kết quả**, "
            "phiên đó sẽ hiện ở đây."
        )
        return

    rows, filter_key = _render_filters(client, current_user=current_user)
    if not rows:
        st.warning("Không có phiên nào khớp bộ lọc.")
        st.button("Xóa bộ lọc", on_click=_clear_filters, key="td_clear_filters")
        return

    col_list, col_evidence = st.columns(2, gap="medium")
    with col_list, st.container(key="sc_sessions"):
        session_id = _render_session_list(rows, filter_key)
    with col_evidence, st.container(key="sc_evidence"):
        evidence = client.get_session_evidence(session_id, actor=current_user)
        if evidence is None:
            st.error("Không tìm thấy minh chứng của phiên này. Bấm Tải lại để cập nhật danh sách.")
        else:
            _render_session_evidence(client, evidence, current_user=current_user)
    scroll_to_top(session_id, panel_key="sc_evidence")


# ---------------------------------------------------------------------------
# View 2: Student Roster Management (Add / Update Student)
# ---------------------------------------------------------------------------

def _render_students_view(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    if st.session_state.pop("td_clear_student_form", False):
        st.session_state["td_add_student_id"] = ""
        st.session_state["td_add_student_name"] = ""
        st.session_state["td_add_student_class"] = ""

    col_form, col_roster = st.columns([1, 1.65], gap="large")
    with col_form, st.container(key="sc_card_roster_add"):
        st.html("<h2>Thêm sinh viên vào lớp</h2>")
        st.caption(
            "Ghi danh sinh viên trước buổi vấn đáp. Khi sinh viên nhập đúng mã ở mục Sinh viên, hệ thống tự nhận diện lớp và hồ sơ."
        )
        student_id = st.text_input(
            "Mã sinh viên",
            placeholder="Ví dụ: SV2024_Bao",
            key="td_add_student_id",
        )
        full_name = st.text_input(
            "Họ và tên",
            placeholder="Ví dụ: Phạm Gia Bảo",
            key="td_add_student_name",
        )
        class_name = st.text_input(
            "Lớp học phần",
            placeholder="Ví dụ: K69-CNTT01",
            key="td_add_student_class",
        )
        feedback = st.container()
        with st.container(key="sc_actions_add_student", horizontal=True):
            st.html('<p class="sc-note">Dữ liệu xuất ML vẫn tự động ẩn danh bằng mã băm SHA-256.</p>')
            submit = st.button("Thêm sinh viên", type="primary", key="td_btn_add_student")

        if submit:
            with feedback:
                clean_id = (student_id or "").strip()
                if not clean_id:
                    st.warning("Nhập mã sinh viên trước khi thêm.")
                else:
                    try:
                        client.add_student(
                            user_id=clean_id,
                            full_name=full_name,
                            class_name=class_name,
                            actor=current_user,
                        )
                        st.session_state["td_clear_student_form"] = True
                        st.session_state["td_flash_msg"] = f"Đã lưu sinh viên {clean_id} vào danh sách lớp."
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(exc))

    with col_roster:
        all_students = client.list_students(actor=current_user)
        classes = sorted({s["class_name"] for s in all_students if s.get("class_name")})
        with st.container(key="sc_roster_filters", horizontal=True, vertical_alignment="bottom"):
            selected_class = st.selectbox(
                "Lọc theo lớp",
                options=["all", *classes],
                format_func=lambda c: "Tất cả lớp" if c == "all" else c,
                key="td_roster_class_filter",
                width=190,
            )
            roster_q = st.text_input(
                "Tìm sinh viên",
                placeholder="Mã sinh viên, họ tên...",
                key="td_roster_search",
            )

        rows = client.list_students(
            class_name=None if selected_class == "all" else selected_class,
            search_query=roster_q or "",
            actor=current_user,
        )
        st.html(
            f'<div class="sc-titleline"><h2>Danh sách lớp</h2>'
            f"<span>{len(rows)} sinh viên</span></div>"
        )
        if not rows:
            st.info("Chưa có sinh viên nào khớp bộ lọc. Thêm sinh viên mới ở khung bên trái.")
            return

        roster_df = pd.DataFrame(
            {
                "Mã sinh viên": [r["user_id"] for r in rows],
                "Họ tên": [r.get("full_name") or "—" for r in rows],
                "Lớp": [r.get("class_name") or "—" for r in rows],
                "Số phiên": [int(r.get("completed_sessions") or 0) for r in rows],
                "Bài gần nhất": [r.get("latest_problem_id") or "Chưa thi" for r in rows],
                "Kết luận": [
                    level_of(r["latest_level"]).label if r.get("latest_level") else "Chưa thi"
                    for r in rows
                ],
                "Điểm cuối": [
                    _format_score_10(r["latest_teacher_score_10"])
                    if r.get("latest_teacher_score_10") is not None
                    else (format_percent(r["latest_ai_score"]) if r.get("latest_ai_score") is not None else "—")
                    for r in rows
                ],
            }
        )
        styled_roster = roster_df.style.map(
            lambda label: f"color: {_LEVEL_TEXT_COLORS.get(label, '#4B5157')}; font-weight: 600",
            subset=["Kết luận"],
        )
        st.dataframe(
            styled_roster,
            hide_index=True,
            width="stretch",
            height=_HEADER_HEIGHT + min(len(rows), _MAX_VISIBLE_ROWS) * _ROW_HEIGHT,
            row_height=_ROW_HEIGHT,
            key="td_roster_table",
        )


# ---------------------------------------------------------------------------
# View 3: Course Classes & Student Enrollment (Phase 7.1 LMS)
# ---------------------------------------------------------------------------

def _render_classes_view(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    if st.session_state.pop("td_clear_class_form", False):
        st.session_state["td_class_code"] = ""
        st.session_state["td_class_name"] = ""
        st.session_state["td_class_desc"] = ""

    col_form, col_manage = st.columns([1, 1.65], gap="large")
    with col_form, st.container(key="sc_card_class_create"):
        st.html("<h2>Tạo lớp học phần mới</h2>")
        st.caption(
            "Tạo lớp học phần theo môn để ghi danh sinh viên và gắn ngữ cảnh lớp cho bài vấn đáp."
        )
        class_code = st.text_input(
            "Mã lớp học phần",
            placeholder="Ví dụ: ALG1-K69",
            key="td_class_code",
        )
        class_name = st.text_input(
            "Tên lớp học phần",
            placeholder="Ví dụ: Đại số tuyến tính - Nhóm 01",
            key="td_class_name",
        )
        subject = st.selectbox(
            "Môn học",
            options=list(SUBJECT_LABELS),
            format_func=SUBJECT_LABELS.__getitem__,
            key="td_class_subject",
        )
        description = st.text_area(
            "Mô tả (không bắt buộc)",
            placeholder="Ghi chú lịch học, phòng học hoặc yêu cầu chuyên cần.",
            height=84,
            key="td_class_desc",
        )
        feedback = st.container()
        with st.container(key="sc_actions_create_class", horizontal=True):
            st.html('<p class="sc-note">Mã lớp là duy nhất và tự động viết hoa.</p>')
            create_btn = st.button("Tạo lớp học phần", type="primary", key="td_btn_create_class")

        if create_btn:
            with feedback:
                if not (class_code or "").strip() or not (class_name or "").strip():
                    st.warning("Nhập đầy đủ mã lớp và tên lớp học phần.")
                else:
                    try:
                        created = client.create_class(
                            class_code=class_code,
                            class_name=class_name,
                            subject=subject,
                            description=description,
                            actor=current_user,
                        )
                        st.session_state["td_clear_class_form"] = True
                        st.session_state["td_flash_msg"] = (
                            f"Đã tạo lớp {created['class_code']} — {created['class_name']}."
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(exc))

    with col_manage:
        classes = client.list_classes(actor=current_user)
        st.html(
            f'<div class="sc-titleline"><h2>Các lớp học phần</h2>'
            f"<span>{len(classes)} lớp</span></div>"
        )
        if not classes:
            st.info("Chưa có lớp học phần nào. Tạo lớp mới ở khung bên trái để bắt đầu ghi danh sinh viên.")
            return

        cls_df = pd.DataFrame(
            {
                "Mã lớp": [c["class_code"] for c in classes],
                "Tên lớp": [c["class_name"] for c in classes],
                "Môn học": [SUBJECT_LABELS.get(c["subject"], c["subject"]) for c in classes],
                "Giảng viên": [c.get("teacher_name") or c.get("teacher_id") or "" for c in classes],
                "Sĩ số": [int(c.get("student_count") or 0) for c in classes],
            }
        )
        st.dataframe(
            cls_df,
            hide_index=True,
            width="stretch",
            height=_HEADER_HEIGHT + min(len(classes), 8) * _ROW_HEIGHT,
            row_height=_ROW_HEIGHT,
            key="td_classes_table",
        )

        st.divider()
        st.html("<h3>Ghi danh sinh viên vào lớp</h3>")
        class_map = {c["class_id"]: c for c in classes}
        selected_cid = st.selectbox(
            "Chọn lớp học phần",
            options=list(class_map),
            format_func=lambda cid: f"{class_map[cid]['class_code']} — {class_map[cid]['class_name']}",
            key="td_enroll_class_id",
        )

        all_students = client.list_students(actor=current_user)
        enrolled = client.list_class_students(selected_cid, actor=current_user)
        enrolled_ids = {s["user_id"] for s in enrolled}
        available = [s for s in all_students if s["user_id"] not in enrolled_ids]

        if available:
            student_map = {s["user_id"]: s for s in available}
            col_pick, col_btn = st.columns([2.2, 1], gap="medium")
            with col_pick:
                chosen_sid = st.selectbox(
                    "Chọn sinh viên để ghi danh",
                    options=list(student_map),
                    format_func=lambda sid: (
                        f"{sid} — {student_map[sid].get('full_name') or 'Chưa cập nhật tên'}"
                    ),
                    key="td_enroll_student_id",
                )
            with col_btn:
                st.html('<p class="sc-fieldlabel">&nbsp;</p>')
                do_enroll = st.button(
                    "Ghi danh vào lớp",
                    type="primary",
                    width="stretch",
                    key="td_btn_enroll_student",
                )
            if do_enroll:
                try:
                    client.enroll_student(
                        class_id=selected_cid,
                        student_id=chosen_sid,
                        actor=current_user,
                    )
                    st.session_state["td_flash_msg"] = (
                        f"Đã ghi danh sinh viên {chosen_sid} vào lớp {class_map[selected_cid]['class_code']}."
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))
        else:
            st.caption("Tất cả sinh viên hiện có đã được ghi danh vào lớp này.")

        st.html(
            f'<div class="sc-titleline" style="margin-top:0.75rem"><h3>Sinh viên trong lớp '
            f'{html.escape(class_map[selected_cid]["class_code"])}</h3>'
            f"<span>{len(enrolled)} sinh viên</span></div>"
        )
        if not enrolled:
            st.caption("Lớp này chưa có sinh viên nào được ghi danh.")
        else:
            enrolled_rows = "".join(
                "<tr>"
                f"<td><strong>{html.escape(str(s['user_id']))}</strong></td>"
                f"<td>{html.escape(str(s.get('full_name') or '—'))}</td>"
                f"<td>{html.escape(str(s.get('class_name') or '—'))}</td>"
                f'<td class="num">{int(s.get("completed_sessions") or 0)}</td>'
                "</tr>"
                for s in enrolled
            )
            st.html(
                '<table class="sc-meters"><thead><tr>'
                '<th scope="col">Mã SV</th><th scope="col">Họ tên</th>'
                '<th scope="col">Lớp hành chính</th><th scope="col" class="num">Số phiên</th>'
                f'</tr></thead><tbody>{enrolled_rows}</tbody></table>'
            )

            col_rm_pick, col_rm_btn = st.columns([2.2, 1], gap="medium")
            with col_rm_pick:
                rm_sid = st.selectbox(
                    "Gỡ sinh viên khỏi lớp",
                    options=[s["user_id"] for s in enrolled],
                    key="td_remove_student_id",
                )
            with col_rm_btn:
                st.html('<p class="sc-fieldlabel">&nbsp;</p>')
                do_remove = st.button("Gỡ ghi danh", width="stretch", key="td_btn_remove_enrollment")
            if do_remove:
                client.remove_enrollment(
                    class_id=selected_cid,
                    student_id=rm_sid,
                    actor=current_user,
                )
                st.session_state["td_flash_msg"] = (
                    f"Đã gỡ sinh viên {rm_sid} khỏi lớp {class_map[selected_cid]['class_code']}."
                )
                st.rerun()


# ---------------------------------------------------------------------------
# View 4: Mandatory / Pinned Questions Configuration
# ---------------------------------------------------------------------------

def _render_questions_view(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    st.caption(
        "Đánh dấu bài trọng tâm và ghim sẵn câu biến thể Tầng 2/3 chắc chắn phải hỏi. "
        "Khi sinh viên làm bài đã ghim, hệ thống sẽ hỏi đúng biến thể được chọn thay vì lấy ngẫu nhiên."
    )

    subjects = list(SUBJECT_LABELS)
    with st.container(key="sc_tabs_pin_subject", width="content"):
        subject = st.radio(
            "Môn học cấu hình",
            options=subjects,
            format_func=SUBJECT_LABELS.__getitem__,
            horizontal=True,
            label_visibility="collapsed",
            key="td_pin_subject",
        )

    problems = {p["problem_id"]: p for p in client.list_problems(subject=subject)}
    if not problems:
        st.warning("Chưa có đề nào trong ngân hàng đề.")
        return

    col_list, col_cfg = st.columns([1, 1.75], gap="large")
    with col_list, st.container(key="sc_options"):
        ids = list(problems)
        selected_pid = st.radio(
            f"Chọn đề ({len(ids)} bài)",
            options=ids,
            format_func=lambda pid: f"**{pid}**  {TOPIC_LABELS.get(problems[pid]['topic'], '')}",
            captions=[
                (
                    "Bắt buộc hỏi"
                    if p.get("is_mandatory") or p.get("pinned_tier2_template_id") or p.get("pinned_tier3_template_id")
                    else DIFFICULTY_LABELS.get(p["difficulty"], "")
                )
                for p in problems.values()
            ],
            key=f"td_pin_problem_list_{subject}",
        )

    problem = problems[selected_pid]
    templates = problem.get("variant_templates") or []
    t2_templates = {t["template_id"]: t for t in templates if int(t.get("tier", 0)) == 2}
    t3_templates = {t["template_id"]: t for t in templates if int(t.get("tier", 0)) == 3}

    with col_cfg:
        with st.container(key="sc_read_pin_problem"):
            status_chips = []
            if problem.get("is_mandatory"):
                status_chips.append(chip("Bắt buộc hỏi", "blue", "check"))
            if problem.get("pinned_tier2_template_id"):
                status_chips.append(chip(f"Ghim Tầng 2: {problem['pinned_tier2_template_id']}", "hieu", "lock"))
            if problem.get("pinned_tier3_template_id"):
                status_chips.append(chip(f"Ghim Tầng 3: {problem['pinned_tier3_template_id']}", "chuachac", "lock"))
            st.html(
                f'<div class="sc-titleline"><h2>Đề {html.escape(selected_pid)}</h2>'
                f"<span>{html.escape(TOPIC_LABELS.get(problem['topic'], ''))}</span></div>"
                + (chip_row(status_chips) if status_chips else "")
            )
            st.markdown(format_math_markdown(problem["prompt_latex"]))

        is_mandatory = st.checkbox(
            "Đánh dấu bài này chắc chắn phải hỏi (hiện nhãn Bắt buộc ở màn hình Sinh viên)",
            value=bool(problem.get("is_mandatory")),
            key=f"td_pin_mandatory_{selected_pid}",
        )

        t2_opts = ["", *t2_templates]
        cur_t2 = problem.get("pinned_tier2_template_id") or ""
        pinned_t2 = st.selectbox(
            "Câu biến thể Tầng 2 chắc chắn phải hỏi",
            options=t2_opts,
            index=t2_opts.index(cur_t2) if cur_t2 in t2_opts else 0,
            format_func=lambda tid: (
                "Ngẫu nhiên theo hệ thống"
                if not tid
                else f"{tid} — {_change_type_label(t2_templates[tid].get('change_type', ''))}"
            ),
            key=f"td_pin_t2_{selected_pid}",
        )
        if pinned_t2 and pinned_t2 in t2_templates:
            with st.container(key=f"sc_preview_pin_t2_{selected_pid}"):
                st.markdown(_format_variant_preview(t2_templates[pinned_t2]["prompt_template_latex"]))

        t3_opts = ["", *t3_templates]
        cur_t3 = problem.get("pinned_tier3_template_id") or ""
        pinned_t3 = st.selectbox(
            "Câu biến thể Tầng 3 chắc chắn phải hỏi (khi kích hoạt Tầng 3)",
            options=t3_opts,
            index=t3_opts.index(cur_t3) if cur_t3 in t3_opts else 0,
            format_func=lambda tid: (
                "Ngẫu nhiên theo hệ thống"
                if not tid
                else f"{tid} — {_change_type_label(t3_templates[tid].get('change_type', ''))}"
            ),
            key=f"td_pin_t3_{selected_pid}",
        )
        if pinned_t3 and pinned_t3 in t3_templates:
            with st.container(key=f"sc_preview_pin_t3_{selected_pid}"):
                st.markdown(_format_variant_preview(t3_templates[pinned_t3]["prompt_template_latex"]))

        default_t1 = ((problem.get("rubric") or {}).get("criteria") or [{}])[0].get("tier1_question", "")
        custom_t1 = st.text_area(
            "Câu hỏi Tầng 1 bắt buộc (tùy chỉnh — để trống để dùng câu chuẩn theo rubric)",
            value=problem.get("custom_tier1_question") or "",
            placeholder=default_t1 or "Nhập câu hỏi Tầng 1 giảng viên muốn hỏi bắt buộc...",
            height=88,
            key=f"td_pin_t1_{selected_pid}",
        )

        feedback = st.container()
        with st.container(key=f"sc_actions_pin_{selected_pid}", horizontal=True):
            save_pin = st.button("Lưu cấu hình câu hỏi", type="primary", key=f"td_btn_save_pin_{selected_pid}")
            reset_pin = st.button("Đặt lại mặc định", key=f"td_btn_reset_pin_{selected_pid}")

        if save_pin:
            with feedback:
                try:
                    client.set_problem_question_policy(
                        problem_id=selected_pid,
                        is_mandatory=is_mandatory,
                        pinned_tier2_template_id=pinned_t2 or None,
                        pinned_tier3_template_id=pinned_t3 or None,
                        custom_tier1_question=custom_t1,
                        actor=current_user,
                    )
                    st.session_state["td_flash_msg"] = f"Đã lưu cấu hình câu hỏi bắt buộc cho {selected_pid}."
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))
        elif reset_pin:
            with feedback:
                try:
                    client.set_problem_question_policy(
                        problem_id=selected_pid,
                        is_mandatory=False,
                        pinned_tier2_template_id=None,
                        pinned_tier3_template_id=None,
                        custom_tier1_question="",
                        actor=current_user,
                    )
                    st.session_state["td_flash_msg"] = f"Đã đặt lại cấu hình mặc định cho {selected_pid}."
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))

    # Summary of all configured mandatory questions across both subjects
    all_problems = client.list_problems()
    pinned_all = [
        p
        for p in all_problems
        if p.get("is_mandatory")
        or p.get("pinned_tier2_template_id")
        or p.get("pinned_tier3_template_id")
        or (p.get("custom_tier1_question") or "").strip()
    ]
    st.divider()
    st.html("<h3>Tổng hợp câu hỏi đang đánh dấu bắt buộc</h3>")
    if not pinned_all:
        st.caption("Chưa có bài nào được ghim bắt buộc. Hệ thống đang chọn biến thể ngẫu nhiên theo đề.")
    else:
        summary_df = pd.DataFrame(
            {
                "Mã đề": [p["problem_id"] for p in pinned_all],
                "Môn": [SUBJECT_LABELS.get(p["subject"], p["subject"]) for p in pinned_all],
                "Bắt buộc": ["Có" if p.get("is_mandatory") else "Tùy chọn" for p in pinned_all],
                "Ghim Tầng 2": [p.get("pinned_tier2_template_id") or "Ngẫu nhiên" for p in pinned_all],
                "Ghim Tầng 3": [p.get("pinned_tier3_template_id") or "Ngẫu nhiên" for p in pinned_all],
                "Tầng 1 tùy chỉnh": ["Có" if (p.get("custom_tier1_question") or "").strip() else "Theo rubric" for p in pinned_all],
            }
        )
        st.dataframe(
            summary_df,
            hide_index=True,
            width="stretch",
            height=_HEADER_HEIGHT + min(len(pinned_all), 8) * _ROW_HEIGHT,
            row_height=_ROW_HEIGHT,
            key="td_pinned_summary_table",
        )


# ---------------------------------------------------------------------------
# View 5: Shared vs Class Question Banks & Hybrid Exam Builder (Phase 7.2A)
# ---------------------------------------------------------------------------

def _render_bank_upload_panel(
    client: SocraApiClient,
    actor: dict[str, Any],
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    """Bulk upload card (.json / .csv) visible at the top of `Kho đề & Bài thi`."""
    if current_user is not None and current_user.get("role") != "teacher":
        st.error("Chỉ tài khoản Giảng viên mới được phép tải file câu hỏi lên hệ thống.")
        return

    nonce = int(st.session_state.get("td_bank_upload_nonce") or 0)
    classes = client.list_classes(actor=current_user)
    class_map = {c["class_id"]: c for c in classes}

    with st.container(key="sc_card_bank_upload"):
        st.html(
            '<div class="sc-titleline">'
            '<h2>Tải câu hỏi hàng loạt từ file (.json / .csv)</h2>'
            f'<div>{chip("Trắc nghiệm · Đúng/Sai · Tự luận", "blue", "check")}</div>'
            '</div>'
        )
        st.caption(
            "Nạp nhanh câu hỏi vào Kho đề riêng theo lớp hoặc Kho đề dùng chung; "
            "hệ thống tự động kiểm tra cấu trúc và công thức SymPy từng dòng trước khi lưu."
        )

        col_target, col_samples = st.columns([1.35, 1], gap="large")
        with col_target:
            upload_scope = st.radio(
                "Đích nạp câu hỏi",
                options=["shared", "class"],
                format_func=lambda s: (
                    "Kho đề dùng chung (tất cả sinh viên)" if s == "shared" else "Kho đề riêng theo lớp"
                ),
                horizontal=True,
                key="td_bank_upload_scope",
            )
            upload_class_id: Optional[str] = None
            sample_subject: Optional[str] = None
            target_label = "Kho đề dùng chung"
            if upload_scope == "class":
                if not classes:
                    st.warning("Chưa có lớp học phần nào. Tạo lớp ở tab Lớp học phần hoặc chọn Kho đề dùng chung.")
                else:
                    upload_class_id = st.selectbox(
                        "Chọn lớp học phần nhận câu hỏi",
                        options=list(class_map),
                        format_func=lambda cid: (
                            f"{class_map[cid]['class_code']} — {class_map[cid]['class_name']} "
                            f"({SUBJECT_LABELS.get(class_map[cid]['subject'], class_map[cid]['subject'])})"
                        ),
                        key="td_bank_upload_class_id",
                    )
                    cls_info = class_map[upload_class_id]
                    sample_subject = str(cls_info["subject"])
                    target_label = f"Lớp {cls_info['class_code']}"

        with col_samples:
            st.html('<p class="sc-subhead">Tải file mẫu chuẩn</p>')
            templates = client.get_question_upload_templates(subject=sample_subject)
            suffix = sample_subject or "all"
            dl_col1, dl_col2 = st.columns(2, gap="small")
            with dl_col1:
                st.download_button(
                    "Mẫu .json",
                    data=templates["json"],
                    file_name=f"socra_mau_cau_hoi_{suffix}.json",
                    mime="application/json",
                    icon=":material/download:",
                    width="stretch",
                    key="td_btn_dl_template_json",
                )
            with dl_col2:
                st.download_button(
                    "Mẫu .csv (Excel)",
                    data=templates["csv"],
                    file_name=f"socra_mau_cau_hoi_{suffix}.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    width="stretch",
                    key="td_btn_dl_template_csv",
                )
            st.caption("Để trống mã câu hỏi nếu muốn hệ thống tự sinh mã không trùng.")

        with st.expander("Hướng dẫn cột dữ liệu & giá trị hợp lệ"):
            st.markdown(
                "- **Định dạng `question_type`:** `mcq` (trắc nghiệm), `true_false` (Đúng/Sai), `essay` (tự luận).\n"
                "- **Môn `subject`:** `calculus` (`limit`, `derivative`, `integral`) · "
                "`algebra` (`determinant`, `linear_system`, `matrix`, `rank`, `vector_space`).\n"
                "- **Độ khó `difficulty`:** `easy` / `medium` / `hard` (mặc định `medium`).\n"
                "- **Tự luận (`essay`):** bắt buộc `expected_answer_latex` hợp lệ SymPy; "
                "`check_type` gồm `value`, `limit`, `derivative`, `antiderivative`, `definite_integral`, "
                "`matrix`, `condition`, `vector`, `tuple_values`, `nullspace_basis`."
            )

        uploaded = st.file_uploader(
            "Chọn file câu hỏi (.json hoặc .csv, tối đa 2 MB)",
            type=["json", "csv"],
            key=f"td_bank_upload_file_{nonce}",
        )

        if uploaded is None:
            return

        if upload_scope == "class" and not upload_class_id:
            st.error("Vui lòng tạo hoặc chọn lớp học phần trước khi kiểm tra và nạp file.")
            return

        preview = client.preview_question_upload(
            file_bytes=uploaded.getvalue(),
            filename=uploaded.name,
            scope=upload_scope,
            class_id=upload_class_id,
            actor=actor,
        )

        if preview["fatal_error"]:
            st.error(f"**Không thể đọc file `{uploaded.name}`:** {preview['fatal_error']}")
            return

        valid_items: list[dict[str, Any]] = preview["valid_items"]
        errors: list[dict[str, str]] = preview["errors"]
        counts = preview["counts"]

        st.html(
            '<div class="sc-upload-summary">'
            f'<div class="sc-upload-kpi"><span>Tổng dòng đọc</span><b>{preview["total_rows"]}</b></div>'
            f'<div class="sc-upload-kpi is-ok"><span>Hợp lệ</span><b>{len(valid_items)}</b></div>'
            f'<div class="sc-upload-kpi {"is-err" if errors else ""}"><span>Lỗi định dạng</span><b>{len(errors)}</b></div>'
            f'<div class="sc-upload-kpi"><span>Cơ cấu hợp lệ</span>'
            f'<b class="is-compact">{counts["mcq"]} MCQ · {counts["true_false"]} Đ/S · {counts["essay"]} Tự luận</b></div>'
            '</div>'
        )

        if errors:
            st.warning(
                f"Phát hiện **{len(errors)} lỗi** trong `{uploaded.name}`. "
                "Xem chi tiết từng dòng bên dưới để chỉnh sửa file (hoặc chỉ nạp các dòng hợp lệ nếu có)."
            )
            err_df = pd.DataFrame(
                {
                    "Dòng / Mục": [e["row"] for e in errors],
                    "Trường lỗi": [e["field"] for e in errors],
                    "Chi tiết lỗi": [e["error"] for e in errors],
                }
            )
            st.dataframe(
                err_df,
                hide_index=True,
                width="stretch",
                height=_HEADER_HEIGHT + min(len(err_df), 8) * _ROW_HEIGHT,
                row_height=_ROW_HEIGHT,
                column_config={
                    "Dòng / Mục": st.column_config.TextColumn(width=100),
                    "Trường lỗi": st.column_config.TextColumn(width=165),
                    "Chi tiết lỗi": st.column_config.TextColumn(width="large"),
                },
                key=f"td_upload_errors_table_{nonce}",
            )

        if valid_items:
            preview_df = pd.DataFrame(
                {
                    "Dòng": [it["row"] for it in valid_items],
                    "Loại": [
                        "Trắc nghiệm"
                        if it["item_type"] == "mcq"
                        else ("Đúng/Sai" if it["item_type"] == "true_false" else "Tự luận")
                        for it in valid_items
                    ],
                    "Môn": [SUBJECT_LABELS.get(it["subject"], it["subject"]) for it in valid_items],
                    "Chuyên đề": [TOPIC_LABELS.get(it["topic"], it["topic"]) for it in valid_items],
                    "Độ khó": [DIFFICULTY_LABELS.get(it["difficulty"], it["difficulty"]) for it in valid_items],
                    "Nội dung": [it["prompt_latex"][:90] for it in valid_items],
                    "Đáp án chuẩn": [
                        it.get("correct_option")
                        if it["item_type"] != "essay"
                        else it.get("expected_answer_latex", "")
                        for it in valid_items
                    ],
                }
            )
            st.dataframe(
                preview_df,
                hide_index=True,
                width="stretch",
                height=_HEADER_HEIGHT + min(len(preview_df), 8) * _ROW_HEIGHT,
                row_height=_ROW_HEIGHT,
                key=f"td_upload_preview_table_{nonce}",
            )

            btn_label = (
                f"Chỉ nạp {len(valid_items)} câu hợp lệ vào {target_label}"
                if errors
                else f"Nạp {len(valid_items)} câu hỏi vào {target_label}"
            )
            upload_fb = st.container()
            if st.button(btn_label, type="primary", key=f"td_btn_import_upload_{nonce}"):
                with upload_fb:
                    try:
                        res = client.import_questions(
                            items=valid_items,
                            scope=upload_scope,
                            class_id=upload_class_id,
                            actor=actor,
                        )
                        st.session_state["td_bank_upload_nonce"] = nonce + 1
                        skipped_note = f" (đã bỏ qua {len(errors)} lỗi)" if errors else ""
                        st.session_state["td_flash_msg"] = (
                            f"Đã nạp thành công {res['imported_count']} câu hỏi vào {target_label}: "
                            f"{res['counts']['mcq']} Trắc nghiệm · {res['counts']['true_false']} Đúng/Sai · "
                            f"{res['counts']['essay']} Tự luận{skipped_note}."
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(exc))
        else:
            st.error("Không có câu hỏi hợp lệ nào để nạp. Vui lòng sửa file theo bảng lỗi phía trên.")


def _render_bank_view(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    exams_api = client.exams
    if exams_api is None:
        st.warning("Phân hệ Kho đề & Bài thi hỗn hợp hiện chưa được kích hoạt.")
        return

    actor = current_user or {"user_id": "GV_001", "role": "teacher", "is_active": True}

    if st.session_state.pop("td_clear_obj_form", False):
        st.session_state["td_bank_obj_prompt"] = ""
        st.session_state["td_bank_obj_opt_a"] = ""
        st.session_state["td_bank_obj_opt_b"] = ""
        st.session_state["td_bank_obj_opt_c"] = ""
        st.session_state["td_bank_obj_opt_d"] = ""
        st.session_state["td_bank_obj_explanation"] = ""
    if st.session_state.pop("td_clear_essay_form", False):
        st.session_state["td_bank_essay_prompt"] = ""
        st.session_state["td_bank_essay_answer"] = ""
        st.session_state["td_bank_essay_sympy"] = ""
    if st.session_state.pop("td_clear_exam_form", False):
        st.session_state["td_exam_title"] = ""

    st.caption(
        "Quản lý tách biệt Kho đề dùng chung (16 đề gốc + ngân hàng trắc nghiệm/Đúng-Sai chuẩn) "
        "và Kho đề riêng theo từng lớp học phần; tải file câu hỏi hàng loạt hoặc lắp ráp bài thi hỗn hợp."
    )

    _render_bank_upload_panel(client, actor=actor, current_user=current_user)

    tab_shared, tab_class, tab_exams = st.tabs(
        ["Kho đề dùng chung", "Kho đề riêng theo lớp", "Bài thi hỗn hợp"]
    )

    # ---- Sub-tab 1: Shared Bank ----
    with tab_shared:
        shared_subject = st.selectbox(
            "Lọc môn học (Kho chung)",
            options=["all", *SUBJECT_LABELS],
            format_func=lambda s: "Tất cả môn" if s == "all" else SUBJECT_LABELS[s],
            key="td_bank_shared_subject",
            width=220,
        )
        subj_arg = None if shared_subject == "all" else shared_subject
        shared_essays = exams_api.list_essay_problems(
            subject=subj_arg, scope="shared", actor=actor, include_answers=True
        )
        shared_objs = exams_api.list_objective_questions(
            subject=subj_arg, scope="shared", actor=actor, include_answers=True
        )

        st.html(
            f'<div class="sc-titleline"><h3>Ngân hàng câu hỏi khách quan dùng chung</h3>'
            f"<div>{chip('Kho đề chung', 'hieu', 'check')} <span>{len(shared_objs)} câu</span></div></div>"
        )
        if shared_objs:
            obj_df = pd.DataFrame(
                {
                    "Mã câu": [q["question_id"] for q in shared_objs],
                    "Môn": [SUBJECT_LABELS.get(q["subject"], q["subject"]) for q in shared_objs],
                    "Chuyên đề": [TOPIC_LABELS.get(q["topic"], q["topic"]) for q in shared_objs],
                    "Loại": ["Trắc nghiệm" if q["question_type"] == "mcq" else "Đúng/Sai" for q in shared_objs],
                    "Độ khó": [DIFFICULTY_LABELS.get(q["difficulty"], q["difficulty"]) for q in shared_objs],
                    "Đáp án": [q.get("correct_option", "") for q in shared_objs],
                }
            )
            st.dataframe(
                obj_df,
                hide_index=True,
                width="stretch",
                height=_HEADER_HEIGHT + min(len(shared_objs), 10) * _ROW_HEIGHT,
                row_height=_ROW_HEIGHT,
                key="td_shared_obj_table",
            )
        else:
            st.info("Chưa có câu hỏi khách quan dùng chung.")

        st.html(
            f'<div class="sc-titleline" style="margin-top:1rem"><h3>Ngân hàng đề tự luận dùng chung</h3>'
            f"<span>{len(shared_essays)} đề</span></div>"
        )
        if shared_essays:
            essay_df = pd.DataFrame(
                {
                    "Mã đề": [p["problem_id"] for p in shared_essays],
                    "Môn": [SUBJECT_LABELS.get(p["subject"], p["subject"]) for p in shared_essays],
                    "Chuyên đề": [TOPIC_LABELS.get(p["topic"], p["topic"]) for p in shared_essays],
                    "Độ khó": [DIFFICULTY_LABELS.get(p["difficulty"], p["difficulty"]) for p in shared_essays],
                    "Kiểu chấm": [p.get("check_type", "") for p in shared_essays],
                }
            )
            st.dataframe(
                essay_df,
                hide_index=True,
                width="stretch",
                height=_HEADER_HEIGHT + min(len(shared_essays), 10) * _ROW_HEIGHT,
                row_height=_ROW_HEIGHT,
                key="td_shared_essay_table",
            )

    # ---- Sub-tab 2: Class-Private Bank ----
    with tab_class:
        classes = client.list_classes(actor=current_user)
        if not classes:
            st.info("Chưa có lớp học phần nào. Hãy tạo lớp ở tab Lớp học phần trước khi thêm câu hỏi riêng.")
        else:
            class_map = {c["class_id"]: c for c in classes}
            selected_cid = st.selectbox(
                "Chọn lớp học phần sở hữu kho đề riêng",
                options=list(class_map),
                format_func=lambda cid: (
                    f"{class_map[cid]['class_code']} — {class_map[cid]['class_name']} "
                    f"({SUBJECT_LABELS.get(class_map[cid]['subject'], class_map[cid]['subject'])})"
                ),
                key="td_bank_class_select",
            )
            cls_info = class_map[selected_cid]
            cls_subject = str(cls_info["subject"])
            topic_options = _SUBJECT_TOPICS.get(cls_subject, list(TOPIC_LABELS))

            st.html(
                chip_row(
                    [
                        chip(f"Kho riêng · {cls_info['class_code']}", "blue", "lock"),
                        chip(SUBJECT_LABELS.get(cls_subject, cls_subject)),
                        chip("Sinh viên lớp khác không thể thấy", "", "lock"),
                    ]
                )
            )

            col_obj_form, col_essay_form = st.columns(2, gap="large")
            with col_obj_form, st.container(key="sc_card_class_obj"):
                st.html("<h3>Thêm câu Trắc nghiệm / Đúng-Sai riêng</h3>")
                obj_type = st.radio(
                    "Định dạng câu hỏi",
                    options=["mcq", "true_false"],
                    format_func=lambda t: "Trắc nghiệm (4 lựa chọn)" if t == "mcq" else "Đúng / Sai",
                    horizontal=True,
                    key="td_bank_obj_type",
                )
                obj_topic = st.selectbox(
                    "Chuyên đề",
                    options=topic_options,
                    format_func=lambda t: TOPIC_LABELS.get(t, t),
                    key="td_bank_obj_topic",
                )
                obj_diff = st.selectbox(
                    "Độ khó",
                    options=["easy", "medium", "hard"],
                    index=1,
                    format_func=lambda d: DIFFICULTY_LABELS.get(d, d),
                    key="td_bank_obj_difficulty",
                )
                obj_prompt = st.text_area(
                    "Nội dung câu hỏi (hỗ trợ LaTeX $...$)",
                    placeholder=r"Ví dụ: Tính $\lim_{x \to 0} \frac{\sin(5x)}{x}$.",
                    height=88,
                    key="td_bank_obj_prompt",
                )
                if obj_type == "mcq":
                    opt_a = st.text_input("Lựa chọn A", key="td_bank_obj_opt_a", placeholder="$1$")
                    opt_b = st.text_input("Lựa chọn B", key="td_bank_obj_opt_b", placeholder="$5$")
                    opt_c = st.text_input("Lựa chọn C", key="td_bank_obj_opt_c", placeholder="$0$")
                    opt_d = st.text_input("Lựa chọn D", key="td_bank_obj_opt_d", placeholder="$\\frac{1}{5}$")
                    obj_correct = st.selectbox(
                        "Đáp án đúng",
                        options=["A", "B", "C", "D"],
                        key="td_bank_obj_correct_mcq",
                    )
                    built_options: list[dict[str, str]] = [
                        {"key": "A", "label": opt_a},
                        {"key": "B", "label": opt_b},
                        {"key": "C", "label": opt_c},
                        {"key": "D", "label": opt_d},
                    ]
                else:
                    obj_correct = st.radio(
                        "Đáp án đúng",
                        options=["True", "False"],
                        format_func=lambda v: "Đúng" if v == "True" else "Sai",
                        horizontal=True,
                        key="td_bank_obj_correct_tf",
                    )
                    built_options = [
                        {"key": "True", "label": "Đúng"},
                        {"key": "False", "label": "Sai"},
                    ]
                obj_explanation = st.text_input(
                    "Giải thích ngắn (chỉ hiện sau khi SV nộp bài)",
                    key="td_bank_obj_explanation",
                )
                obj_fb = st.container()
                if st.button("Lưu câu hỏi riêng cho lớp", type="primary", key="td_btn_create_class_obj"):
                    with obj_fb:
                        try:
                            created_q = exams_api.create_class_objective_question(
                                actor=actor,
                                class_id=selected_cid,
                                subject=cls_subject,
                                topic=obj_topic,
                                question_type=obj_type,
                                prompt_latex=obj_prompt,
                                options=built_options,
                                correct_option=obj_correct,
                                explanation=obj_explanation,
                                difficulty=obj_diff,
                            )
                            st.session_state["td_clear_obj_form"] = True
                            st.session_state["td_flash_msg"] = (
                                f"Đã thêm câu hỏi riêng {created_q['question_id']} vào lớp {cls_info['class_code']}."
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))

            with col_essay_form, st.container(key="sc_card_class_essay"):
                st.html("<h3>Thêm đề Tự luận riêng cho lớp</h3>")
                essay_topic = st.selectbox(
                    "Chuyên đề (Tự luận)",
                    options=topic_options,
                    format_func=lambda t: TOPIC_LABELS.get(t, t),
                    key="td_bank_essay_topic",
                )
                essay_diff = st.selectbox(
                    "Độ khó (Tự luận)",
                    options=["easy", "medium", "hard"],
                    index=1,
                    format_func=lambda d: DIFFICULTY_LABELS.get(d, d),
                    key="td_bank_essay_difficulty",
                )
                essay_check = st.selectbox(
                    "Kiểu kiểm tra SymPy",
                    options=list(_CHECK_TYPE_LABELS),
                    format_func=_CHECK_TYPE_LABELS.__getitem__,
                    key="td_bank_essay_check_type",
                )
                essay_prompt = st.text_area(
                    "Đề bài tự luận (LaTeX)",
                    placeholder=r"Ví dụ: Tính định thức $\det\begin{pmatrix} 3 & 1 \\ 2 & 4 \end{pmatrix}$.",
                    height=88,
                    key="td_bank_essay_prompt",
                )
                essay_ans = st.text_input(
                    "Đáp án chuẩn (LaTeX)",
                    placeholder="Ví dụ: 10",
                    key="td_bank_essay_answer",
                )
                essay_sympy = st.text_input(
                    "Biểu thức SymPy (không bắt buộc)",
                    placeholder="Để trống để hệ thống tự suy ra từ LaTeX",
                    key="td_bank_essay_sympy",
                )
                essay_fb = st.container()
                if st.button("Lưu đề tự luận riêng", type="primary", key="td_btn_create_class_essay"):
                    with essay_fb:
                        try:
                            created_p = exams_api.create_class_essay_problem(
                                actor=actor,
                                class_id=selected_cid,
                                subject=cls_subject,
                                topic=essay_topic,
                                prompt_latex=essay_prompt,
                                expected_answer_latex=essay_ans,
                                check_type=essay_check,
                                difficulty=essay_diff,
                                expected_answer_sympy=essay_sympy,
                            )
                            st.session_state["td_clear_essay_form"] = True
                            st.session_state["td_flash_msg"] = (
                                f"Đã thêm đề tự luận riêng {created_p['problem_id']} cho lớp {cls_info['class_code']}."
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))

            # Display existing class-private items
            cls_objs = exams_api.list_objective_questions(
                scope="class", class_id=selected_cid, actor=actor, include_answers=True
            )
            cls_essays = exams_api.list_essay_problems(
                scope="class", class_id=selected_cid, actor=actor, include_answers=True
            )
            st.divider()
            st.html(
                f'<div class="sc-titleline"><h3>Câu hỏi riêng của lớp {html.escape(cls_info["class_code"])}</h3>'
                f"<span>{len(cls_objs)} khách quan · {len(cls_essays)} tự luận</span></div>"
            )
            if not cls_objs and not cls_essays:
                st.caption("Lớp này chưa có câu hỏi riêng nào. Dùng 2 khung phía trên để tạo mới.")
            else:
                combined_rows = [
                    {
                        "Mã": q["question_id"],
                        "Loại": "Trắc nghiệm" if q["question_type"] == "mcq" else "Đúng/Sai",
                        "Chuyên đề": TOPIC_LABELS.get(q["topic"], q["topic"]),
                        "Đáp án chuẩn": q.get("correct_option", ""),
                    }
                    for q in cls_objs
                ] + [
                    {
                        "Mã": p["problem_id"],
                        "Loại": "Tự luận",
                        "Chuyên đề": TOPIC_LABELS.get(p["topic"], p["topic"]),
                        "Đáp án chuẩn": p.get("expected_answer_latex", ""),
                    }
                    for p in cls_essays
                ]
                st.dataframe(
                    pd.DataFrame(combined_rows),
                    hide_index=True,
                    width="stretch",
                    height=_HEADER_HEIGHT + min(len(combined_rows), 8) * _ROW_HEIGHT,
                    row_height=_ROW_HEIGHT,
                    key=f"td_class_bank_table_{selected_cid}",
                )

    # ---- Sub-tab 3: Hybrid Exam Builder & Published Exams ----
    with tab_exams:
        classes = client.list_classes(actor=current_user)
        class_map = {c["class_id"]: c for c in classes}

        col_build, col_list = st.columns([1.1, 1.45], gap="large")
        with col_build, st.container(key="sc_card_exam_builder"):
            st.html("<h3>Lắp ráp & Xuất bản bài thi hỗn hợp</h3>")
            exam_title = st.text_input(
                "Tên bài thi",
                placeholder="Ví dụ: Kiểm tra giữa kỳ Đại số — Lớp ALG1-K69",
                key="td_exam_title",
            )
            exam_scope = st.radio(
                "Phạm vi bài thi",
                options=["shared", "class"],
                format_func=lambda s: "Kho dùng chung (mọi sinh viên)" if s == "shared" else "Kho riêng theo lớp",
                horizontal=True,
                key="td_exam_scope",
            )
            exam_class_id: Optional[str] = None
            if exam_scope == "class":
                if not classes:
                    st.warning("Cần tạo ít nhất một lớp học phần để xuất bản bài thi riêng theo lớp.")
                else:
                    exam_class_id = st.selectbox(
                        "Chọn lớp áp dụng",
                        options=list(class_map),
                        format_func=lambda cid: f"{class_map[cid]['class_code']} — {class_map[cid]['class_name']}",
                        key="td_exam_class_id",
                    )

            default_subj = str(class_map[exam_class_id]["subject"]) if exam_class_id else "calculus"
            subj_opts = list(SUBJECT_LABELS)
            exam_subject = st.selectbox(
                "Môn học bài thi",
                options=subj_opts,
                index=subj_opts.index(default_subj) if default_subj in subj_opts else 0,
                format_func=SUBJECT_LABELS.__getitem__,
                key="td_exam_subject",
            )

            # Eligible questions: shared + (if class scope) that class's private items
            avail_objs = exams_api.list_objective_questions(
                subject=exam_subject, scope="shared", actor=actor, include_answers=True
            )
            avail_essays = exams_api.list_essay_problems(
                subject=exam_subject, scope="shared", actor=actor, include_answers=True
            )
            if exam_scope == "class" and exam_class_id:
                avail_objs = (
                    exams_api.list_objective_questions(
                        subject=exam_subject,
                        scope="class",
                        class_id=exam_class_id,
                        actor=actor,
                        include_answers=True,
                    )
                    + avail_objs
                )
                avail_essays = (
                    exams_api.list_essay_problems(
                        subject=exam_subject,
                        scope="class",
                        class_id=exam_class_id,
                        actor=actor,
                        include_answers=True,
                    )
                    + avail_essays
                )

            obj_lookup = {q["question_id"]: q for q in avail_objs}
            essay_lookup = {p["problem_id"]: p for p in avail_essays}

            picked_objs = st.multiselect(
                "Chọn câu Trắc nghiệm / Đúng-Sai",
                options=list(obj_lookup),
                format_func=lambda qid: (
                    f"{qid} ({'Riêng' if obj_lookup[qid]['scope'] == 'class' else 'Chung'} · "
                    f"{'MCQ' if obj_lookup[qid]['question_type'] == 'mcq' else 'Đ/S'} · "
                    f"{TOPIC_LABELS.get(obj_lookup[qid]['topic'], obj_lookup[qid]['topic'])})"
                ),
                key=f"td_exam_obj_picks_{exam_scope}_{exam_subject}_{exam_class_id or 'none'}",
            )
            picked_essays = st.multiselect(
                "Chọn câu Tự luận",
                options=list(essay_lookup),
                format_func=lambda pid: (
                    f"{pid} ({'Riêng' if essay_lookup[pid]['scope'] == 'class' else 'Chung'} · "
                    f"{TOPIC_LABELS.get(essay_lookup[pid]['topic'], essay_lookup[pid]['topic'])})"
                ),
                key=f"td_exam_essay_picks_{exam_scope}_{exam_subject}_{exam_class_id or 'none'}",
            )
            mandatory_essays = st.multiselect(
                "Đánh dấu câu Tự luận bắt buộc vấn đáp (Tiêu chí 1)",
                options=picked_essays,
                key=f"td_exam_mandatory_{exam_scope}_{exam_subject}_{exam_class_id or 'none'}",
            )
            max_oral = st.selectbox(
                "Số câu vấn đáp trọng tâm tối đa (giữ SLA ≤ 10 phút)",
                options=[1, 2],
                index=1,
                key="td_exam_max_oral",
            )

            exam_fb = st.container()
            if st.button("Xuất bản bài thi hỗn hợp", type="primary", key="td_btn_create_exam"):
                with exam_fb:
                    items_payload: list[dict[str, Any]] = []
                    for qid in picked_objs:
                        items_payload.append(
                            {
                                "item_type": obj_lookup[qid]["question_type"],
                                "question_ref_id": qid,
                                "points": 1.0,
                                "is_mandatory_oral": False,
                            }
                        )
                    for pid in picked_essays:
                        items_payload.append(
                            {
                                "item_type": "essay",
                                "question_ref_id": pid,
                                "points": 3.0,
                                "is_mandatory_oral": pid in mandatory_essays,
                            }
                        )
                    try:
                        created_exam = exams_api.create_exam(
                            actor=actor,
                            title=exam_title,
                            subject=exam_subject,
                            items=items_payload,
                            scope=exam_scope,
                            class_id=exam_class_id if exam_scope == "class" else None,
                            config={"max_oral_items": int(max_oral)},
                        )
                        st.session_state["td_clear_exam_form"] = True
                        st.session_state["td_flash_msg"] = (
                            f"Đã xuất bản bài thi {created_exam['exam_id']} — {created_exam['title']}."
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(exc))

        with col_list:
            all_exams = exams_api.list_exams_for_user(actor=actor)
            st.html(
                f'<div class="sc-titleline"><h3>Danh sách bài thi đã xuất bản</h3>'
                f"<span>{len(all_exams)} bài thi</span></div>"
            )
            if not all_exams:
                st.caption("Chưa có bài thi nào.")
            else:
                exams_df = pd.DataFrame(
                    {
                        "Mã đề thi": [e["exam_id"] for e in all_exams],
                        "Tên bài thi": [e["title"] for e in all_exams],
                        "Môn": [SUBJECT_LABELS.get(e["subject"], e["subject"]) for e in all_exams],
                        "Phạm vi": [
                            f"Riêng · {e.get('class_code') or e.get('class_id')}"
                            if e.get("scope") == "class"
                            else "Kho chung"
                            for e in all_exams
                        ],
                        "Cơ cấu": [
                            f"{e['item_counts']['mcq']} MCQ · {e['item_counts']['true_false']} Đ/S · {e['item_counts']['essay']} Tự luận"
                            for e in all_exams
                        ],
                    }
                )
                st.dataframe(
                    exams_df,
                    hide_index=True,
                    width="stretch",
                    height=_HEADER_HEIGHT + min(len(all_exams), 10) * _ROW_HEIGHT,
                    row_height=_ROW_HEIGHT,
                    key="td_exams_table",
                )


# ---------------------------------------------------------------------------
# Entrypoint called from `src/ui/app.py`
# ---------------------------------------------------------------------------

def render_teacher_dashboard(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    """Render the Teacher Dashboard reading live data from SQLite via `SocraApiClient`."""
    if current_user is not None and current_user.get("role") != "teacher":
        st.error("Bạn không có quyền truy cập trang Giảng viên.")
        return

    all_sessions = client.list_class_sessions(actor=current_user)
    students = client.list_students(actor=current_user)
    classes = client.list_classes(actor=current_user)
    all_problems = client.list_problems()
    mandatory_count = _count_configured_problems(all_problems)
    exam_count = 0
    if client.exams is not None:
        nav_actor = current_user or {"user_id": "GV_001", "role": "teacher", "is_active": True}
        exam_count = len(client.exams.list_exams_for_user(actor=nav_actor))

    _render_overview(all_sessions, len(students), mandatory_count)

    view = _render_teacher_nav(
        len(all_sessions),
        len(students),
        len(classes),
        exam_count,
        mandatory_count,
    )
    if view != "bank":
        with st.container(key="sc_teacher_quick_upload", horizontal=True, vertical_alignment="center"):
            st.html(
                '<p class="sc-note">Cần nạp nhanh nhiều câu hỏi Trắc nghiệm, Đúng/Sai hoặc Tự luận?</p>'
            )
            st.button(
                "Tải file câu hỏi (.json / .csv)",
                icon=":material/upload_file:",
                on_click=_open_bank_upload_view,
                key="td_btn_quick_open_bank_upload",
            )
    # Fixed container keeps Streamlit widget tree indices stable across reruns.
    with st.container(key="sc_teacher_flash"):
        flash = st.session_state.pop("td_flash_msg", None)
        if flash:
            st.success(flash)

    if view == "students":
        _render_students_view(client, current_user=current_user)
    elif view == "classes":
        _render_classes_view(client, current_user=current_user)
    elif view == "bank":
        _render_bank_view(client, current_user=current_user)
    elif view == "questions":
        _render_questions_view(client, current_user=current_user)
    else:
        _render_sessions_view(client, all_sessions, current_user=current_user)


if __name__ == "__main__":  # pragma: no cover - direct run safety
    from src.ui.styles import inject_academic_css

    st.set_page_config(page_title="Socra, giảng viên", layout="wide")
    inject_academic_css()
    render_teacher_dashboard(SocraApiClient())
