"""Teacher Dashboard for Socra (Goi 5).

Reads real persisted sessions from SQLite exclusively via `SocraApiClient`:
- Class-wide overview segmented by 3 understanding levels (Hiểu / Chưa chắc / Chưa hiểu)
- Multi-criteria filtering (subject, level, alert flags, search)
- Full auditable evidence viewer per session (original submission, OCR results,
  all Tier 1/2/3 turns, SymPy verdicts, rubric feedback, contradiction/injection flags)
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.styles import (
    LEVEL_META,
    SUBJECT_LABELS,
    format_math_markdown,
    humanize_flag,
    render_badge,
    render_kpi_card,
    render_latex_preview,
    render_level_badge,
    render_page_header,
    render_sympy_badge,
    svg_icon,
)

_SUBMISSION_MODE_LABELS: dict[str, str] = {
    "text": "Nhập LaTeX",
    "ocr": "Ảnh viết tay (OCR)",
    "hybrid": "OCR + Sinh viên chỉnh sửa",
}


def _render_distribution_bar(hieu: int, chua_chac: int, chua_hieu: int) -> None:
    total = hieu + chua_chac + chua_hieu
    if total <= 0:
        return
    p_h = (hieu / total) * 100.0
    p_cc = (chua_chac / total) * 100.0
    p_ch = (chua_hieu / total) * 100.0

    st.markdown(
        f"""
        <div class="socra-card" style="padding:1rem 1.25rem;">
            <div class="socra-eyebrow">{svg_icon("bar_chart", "#1E3A5F", 14)} Phân bổ mức độ hiểu của lớp ({total} phiên hoàn tất)</div>
            <div class="socra-dist-bar">
                <div style="width:{p_h:.2f}%;background:#15803D;" title="Hiểu: {hieu} ({p_h:.1f}%)"></div>
                <div style="width:{p_cc:.2f}%;background:#D97706;" title="Chưa chắc: {chua_chac} ({p_cc:.1f}%)"></div>
                <div style="width:{p_ch:.2f}%;background:#DC2626;" title="Chưa hiểu: {chua_hieu} ({p_ch:.1f}%)"></div>
            </div>
            <div style="display:flex;gap:1.25rem;flex-wrap:wrap;font-size:0.84rem;color:#334155;">
                <span><strong style="color:#15803D;">&#9632;</strong> Hiểu: <strong>{hieu}</strong> ({p_h:.1f}%)</span>
                <span><strong style="color:#D97706;">&#9632;</strong> Chưa chắc: <strong>{chua_chac}</strong> ({p_cc:.1f}%)</span>
                <span><strong style="color:#DC2626;">&#9632;</strong> Chưa hiểu: <strong>{chua_hieu}</strong> ({p_ch:.1f}%)</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_session_evidence(evidence: dict[str, Any]) -> None:
    session: dict[str, Any] = evidence.get("session") or {}
    problem: dict[str, Any] = evidence.get("problem") or {}
    turns: list[dict[str, Any]] = evidence.get("turns") or []
    evaluation: dict[str, Any] = evidence.get("evaluation") or {}

    level = evaluation.get("understanding_level", "ChuaHieu")
    meta = LEVEL_META.get(level, LEVEL_META["ChuaHieu"])
    final_score = float(evaluation.get("final_score", 0.0))
    duration_s = float(evaluation.get("total_duration_ms", 0.0)) / 1000.0
    llm_ms = float(evaluation.get("total_llm_latency_ms", 0.0))

    # 1. Summary Header
    st.markdown(
        f"""
        <div class="socra-card" style="border-left:4px solid {meta['bar']};">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;">
                <div>
                    <div class="socra-eyebrow">{svg_icon("clipboard", "#1E3A5F", 14)} Hồ sơ minh chứng phiên vấn đáp</div>
                    <h3 style="margin:0.1rem 0 0.35rem 0;">
                        Phiên <span class="socra-mono">{html.escape(session.get('session_id', ''))}</span>
                        &middot; Đề {html.escape(session.get('problem_id', ''))}
                        ({html.escape(SUBJECT_LABELS.get(session.get('subject', ''), session.get('subject', '')))})
                    </h3>
                    <div style="font-size:0.86rem;color:#475569;">
                        Sinh viên: <strong>{html.escape(str(session.get('user_id', '')))}</strong>
                        &middot; Hình thức nộp: <strong>{html.escape(_SUBMISSION_MODE_LABELS.get(session.get('submission_mode', 'text'), session.get('submission_mode', '')))}</strong>
                        &middot; Thời lượng: <strong>{duration_s:.1f}s</strong>
                        &middot; Tổng độ trễ LLM: <strong>{llm_ms:.0f} ms</strong>
                    </div>
                </div>
                <div style="text-align:right;">
                    {render_level_badge(level)}
                    <div style="font-size:1.1rem;font-weight:700;color:{meta['text']};margin-top:6px;">
                        {final_score:.2f} / 1.00 ({final_score * 100:.0f}%)
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. Alert & Integrity Flags Panel
    contradiction_flags = list(evaluation.get("contradiction_flags") or [])
    ocr_flags = list(evaluation.get("ocr_error_flags") or [])
    inj_count = int(evaluation.get("injection_count") or 0)
    parse_err_count = int(evaluation.get("sympy_parse_error_count") or 0)
    tier3_triggered = bool(evaluation.get("tier3_triggered"))

    if contradiction_flags or ocr_flags or inj_count > 0 or parse_err_count > 0 or tier3_triggered:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow" style="color:#92400E;">{svg_icon("shield", "#92400E", 14)} '
                f'Cờ cảnh báo mâu thuẫn, SymPy & Bảo mật</div>',
                unsafe_allow_html=True,
            )
            badge_row: list[str] = []
            if tier3_triggered:
                badge_row.append(render_badge("Đã kích hoạt Tầng 3", "#FFFBEB", "#FDE68A", "#92400E", "alert"))
            if inj_count > 0:
                badge_row.append(
                    render_badge(f"Prompt Injection: {inj_count} lượt", "#FEF2F2", "#FECACA", "#991B1B", "shield")
                )
            if parse_err_count > 0:
                badge_row.append(
                    render_badge(f"SymPy parse_error: {parse_err_count} lượt", "#FFFBEB", "#FDE68A", "#92400E", "alert")
                )
            for fl in contradiction_flags:
                badge_row.append(render_badge(fl, "#FEF2F2", "#FECACA", "#991B1B"))
            for fl in ocr_flags:
                badge_row.append(render_badge(f"OCR:{fl}", "#FFFBEB", "#FDE68A", "#92400E"))

            st.markdown(
                f'<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:0.65rem;">{"".join(badge_row)}</div>',
                unsafe_allow_html=True,
            )
            for fl in dict.fromkeys(contradiction_flags + ocr_flags):
                st.markdown(f"- **{fl}**: {humanize_flag(fl)}")
    else:
        st.success("Phiên làm bài sạch — không ghi nhận cờ mâu thuẫn, lỗi parse SymPy hay dấu hiệu Prompt Injection.")

    # 3. Original Problem + Initial Submission + OCR Evidence
    ev_col1, ev_col2 = st.columns([1.15, 1.0], gap="medium")
    with ev_col1:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("book", "#1E3A5F", 14)} Đề bài gốc & Bài nộp ban đầu</div>',
                unsafe_allow_html=True,
            )
            if problem:
                st.markdown(format_math_markdown(problem.get("prompt_latex", "")))
                st.caption("Đáp án chuẩn của bài gốc:")
                render_latex_preview(problem.get("expected_answer_latex", ""))
            st.divider()
            st.caption("Đáp án LaTeX sinh viên nộp ban đầu:")
            sub_latex = session.get("submitted_answer_latex", "")
            if sub_latex:
                render_latex_preview(sub_latex)
                st.code(sub_latex, language="latex")
            else:
                st.caption("(Trống)")

            init_sympy = session.get("initial_sympy_status", "skipped")
            st.markdown(render_sympy_badge(init_sympy), unsafe_allow_html=True)

            if session.get("submitted_reasoning"):
                st.caption("Lập luận / bước làm nộp ban đầu:")
                st.markdown(f"> {session['submitted_reasoning']}")

    with ev_col2:
        with st.container(border=True):
            st.markdown(
                f'<div class="socra-eyebrow">{svg_icon("camera", "#1E3A5F", 14)} Minh chứng OCR & Ảnh viết tay</div>',
                unsafe_allow_html=True,
            )
            ocr_res = session.get("ocr_result")
            img_path = session.get("ocr_image_path")
            if ocr_res:
                if img_path and Path(img_path).exists():
                    st.image(img_path, caption=Path(img_path).name, width="stretch")
                ocr_badges = []
                if ocr_res.get("needs_manual_confirm"):
                    ocr_badges.append(render_badge("Cần xác nhận thủ công", "#FFFBEB", "#FDE68A", "#92400E"))
                if ocr_res.get("sympy_unparseable"):
                    ocr_badges.append(render_badge("SymPy chưa parse được", "#FEF2F2", "#FECACA", "#991B1B"))
                if ocr_badges:
                    st.markdown(" ".join(ocr_badges), unsafe_allow_html=True)

                st.caption(f"OCR final_answer_latex: `{ocr_res.get('final_answer_latex') or '(trống)'}`")
                steps = ocr_res.get("steps") or []
                if steps:
                    for s in steps:
                        conf = float(s.get("confidence", 0.0)) * 100.0
                        st.markdown(
                            f"- **Bước {s.get('step_no', '?')}** ({conf:.0f}%): {s.get('text', '')} "
                            + (f"`{s.get('latex')}`" if s.get("latex") else "")
                        )
                else:
                    st.caption("Không có bước giải nào được OCR trích xuất.")
            else:
                st.info("Sinh viên nộp trực tiếp bằng LaTeX (không sử dụng OCR ảnh viết tay).")

    # 4. Turn-by-turn 3-Tier Audit Log
    st.markdown("#### Minh chứng chi tiết từng lượt hỏi-đáp (Tầng 1 / 2 / 3)")
    student_turns = [t for t in turns if t.get("role") == "student"]
    system_turns_by_tier = {t["tier"]: t for t in turns if t.get("role") == "system"}

    if not student_turns:
        st.info("Phiên này chưa có lượt trả lời nào của sinh viên.")
    else:
        for turn in student_turns:
            tier_no = turn["tier"]
            sys_turn = system_turns_by_tier.get(tier_no, {})
            badges = [render_badge(f"Tầng {tier_no}", "#EFF6FF", "#BFDBFE", "#1E3A5F")]
            if tier_no in (2, 3):
                badges.append(render_sympy_badge(turn.get("sympy_status", "skipped")))
            if turn.get("rubric_score") is not None:
                badges.append(render_badge(f"Rubric {turn['rubric_score']}/2", "#F1F5F9", "#CBD5E1", "#334155"))
            if turn.get("reasoning_valid") is False:
                badges.append(render_badge("Lập luận sai bản chất", "#FEF2F2", "#FECACA", "#991B1B", "xcircle"))
            if turn.get("contradiction_detected"):
                badges.append(render_badge("Phát hiện mâu thuẫn", "#FEF2F2", "#FECACA", "#991B1B", "alert"))
            if turn.get("injection_flagged"):
                badges.append(render_badge("Cờ Prompt Injection", "#FEF2F2", "#FECACA", "#991B1B", "shield"))
            if turn.get("pii_redacted"):
                badges.append(render_badge("Đã ẩn danh PII", "#F1F5F9", "#CBD5E1", "#475569"))

            with st.container(border=True):
                st.markdown(
                    f'<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:0.5rem;">{"".join(badges)}</div>',
                    unsafe_allow_html=True,
                )

                q_text = turn.get("prompt_text") or sys_turn.get("prompt_text") or ""
                if q_text:
                    variant_tag = f" (`{turn['variant_id']}`)" if turn.get("variant_id") else ""
                    st.markdown(f"**Câu hỏi hệ thống{variant_tag}:**")
                    st.markdown(format_math_markdown(q_text))

                t_col1, t_col2 = st.columns(2, gap="medium")
                with t_col1:
                    st.caption("Bài làm / Lập luận sinh viên:")
                    if turn.get("student_answer_latex"):
                        render_latex_preview(turn["student_answer_latex"])
                        st.code(turn["student_answer_latex"], language="latex")
                    if turn.get("student_reasoning"):
                        st.markdown(f"> {turn['student_reasoning']}")
                with t_col2:
                    st.caption("Đối chiếu SymPy & Nhận xét Rubric:")
                    if tier_no in (2, 3) and turn.get("expected_answer_latex"):
                        st.markdown(f"- **Đáp án chuẩn biến thể:** `{turn['expected_answer_latex']}` (`{turn.get('check_type', '')}`)")
                        st.markdown(
                            f"- **SymPy verdict:** `{turn.get('sympy_status')}` "
                            f"({float(turn.get('sympy_time_ms') or 0.0):.1f} ms) — {turn.get('sympy_detail') or ''}"
                        )
                    if turn.get("llm_feedback"):
                        st.markdown(f"- **Nhận xét Rubric:** {turn['llm_feedback']}")
                    if turn.get("injection_flags"):
                        st.markdown(f"- **Injection flags:** `{', '.join(turn['injection_flags'])}`")

    # 5. Final Score Summary
    with st.container(border=True):
        st.markdown(
            f'<div class="socra-eyebrow">{svg_icon("graduation", "#1E3A5F", 14)} Kết luận đánh giá cuối cùng</div>',
            unsafe_allow_html=True,
        )
        t1 = float(evaluation.get("tier1_score", 0.0))
        t2 = float(evaluation.get("tier2_score", 0.0))
        t3 = evaluation.get("tier3_score")
        score_line = f"Tầng 1: **{t1:.2f}** · Tầng 2: **{t2:.2f}**"
        if t3 is not None:
            score_line += f" · Tầng 3: **{float(t3):.2f}**"
        score_line += f" · Tổng hợp: **{final_score:.2f} / 1.00** → **{meta['label']}**"
        st.markdown(score_line)
        if evaluation.get("summary_feedback"):
            st.info(evaluation["summary_feedback"])


# ---------------------------------------------------------------------------
# Entrypoint called from `src/ui/app.py`
# ---------------------------------------------------------------------------

def render_teacher_dashboard(client: SocraApiClient) -> None:
    """Render the Teacher Dashboard reading live data from SQLite via `SocraApiClient`."""
    render_page_header(
        eyebrow="Cổng Giảng viên · Phân tích & Minh chứng lớp học",
        title="Bảng theo dõi mức độ hiểu cả lớp",
        subtitle="Tổng hợp kết quả vấn đáp 3 tầng từ cơ sở dữ liệu SQLite, phân loại Hiểu / Chưa chắc / Chưa hiểu và tra cứu đầy đủ minh chứng từng phiên.",
        icon="bar_chart",
    )

    # Fetch unfiltered overview first for class KPIs
    all_sessions = client.list_class_sessions()

    total = len(all_sessions)
    cnt_hieu = sum(1 for r in all_sessions if r.get("understanding_level") == "Hieu")
    cnt_cc = sum(1 for r in all_sessions if r.get("understanding_level") == "ChuaChac")
    cnt_ch = sum(1 for r in all_sessions if r.get("understanding_level") == "ChuaHieu")
    cnt_alert = sum(1 for r in all_sessions if r.get("has_alert"))

    k1, k2, k3, k4, k5 = st.columns(5, gap="small")
    with k1:
        render_kpi_card("Tổng phiên", str(total), "Đã hoàn tất trong SQLite", "#1E3A5F")
    with k2:
        pct = f"{(cnt_hieu / total * 100):.0f}%" if total else "0%"
        render_kpi_card("Hiểu", str(cnt_hieu), f"{pct} tổng số phiên", "#15803D")
    with k3:
        pct = f"{(cnt_cc / total * 100):.0f}%" if total else "0%"
        render_kpi_card("Chưa chắc", str(cnt_cc), f"{pct} cần lưu ý", "#B45309")
    with k4:
        pct = f"{(cnt_ch / total * 100):.0f}%" if total else "0%"
        render_kpi_card("Chưa hiểu", str(cnt_ch), f"{pct} cần hỗ trợ", "#B91C1C")
    with k5:
        render_kpi_card("Có cảnh báo", str(cnt_alert), "Cần rà soát", "#475569")

    st.markdown("")
    _render_distribution_bar(cnt_hieu, cnt_cc, cnt_ch)

    # Filter bar (2 clean rows so labels & refresh button never clip on narrow viewports)
    with st.container(border=True):
        r1_c1, r1_c2, r1_c3 = st.columns(3, gap="medium")
        with r1_c1:
            subj_choice = st.selectbox(
                "Môn học",
                options=["all", "calculus", "algebra"],
                format_func=lambda s: "Tất cả môn" if s == "all" else SUBJECT_LABELS[s],
                key="td_filter_subject",
            )
        with r1_c2:
            level_choice = st.selectbox(
                "Mức độ hiểu",
                options=["all", "Hieu", "ChuaChac", "ChuaHieu"],
                format_func=lambda lv: "Tất cả mức" if lv == "all" else LEVEL_META[lv]["label"],
                key="td_filter_level",
            )
        with r1_c3:
            flag_choice = st.selectbox(
                "Cờ cảnh báo",
                options=["all", "flagged"],
                format_func=lambda v: "Tất cả phiên" if v == "all" else "Chỉ phiên có cảnh báo",
                key="td_filter_flags",
            )

        r2_c1, r2_c2 = st.columns([3.2, 1.0], gap="medium")
        with r2_c1:
            search_q = st.text_input(
                "Tìm theo mã đề / SV / phiên",
                placeholder="Ví dụ: CALC_01, ALG_04, sv_001...",
                key="td_filter_search",
            )
        with r2_c2:
            st.markdown("<div style='height:1.72rem;'></div>", unsafe_allow_html=True)
            if st.button("Làm mới dữ liệu", width="stretch", key="td_refresh_btn"):
                st.rerun()

    filtered = client.list_class_sessions(
        subject=None if subj_choice == "all" else subj_choice,
        level=None if level_choice == "all" else level_choice,
        only_flagged=(flag_choice == "flagged"),
        search_query=search_q,
    )

    if not all_sessions:
        st.info(
            "Chưa có phiên vấn đáp nào hoàn tất trong cơ sở dữ liệu SQLite. "
            "Hãy chuyển sang mục **Sinh viên** để thực hiện một phiên nộp bài và kết thúc (`finish_session`), "
            "dữ liệu sẽ tự động hiển thị tại đây."
        )
        return

    if not filtered:
        st.warning("Không có phiên nào khớp với bộ lọc hiện tại. Hãy nới lỏng điều kiện lọc để xem thêm.")
        return

    # Build clean DataFrame for class table
    table_rows: list[dict[str, Any]] = []
    for item in filtered:
        lvl = item.get("understanding_level", "ChuaHieu")
        flags_list: list[str] = []
        if item.get("contradiction_flags"):
            flags_list.extend(item["contradiction_flags"])
        if int(item.get("injection_count") or 0) > 0:
            flags_list.append(f"INJECTION({item['injection_count']})")
        if int(item.get("sympy_parse_error_count") or 0) > 0:
            flags_list.append(f"PARSE_ERR({item['sympy_parse_error_count']})")
        if item.get("ocr_error_flags"):
            flags_list.extend([f"OCR:{f}" for f in item["ocr_error_flags"]])

        t3_val = item.get("tier3_score")
        table_rows.append(
            {
                "Mã phiên": item["session_id"],
                "Sinh viên": item["user_id"],
                "Mã đề": item["problem_id"],
                "Môn": SUBJECT_LABELS.get(item["subject"], item["subject"]),
                "Nộp bài": _SUBMISSION_MODE_LABELS.get(item.get("submission_mode", "text"), item.get("submission_mode")),
                "Tầng 1": round(float(item.get("tier1_score", 0.0)), 2),
                "Tầng 2": round(float(item.get("tier2_score", 0.0)), 2),
                "Tầng 3": round(float(t3_val), 2) if t3_val is not None else None,
                "Tổng điểm": round(float(item.get("final_score", 0.0)), 2),
                "Mức độ": LEVEL_META.get(lvl, LEVEL_META["ChuaHieu"])["label"],
                "Bật T3": "Có" if item.get("tier3_triggered") else "Không",
                "Cảnh báo": ", ".join(flags_list) if flags_list else "Không",
                "Thời gian (s)": round(float(item.get("total_duration_ms", 0.0)) / 1000.0, 1),
            }
        )

    st.markdown(f"#### Danh sách phiên cả lớp ({len(filtered)} phiên)")
    df = pd.DataFrame(table_rows)
    st.dataframe(df, width="stretch", hide_index=True)

    # Detailed Session Evidence Selector
    st.markdown("---")
    st.markdown("#### Tra cứu minh chứng chi tiết từng phiên")

    session_options = [r["session_id"] for r in filtered]
    row_by_sid = {r["session_id"]: r for r in filtered}

    selected_sid = st.selectbox(
        "Chọn phiên vấn đáp để xem đầy đủ minh chứng (bài nộp, OCR, 3 tầng, SymPy, rubric & cảnh báo)",
        options=session_options,
        format_func=lambda sid: (
            f"{sid} | {row_by_sid[sid]['problem_id']} "
            f"| {LEVEL_META.get(row_by_sid[sid]['understanding_level'], LEVEL_META['ChuaHieu'])['label']} "
            f"({float(row_by_sid[sid]['final_score']):.2f}) "
            f"| SV: {row_by_sid[sid]['user_id']}"
            + (" [CÓ CẢNH BÁO]" if row_by_sid[sid].get("has_alert") else "")
        ),
        key="td_selected_session_id",
    )

    if selected_sid:
        evidence = client.get_session_evidence(selected_sid)
        if evidence is None:
            st.error("Không tìm thấy dữ liệu chi tiết cho phiên đã chọn.")
        else:
            _render_session_evidence(evidence)


if __name__ == "__main__":  # pragma: no cover - direct run safety
    from src.ui.styles import inject_academic_css

    st.set_page_config(page_title="Socra — Giảng viên", layout="wide")
    inject_academic_css()
    render_teacher_dashboard(SocraApiClient())
