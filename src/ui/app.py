"""Main entrypoint for the Socra Web Application (Goi 5 + Phase 7 LMS Integration).

Launch from repository root:
    streamlit run src/ui/app.py
"""

from __future__ import annotations

import html
import sys
from pathlib import Path
from typing import Any, Optional

# Ensure repository root is importable when launched via `streamlit run src/ui/app.py`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import streamlit as st

from src.ui.api_client import SocraApiClient
from src.ui.pages.exam_flow import render_exam_flow
from src.ui.pages.learning_hub import render_learning_hub
from src.ui.pages.student_flow import render_student_flow
from src.ui.pages.teacher_dashboard import render_teacher_dashboard
from src.ui.styles import (
    SUBJECT_LABELS,
    brand_html,
    brand_icon,
    chip,
    icon_html,
    inject_academic_css,
)

_ROLE_LABELS = {"student": "Sinh viên", "teacher": "Giảng viên"}
_GRADER_LABELS = {"env": "Theo file .env", "mock": "Mock, không cần mạng"}
_STUDENT_VIEWS: dict[str, str] = {
    "practice": "Vấn đáp từng bài",
    "exams": "Bài kiểm tra đa định dạng",
    "learning": "Ôn tập & Lỗ hổng",
}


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


def _read_query_param(name: str) -> str:
    raw = st.query_params.get(name)
    if isinstance(raw, list):
        return str(raw[0]).strip() if raw else ""
    return str(raw).strip() if raw is not None else ""


def _clear_user_workspace_state() -> None:
    """Clear per-user student/teacher workspace keys on login switch or logout."""
    for key in list(st.session_state.keys()):
        if (
            key.startswith(("sf_", "ef_", "lh_", "td_"))
            or key in ("socra_student_nav", "socra_pending_student_nav", "socra_pending_learning_subject")
        ):
            del st.session_state[key]


def _restore_authenticated_user(client: SocraApiClient) -> Optional[dict[str, Any]]:
    """Restore authenticated user strictly from SQLite via URL/session auth token."""
    url_token = _read_query_param("auth")
    state_token = str(st.session_state.get("socra_auth_token") or "").strip()
    token = url_token or state_token

    if not token:
        st.session_state["socra_current_user"] = None
        st.session_state["socra_auth_token"] = None
        return None

    user = client.validate_auth_token(token)
    if user is None:
        st.session_state["socra_current_user"] = None
        st.session_state["socra_auth_token"] = None
        if url_token and "auth" in st.query_params:
            del st.query_params["auth"]
            st.session_state["socra_auth_notice"] = (
                "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại."
            )
        return None

    prev_user = st.session_state.get("socra_current_user")
    if prev_user and prev_user.get("user_id") != user.get("user_id"):
        _clear_user_workspace_state()

    st.session_state["socra_current_user"] = user
    st.session_state["socra_auth_token"] = token
    if url_token != token:
        st.query_params["auth"] = token
    return user


def _perform_logout(client: SocraApiClient) -> None:
    token = _read_query_param("auth") or str(st.session_state.get("socra_auth_token") or "")
    if token:
        client.logout(token)
    st.query_params.clear()
    st.session_state["socra_current_user"] = None
    st.session_state["socra_auth_token"] = None
    _clear_user_workspace_state()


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


def _render_header(client: SocraApiClient, current_user: Optional[dict[str, Any]]) -> None:
    """Site header. It lives in st.sidebar; theme.css lays that out as a top bar."""
    runtime = client.get_runtime_status()
    grader = "Mock" if runtime["is_mock"] else runtime["llm_provider"].capitalize()

    logout_clicked = False
    with st.sidebar, st.container(key="sc_header", horizontal=True, vertical_alignment="center"):
        st.html(brand_html())

        if current_user is not None:
            role_code = str(current_user.get("role") or "student")
            role_label = _ROLE_LABELS.get(role_code, "Sinh viên")
            display_name = (current_user.get("full_name") or "").strip() or str(current_user.get("user_id", ""))
            role_tone = "blue" if role_code == "teacher" else "hieu"
            st.html(
                '<div class="sc-userbar">'
                f'<span class="sc-userbar-name">{html.escape(display_name)}</span>'
                f'<span class="sc-userbar-id">{html.escape(str(current_user.get("user_id", "")))}</span>'
                f"{chip(role_label, role_tone, 'lock')}"
                "</div>"
            )
        else:
            st.html('<span class="sc-header-tagline">Cổng LMS &amp; Vấn đáp Toán Đại cương</span>')

        with st.container(key="sc_settings", horizontal=True, vertical_alignment="center"):
            with st.popover(f"Máy chấm: {grader}", icon=":material/tune:"):
                st.selectbox(
                    "Nguồn chấm",
                    options=list(_GRADER_LABELS),
                    format_func=_GRADER_LABELS.__getitem__,
                    key="socra_llm_mode_select",
                )
                st.html(_runtime_facts_html(client))
            if current_user is not None:
                logout_clicked = st.button("Đăng xuất", key="socra_btn_logout")

    if logout_clicked:
        _perform_logout(client)
        st.rerun()


def _fill_demo_credentials(username: str, password: str) -> None:
    st.session_state["socra_login_identifier"] = username
    st.session_state["socra_login_password"] = password


