"""Phase 7.2A: Multi-format Hybrid Exam UI for Students (MCQ + True/False + Essay + Focal Oral).

All backend operations go strictly through `SocraApiClient` (`client.exams` and `client.submit_answer`).
No answers, explanations, rubrics, or subtopics are ever shown while the student is taking the exam.
"""

from __future__ import annotations

import html
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Optional

import streamlit as st

from src.ui.api_client import DuplicateTurnError, SocraApiClient
from src.ui.styles import (
    DIFFICULTY_LABELS,
    SUBJECT_LABELS,
    TIER_LABELS,
    TOPIC_LABELS,
    chip,
    chip_row,
    format_math_markdown,
    format_percent,
    inline_math,
    level_of,
    level_tag,
    plain_markdown,
    render_latex_preview,
    render_live_countdown,
    render_notice,
    render_page_header,
    sanitize_error_message,
    scroll_to_top,
    steps_html,
    student_feedback,
    sympy_chip,
)

SLA_SECONDS = 600

_CRITERION_META: dict[str, tuple[str, str, str]] = {
    "MANDATORY_TEACHER": ("Bắt buộc (GV)", "blue", "lock"),
    "OBJECTIVE_WEAK_TOPIC": ("Sai phần khách quan", "chuahieu", "alert"),
    "HIGH_RISK_OR_WRONG_ESSAY": ("Tự luận trọng tâm", "chuachac", "alert"),
}

_STATUS_LABELS: dict[str, tuple[str, str, str]] = {
    "in_progress": ("Đang làm viết", "chuachac", "clock"),
    "objective_submitted": ("Chờ vấn đáp", "blue", "clock"),
    "oral_in_progress": ("Đang vấn đáp", "blue", "clock"),
    "completed": ("Đã hoàn thành", "hieu", "check"),
}

_RUBRIC_TONES = {2: "hieu", 1: "chuachac", 0: "chuahieu"}


# ---------------------------------------------------------------------------
# Isolated Session State (`ef_` prefix)
# ---------------------------------------------------------------------------

