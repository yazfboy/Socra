"""Socra design system for Streamlit.

The visual language follows the Figma "Online Education LMS" template: white
pages, one institutional blue, square corners, serif headings over a sans body.
The CSS lives in `theme.css`; this module owns

- the wording both pages share (labels, warning flags, SymPy verdicts),
- the icons and the three-bar level glyph,
- small builders for the HTML pieces Streamlit has no widget for.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Iterable, Mapping, NamedTuple, Optional

import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageDraw

from src.gemini_keys import scrub_secrets

_THEME_CSS = Path(__file__).with_name("theme.css")

# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------

SUBJECT_LABELS: dict[str, str] = {
    "calculus": "Giải tích 1",
    "algebra": "Đại số tuyến tính",
}

# `topic` in the problem bank is an English code; `subtopic` names the solving
# method, so only the topic is ever shown to a student.
TOPIC_LABELS: dict[str, str] = {
    "limit": "Giới hạn",
    "derivative": "Đạo hàm",
    "integral": "Tích phân",
    "determinant": "Định thức",
    "matrix": "Ma trận",
    "rank": "Hạng ma trận",
    "linear_system": "Hệ phương trình",
    "vector_space": "Không gian vectơ",
}

DIFFICULTY_LABELS: dict[str, str] = {
    "easy": "Cơ bản",
    "medium": "Trung bình",
    "hard": "Nâng cao",
}

TIER_LABELS: dict[int, str] = {
    1: "Giải thích cách làm",
    2: "Bài biến thể",
    3: "Câu hỏi đào sâu",
}


class Level(NamedTuple):
    """One understanding level. `rank` = filled bars in the glyph, `tone` = CSS suffix."""

    label: str
    tone: str
    rank: int
    student_text: str


LEVEL_META: dict[str, Level] = {
    "Hieu": Level(
        "Hiểu", "hieu", 3,
        "Bạn nắm được bản chất và áp dụng đúng khi đề thay đổi.",
    ),
    "ChuaChac": Level(
        "Chưa chắc", "chuachac", 2,
        "Bạn hiểu một phần. Còn chỗ chưa vững ở phần giải thích hoặc ở bài biến thể.",
    ),
    "ChuaHieu": Level(
        "Chưa hiểu", "chuahieu", 1,
        "Bạn chưa nắm được bản chất của bài này. Nên ôn lại khái niệm nền trước khi làm bài khác.",
    ),
}

# status -> (label, tone, icon)
SYMPY_STATUS_META: dict[str, tuple[str, str, str]] = {
    "correct": ("Đúng", "hieu", "check"),
    "wrong": ("Chưa đúng", "chuahieu", "cross"),
    "parse_error": ("Không đọc được công thức", "chuachac", "alert"),
    "skipped": ("Không kiểm tra", "", "minus"),
}

# flag code -> (short title for tables and lists, what it means)
FLAG_META: dict[str, tuple[str, str]] = {
    "RIGHT_ANSWER_WRONG_REASONING": (
        "Đúng đáp số, sai lập luận",
        "Đáp số khớp nhưng phần giải thích dùng sai tính chất toán học.",
    ),
    "RUBRIC_CONTRADICTION": (
        "Giải thích mâu thuẫn",
        "Phần giải thích không khớp với bài giải hoặc với đáp số.",
    ),
    "HIGH_TIER1_WRONG_TIER2": (
        "Giải thích tốt, sai bài biến thể",
        "Trả lời tốt ở Tầng 1 nhưng làm sai khi đề đổi tham số hoặc điều kiện.",
    ),
    "LOW_TIER1_CORRECT_TIER2": (
        "Đúng bài biến thể, giải thích yếu",
        "Ra đúng đáp số ở Tầng 2 nhưng chưa nói được vì sao ở Tầng 1.",
    ),
    "TIER2_SYMPY_PARSE_ERROR": (
        "Đáp án Tầng 2 sai cú pháp",
        "Không đọc được công thức ở Tầng 2 nên phải hỏi thêm để kiểm chứng.",
    ),
    "TIER2_PROMPT_INJECTION": (
        "Chèn lệnh ở Tầng 2",
        "Câu trả lời Tầng 2 chứa nội dung ra lệnh cho máy chấm.",
    ),
    "PRELIMINARY_CHUA_CHAC": (
        "Điểm sau Tầng 2 còn lưng chừng",
        "Điểm sau hai tầng nằm trong khoảng Chưa chắc.",
    ),
    "BLURRY_IMAGE": ("Ảnh mờ", "Ảnh mất nét, dễ đọc nhầm ký hiệu. Hãy so lại từng dòng với bài giấy."),
    "LOW_CONTRAST": ("Ảnh nhạt", "Nét mực gần màu giấy nên dễ đọc nhầm."),
    "TOO_DARK": ("Ảnh tối", "Ảnh thiếu sáng nên khó nhận ra ký hiệu toán."),
    "BLANK_OR_OVEREXPOSED": ("Ảnh quá sáng", "Ảnh cháy sáng hoặc gần như trống."),
    "LOW_RESOLUTION": ("Ảnh nhỏ", "Độ phân giải thấp nên mất các ký hiệu nhỏ như số mũ, chỉ số."),
    "LOW_CONFIDENCE": ("Máy đọc chưa chắc", "Độ tin cậy dưới 85%. Hãy rà lại từng dòng."),
    "SYMPY_UNPARSEABLE": (
        "Đáp án sai cú pháp LaTeX",
        "Chưa đọc được công thức ở ô đáp án cuối. Sửa lại trước khi xác nhận.",
    ),
    "PARTIAL_SYMPY_UNPARSEABLE": (
        "Vài bước chưa đọc được",
        "Một số bước trung gian có công thức sai cú pháp.",
    ),
    "PROMPT_INJECTION_SUSPECTED": (
        "Nghi chèn lệnh trong ảnh",
        "Ảnh có đoạn chữ giống lệnh gửi cho máy chấm.",
    ),
    "MISSING_API_KEY": (
        "Chưa có API key để đọc ảnh",
        "Hãy tự gõ đáp án và các bước làm để tiếp tục.",
    ),
    "API_ERROR": (
        "Không gọi được dịch vụ đọc ảnh",
        "Thử lại sau ít phút, hoặc tự gõ đáp án để tiếp tục.",
    ),
    "EMPTY_OCR": ("Không thấy chữ trong ảnh", "Chụp lại rõ hơn, hoặc tự gõ đáp án để tiếp tục."),
    "IMAGE_LOAD_ERROR": ("Không mở được ảnh", "File có thể đã hỏng. Hãy chọn một ảnh JPG hoặc PNG khác."),
    "OCR_RUNTIME_FALLBACK": ("Máy đọc ảnh gặp lỗi", "Hãy tự gõ đáp án và các bước làm để tiếp tục."),
    "IGNORE_INSTRUCTIONS": ("Đòi bỏ qua hướng dẫn chấm", ""),
    "SCORE_FORCING": ("Ép cho điểm", ""),
    "PROMPT_EXTRACTION": ("Đòi xem câu lệnh hệ thống", ""),
    "ROLE_SPOOFING": ("Giả vai hệ thống", ""),
    "FAKE_JSON_INJECTION": ("Chèn kết quả chấm giả", ""),
    "LATEX_COMMENT_INJECTION": ("Giấu lệnh trong chú thích LaTeX", ""),
}

# SymPy judge messages (English, for logs) -> what a teacher reads.
_SYMPY_MESSAGES: list[tuple[str, str]] = [
    (r"Expressions are mathematically equivalent", "Hai biểu thức tương đương."),
    (r"Expression mismatch: student=(.+), expected=(.+)", r"Bài làm ra \1, đáp án là \2."),
    (r"(?:Constant a|A)ntiderivative matches.*", "Nguyên hàm đúng, sai khác hằng số C."),
    (r"Derivative w\.r\.t\. .+ does not match: student'=(.+), expected'=(.+)",
     r"Đạo hàm của bài làm là \1, cần ra \2."),
    (r"Matrix shape mismatch: student=(.+), expected=(.+)", r"Sai cỡ ma trận: bài làm \1, đáp án \2."),
    (r"Matrix entry (\(.+?\)) mismatch: student=(.+), expected=(.+)",
     r"Sai ở phần tử \1: bài làm \2, đáp án \3."),
    (r"Matrices \(.+\) match element-wise", "Ma trận khớp từng phần tử."),
    (r"Length mismatch: student has (\d+) elements, expected (\d+)",
     r"Sai số thành phần: bài làm có \1, đáp án có \2."),
    (r"Component (\d+) mismatch: student=(.+), expected=(.+)",
     r"Sai ở thành phần thứ \1: bài làm \2, đáp án \3."),
    (r"Ordered tuple/vector of length (\d+) matches", r"Khớp cả \1 thành phần."),
    (r"Variable mismatch: student uses (.+), expected (.+)", r"Sai tên biến: bài làm dùng \1, đáp án dùng \2."),
    (r"Conditions are logically equivalent", "Hai điều kiện tương đương."),
    (r"Condition mismatch: student set=(.+), expected set=(.+)",
     r"Hai điều kiện khác nhau: bài làm \1, đáp án \2."),
    (r"Basis cardinality mismatch: student gave (\d+) vector\(s\), expected (\d+)",
     r"Sai số vectơ: bài làm có \1, cơ sở cần \2."),
    (r"Student vectors are linearly dependent.*", "Các vectơ phụ thuộc tuyến tính nên không là cơ sở."),
    (r"Student vectors do not span.*", "Các vectơ không sinh ra đúng không gian nghiệm."),
    (r"Student basis (?:is empty|vector dimension mismatch.*)", "Các vectơ không thuộc đúng không gian."),
    (r"Valid linearly independent basis.*", "Là một cơ sở đúng của không gian nghiệm."),
    (r"Student answer is not a matrix", "Đáp án chưa viết dưới dạng ma trận."),
    (r"Student answer is not a valid tuple/vector", "Đáp án chưa viết dưới dạng bộ số."),
    (r"Student answer is not a valid condition", "Đáp án chưa viết dưới dạng điều kiện."),
    (r"Student answer is not a valid vector basis", "Đáp án chưa viết dưới dạng tập vectơ."),
    (r"Unexpected variable\(s\) in antiderivative: (.+)", r"Có biến lạ trong nguyên hàm: \1."),
    (r"Expected a constant antiderivative", "Nguyên hàm phải là hằng số."),
    (r"Antiderivative (?:requires scalar expressions|cannot be infinite)", "Đáp án không phải một nguyên hàm."),
    (r"Student LaTeX parse error: (.+)", r"Sai cú pháp LaTeX: \1."),
    (r"Empty student LaTeX answer", "Không có đáp án."),
    (r"Verification timed out.*", "Công thức quá phức tạp nên đã dừng kiểm tra."),
    (r"Blocked due to .*prompt injection.*", "Không kiểm tra vì lượt này có nội dung chèn lệnh."),
    (r"Tier 1 is conceptual explanation", "Tầng 1 chỉ chấm phần giải thích."),
]


def flag_title(flag: str) -> str:
    """Short Vietnamese name of a warning flag (falls back to the raw code)."""
    return FLAG_META.get(flag, (flag, ""))[0]


def humanize_flag(flag: str) -> str:
    """One readable sentence for a warning flag: what it is and what it means."""
    title, meaning = FLAG_META.get(flag, (f"Cảnh báo {flag}", ""))
    return f"{title}. {meaning}".strip() if meaning else f"{title}."


def humanize_sympy_detail(detail: str) -> str:
    """Put a SymPy verdict message into Vietnamese.

    These messages quote the expected answer, so they belong on the teacher
    dashboard only, never on a screen the student sees during the exam.
    """
    text = (detail or "").strip()
    for pattern, template in _SYMPY_MESSAGES:
        match = re.fullmatch(pattern, text, flags=re.S)
        if match:
            return match.expand(template)
    return text


def student_feedback(feedback: str) -> str:
    """Grader feedback without the SymPy message it quotes.

    That message is English and gives away the expected answer, so a student must
    not see it mid-exam; a teacher reads it in Vietnamese on the SymPy line.
    """
    return re.sub(
        r"Đáp án biến thể chưa chính xác \(.*\)\.?",
        "Đáp án chưa đúng.",
        (feedback or "").strip(),
        flags=re.S,
    )


def clean_summary(summary: str) -> str:
    """Keep only the sentence of a stored summary; score and flags have their own place."""
    text = re.sub(r"^Kết quả đánh giá: \w+ \(.*?\)\.\s*", "", (summary or "").strip())
    return re.sub(r"\s*Ghi nhận cảnh báo: [A-Z0-9_, ]+\.$", "", text)


def format_percent(value: object) -> str:
    """0.175 -> 17.5%, 1.0 -> 100%. One decimal, so 74.9% never reads as 75%."""
    number = f"{float(value or 0.0) * 100:.1f}".rstrip("0").rstrip(".")
    return f"{number}%"


def format_duration(milliseconds: object) -> str:
    total = int(round(float(milliseconds or 0.0) / 1000.0))
    minutes, seconds = divmod(total, 60)
    return f"{minutes} phút {seconds} giây" if minutes else f"{seconds} giây"


def sanitize_error_message(exc: Exception) -> str:
    """Turn a raw exception into what happened and what to do next (never leaks API keys)."""
    msg = scrub_secrets(str(exc or "").strip())
    if isinstance(exc, PermissionError):
        return msg or "Bạn không có quyền thực hiện thao tác này."
    low = msg.lower()
    if "ready to finish" in low or "already completed" in low:
        return "Phiên vấn đáp đã đủ câu trả lời. Hãy bấm **Xem kết quả** để hoàn tất."
    if "api_key" in low or "api key" in low or "unauthenticated" in low or "401" in low or "403" in low:
        return (
            "API key chưa có hoặc không đúng. Điền key vào file `.env`, "
            "hoặc mở **Máy chấm** ở góc trên bên phải và chọn Mock để chạy không cần mạng."
        )
    if "429" in low or "resource_exhausted" in low or "quota" in low or "rate limit" in low:
        return (
            "Dịch vụ AI tạm chạm giới hạn lượt gọi (429). Đợi vài giây rồi bấm lại, "
            "hoặc chuyển sang Mock trong mục **Máy chấm**."
        )
    if "timeout" in low or "connection" in low or "network" in low or "503" in low or "unavailable" in low:
        return "Mất kết nối tới dịch vụ chấm. Đợi vài giây rồi bấm lại nút vừa rồi."
    return f"Chưa làm được bước này: {msg or type(exc).__name__}. Bấm lại, nếu vẫn lỗi hãy báo giảng viên."


# ---------------------------------------------------------------------------
# Text and math
# ---------------------------------------------------------------------------

_MATH_SPAN = re.compile(r"(\$\$.+?\$\$|\$[^$\n]+?\$)", re.S)
_MATH_THEN_PUNCTUATION = re.compile(r"\$([^$\n]+)\$([).,;:?!]+)")
_MARKDOWN_SYNTAX = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~:&$])")


def format_math_markdown(text: str) -> str:
    """Problem-bank text: trusted Markdown whose inline $...$ Streamlit renders with KaTeX.

    A browser may break the line between a formula and the ")." right after it,
    so that punctuation is drawn as part of the formula.
    """
    return _MATH_THEN_PUNCTUATION.sub(r"$\1\\mathclose{\\text{\2}}$", (text or "").strip())


def plain_markdown(text: str) -> str:
    """Show text written by a student or a model exactly as typed.

    Markdown syntax is escaped, so `x_1 * x_2` stays intact and a pasted image
    link stays text, while `$...$` still renders as math.
    """
    parts = _MATH_SPAN.split((text or "").strip())
    return "".join(
        part if i % 2 else _MARKDOWN_SYNTAX.sub(r"\\\1", part).replace("\n", "  \n")
        for i, part in enumerate(parts)
    )


def quote_markdown(text: str) -> str:
    """`plain_markdown` as a block quote that survives blank lines."""
    return "\n".join(f"> {line}" for line in plain_markdown(text).split("\n"))


def strip_math_delimiters(latex: str) -> str:
    """Remove $...$ or $$...$$ a student typed around the formula."""
    text = (latex or "").strip()
    for mark in ("$$", "$"):
        if text.startswith(mark) and text.endswith(mark) and len(text) >= 2 * len(mark):
            return text[len(mark):-len(mark)].strip()
    return text


def _braces_match(latex: str) -> bool:
    r"""False while a formula is still missing a { or }. `\{` and `\}` are symbols."""
    groups = re.sub(r"\\[{}]", "", latex)
    return groups.count("{") == groups.count("}")


def inline_math(latex: str) -> str:
    """A left-aligned formula for st.markdown; st.latex always centres.

    An unfinished formula comes back as typed, since KaTeX would print it in red.
    """
    body = strip_math_delimiters(latex).replace("$", "").replace("\n", " ").strip()
    if not _braces_match(body):
        return plain_markdown(body)
    return rf"$\displaystyle {body}$" if body else ""


def render_latex_preview(
    latex_str: str,
    key: str,
    empty_hint: str = "Nhấn Enter để xem trước.",
) -> None:
    """Boxed KaTeX rendering of what the student typed."""
    body = strip_math_delimiters(latex_str)
    with st.container(key=f"sc_preview_{key}"):
        if not body:
            st.caption(empty_hint)
        elif not _braces_match(body):
            st.caption("Công thức còn thiếu một dấu { hoặc }.")
        else:
            st.latex(body)


# ---------------------------------------------------------------------------
# Icons (drawn in theme.css, because st.html strips <svg>)
# ---------------------------------------------------------------------------

def icon_html(name: str, color: str = "", size: int = 18) -> str:
    """Decorative icon: check | cross | minus | alert | clock | lock.

    The text beside it carries the meaning, so it is hidden from screen readers.
    """
    tint = f";color:{color}" if color else ""
    return f'<i class="sc-ico sc-ico-{name}" style="--size:{size}px{tint}" aria-hidden="true"></i>'


def bars_glyph(filled: int, color: str, size: int = 18) -> str:
    """Three rising bars, `filled` of them solid.

    Three tiers of questions lead to three levels of understanding, so the same
    glyph is the brand mark (all filled) and the level indicator everywhere.
    """
    bars = "".join(f'<i class="{"on" if i < filled else "off"}"></i>' for i in range(3))
    return f'<span class="sc-bars" style="--size:{size}px;color:{color}" aria-hidden="true">{bars}</span>'


# ---------------------------------------------------------------------------
# HTML builders
# ---------------------------------------------------------------------------

def inject_academic_css() -> None:
    """Load theme.css. A style-only st.html takes no space in the page."""
    st.html(f"<style>{_THEME_CSS.read_text(encoding='utf-8')}</style>")


def brand_html() -> str:
    return f'<div class="sc-brand">{bars_glyph(3, "var(--sc-blue)", 24)}<span>Socra</span></div>'


def brand_icon() -> Image.Image:
    """Browser tab icon: the same three bars, drawn here so it also shows offline."""
    icon = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(icon)
    for i, height in enumerate((22, 39, 58)):
        draw.rectangle((3 + i * 21, 61 - height, 18 + i * 21, 60), fill="#00629B")
    return icon


def steps_html(steps: Iterable[tuple[str, str]], label: str = "Các bước") -> str:
    """Numbered circles joined by a dotted line; state is done | active | pending."""
    items = []
    for number, (name, state) in enumerate(steps, start=1):
        mark = icon_html("check", size=15) if state == "done" else str(number)
        current = ' aria-current="step"' if state == "active" else ""
        items.append(
            f'<li class="is-{state}"{current}><b>{mark}</b><span>{html.escape(name)}</span></li>'
        )
    return f'<ol class="sc-steps" aria-label="{html.escape(label)}">{"".join(items)}</ol>'


def render_page_header(title: str, subtitle: str, steps: Optional[list[tuple[str, str]]] = None) -> None:
    """Tinted title band across the page, with the step circles on the right."""
    st.html(
        f'<div class="sc-band"><div class="sc-band-text"><h1>{html.escape(title)}</h1>'
        f"<p>{html.escape(subtitle)}</p></div>{steps_html(steps) if steps else ''}</div>"
    )


def level_of(level: str) -> Level:
    return LEVEL_META.get(level, LEVEL_META["ChuaHieu"])


def level_tag(level: str, size: int = 18) -> str:
    """Level name with its three-bar glyph."""
    meta = level_of(level)
    glyph = bars_glyph(meta.rank, f"var(--sc-{meta.tone})", size)
    return f'<span class="sc-level is-{meta.tone}">{glyph}{html.escape(meta.label)}</span>'


def level_scale_html(level: str) -> str:
    """The three levels as rising steps, filled up to the one the student reached."""
    reached = level_of(level)
    items = []
    for meta in sorted(LEVEL_META.values(), key=lambda m: m.rank):
        classes = ("is-filled " if meta.rank <= reached.rank else "") + ("is-current" if meta is reached else "")
        here = ' aria-current="true"' if meta is reached else ""
        items.append(f'<li class="{classes.strip()}"{here}><i></i>{html.escape(meta.label)}</li>')
    return f'<ol class="sc-scale" aria-label="Thang ba mức hiểu">{"".join(items)}</ol>'


def chip(text: str, tone: str = "", icon: Optional[str] = None) -> str:
    """Small square label. `tone` is hieu | chuachac | chuahieu or empty for neutral."""
    mark = icon_html(icon, size=14) if icon else ""
    tone_class = f" is-{tone}" if tone else ""
    return f'<span class="sc-chip{tone_class}">{mark}{html.escape(text)}</span>'


def sympy_chip(status: str, prefix: str = "") -> str:
    label, tone, icon = SYMPY_STATUS_META.get(status, SYMPY_STATUS_META["skipped"])
    return chip(f"{prefix}{label}", tone, icon)


def chip_row(chips: Iterable[str]) -> str:
    return f'<div class="sc-chiprow">{"".join(chips)}</div>'


def _bar(share: float, tone: str = "") -> str:
    tone_class = f" is-{tone}" if tone else ""
    return f'<div class="sc-bar{tone_class}"><i style="width:{max(0.0, min(1.0, share)) * 100:.1f}%"></i></div>'


def score_table_html(breakdown: Mapping[str, object]) -> str:
    """Tier scores as bars on one 0-100% scale, with the total underneath.

    Accepts a score breakdown (which has `weights`) or a stored evaluation row
    (which does not, so the weight column is left out).
    """
    weights = breakdown.get("weights") or {}
    head_weight = '<th scope="col" class="num">Trọng số</th>' if weights else ""
    rows = []
    for tier, name in TIER_LABELS.items():
        score = breakdown.get(f"tier{tier}_score")
        if score is None:
            continue
        weight = f'<td class="num">{format_percent(weights.get(f"tier{tier}"))}</td>' if weights else ""
        rows.append(
            f'<tr><th scope="row">Tầng {tier}<small>{html.escape(name)}</small></th>'
            f"<td>{_bar(float(score))}</td>"
            f'<td class="num"><strong>{format_percent(score)}</strong></td>{weight}</tr>'
        )
    return (
        '<table class="sc-meters"><thead><tr><th scope="col">Phần thi</th><th scope="col"></th>'
        f'<th scope="col" class="num">Điểm</th>{head_weight}</tr></thead><tbody>{"".join(rows)}'
        f'<tr class="sum"><th scope="row">Tổng</th><td></td><td class="num">'
        f'{format_percent(breakdown.get("final_score"))}</td>{"<td></td>" if weights else ""}</tr></tbody></table>'
    )


def level_table_html(counts: Mapping[str, int]) -> str:
    """How many sessions reached each level, as bars sharing one scale (the whole class)."""
    total = sum(counts.values())
    rows = []
    for level in LEVEL_META:
        count = counts.get(level, 0)
        share = count / total if total else 0.0
        rows.append(
            f'<tr><th scope="row">{level_tag(level)}</th><td>{_bar(share, level_of(level).tone)}</td>'
            f'<td class="num"><strong>{count}</strong></td><td class="num">{share * 100:.0f}%</td></tr>'
        )
    return (
        '<table class="sc-meters"><thead><tr><th scope="col">Mức độ hiểu</th><th scope="col"></th>'
        '<th scope="col" class="num">Số phiên</th><th scope="col" class="num">Tỉ lệ</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def render_notice(key: str, tone: str, lead: str, text: str = "", items: Iterable[str] = ()) -> None:
    """Tinted box with a bold lead. `text` and `items` are Markdown; escape foreign text first."""
    body = f"**{lead}** {text}".strip()
    bullets = "\n".join(f"- {item}" for item in items)
    with st.container(key=f"sc_notice_{tone}_{key}"):
        st.markdown(f"{body}\n\n{bullets}" if bullets else body)


def _render_frame(page: str, height: int) -> None:
    """HTML with a script, in its own frame (`st.iframe` replaces components.html)."""
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:
        components.html(page, height=height)


def scroll_to_top(screen: str, panel_key: str = "") -> None:
    """Start a new screen from its top; Streamlit keeps the old scroll position.

    With `panel_key` (a container key) only that panel is brought back into view,
    and only if its top has scrolled out. The frame reloads only when `screen`
    changes, so typing or clicking within one screen never moves the page.
    """
    with st.container(key="sc_scroll"):
        _render_frame(
            f"""<!-- {html.escape(screen)} --><script>
            const page = window.parent.document.querySelector('[data-testid="stMain"]');
            const panel = "{panel_key}" && window.parent.document.querySelector(".st-key-{panel_key}");
            if (page && panel) {{
                const top = panel.getBoundingClientRect().top - page.getBoundingClientRect().top;
                if (top < 0) page.scrollBy(0, top - 24);
            }} else if (page) page.scrollTo(0, 0);
            </script>""",
            height=1,
        )


def render_live_countdown(started_at_iso: str, total_seconds: int = 600, stopped: bool = False) -> None:
    """Countdown for the blue session bar, ticking in the browser from `started_at_iso`.

    The lock itself is decided on the server; this only shows the time.
    """
    timer_html = f"""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Montserrat:wght@500;700&display=swap');
            body {{ margin: 0; background: transparent; }}
            #box {{
                box-sizing: border-box; height: 56px;
                display: flex; flex-direction: column; align-items: flex-end; justify-content: center;
                font-family: 'Montserrat', 'Segoe UI', sans-serif; color: #FFFFFF;
            }}
            #label {{ font-size: 13px; font-weight: 500; line-height: 1.3; color: #D9EEF8; white-space: nowrap; }}
            #clock {{ font-size: 26px; font-weight: 700; line-height: 1.15; font-variant-numeric: tabular-nums; }}
            #box.low, #box.out {{ padding: 0 12px; }}
            #box.low {{ background: #FFF4DC; color: #7A4D00; }}
            #box.out {{ background: #FCECEA; color: #8E1717; }}
            #box.low #label, #box.out #label {{ color: inherit; }}
        </style>
        <div id="box" role="timer"><span id="label">Thời gian còn lại</span><span id="clock">--:--</span></div>
        <script>
        (function () {{
            const start = Date.parse("{html.escape(started_at_iso or '')}");
            const total = {int(total_seconds)};
            const box = document.getElementById("box");
            const clock = document.getElementById("clock");
            function paint() {{
                const spent = isNaN(start) ? 0 : Math.max(0, Math.floor((Date.now() - start) / 1000));
                const left = Math.max(0, total - spent);
                clock.textContent = String(Math.floor(left / 60)).padStart(2, "0") + ":" + String(left % 60).padStart(2, "0");
                box.className = left === 0 ? "out" : left <= 60 ? "low" : "";
                if (left === 0) document.getElementById("label").textContent = "Hết giờ";
            }}
            paint();
            if (!{"true" if stopped else "false"}) setInterval(paint, 1000);
        }})();
        </script>
        """
    _render_frame(timer_html, height=56)
