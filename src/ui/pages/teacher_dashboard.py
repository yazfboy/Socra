"""Teacher Dashboard for Socra (Goi 5).

Reads real persisted sessions from SQLite exclusively via `SocraApiClient`:
- Class-wide overview segmented by 3 understanding levels (Hiểu / Chưa chắc / Chưa hiểu)
- One filter row (level, subject, search, warnings) above everything it scopes
- Session list beside the full auditable evidence of the selected session: every
  Tier 1/2/3 turn, SymPy verdicts, rubric feedback, the original submission, OCR
"""

from __future__ import annotations

import html
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.styles import (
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

# Dark enough to read as text on white; theme.css holds the same values.
_LEVEL_TEXT_COLORS = {"Hiểu": "#0E6447", "Chưa chắc": "#7A4D00", "Chưa hiểu": "#8E1717"}

_HEADER_HEIGHT = 38  # 36px header row and 1px border on each side
_ROW_HEIGHT = 40
_MAX_VISIBLE_ROWS = 12  # the whole list stays on a 768px-high laptop screen


# ---------------------------------------------------------------------------
# Overview and filters
# ---------------------------------------------------------------------------

def _render_overview(sessions: list[dict[str, Any]]) -> None:
    flagged = sum(bool(s["has_alert"]) for s in sessions)
    note = (
        f'<p class="sc-flagline">{icon_html("alert", "var(--sc-chuachac-ink)")}'
        f"<span>{flagged} phiên có cảnh báo, nên xem lại minh chứng</span></p>"
        if flagged
        else ""
    )
    st.html(
        '<div class="sc-overview"><div><h1>Kết quả vấn đáp của lớp</h1>'
        f'<p class="sc-total"><b>{len(sessions)}</b> phiên đã hoàn tất</p>{note}</div>'
        f"{level_table_html(Counter(s['understanding_level'] for s in sessions))}</div>"
    )


def _clear_filters() -> None:
    st.session_state["td_filter_level"] = "all"
    st.session_state["td_filter_subject"] = "all"
    st.session_state["td_filter_search"] = ""
    st.session_state["td_filter_flags"] = False


def _render_filters(client: SocraApiClient) -> tuple[list[dict[str, Any]], str]:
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
            placeholder="Mã sinh viên, mã đề",
            key="td_filter_search",
        )
        only_flagged = st.checkbox("Có cảnh báo", key="td_filter_flags")
        st.button("Tải lại", icon=":material/refresh:", key="td_refresh_btn")

    in_scope = client.list_class_sessions(
        subject=None if subject == "all" else subject,
        only_flagged=only_flagged,
        search_query=query or "",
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


# ---------------------------------------------------------------------------
# Session list
# ---------------------------------------------------------------------------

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


def _open_clicked_row(table_key: str) -> None:
    """A click on any cell opens that row, not only a click on its radio button."""
    cells = st.session_state[table_key]["selection"]["cells"]
    if cells:
        st.session_state[table_key] = {"selection": {"rows": [cells[0][0]]}}


def _render_session_list(rows: list[dict[str, Any]], filter_key: str) -> str:
    """Draw the table and return the session id of the selected row."""
    # A new filter starts again from the first row instead of keeping a row number.
    table_key = f"td_sessions_{filter_key}"
    table = pd.DataFrame(
        {
            "Sinh viên": [r["user_id"] for r in rows],
            "Mã đề": [r["problem_id"] for r in rows],
            "Mức độ": [level_of(r["understanding_level"]).label for r in rows],
            "Điểm": [format_percent(r.get("final_score")) for r in rows],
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
            "Sinh viên": st.column_config.TextColumn(width=90),
            "Mã đề": st.column_config.TextColumn(width=80),
            "Mức độ": st.column_config.TextColumn(width=94),
            "Điểm": st.column_config.TextColumn(width=58, alignment="right"),
            "Cảnh báo": st.column_config.TextColumn(width=200),
        },
        on_select=lambda: _open_clicked_row(table_key),
        selection_mode=["single-row-required", "single-cell"],
        key=table_key,
    )
    picked = event.selection.rows
    index = picked[0] if picked and picked[0] < len(rows) else 0
    return rows[index]["session_id"]


# ---------------------------------------------------------------------------
# Evidence of one session
# ---------------------------------------------------------------------------

def _render_session_evidence(evidence: dict[str, Any]) -> None:
    session: dict[str, Any] = evidence.get("session") or {}
    problem: dict[str, Any] = evidence.get("problem") or {}
    evaluation: dict[str, Any] = evidence.get("evaluation") or {}

    facts = [
        f"{session.get('problem_id', '')}, {TOPIC_LABELS.get(problem.get('topic', ''), '').lower()}",
        _SUBMISSION_MODE_LABELS.get(session.get("submission_mode", ""), ""),
        f"Làm trong {format_duration(evaluation.get('total_duration_ms'))}",
    ]
    st.html(
        '<div class="sc-evidence-head"><div>'
        f"<h2>{html.escape(str(session.get('user_id', '')))}</h2>"
        f"<p>{html.escape('. '.join(filter(None, facts)))}.</p>"
        f"<p>Mã phiên {html.escape(str(session.get('session_id', '')))}</p></div>"
        f'<div class="sc-evidence-score"><b>{format_percent(evaluation.get("final_score"))}</b>'
        f"{level_tag(evaluation.get('understanding_level', 'ChuaHieu'))}</div></div>"
    )
    summary = clean_summary(evaluation.get("summary_feedback") or "")
    if summary:
        st.markdown(plain_markdown(summary))
    _render_flags(evaluation)

    tab_turns, tab_submission, tab_photo = st.tabs(["Các lượt hỏi đáp", "Đề và bài nộp", "Ảnh và OCR"])
    with tab_turns:
        st.html(score_table_html(evaluation))
        _render_turns(evidence.get("turns") or [])
    with tab_submission:
        _render_submission(session, problem)
    with tab_photo:
        _render_ocr(session)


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


def _render_turns(turns: list[dict[str, Any]]) -> None:
    answers = [t for t in turns if t.get("role") == "student"]
    questions = {t["tier"]: t for t in turns if t.get("role") == "system"}
    if not answers:
        st.markdown("Sinh viên chưa trả lời câu nào trong phiên này.")
    for turn in answers:
        tier = turn["tier"]
        with st.container(key=f"sc_turn_{tier}"):
            _render_turn(turn, questions.get(tier, {}))


def _render_turn(turn: dict[str, Any], question: dict[str, Any]) -> None:
    tier = turn["tier"]
    st.html(
        f'<div class="sc-titleline"><h3>Tầng {tier}: {html.escape(TIER_LABELS.get(tier, "").lower())}</h3>'
        f"<span>{html.escape(turn.get('variant_id') or '')}</span></div>"
    )
    prompt = turn.get("prompt_text") or question.get("prompt_text") or ""
    if prompt:
        with st.container(key=f"sc_read_turn_{tier}"):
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


# ---------------------------------------------------------------------------
# Entrypoint called from `src/ui/app.py`
# ---------------------------------------------------------------------------

def render_teacher_dashboard(client: SocraApiClient) -> None:
    """Render the Teacher Dashboard reading live data from SQLite via `SocraApiClient`."""
    all_sessions = client.list_class_sessions()
    _render_overview(all_sessions)

    if not all_sessions:
        st.info(
            "Chưa có phiên nào hoàn tất. Chuyển sang mục **Sinh viên**, làm một bài rồi bấm **Xem kết quả**, "
            "phiên đó sẽ hiện ở đây."
        )
        return

    rows, filter_key = _render_filters(client)
    if not rows:
        st.warning("Không có phiên nào khớp bộ lọc.")
        st.button("Xóa bộ lọc", on_click=_clear_filters, key="td_clear_filters")
        return

    col_list, col_evidence = st.columns(2, gap="medium")
    with col_list, st.container(key="sc_sessions"):
        session_id = _render_session_list(rows, filter_key)
    with col_evidence, st.container(key="sc_evidence"):
        evidence = client.get_session_evidence(session_id)
        if evidence is None:
            st.error("Không tìm thấy minh chứng của phiên này. Bấm Tải lại để cập nhật danh sách.")
        else:
            _render_session_evidence(evidence)
    scroll_to_top(session_id, panel_key="sc_evidence")


if __name__ == "__main__":  # pragma: no cover - direct run safety
    from src.ui.styles import inject_academic_css

    st.set_page_config(page_title="Socra, giảng viên", layout="wide")
    inject_academic_css()
    render_teacher_dashboard(SocraApiClient())