def _init_exam_state() -> None:
    defaults: dict[str, Any] = {
        "ef_stage": "select",  # select | taking | written_review | oral | completed
        "ef_owner_user_id": None,
        "ef_exam_id": None,
        "ef_exam_payload": None,
        "ef_attempt_id": None,
        "ef_written_result": None,
        "ef_active_oral_problem_id": None,
        "ef_oral_session_id": None,
        "ef_oral_started_at": None,
        "ef_oral_problem_prompt": "",
        "ef_oral_current_tier": 1,
        "ef_oral_question_latex": "",
        "ef_oral_active_variant": None,
        "ef_oral_ready_to_finish": False,
        "ef_oral_tier3_triggered": False,
        "ef_oral_tier3_reason": None,
        "ef_oral_turn_history": [],
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _reset_exam_flow(owner_uid: Optional[str] = None) -> None:
    for key in list(st.session_state.keys()):
        if key.startswith("ef_"):
            del st.session_state[key]
    _init_exam_state()
    st.session_state["ef_owner_user_id"] = owner_uid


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


def _exam_flow_steps(stage: str) -> list[tuple[str, str]]:
    order = ["select", "taking", "oral", "completed"]
    mapped = "oral" if stage in ("written_review", "oral") else stage
    idx = order.index(mapped) if mapped in order else 0
    labels = ["Chọn đề", "Làm bài viết", "Vấn đáp trọng tâm", "Tổng kết"]
    steps: list[tuple[str, str]] = []
    for i, label in enumerate(labels):
        if i < idx:
            steps.append((label, "done"))
        elif i == idx:
            steps.append((label, "active"))
        else:
            steps.append((label, "pending"))
    return steps


def _scope_chip(scope: str, class_code: Optional[str] = None) -> str:
    if scope == "class":
        label = f"Kho riêng · {class_code}" if class_code else "Kho riêng theo lớp"
        return chip(label, "blue", "lock")
    return chip("Kho đề chung", "hieu", "check")


def _criterion_chips(codes: list[str]) -> str:
    chips = []
    for code in codes:
        label, tone, icon = _CRITERION_META.get(code, (code, "", "alert"))
        chips.append(chip(label, tone, icon))
    return chip_row(chips) if chips else ""


# ---------------------------------------------------------------------------
# Stage 1: Select Exam + Student Attempt History
# ---------------------------------------------------------------------------

def _render_select_stage(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    render_page_header(
        "Bài thi hỗn hợp & Vấn đáp trọng tâm",
        "Làm phần Trắc nghiệm, Đúng/Sai và Tự luận; hệ thống chấm tự động phần khách quan và chọn câu trọng tâm để vấn đáp 2–3 tầng.",
        steps=_exam_flow_steps("select"),
    )

    uid = str(current_user["user_id"])
    enrolled_classes = (
        client.list_student_classes(uid, actor=current_user)
        if current_user.get("role") == "student"
        else client.list_classes(actor=current_user)
    )
    class_map = {str(c["class_id"]): c for c in enrolled_classes}

    with st.container(key="sc_filters_ef", horizontal=True, vertical_alignment="bottom"):
        subject_filter = st.selectbox(
            "Môn học",
            options=["all", *SUBJECT_LABELS],
            format_func=lambda s: "Tất cả môn" if s == "all" else SUBJECT_LABELS[s],
            key="ef_filter_subject",
            width=210,
        )
        class_opts = ["all", *class_map]
        class_filter = st.selectbox(
            "Phạm vi lớp học phần",
            options=class_opts,
            format_func=lambda cid: (
                "Tất cả (Kho chung + lớp của tôi)"
                if cid == "all"
                else f"{class_map[cid]['class_code']} — {class_map[cid]['class_name']}"
            ),
            key="ef_filter_class",
            width=320,
        )

    exams = client.exams.list_exams_for_user(
        actor=current_user,
        subject=None if subject_filter == "all" else subject_filter,
        class_id=None if class_filter == "all" else class_filter,
    )

    st.html(
        f'<div class="sc-titleline"><h2>Đề thi khả dụng</h2>'
        f"<span>{len(exams)} đề thi</span></div>"
    )

    if not exams:
        st.info("Chưa có bài thi nào khớp bộ lọc. Hãy thử đổi môn học hoặc liên hệ giảng viên.")
    else:
        for exam in exams:
            eid = str(exam["exam_id"])
            counts = exam.get("item_counts") or {}
            subj_name = SUBJECT_LABELS.get(str(exam.get("subject") or ""), str(exam.get("subject") or ""))
            desc = str((exam.get("config") or {}).get("description") or "")
            summary_chips = [
                _scope_chip(str(exam.get("scope") or "shared"), exam.get("class_code")),
                chip(subj_name),
                chip(f"{counts.get('mcq', 0)} Trắc nghiệm"),
                chip(f"{counts.get('true_false', 0)} Đúng/Sai"),
                chip(f"{counts.get('essay', 0)} Tự luận"),
            ]
            with st.container(key=f"sc_read_ef_exam_{eid}"):
                col_info, col_act = st.columns([3.2, 1], gap="medium")
                with col_info:
                    st.html(
                        f'<div class="sc-titleline"><h3>{html.escape(str(exam["title"]))}</h3>'
                        f"<span>{html.escape(eid)}</span></div>"
                        f"{chip_row(summary_chips)}"
                        + (f'<p class="sc-note" style="margin-top:0.5rem">{html.escape(desc)}</p>' if desc else "")
                    )
                with col_act:
                    st.html('<p class="sc-fieldlabel">&nbsp;</p>')
                    if st.button(
                        "Bắt đầu làm bài",
                        type="primary",
                        width="stretch",
                        key=f"ef_btn_start_{eid}",
                    ):
                        try:
                            exam_payload = client.exams.get_exam_for_taking(eid, actor=current_user)
                            attempt = client.exams.start_exam_attempt(eid, actor=current_user)
                            st.session_state["ef_exam_id"] = eid
                            st.session_state["ef_exam_payload"] = exam_payload
                            st.session_state["ef_attempt_id"] = attempt["attempt_id"]
                            st.session_state["ef_written_result"] = None
                            st.session_state["ef_stage"] = "taking"
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))

    # Student's own exam attempt history
    attempts = client.exams.list_student_attempts(uid, actor=current_user, limit=15)
    st.divider()
    st.html(
        f'<div class="sc-titleline"><h2>Lịch sử bài thi của bạn</h2>'
        f"<span>{len(attempts)} lượt làm</span></div>"
    )
    if not attempts:
        st.caption("Bạn chưa hoàn thành bài thi hỗn hợp nào.")
        return

    rows_html = []
    for att in attempts:
        st_label, st_tone, st_icon = _STATUS_LABELS.get(
            str(att.get("status") or ""), (str(att.get("status") or ""), "", "minus")
        )
        obj_txt = f"{float(att.get('objective_score') or 0.0):g}/{float(att.get('objective_max') or 0.0):g}"
        tot_val = att.get("total_score")
        tot_txt = f"{float(tot_val):.1f}/10" if tot_val is not None else "—"
        rows_html.append(
            "<tr>"
            f"<td><strong>{html.escape(str(att.get('exam_title') or att.get('exam_id') or ''))}</strong></td>"
            f"<td>{html.escape(SUBJECT_LABELS.get(str(att.get('subject') or ''), ''))}</td>"
            f"<td>{chip(st_label, st_tone, st_icon)}</td>"
            f'<td class="num">{html.escape(obj_txt)}</td>'
            f'<td class="num"><strong>{html.escape(tot_txt)}</strong></td>'
            "</tr>"
        )
    st.html(
        '<table class="sc-meters"><thead><tr>'
        '<th scope="col">Bài thi</th><th scope="col">Môn</th>'
        '<th scope="col">Trạng thái</th><th scope="col" class="num">Phần khách quan</th>'
        '<th scope="col" class="num">Điểm tổng</th>'
        f'</tr></thead><tbody>{"".join(rows_html)}</tbody></table>'
    )