def _render_login_page(client: SocraApiClient) -> None:
    """Clean institutional light-mode LMS login screen with demo quick-fill buttons."""
    presets = {p["username"]: p for p in client.get_demo_accounts()}

    with st.container(key="sc_login_wrap"):
        col_intro, col_form = st.columns([1.15, 1], gap="large")

        with col_intro, st.container(key="sc_read_login_intro"):
            st.html(
                '<p class="sc-login-kicker">NỀN TẢNG VẤN ĐÁP &amp; HỌC TẬP TOÁN</p>'
                '<h1 class="sc-login-title">Đăng nhập hệ thống Socra LMS</h1>'
                '<p class="sc-login-lead">Kiểm chứng hiểu bản chất Toán Đại cương qua vấn đáp 3 tầng, '
                "chấm biểu thức SymPy chính xác và lưu trữ minh chứng minh bạch theo từng lớp học phần.</p>"
                '<ul class="sc-login-points">'
                f"<li>{icon_html('lock', 'var(--sc-blue)', 16)}"
                "<span>Phân quyền riêng biệt giữa tài khoản Sinh viên và Giảng viên.</span></li>"
                f"<li>{icon_html('check', 'var(--sc-hieu)', 16)}"
                "<span>Phiên đăng nhập lưu an toàn trên SQLite, tự khôi phục khi tải lại trang.</span></li>"
                f"<li>{icon_html('check', 'var(--sc-hieu)', 16)}"
                "<span>Quản lý lớp học phần, ghi danh sinh viên và theo dõi kết quả tức thì.</span></li>"
                "</ul>"
            )

            st.html('<p class="sc-subhead" style="margin-top:1.25rem">Điền nhanh tài khoản dùng thử</p>')
            st.caption("Chọn một tài khoản mẫu bên dưới để điền sẵn tên đăng nhập và mật khẩu, sau đó bấm Đăng nhập.")

            sv_an = presets.get("sv_an", {"username": "sv_an", "password": ""})
            sv_minh = presets.get("sv_minh", {"username": "sv_minh", "password": ""})
            gv_demo = presets.get("gv_demo", {"username": "gv_demo", "password": ""})

            with st.container(key="sc_demo_quickfill", horizontal=True):
                st.button(
                    "Điền nhanh SV Demo (An)",
                    key="btn_fill_sv_an",
                    on_click=_fill_demo_credentials,
                    args=(sv_an["username"], sv_an["password"]),
                )
                st.button(
                    "Điền nhanh SV Demo (Minh)",
                    key="btn_fill_sv_minh",
                    on_click=_fill_demo_credentials,
                    args=(sv_minh["username"], sv_minh["password"]),
                )
                st.button(
                    "Điền nhanh GV Demo",
                    key="btn_fill_gv_demo",
                    on_click=_fill_demo_credentials,
                    args=(gv_demo["username"], gv_demo["password"]),
                )

        with col_form, st.container(key="sc_card_login"):
            st.html("<h2>Đăng nhập tài khoản</h2>")
            st.caption("Dùng tên đăng nhập hoặc mã sinh viên được giảng viên cấp.")

            notice = st.session_state.pop("socra_auth_notice", None)
            if notice:
                st.warning(notice)

            identifier = st.text_input(
                "Tên đăng nhập / MSSV",
                placeholder="Ví dụ: sv_an, SV2024_An hoặc gv_demo",
                key="socra_login_identifier",
            )
            password = st.text_input(
                "Mật khẩu",
                type="password",
                placeholder="Nhập mật khẩu của bạn",
                key="socra_login_password",
            )

            feedback = st.container()
            login_clicked = st.button(
                "Đăng nhập",
                type="primary",
                width="stretch",
                key="socra_btn_login",
            )

            if login_clicked:
                with feedback:
                    if not (identifier or "").strip() or not (password or ""):
                        st.warning("Nhập đầy đủ tên đăng nhập (hoặc MSSV) và mật khẩu.")
                    else:
                        result = client.login(identifier=identifier, password=password)
                        if result is None:
                            st.error("Tên đăng nhập hoặc mật khẩu không đúng. Vui lòng kiểm tra lại.")
                        else:
                            _clear_user_workspace_state()
                            st.session_state["socra_current_user"] = result["user"]
                            st.session_state["socra_auth_token"] = result["token"]
                            st.query_params["auth"] = result["token"]
                            st.rerun()


def _render_student_nav() -> str:
    """Horizontal 3-space LMS navigation bar for authenticated students."""
    pending = st.session_state.pop("socra_pending_student_nav", None)
    if pending in _STUDENT_VIEWS:
        st.session_state["socra_student_nav"] = pending

    with st.container(key="sc_student_nav"):
        active = st.radio(
            "Không gian học tập sinh viên",
            options=list(_STUDENT_VIEWS),
            format_func=_STUDENT_VIEWS.__getitem__,
            horizontal=True,
            label_visibility="collapsed",
            key="socra_student_nav",
        )
    return active or "practice"


def main() -> None:
    st.set_page_config(
        page_title="Socra, vấn đáp toán ba tầng",
        page_icon=brand_icon(),
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_academic_css()

    mode = st.session_state.get("socra_llm_mode_select", "env")
    client = _get_client(provider_override="mock" if mode == "mock" else None)
    current_user = _restore_authenticated_user(client)

    _render_header(client, current_user)

    if current_user is None:
        _render_login_page(client)
        return

    # Strict role routing derived exclusively from SQLite-validated user record
    if current_user.get("role") == "teacher":
        render_teacher_dashboard(client, current_user=current_user)
    else:
        student_view = _render_student_nav()
        if student_view == "exams":
            render_exam_flow(client, current_user=current_user)
        elif student_view == "learning":
            render_learning_hub(client, current_user=current_user)
        else:
            render_student_flow(client, current_user=current_user)


if __name__ == "__main__":
    main()
