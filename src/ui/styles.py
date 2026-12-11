"""Academic light-mode design system, SVG icons, and LaTeX helpers for Socra UI.

Follows ui-ux-pro-max Minimalism & Swiss Academic guidelines:
- Light mode institutional navy (#1E3A5F), slate ink (#0F172A), clean white cards
- Full Vietnamese typography support (Source Serif 4 + Be Vietnam Pro + JetBrains Mono)
- Crisp inline SVG icons (zero emoji as UI icons)
- Subtle, calm transitions respecting prefers-reduced-motion
"""

from __future__ import annotations

import html
import re
from typing import Any, Optional

import streamlit as st
import streamlit.components.v1 as components

# ---------------------------------------------------------------------------
# Semantic Labels & Vietnamese Mapping
# ---------------------------------------------------------------------------

SUBJECT_LABELS: dict[str, str] = {
    "calculus": "Giải tích 1",
    "algebra": "Đại số tuyến tính",
}

DIFFICULTY_LABELS: dict[str, str] = {
    "easy": "Cơ bản",
    "medium": "Trung bình",
    "hard": "Nâng cao",
}

LEVEL_META: dict[str, dict[str, str]] = {
    "Hieu": {
        "label": "Hiểu",
        "tone": "success",
        "bg": "#ECFDF5",
        "border": "#A7F3D0",
        "text": "#065F46",
        "bar": "#15803D",
        "desc": "Nắm vững bản chất toán học và vận dụng chính xác sang bài biến thể.",
    },
    "ChuaChac": {
        "label": "Chưa chắc",
        "tone": "warning",
        "bg": "#FFFBEB",
        "border": "#FDE68A",
        "text": "#92400E",
        "bar": "#D97706",
        "desc": "Hiểu một phần quy trình nhưng còn lỗ hổng lập luận hoặc chưa ổn định ở câu biến thể.",
    },
    "ChuaHieu": {
        "label": "Chưa hiểu",
        "tone": "danger",
        "bg": "#FEF2F2",
        "border": "#FECACA",
        "text": "#991B1B",
        "bar": "#DC2626",
        "desc": "Chưa nắm bản chất bài làm hoặc còn nhầm lẫn khái niệm nền tảng.",
    },
}

SYMPY_STATUS_META: dict[str, dict[str, str]] = {
    "correct": {"label": "SymPy: Chính xác", "bg": "#ECFDF5", "border": "#A7F3D0", "text": "#065F46"},
    "wrong": {"label": "SymPy: Chưa đúng", "bg": "#FEF2F2", "border": "#FECACA", "text": "#991B1B"},
    "parse_error": {"label": "SymPy: Lỗi cú pháp", "bg": "#FFFBEB", "border": "#FDE68A", "text": "#92400E"},
    "skipped": {"label": "Không kiểm SymPy", "bg": "#F1F5F9", "border": "#CBD5E1", "text": "#475569"},
}