# ---------------------------------------------------------------------------
# Stage 2: Taking the Hybrid Exam (Strict Anti-Leak)
# ---------------------------------------------------------------------------

def _render_taking_stage(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    exam: dict[str, Any] = st.session_state.get("ef_exam_payload") or {}
    attempt_id = str(st.session_state.get("ef_attempt_id") or "")
    if not exam or not attempt_id:
        _reset_exam_flow(str(current_user["user_id"]))
        st.rerun()
        return

    items: list[dict[str, Any]] = exam.get("items") or []
    mcq_items = [it for it in items if it.get("item_type") == "mcq"]
    tf_items = [it for it in items if it.get("item_type") == "true_false"]
    essay_items = [it for it in items if it.get("item_type") == "essay"]

    render_page_header(
        str(exam.get("title") or "Bài thi hỗn hợp"),
        "Hoàn thành các phần bên dưới rồi bấm Nộp bài viết. Đáp án chuẩn và rubric được bảo mật trong suốt quá trình làm bài.",
        steps=_exam_flow_steps("taking"),
    )
    st.html(
        chip_row(
            [
                _scope_chip(str(exam.get("scope") or "shared"), exam.get("class_code")),
                chip(SUBJECT_LABELS.get(str(exam.get("subject") or ""), "")),
                chip("Không hiển thị đáp án khi đang thi", "", "lock"),
            ]
        )
    )

    objective_answers: dict[str, str] = {}
    essay_answers: dict[str, dict[str, str]] = {}

    if mcq_items:
        st.html(f"<h2>Phần I — Trắc nghiệm ({len(mcq_items)} câu)</h2>")
        seen_mcq: Counter[str] = Counter()
        for idx, it in enumerate(mcq_items, start=1):
            qid = str(it["question_ref_id"])
            seen_mcq[qid] += 1
            ksuf = qid if seen_mcq[qid] == 1 else f"{qid}_{idx}"
            q = it.get("question") or {}
            opts = q.get("options") or []
            opt_keys = [str(o["key"]) for o in opts]
            opt_labels = {str(o["key"]): f"{o['key']}. {o['label']}" for o in opts}
            topic_vi = TOPIC_LABELS.get(str(q.get("topic") or ""), str(q.get("topic") or ""))
            diff_vi = DIFFICULTY_LABELS.get(str(q.get("difficulty") or ""), "")

            with st.container(key=f"sc_read_ef_mcq_{attempt_id}_{ksuf}"):
                st.html(
                    f'<div class="sc-titleline"><h3>Câu {idx}</h3>'
                    f"<span>{html.escape(topic_vi)} · {html.escape(diff_vi)} · {float(it.get('points', 1.0)):g} điểm</span></div>"
                )
                st.markdown(format_math_markdown(str(q.get("prompt_latex") or "")))
                choice = st.radio(
                    f"Chọn đáp án cho câu {idx}",
                    options=opt_keys,
                    index=None,
                    format_func=lambda k, m=opt_labels: m.get(k, k),
                    key=f"ef_ans_mcq_{attempt_id}_{ksuf}",
                    label_visibility="collapsed",
                )
                objective_answers[qid] = str(choice or "")

    if tf_items:
        st.html(f"<h2>Phần II — Đúng / Sai ({len(tf_items)} câu)</h2>")
        seen_tf: Counter[str] = Counter()
        for idx, it in enumerate(tf_items, start=1):
            qid = str(it["question_ref_id"])
            seen_tf[qid] += 1
            ksuf = qid if seen_tf[qid] == 1 else f"{qid}_{idx}"
            q = it.get("question") or {}
            opts = q.get("options") or [
                {"key": "True", "label": "Đúng"},
                {"key": "False", "label": "Sai"},
            ]
            opt_keys = [str(o["key"]) for o in opts]
            opt_labels = {str(o["key"]): str(o["label"]) for o in opts}
            topic_vi = TOPIC_LABELS.get(str(q.get("topic") or ""), str(q.get("topic") or ""))

            with st.container(key=f"sc_read_ef_tf_{attempt_id}_{ksuf}"):
                st.html(
                    f'<div class="sc-titleline"><h3>Nhận định {idx}</h3>'
                    f"<span>{html.escape(topic_vi)} · {float(it.get('points', 1.0)):g} điểm</span></div>"
                )
                st.markdown(format_math_markdown(str(q.get("prompt_latex") or "")))
                choice = st.radio(
                    f"Chọn Đúng hoặc Sai cho nhận định {idx}",
                    options=opt_keys,
                    index=None,
                    format_func=lambda k, m=opt_labels: m.get(k, k),
                    horizontal=True,
                    key=f"ef_ans_tf_{attempt_id}_{ksuf}",
                    label_visibility="collapsed",
                )
                objective_answers[qid] = str(choice or "")

    if essay_items:
        st.html(f"<h2>Phần III — Tự luận ({len(essay_items)} câu)</h2>")
        st.caption(
            "Sau khi nộp phần viết, hệ thống sẽ chọn tối đa 2 câu tự luận trọng tâm để bạn vấn đáp 2–3 tầng (đảm bảo thời lượng ≤ 10 phút)."
        )
        seen_essay: Counter[str] = Counter()
        for idx, it in enumerate(essay_items, start=1):
            pid = str(it["question_ref_id"])
            seen_essay[pid] += 1
            ksuf = pid if seen_essay[pid] == 1 else f"{pid}_{idx}"
            prob = it.get("question") or {}
            topic_vi = TOPIC_LABELS.get(str(prob.get("topic") or ""), str(prob.get("topic") or ""))
            diff_vi = DIFFICULTY_LABELS.get(str(prob.get("difficulty") or ""), "")
            badges = []
            if it.get("is_mandatory_oral") or prob.get("is_mandatory"):
                badges.append(chip("Trọng tâm vấn đáp", "blue", "lock"))

            with st.container(key=f"sc_read_ef_essay_{attempt_id}_{ksuf}"):
                st.html(
                    f'<div class="sc-titleline"><h3>Bài tự luận {idx} ({html.escape(pid)})</h3>'
                    f"<span>{html.escape(topic_vi)} · {html.escape(diff_vi)} · {float(it.get('points', 3.0)):g} điểm</span></div>"
                    + (chip_row(badges) if badges else "")
                )
                st.markdown(format_math_markdown(str(prob.get("prompt_latex") or "")))

            col_in, col_prev = st.columns(2, gap="medium")
            with col_in:
                ans_latex = st.text_input(
                    f"Đáp án cuối (LaTeX) — {pid}",
                    placeholder=r"Ví dụ: 1 hoặc \frac{1}{2} hoặc m \neq 2",
                    key=f"ef_essay_latex_{attempt_id}_{ksuf}",
                )
            with col_prev:
                st.html('<p class="sc-fieldlabel">Xem trước công thức</p>')
                render_latex_preview(ans_latex or "", key=f"ef_essay_{attempt_id}_{ksuf}")

            reasoning = st.text_area(
                f"Trình bày ngắn gọn cách làm — {pid}",
                placeholder="Nêu công thức, điều kiện áp dụng và các bước biến đổi chính...",
                height=96,
                key=f"ef_essay_reason_{attempt_id}_{ksuf}",
            )
            essay_answers[pid] = {
                "answer_latex": (ans_latex or "").strip(),
                "reasoning": (reasoning or "").strip(),
            }

    feedback = st.container()
    with st.container(key=f"sc_actions_ef_submit_{attempt_id}", horizontal=True):
        cancel_clicked = st.button("Quay lại danh sách đề", key="ef_btn_cancel_taking")
        submit_clicked = st.button(
            "Nộp bài viết & Chấm tự động",
            type="primary",
            key="ef_btn_submit_written",
        )

    if cancel_clicked:
        _reset_exam_flow(str(current_user["user_id"]))
        st.rerun()
    elif submit_clicked:
        with feedback:
            try:
                result = client.exams.submit_exam_written(
                    attempt_id=attempt_id,
                    actor=current_user,
                    objective_answers=objective_answers,
                    essay_answers=essay_answers,
                )
                st.session_state["ef_written_result"] = result
                if result.get("oral_targets"):
                    st.session_state["ef_stage"] = "written_review"
                else:
                    client.sync_learning_loop(
                        user_id=str(current_user["user_id"]),
                        subject=str(exam.get("subject") or "") or None,
                        actor=current_user,
                    )
                    st.session_state["ef_stage"] = "completed"
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Stage 3: Written Results & Focal Oral Selection Review
# ---------------------------------------------------------------------------

def _render_written_review_stage(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    attempt_id = str(st.session_state.get("ef_attempt_id") or "")
    written = st.session_state.get("ef_written_result") or {}
    detail = client.exams.get_attempt_detail(attempt_id, actor=current_user) if attempt_id else None
    if not detail:
        _reset_exam_flow(str(current_user["user_id"]))
        st.rerun()
        return

    attempt = detail["attempt"]
    oral_targets: list[dict[str, Any]] = attempt.get("oral_selection") or []
    oral_sessions = detail.get("oral_sessions") or []
    oral_by_pid = {str(s["problem_id"]): s for s in oral_sessions}

    render_page_header(
        "Kết quả phần viết & Câu hỏi vấn đáp trọng tâm",
        str(attempt.get("exam_title") or ""),
        steps=_exam_flow_steps("written_review"),
    )

    obj_score = float(attempt.get("objective_score") or 0.0)
    obj_max = float(attempt.get("objective_max") or 0.0)
    obj_pct = (obj_score / obj_max) if obj_max > 0 else 0.0

    with st.container(key="sc_read_ef_obj_summary"):
        st.html(
            '<div class="sc-titleline"><h2>Điểm phần khách quan (chấm tự động)</h2>'
            f"<span><strong>{obj_score:g} / {obj_max:g} điểm ({format_percent(obj_pct)})</strong></span></div>"
        )
        obj_results = written.get("objective_results") or []
        if obj_results:
            for idx, r in enumerate(obj_results, start=1):
                if r["is_correct"] is True:
                    status_chip = chip("Đúng", "hieu", "check")
                elif r["is_correct"] is False:
                    status_chip = chip("Chưa đúng", "chuahieu", "cross")
                else:
                    status_chip = chip("Bỏ trống (không tính vào mẫu số lỗ hổng)", "chuachac", "minus")
                st.html(
                    f'<div class="sc-titleline"><h3>Câu {idx} ({html.escape(r["question_id"])})</h3>'
                    f"<div>{status_chip}</div></div>"
                )
                st.markdown(format_math_markdown(str(r.get("prompt_latex") or "")))
                ans_shown = r.get("student_answer") or "Để trống"
                st.markdown(
                    f"**Bạn chọn:** `{ans_shown}` · **Đáp án đúng:** `{r.get('correct_option', '')}`"
                )
                if r.get("explanation"):
                    st.caption(f"Giải thích: {r['explanation']}")

    st.html(
        f'<div class="sc-titleline" style="margin-top:1.25rem"><h2>Câu tự luận trọng tâm được chọn để vấn đáp</h2>'
        f"<span>{len(oral_targets)} câu (tối đa 2 câu để giữ phiên ≤ 10 phút)</span></div>"
    )
    st.caption(
        "Hệ thống chọn lọc câu vấn đáp theo 3 tiêu chí minh bạch: (1) Câu bắt buộc của giảng viên, "
        "(2) Chuyên đề có câu sai ở phần khách quan, và (3) Bài tự luận sai/nghi ngờ hoặc mức trọng tâm."
    )

    all_done = bool(oral_targets)
    for target in oral_targets:
        pid = str(target["problem_id"])
        topic_vi = TOPIC_LABELS.get(str(target.get("topic") or ""), str(target.get("topic") or ""))
        oral_info = oral_by_pid.get(pid)
        is_completed = bool(oral_info and oral_info.get("status") == "completed")
        if not is_completed:
            all_done = False

        with st.container(key=f"sc_read_ef_target_{pid}"):
            col_t, col_btn = st.columns([3, 1.15], gap="medium")
            with col_t:
                st.html(
                    f'<div class="sc-titleline"><h3>Đề {html.escape(pid)} — {html.escape(topic_vi)}</h3>'
                    f"<div>{chip('Đã vấn đáp xong', 'hieu', 'check') if is_completed else chip('Chờ vấn đáp', 'blue', 'clock')}</div></div>"
                    f"{_criterion_chips(target.get('criteria_codes') or [])}"
                    f'<p style="margin-top:0.4rem">{html.escape(str(target.get("reason_vi") or ""))}</p>'
                )
                if is_completed and oral_info:
                    lvl = str(oral_info.get("understanding_level") or "ChuaHieu")
                    sc = float(oral_info.get("final_score") or 0.0)
                    st.html(f"<div>{level_tag(lvl)} · <strong>{format_percent(sc)}</strong></div>")
            with col_btn:
                st.html('<p class="sc-fieldlabel">&nbsp;</p>')
                if not is_completed:
                    if st.button(
                        f"Vấn đáp {pid}",
                        type="primary",
                        width="stretch",
                        key=f"ef_btn_start_oral_{pid}",
                    ):
                        try:
                            resp = client.exams.start_oral_for_attempt_item(
                                attempt_id=attempt_id,
                                problem_id=pid,
                                actor=current_user,
                            )
                            st.session_state["ef_active_oral_problem_id"] = pid
                            st.session_state["ef_oral_session_id"] = resp.session_id
                            st.session_state["ef_oral_started_at"] = resp.started_at
                            st.session_state["ef_oral_problem_prompt"] = resp.problem_prompt_latex
                            st.session_state["ef_oral_current_tier"] = resp.current_tier
                            st.session_state["ef_oral_question_latex"] = resp.tier1_question
                            st.session_state["ef_oral_active_variant"] = None
                            st.session_state["ef_oral_ready_to_finish"] = False
                            st.session_state["ef_oral_tier3_triggered"] = False
                            st.session_state["ef_oral_tier3_reason"] = None
                            st.session_state["ef_oral_turn_history"] = []
                            st.session_state["ef_stage"] = "oral"
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(exc))

    with st.container(key="sc_actions_ef_review", horizontal=True):
        if all_done or attempt.get("status") == "completed":
            if st.button("Xem tổng kết bài thi", type="primary", key="ef_btn_view_summary"):
                if attempt.get("status") != "completed":
                    client.exams.finalize_exam_attempt(attempt_id, actor=current_user)
                client.sync_learning_loop(
                    user_id=str(current_user["user_id"]),
                    subject=str(attempt.get("subject") or "") or None,
                    actor=current_user,
                )
                st.session_state["ef_stage"] = "completed"
                st.rerun()
        elif st.button("Kết thúc sớm & Lưu điểm hiện tại", key="ef_btn_finalize_early"):
            client.exams.finalize_exam_attempt(attempt_id, actor=current_user)
            client.sync_learning_loop(
                user_id=str(current_user["user_id"]),
                subject=str(attempt.get("subject") or "") or None,
                actor=current_user,
            )
            st.session_state["ef_stage"] = "completed"
            st.rerun()


# ---------------------------------------------------------------------------
# Stage 4: 2-3 Tier Oral Defense on Selected Focal Essay Item
# ---------------------------------------------------------------------------

def _render_oral_stage(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    attempt_id = str(st.session_state.get("ef_attempt_id") or "")
    sid = str(st.session_state.get("ef_oral_session_id") or "")
    pid = str(st.session_state.get("ef_active_oral_problem_id") or "")
    if not attempt_id or not sid:
        st.session_state["ef_stage"] = "written_review"
        st.rerun()
        return

    tier = int(st.session_state.get("ef_oral_current_tier", 1))
    ready = bool(st.session_state.get("ef_oral_ready_to_finish", False))
    tier3 = bool(st.session_state.get("ef_oral_tier3_triggered", False))
    started_at = st.session_state.get("ef_oral_started_at")
    timed_out = _remaining_sla_seconds(started_at) <= 0
    locked = ready or timed_out

    oral_steps: list[tuple[str, str]] = [
        ("Tầng 1", "done" if tier > 1 or ready else "active"),
        ("Tầng 2", "done" if tier > 2 or ready else ("active" if tier == 2 else "pending")),
    ]
    if tier3:
        oral_steps.append(("Tầng 3", "done" if ready else ("active" if tier == 3 else "pending")))

    with st.container(key="sc_exambar", horizontal=True, vertical_alignment="center"):
        st.html(
            f'<div class="sc-exambar"><h1>Vấn đáp câu trọng tâm {html.escape(pid)}'
            f"<small>Mã phiên {html.escape(sid)}</small></h1>"
            f"{steps_html(oral_steps, label='Tiến độ vấn đáp')}</div>"
        )
        render_live_countdown(str(started_at or ""), total_seconds=SLA_SECONDS, stopped=locked)

    with st.container(key="sc_statement_ef_oral"):
        st.html('<p class="sc-subhead">Đề bài gốc</p>')
        st.markdown(format_math_markdown(str(st.session_state.get("ef_oral_problem_prompt") or "")))

    # Completed turn feedback history (never leaks expected answer)
    for idx, turn in enumerate(st.session_state.get("ef_oral_turn_history") or [], start=1):
        t_no = int(turn["tier"])
        r_score = int(turn.get("rubric_score") or 0)
        tone = _RUBRIC_TONES.get(r_score, "chuachac")
        lead = f"Tầng {t_no} ({TIER_LABELS.get(t_no, '')}) — Rubric {r_score}/2"
        fb = plain_markdown(student_feedback(str(turn.get("feedback") or "")))
        render_notice(f"ef_hist_{sid}_{t_no}_{idx}", tone, lead, fb)

    if locked:
        lead = "Đã hoàn thành lượt vấn đáp câu này" if ready else "Hết thời gian 10 phút"
        render_notice(
            f"ef_lock_{sid}",
            "hieu" if ready else "chuachac",
            lead,
            "Bấm nút bên dưới để chốt kết quả câu vấn đáp và cập nhật điểm bài thi.",
        )
        if st.button("Hoàn tất câu vấn đáp này", type="primary", key=f"ef_btn_complete_oral_{sid}"):
            try:
                res = client.exams.complete_oral_for_attempt_item(
                    attempt_id=attempt_id,
                    session_id=sid,
                    actor=current_user,
                )
                att_info = res.get("attempt") or {}
                client.sync_learning_loop(
                    user_id=str(current_user["user_id"]),
                    subject=str(att_info.get("subject") or "") or None,
                    actor=current_user,
                )
                st.session_state["ef_oral_session_id"] = None
                st.session_state["ef_active_oral_problem_id"] = None
                st.session_state["ef_stage"] = "completed" if res.get("all_orals_completed") else "written_review"
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))
        return

    with st.container(key=f"sc_question_ef_{sid}_{tier}"):
        st.html(
            f'<p class="sc-tierlabel">Tầng {tier} · {html.escape(TIER_LABELS.get(tier, ""))}</p>'
        )
        st.markdown(format_math_markdown(str(st.session_state.get("ef_oral_question_latex") or "")))

    ans_latex = ""
    if tier in (2, 3):
        col_in, col_prev = st.columns(2, gap="medium")
        with col_in:
            ans_latex = st.text_input(
                f"Đáp án bài biến thể Tầng {tier} (LaTeX)",
                placeholder=r"Nhập kết quả bằng LaTeX...",
                key=f"ef_oral_latex_{sid}_{tier}",
            )
        with col_prev:
            st.html('<p class="sc-fieldlabel">Xem trước công thức</p>')
            render_latex_preview(ans_latex or "", key=f"ef_oral_{sid}_{tier}")

    reasoning = st.text_area(
        "Giải thích của bạn" if tier == 1 else f"Lập luận ngắn cho Tầng {tier}",
        placeholder="Trình bày bản chất toán học, điều kiện áp dụng và lý do chọn bước biến đổi...",
        height=120,
        key=f"ef_oral_reason_{sid}_{tier}",
    )

    feedback = st.container()
    submit_tier = st.button(
        f"Gửi câu trả lời Tầng {tier}",
        type="primary",
        key=f"ef_btn_submit_oral_t{tier}",
    )

    if submit_tier:
        with feedback:
            if tier == 1 and not (reasoning or "").strip():
                st.warning("Viết câu trả lời giải thích trước khi gửi.")
                return
            if tier in (2, 3) and not (ans_latex or "").strip():
                st.warning("Nhập đáp án cuối của bài biến thể trước khi gửi.")
                return
            history = list(st.session_state.get("ef_oral_turn_history") or [])
            if any(int(t["tier"]) == tier for t in history):
                st.rerun()
                return
            try:
                resp = client.submit_answer(
                    session_id=sid,
                    answer_latex=(ans_latex or "").strip(),
                    reasoning_text=(reasoning or "").strip(),
                    expected_tier=tier,
                )
                history.append(
                    {
                        "tier": resp.completed_tier,
                        "rubric_score": resp.rubric_eval.score,
                        "feedback": resp.rubric_eval.feedback,
                        "sympy_status": resp.sympy_result.status,
                    }
                )
                st.session_state["ef_oral_turn_history"] = history
                st.session_state["ef_oral_ready_to_finish"] = bool(resp.ready_to_finish)
                st.session_state["ef_oral_tier3_triggered"] = bool(
                    st.session_state.get("ef_oral_tier3_triggered") or resp.tier3_triggered
                )
                if resp.tier3_reason:
                    st.session_state["ef_oral_tier3_reason"] = resp.tier3_reason
                if resp.next_tier is not None:
                    st.session_state["ef_oral_current_tier"] = int(resp.next_tier)
                if resp.next_question_latex:
                    st.session_state["ef_oral_question_latex"] = resp.next_question_latex
                st.session_state["ef_oral_active_variant"] = (
                    resp.next_variant.model_dump() if resp.next_variant else None
                )
                st.rerun()
            except DuplicateTurnError:
                ev = client.get_session_evidence(sid, actor=current_user)
                if ev:
                    sess = ev.get("session") or {}
                    st_turns = [t for t in (ev.get("turns") or []) if t.get("role") == "student"]
                    st.session_state["ef_oral_turn_history"] = [
                        {
                            "tier": int(t["tier"]),
                            "rubric_score": int(t.get("rubric_score") or 0),
                            "feedback": str(t.get("llm_feedback") or ""),
                            "sympy_status": str(t.get("sympy_status") or "skipped"),
                        }
                        for t in st_turns
                    ]
                    st.session_state["ef_oral_ready_to_finish"] = bool(sess.get("ready_to_finish"))
                    st.session_state["ef_oral_tier3_triggered"] = bool(sess.get("tier3_triggered"))
                    st.session_state["ef_oral_tier3_reason"] = sess.get("tier3_reason")
                    st.session_state["ef_oral_current_tier"] = int(sess.get("current_tier") or tier)
                    active_var = sess.get("active_variant")
                    st.session_state["ef_oral_active_variant"] = active_var
                    if active_var:
                        st.session_state["ef_oral_question_latex"] = active_var.get("prompt_latex", "")
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(exc))


