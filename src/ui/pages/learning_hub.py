"""Post-assessment Learning Hub for Socra LMS (Phase 7.2B).

Figma LMS light-mode workspace (`#00629B`, white surface, `#1C1D1F` ink) with
four focused tabs for the authenticated student:
1. Bản đồ lỗ hổng (Mastery Gap Map — separates `0%` from `Chưa đủ dữ liệu`)
2. Lịch ôn giãn cách FSRS (target exam date goal + 4 memory ratings)
3. Kho câu sai & Lịch sử học tập (strictly isolated to current student)
4. Bài kiểm tra tổng & Đối chiếu Trước/Sau (server-graded; unlocked at >= 2)

All backend reads/writes pass strictly through `SocraApiClient` (`client.learning`).
"""

from __future__ import annotations

import html
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import pandas as pd
import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.styles import (
    LEVEL_META,
    SUBJECT_LABELS,
    TOPIC_LABELS,
    chip,
    chip_row,
    format_math_markdown,
    icon_html,
    plain_markdown,
    render_notice,
    render_page_header,
    sanitize_error_message,
)

_FSRS_RATING_BUTTONS: tuple[tuple[int, str, str], ...] = (
    (1, "Quên", "Lặp lại sớm (6–24 giờ)"),
    (2, "Khó", "Tăng nhẹ khoảng cách"),
    (3, "Tốt", "Lịch ôn tiêu chuẩn"),
    (4, "Dễ", "Giãn cách dài hơn"),
)

_STATE_LABELS: dict[str, str] = {
    "new": "Mới tạo",
    "learning": "Đang củng cố",
    "review": "Ôn tập định kỳ",
    "relearning": "Học lại",
}

_STATUS_LABELS: dict[str, str] = {
    "completed": "Hoàn tất",
    "in_progress": "Đang làm",
    "objective_submitted": "Đã nộp trắc nghiệm",
    "oral_in_progress": "Đang vấn đáp",
    "aborted": "Đã hủy",
}


# ---------------------------------------------------------------------------
# Session state management (isolated under `lh_` prefix)
# ---------------------------------------------------------------------------

def _init_learning_state(user_id: str) -> None:
    prev_owner = st.session_state.get("lh_owner_user_id")
    if prev_owner != user_id:
        for key in list(st.session_state.keys()):
            if key.startswith("lh_"):
                del st.session_state[key]
        st.session_state["lh_owner_user_id"] = user_id

    st.session_state.setdefault("lh_subject", "calculus")
    st.session_state.setdefault("lh_active_tests", {})
    st.session_state.setdefault("lh_last_results", {})
    st.session_state.setdefault("lh_fsrs_banner", None)
    st.session_state.setdefault("lh_goal_banner", None)


# ---------------------------------------------------------------------------
# Pure HTML formatting helpers (strictly using existing theme.css icons)
# ---------------------------------------------------------------------------