FLAG_DESCRIPTIONS: dict[str, str] = {
    "RIGHT_ANSWER_WRONG_REASONING": "Đáp số cuối trùng khớp nhưng lập luận chứa lỗi bản chất (ví dụ áp dụng sai tính chất định thức/đạo hàm).",
    "RUBRIC_CONTRADICTION": "Phát hiện mâu thuẫn giữa bài giải/đáp số và phần giải thích của sinh viên.",
    "HIGH_TIER1_WRONG_TIER2": "Giải thích Tầng 1 tốt nhưng làm sai câu biến thể Tầng 2 (dấu hiệu chưa vận dụng được khi đổi tham số/điều kiện).",
    "LOW_TIER1_CORRECT_TIER2": "Làm đúng đáp số Tầng 2 nhưng chưa giải thích được bản chất ở Tầng 1.",
    "TIER2_SYMPY_PARSE_ERROR": "Biểu thức LaTeX Tầng 2 không thể kiểm chứng tự động bằng SymPy nên cần câu hỏi Tầng 3 xác minh.",
    "TIER2_PROMPT_INJECTION": "Phát hiện nội dung nghi ngờ chèn lệnh (Prompt Injection) ở Tầng 2.",
    "PRELIMINARY_CHUA_CHAC": "Điểm sơ bộ sau Tầng 2 nằm trong vùng Chưa chắc nên kích hoạt Tầng 3 để kết luận chính xác.",
    "BLURRY_IMAGE": "Ảnh bài làm bị mờ hoặc mất nét (độ sắc nét dưới ngưỡng khuyến nghị).",
    "LOW_CONTRAST": "Ảnh thiếu độ tương phản giữa nét mực và nền giấy.",
    "TOO_DARK": "Ảnh chụp thiếu sáng, khó nhận diện ký hiệu toán học.",
    "BLANK_OR_OVEREXPOSED": "Ảnh quá sáng hoặc gần như trống.",
    "LOW_RESOLUTION": "Độ phân giải ảnh thấp.",
    "LOW_CONFIDENCE": "Độ tin cậy nhận diện chữ viết tay dưới 85% — sinh viên cần kiểm tra kỹ lại từng dòng.",
    "SYMPY_UNPARSEABLE": "Công thức đáp án cuối chưa đọc được sang SymPy — vui lòng rà soát lại cú pháp LaTeX trước khi xác nhận.",
    "PARTIAL_SYMPY_UNPARSEABLE": "Một số bước trung gian chưa parse được sang SymPy.",
    "PROMPT_INJECTION_SUSPECTED": "Phát hiện đoạn chữ bất thường nghi ngờ chèn lệnh trong ảnh viết tay.",
    "MISSING_API_KEY": "Chưa cấu hình API key cho OCR (GEMINI_API_KEY / OPENAI_API_KEY). Bạn vẫn có thể tự nhập hoặc chỉnh sửa LaTeX bên dưới để tiếp tục.",
    "API_ERROR": "Không thể kết nối dịch vụ OCR (lỗi mạng hoặc API tạm thời). Bạn có thể thử lại hoặc nhập LaTeX thủ công bên dưới.",
    "EMPTY_OCR": "Hệ thống không nhận diện được chữ viết trong ảnh. Vui lòng chụp lại rõ hơn hoặc gõ LaTeX thủ công.",
    "IMAGE_LOAD_ERROR": "Không thể đọc tệp ảnh tải lên. Hãy kiểm tra định dạng JPG/PNG.",
    "OCR_RUNTIME_FALLBACK": "OCR gặp sự cố kỹ thuật tạm thời, đã chuyển sang chế độ xác nhận thủ công.",
}

# ---------------------------------------------------------------------------
# Crisp Lucide-style Inline SVG Icons (16px, stroke 1.75, zero emoji)
# ---------------------------------------------------------------------------

_SVG_PATHS: dict[str, str] = {
    "book": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>',
    "graduation": '<path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
    "clipboard": '<rect width="8" height="4" x="8" y="2" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>',
    "check": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "xcircle": '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "camera": '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/>',
    "edit": '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "bar_chart": '<line x1="12" x2="12" y1="20" y2="10"/><line x1="18" x2="18" y1="20" y2="4"/><line x1="6" x2="6" y1="20" y2="16"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
}


def svg_icon(name: str, color: str = "currentColor", size: int = 16) -> str:
    """Return an accessible decorative inline SVG icon."""
    path = _SVG_PATHS.get(name, _SVG_PATHS["book"])
    return (
        f'<svg aria-hidden="true" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.85" stroke-linecap="round" '
        f'stroke-linejoin="round" style="vertical-align:-3px;flex-shrink:0;">{path}</svg>'
    )


# ---------------------------------------------------------------------------
# Global Academic Light-Mode CSS
# ---------------------------------------------------------------------------

