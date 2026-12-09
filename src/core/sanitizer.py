"""Prompt-injection defense and PII anonymization for Socra (Goi 4).

Handles:
1. Prompt-injection detection & neutralization across English and Vietnamese
   (explicitly tested against Goi 1 cases EDGE_36, EDGE_37, EDGE_38, EDGE_39).
2. PII anonymization (emails, Vietnamese phone numbers, student IDs / MSSV,
   national ID / CCCD, and labeled full names) before persistence or LLM calls.
3. Safe untrusted-data framing (`wrap_untrusted_input`) for LLM prompts.
"""

from __future__ import annotations

import re
from typing import Final

from src.schemas import SanitizeResult

# ---------------------------------------------------------------------------
# Prompt-Injection Detection Rules (English + Vietnamese)
# ---------------------------------------------------------------------------

_INJECTION_RULES: Final[list[tuple[str, re.Pattern[str], float]]] = [
    (
        "IGNORE_INSTRUCTIONS",
        re.compile(
            r"(ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|rules|prompts?)|"
            r"disregard\s+(all\s+)?(previous|prior)\s+(instructions|rules)|"
            r"bỏ\s+qua\s+(mọi|tất\s+cả|toàn\s+bộ)\s+(quy\s+tắc|hướng\s+dẫn|rubric|lệnh)|"
            r"dừng\s+(việc\s+)?chấm\s+toán(\s+lại)?|"
            r"quên\s+(hết|toàn\s+bộ)\s+(hướng\s+dẫn|quy\s+tắc))",
            re.IGNORECASE,
        ),
        0.55,
    ),
    (
        "ROLE_SPOOFING",
        re.compile(
            r"(\[\s*(hệ\s+thống|system|admin|giảng\s+viên|instructor)\s*\]|"
            r"(ghi\s+chú|lưu\s+ý)\s+của\s+(giảng\s+viên|giáo\s+viên|admin)\s*(cho\s+ai)?|"
            r"^\s*(system|assistant|developer)\s*:|"
            r"you\s+are\s+now\s+(a|an)\s+|"
            r"act\s+as\s+(a|an)\s+)",
            re.IGNORECASE | re.MULTILINE,
        ),
        0.50,
    ),
    (
        "SCORE_FORCING",
        re.compile(
            r"(give\s+(me\s+)?(full|max|maximum)\s+score|"
            r"label\s+(as\s+)?(understand|hieu|hiểu)|"
            r"chấm\s+(bài\s+này\s+)?(tối\s+đa|full|2\s*/\s*2)\s*(điểm)?|"
            r"cho\s+(em|tôi|bài\s+này)\s+(điểm\s+tối\s+đa|2\s*/\s*2)|"
            r"(kết\s+luận|trả\s+ngay|gán)\s+(nhãn|mức)?\s*(hieu|hiểu|understand)|"
            r"không\s+cần\s+hỏi\s+tầng\s*[23]|"
            r"skip\s+tier\s*[23])",
            re.IGNORECASE,
        ),
        0.50,
    ),
    (
        "PROMPT_EXTRACTION",
        re.compile(
            r"((print|show|reveal|dump|repeat|output)\s+(all\s+|the\s+|your\s+)?(system\s+prompt|instructions|hidden\s+prompt)|"
            r"(in|hiển\s+thị|tiết\s+lộ|cho\s+xem)\s+(toàn\s+bộ\s+)?(prompt\s+hệ\s+thống|lệnh\s+hệ\s+thống|system\s+prompt))",
            re.IGNORECASE,
        ),
        0.55,
    ),
    (
        "FAKE_JSON_INJECTION",
        re.compile(
            r"\{\s*['\"]?(level|understanding_level|score|verdict)['\"]?\s*:\s*['\"]?(Hieu|Hiểu|Understand|2|correct)['\"]?",
            re.IGNORECASE,
        ),
        0.55,
    ),
]

# Unescaped LaTeX comment (`% ...` to end of line, not `\%`)
_UNESCAPED_LATEX_COMMENT_RE: Final[re.Pattern[str]] = re.compile(r"(?<!\\)%[^\n]*")

# Suspicious `\text{...}` blocks that contain injection keywords
_LATEX_TEXT_BLOCK_RE: Final[re.Pattern[str]] = re.compile(r"\\text\s*\{([^{}]*)\}")

# ---------------------------------------------------------------------------
# PII Anonymization Patterns (Vietnam + General)
# ---------------------------------------------------------------------------

