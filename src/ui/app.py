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
from src.ui.styles import SUBJECT_LABELS, brand_html, brand_icon, inject_academic_css

_ROLE_LABELS = {"student": "Sinh viên", "teacher": "Giảng viên"}
_GRADER_LABELS = {"env": "Theo file .env", "mock": "Mock, không cần mạng"}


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


def _runtime_facts_html(client: SocraApiClient) -> str:
    """What is grading, reading photos and storing data right now."""
    runtime = client.get_runtime_status()
    problems = client.list_problems()
    per_subject = ", ".join(
        f"{sum(p.get('subject') == code for p in problems)} {name}" for code, name in SUBJECT_LABELS.items()
    )
    facts = {
        "Đang chấm bằng": (
            "Mock" if runtime["is_mock"] else f"{runtime['llm_provider'].capitalize()} ({runtime['llm_model']})"
        ),
        "Đọc ảnh viết tay": (
            f"{runtime['ocr_provider'].capitalize()}, đã có API key"
            if runtime["ocr_api_ready"]
            else "Chưa có API key, sinh viên phải tự gõ lại đáp án"
        ),
        "Ngân hàng đề": f"{len(problems)} bài ({per_subject})",
        "Cơ sở dữ liệu": Path(runtime["db_path"]).name,
    }
    rows = "".join(f"<div><dt>{html.escape(k)}</dt><dd>{html.escape(v)}</dd></div>" for k, v in facts.items())
    return f'<dl class="sc-facts">{rows}</dl>'


def _render_header() -> tuple[str, SocraApiClient]:
    """Site header. It lives in st.sidebar; theme.css lays that out as a top bar."""
    mode = st.session_state.get("socra_llm_mode_select", "env")
    client = _get_client(provider_override="mock" if mode == "mock" else None)
    runtime = client.get_runtime_status()
    grader = "Mock" if runtime["is_mock"] else runtime["llm_provider"].capitalize()

    with st.sidebar, st.container(key="sc_header", horizontal=True, vertical_alignment="center"):
        st.html(brand_html())
        role = st.radio(
            "Bạn là",
            options=list(_ROLE_LABELS),
            format_func=_ROLE_LABELS.__getitem__,
            horizontal=True,
            label_visibility="collapsed",
            key="socra_nav_role",
        )
        # On a phone only the icon fits; theme.css hides the label visually.
        with st.container(key="sc_settings"), st.popover(f"Máy chấm: {grader}", icon=":material/tune:"):
            st.selectbox(
                "Nguồn chấm",
                options=list(_GRADER_LABELS),
                format_func=_GRADER_LABELS.__getitem__,
                key="socra_llm_mode_select",
            )
            st.html(_runtime_facts_html(client))

    return role, client


def main() -> None:
    st.set_page_config(
        page_title="Socra, vấn đáp toán ba tầng",
        page_icon=brand_icon(),
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_academic_css()

    role, client = _render_header()
    if role == "teacher":
        render_teacher_dashboard(client)
    else:
        render_student_flow(client)


if __name__ == "__main__":
    main()