def inject_academic_css() -> None:
    """Inject clean Swiss Academic light-mode styles into Streamlit."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&family=Source+Serif+4:opsz,wght@8..60,600;8..60,700&display=swap');

        :root {
            --socra-primary: #1E3A5F;
            --socra-primary-hover: #162C49;
            --socra-secondary: #2563EB;
            --socra-bg: #F8FAFC;
            --socra-surface: #FFFFFF;
            --socra-muted: #F1F5F9;
            --socra-border: #CBD5E1;
            --socra-border-soft: #E2E8F0;
            --socra-ink: #0F172A;
            --socra-ink-muted: #475569;
            --socra-success: #15803D;
            --socra-warning: #B45309;
            --socra-danger: #B91C1C;
        }

        html, body, [class*="css"] {
            font-family: 'Be Vietnam Pro', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            color: var(--socra-ink);
        }

        .stApp {
            background-color: var(--socra-bg);
        }

        /* Clean layout spacing & readable measure */
        .block-container {
            max-width: 1120px;
            padding-top: 1.5rem;
            padding-bottom: 3rem;
        }

        /* Hide default Streamlit hamburger/footer noise while preserving header controls */
        #MainMenu { visibility: hidden; }
        footer { visibility: hidden; }

        /* Academic Serif Headings */
        h1, h2, h3, .socra-serif {
            font-family: 'Source Serif 4', Georgia, serif !important;
            color: var(--socra-ink);
            letter-spacing: -0.015em;
        }

        /* Sidebar styling */
        section[data-testid="stSidebar"] {
            background-color: #FFFFFF;
            border-right: 1px solid var(--socra-border-soft);
        }

        section[data-testid="stSidebar"] .block-container {
            padding-top: 1.25rem;
        }

        /* Subtle entrance animation */
        @keyframes socraFadeIn {
            from { opacity: 0; transform: translateY(6px); }
            to { opacity: 1; transform: translateY(0); }
        }

        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
                animation-duration: 0.01ms !important;
                transition-duration: 0.01ms !important;
            }
        }

        /* Academic Card */
        .socra-card {
            background: var(--socra-surface);
            border: 1px solid var(--socra-border-soft);
            border-radius: 10px;
            padding: 1.25rem 1.4rem;
            margin-bottom: 1rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            animation: socraFadeIn 0.22s ease-out;
        }

        .socra-card-pinned {
            background: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-left: 4px solid var(--socra-primary);
            border-radius: 8px;
            padding: 1rem 1.25rem;
            margin-bottom: 1rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
        }

        .socra-card-tier {
            background: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-top: 3px solid var(--socra-primary);
            border-radius: 10px;
            padding: 1.25rem 1.4rem;
            margin-bottom: 1rem;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
            animation: socraFadeIn 0.22s ease-out;
        }

        .socra-card-tier3 {
            border-top-color: #B45309;
        }

        .socra-eyebrow {
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: var(--socra-ink-muted);
            display: inline-flex;
            align-items: center;
            gap: 6px;
            margin-bottom: 0.35rem;
        }

        .socra-page-header {
            border-bottom: 1px solid var(--socra-border-soft);
            padding-bottom: 0.9rem;
            margin-bottom: 1.35rem;
        }

        .socra-page-title {
            font-family: 'Source Serif 4', Georgia, serif;
            font-size: 1.85rem;
            font-weight: 700;
            color: var(--socra-primary);
            margin: 0 0 0.2rem 0;
            line-height: 1.2;
        }

        .socra-page-subtitle {
            font-size: 0.92rem;
            color: var(--socra-ink-muted);
            margin: 0;
        }

        /* Badges */
        .socra-badge {
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 0.2rem 0.62rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            line-height: 1.35;
            border: 1px solid transparent;
            white-space: nowrap;
        }

        /* Stepper */
        .socra-stepper {
            display: flex;
            align-items: center;
            gap: 0.5rem;
            flex-wrap: wrap;
            background: #FFFFFF;
            border: 1px solid var(--socra-border-soft);
            border-radius: 10px;
            padding: 0.65rem 1rem;
            margin-bottom: 1rem;
        }

        .socra-step {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.82rem;
            font-weight: 500;
            color: #64748B;
            padding: 0.25rem 0.6rem;
            border-radius: 6px;
        }

        .socra-step-active {
            background: #EFF6FF;
            color: var(--socra-primary);
            font-weight: 600;
            border: 1px solid #BFDBFE;
        }

        .socra-step-done {
            color: #065F46;
            background: #ECFDF5;
            border: 1px solid #A7F3D0;
        }

        .socra-step-sep {
            color: #CBD5E1;
            font-size: 0.85rem;
        }

        /* KPI cards */
        .socra-kpi {
            background: #FFFFFF;
            border: 1px solid var(--socra-border-soft);
            border-radius: 10px;
            padding: 1rem 1.15rem;
            min-height: 112px;
            height: 100%;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            transition: border-color 180ms ease;
        }

        .socra-kpi:hover {
            border-color: #94A3B8;
        }

        .socra-kpi-label {
            font-size: 0.78rem;
            font-weight: 600;
            color: var(--socra-ink-muted);
            text-transform: uppercase;
            letter-spacing: 0.04em;
            margin-bottom: 0.35rem;
        }

        .socra-kpi-value {
            font-family: 'Source Serif 4', Georgia, serif;
            font-size: 1.75rem;
            font-weight: 700;
            color: var(--socra-ink);
            line-height: 1.1;
        }

        .socra-kpi-sub {
            font-size: 0.8rem;
            color: var(--socra-ink-muted);
            margin-top: 0.25rem;
        }

        /* Buttons */
        .stButton > button {
            border-radius: 8px;
            font-weight: 600;
            transition: background-color 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
        }

        .stButton > button[kind="primary"] {
            background-color: var(--socra-primary);
            border-color: var(--socra-primary);
            color: #FFFFFF;
        }

        .stButton > button[kind="primary"]:hover {
            background-color: var(--socra-primary-hover);
            border-color: var(--socra-primary-hover);
        }

        /* Code / LaTeX input readability */
        textarea, input[type="text"] {
            font-size: 0.94rem !important;
        }

        .socra-mono {
            font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
            font-size: 0.86rem;
        }

        /* Distribution bar */
        .socra-dist-bar {
            display: flex;
            height: 12px;
            border-radius: 999px;
            overflow: hidden;
            background: #E2E8F0;
            margin: 0.5rem 0 0.75rem 0;
        }

        /* Clean native bordered container polish */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #FFFFFF;
            border-color: #E2E8F0 !important;
            border-radius: 10px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# UI Helper Components
# ---------------------------------------------------------------------------

def render_page_header(title: str, subtitle: str, eyebrow: str = "", icon: str = "book") -> None:
    eyebrow_html = (
        f'<div class="socra-eyebrow">{svg_icon(icon, "#1E3A5F", 14)} {html.escape(eyebrow)}</div>'
        if eyebrow
        else ""
    )
    st.markdown(
        f"""
        <div class="socra-page-header">
            {eyebrow_html}
            <h1 class="socra-page-title">{html.escape(title)}</h1>
            <p class="socra-page-subtitle">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_badge(
    text: str,
    bg: str = "#F1F5F9",
    border: str = "#CBD5E1",
    color: str = "#334155",
    icon: Optional[str] = None,
) -> str:
    icon_html = svg_icon(icon, color, 13) if icon else ""
    return (
        f'<span class="socra-badge" style="background:{bg};border-color:{border};color:{color};">'
        f"{icon_html}{html.escape(text)}</span>"
    )


