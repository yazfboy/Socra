"""Main entrypoint for the Socra Web Application (Goi 5 — Streamlit).

Launch from repository root:
    streamlit run src/ui/app.py
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

# Ensure repository root is importable when launched via `streamlit run src/ui/app.py`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.pages.student_flow import render_student_flow
from src.ui.pages.teacher_dashboard import render_teacher_dashboard
from src.ui.styles import inject_academic_css, render_badge, svg_icon


def _get_client(provider_override: str | None = None) -> SocraApiClient:
    cache_key = provider_override or "__env__"
    if (
        "socra_api_client" not in st.session_state
        or st.session_state.get("socra_api_client_mode") != cache_key
    ):
        st.session_state["socra_api_client"] = SocraApiClient(
            llm_provider=provider_override,
        )
        st.session_state["socra_api_client_mode"] = cache_key
    return st.session_state["socra_api_client"]


def _render_sidebar() -> tuple[str, SocraApiClient]:
    with st.sidebar:
        st.markdown(
            f"""
            <div style="padding-bottom:0.85rem;border-bottom:1px solid #E2E8F0;margin-bottom:1rem;">
                <div style="display:flex;align-items:center;gap:10px;">
                    <div style="
                        width:36px;height:36px;border-radius:8px;
                        background:#1E3A5F;color:#FFFFFF;
                        display:flex;align-items:center;justify-content:center;
                        flex-shrink:0;
                    ">
                        {svg_icon("graduation", "#FFFFFF", 20)}
                    </div>
                    <div>
                        <div class="socra-serif" style="font-size:1.25rem;font-weight:700;color:#1E3A5F;line-height:1.1;">
                            Socra
                        </div>
                        <div style="font-size:0.76rem;color:#64748B;">
                            Vấn đáp Toán học 3 tầng
                        </div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            f'<div class="socra-eyebrow">{svg_icon("layers", "#1E3A5F", 13)} Điều hướng cổng</div>',
            unsafe_allow_html=True,
        )
        role = st.radio(
            "Chọn vai trò sử dụng",
            options=["student", "teacher"],
            format_func=lambda r: "Sinh viên — Nộp bài & Vấn đáp" if r == "student" else "Giảng viên — Bảng lớp & Minh chứng",
            label_visibility="collapsed",
            key="socra_nav_role",
        )

        st.divider()

        st.markdown(
            f'<div class="socra-eyebrow">{svg_icon("shield", "#1E3A5F", 13)} Chế độ chấm Rubric</div>',
            unsafe_allow_html=True,
        )
        mode_choice = st.selectbox(
            "Nguồn chấm LLM",
            options=["env", "mock"],
            format_func=lambda m: (
                "Theo cấu hình .env (API thật / tự động)"
                if m == "env"
                else "Mock offline (không cần API key)"
            ),
            key="socra_llm_mode_select",
            label_visibility="collapsed",
        )
        provider_override = "mock" if mode_choice == "mock" else None
        client = _get_client(provider_override=provider_override)
        runtime = client.get_runtime_status()

        # Compact status badges
        llm_badge = (
            render_badge(f"LLM: Mock ({runtime['llm_model']})", "#F1F5F9", "#CBD5E1", "#334155")
            if runtime["is_mock"]
            else render_badge(
                f"LLM: {runtime['llm_provider'].upper()} ({runtime['llm_model']})",
                "#ECFDF5",
                "#A7F3D0",
                "#065F46",
            )
        )
        ocr_badge = (
            render_badge(
                f"OCR: {runtime['ocr_provider'].upper()} sẵn sàng",
                "#ECFDF5",
                "#A7F3D0",
                "#065F46",
            )
            if runtime["ocr_api_ready"]
            else render_badge(
                "OCR: Chưa có API key (fallback)",
                "#FFFBEB",
                "#FDE68A",
                "#92400E",
            )
        )
        st.markdown(
            f'<div style="display:flex;flex-direction:column;gap:6px;margin-top:0.4rem;">'
            f"{llm_badge}{ocr_badge}</div>",
            unsafe_allow_html=True,
        )

        st.divider()
        problems_all = client.list_problems()
        calc_n = sum(1 for p in problems_all if p.get("subject") == "calculus")
        alg_n = sum(1 for p in problems_all if p.get("subject") == "algebra")
        st.caption(
            f"Ngân hàng đề: **{len(problems_all)} bài** ({calc_n} Giải tích 1 · {alg_n} Đại số)\n\n"
            f"CSDL SQLite: `{Path(runtime['db_path']).name}`"
        )

    return role, client


def main() -> None:
    st.set_page_config(
        page_title="Socra — Hệ thống Vấn đáp Toán học 3 tầng",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_academic_css()

    role, client = _render_sidebar()
    if role == "teacher":
        render_teacher_dashboard(client)
    else:
        render_student_flow(client)


if __name__ == "__main__":
    main()