# ---------------------------------------------------------------------------
# Stage 5: Completed Exam Summary (Persisted in SQLite)
# ---------------------------------------------------------------------------

def _render_completed_stage(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    attempt_id = str(st.session_state.get("ef_attempt_id") or "")
    detail = client.exams.get_attempt_detail(attempt_id, actor=current_user) if attempt_id else None
    if not detail:
        _reset_exam_flow(str(current_user["user_id"]))
        st.rerun()
        return

    attempt = detail["attempt"]
    oral_sessions = detail.get("oral_sessions") or []
    responses = detail.get("responses") or []
    total_score = float(attempt.get("total_score") or 0.0)
    obj_score = float(attempt.get("objective_score") or 0.0)
    obj_max = float(attempt.get("objective_max") or 0.0)

    render_page_header(
        "Hoàn thành bài thi hỗn hợp",
        str(attempt.get("exam_title") or ""),
        steps=_exam_flow_steps("completed"),
    )

    with st.container(key="sc_read_ef_completed"):
        st.html(
            '<div class="sc-evidence-head"><div>'
            f"<h2>{html.escape(str(attempt.get('exam_title') or ''))}</h2>"
            f"<p>Mã lượt thi: {html.escape(attempt_id)} · Đã lưu đầy đủ trên SQLite.</p>"
            f"{chip_row([_scope_chip(str(attempt.get('exam_scope') or 'shared'), attempt.get('class_code')), chip('Đã hoàn thành', 'hieu', 'check')])}"
            "</div>"
            f'<div class="sc-evidence-score"><b>{total_score:.1f}/10</b>'
            f"<p>Khách quan: {obj_score:g}/{obj_max:g}</p></div></div>"
        )

    if oral_sessions:
        st.html("<h2>Kết quả vấn đáp câu trọng tâm</h2>")
        for s in oral_sessions:
            lvl = str(s.get("understanding_level") or "ChuaHieu")
            sc = float(s.get("final_score") or 0.0)
            with st.container(key=f"sc_read_ef_oral_res_{s['session_id']}"):
                st.html(
                    f'<div class="sc-titleline"><h3>Đề {html.escape(str(s["problem_id"]))}</h3>'
                    f"<div>{level_tag(lvl)} · <strong>{format_percent(sc)}</strong></div></div>"
                    f"<p>{html.escape(str(s.get('summary_feedback') or ''))}</p>"
                )

    if responses:
        st.html("<h2>Chi tiết từng câu đã ghi nhận</h2>")
        rows_html = []
        for r in responses:
            itype = {"mcq": "Trắc nghiệm", "true_false": "Đúng/Sai", "essay": "Tự luận"}.get(
                str(r["item_type"]), str(r["item_type"])
            )
            topic_vi = TOPIC_LABELS.get(str(r["topic"]), str(r["topic"]))
            if not r.get("is_valid_evidence"):
                res_chip = chip("Chưa đủ dữ liệu", "chuachac", "minus")
            elif r.get("item_type") == "essay":
                sr = float(r.get("score_ratio") or 0.0)
                res_chip = chip(format_percent(sr), "hieu" if sr >= 0.75 else ("chuachac" if sr >= 0.45 else "chuahieu"))
            elif r.get("is_correct"):
                res_chip = chip("Đúng", "hieu", "check")
            else:
                res_chip = chip("Sai", "chuahieu", "cross")
            rows_html.append(
                "<tr>"
                f"<td><strong>{html.escape(str(r['question_ref_id']))}</strong></td>"
                f"<td>{html.escape(itype)}</td>"
                f"<td>{html.escape(topic_vi)}</td>"
                f"<td>{res_chip}</td>"
                "</tr>"
            )
        st.html(
            '<table class="sc-meters"><thead><tr>'
            '<th scope="col">Mã câu</th><th scope="col">Định dạng</th>'
            '<th scope="col">Chuyên đề</th><th scope="col">Kết quả</th>'
            f'</tr></thead><tbody>{"".join(rows_html)}</tbody></table>'
        )

    with st.container(key="sc_actions_ef_completed", horizontal=True):
        back_clicked = st.button("Quay lại danh sách bài thi", key="ef_btn_back_to_list")
        hub_clicked = st.button(
            "Mở Ôn tập & Lỗ hổng",
            type="primary",
            key="ef_btn_open_learning_hub",
        )
    if back_clicked:
        _reset_exam_flow(str(current_user["user_id"]))
        st.rerun()
    elif hub_clicked:
        st.session_state["socra_pending_learning_subject"] = str(attempt.get("subject") or "calculus")
        st.session_state["socra_pending_student_nav"] = "learning"
        _reset_exam_flow(str(current_user["user_id"]))
        st.rerun()


# ---------------------------------------------------------------------------
# Public Entrypoint
# ---------------------------------------------------------------------------

def render_exam_flow(client: SocraApiClient, current_user: dict[str, Any]) -> None:
    """Render the multi-format hybrid exam flow for an authenticated LMS user."""
    if not current_user or not current_user.get("user_id"):
        st.error("Vui lòng đăng nhập để làm bài thi.")
        return

    if client.exams is None:
        st.warning("Chức năng Bài thi hỗn hợp hiện chưa sẵn sàng.")
        return

    _init_exam_state()
    uid = str(current_user["user_id"])
    if st.session_state.get("ef_owner_user_id") != uid:
        _reset_exam_flow(uid)

    stage = str(st.session_state.get("ef_stage") or "select")
    scroll_to_top(f"ef_{stage}")

    if stage == "taking":
        _render_taking_stage(client, current_user)
    elif stage == "written_review":
        _render_written_review_stage(client, current_user)
    elif stage == "oral":
        _render_oral_stage(client, current_user)
    elif stage == "completed":
        _render_completed_stage(client, current_user)
    else:
        _render_select_stage(client, current_user)