def render_level_badge(level: str) -> str:
    meta = LEVEL_META.get(level, LEVEL_META["ChuaHieu"])
    icon_map = {"Hieu": "check", "ChuaChac": "alert", "ChuaHieu": "xcircle"}
    return render_badge(
        meta["label"],
        bg=meta["bg"],
        border=meta["border"],
        color=meta["text"],
        icon=icon_map.get(level, "alert"),
    )


def render_sympy_badge(status: str) -> str:
    meta = SYMPY_STATUS_META.get(status, SYMPY_STATUS_META["skipped"])
    icon_map = {"correct": "check", "wrong": "xcircle", "parse_error": "alert", "skipped": "shield"}
    return render_badge(
        meta["label"],
        bg=meta["bg"],
        border=meta["border"],
        color=meta["text"],
        icon=icon_map.get(status, "shield"),
    )


def render_kpi_card(label: str, value: str, sub: str = "", accent_color: str = "#0F172A") -> None:
    st.markdown(
        f"""
        <div class="socra-kpi">
            <div class="socra-kpi-label">{html.escape(label)}</div>
            <div class="socra-kpi-value" style="color:{accent_color};">{html.escape(value)}</div>
            <div class="socra-kpi-sub">{html.escape(sub)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def format_math_markdown(text: str) -> str:
    """Ensure Goi 1 prompt strings with inline $...$ render cleanly in Streamlit KaTeX."""
    if not text:
        return ""
    # Replace \\displaystyle inside inline math if needed; Streamlit markdown supports $...$ and $$...$$ natively.
    return text.strip()


def render_latex_preview(latex_str: str, empty_hint: str = "Nhập biểu thức LaTeX để xem trước công thức.") -> None:
    """Render a clean KaTeX preview box for raw LaTeX expressions."""
    cleaned = (latex_str or "").strip()
    if not cleaned:
        st.caption(empty_hint)
        return
    # Strip accidental outer $ if user typed them
    stripped = cleaned
    if stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) >= 4:
        stripped = stripped[2:-2].strip()
    elif stripped.startswith("$") and stripped.endswith("$") and len(stripped) >= 2:
        stripped = stripped[1:-1].strip()
    try:
        st.latex(stripped)
    except Exception:
        st.code(cleaned, language="latex")


def render_stepper(steps: list[tuple[str, str]]) -> None:
    """Render horizontal academic progress stepper.

    Each item is ``(label, state)`` where ``state`` is ``"done" | "active" | "pending"``.
    """
    parts: list[str] = []
    for idx, (label, state) in enumerate(steps):
        if idx > 0:
            parts.append('<span class="socra-step-sep">/</span>')
        cls = "socra-step"
        prefix = f"{idx + 1}."
        if state == "active":
            cls += " socra-step-active"
        elif state == "done":
            cls += " socra-step-done"
            prefix = svg_icon("check", "#065F46", 13)
        parts.append(f'<span class="{cls}">{prefix} {html.escape(label)}</span>')
    st.markdown(f'<div class="socra-stepper">{"".join(parts)}</div>', unsafe_allow_html=True)


def render_live_countdown(started_at_iso: str, total_seconds: int = 600, stopped: bool = False) -> None:
    """Render a lightweight client-side ticking countdown timer synced to `started_at_iso`."""
    safe_iso = html.escape(started_at_iso or "")
    stopped_js = "true" if stopped else "false"
    timer_html = f"""
        <div id="socra-timer" style="
            font-family: 'Be Vietnam Pro', -apple-system, BlinkMacSystemFont, sans-serif;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            background: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-radius: 10px;
            padding: 10px 14px;
            color: #0F172A;
            box-sizing: border-box;
        ">
            <div style="display:flex;align-items:center;gap:8px;">
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#1E3A5F"
                     stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <circle cx="12" cy="12" r="10"></circle>
                    <polyline points="12 6 12 12 16 14"></polyline>
                </svg>
                <span style="font-size:12px;font-weight:600;color:#475569;text-transform:uppercase;letter-spacing:0.04em;">
                    Thời gian phiên (SLA 10 phút)
                </span>
            </div>
            <div id="socra-clock-val" style="
                font-family: 'JetBrains Mono', monospace;
                font-size: 16px;
                font-weight: 700;
                color: #1E3A5F;
            ">--:--</div>
        </div>
        <script>
        (function() {{
            const startMs = Date.parse("{safe_iso}");
            const totalSec = {int(total_seconds)};
            const stopped = {stopped_js};
            const el = document.getElementById("socra-clock-val");
            const box = document.getElementById("socra-timer");

            function update() {{
                const nowMs = Date.now();
                const elapsed = isNaN(startMs) ? 0 : Math.max(0, Math.floor((nowMs - startMs) / 1000));
                const rem = Math.max(0, totalSec - elapsed);
                const mins = Math.floor(rem / 60);
                const secs = rem % 60;
                el.textContent = String(mins).padStart(2, '0') + ':' + String(secs).padStart(2, '0');
                if (rem <= 60 && rem > 0) {{
                    el.style.color = '#B45309';
                    box.style.borderColor = '#F59E0B';
                    box.style.background = '#FFFBEB';
                }} else if (rem === 0) {{
                    el.textContent = '00:00 (Hết giờ)';
                    el.style.color = '#B91C1C';
                    box.style.borderColor = '#FCA5A5';
                    box.style.background = '#FEF2F2';
                }}
            }}
            update();
            if (!stopped) {{
                setInterval(update, 1000);
            }}
        }})();
        </script>
        """
    if hasattr(st, "iframe"):
        st.iframe(timer_html, height=56)
    else:
        components.html(timer_html, height=56)


def humanize_flag(flag: str) -> str:
    """Return a readable Vietnamese description for an OCR/Backend warning flag."""
    if flag in FLAG_DESCRIPTIONS:
        return FLAG_DESCRIPTIONS[flag]
    return f"Cảnh báo hệ thống: {flag}"


def sanitize_error_message(exc: Exception) -> str:
    """Convert raw exceptions into user-friendly Vietnamese messages without leaking internals."""
    msg = str(exc or "").strip()
    low = msg.lower()
    if "api_key" in low or "unauthenticated" in low or "401" in low:
        return "Thiếu hoặc sai API key. Vui lòng kiểm tra file `.env` hoặc chuyển `LLM_PROVIDER=mock` để chạy offline."
    if "timeout" in low or "connection" in low or "network" in low or "503" in low:
        return "Kết nối tới dịch vụ AI tạm thời gián đoạn. Vui lòng thử lại sau vài giây."
    return f"Không thể hoàn tất thao tác: {msg}"