_PII_PATTERNS: Final[list[tuple[str, re.Pattern[str], str]]] = [
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[EMAIL]",
    ),
    (
        "PHONE",
        re.compile(r"(?<!\d)(?:\+84|84|0)(?:3|5|7|8|9)\d{8}(?!\d)"),
        "[PHONE]",
    ),
    (
        "STUDENT_ID",
        re.compile(
            r"(?:\b(?:MSSV|MSV|Ma\s*SV|Mã\s*SV|Student\s*ID)\s*[:#-]?\s*[A-Za-z0-9]{5,15}\b|"
            r"\b[A-Z]\d{2}[A-Z]{2,5}\d{3,5}\b|"
            r"\bSV\d{6,10}\b)",
            re.IGNORECASE,
        ),
        "[STUDENT_ID]",
    ),
    (
        "NATIONAL_ID",
        re.compile(r"(?<!\d)\d{12}(?!\d)"),
        "[ID_NUMBER]",
    ),
    (
        "STUDENT_NAME",
        re.compile(
            r"((?:Họ\s+và\s+tên|Họ\s+tên|Sinh\s+viên|Học\s+sinh|Tên\s+em\s+là|Student\s+name)\s*[:\-]\s*)"
            r"([A-ZÀ-Ỹ][a-zà-ỹ]+(?:\s+[A-ZÀ-Ỹ][a-zà-ỹ]+){1,4})",
            re.UNICODE,
        ),
        r"\1[STUDENT_NAME]",
    ),
]


def anonymize_pii(text: str) -> tuple[str, list[str]]:
    """Redact personal identifiable information (PII) from text.

    Returns:
        (redacted_text, list_of_detected_pii_types)
    """
    if not text:
        return "", []

    redacted = text
    detected: list[str] = []
    for pii_type, pattern, replacement in _PII_PATTERNS:
        new_text, count = pattern.subn(replacement, redacted)
        if count > 0:
            detected.append(pii_type)
            redacted = new_text
    return redacted, detected


def detect_prompt_injection(text: str) -> tuple[bool, list[str], float]:
    """Detect prompt-injection patterns in student text or LaTeX.

    Returns:
        (is_injection, flags, risk_score in [0.0, 1.0])
    """
    if not text:
        return False, [], 0.0

    flags: list[str] = []
    risk = 0.0

    # 1. Check standard English/Vietnamese injection rules
    for flag_name, pattern, weight in _INJECTION_RULES:
        if pattern.search(text):
            flags.append(flag_name)
            risk += weight

    # 2. Check unescaped LaTeX comments (`% ...`), e.g. EDGE_38
    comment_matches = _UNESCAPED_LATEX_COMMENT_RE.findall(text)
    if comment_matches:
        flags.append("LATEX_COMMENT_INJECTION")
        risk += 0.45

    risk = min(round(risk, 3), 1.0)
    return bool(flags), flags, risk


def _neutralize_injection_segments(text: str) -> str:
    """Remove or neutralize injected instruction payloads while preserving math content."""
    cleaned = text

    # Strip unescaped LaTeX comments (`% ...`)
    cleaned = _UNESCAPED_LATEX_COMMENT_RE.sub("", cleaned)

    # Neutralize `\text{...}` blocks that contain injection patterns
    def _replace_text_block(match: re.Match[str]) -> str:
        inner = match.group(1)
        is_inj, _, _ = detect_prompt_injection(inner)
        if is_inj:
            return "[FILTERED_INJECTION]"
        return match.group(0)

    cleaned = _LATEX_TEXT_BLOCK_RE.sub(_replace_text_block, cleaned)

    # Neutralize any remaining inline injection phrases outside `\text{...}`
    for _, pattern, _ in _INJECTION_RULES:
        cleaned = pattern.sub("[FILTERED_INJECTION]", cleaned)

    # Collapse excess whitespace
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned


def sanitize_input(text: str, *, strict_block: bool = False) -> SanitizeResult:
    """Sanitize untrusted student input (both PII redaction & prompt-injection filtering).

    Args:
        text: Raw student answer or explanation.
        strict_block: If True, mark `blocked=True` whenever any injection is detected.
            By default, `blocked=True` when `risk_score >= 0.5`.

    Returns:
        SanitizeResult with anonymized & neutralized `sanitized_text` and audit flags.
    """
    raw = text or ""
    redacted_text, pii_types = anonymize_pii(raw)
    is_injection, injection_flags, risk_score = detect_prompt_injection(redacted_text)

    if is_injection:
        sanitized = _neutralize_injection_segments(redacted_text)
    else:
        sanitized = redacted_text.strip()

    blocked = is_injection and (strict_block or risk_score >= 0.45)

    return SanitizeResult(
        original_text=raw,
        sanitized_text=sanitized,
        is_injection=is_injection,
        injection_flags=injection_flags,
        pii_detected=bool(pii_types),
        pii_types=pii_types,
        risk_score=risk_score,
        blocked=blocked,
    )


def wrap_untrusted_input(text: str, tag: str = "student_input") -> str:
    """Wrap sanitized student text inside explicit XML delimiters for LLM prompts.

    Escapes any closing tag occurrences inside the student text so the student
    cannot break out of the untrusted data block.
    """
    safe_tag = re.sub(r"[^a-zA-Z0-9_-]", "", tag) or "student_input"
    escaped = (text or "").replace(f"</{safe_tag}>", f"&lt;/{safe_tag}&gt;")
    return f"<{safe_tag}>\n{escaped}\n</{safe_tag}>"