def _format_short_date(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "—"
    raw = str(iso_str).strip()
    try:
        dt = datetime.fromisoformat(raw)
        return dt.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return raw[:16]


def _format_day_only(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "—"
    raw = str(iso_str).strip()
    try:
        d = date.fromisoformat(raw[:10])
        return d.strftime("%d/%m/%Y")
    except ValueError:
        return raw[:10]


def _kpi_strip_html(items: list[tuple[str, str, str]]) -> str:
    """Render a clean 4-column light-mode KPI strip with `#00629B` & `#1C1D1F`."""
    cards: list[str] = []
    for label, value, accent in items:
        border_color = accent or "#D1D1D1"
        cards.append(
            '<div style="flex:1 1 180px;padding:0.9rem 1.1rem;background:#FFFFFF;'
            f'border:1px solid #E4E8EB;border-top:3px solid {border_color};">'
            f'<div style="font-size:0.8125rem;color:#4B5157;font-weight:500;">{html.escape(label)}</div>'
            f'<div style="margin-top:0.25rem;font-size:1.625rem;font-weight:700;color:#1C1D1F;'
            f'font-variant-numeric:tabular-nums;">{html.escape(value)}</div>'
            "</div>"
        )
    return (
        '<div style="display:flex;flex-wrap:wrap;gap:0.75rem;margin:0.75rem 0 1.25rem;">'
        f'{"".join(cards)}'
        "</div>"
    )


def _mastery_card_html(item: dict[str, Any]) -> str:
    """Render one topic mastery row clearly distinguishing `0%` from `Chưa đủ dữ liệu`."""
    topic_label = html.escape(str(item.get("topic_label") or item.get("topic") or ""))
    status = str(item.get("status") or "insufficient_data")
    display_label = str(item.get("display_label") or "Chưa đủ dữ liệu")
    valid_n = int(item.get("valid_attempts") or 0)
    invalid_n = int(item.get("invalid_or_skipped_count") or 0)
    sources = item.get("sources") or {}

    if status == "insufficient_data" or item.get("mastery_pct") is None:
        bg = "#F8FAFC"
        border = "1px dashed #CBD5E1"
        left_bar = "4px solid #818B93"
        badge = chip("Chưa đủ dữ liệu", "", "minus")
        value_color = "#4B5157"
        meter_html = (
            '<div style="height:10px;background:#E4E8EB;border:1px dashed #B8C2CC;" '
            'aria-label="Chưa đủ dữ liệu"></div>'
        )
    elif status == "gap":
        bg = "#FFF9F9"
        border = "1px solid #F2C6C6"
        left_bar = "4px solid #A61C1C"
        badge = chip(f"{display_label} — Lỗ hổng", "chuahieu", "alert")
        value_color = "#8E1717"
        pct = float(item["mastery_pct"])
        width = max(0.0, min(100.0, pct))
        meter_html = (
            '<div class="sc-bar is-chuahieu" style="height:10px;background:#FCECEA;'
            'border:1px solid #F2C6C6;">'
            f'<i style="width:{width:.1f}%"></i></div>'
        )
    elif status == "developing":
        bg = "#FFFDF7"
        border = "1px solid #F1DFB6"
        left_bar = "4px solid #BA7800"
        badge = chip(f"{display_label} — Chưa chắc", "chuachac", "clock")
        value_color = "#7A4D00"
        pct = float(item["mastery_pct"])
        meter_html = f'<div class="sc-bar is-chuachac" style="height:10px;"><i style="width:{pct:.1f}%"></i></div>'
    else:
        bg = "#F7FCF9"
        border = "1px solid #C6E6D7"
        left_bar = "4px solid #12805A"
        badge = chip(f"{display_label} — Vững", "hieu", "check")
        value_color = "#0E6447"
        pct = float(item["mastery_pct"])
        meter_html = f'<div class="sc-bar is-hieu" style="height:10px;"><i style="width:{pct:.1f}%"></i></div>'

    source_parts: list[str] = []
    if int(sources.get("oral") or 0) > 0:
        source_parts.append(f"Vấn đáp: {int(sources['oral'])}")
    if int(sources.get("exam") or 0) > 0:
        source_parts.append(f"Đề hỗn hợp: {int(sources['exam'])}")
    if int(sources.get("comprehensive") or 0) > 0:
        source_parts.append(f"Kiểm tra tổng: {int(sources['comprehensive'])}")
    source_text = " · ".join(source_parts) if source_parts else "Chưa có lượt chấm hợp lệ"

    invalid_note = ""
    if invalid_n > 0:
        invalid_note = (
            f'<div style="margin-top:0.3rem;font-size:0.8125rem;color:#4B5157;">'
            f'{icon_html("minus", "#4B5157", 13)} '
            f'<span>{invalid_n} mục bỏ trống / chưa hoàn tất / lỗi cú pháp (không đưa vào mẫu số).</span>'
            "</div>"
        )

    return (
        f'<div style="padding:1rem 1.25rem;margin-bottom:0.75rem;background:{bg};'
        f'border:{border};border-left:{left_bar};">'
        '<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0.5rem 1rem;">'
        f'<div style="font-size:1.05rem;font-weight:700;color:#1C1D1F;">{topic_label}</div>'
        f'<div style="display:flex;align-items:center;gap:0.625rem;">{badge}'
        f'<span style="font-size:1.125rem;font-weight:700;color:{value_color};font-variant-numeric:tabular-nums;">'
        f'{html.escape(display_label)}</span></div>'
        "</div>"
        f'<div style="margin:0.625rem 0 0.45rem;">{meter_html}</div>'
        '<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:0.25rem 1rem;'
        'font-size:0.8125rem;color:#4B5157;">'
        f'<span><strong>{valid_n}</strong> lượt hợp lệ ({html.escape(source_text)})</span>'
        f'<span>Cập nhật: {html.escape(_format_short_date(item.get("last_evidence_at")))}</span>'
        "</div>"
        f"{invalid_note}"
        "</div>"
    )


# ---------------------------------------------------------------------------
# Tab 1: Mastery Gap Map
# ---------------------------------------------------------------------------

def _render_mastery_tab(
    learning: Any,
    user_id: str,
    subject: str,
    current_user: dict[str, Any],
) -> None:
    gap_map = learning.get_mastery_gap_map(user_id=user_id, subject=subject, actor=current_user)
    summary = gap_map["summary"]
    topics = gap_map["topics"]

    st.html("<h2>Bản đồ lỗ hổng theo chuyên đề</h2>")
    st.caption(
        "Tổng hợp từ phiên vấn đáp 3 tầng, bài kiểm tra hỗn hợp và bài kiểm tra tổng. "
        "Các câu bỏ trống, phiên chưa hoàn tất hoặc lỗi cú pháp không bao giờ bị tính là 0%."
    )

    st.html(
        _kpi_strip_html(
            [
                ("Mức nắm vững chung", str(summary["overall_display_label"]), "#00629B"),
                ("Lỗ hổng (< 50%)", str(summary["gap_topics"]), "#A61C1C"),
                ("Chưa chắc (50–79%)", str(summary["developing_topics"]), "#BA7800"),
                ("Chưa đủ dữ liệu", str(summary["insufficient_topics"]), "#818B93"),
            ]
        )
    )

    for item in topics:
        st.html(_mastery_card_html(item))

    if summary["evaluated_topics"] == 0:
        render_notice(
            key=f"lh_gap_empty_{subject}",
            tone="blue",
            lead="Chưa có dữ liệu hợp lệ cho môn này.",
            text="Hãy hoàn thành ít nhất một phiên vấn đáp, bài kiểm tra hỗn hợp hoặc bài kiểm tra tổng để bản đồ lỗ hổng tự động cập nhật.",
        )


# ---------------------------------------------------------------------------
# Tab 2: FSRS Spaced Repetition & Study Goals
# ---------------------------------------------------------------------------

def _render_fsrs_tab(
    learning: Any,
    user_id: str,
    subject: str,
    current_user: dict[str, Any],
) -> None:
    st.html("<h2>Lịch ôn tập giãn cách FSRS</h2>")
    st.caption(
        "Hệ thống chỉ tạo thẻ FSRS cho những chuyên đề đã có dữ liệu đánh giá hợp lệ. "
        "Đặt ngày thi mục tiêu để lịch ôn tự động co giãn kịp trước kỳ thi."
    )

    goal_banner = st.session_state.pop("lh_goal_banner", None)
    if goal_banner:
        st.success(goal_banner)

    fsrs_banner = st.session_state.pop("lh_fsrs_banner", None)
    if fsrs_banner:
        st.success(fsrs_banner)

    schedule = learning.get_fsrs_schedule(user_id=user_id, subject=subject, actor=current_user)
    goal = schedule.get("goal")

    # Study goal panel
    with st.container(key=f"sc_read_lh_goal_{subject}"):
        st.html('<p class="sc-subhead">Mục tiêu kỳ thi &amp; giới hạn ôn mỗi ngày</p>')
        default_date = (
            date.fromisoformat(goal["target_exam_date"][:10])
            if goal and goal.get("target_exam_date")
            else (date.today() + timedelta(days=14))
        )
        default_limit = int(goal["daily_limit"]) if goal and goal.get("daily_limit") else 10

        col_d, col_l, col_btn = st.columns([2, 1.3, 1.2], vertical_alignment="bottom")
        with col_d:
            selected_date = st.date_input(
                "Ngày thi mục tiêu",
                value=default_date,
                key=f"lh_goal_date_{subject}",
            )
        with col_l:
            daily_limit = st.number_input(
                "Số thẻ tối đa / ngày",
                min_value=1,
                max_value=50,
                value=default_limit,
                step=1,
                key=f"lh_goal_limit_{subject}",
            )
        with col_btn:
            save_goal = st.button(
                "Lưu mục tiêu",
                type="primary",
                width="stretch",
                key=f"lh_btn_save_goal_{subject}",
            )

        if save_goal:
            try:
                saved = learning.set_study_goal(
                    user_id=user_id,
                    subject=subject,
                    target_exam_date=selected_date.isoformat(),
                    daily_limit=int(daily_limit),
                    actor=current_user,
                )
                days_rem = saved.get("days_remaining")
                rem_text = f" (còn {days_rem} ngày)" if days_rem is not None and days_rem >= 0 else ""
                st.session_state["lh_goal_banner"] = (
                    f"Đã lưu mục tiêu kỳ thi ngày {_format_day_only(saved['target_exam_date'])}{rem_text}."
                )
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))

        if goal:
            days_left = goal.get("days_remaining")
            if days_left is not None and days_left > 0:
                countdown_chip = chip(f"Còn {days_left} ngày tới kỳ thi", "blue", "clock")
            elif days_left == 0:
                countdown_chip = chip("Hôm nay là ngày thi mục tiêu", "chuachac", "alert")
            else:
                countdown_chip = chip("Ngày thi mục tiêu đã qua", "", "minus")
            st.html(
                chip_row(
                    [
                        chip(f"Ngày thi: {_format_day_only(goal['target_exam_date'])}", "blue"),
                        countdown_chip,
                        chip(f"Hạn mức: {goal['daily_limit']} thẻ/ngày"),
                    ]
                )
            )

    cards = schedule["cards"]
    st.html(
        _kpi_strip_html(
            [
                ("Thẻ đang theo dõi", str(schedule["total_cards"]), "#00629B"),
                ("Đến hạn ôn ngay", str(schedule["due_count"]), "#A61C1C" if schedule["due_count"] else "#12805A"),
                ("Sắp tới", str(len(schedule["upcoming_cards"])), "#4B5157"),
            ]
        )
    )

    if not cards:
        render_notice(
            key=f"lh_fsrs_empty_{subject}",
            tone="blue",
            lead="Chưa có thẻ FSRS nào được tạo.",
            text="Chuyên đề ở trạng thái Chưa đủ dữ liệu sẽ chưa tạo thẻ ôn tập. Hãy hoàn thành bài làm hoặc bài kiểm tra tổng để hệ thống kích hoạt lịch FSRS.",
        )
        return

    for card in cards:
        cid = card["card_id"]
        due_chip = (
            chip("Đến hạn ôn", "chuahieu", "alert")
            if card["is_due"]
            else chip(f"Hạn ôn: {_format_day_only(card['due_at'])}", "hieu", "clock")
        )
        mastery_tone = (
            "chuahieu" if card["mastery_status"] == "gap"
            else ("chuachac" if card["mastery_status"] == "developing" else "hieu")
        )
        state_label = _STATE_LABELS.get(str(card.get("state") or "new"), str(card.get("state") or ""))
        last_rating = card.get("last_rating_label") or "Chưa đánh giá"

        with st.container(border=True, key=f"lh_card_box_{cid}"):
            st.html(
                '<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0.5rem 1rem;">'
                f'<div><strong style="font-size:1.0625rem;color:#1C1D1F;">{html.escape(card["topic_label"])}</strong>'
                f'<div style="font-size:0.8125rem;color:#4B5157;margin-top:0.15rem;">'
                f'Trạng thái: {html.escape(state_label)} · Độ bền S = {float(card["stability"]):.2f} ngày · '
                f'Độ khó D = {float(card["difficulty"]):.2f} · Đã ôn: {int(card["reps"])} lần · Quên: {int(card["lapses"])}'
                "</div></div>"
                f'<div class="sc-chiprow">{due_chip}{chip("Nắm vững: " + str(card["mastery_display"]), mastery_tone)}</div>'
                "</div>"
                '<div style="margin-top:0.35rem;font-size:0.8125rem;color:#4B5157;">'
                f'Lần đánh giá gần nhất: <strong>{html.escape(last_rating)}</strong> · '
                f'Khoảng cách hiện tại: <strong>{float(card["scheduled_days"]):.2f} ngày</strong> · '
                f'Lịch ôn tiếp theo: <strong>{html.escape(_format_short_date(card["due_at"]))}</strong>'
                "</div>"
            )

            btn_cols = st.columns(4)
            for col, (rating_val, rating_label, rating_help) in zip(btn_cols, _FSRS_RATING_BUTTONS):
                with col:
                    if st.button(
                        rating_label,
                        key=f"lh_fsrs_r{rating_val}_{cid}",
                        help=rating_help,
                        width="stretch",
                        type="primary" if rating_val == 3 else "secondary",
                    ):
                        try:
                            updated = learning.review_fsrs_card(
                                card_id=cid,
                                rating=rating_val,
                                actor=current_user,
                            )
                            clamp_note = (
                                f" (đã co theo ngày thi {_format_day_only(updated.get('target_exam_date'))})"
                                if updated.get("clamped_by_goal")
                                else ""
                            )
                            st.session_state["lh_fsrs_banner"] = (
                                f"Đã ghi nhận mức '{rating_label}' cho chuyên đề {updated['topic_label']}. "
                                f"Lịch ôn tiếp theo: {_format_short_date(updated['due_at'])} "
                                f"(sau {float(updated['scheduled_days']):.2f} ngày){clamp_note}."
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Tab 3: Mistake Bank & Unified Learning History
# ---------------------------------------------------------------------------

def _render_mistakes_history_tab(
    learning: Any,
    user_id: str,
    subject: str,
    current_user: dict[str, Any],
) -> None:
    st.html("<h2>Kho câu sai cần ôn</h2>")
    st.caption(
        "Chỉ hiển thị các câu làm sai hoặc điểm thấp của chính tài khoản đang đăng nhập."
    )

    gap_map = learning.get_mastery_gap_map(user_id=user_id, subject=subject, actor=current_user)
    topic_options = ["all"] + [t["topic"] for t in gap_map["topics"]]
    topic_labels = {"all": "Tất cả chuyên đề", **{t["topic"]: t["topic_label"] for t in gap_map["topics"]}}

    selected_topic = st.selectbox(
        "Lọc theo chuyên đề",
        options=topic_options,
        format_func=lambda code: topic_labels.get(code, code),
        key=f"lh_mistake_topic_{subject}",
    )

    mistakes = learning.get_mistake_bank(
        user_id=user_id,
        subject=subject,
        topic=None if selected_topic == "all" else selected_topic,
        actor=current_user,
    )

    if not mistakes:
        render_notice(
            key=f"lh_mistakes_empty_{subject}",
            tone="hieu",
            lead="Kho câu sai hiện đang trống.",
            text="Không có câu sai hay phiên điểm thấp nào khớp bộ lọc chuyên đề này.",
        )
    else:
        for idx, m in enumerate(mistakes):
            with st.container(border=True, key=f"lh_mistake_item_{subject}_{idx}"):
                st.html(
                    chip_row(
                        [
                            chip(str(m.get("topic_label") or m.get("topic")), "blue"),
                            chip(str(m.get("source_label") or m.get("source")), "chuahieu", "cross"),
                            chip(f"Điểm: {m['score_pct']:.0f}%", "chuachac"),
                            chip(_format_short_date(m.get("created_at")), "", "clock"),
                        ]
                    )
                )
                st.markdown(format_math_markdown(str(m.get("prompt_latex") or "")))
                ans_parts: list[str] = []
                if m.get("student_answer"):
                    ans_parts.append(f"**Bài làm của bạn:** {plain_markdown(str(m['student_answer']))}")
                if m.get("correct_answer"):
                    ans_parts.append(f"**Đáp án đúng:** {plain_markdown(str(m['correct_answer']))}")
                if ans_parts:
                    st.markdown(" · ".join(ans_parts))
                if m.get("feedback"):
                    st.caption(f"Gợi ý ôn tập: {m['feedback']}")

    st.divider()
    st.html("<h2>Lịch sử học tập hợp nhất</h2>")
    st.caption("Gồm các phiên vấn đáp 3 tầng, bài kiểm tra hỗn hợp và bài kiểm tra tổng của bạn.")

    history = learning.get_unified_history(user_id=user_id, subject=subject, actor=current_user)
    if not history:
        st.info("Chưa có lượt làm bài nào cho môn này.")
    else:
        rows = []
        for h in history:
            lvl_code = h.get("understanding_level")
            lvl_text = LEVEL_META[lvl_code].label if lvl_code in LEVEL_META else "—"
            rows.append(
                {
                    "Thời điểm": _format_short_date(h.get("timestamp")),
                    "Hình thức": h.get("entry_type_label", ""),
                    "Nội dung": h.get("title", ""),
                    "Chuyên đề": h.get("topic_label", ""),
                    "Trạng thái": _STATUS_LABELS.get(str(h.get("status") or ""), str(h.get("status") or "")),
                    "Kết quả": h.get("display_score", "—"),
                    "Mức hiểu": lvl_text,
                }
            )
        st.dataframe(
            pd.DataFrame(rows),
            width="stretch",
            hide_index=True,
            key=f"lh_history_table_{subject}",
        )


# ---------------------------------------------------------------------------
# Tab 4: Comprehensive Test (Server-Graded) & Before/After Comparison
# ---------------------------------------------------------------------------

def _render_comprehensive_tab(
    learning: Any,
    user_id: str,
    subject: str,
    current_user: dict[str, Any],
) -> None:
    st.html("<h2>Bài kiểm tra tổng theo môn (Chấm phía server)</h2>")
    st.caption(
        "Bài kiểm tra phủ đều các chuyên đề của môn học. Đáp án chỉ lưu ở máy chủ và "
        "chỉ mở giải thích sau khi nộp bài. Câu bỏ trống không đưa vào mẫu số."
    )

    active_tests: dict[str, Any] = st.session_state["lh_active_tests"]
    last_results: dict[str, Any] = st.session_state["lh_last_results"]
    active_test = active_tests.get(subject)

    if active_test is None:
        col_start, col_info = st.columns([1.3, 2.7], vertical_alignment="center")
        with col_start:
            if st.button(
                f"Bắt đầu kiểm tra tổng {SUBJECT_LABELS.get(subject, subject)}",
                type="primary",
                width="stretch",
                key=f"lh_btn_start_comp_{subject}",
            ):
                try:
                    num_q = 6 if subject == "calculus" else 5
                    started = learning.start_comprehensive_test(
                        user_id=user_id,
                        subject=subject,
                        num_questions=num_q,
                        actor=current_user,
                    )
                    active_tests[subject] = started
                    last_results.pop(subject, None)
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))
        with col_info:
            st.caption("Mỗi lần hoàn thành hợp lệ sẽ ghi nhận một mốc mới vào biểu đồ đối chiếu Trước/Sau.")
    else:
        test_id = active_test["test_id"]
        questions = active_test["questions"]
        render_notice(
            key=f"lh_comp_running_{test_id}",
            tone="blue",
            lead=f"Đang làm bài kiểm tra tổng ({len(questions)} câu).",
            text="Chọn phương án cho từng câu rồi bấm Nộp bài & Chấm điểm. Có thể bỏ qua câu chưa biết (không tính vào mẫu số).",
        )

        selected_answers: dict[str, str] = {}
        seen_qids: Counter[str] = Counter()
        for idx, q in enumerate(questions, start=1):
            qid = q["question_id"]
            seen_qids[qid] += 1
            ksuf = qid if seen_qids[qid] == 1 else f"{qid}_{idx}"
            with st.container(border=True, key=f"lh_comp_q_{test_id}_{ksuf}"):
                st.html(
                    chip_row(
                        [
                            chip(f"Câu {idx}/{len(questions)}", "blue"),
                            chip(str(q.get("topic_label") or q.get("topic"))),
                        ]
                    )
                )
                st.markdown(format_math_markdown(str(q.get("prompt_latex") or "")))
                opt_keys = [o["key"] for o in q["options"]]
                opt_labels = {o["key"]: f"{o['key']}. {o['label']}" for o in q["options"]}
                choice = st.radio(
                    f"Chọn đáp án Câu {idx}",
                    options=opt_keys,
                    index=None,
                    format_func=lambda k, m=opt_labels: m.get(k, k),
                    key=f"lh_comp_ans_{test_id}_{ksuf}",
                    label_visibility="collapsed",
                )
                if choice is not None:
                    selected_answers[qid] = str(choice)

        col_sub, col_cancel = st.columns([1.4, 1])
        with col_sub:
            if st.button(
                "Nộp bài & Chấm điểm",
                type="primary",
                width="stretch",
                key=f"lh_btn_submit_comp_{subject}",
            ):
                try:
                    graded = learning.submit_comprehensive_test(
                        test_id=test_id,
                        answers=selected_answers,
                        actor=current_user,
                    )
                    active_tests.pop(subject, None)
                    last_results[subject] = graded
                    st.rerun()
                except Exception as exc:
                    st.error(sanitize_error_message(exc))
        with col_cancel:
            if st.button(
                "Hủy bài đang làm",
                width="stretch",
                key=f"lh_btn_cancel_comp_{subject}",
            ):
                active_tests.pop(subject, None)
                st.rerun()

    # Recently submitted comprehensive test breakdown
    graded = last_results.get(subject)
    if graded is not None:
        st.html('<p class="sc-subhead" style="margin-top:1rem;">Kết quả bài kiểm tra tổng vừa nộp</p>')
        st.html(
            _kpi_strip_html(
                [
                    ("Điểm chấm phía server", str(graded["display_label"]), "#00629B"),
                    ("Câu đúng / hợp lệ", f"{graded['correct_count']} / {graded['valid_count']}", "#12805A"),
                    ("Câu bỏ trống", str(graded["skipped_count"]), "#818B93"),
                ]
            )
        )
        with st.expander("Xem chi tiết từng câu & giải thích", expanded=True):
            for idx, item in enumerate(graded.get("items", []), start=1):
                if not item["is_valid"]:
                    badge = chip("Bỏ trống (không tính mẫu số)", "", "minus")
                elif item["is_correct"]:
                    badge = chip("Đúng", "hieu", "check")
                else:
                    badge = chip("Chưa đúng", "chuahieu", "cross")
                st.html(
                    chip_row([chip(f"Câu {idx}", "blue"), chip(str(item["topic_label"])), badge])
                )
                st.markdown(format_math_markdown(str(item["prompt_latex"])))
                st.markdown(
                    f"Bạn chọn: **{item['student_answer'] or 'Bỏ trống'}** · "
                    f"Đáp án đúng: **{item['correct_option']}**"
                )
                if item.get("explanation"):
                    st.markdown(f"*Giải thích:* {format_math_markdown(str(item['explanation']))}")
                if idx < len(graded.get("items", [])):
                    st.divider()

    # Before / After comparison section
    st.divider()
    st.html("<h2>Đối chiếu tiến bộ Trước / Sau</h2>")
    comparison = learning.get_before_after_comparison(
        user_id=user_id,
        subject=subject,
        actor=current_user,
    )

    if not comparison["available"]:
        render_notice(
            key=f"lh_ba_locked_{subject}",
            tone="chuachac",
            lead=f"Chưa mở đối chiếu Trước/Sau ({comparison['valid_test_count']}/2 mốc hợp lệ).",
            text=str(comparison["reason"]),
        )
        return

    before = comparison["before"]
    after = comparison["after"]
    delta = float(comparison["delta_pct"])
    delta_prefix = "+" if delta > 0 else ""
    delta_str = f"{delta_prefix}{delta:.1f}%"
    delta_accent = "#12805A" if delta > 0 else ("#A61C1C" if delta < 0 else "#4B5157")

    st.html(
        _kpi_strip_html(
            [
                ("Mốc Trước (lượt đầu)", str(before["display_label"]), "#4B5157"),
                ("Mốc Sau (gần nhất)", str(after["display_label"]), "#00629B"),
                ("Chênh lệch tiến bộ", delta_str, delta_accent),
                ("Số mốc hợp lệ", str(comparison["valid_test_count"]), "#00629B"),
            ]
        )
    )

    # Topic-by-topic Before/After comparison table
    table_rows: list[str] = []
    for tc in comparison["topic_comparisons"]:
        t_delta = tc["delta_pct"]
        if t_delta is None:
            d_chip = chip("Chưa đủ dữ liệu", "", "minus")
        elif t_delta > 0:
            d_chip = chip(f"+{t_delta:.1f}%", "hieu", "check")
        elif t_delta < 0:
            d_chip = chip(f"{t_delta:.1f}%", "chuahieu", "alert")
        else:
            d_chip = chip("0%", "", "minus")
        table_rows.append(
            f'<tr><th scope="row">{html.escape(tc["topic_label"])}</th>'
            f'<td class="num">{html.escape(tc["before_display"])}</td>'
            f'<td class="num"><strong>{html.escape(tc["after_display"])}</strong></td>'
            f'<td class="num">{d_chip}</td></tr>'
        )

    st.html(
        '<table class="sc-meters"><thead><tr>'
        '<th scope="col">Chuyên đề</th>'
        '<th scope="col" class="num">Trước</th>'
        '<th scope="col" class="num">Sau</th>'
        '<th scope="col" class="num">Thay đổi</th>'
        f'</tr></thead><tbody>{"".join(table_rows)}</tbody></table>'
    )

    # Chronological timeline table
    timeline_rows = [
        {
            "Mốc": f"Lượt #{m['attempt_no']}",
            "Thời điểm": _format_short_date(m["completed_at"]),
            "Điểm": m["display_label"],
            "Câu hợp lệ": f"{m['valid_count']} / {m['total_count']}",
        }
        for m in comparison["timeline"]
    ]
    st.caption("Các mốc kiểm tra tổng hợp lệ theo thời gian:")
    st.dataframe(
        pd.DataFrame(timeline_rows),
        width="stretch",
        hide_index=True,
        key=f"lh_ba_timeline_{subject}",
    )


