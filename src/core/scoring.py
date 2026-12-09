"""Weighted 3-tier scoring and understanding-level classification for Socra (Goi 4).

Produces the 3 locked understanding levels:
- ``Hieu``     (Understands deeply)
- ``ChuaChac`` (Uncertain / partially understands / needs clarification)
- ``ChuaHieu`` (Does not understand / memorized / fundamental misconception)

Also encapsulates the Tier 3 activation policy (contradictions, ``ChuaChac``
zone, and ``EDGE_28`` right-answer-wrong-reasoning detection).
"""

from __future__ import annotations

from typing import Optional

from src.schemas import ScoreBreakdown, SympyVerdictStatus, UnderstandingLevel

# Initial weight configurations (tunable in Goi 6 via ML calibration)
WEIGHTS_TWO_TIER: dict[str, float] = {
    "tier1": 0.40,
    "tier2": 0.60,
}

WEIGHTS_THREE_TIER: dict[str, float] = {
    "tier1": 0.25,
    "tier2": 0.35,
    "tier3": 0.40,
}

# Thresholds for 3-level classification
THRESHOLD_HIEU: float = 0.75
THRESHOLD_CHUA_CHAC: float = 0.45

# Reasoning fallacy penalty when SymPy says "correct" but reasoning is invalid (EDGE_28)
WRONG_REASONING_CAP: float = 0.40


def normalize_tier1_score(rubric_score: int, max_score: int = 2) -> float:
    """Normalize Tier 1 rubric score (0..2) into [0.0, 1.0]."""
    if max_score <= 0:
        return 0.0
    clamped = max(0, min(rubric_score, max_score))
    return round(clamped / float(max_score), 4)


def compute_variant_tier_score(
    sympy_status: SympyVerdictStatus,
    reasoning_valid: Optional[bool] = True,
    rubric_score: Optional[int] = None,
) -> float:
    """Compute normalized score in [0.0, 1.0] for Tier 2 or Tier 3 variant turn.

    Rules:
    - SymPy ``correct`` + valid reasoning -> 1.0
    - SymPy ``correct`` + INVALID reasoning (EDGE_28) -> capped at ``WRONG_REASONING_CAP`` (0.40)
    - SymPy ``wrong`` -> 0.0 (or 0.20 if rubric shows partial valid setup)
    - SymPy ``parse_error`` / ``skipped`` -> fallback to rubric score (max 0.75) so
      unparseable formatting does not falsely grant a full 1.0 without SymPy proof.
    """
    if sympy_status == "correct":
        if reasoning_valid is False:
            return WRONG_REASONING_CAP
        return 1.0

    if sympy_status == "wrong":
        if rubric_score is not None and rubric_score >= 1 and reasoning_valid is not False:
            return 0.20
        return 0.0

    # Fallback when SymPy cannot parse or was skipped
    if rubric_score is not None:
        return round(min(normalize_tier1_score(rubric_score), 0.75), 4)
    return 0.0


def classify_level(final_score: float) -> UnderstandingLevel:
    """Map normalized final score in [0.0, 1.0] to 3 understanding levels."""
    if final_score >= THRESHOLD_HIEU:
        return "Hieu"
    if final_score >= THRESHOLD_CHUA_CHAC:
        return "ChuaChac"
    return "ChuaHieu"


