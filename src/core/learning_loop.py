"""Post-assessment Learning Loop service for Socra LMS (Phase 7.2B).

Implements the four core learning-loop capabilities backed strictly by SQLite:
1. Mastery Gap Map (`get_mastery_gap_map`): aggregates valid evidence across
   standalone oral sessions (`evaluations` + `sessions`), hybrid exams
   (`exam_item_responses`), and completed comprehensive tests
   (`comprehensive_tests`) while strictly separating `0%` from `Chưa đủ dữ liệu`
   (unattempted, incomplete, or `parse_error` items never enter the denominator).
2. FSRS-4.5 Spaced Repetition & Study Goals (`sync_fsrs_cards`,
   `get_fsrs_schedule`, `review_fsrs_card`, `set_study_goal`, `get_study_goal`):
   creates cards ONLY for topics with valid evidence (`valid_attempts >= 1`),
   updates stability/difficulty/due_at across 4 ratings (`Quên/Khó/Tốt/Dễ`),
   clamps intervals to the student's target exam date, and persists in SQLite.
3. Mistake Bank & Unified Learning History (`get_mistake_bank`,
   `get_unified_history`): strictly scoped to a single `user_id` with
   authorization checks (`PermissionError` on cross-student access).
4. Server-Graded Comprehensive Tests & Before/After Comparison
   (`start_comprehensive_test`, `get_comprehensive_test`,
   `submit_comprehensive_test`, `get_before_after_comparison`): never exposes
   answer keys while `in_progress`, grades exclusively server-side, and unlocks
   Before/After comparison ONLY when `>= 2` valid completed milestones exist.
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from src.core.auth import require_student_data_access
from src.core.db import Database
from src.schemas import VALID_SUBJECTS, utc_now_iso

# ---------------------------------------------------------------------------
# Canonical taxonomy & constants (aligned with the 16 Goi 1 problems)
# ---------------------------------------------------------------------------

SUBJECT_TOPICS: dict[str, tuple[str, ...]] = {
    "calculus": ("limit", "derivative", "integral"),
    "algebra": ("determinant", "linear_system", "matrix", "rank", "vector_space"),
}

SUBJECT_LABELS: dict[str, str] = {
    "calculus": "Giải tích 1",
    "algebra": "Đại số tuyến tính",
}

TOPIC_LABELS: dict[str, str] = {
    "limit": "Giới hạn",
    "derivative": "Đạo hàm",
    "integral": "Tích phân",
    "determinant": "Định thức",
    "linear_system": "Hệ phương trình",
    "matrix": "Ma trận",
    "rank": "Hạng ma trận",
    "vector_space": "Không gian vectơ",
}

# FSRS-4.5 default parameter vector (17 weights)
FSRS_WEIGHTS: tuple[float, ...] = (
    0.4072,   # w0: initial stability for Again (1)
    1.1829,   # w1: initial stability for Hard (2)
    3.1262,   # w2: initial stability for Good (3)
    15.4722,  # w3: initial stability for Easy (4)
    7.2102,   # w4: initial difficulty anchor
    0.5316,   # w5: initial difficulty slope
    1.0651,   # w6: difficulty step per rating
    0.0234,   # w7: mean reversion weight
    1.6160,   # w8: recall stability exponent
    0.1544,   # w9: stability decay exponent
    1.0824,   # w10: retrievability sensitivity
    1.9813,   # w11: lapse stability base
    0.0953,   # w12: lapse difficulty exponent
    0.2975,   # w13: lapse stability exponent
    2.2042,   # w14: lapse retrievability weight
    0.2407,   # w15: hard penalty multiplier
    2.9466,   # w16: easy bonus multiplier
)

FSRS_RATINGS: dict[int, dict[str, str]] = {
    1: {"code": "again", "label": "Quên", "en": "Again"},
    2: {"code": "hard", "label": "Khó", "en": "Hard"},
    3: {"code": "good", "label": "Tốt", "en": "Good"},
    4: {"code": "easy", "label": "Dễ", "en": "Easy"},
}

INSUFFICIENT_DATA_LABEL = "Chưa đủ dữ liệu"

# ---------------------------------------------------------------------------
# Built-in fallback objective question bank (covers all 3 Calc + 5 Alg topics)
# Used when `objective_questions` table is empty or lacks topic coverage.
# ---------------------------------------------------------------------------

FALLBACK_COMPREHENSIVE_BANK: dict[str, tuple[dict[str, Any], ...]] = {
    "calculus": (
        {
            "question_id": "COMP_CALC_LIM_01",
            "subject": "calculus",
            "topic": "limit",
            "question_type": "mcq",
            "prompt_latex": r"Tính giới hạn $\displaystyle \lim_{x \to 0} \frac{\sin(3x)}{x}$.",
            "options": [
                {"key": "A", "label": r"$1$"},
                {"key": "B", "label": r"$3$"},
                {"key": "C", "label": r"$0$"},
                {"key": "D", "label": r"$\frac{1}{3}$"},
            ],
            "correct_option": "B",
            "explanation": r"Đặt $t = 3x \to 0$: $\lim_{x \to 0} \frac{\sin(3x)}{x} = 3 \lim_{t \to 0} \frac{\sin t}{t} = 3$.",
        },
        {
            "question_id": "COMP_CALC_LIM_02",
            "subject": "calculus",
            "topic": "limit",
            "question_type": "mcq",
            "prompt_latex": r"Tính giới hạn $\displaystyle \lim_{x \to +\infty} \frac{2x^{2} + 1}{x^{2} - 3x}$.",
            "options": [
                {"key": "A", "label": r"$0$"},
                {"key": "B", "label": r"$1$"},
                {"key": "C", "label": r"$2$"},
                {"key": "D", "label": r"$+\infty$"},
            ],
            "correct_option": "C",
            "explanation": r"Chia cả tử và mẫu cho $x^{2}$: $\lim_{x \to +\infty} \frac{2 + 1/x^{2}}{1 - 3/x} = 2$.",
        },
        {
            "question_id": "COMP_CALC_LIM_03",
            "subject": "calculus",
            "topic": "limit",
            "question_type": "true_false",
            "prompt_latex": r"Khẳng định sau đúng hay sai: Có thể áp dụng quy tắc L'Hôpital cho $\displaystyle \lim_{x \to 0} \frac{e^{x} + 1}{x}$ vì đây là thương hai hàm khả vi.",
            "options": [
                {"key": "T", "label": "Đúng"},
                {"key": "F", "label": "Sai"},
            ],
            "correct_option": "F",
            "explanation": r"Khi $x \to 0$, tử tiến tới $e^{0} + 1 = 2 \neq 0$, không phải dạng vô định $\frac{0}{0}$ nên không được dùng L'Hôpital.",
        },
        {
            "question_id": "COMP_CALC_DER_01",
            "subject": "calculus",
            "topic": "derivative",
            "question_type": "mcq",
            "prompt_latex": r"Đạo hàm của hàm số $f(x) = e^{2x}$ là biểu thức nào?",
            "options": [
                {"key": "A", "label": r"$e^{2x}$"},
                {"key": "B", "label": r"$2e^{2x}$"},
                {"key": "C", "label": r"$2xe^{2x-1}$"},
                {"key": "D", "label": r"$\frac{1}{2}e^{2x}$"},
            ],
            "correct_option": "B",
            "explanation": r"Theo quy tắc đạo hàm hàm hợp: $(e^{u})' = u' e^{u}$, với $u = 2x$ nên $f'(x) = 2e^{2x}$.",
        },
        {
            "question_id": "COMP_CALC_DER_02",
            "subject": "calculus",
            "topic": "derivative",
            "question_type": "mcq",
            "prompt_latex": r"Tính giá trị đạo hàm $f'(1)$ của hàm số $f(x) = \ln(x^{2} + 1)$.",
            "options": [
                {"key": "A", "label": r"$1$"},
                {"key": "B", "label": r"$\frac{1}{2}$"},
                {"key": "C", "label": r"$2$"},
                {"key": "D", "label": r"$0$"},
            ],
            "correct_option": "A",
            "explanation": r"Ta có $f'(x) = \frac{2x}{x^{2} + 1}$, suy ra $f'(1) = \frac{2}{1 + 1} = 1$.",
        },
        {
            "question_id": "COMP_CALC_DER_03",
            "subject": "calculus",
            "topic": "derivative",
            "question_type": "true_false",
            "prompt_latex": r"Khẳng định sau đúng hay sai: Nếu hàm số $f(x)$ đạt cực trị địa phương tại $x_{0}$ và khả vi tại $x_{0}$ thì $f'(x_{0}) = 0$.",
            "options": [
                {"key": "T", "label": "Đúng"},
                {"key": "F", "label": "Sai"},
            ],
            "correct_option": "T",
            "explanation": r"Đây là nội dung Định lý Fermat về điều kiện cần của cực trị địa phương.",
        },
        {
            "question_id": "COMP_CALC_INT_01",
            "subject": "calculus",
            "topic": "integral",
            "question_type": "mcq",
            "prompt_latex": r"Tính tích phân xác định $\displaystyle \int_{0}^{1} 3x^{2}\,dx$.",
            "options": [
                {"key": "A", "label": r"$3$"},
                {"key": "B", "label": r"$1$"},
                {"key": "C", "label": r"$\frac{3}{2}$"},
                {"key": "D", "label": r"$0$"},
            ],
            "correct_option": "B",
            "explanation": r"Nguyên hàm của $3x^{2}$ là $x^{3}$, do đó $\int_{0}^{1} 3x^{2}\,dx = \left.x^{3}\right|_{0}^{1} = 1$.",
        },
        {
            "question_id": "COMP_CALC_INT_02",
            "subject": "calculus",
            "topic": "integral",
            "question_type": "mcq",
            "prompt_latex": r"Họ nguyên hàm của hàm số $f(x) = \cos(2x)$ là:",
            "options": [
                {"key": "A", "label": r"$\sin(2x) + C$"},
                {"key": "B", "label": r"$-\frac{1}{2}\sin(2x) + C$"},
                {"key": "C", "label": r"$\frac{1}{2}\sin(2x) + C$"},
                {"key": "D", "label": r"$2\sin(2x) + C$"},
            ],
            "correct_option": "C",
            "explanation": r"Vì $\left(\frac{1}{2}\sin(2x)\right)' = \cos(2x)$, nên họ nguyên hàm là $\frac{1}{2}\sin(2x) + C$.",
        },
        {
            "question_id": "COMP_CALC_INT_03",
            "subject": "calculus",
            "topic": "integral",
            "question_type": "mcq",
            "prompt_latex": r"Tính tích phân xác định $\displaystyle \int_{1}^{e} \frac{1}{x}\,dx$.",
            "options": [
                {"key": "A", "label": r"$e$"},
                {"key": "B", "label": r"$0$"},
                {"key": "C", "label": r"$e - 1$"},
                {"key": "D", "label": r"$1$"},
            ],
            "correct_option": "D",
            "explanation": r"Ta có $\int_{1}^{e} \frac{1}{x}\,dx = \left.\ln x\right|_{1}^{e} = \ln e - \ln 1 = 1$.",
        },
    ),
    "algebra": (
        {
            "question_id": "COMP_ALG_DET_01",
            "subject": "algebra",
            "topic": "determinant",
            "question_type": "mcq",
            "prompt_latex": r"Cho ma trận $A = \begin{pmatrix} 3 & 2 \\ 1 & 4 \end{pmatrix}$. Giá trị của $\det(A)$ bằng:",
            "options": [
                {"key": "A", "label": r"$10$"},
                {"key": "B", "label": r"$14$"},
                {"key": "C", "label": r"$6$"},
                {"key": "D", "label": r"$-10$"},
            ],
            "correct_option": "A",
            "explanation": r"$\det(A) = 3 \cdot 4 - 2 \cdot 1 = 12 - 2 = 10$.",
        },
        {
            "question_id": "COMP_ALG_DET_02",
            "subject": "algebra",
            "topic": "determinant",
            "question_type": "mcq",
            "prompt_latex": r"Cho ma trận vuông $A$ cấp $3$ có $\det(A) = 2$. Giá trị của $\det(3A)$ là:",
            "options": [
                {"key": "A", "label": r"$6$"},
                {"key": "B", "label": r"$18$"},
                {"key": "C", "label": r"$54$"},
                {"key": "D", "label": r"$27$"},
            ],
            "correct_option": "C",
            "explanation": r"Với ma trận vuông cấp $n = 3$, $\det(kA) = k^{3}\det(A) = 3^{3} \cdot 2 = 54$.",
        },
        {
            "question_id": "COMP_ALG_SYS_01",
            "subject": "algebra",
            "topic": "linear_system",
            "question_type": "mcq",
            "prompt_latex": r"Hệ phương trình tuyến tính $AX = B$ (với $A$ là ma trận vuông cấp $n$) có nghiệm duy nhất khi và chỉ khi:",
            "options": [
                {"key": "A", "label": r"$\det(A) = 0$"},
                {"key": "B", "label": r"$\det(A) \neq 0$"},
                {"key": "C", "label": r"$B = 0$"},
                {"key": "D", "label": r"$\operatorname{rank}(A) < n$"},
            ],
            "correct_option": "B",
            "explanation": r"Theo định lý Cramer, hệ vuông $AX = B$ có nghiệm duy nhất $X = A^{-1}B$ khi và chỉ khi $\det(A) \neq 0$.",
        },
        {
            "question_id": "COMP_ALG_SYS_02",
            "subject": "algebra",
            "topic": "linear_system",
            "question_type": "true_false",
            "prompt_latex": r"Khẳng định sau đúng hay sai: Theo định lý Kronecker–Capelli, hệ phương trình tuyến tính $AX = B$ có nghiệm khi và chỉ khi $\operatorname{rank}(A) = \operatorname{rank}(\bar{A})$.",
            "options": [
                {"key": "T", "label": "Đúng"},
                {"key": "F", "label": "Sai"},
            ],
            "correct_option": "T",
            "explanation": r"Định lý Kronecker–Capelli khẳng định hệ có nghiệm khi và chỉ khi hạng ma trận hệ số bằng hạng ma trận mở rộng.",
        },
        {
            "question_id": "COMP_ALG_MAT_01",
            "subject": "algebra",
            "topic": "matrix",
            "question_type": "mcq",
            "prompt_latex": r"Cho hai ma trận vuông $A, B$ cùng cấp và khả nghịch. Ma trận nghịch đảo $(AB)^{-1}$ bằng:",
            "options": [
                {"key": "A", "label": r"$A^{-1}B^{-1}$"},
                {"key": "B", "label": r"$B^{-1}A^{-1}$"},
                {"key": "C", "label": r"$(BA)^{-1}$"},
                {"key": "D", "label": r"$A^{T}B^{T}$"},
            ],
            "correct_option": "B",
            "explanation": r"Kiểm tra tích: $(AB)(B^{-1}A^{-1}) = A(BB^{-1})A^{-1} = AA^{-1} = I$.",
        },
        {
            "question_id": "COMP_ALG_MAT_02",
            "subject": "algebra",
            "topic": "matrix",
            "question_type": "mcq",
            "prompt_latex": r"Ma trận $A = \begin{pmatrix} 1 & 2 \\ 2 & m \end{pmatrix}$ KHÔNG khả nghịch khi giá trị của $m$ bằng:",
            "options": [
                {"key": "A", "label": r"$1$"},
                {"key": "B", "label": r"$2$"},
                {"key": "C", "label": r"$4$"},
                {"key": "D", "label": r"$-4$"},
            ],
            "correct_option": "C",
            "explanation": r"Ma trận không khả nghịch khi $\det(A) = m - 4 = 0 \iff m = 4$.",
        },
        {
            "question_id": "COMP_ALG_RNK_01",
            "subject": "algebra",
            "topic": "rank",
            "question_type": "mcq",
            "prompt_latex": r"Hạng của ma trận $A = \begin{pmatrix} 1 & 2 & 3 \\ 2 & 4 & 6 \\ 0 & 0 & 0 \end{pmatrix}$ bằng:",
            "options": [
                {"key": "A", "label": r"$0$"},
                {"key": "B", "label": r"$1$"},
                {"key": "C", "label": r"$2$"},
                {"key": "D", "label": r"$3$"},
            ],
            "correct_option": "B",
            "explanation": r"Hàng 2 gấp đôi hàng 1 và hàng 3 bằng $0$, sau biến đổi bậc thang chỉ còn $1$ hàng khác $0$ nên $\operatorname{rank}(A) = 1$.",
        },
        {
            "question_id": "COMP_ALG_RNK_02",
            "subject": "algebra",
            "topic": "rank",
            "question_type": "true_false",
            "prompt_latex": r"Khẳng định sau đúng hay sai: Các phép biến đổi sơ cấp trên hàng không làm thay đổi hạng của ma trận.",
            "options": [
                {"key": "T", "label": "Đúng"},
                {"key": "F", "label": "Sai"},
            ],
            "correct_option": "T",
            "explanation": r"Phép biến đổi sơ cấp tương đương với nhân trái ma trận khả nghịch nên bảo toàn hạng ma trận.",
        },
        {
            "question_id": "COMP_ALG_VEC_01",
            "subject": "algebra",
            "topic": "vector_space",
            "question_type": "mcq",
            "prompt_latex": r"Trong không gian $\mathbb{R}^{3}$, số lượng vectơ tối đa trong một hệ độc lập tuyến tính là:",
            "options": [
                {"key": "A", "label": r"$1$"},
                {"key": "B", "label": r"$2$"},
                {"key": "C", "label": r"$3$"},
                {"key": "D", "label": r"$4$"},
            ],
            "correct_option": "C",
            "explanation": r"Vì $\dim(\mathbb{R}^{3}) = 3$, mọi hệ gồm nhiều hơn $3$ vectơ đều phụ thuộc tuyến tính.",
        },
        {
            "question_id": "COMP_ALG_VEC_02",
            "subject": "algebra",
            "topic": "vector_space",
            "question_type": "mcq",
            "prompt_latex": r"Hai vectơ $u = (1, 2)$ và $v = (2, k)$ trong $\mathbb{R}^{2}$ phụ thuộc tuyến tính khi và chỉ khi:",
            "options": [
                {"key": "A", "label": r"$k = 4$"},
                {"key": "B", "label": r"$k = 1$"},
                {"key": "C", "label": r"$k = -4$"},
                {"key": "D", "label": r"$k = 0$"},
            ],
            "correct_option": "A",
            "explanation": r"Hai vectơ phụ thuộc tuyến tính khi $\det\begin{pmatrix} 1 & 2 \\ 2 & k \end{pmatrix} = k - 4 = 0 \iff k = 4$.",
        },
    ),
}


# ---------------------------------------------------------------------------
# Pure helper utilities
# ---------------------------------------------------------------------------

def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _parse_iso_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    raw = str(value).strip()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _format_pct_label(pct: float) -> str:
    rounded = round(float(pct), 1)
    if abs(rounded - round(rounded)) < 1e-9:
        return f"{int(round(rounded))}%"
    return f"{rounded:.1f}%"


def _mastery_status_from_pct(pct: float) -> tuple[str, str]:
    if pct < 50.0:
        return "gap", "Lỗ hổng — cần ôn gấp"
    if pct < 80.0:
        return "developing", "Chưa chắc — cần củng cố"
    return "mastered", "Vững"


def _normalize_options(
    raw_options: Any,
    question_type: str,
    correct_option: str = "",
) -> list[dict[str, str]]:
    """Normalize option payloads from `objective_questions` or fallback bank."""
    if isinstance(raw_options, str):
        try:
            raw_options = json.loads(raw_options)
        except json.JSONDecodeError:
            raw_options = []
    if not isinstance(raw_options, list):
        raw_options = []

    normalized: list[dict[str, str]] = []
    default_keys = ["A", "B", "C", "D", "E", "F"]
    tf_keys = ["T", "F"]
    if correct_option.strip().lower() in ("true", "false"):
        tf_keys = ["true", "false"]
    elif correct_option.strip().lower() in ("đúng", "sai"):
        tf_keys = ["Đúng", "Sai"]

    for idx, item in enumerate(raw_options):
        if isinstance(item, dict):
            key = str(item.get("key") or item.get("id") or item.get("value") or "").strip()
            label = str(item.get("label") or item.get("text") or key).strip()
            if not key:
                key = tf_keys[idx] if question_type == "true_false" and idx < 2 else (
                    default_keys[idx] if idx < len(default_keys) else str(idx + 1)
                )
            normalized.append({"key": key, "label": label})
        else:
            label = str(item).strip()
            if question_type == "true_false" and idx < 2:
                key = tf_keys[idx]
            else:
                key = default_keys[idx] if idx < len(default_keys) else str(idx + 1)
            normalized.append({"key": key, "label": label})

    if not normalized and question_type == "true_false":
        return [
            {"key": tf_keys[0], "label": "Đúng"},
            {"key": tf_keys[1], "label": "Sai"},
        ]
    return normalized


def _clamp_schedule_to_goal(
    now_dt: datetime,
    scheduled_days: float,
    target_exam_date_str: Optional[str],
) -> tuple[float, datetime, bool]:
    """Clamp next due timestamp so it does not exceed a future `target_exam_date`."""
    days = max(0.25, float(scheduled_days))
    due_dt = now_dt + timedelta(days=days)
    target_d = _parse_iso_date(target_exam_date_str)
    if target_d is None:
        return round(days, 2), due_dt, False

    days_to_exam = (target_d - now_dt.date()).days
    if days_to_exam <= 0:
        return round(days, 2), due_dt, False

    if days > float(days_to_exam):
        clamped_days = max(0.25, float(days_to_exam))
        clamped_due = now_dt + timedelta(days=clamped_days)
        if clamped_due.date() > target_d:
            clamped_due = datetime(
                target_d.year, target_d.month, target_d.day, 12, 0, 0, tzinfo=timezone.utc
            )
        return round(clamped_days, 2), clamped_due, True

    return round(days, 2), due_dt, False


def _compute_fsrs_step(
    *,
    stability: float,
    difficulty: float,
    reps: int,
    lapses: int,
    state: str,
    last_reviewed_at: Optional[str],
    rating: int,
    now_dt: datetime,
) -> dict[str, Any]:
    """Pure-Python FSRS-4.5 scheduler transition for ratings 1..4."""
    if rating not in (1, 2, 3, 4):
        raise ValueError(f"Mức đánh giá FSRS không hợp lệ: {rating!r}. Chọn 1 (Quên), 2 (Khó), 3 (Tốt), hoặc 4 (Dễ).")

    w = FSRS_WEIGHTS
    prev_s = max(0.1, float(stability))
    prev_d = _clamp(float(difficulty), 1.0, 10.0)
    prev_reps = max(0, int(reps))
    prev_lapses = max(0, int(lapses))

    last_dt = _parse_iso_datetime(last_reviewed_at)
    elapsed_days = (
        max(0.0, (now_dt - last_dt).total_seconds() / 86400.0)
        if last_dt is not None
        else 0.0
    )

    # First-ever review on a new card
    if state == "new" or prev_reps == 0:
        new_s = max(0.2, w[rating - 1])
        new_d = _clamp(w[4] - math.exp(w[5] * (rating - 1)) + 1.0, 1.0, 10.0)
        if rating == 1:
            new_lapses = prev_lapses + 1
            new_state = "relearning"
            scheduled_days = 0.25
        elif rating == 2:
            new_lapses = prev_lapses
            new_state = "learning"
            scheduled_days = round(max(0.5, new_s), 2)
        elif rating == 3:
            new_lapses = prev_lapses
            new_state = "review"
            scheduled_days = round(max(1.0, new_s), 2)
        else:  # rating == 4
            new_lapses = prev_lapses
            new_state = "review"
            scheduled_days = round(max(4.0, new_s), 2)

        return {
            "stability": round(new_s, 4),
            "difficulty": round(new_d, 4),
            "elapsed_days": round(elapsed_days, 4),
            "scheduled_days": scheduled_days,
            "reps": prev_reps + 1,
            "lapses": new_lapses,
            "state": new_state,
            "last_rating": rating,
        }

    # Subsequent review: power forgetting curve R(t, S) = (1 + 19/81 * t / S)^(-0.5)
    retrievability = (1.0 + (19.0 / 81.0) * elapsed_days / prev_s) ** (-0.5)
    d0_good = _clamp(w[4] - math.exp(w[5] * 2.0) + 1.0, 1.0, 10.0)
    next_d_raw = prev_d - w[6] * (rating - 3)
    new_d = _clamp(w[7] * d0_good + (1.0 - w[7]) * next_d_raw, 1.0, 10.0)

    if rating == 1:
        # Lapse: drop stability sharply, mark relearning, schedule soon (0.25 - 1 day)
        r_for_lapse = min(retrievability, 0.92)
        s_forget = (
            w[11]
            * (new_d ** (-w[12]))
            * (((prev_s + 1.0) ** w[13]) - 1.0)
            * math.exp(w[14] * (1.0 - r_for_lapse))
        )
        new_s = _clamp(min(prev_s * 0.5, max(0.2, s_forget)), 0.2, prev_s * 0.6)
        new_lapses = prev_lapses + 1
        new_state = "relearning"
        scheduled_days = round(_clamp(new_s, 0.25, 1.0), 2)
    else:
        # Recall success (Hard / Good / Easy): ensure meaningful positive growth even on same-day review
        r_eff = min(retrievability, 0.92) if elapsed_days < 0.05 else retrievability
        hard_penalty = w[15] if rating == 2 else 1.0
        easy_bonus = w[16] if rating == 4 else 1.0
        gain = (
            math.exp(w[8])
            * (11.0 - new_d)
            * (prev_s ** (-w[9]))
            * (math.exp(w[10] * (1.0 - r_eff)) - 1.0)
            * hard_penalty
            * easy_bonus
        )
        new_s = _clamp(prev_s * (1.0 + max(0.05 * rating, gain)), 0.25, 36500.0)
        new_lapses = prev_lapses
        new_state = "review"
        scheduled_days = round(max(0.5 if rating == 2 else 1.0, new_s), 2)

    return {
        "stability": round(new_s, 4),
        "difficulty": round(new_d, 4),
        "elapsed_days": round(elapsed_days, 4),
        "scheduled_days": scheduled_days,
        "reps": prev_reps + 1,
        "lapses": new_lapses,
        "state": new_state,
        "last_rating": rating,
    }


# ---------------------------------------------------------------------------
# LearningLoopService
# ---------------------------------------------------------------------------

class LearningLoopService:
    """SQLite-backed Post-Assessment Learning Loop service (Phase 7.2B)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _validate_subject(subject: Optional[str], *, required: bool = False) -> Optional[str]:
        if subject is None:
            if required:
                raise ValueError("Môn học không được để trống ('calculus' hoặc 'algebra').")
            return None
        clean = str(subject).strip().lower()
        if clean not in VALID_SUBJECTS:
            raise ValueError(f"Môn học không hợp lệ: {subject!r}. Chỉ hỗ trợ {VALID_SUBJECTS}.")
        return clean

    @staticmethod
    def _check_access(target_user_id: str, actor: Optional[dict[str, Any]]) -> None:
        clean_uid = (target_user_id or "").strip()
        if not clean_uid:
            raise ValueError("user_id không được để trống.")
        if actor is None:
            return
        require_student_data_access(actor, clean_uid)

    def _ensure_user_exists(self, user_id: str) -> None:
        if self.db.get_user(user_id) is None:
            self.db.upsert_user(user_id=user_id)

    def _is_pure_parse_error_oral(
        self,
        conn: Any,
        eval_row: dict[str, Any],
    ) -> bool:
        """Detect oral sessions that had ONLY parse_error and no valid graded evidence."""
        if eval_row.get("teacher_score_10") is not None:
            return False
        parse_err_count = int(eval_row.get("sympy_parse_error_count") or 0)
        final_score = eval_row.get("final_score")
        if final_score is None:
            return True
        if parse_err_count <= 0:
            return False
        if float(final_score) > 0.0:
            return False

        turns = conn.execute(
            """
            SELECT tier, sympy_status, rubric_score
            FROM turns
            WHERE session_id = ? AND role = 'student'
            """,
            (eval_row["session_id"],),
        ).fetchall()

        if not turns:
            return str(eval_row.get("initial_sympy_status") or "").lower() == "parse_error"

        has_valid_sympy = any(
            str(t["sympy_status"] or "").lower() in ("correct", "wrong")
            for t in turns
        )
        has_valid_tier1 = float(eval_row.get("tier1_score") or 0.0) > 0.0
        all_sympy_parse_error = any(
            str(t["sympy_status"] or "").lower() == "parse_error"
            for t in turns
        ) and not has_valid_sympy
        return all_sympy_parse_error and not has_valid_tier1

    # ------------------------------------------------------------------
    # Feature 1: Mastery Gap Map (`0%` != `Chưa đủ dữ liệu`)
    # ------------------------------------------------------------------

    def get_mastery_gap_map(
        self,
        user_id: str,
        subject: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Compute topic-level mastery across oral, hybrid exam, and comprehensive tests.

        Invariant:
        - `valid_attempts == 0` -> `status='insufficient_data'`, `mastery_pct=None`,
          `display_label='Chưa đủ dữ liệu'` (NEVER `0%`).
        - `valid_attempts >= 1` with all valid attempts scoring 0 ->
          `status='gap'`, `mastery_pct=0.0`, `display_label='0%'`.
        """
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=False)
        subjects = [clean_subject] if clean_subject else list(VALID_SUBJECTS)

        buckets: dict[tuple[str, str], dict[str, Any]] = {}

        def _ensure_bucket(subj: str, topic: str) -> dict[str, Any]:
            key = (subj, topic)
            if key not in buckets:
                buckets[key] = {
                    "subject": subj,
                    "topic": topic,
                    "valid_attempts": 0,
                    "invalid_or_skipped_count": 0,
                    "score_sum": 0.0,
                    "sources": {"oral": 0, "exam": 0, "comprehensive": 0},
                    "last_evidence_at": None,
                }
            return buckets[key]

        for subj in subjects:
            for topic in SUBJECT_TOPICS[subj]:
                _ensure_bucket(subj, topic)

        def _touch_ts(bucket: dict[str, Any], ts: Optional[str]) -> None:
            if ts and (bucket["last_evidence_at"] is None or str(ts) > str(bucket["last_evidence_at"])):
                bucket["last_evidence_at"] = str(ts)

        with self.db.connect() as conn:
            # --- Source 2 first: exam_item_responses (tracks linked oral_session_ids) ---
            exam_sql = """
                SELECT response_id, subject, topic, item_type, student_answer,
                       is_correct, score_ratio, sympy_status, oral_session_id,
                       is_valid_evidence, created_at
                FROM exam_item_responses
                WHERE user_id = ?
            """
            exam_params: list[Any] = [clean_uid]
            if clean_subject:
                exam_sql += " AND subject = ?"
                exam_params.append(clean_subject)

            linked_oral_sessions: set[str] = set()
            for row in conn.execute(exam_sql, exam_params).fetchall():
                subj = str(row["subject"])
                topic = str(row["topic"] or "").strip()
                if subj not in VALID_SUBJECTS or not topic:
                    continue
                bucket = _ensure_bucket(subj, topic)

                sympy_st = str(row["sympy_status"] or "").strip().lower()
                is_valid_flag = int(row["is_valid_evidence"] or 0) == 1
                score_ratio = row["score_ratio"]
                ans_text = str(row["student_answer"] or "").strip()
                oral_sid = (row["oral_session_id"] or "").strip()

                is_blank_ungraded = (
                    row["is_correct"] is None and not ans_text and not oral_sid
                )
                if (not is_valid_flag) or (score_ratio is None) or (sympy_st == "parse_error") or is_blank_ungraded:
                    bucket["invalid_or_skipped_count"] += 1
                    continue

                ratio_val = _clamp(float(score_ratio), 0.0, 1.0)
                bucket["valid_attempts"] += 1
                bucket["score_sum"] += ratio_val
                bucket["sources"]["exam"] += 1
                _touch_ts(bucket, row["created_at"])
                if oral_sid:
                    linked_oral_sessions.add(oral_sid)

            # --- Source 1: evaluations + sessions + problems ---
            oral_sql = """
                SELECT
                    e.session_id, e.problem_id, e.subject, p.topic,
                    e.tier1_score, e.tier2_score, e.tier3_score,
                    e.final_score, e.understanding_level,
                    e.teacher_level, e.teacher_score_10,
                    e.sympy_parse_error_count, e.created_at,
                    s.status AS session_status,
                    s.initial_sympy_status,
                    s.finished_at
                FROM evaluations e
                JOIN sessions s ON s.session_id = e.session_id
                JOIN problems p ON p.problem_id = e.problem_id
                WHERE e.user_id = ?
            """
            oral_params: list[Any] = [clean_uid]
            if clean_subject:
                oral_sql += " AND e.subject = ?"
                oral_params.append(clean_subject)

            for row in conn.execute(oral_sql, oral_params).fetchall():
                d = dict(row)
                if d["session_id"] in linked_oral_sessions:
                    continue
                subj = str(d["subject"])
                topic = str(d["topic"] or "").strip()
                if subj not in VALID_SUBJECTS or not topic:
                    continue
                bucket = _ensure_bucket(subj, topic)

                if str(d.get("session_status") or "") != "completed":
                    bucket["invalid_or_skipped_count"] += 1
                    continue
                if self._is_pure_parse_error_oral(conn, d):
                    bucket["invalid_or_skipped_count"] += 1
                    continue

                if d.get("teacher_score_10") is not None:
                    ratio_val = _clamp(float(d["teacher_score_10"]) / 10.0, 0.0, 1.0)
                else:
                    ratio_val = _clamp(float(d["final_score"]), 0.0, 1.0)

                bucket["valid_attempts"] += 1
                bucket["score_sum"] += ratio_val
                bucket["sources"]["oral"] += 1
                _touch_ts(bucket, d.get("finished_at") or d.get("created_at"))

            # Incomplete / aborted oral sessions without evaluations -> invalid_or_skipped_count
            incomplete_sql = """
                SELECT s.subject, p.topic
                FROM sessions s
                JOIN problems p ON p.problem_id = s.problem_id
                LEFT JOIN evaluations e ON e.session_id = s.session_id
                WHERE s.user_id = ? AND e.session_id IS NULL
            """
            incomplete_params: list[Any] = [clean_uid]
            if clean_subject:
                incomplete_sql += " AND s.subject = ?"
                incomplete_params.append(clean_subject)

            for row in conn.execute(incomplete_sql, incomplete_params).fetchall():
                subj = str(row["subject"])
                topic = str(row["topic"] or "").strip()
                if subj in VALID_SUBJECTS and topic:
                    _ensure_bucket(subj, topic)["invalid_or_skipped_count"] += 1

            # --- Source 3: completed comprehensive_tests ---
            comp_sql = """
                SELECT test_id, subject, topic_breakdown_json, completed_at
                FROM comprehensive_tests
                WHERE user_id = ? AND status = 'completed'
            """
            comp_params: list[Any] = [clean_uid]
            if clean_subject:
                comp_sql += " AND subject = ?"
                comp_params.append(clean_subject)

            for row in conn.execute(comp_sql, comp_params).fetchall():
                subj = str(row["subject"])
                if subj not in VALID_SUBJECTS:
                    continue
                try:
                    breakdown = json.loads(row["topic_breakdown_json"] or "{}")
                except json.JSONDecodeError:
                    breakdown = {}
                if not isinstance(breakdown, dict):
                    continue
                for topic, info in breakdown.items():
                    if not isinstance(info, dict):
                        continue
                    clean_topic = str(topic).strip()
                    if not clean_topic:
                        continue
                    bucket = _ensure_bucket(subj, clean_topic)
                    vc = int(info.get("valid_count") or 0)
                    tc = int(info.get("total_count") if info.get("total_count") is not None else vc)
                    sc = int(info.get("skipped_count") if info.get("skipped_count") is not None else max(0, tc - vc))
                    if sc > 0:
                        bucket["invalid_or_skipped_count"] += sc
                    if vc > 0:
                        if info.get("correct_count") is not None:
                            added_score = _clamp(float(info["correct_count"]), 0.0, float(vc))
                        elif info.get("score_ratio") is not None:
                            added_score = _clamp(float(info["score_ratio"]), 0.0, 1.0) * vc
                        else:
                            continue
                        bucket["valid_attempts"] += vc
                        bucket["score_sum"] += added_score
                        bucket["sources"]["comprehensive"] += vc
                        _touch_ts(bucket, row["completed_at"])

        # Finalize structured topic list in canonical order
        ordered_keys: list[tuple[str, str]] = []
        for subj in subjects:
            for topic in SUBJECT_TOPICS[subj]:
                ordered_keys.append((subj, topic))
        for key in sorted(buckets.keys()):
            if key not in ordered_keys:
                ordered_keys.append(key)

        topics_out: list[dict[str, Any]] = []
        evaluated_ratios: list[float] = []
        counts = {"insufficient": 0, "gap": 0, "developing": 0, "mastered": 0}

        for key in ordered_keys:
            b = buckets[key]
            valid_n = int(b["valid_attempts"])
            if valid_n == 0:
                mastery_ratio = None
                mastery_pct = None
                status = "insufficient_data"
                status_label = INSUFFICIENT_DATA_LABEL
                display_label = INSUFFICIENT_DATA_LABEL
                counts["insufficient"] += 1
            else:
                mastery_ratio = round(_clamp(b["score_sum"] / valid_n, 0.0, 1.0), 4)
                mastery_pct = round(mastery_ratio * 100.0, 1)
                status, status_label = _mastery_status_from_pct(mastery_pct)
                display_label = _format_pct_label(mastery_pct)
                evaluated_ratios.append(mastery_ratio)
                counts[status] += 1

            topics_out.append(
                {
                    "subject": b["subject"],
                    "subject_label": SUBJECT_LABELS.get(b["subject"], b["subject"]),
                    "topic": b["topic"],
                    "topic_label": TOPIC_LABELS.get(b["topic"], b["topic"]),
                    "valid_attempts": valid_n,
                    "invalid_or_skipped_count": int(b["invalid_or_skipped_count"]),
                    "score_sum": round(float(b["score_sum"]), 4),
                    "mastery_ratio": mastery_ratio,
                    "mastery_pct": mastery_pct,
                    "status": status,
                    "status_label": status_label,
                    "display_label": display_label,
                    "sources": dict(b["sources"]),
                    "last_evidence_at": b["last_evidence_at"],
                }
            )

        overall_pct = (
            round((sum(evaluated_ratios) / len(evaluated_ratios)) * 100.0, 1)
            if evaluated_ratios
            else None
        )
        return {
            "user_id": clean_uid,
            "subject": clean_subject,
            "topics": topics_out,
            "summary": {
                "total_topics": len(topics_out),
                "evaluated_topics": len(evaluated_ratios),
                "insufficient_topics": counts["insufficient"],
                "gap_topics": counts["gap"],
                "developing_topics": counts["developing"],
                "mastered_topics": counts["mastered"],
                "overall_mastery_pct": overall_pct,
                "overall_display_label": (
                    INSUFFICIENT_DATA_LABEL if overall_pct is None else _format_pct_label(overall_pct)
                ),
            },
        }

    # ------------------------------------------------------------------
    # Feature 2: FSRS-4.5 Spaced Repetition & Study Goals
    # ------------------------------------------------------------------

    def set_study_goal(
        self,
        user_id: str,
        subject: str,
        target_exam_date: str,
        daily_limit: int = 10,
        actor: Optional[dict[str, Any]] = None,
        now: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Persist or update the student's target exam date & daily FSRS limit."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=True)
        assert clean_subject is not None

        parsed_date = _parse_iso_date(target_exam_date)
        if parsed_date is None:
            raise ValueError("Ngày thi mục tiêu phải theo định dạng YYYY-MM-DD hợp lệ.")
        limit_val = max(1, min(100, int(daily_limit)))

        self._ensure_user_exists(clean_uid)
        now_dt = now or datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        iso_date_str = parsed_date.isoformat()

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO study_goals (user_id, subject, target_exam_date, daily_limit, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, subject) DO UPDATE SET
                    target_exam_date = excluded.target_exam_date,
                    daily_limit = excluded.daily_limit,
                    updated_at = excluded.updated_at
                """,
                (clean_uid, clean_subject, iso_date_str, limit_val, now_iso),
            )

            # Clamp any existing FSRS cards whose due_at now exceeds the new target exam date
            days_to_exam = (parsed_date - now_dt.date()).days
            if days_to_exam >= 1:
                cards = conn.execute(
                    "SELECT card_id, due_at, scheduled_days FROM fsrs_cards WHERE user_id = ? AND subject = ?",
                    (clean_uid, clean_subject),
                ).fetchall()
                for c in cards:
                    due_dt = _parse_iso_datetime(c["due_at"])
                    if due_dt is not None and due_dt.date() > parsed_date:
                        clamped_days, clamped_due, _ = _clamp_schedule_to_goal(
                            now_dt, float(c["scheduled_days"] or 1.0), iso_date_str
                        )
                        conn.execute(
                            "UPDATE fsrs_cards SET scheduled_days = ?, due_at = ? WHERE card_id = ?",
                            (clamped_days, clamped_due.isoformat(), c["card_id"]),
                        )

        return self.get_study_goal(clean_uid, clean_subject, actor=actor, now=now_dt) or {}

    def get_study_goal(
        self,
        user_id: str,
        subject: str,
        actor: Optional[dict[str, Any]] = None,
        now: Optional[datetime] = None,
    ) -> Optional[dict[str, Any]]:
        """Retrieve the persisted study goal for `(user_id, subject)`."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=True)
        assert clean_subject is not None

        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM study_goals WHERE user_id = ? AND subject = ?",
                (clean_uid, clean_subject),
            ).fetchone()
        if not row:
            return None

        d = dict(row)
        now_dt = now or datetime.now(timezone.utc)
        target_d = _parse_iso_date(d.get("target_exam_date"))
        d["days_remaining"] = (target_d - now_dt.date()).days if target_d else None
        return d

    def sync_fsrs_cards(
        self,
        user_id: str,
        subject: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
        now: Optional[datetime] = None,
    ) -> list[dict[str, Any]]:
        """Ensure FSRS cards exist ONLY for topics with valid evidence (`valid_attempts >= 1`).

        Topics with `status == 'insufficient_data'` NEVER receive a card.
        Existing cards keep their persisted FSRS review history intact.
        """
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=False)

        gap_map = self.get_mastery_gap_map(clean_uid, subject=clean_subject, actor=actor)
        eligible = [t for t in gap_map["topics"] if int(t["valid_attempts"]) >= 1]
        if not eligible:
            return self._fetch_fsrs_rows(clean_uid, clean_subject)

        self._ensure_user_exists(clean_uid)
        now_dt = now or datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()

        goals_by_subj: dict[str, Optional[dict[str, Any]]] = {}
        for subj in VALID_SUBJECTS:
            if clean_subject and subj != clean_subject:
                continue
            goals_by_subj[subj] = self.get_study_goal(clean_uid, subj, actor=actor, now=now_dt)

        with self.db.connect() as conn:
            for item in eligible:
                subj = item["subject"]
                topic = item["topic"]
                pct = float(item["mastery_pct"] if item["mastery_pct"] is not None else 0.0)

                if pct < 50.0:
                    init_s, init_d, init_days = 0.8, 7.0, 0.0
                elif pct < 80.0:
                    init_s, init_d, init_days = 1.5, 5.5, 0.0
                else:
                    init_s, init_d, init_days = 3.0, 3.5, 1.0

                goal = goals_by_subj.get(subj)
                if init_days > 0.0:
                    sched_days, due_dt, _ = _clamp_schedule_to_goal(
                        now_dt,
                        init_days,
                        goal["target_exam_date"] if goal else None,
                    )
                else:
                    sched_days = max(0.25, init_s)
                    due_dt = now_dt

                card_id = f"fsrs_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT OR IGNORE INTO fsrs_cards (
                        card_id, user_id, subject, topic,
                        stability, difficulty, elapsed_days, scheduled_days,
                        reps, lapses, state, last_rating,
                        due_at, last_reviewed_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        card_id,
                        clean_uid,
                        subj,
                        topic,
                        init_s,
                        init_d,
                        0.0,
                        sched_days,
                        0,
                        0,
                        "new",
                        None,
                        due_dt.isoformat(),
                        None,
                        now_iso,
                    ),
                )

        return self._fetch_fsrs_rows(clean_uid, clean_subject)

    def _fetch_fsrs_rows(self, user_id: str, subject: Optional[str]) -> list[dict[str, Any]]:
        sql = "SELECT * FROM fsrs_cards WHERE user_id = ?"
        params: list[Any] = [user_id]
        if subject:
            sql += " AND subject = ?"
            params.append(subject)
        sql += " ORDER BY due_at ASC, topic ASC"
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def get_fsrs_schedule(
        self,
        user_id: str,
        subject: Optional[str] = None,
        now: Optional[datetime] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Sync valid-evidence FSRS cards and return prioritized review schedule."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=False)
        now_dt = now or datetime.now(timezone.utc)

        raw_cards = self.sync_fsrs_cards(clean_uid, subject=clean_subject, actor=actor, now=now_dt)
        gap_map = self.get_mastery_gap_map(clean_uid, subject=clean_subject, actor=actor)
        topic_lookup = {(t["subject"], t["topic"]): t for t in gap_map["topics"]}

        goals: dict[str, dict[str, Any]] = {}
        for subj in ([clean_subject] if clean_subject else list(VALID_SUBJECTS)):
            g = self.get_study_goal(clean_uid, subj, actor=actor, now=now_dt)
            if g is not None:
                goals[subj] = g

        enriched: list[dict[str, Any]] = []
        for card in raw_cards:
            key = (card["subject"], card["topic"])
            t_info = topic_lookup.get(key, {})
            # Never show orphan cards if topic has 0 valid attempts
            if int(t_info.get("valid_attempts", 0)) < 1:
                continue

            due_dt = _parse_iso_datetime(card["due_at"]) or now_dt
            is_due = due_dt <= now_dt
            delta_days = round((due_dt - now_dt).total_seconds() / 86400.0, 2)
            goal = goals.get(card["subject"])

            item = dict(card)
            item["topic_label"] = TOPIC_LABELS.get(card["topic"], card["topic"])
            item["subject_label"] = SUBJECT_LABELS.get(card["subject"], card["subject"])
            item["mastery_pct"] = t_info.get("mastery_pct")
            item["mastery_display"] = t_info.get("display_label", INSUFFICIENT_DATA_LABEL)
            item["mastery_status"] = t_info.get("status", "insufficient_data")
            item["is_due"] = is_due
            item["days_until_due"] = delta_days
            item["target_exam_date"] = goal["target_exam_date"] if goal else None
            item["days_to_exam"] = goal["days_remaining"] if goal else None
            item["last_rating_label"] = (
                FSRS_RATINGS[int(card["last_rating"])]["label"]
                if card.get("last_rating") in FSRS_RATINGS
                else None
            )
            enriched.append(item)

        enriched.sort(
            key=lambda c: (
                0 if c["is_due"] else 1,
                str(c["due_at"]),
                float(c["mastery_pct"] if c["mastery_pct"] is not None else 100.0),
            )
        )

        due_cards = [c for c in enriched if c["is_due"]]
        upcoming_cards = [c for c in enriched if not c["is_due"]]
        return {
            "user_id": clean_uid,
            "subject": clean_subject,
            "goals": goals,
            "goal": goals.get(clean_subject) if clean_subject else None,
            "cards": enriched,
            "due_cards": due_cards,
            "upcoming_cards": upcoming_cards,
            "due_count": len(due_cards),
            "total_cards": len(enriched),
        }

    def review_fsrs_card(
        self,
        card_id: str,
        rating: int,
        now: Optional[datetime] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Record a student review (1=Quên, 2=Khó, 3=Tốt, 4=Dễ) and persist to SQLite."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM fsrs_cards WHERE card_id = ?", (card_id,)
            ).fetchone()
        if not row:
            raise ValueError(f"Không tìm thấy thẻ ôn tập FSRS: {card_id!r}")

        card = dict(row)
        self._check_access(str(card["user_id"]), actor)

        now_dt = now or datetime.now(timezone.utc)
        next_vals = _compute_fsrs_step(
            stability=float(card["stability"]),
            difficulty=float(card["difficulty"]),
            reps=int(card["reps"]),
            lapses=int(card["lapses"]),
            state=str(card["state"]),
            last_reviewed_at=card.get("last_reviewed_at"),
            rating=int(rating),
            now_dt=now_dt,
        )

        goal = self.get_study_goal(card["user_id"], card["subject"], actor=actor, now=now_dt)
        clamped_days, due_dt, clamped_by_goal = _clamp_schedule_to_goal(
            now_dt,
            float(next_vals["scheduled_days"]),
            goal["target_exam_date"] if goal else None,
        )

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE fsrs_cards
                SET stability = ?,
                    difficulty = ?,
                    elapsed_days = ?,
                    scheduled_days = ?,
                    reps = ?,
                    lapses = ?,
                    state = ?,
                    last_rating = ?,
                    due_at = ?,
                    last_reviewed_at = ?
                WHERE card_id = ?
                """,
                (
                    next_vals["stability"],
                    next_vals["difficulty"],
                    next_vals["elapsed_days"],
                    clamped_days,
                    next_vals["reps"],
                    next_vals["lapses"],
                    next_vals["state"],
                    next_vals["last_rating"],
                    due_dt.isoformat(),
                    now_dt.isoformat(),
                    card_id,
                ),
            )
            updated_row = conn.execute(
                "SELECT * FROM fsrs_cards WHERE card_id = ?", (card_id,)
            ).fetchone()

        updated = dict(updated_row) if updated_row else {}
        updated["topic_label"] = TOPIC_LABELS.get(updated.get("topic", ""), updated.get("topic", ""))
        updated["rating_label"] = FSRS_RATINGS[int(rating)]["label"]
        updated["clamped_by_goal"] = clamped_by_goal
        updated["target_exam_date"] = goal["target_exam_date"] if goal else None
        return updated

    # ------------------------------------------------------------------
    # Feature 3: Mistake Bank & Unified Learning History (User-Isolated)
    # ------------------------------------------------------------------

    def get_mistake_bank(
        self,
        user_id: str,
        subject: Optional[str] = None,
        topic: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Collect mistakes & low-scoring items strictly belonging to `user_id`."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=False)
        clean_topic = (topic or "").strip() or None

        mistakes: list[dict[str, Any]] = []

        with self.db.connect() as conn:
            # 1. Hybrid exam item responses (only valid evidence, non-parse_error, non-in_progress attempts)
            exam_sql = """
                SELECT
                    r.response_id, r.attempt_id, r.subject, r.topic,
                    r.item_type, r.question_ref_id, r.student_answer,
                    r.is_correct, r.score_ratio, r.sympy_status, r.created_at,
                    a.status AS attempt_status,
                    oq.prompt_latex AS oq_prompt,
                    oq.correct_option AS oq_correct,
                    oq.explanation AS oq_explanation,
                    p.prompt_latex AS prob_prompt
                FROM exam_item_responses r
                JOIN exam_attempts a ON a.attempt_id = r.attempt_id
                LEFT JOIN objective_questions oq ON oq.question_id = r.question_ref_id
                LEFT JOIN problems p ON p.problem_id = r.question_ref_id
                WHERE r.user_id = ?
                  AND a.status != 'in_progress'
                  AND r.is_valid_evidence = 1
                  AND LOWER(COALESCE(r.sympy_status, '')) != 'parse_error'
                  AND (r.is_correct = 0 OR (r.score_ratio IS NOT NULL AND r.score_ratio < 0.75))
            """
            exam_params: list[Any] = [clean_uid]
            if clean_subject:
                exam_sql += " AND r.subject = ?"
                exam_params.append(clean_subject)
            if clean_topic:
                exam_sql += " AND r.topic = ?"
                exam_params.append(clean_topic)

            for row in conn.execute(exam_sql, exam_params).fetchall():
                d = dict(row)
                ratio = float(d["score_ratio"]) if d["score_ratio"] is not None else 0.0
                prompt_text = d.get("oq_prompt") or d.get("prob_prompt") or f"Câu hỏi {d['question_ref_id']}"
                feedback = (
                    d.get("oq_explanation")
                    or (f"Đáp án đúng: {d['oq_correct']}" if d.get("oq_correct") else "Cần xem lại lời giải và ôn lại chuyên đề này.")
                )
                mistakes.append(
                    {
                        "mistake_id": f"exam_{d['response_id']}",
                        "user_id": clean_uid,
                        "source": "exam",
                        "source_label": "Đề hỗn hợp",
                        "source_id": d["attempt_id"],
                        "question_id": d["question_ref_id"],
                        "subject": d["subject"],
                        "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
                        "topic": d["topic"],
                        "topic_label": TOPIC_LABELS.get(d["topic"], d["topic"]),
                        "item_type": d["item_type"],
                        "prompt_latex": prompt_text,
                        "student_answer": d.get("student_answer") or "",
                        "correct_answer": d.get("oq_correct") or "",
                        "score_ratio": round(ratio, 4),
                        "score_pct": round(ratio * 100.0, 1),
                        "feedback": feedback,
                        "created_at": d["created_at"],
                    }
                )

            # 2. Oral sessions evaluated as ChuaHieu or ChuaChac
            oral_sql = """
                SELECT
                    e.session_id, e.problem_id, e.subject, p.topic,
                    p.prompt_latex, e.final_score, e.understanding_level,
                    e.teacher_level, e.teacher_score_10, e.summary_feedback,
                    e.sympy_parse_error_count, e.tier1_score,
                    s.submitted_answer_latex, s.initial_sympy_status,
                    s.finished_at, e.created_at
                FROM evaluations e
                JOIN sessions s ON s.session_id = e.session_id
                JOIN problems p ON p.problem_id = e.problem_id
                WHERE e.user_id = ?
                  AND s.status = 'completed'
                  AND COALESCE(e.teacher_level, e.understanding_level) IN ('ChuaHieu', 'ChuaChac')
            """
            oral_params: list[Any] = [clean_uid]
            if clean_subject:
                oral_sql += " AND e.subject = ?"
                oral_params.append(clean_subject)
            if clean_topic:
                oral_sql += " AND p.topic = ?"
                oral_params.append(clean_topic)

            for row in conn.execute(oral_sql, oral_params).fetchall():
                d = dict(row)
                if self._is_pure_parse_error_oral(conn, d):
                    continue
                effective_level = d.get("teacher_level") or d["understanding_level"]
                ratio = (
                    _clamp(float(d["teacher_score_10"]) / 10.0, 0.0, 1.0)
                    if d.get("teacher_score_10") is not None
                    else _clamp(float(d["final_score"]), 0.0, 1.0)
                )
                mistakes.append(
                    {
                        "mistake_id": f"oral_{d['session_id']}",
                        "user_id": clean_uid,
                        "source": "oral",
                        "source_label": "Vấn đáp 3 tầng",
                        "source_id": d["session_id"],
                        "question_id": d["problem_id"],
                        "subject": d["subject"],
                        "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
                        "topic": d["topic"],
                        "topic_label": TOPIC_LABELS.get(d["topic"], d["topic"]),
                        "item_type": "oral",
                        "prompt_latex": d["prompt_latex"],
                        "student_answer": d.get("submitted_answer_latex") or "",
                        "correct_answer": "",
                        "understanding_level": effective_level,
                        "score_ratio": round(ratio, 4),
                        "score_pct": round(ratio * 100.0, 1),
                        "feedback": d.get("summary_feedback") or "Cần củng cố lập luận và làm lại biến thể.",
                        "created_at": d.get("finished_at") or d["created_at"],
                    }
                )

            # 3. Completed comprehensive test wrong answers
            comp_sql = """
                SELECT test_id, subject, questions_json, answers_json, completed_at
                FROM comprehensive_tests
                WHERE user_id = ? AND status = 'completed'
            """
            comp_params: list[Any] = [clean_uid]
            if clean_subject:
                comp_sql += " AND subject = ?"
                comp_params.append(clean_subject)

            for row in conn.execute(comp_sql, comp_params).fetchall():
                try:
                    questions = json.loads(row["questions_json"] or "[]")
                    answers = json.loads(row["answers_json"] or "{}")
                except json.JSONDecodeError:
                    continue
                for q in questions:
                    q_topic = str(q.get("topic") or "").strip()
                    if clean_topic and q_topic != clean_topic:
                        continue
                    qid = str(q.get("question_id") or "")
                    student_ans = str(answers.get(qid) or "").strip()
                    correct_opt = str(q.get("correct_option") or "").strip()
                    if not student_ans:
                        continue  # skipped questions are not mistakes
                    if student_ans.lower() != correct_opt.lower():
                        mistakes.append(
                            {
                                "mistake_id": f"comp_{row['test_id']}_{qid}",
                                "user_id": clean_uid,
                                "source": "comprehensive",
                                "source_label": "Kiểm tra tổng",
                                "source_id": row["test_id"],
                                "question_id": qid,
                                "subject": row["subject"],
                                "subject_label": SUBJECT_LABELS.get(row["subject"], row["subject"]),
                                "topic": q_topic,
                                "topic_label": TOPIC_LABELS.get(q_topic, q_topic),
                                "item_type": q.get("question_type", "mcq"),
                                "prompt_latex": q.get("prompt_latex", ""),
                                "student_answer": student_ans,
                                "correct_answer": correct_opt,
                                "score_ratio": 0.0,
                                "score_pct": 0.0,
                                "feedback": q.get("explanation") or f"Đáp án đúng: {correct_opt}.",
                                "created_at": row["completed_at"] or "",
                            }
                        )

        mistakes.sort(key=lambda m: str(m.get("created_at") or ""), reverse=True)
        return mistakes

    def get_unified_history(
        self,
        user_id: str,
        subject: Optional[str] = None,
        actor: Optional[dict[str, Any]] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Merge oral sessions, hybrid exams, and comprehensive tests strictly for `user_id`."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=False)

        history: list[dict[str, Any]] = []

        with self.db.connect() as conn:
            # 1. Oral evaluations
            oral_sql = """
                SELECT
                    e.session_id, e.problem_id, e.subject, p.topic,
                    e.final_score, e.understanding_level,
                    e.teacher_level, e.teacher_score_10,
                    s.status AS session_status, s.started_at, s.finished_at, e.created_at
                FROM evaluations e
                JOIN sessions s ON s.session_id = e.session_id
                JOIN problems p ON p.problem_id = e.problem_id
                WHERE e.user_id = ?
            """
            oral_params: list[Any] = [clean_uid]
            if clean_subject:
                oral_sql += " AND e.subject = ?"
                oral_params.append(clean_subject)

            for row in conn.execute(oral_sql, oral_params).fetchall():
                d = dict(row)
                ratio = (
                    _clamp(float(d["teacher_score_10"]) / 10.0, 0.0, 1.0)
                    if d.get("teacher_score_10") is not None
                    else _clamp(float(d["final_score"]), 0.0, 1.0)
                )
                effective_level = d.get("teacher_level") or d["understanding_level"]
                history.append(
                    {
                        "entry_type": "oral",
                        "entry_type_label": "Vấn đáp 3 tầng",
                        "entry_id": d["session_id"],
                        "user_id": clean_uid,
                        "subject": d["subject"],
                        "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
                        "topic": d["topic"],
                        "topic_label": TOPIC_LABELS.get(d["topic"], d["topic"]),
                        "title": f"Vấn đáp {d['problem_id']}",
                        "status": d["session_status"],
                        "score_ratio": round(ratio, 4),
                        "score_pct": round(ratio * 100.0, 1),
                        "display_score": _format_pct_label(ratio * 100.0),
                        "understanding_level": effective_level,
                        "timestamp": d.get("finished_at") or d["created_at"] or d["started_at"],
                    }
                )

            # 2. Hybrid exam attempts
            exam_sql = """
                SELECT
                    a.attempt_id, a.exam_id, a.subject, a.status,
                    a.objective_score, a.objective_max, a.total_score,
                    a.started_at, a.submitted_at, a.completed_at,
                    ex.title AS exam_title
                FROM exam_attempts a
                LEFT JOIN exams ex ON ex.exam_id = a.exam_id
                WHERE a.user_id = ?
            """
            exam_params: list[Any] = [clean_uid]
            if clean_subject:
                exam_sql += " AND a.subject = ?"
                exam_params.append(clean_subject)

            for row in conn.execute(exam_sql, exam_params).fetchall():
                d = dict(row)
                ratio: Optional[float] = None
                if d.get("total_score") is not None:
                    ts = float(d["total_score"])
                    if 0.0 <= ts <= 1.0:
                        ratio = ts
                    elif d.get("objective_max") and float(d["objective_max"]) > 0 and ts <= float(d["objective_max"]):
                        ratio = _clamp(ts / float(d["objective_max"]), 0.0, 1.0)
                    else:
                        ratio = _clamp(ts / 10.0, 0.0, 1.0)
                elif d.get("objective_max") and float(d["objective_max"]) > 0 and d["status"] != "in_progress":
                    ratio = _clamp(float(d["objective_score"] or 0.0) / float(d["objective_max"]), 0.0, 1.0)

                history.append(
                    {
                        "entry_type": "exam",
                        "entry_type_label": "Bài kiểm tra hỗn hợp",
                        "entry_id": d["attempt_id"],
                        "user_id": clean_uid,
                        "subject": d["subject"],
                        "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
                        "topic": "",
                        "topic_label": "Tổng hợp",
                        "title": d.get("exam_title") or f"Bài thi {d['exam_id']}",
                        "status": d["status"],
                        "score_ratio": round(ratio, 4) if ratio is not None else None,
                        "score_pct": round(ratio * 100.0, 1) if ratio is not None else None,
                        "display_score": _format_pct_label(ratio * 100.0) if ratio is not None else INSUFFICIENT_DATA_LABEL,
                        "understanding_level": None,
                        "timestamp": d.get("completed_at") or d.get("submitted_at") or d["started_at"],
                    }
                )

            # 3. Comprehensive tests
            comp_sql = """
                SELECT test_id, subject, status, score_ratio, valid_count, total_count,
                       started_at, completed_at
                FROM comprehensive_tests
                WHERE user_id = ?
            """
            comp_params: list[Any] = [clean_uid]
            if clean_subject:
                comp_sql += " AND subject = ?"
                comp_params.append(clean_subject)

            for row in conn.execute(comp_sql, comp_params).fetchall():
                d = dict(row)
                sr = float(d["score_ratio"]) if d.get("score_ratio") is not None else None
                history.append(
                    {
                        "entry_type": "comprehensive",
                        "entry_type_label": "Kiểm tra tổng",
                        "entry_id": d["test_id"],
                        "user_id": clean_uid,
                        "subject": d["subject"],
                        "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
                        "topic": "",
                        "topic_label": "Đủ chuyên đề",
                        "title": f"Kiểm tra tổng {SUBJECT_LABELS.get(d['subject'], d['subject'])}",
                        "status": d["status"],
                        "score_ratio": round(sr, 4) if sr is not None else None,
                        "score_pct": round(sr * 100.0, 1) if sr is not None else None,
                        "display_score": (
                            _format_pct_label(sr * 100.0)
                            if sr is not None
                            else ("Đang làm" if d["status"] == "in_progress" else INSUFFICIENT_DATA_LABEL)
                        ),
                        "valid_count": int(d["valid_count"] or 0),
                        "total_count": int(d["total_count"] or 0),
                        "understanding_level": None,
                        "timestamp": d.get("completed_at") or d["started_at"],
                    }
                )

        history.sort(key=lambda h: str(h.get("timestamp") or ""), reverse=True)
        return history[: max(1, int(limit))]

    # ------------------------------------------------------------------
    # Feature 4: Server-Graded Comprehensive Tests & Before/After
    # ------------------------------------------------------------------

    def _load_candidate_questions(self, subject: str) -> list[dict[str, Any]]:
        """Load shared objective questions from SQLite, supplemented with fallback bank."""
        candidates: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT question_id, subject, topic, question_type,
                       prompt_latex, options_json, correct_option, explanation
                FROM objective_questions
                WHERE subject = ? AND scope = 'shared'
                ORDER BY topic ASC, question_id ASC
                """,
                (subject,),
            ).fetchall()

        for row in rows:
            qid = str(row["question_id"])
            if qid in seen_ids:
                continue
            seen_ids.add(qid)
            q_type = str(row["question_type"] or "mcq")
            correct_opt = str(row["correct_option"] or "").strip()
            options = _normalize_options(row["options_json"], q_type, correct_opt)
            candidates.append(
                {
                    "question_id": qid,
                    "subject": subject,
                    "topic": str(row["topic"] or "").strip(),
                    "question_type": q_type,
                    "prompt_latex": str(row["prompt_latex"] or ""),
                    "options": options,
                    "correct_option": correct_opt,
                    "explanation": str(row["explanation"] or ""),
                    "_source_priority": 0,
                }
            )

        # Supplement with fallback bank so all canonical topics are always covered
        for fq in FALLBACK_COMPREHENSIVE_BANK.get(subject, ()):
            if fq["question_id"] not in seen_ids:
                seen_ids.add(fq["question_id"])
                candidates.append(
                    {
                        "question_id": fq["question_id"],
                        "subject": subject,
                        "topic": fq["topic"],
                        "question_type": fq["question_type"],
                        "prompt_latex": fq["prompt_latex"],
                        "options": [dict(o) for o in fq["options"]],
                        "correct_option": fq["correct_option"],
                        "explanation": fq["explanation"],
                        "_source_priority": 1,
                    }
                )
        return candidates

    def _previously_seen_question_ids(self, user_id: str, subject: str) -> set[str]:
        seen: set[str] = set()
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT questions_json FROM comprehensive_tests WHERE user_id = ? AND subject = ?",
                (user_id, subject),
            ).fetchall()
        for row in rows:
            try:
                qs = json.loads(row["questions_json"] or "[]")
            except json.JSONDecodeError:
                continue
            for q in qs:
                if isinstance(q, dict) and q.get("question_id"):
                    seen.add(str(q["question_id"]))
        return seen

    @staticmethod
    def _strip_answer_key(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return student-safe question payloads without `correct_option` or `explanation`."""
        return [
            {
                "question_id": q["question_id"],
                "subject": q["subject"],
                "topic": q["topic"],
                "topic_label": TOPIC_LABELS.get(q["topic"], q["topic"]),
                "question_type": q["question_type"],
                "prompt_latex": q["prompt_latex"],
                "options": [dict(o) for o in q.get("options", [])],
            }
            for q in questions
        ]

    def start_comprehensive_test(
        self,
        user_id: str,
        subject: str,
        num_questions: int = 6,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Create a balanced subject-wide comprehensive test; hides answer keys from client."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=True)
        assert clean_subject is not None

        target_n = max(1, min(20, int(num_questions)))
        self._ensure_user_exists(clean_uid)

        candidates = self._load_candidate_questions(clean_subject)
        previously_seen = self._previously_seen_question_ids(clean_uid, clean_subject)

        # Group by topic and prioritize unseen questions first
        by_topic: dict[str, list[dict[str, Any]]] = {}
        canonical_topics = list(SUBJECT_TOPICS[clean_subject])
        for t in canonical_topics:
            by_topic[t] = []
        for q in candidates:
            by_topic.setdefault(q["topic"], []).append(q)

        for t, qlist in by_topic.items():
            qlist.sort(
                key=lambda q: (
                    1 if q["question_id"] in previously_seen else 0,
                    int(q.get("_source_priority", 1)),
                    q["question_id"],
                )
            )

        # Round-robin across topics so every topic is represented evenly
        selected: list[dict[str, Any]] = []
        selected_ids: set[str] = set()
        topic_order = canonical_topics + [t for t in sorted(by_topic) if t not in canonical_topics]

        round_idx = 0
        while len(selected) < target_n:
            added_this_round = False
            for t in topic_order:
                pool = by_topic.get(t, [])
                if round_idx < len(pool):
                    cand = pool[round_idx]
                    if cand["question_id"] not in selected_ids:
                        clean_cand = {k: v for k, v in cand.items() if not k.startswith("_")}
                        selected.append(clean_cand)
                        selected_ids.add(cand["question_id"])
                        added_this_round = True
                        if len(selected) >= target_n:
                            break
            if not added_this_round:
                break
            round_idx += 1

        test_id = f"comp_{uuid.uuid4().hex[:12]}"
        started_at = utc_now_iso()

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO comprehensive_tests (
                    test_id, user_id, subject, status,
                    questions_json, answers_json, score_ratio,
                    valid_count, total_count, topic_breakdown_json,
                    started_at, completed_at
                ) VALUES (?, ?, ?, 'in_progress', ?, '{}', NULL, 0, ?, '{}', ?, NULL)
                """,
                (
                    test_id,
                    clean_uid,
                    clean_subject,
                    json.dumps(selected, ensure_ascii=False),
                    len(selected),
                    started_at,
                ),
            )

        return {
            "test_id": test_id,
            "user_id": clean_uid,
            "subject": clean_subject,
            "subject_label": SUBJECT_LABELS.get(clean_subject, clean_subject),
            "status": "in_progress",
            "total_count": len(selected),
            "started_at": started_at,
            "questions": self._strip_answer_key(selected),
        }

    def get_comprehensive_test(
        self,
        test_id: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        """Fetch a comprehensive test; strips answer keys whenever `status == 'in_progress'`."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM comprehensive_tests WHERE test_id = ?", (test_id,)
            ).fetchone()
        if not row:
            return None

        d = dict(row)
        self._check_access(str(d["user_id"]), actor)
        questions = json.loads(d.get("questions_json") or "[]")
        answers = json.loads(d.get("answers_json") or "{}")
        breakdown = json.loads(d.get("topic_breakdown_json") or "{}")

        if d["status"] == "in_progress":
            return {
                "test_id": d["test_id"],
                "user_id": d["user_id"],
                "subject": d["subject"],
                "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
                "status": "in_progress",
                "total_count": int(d["total_count"] or len(questions)),
                "started_at": d["started_at"],
                "questions": self._strip_answer_key(questions),
            }

        sr = float(d["score_ratio"]) if d.get("score_ratio") is not None else None
        return {
            "test_id": d["test_id"],
            "user_id": d["user_id"],
            "subject": d["subject"],
            "subject_label": SUBJECT_LABELS.get(d["subject"], d["subject"]),
            "status": "completed",
            "score_ratio": round(sr, 4) if sr is not None else None,
            "score_pct": round(sr * 100.0, 1) if sr is not None else None,
            "display_label": INSUFFICIENT_DATA_LABEL if sr is None else _format_pct_label(sr * 100.0),
            "valid_count": int(d["valid_count"] or 0),
            "total_count": int(d["total_count"] or len(questions)),
            "topic_breakdown": breakdown,
            "answers": answers,
            "started_at": d["started_at"],
            "completed_at": d["completed_at"],
        }

    def submit_comprehensive_test(
        self,
        test_id: str,
        answers: dict[str, Any],
        actor: Optional[dict[str, Any]] = None,
        now: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Grade a comprehensive test strictly on the server and persist results."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM comprehensive_tests WHERE test_id = ?", (test_id,)
            ).fetchone()
        if not row:
            raise ValueError(f"Không tìm thấy bài kiểm tra tổng: {test_id!r}")

        record = dict(row)
        self._check_access(str(record["user_id"]), actor)
        if record["status"] == "completed":
            raise ValueError("Bài kiểm tra tổng này đã được nộp và chấm trước đó.")

        questions: list[dict[str, Any]] = json.loads(record.get("questions_json") or "[]")
        safe_answers: dict[str, str] = {}
        raw_answers = answers if isinstance(answers, dict) else {}

        total_count = len(questions)
        valid_count = 0
        correct_count = 0
        topic_stats: dict[str, dict[str, int]] = {}
        graded_items: list[dict[str, Any]] = []

        for q in questions:
            qid = str(q["question_id"])
            topic = str(q["topic"])
            correct_opt = str(q["correct_option"]).strip()
            ts = topic_stats.setdefault(topic, {"total": 0, "valid": 0, "correct": 0, "skipped": 0})
            ts["total"] += 1

            raw_val = raw_answers.get(qid)
            student_ans = str(raw_val).strip() if raw_val is not None else ""
            if student_ans:
                safe_answers[qid] = student_ans
                valid_count += 1
                ts["valid"] += 1
                is_correct = student_ans.lower() == correct_opt.lower()
                if is_correct:
                    correct_count += 1
                    ts["correct"] += 1
            else:
                ts["skipped"] += 1
                is_correct = None

            graded_items.append(
                {
                    "question_id": qid,
                    "topic": topic,
                    "topic_label": TOPIC_LABELS.get(topic, topic),
                    "prompt_latex": q["prompt_latex"],
                    "options": q.get("options", []),
                    "student_answer": student_ans,
                    "correct_option": correct_opt,
                    "is_correct": is_correct,
                    "is_valid": bool(student_ans),
                    "explanation": q.get("explanation", ""),
                }
            )

        topic_breakdown: dict[str, dict[str, Any]] = {}
        for topic, ts in topic_stats.items():
            if ts["valid"] > 0:
                ratio = round(ts["correct"] / ts["valid"], 4)
                pct = round(ratio * 100.0, 1)
                display = _format_pct_label(pct)
            else:
                ratio = None
                pct = None
                display = INSUFFICIENT_DATA_LABEL
            topic_breakdown[topic] = {
                "topic": topic,
                "topic_label": TOPIC_LABELS.get(topic, topic),
                "total_count": ts["total"],
                "valid_count": ts["valid"],
                "correct_count": ts["correct"],
                "skipped_count": ts["skipped"],
                "score_ratio": ratio,
                "score_pct": pct,
                "display_label": display,
            }

        if valid_count > 0:
            overall_ratio: Optional[float] = round(correct_count / valid_count, 4)
            overall_pct: Optional[float] = round(overall_ratio * 100.0, 1)
            overall_display = _format_pct_label(overall_pct)
        else:
            overall_ratio = None
            overall_pct = None
            overall_display = INSUFFICIENT_DATA_LABEL

        completed_dt = now or datetime.now(timezone.utc)
        completed_at = completed_dt.isoformat()

        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE comprehensive_tests
                SET status = 'completed',
                    answers_json = ?,
                    score_ratio = ?,
                    valid_count = ?,
                    total_count = ?,
                    topic_breakdown_json = ?,
                    completed_at = ?
                WHERE test_id = ?
                """,
                (
                    json.dumps(safe_answers, ensure_ascii=False),
                    overall_ratio,
                    valid_count,
                    total_count,
                    json.dumps(topic_breakdown, ensure_ascii=False),
                    completed_at,
                    test_id,
                ),
            )

        # Immediately sync FSRS cards for topics that just gained valid evidence
        self.sync_fsrs_cards(
            user_id=str(record["user_id"]),
            subject=str(record["subject"]),
            actor=actor,
            now=completed_dt,
        )

        return {
            "test_id": test_id,
            "user_id": record["user_id"],
            "subject": record["subject"],
            "subject_label": SUBJECT_LABELS.get(record["subject"], record["subject"]),
            "status": "completed",
            "score_ratio": overall_ratio,
            "score_pct": overall_pct,
            "display_label": overall_display,
            "correct_count": correct_count,
            "valid_count": valid_count,
            "skipped_count": total_count - valid_count,
            "total_count": total_count,
            "topic_breakdown": topic_breakdown,
            "items": graded_items,
            "completed_at": completed_at,
        }

    def get_before_after_comparison(
        self,
        user_id: str,
        subject: str,
        actor: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Compare first vs latest valid completed comprehensive tests (requires >= 2)."""
        self._check_access(user_id, actor)
        clean_uid = user_id.strip()
        clean_subject = self._validate_subject(subject, required=True)
        assert clean_subject is not None

        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT test_id, score_ratio, valid_count, total_count,
                       topic_breakdown_json, started_at, completed_at
                FROM comprehensive_tests
                WHERE user_id = ?
                  AND subject = ?
                  AND status = 'completed'
                  AND valid_count >= 1
                  AND score_ratio IS NOT NULL
                ORDER BY COALESCE(completed_at, started_at) ASC, rowid ASC
                """,
                (clean_uid, clean_subject),
            ).fetchall()

        valid_tests = [dict(r) for r in rows]
        timeline = [
            {
                "attempt_no": idx + 1,
                "test_id": t["test_id"],
                "completed_at": t["completed_at"] or t["started_at"],
                "score_ratio": round(float(t["score_ratio"]), 4),
                "score_pct": round(float(t["score_ratio"]) * 100.0, 1),
                "display_label": _format_pct_label(float(t["score_ratio"]) * 100.0),
                "valid_count": int(t["valid_count"]),
                "total_count": int(t["total_count"]),
            }
            for idx, t in enumerate(valid_tests)
        ]

        if len(valid_tests) < 2:
            return {
                "user_id": clean_uid,
                "subject": clean_subject,
                "subject_label": SUBJECT_LABELS.get(clean_subject, clean_subject),
                "available": False,
                "valid_test_count": len(valid_tests),
                "reason": "Cần hoàn thành ít nhất 2 bài kiểm tra tổng hợp lệ để đối chiếu tiến bộ Trước/Sau.",
                "before": None,
                "after": None,
                "delta_pct": None,
                "topic_comparisons": [],
                "timeline": timeline,
            }

        first = valid_tests[0]
        latest = valid_tests[-1]
        before_pct = round(float(first["score_ratio"]) * 100.0, 1)
        after_pct = round(float(latest["score_ratio"]) * 100.0, 1)
        delta_pct = round(after_pct - before_pct, 1)

        first_bd = json.loads(first.get("topic_breakdown_json") or "{}")
        latest_bd = json.loads(latest.get("topic_breakdown_json") or "{}")

        ordered_topics = list(SUBJECT_TOPICS[clean_subject])
        for extra in sorted(set(first_bd.keys()) | set(latest_bd.keys())):
            if extra not in ordered_topics:
                ordered_topics.append(extra)

        topic_comparisons: list[dict[str, Any]] = []
        for topic in ordered_topics:
            b_info = first_bd.get(topic) if isinstance(first_bd, dict) else None
            a_info = latest_bd.get(topic) if isinstance(latest_bd, dict) else None

            b_pct = (
                round(float(b_info["score_ratio"]) * 100.0, 1)
                if isinstance(b_info, dict) and int(b_info.get("valid_count") or 0) > 0 and b_info.get("score_ratio") is not None
                else None
            )
            a_pct = (
                round(float(a_info["score_ratio"]) * 100.0, 1)
                if isinstance(a_info, dict) and int(a_info.get("valid_count") or 0) > 0 and a_info.get("score_ratio") is not None
                else None
            )
            t_delta = round(a_pct - b_pct, 1) if (b_pct is not None and a_pct is not None) else None
            topic_comparisons.append(
                {
                    "topic": topic,
                    "topic_label": TOPIC_LABELS.get(topic, topic),
                    "before_pct": b_pct,
                    "after_pct": a_pct,
                    "before_display": INSUFFICIENT_DATA_LABEL if b_pct is None else _format_pct_label(b_pct),
                    "after_display": INSUFFICIENT_DATA_LABEL if a_pct is None else _format_pct_label(a_pct),
                    "delta_pct": t_delta,
                }
            )

        return {
            "user_id": clean_uid,
            "subject": clean_subject,
            "subject_label": SUBJECT_LABELS.get(clean_subject, clean_subject),
            "available": True,
            "valid_test_count": len(valid_tests),
            "reason": "",
            "before": {
                "test_id": first["test_id"],
                "completed_at": first["completed_at"] or first["started_at"],
                "score_ratio": round(float(first["score_ratio"]), 4),
                "score_pct": before_pct,
                "display_label": _format_pct_label(before_pct),
                "valid_count": int(first["valid_count"]),
                "total_count": int(first["total_count"]),
            },
            "after": {
                "test_id": latest["test_id"],
                "completed_at": latest["completed_at"] or latest["started_at"],
                "score_ratio": round(float(latest["score_ratio"]), 4),
                "score_pct": after_pct,
                "display_label": _format_pct_label(after_pct),
                "valid_count": int(latest["valid_count"]),
                "total_count": int(latest["total_count"]),
            },
            "delta_pct": delta_pct,
            "topic_comparisons": topic_comparisons,
            "timeline": timeline,
        }