# ---------------------------------------------------------------------------
# Public page entrypoint
# ---------------------------------------------------------------------------

def render_learning_hub(
    client: SocraApiClient,
    current_user: Optional[dict[str, Any]] = None,
) -> None:
    """Render the Post-Assessment Learning Hub for the authenticated student."""
    if not current_user or not current_user.get("user_id"):
        st.warning("Vui lòng đăng nhập để mở Không gian Ôn tập.")
        return

    learning = client.learning
    if learning is None:
        st.error("Dịch vụ Vòng lặp Ôn tập (LearningLoopService) chưa sẵn sàng.")
        return

    user_id = str(current_user["user_id"])
    _init_learning_state(user_id)

    render_page_header(
        title="Không gian Ôn tập & Vòng lặp Học tập",
        subtitle=(
            "Theo dõi Bản đồ lỗ hổng theo chuyên đề, ôn giãn cách theo thuật toán FSRS, "
            "rà soát Kho câu sai và đo tiến bộ Trước/Sau qua bài kiểm tra tổng."
        ),
    )

    pending_subj = st.session_state.pop("socra_pending_learning_subject", None)
    if pending_subj in ("calculus", "algebra"):
        st.session_state["lh_subject_tabs"] = pending_subj

    with st.container(key="sc_tabs_lh_subject"):
        subject = st.radio(
            "Chọn môn học ôn tập",
            options=["calculus", "algebra"],
            format_func=lambda code: SUBJECT_LABELS.get(code, code),
            horizontal=True,
            label_visibility="collapsed",
            key="lh_subject_tabs",
        )
    st.session_state["lh_subject"] = subject

    tab_gap, tab_fsrs, tab_mistakes, tab_comp = st.tabs(
        [
            "Bản đồ lỗ hổng",
            "Lịch ôn FSRS",
            "Kho câu sai & Lịch sử",
            "Kiểm tra tổng Trước/Sau",
        ]
    )

    with tab_gap:
        _render_mastery_tab(learning, user_id, subject, current_user)
    with tab_fsrs:
        _render_fsrs_tab(learning, user_id, subject, current_user)
    with tab_mistakes:
        _render_mistakes_history_tab(learning, user_id, subject, current_user)
    with tab_comp:
        _render_comprehensive_tab(learning, user_id, subject, current_user)