def should_trigger_tier3(
    tier1_rubric_score: int,
    tier2_sympy_status: SympyVerdictStatus,
    tier2_reasoning_valid: Optional[bool] = True,
    tier2_contradiction_detected: bool = False,
    tier2_rubric_score: Optional[int] = None,
    injection_flagged: bool = False,
) -> tuple[bool, list[str]]:
    """Decide whether Tier 3 probing must be activated after Tier 2.

    Tier 3 is activated ONLY when there is a contradiction, suspected
    memorization/flawed reasoning (e.g., EDGE_28), ambiguous parse error,
    or preliminary classification in the ``ChuaChac`` band.

    Returns:
        (trigger_tier3: bool, reasons: list[str])
    """
    reasons: list[str] = []

    # 1. EDGE_28: Right final answer via SymPy, but invalid reasoning/fallacy
    if tier2_sympy_status == "correct" and tier2_reasoning_valid is False:
        reasons.append("RIGHT_ANSWER_WRONG_REASONING")

    # 2. Explicit contradiction flagged by LLM rubric grader
    if tier2_contradiction_detected:
        reasons.append("RUBRIC_CONTRADICTION")

    # 3. Cross-tier contradiction: strong Tier 1 explanation but wrong Tier 2 variant
    if tier1_rubric_score >= 2 and tier2_sympy_status == "wrong":
        reasons.append("HIGH_TIER1_WRONG_TIER2")

    # 4. Cross-tier contradiction: weak Tier 1 explanation (0) but correct Tier 2 answer
    if tier1_rubric_score == 0 and tier2_sympy_status == "correct":
        reasons.append("LOW_TIER1_CORRECT_TIER2")

    # 5. SymPy parse_error on Tier 2 -> needs verification via Tier 3
    if tier2_sympy_status == "parse_error":
        reasons.append("TIER2_SYMPY_PARSE_ERROR")

    # 6. Prompt injection attempt during Tier 2
    if injection_flagged:
        reasons.append("TIER2_PROMPT_INJECTION")

    # 7. Preliminary 2-tier score lands in the ChuaChac zone
    t1_norm = normalize_tier1_score(tier1_rubric_score)
    t2_norm = compute_variant_tier_score(
        sympy_status=tier2_sympy_status,
        reasoning_valid=tier2_reasoning_valid,
        rubric_score=tier2_rubric_score,
    )
    prelim_score = (
        WEIGHTS_TWO_TIER["tier1"] * t1_norm + WEIGHTS_TWO_TIER["tier2"] * t2_norm
    )
    if classify_level(prelim_score) == "ChuaChac":
        reasons.append("PRELIMINARY_CHUA_CHAC")

    # Deduplicate preserving order
    unique_reasons = list(dict.fromkeys(reasons))
    return bool(unique_reasons), unique_reasons


def compute_final_score(
    tier1_rubric_score: int,
    tier2_sympy_status: SympyVerdictStatus,
    tier2_reasoning_valid: Optional[bool] = True,
    tier2_rubric_score: Optional[int] = None,
    tier3_sympy_status: Optional[SympyVerdictStatus] = None,
    tier3_reasoning_valid: Optional[bool] = None,
    tier3_rubric_score: Optional[int] = None,
    contradiction_flags: Optional[list[str]] = None,
) -> ScoreBreakdown:
    """Compute final weighted score and 3-level understanding label."""
    t1_norm = normalize_tier1_score(tier1_rubric_score)
    t2_norm = compute_variant_tier_score(
        sympy_status=tier2_sympy_status,
        reasoning_valid=tier2_reasoning_valid,
        rubric_score=tier2_rubric_score,
    )
    flags = list(contradiction_flags or [])
    if tier2_sympy_status == "correct" and tier2_reasoning_valid is False:
        if "RIGHT_ANSWER_WRONG_REASONING" not in flags:
            flags.append("RIGHT_ANSWER_WRONG_REASONING")

    if tier3_sympy_status is not None:
        t3_norm = compute_variant_tier_score(
            sympy_status=tier3_sympy_status,
            reasoning_valid=tier3_reasoning_valid,
            rubric_score=tier3_rubric_score,
        )
        weights = dict(WEIGHTS_THREE_TIER)
        raw_final = (
            weights["tier1"] * t1_norm
            + weights["tier2"] * t2_norm
            + weights["tier3"] * t3_norm
        )
        tier3_triggered = True
    else:
        t3_norm = None
        weights = dict(WEIGHTS_TWO_TIER)
        raw_final = weights["tier1"] * t1_norm + weights["tier2"] * t2_norm
        tier3_triggered = False

    final_score = round(max(0.0, min(1.0, raw_final)), 4)
    level = classify_level(final_score)

    # Guardrail: if Tier 2 had a fatal reasoning fallacy (EDGE_28) and Tier 3 did NOT pass cleanly,
    # never award "Hieu".
    if "RIGHT_ANSWER_WRONG_REASONING" in flags:
        if t3_norm is None or t3_norm < 1.0:
            if level == "Hieu":
                level = "ChuaChac"

    if tier3_triggered:
        explanation = (
            f"3-tier weighted score = {weights['tier1']}*{t1_norm:.2f} + "
            f"{weights['tier2']}*{t2_norm:.2f} + {weights['tier3']}*{t3_norm:.2f} "
            f"= {final_score:.2f} -> {level}"
        )
    else:
        explanation = (
            f"2-tier weighted score = {weights['tier1']}*{t1_norm:.2f} + "
            f"{weights['tier2']}*{t2_norm:.2f} = {final_score:.2f} -> {level}"
        )

    return ScoreBreakdown(
        tier1_score=t1_norm,
        tier2_score=t2_norm,
        tier3_score=t3_norm,
        weights=weights,
        final_score=final_score,
        level=level,
        tier3_triggered=tier3_triggered,
        contradiction_flags=flags,
        explanation=explanation,
    )
