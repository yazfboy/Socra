"""Socra Goi 6 — Logistic Regression calibration, Group CV, and evaluation pipeline.

Accepts any labeled session CSV following the 31-column schema of
`scripts/export_ml_csv.py` plus a `scenario_label` column.

Usage:
    python -m src.ml.train_eval --csv <path_to_labeled_csv> --out <output_dir>
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.core.scoring import THRESHOLD_CHUA_CHAC as BASELINE_T_LOW
from src.core.scoring import THRESHOLD_HIEU as BASELINE_T_HIGH
from src.core.scoring import WEIGHTS_THREE_TIER as BASELINE_WEIGHTS_3T
from src.core.scoring import WEIGHTS_TWO_TIER as BASELINE_WEIGHTS_2T

# ---------------------------------------------------------------------------
# Constants & Schema
# ---------------------------------------------------------------------------

POSITIVE_SCENARIOS: frozenset[str] = frozenset({"A_TuLam", "C_DungAICoHieu"})
NEGATIVE_SCENARIOS: frozenset[str] = frozenset({"B_ChepAI", "D_HocThuoc"})
ALL_SCENARIOS: tuple[str, ...] = (
    "A_TuLam",
    "C_DungAICoHieu",
    "D_HocThuoc",
    "B_ChepAI",
)

SUBJECT_LABELS: dict[str, str] = {
    "calculus": "Giải tích 1",
    "algebra": "Đại số tuyến tính",
}

LEVEL_ORDER: tuple[str, ...] = ("ChuaHieu", "ChuaChac", "Hieu")

REQUIRED_COLUMNS: tuple[str, ...] = (
    "session_id",
    "student_code_hash",
    "problem_id",
    "subject",
    "tier1_score",
    "tier2_score",
    "tier3_score",
    "final_score",
    "understanding_level",
    "tier3_triggered",
    "tier2_sympy_status",
    "tier2_reasoning_valid",
    "contradiction_count",
    "contradiction_flags",
    "injection_count",
    "sympy_parse_error_count",
    "total_duration_ms",
    "within_10min_sla",
)

FEATURE_SPEC: list[tuple[str, str]] = [
    ("tier1_score", "Điểm giải thích Tầng 1 (0–1)"),
    ("tier2_score", "Điểm biến thể Tầng 2 (0–1)"),
    ("tier3_pass", "Điểm vượt Tầng 3 khi Tầng 3 bật"),
    ("tier3_fail", "Mức trượt Tầng 3 khi Tầng 3 bật"),
    ("tier2_reasoning_valid", "Lập luận Tầng 2 hợp lệ (0/1)"),
    ("has_edge28_fallacy", "Cờ đúng đáp số sai lập luận (EDGE_28)"),
    ("contradiction_count", "Số cờ mâu thuẫn"),
    ("injection_count", "Số lần phát hiện Prompt Injection"),
    ("sympy_parse_error_count", "Số lỗi cú pháp LaTeX/SymPy"),
]

FEATURE_NAMES: list[str] = [name for name, _ in FEATURE_SPEC]
FEATURE_LABELS_VI: dict[str, str] = dict(FEATURE_SPEC)


# ---------------------------------------------------------------------------
# Parsing & Feature Extraction
# ---------------------------------------------------------------------------

def _parse_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    s = str(val).strip()
    if s == "":
        return default
    return float(s)


def _parse_optional_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if s == "":
        return None
    return float(s)


def _parse_int(val: Any, default: int = 0) -> int:
    if val is None:
        return default
    s = str(val).strip()
    if s == "":
        return default
    return int(float(s))


def resolve_source_label(csv_path: Path, source_label: Optional[str] = None) -> str:
    """Return a clean human-readable dataset source label for reports and charts."""
    if source_label and source_label.strip():
        return source_label.strip()
    return f"Dữ liệu có gán nhãn ({csv_path.name})"


def load_dataset(
    csv_path: str | Path,
    label_col: str = "scenario_label",
) -> list[dict[str, Any]]:
    """Load and validate a labeled Socra ML CSV file."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [c for c in (*REQUIRED_COLUMNS, label_col) if c not in fieldnames]
        if missing:
            raise ValueError(f"CSV {path} missing required column(s): {missing}")
        raw_rows = list(reader)

    if not raw_rows:
        raise ValueError(f"CSV {path} contains 0 rows")

    records: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows, start=1):
        scenario = str(row.get(label_col, "")).strip()
        if scenario in POSITIVE_SCENARIOS:
            y_bin = 1
        elif scenario in NEGATIVE_SCENARIOS:
            y_bin = 0
        else:
            raise ValueError(
                f"Row {idx} ({row.get('session_id')}) has unknown {label_col!r}: {scenario!r}. "
                f"Expected one of {sorted(POSITIVE_SCENARIOS | NEGATIVE_SCENARIOS)}."
            )

        t3_triggered = 1 if _parse_int(row.get("tier3_triggered"), 0) else 0
        t3_score = _parse_optional_float(row.get("tier3_score"))
        t2_valid_raw = str(row.get("tier2_reasoning_valid", "")).strip()
        t2_valid = 1.0 if t2_valid_raw in ("1", "True", "true") else 0.0
        flags_str = str(row.get("contradiction_flags", "") or "")
        flags_list = [fl.strip() for fl in flags_str.split("|") if fl.strip()]

        records.append(
            {
                "session_id": str(row["session_id"]).strip(),
                "student_code_hash": str(row["student_code_hash"]).strip(),
                "problem_id": str(row["problem_id"]).strip(),
                "subject": str(row["subject"]).strip().lower(),
                "topic": str(row.get("topic", "")).strip(),
                "difficulty": str(row.get("difficulty", "")).strip(),
                "scenario_label": scenario,
                "y_true": y_bin,
                "tier1_score": _parse_float(row.get("tier1_score"), 0.0),
                "tier2_score": _parse_float(row.get("tier2_score"), 0.0),
                "tier3_score": t3_score,
                "final_score": _parse_float(row.get("final_score"), 0.0),
                "baseline_level": str(row.get("understanding_level", "ChuaHieu")).strip(),
                "tier3_triggered": t3_triggered,
                "tier2_sympy_status": str(row.get("tier2_sympy_status", "")).strip(),
                "tier2_reasoning_valid": t2_valid,
                "tier3_sympy_status": str(row.get("tier3_sympy_status", "")).strip(),
                "contradiction_count": _parse_int(row.get("contradiction_count"), len(flags_list)),
                "contradiction_flags": flags_str,
                "has_edge28_fallacy": 1.0 if "RIGHT_ANSWER_WRONG_REASONING" in flags_list else 0.0,
                "injection_count": _parse_int(row.get("injection_count"), 0),
                "sympy_parse_error_count": _parse_int(row.get("sympy_parse_error_count"), 0),
                "total_duration_ms": _parse_float(row.get("total_duration_ms"), 0.0),
                "within_10min_sla": 1 if _parse_int(row.get("within_10min_sla"), 1) else 0,
            }
        )

    return records


def build_feature_matrix(records: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build (X, y, groups) strictly excluding Baseline outputs and identifiers."""
    rows_x: list[list[float]] = []
    y_list: list[int] = []
    groups_list: list[str] = []

    for r in records:
        if r["tier3_triggered"] == 1 and r["tier3_score"] is not None:
            t3_pass = float(r["tier3_score"])
            t3_fail = float(1.0 - r["tier3_score"])
        else:
            t3_pass = 0.0
            t3_fail = 0.0

        rows_x.append(
            [
                float(r["tier1_score"]),
                float(r["tier2_score"]),
                t3_pass,
                t3_fail,
                float(r["tier2_reasoning_valid"]),
                float(r["has_edge28_fallacy"]),
                float(r["contradiction_count"]),
                float(r["injection_count"]),
                float(r["sympy_parse_error_count"]),
            ]
        )
        y_list.append(int(r["y_true"]))
        groups_list.append(str(r["student_code_hash"]))

    return (
        np.asarray(rows_x, dtype=np.float64),
        np.asarray(y_list, dtype=np.int64),
        np.asarray(groups_list, dtype=object),
    )


# ---------------------------------------------------------------------------
# Strict Group Cross-Validation & Threshold Calibration
# ---------------------------------------------------------------------------

def _make_group_splits(
    X: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    requested_splits: int = 5,
    seed: int = 42,
) -> tuple[str, list[tuple[np.ndarray, np.ndarray]]]:
    """Generate leak-free Group CV splits grouped strictly by `student_code_hash`."""
    unique_groups = sorted(set(groups.tolist()))
    n_groups = len(unique_groups)
    if n_groups < 2:
        raise ValueError(
            f"Need at least 2 distinct student_code_hash groups for Group CV, got {n_groups}."
        )
    if len(set(y.tolist())) < 2:
        raise ValueError("Dataset must contain both binary classes (Hiểu and Chưa hiểu).")

    max_k = min(max(2, requested_splits), n_groups)

    # Prefer StratifiedGroupKFold (balances classes across user-grouped folds)
    for k in range(max_k, 1, -1):
        sgkf = StratifiedGroupKFold(n_splits=k, shuffle=True, random_state=seed)
        splits = list(sgkf.split(X, y, groups))
        if all(
            len(np.unique(y[tr])) == 2 and len(te) > 0
            for tr, te in splits
        ):
            return f"StratifiedGroupKFold(n_splits={k})", splits

    # Fallback to GroupKFold if stratification cannot guarantee 2 classes per train fold
    for k in range(max_k, 1, -1):
        gkf = GroupKFold(n_splits=k)
        splits = list(gkf.split(X, y, groups))
        if all(
            len(np.unique(y[tr])) == 2 and len(te) > 0
            for tr, te in splits
        ):
            return f"GroupKFold(n_splits={k})", splits

    raise ValueError(
        "Unable to construct valid Group CV folds with both classes present in every train split."
    )


def map_prob_to_level(prob: float, threshold_chua_chac: float, threshold_hieu: float) -> str:
    """Map predicted probability P(Hiểu) into Socra's 3 locked understanding levels."""
    if prob >= threshold_hieu:
        return "Hieu"
    if prob >= threshold_chua_chac:
        return "ChuaChac"
    return "ChuaHieu"


def select_three_level_thresholds(
    probs: np.ndarray,
    y_true: np.ndarray,
    scenarios: Optional[list[str]] = None,
) -> tuple[float, float, dict[str, Any]]:
    """Select 2 thresholds (threshold_chua_chac, threshold_hieu) for 3-level output.

    Domain-aligned cost objective:
    - Heavy penalty (5.0) on severe false accusation: predicting `ChuaHieu` when `y == 1`.
    - High penalty (3.5; 4.0 for `D_HocThuoc`) on passing non-understanding as `Hieu` when `y == 0`.
    - Moderate penalty (0.65) for placing a case into the `ChuaChac` review zone
      (encourages decisive classification when confident while keeping uncertain cases
      safely in `ChuaChac`).
    - Enforce `t_high - t_low >= 0.15` so the 3-level band stays well-separated.
    """
    low_grid = [round(x, 2) for x in np.arange(0.25, 0.51, 0.05)]
    high_grid = [round(x, 2) for x in np.arange(0.55, 0.86, 0.05)]

    best_cost = float("inf")
    best_pair = (0.40, 0.70)
    best_tie_dist = float("inf")

    n = len(y_true)
    for t_low in low_grid:
        for t_high in high_grid:
            if t_high - t_low < 0.15 - 1e-9:
                continue
            cost = 0.0
            for i in range(n):
                p = float(probs[i])
                y = int(y_true[i])
                lvl = map_prob_to_level(p, t_low, t_high)
                if y == 1:
                    if lvl == "ChuaHieu":
                        cost += 5.0
                    elif lvl == "ChuaChac":
                        cost += 0.65
                else:
                    if lvl == "Hieu":
                        is_d = scenarios is not None and scenarios[i] == "D_HocThuoc"
                        cost += 4.0 if is_d else 3.5
                    elif lvl == "ChuaChac":
                        cost += 0.65

            # Tie-break toward balanced, interpretable thresholds near (0.40, 0.70)
            tie_dist = abs(t_low - 0.40) + abs(t_high - 0.70)
            if (cost < best_cost - 1e-9) or (
                abs(cost - best_cost) <= 1e-9 and tie_dist < best_tie_dist
            ):
                best_cost = cost
                best_pair = (t_low, t_high)
                best_tie_dist = tie_dist

    t_low_opt, t_high_opt = best_pair
    meta = {
        "objective": "min(5.0*FN_severe_ChuaHieu + 3.5*FP_Hieu + 0.5*FP_D_HocThuoc_bonus + 0.65*ChuaChac_band)",
        "min_band_width": 0.15,
        "selected_cost": round(best_cost, 4),
    }
    return t_low_opt, t_high_opt, meta


def _build_logreg_pipeline(seed: int = 42) -> Pipeline:
    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(
                    max_iter=1000,
                    class_weight="balanced",
                    solver="lbfgs",
                    random_state=seed,
                ),
            ),
        ]
    )


def run_group_cv_logreg(
    X: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    scenarios: list[str],
    requested_splits: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """Run strict Group CV Logistic Regression and fit final export model."""
    cv_name, splits = _make_group_splits(
        X, y, groups, requested_splits=requested_splits, seed=seed
    )

    oof_probs = np.zeros(len(y), dtype=np.float64)
    fold_summaries: list[dict[str, Any]] = []
    fold_thresholds: list[tuple[float, float]] = []

    for fold_idx, (train_idx, test_idx) in enumerate(splits, start=1):
        train_users = set(groups[train_idx].tolist())
        test_users = set(groups[test_idx].tolist())
        if not train_users.isdisjoint(test_users):
            raise AssertionError(
                f"User leakage detected in fold {fold_idx}: {train_users & test_users}"
            )

        pipe = _build_logreg_pipeline(seed=seed)
        pipe.fit(X[train_idx], y[train_idx])
        probs_test = pipe.predict_proba(X[test_idx])[:, 1]
        oof_probs[test_idx] = probs_test

        # Also check threshold stability strictly on train fold
        probs_train = pipe.predict_proba(X[train_idx])[:, 1]
        tr_scen = [scenarios[i] for i in train_idx]
        t_l_f, t_h_f, _ = select_three_level_thresholds(probs_train, y[train_idx], tr_scen)
        fold_thresholds.append((t_l_f, t_h_f))

        fold_auc = None
        if len(np.unique(y[test_idx])) == 2:
            fold_auc = round(float(roc_auc_score(y[test_idx], probs_test)), 4)

        fold_summaries.append(
            {
                "fold": fold_idx,
                "n_train": int(len(train_idx)),
                "n_test": int(len(test_idx)),
                "n_train_users": int(len(train_users)),
                "n_test_users": int(len(test_users)),
                "user_overlap": 0,
                "test_pos": int(np.sum(y[test_idx] == 1)),
                "test_neg": int(np.sum(y[test_idx] == 0)),
                "fold_roc_auc": fold_auc,
                "train_fold_thresholds": [t_l_f, t_h_f],
            }
        )

    # Calibrate single consistent 3-level threshold pair on strictly out-of-fold probabilities
    t_low, t_high, thresh_meta = select_three_level_thresholds(oof_probs, y, scenarios)
    oof_levels = [map_prob_to_level(float(p), t_low, t_high) for p in oof_probs]

    # Fit final model on full dataset solely to export weights & scaler parameters
    final_pipe = _build_logreg_pipeline(seed=seed)
    final_pipe.fit(X, y)
    scaler: StandardScaler = final_pipe.named_steps["scaler"]
    clf: LogisticRegression = final_pipe.named_steps["clf"]

    std_weights = clf.coef_[0].astype(float)
    std_intercept = float(clf.intercept_[0])
    means = scaler.mean_.astype(float)
    scales = scaler.scale_.astype(float)
    safe_scales = np.where(scales == 0.0, 1.0, scales)

    # Equivalent linear weights in raw (unstandardized) feature space:
    # z = sum(w_std_i * (x_i - mean_i) / scale_i) + b_std
    #   = sum((w_std_i / scale_i) * x_i) + (b_std - sum(w_std_i * mean_i / scale_i))
    raw_weights = std_weights / safe_scales
    raw_intercept = float(std_intercept - np.sum(std_weights * means / safe_scales))

    return {
        "cv_strategy": cv_name,
        "n_splits": len(splits),
        "user_leakage_detected": False,
        "oof_probs": oof_probs,
        "oof_levels": oof_levels,
        "threshold_chua_chac": t_low,
        "threshold_hieu": t_high,
        "threshold_selection_meta": thresh_meta,
        "fold_summaries": fold_summaries,
        "fold_thresholds": fold_thresholds,
        "scaler_mean": {name: round(float(v), 6) for name, v in zip(FEATURE_NAMES, means)},
        "scaler_scale": {name: round(float(v), 6) for name, v in zip(FEATURE_NAMES, scales)},
        "standardized_weights": {
            name: round(float(v), 6) for name, v in zip(FEATURE_NAMES, std_weights)
        },
        "standardized_intercept": round(std_intercept, 6),
        "raw_weights": {
            name: round(float(v), 6) for name, v in zip(FEATURE_NAMES, raw_weights)
        },
        "raw_intercept": round(raw_intercept, 6),
    }


# ---------------------------------------------------------------------------
# Comprehensive Evaluation Metrics (Baseline vs ML, Overall & Per-Subject)
# ---------------------------------------------------------------------------

def _safe_rate(num: int, den: int) -> Optional[float]:
    if den <= 0:
        return None
    return round(num / float(den), 4)


def compute_method_metrics(
    records: list[dict[str, Any]],
    pred_levels: list[str],
    pred_scores: list[float],
    score_cutoff_binary: float = 0.5,
) -> dict[str, Any]:
    """Compute Socra domain KPIs + binary classification metrics for a slice of records."""
    n = len(records)
    y_true = [int(r["y_true"]) for r in records]
    pos_indices = [i for i, y in enumerate(y_true) if y == 1]
    neg_indices = [i for i, y in enumerate(y_true) if y == 0]
    d_indices = [i for i, r in enumerate(records) if r["scenario_label"] == "D_HocThuoc"]
    b_indices = [i for i, r in enumerate(records) if r["scenario_label"] == "B_ChepAI"]

    # 3-level confusion counts vs binary ground truth
    # Rows: true=1 (Hieu), true=0 (ChuaHieu)
    # Cols: pred in (ChuaHieu, ChuaChac, Hieu)
    cm_3level = {
        "true_hieu": {lvl: 0 for lvl in LEVEL_ORDER},
        "true_chua_hieu": {lvl: 0 for lvl in LEVEL_ORDER},
    }
    for y, lvl in zip(y_true, pred_levels):
        key = "true_hieu" if y == 1 else "true_chua_hieu"
        if lvl in cm_3level[key]:
            cm_3level[key][lvl] += 1

    # Severe false accusation ("nghi oan nặng"): truly understands (A/C) -> predicted ChuaHieu
    false_accuse_severe = sum(1 for i in pos_indices if pred_levels[i] == "ChuaHieu")
    # Any non-Hieu on truly understands (includes ChuaChac review zone)
    false_accuse_any_non_hieu = sum(1 for i in pos_indices if pred_levels[i] != "Hieu")
    pos_in_chua_chac = sum(1 for i in pos_indices if pred_levels[i] == "ChuaChac")
    pos_pred_hieu = sum(1 for i in pos_indices if pred_levels[i] == "Hieu")

    # Detection of non-understanding (B/D):
    # Caught = NOT falsely passed as Hieu (predicted ChuaHieu or ChuaChac)
    neg_caught_non_hieu = sum(1 for i in neg_indices if pred_levels[i] != "Hieu")
    neg_flagged_chua_hieu = sum(1 for i in neg_indices if pred_levels[i] == "ChuaHieu")
    neg_missed_as_hieu = sum(1 for i in neg_indices if pred_levels[i] == "Hieu")

    # D_HocThuoc specific catch rates
    d_caught_non_hieu = sum(1 for i in d_indices if pred_levels[i] != "Hieu")
    d_flagged_chua_hieu = sum(1 for i in d_indices if pred_levels[i] == "ChuaHieu")

    # B_ChepAI specific catch rates
    b_caught_non_hieu = sum(1 for i in b_indices if pred_levels[i] != "Hieu")
    b_flagged_chua_hieu = sum(1 for i in b_indices if pred_levels[i] == "ChuaHieu")

    # Binary metrics using score_cutoff_binary (pred_score >= cutoff -> 1 else 0)
    y_pred_bin = [1 if s >= score_cutoff_binary else 0 for s in pred_scores]
    bin_acc = round(float(accuracy_score(y_true, y_pred_bin)), 4) if n > 0 else None
    bin_f1 = round(float(f1_score(y_true, y_pred_bin, zero_division=0)), 4) if n > 0 else None
    roc_auc = None
    if len(set(y_true)) == 2:
        roc_auc = round(float(roc_auc_score(y_true, pred_scores)), 4)

    # Operational stats
    t3_triggered = sum(int(r["tier3_triggered"]) for r in records)
    durations = [float(r["total_duration_ms"]) for r in records]
    sla_ok = sum(int(r["within_10min_sla"]) for r in records)

    # Exact level distribution
    level_dist = {lvl: sum(1 for p in pred_levels if p == lvl) for lvl in LEVEL_ORDER}

    return {
        "n": n,
        "n_true_hieu": len(pos_indices),
        "n_true_chua_hieu": len(neg_indices),
        "n_d_hoc_thuoc": len(d_indices),
        "n_b_chep_ai": len(b_indices),
        # Key Socra KPIs
        "false_accusation_severe_count": false_accuse_severe,
        "false_accusation_severe_rate": _safe_rate(false_accuse_severe, len(pos_indices)),
        "false_accusation_non_hieu_count": false_accuse_any_non_hieu,
        "false_accusation_non_hieu_rate": _safe_rate(false_accuse_any_non_hieu, len(pos_indices)),
        "true_hieu_in_chua_chac_count": pos_in_chua_chac,
        "sensitivity_hieu_recall": _safe_rate(pos_pred_hieu, len(pos_indices)),
        "sensitivity_detect_chua_hieu_strict": _safe_rate(neg_flagged_chua_hieu, len(neg_indices)),
        "sensitivity_detect_chua_hieu_flagged": _safe_rate(neg_caught_non_hieu, len(neg_indices)),
        "missed_chua_hieu_as_hieu_count": neg_missed_as_hieu,
        "d_hoc_thuoc_catch_rate_flagged": _safe_rate(d_caught_non_hieu, len(d_indices)),
        "d_hoc_thuoc_catch_rate_strict": _safe_rate(d_flagged_chua_hieu, len(d_indices)),
        "d_hoc_thuoc_caught_flagged_count": d_caught_non_hieu,
        "d_hoc_thuoc_caught_strict_count": d_flagged_chua_hieu,
        "b_chep_ai_catch_rate_flagged": _safe_rate(b_caught_non_hieu, len(b_indices)),
        "b_chep_ai_catch_rate_strict": _safe_rate(b_flagged_chua_hieu, len(b_indices)),
        # Binary summary
        "binary_accuracy": bin_acc,
        "binary_f1": bin_f1,
        "roc_auc": roc_auc,
        # Operational
        "tier3_triggered_count": t3_triggered,
        "tier3_trigger_rate": _safe_rate(t3_triggered, n),
        "avg_duration_ms": round(float(np.mean(durations)), 2) if durations else 0.0,
        "median_duration_ms": round(float(np.median(durations)), 2) if durations else 0.0,
        "within_10min_sla_rate": _safe_rate(sla_ok, n),
        # Matrices
        "level_distribution": level_dist,
        "confusion_matrix_3level": cm_3level,
    }


def _compute_suggested_tier_weights(std_weights: dict[str, float]) -> dict[str, Any]:
    """Derive interpretable normalized tier weights from positive tier coefs (reference only)."""
    w1 = max(0.0, float(std_weights.get("tier1_score", 0.0)))
    w2 = max(0.0, float(std_weights.get("tier2_score", 0.0)))
    w3 = max(0.0, float(std_weights.get("tier3_pass", 0.0))) + max(
        0.0, -float(std_weights.get("tier3_fail", 0.0))
    ) / 2.0

    s2 = w1 + w2
    two_tier = (
        {"tier1": round(w1 / s2, 4), "tier2": round(w2 / s2, 4)}
        if s2 > 0
        else dict(BASELINE_WEIGHTS_2T)
    )
    s3 = w1 + w2 + w3
    three_tier = (
        {
            "tier1": round(w1 / s3, 4),
            "tier2": round(w2 / s3, 4),
            "tier3": round(w3 / s3, 4),
        }
        if s3 > 0
        else dict(BASELINE_WEIGHTS_3T)
    )
    return {
        "note": (
            "Trọng số quy đổi mang tính tham khảo từ hệ số Logistic Regression; "
            "KHÔNG tự động ghi đè vào src/core/scoring.py."
        ),
        "two_tier_suggested": two_tier,
        "three_tier_suggested": three_tier,
        "baseline_two_tier": dict(BASELINE_WEIGHTS_2T),
        "baseline_three_tier": dict(BASELINE_WEIGHTS_3T),
    }


def collect_misclassified_cases(
    records: list[dict[str, Any]],
    oof_probs: np.ndarray,
    oof_levels: list[str],
) -> list[dict[str, Any]]:
    """Collect all sessions where Baseline or ML made a severe or borderline error."""
    cases: list[dict[str, Any]] = []
    for rec, prob, ml_lvl in zip(records, oof_probs.tolist(), oof_levels):
        y = int(rec["y_true"])
        base_lvl = rec["baseline_level"]

        # Error definitions:
        # - Severe error: (y == 1 and pred == ChuaHieu) or (y == 0 and pred == Hieu)
        # - Borderline / ChuaChac mismatch: pred == ChuaChac (requires teacher review)
        def _status(lvl: str) -> str:
            if y == 1:
                if lvl == "Hieu":
                    return "ok"
                if lvl == "ChuaChac":
                    return "borderline_chua_chac"
                return "severe_nghi_oan"
            else:
                if lvl == "ChuaHieu":
                    return "ok"
                if lvl == "ChuaChac":
                    return "borderline_chua_chac"
                return "severe_bo_lot"

        base_st = _status(base_lvl)
        ml_st = _status(ml_lvl)

        if base_st != "ok" or ml_st != "ok":
            if base_st.startswith("severe") and ml_st.startswith("severe"):
                who = "Cả hai sai nặng"
            elif base_st.startswith("severe") and not ml_st.startswith("severe"):
                who = "Baseline sai nặng (ML tránh được)"
            elif not base_st.startswith("severe") and ml_st.startswith("severe"):
                who = "ML sai nặng (Baseline tránh được)"
            elif base_st != "ok" and ml_st == "ok":
                who = "Baseline đưa về ChuaChac (ML đúng)"
            elif base_st == "ok" and ml_st != "ok":
                who = "ML đưa về ChuaChac (Baseline đúng)"
            else:
                who = "Cả hai đưa về ChuaChac"

            cases.append(
                {
                    "session_id": rec["session_id"],
                    "problem_id": rec["problem_id"],
                    "subject": rec["subject"],
                    "scenario_label": rec["scenario_label"],
                    "true_binary": "Hieu" if y == 1 else "ChuaHieu",
                    "tier1_score": rec["tier1_score"],
                    "tier2_score": rec["tier2_score"],
                    "tier3_score": "" if rec["tier3_score"] is None else rec["tier3_score"],
                    "tier3_triggered": rec["tier3_triggered"],
                    "contradiction_flags": rec["contradiction_flags"],
                    "baseline_score": rec["final_score"],
                    "baseline_level": base_lvl,
                    "baseline_status": base_st,
                    "ml_prob": round(float(prob), 4),
                    "ml_level": ml_lvl,
                    "ml_status": ml_st,
                    "comparison_note": who,
                }
            )

    # Sort severe errors first, then by subject & scenario
    def _sort_key(c: dict[str, Any]) -> tuple[int, str, str]:
        sev = 0 if ("sai nặng" in c["comparison_note"]) else 1
        return (sev, c["subject"], c["scenario_label"])

    cases.sort(key=_sort_key)
    return cases


# ---------------------------------------------------------------------------
# Visualizations (High-DPI Matplotlib PNGs)
# ---------------------------------------------------------------------------

def _plot_confusion_matrices_by_subject(
    metrics_by_subject: dict[str, dict[str, Any]],
    out_png: Path,
    source_tag: str,
    n_total: int,
) -> None:
    """Plot 2x2 confusion matrices: (Calculus, Algebra) x (Baseline, ML)."""
    subjects = [s for s in ("calculus", "algebra") if s in metrics_by_subject]
    if not subjects:
        subjects = list(metrics_by_subject.keys())

    fig, axes = plt.subplots(
        nrows=len(subjects),
        ncols=2,
        figsize=(11.5, 4.4 * len(subjects) + 1.1),
        squeeze=False,
    )

    col_labels = ["ChuaHieu", "ChuaChac", "Hieu"]
    row_labels = ["Hiểu thật\n(A / C)", "Chưa hiểu\n(B / D)"]

    for r_idx, subj in enumerate(subjects):
        subj_vi = SUBJECT_LABELS.get(subj, subj)
        for c_idx, (method_key, method_title, cmap) in enumerate(
            [
                ("baseline", "Baseline Gói 4 (Công thức đặt tay)", "Blues"),
                ("ml", "Logistic Regression (ML - Group CV)", "Greens"),
            ]
        ):
            ax = axes[r_idx, c_idx]
            m = metrics_by_subject[subj][method_key]
            cm_dict = m["confusion_matrix_3level"]
            mat = np.array(
                [
                    [cm_dict["true_hieu"][lvl] for lvl in col_labels],
                    [cm_dict["true_chua_hieu"][lvl] for lvl in col_labels],
                ],
                dtype=int,
            )
            row_sums = mat.sum(axis=1, keepdims=True)
            pct = np.divide(
                mat,
                row_sums,
                out=np.zeros_like(mat, dtype=float),
                where=row_sums > 0,
            )

            im = ax.imshow(pct, cmap=cmap, vmin=0.0, vmax=1.0, aspect="auto")
            ax.set_xticks(range(3))
            ax.set_xticklabels(col_labels, fontsize=10, fontweight="bold")
            ax.set_yticks(range(2))
            ax.set_yticklabels(row_labels, fontsize=10)
            ax.set_xlabel("Nhãn dự đoán (3 mức Socra)", fontsize=9.5, labelpad=6)
            if c_idx == 0:
                ax.set_ylabel("Nhãn thực tế", fontsize=9.5, labelpad=6)

            ax.set_title(
                f"{subj_vi} (n={m['n']}) — {method_title}",
                fontsize=10.5,
                fontweight="bold",
                pad=10,
            )

            for i in range(2):
                for j in range(3):
                    val = mat[i, j]
                    p_val = pct[i, j] * 100.0
                    text_color = "white" if pct[i, j] >= 0.55 else "#1C1D1F"
                    ax.text(
                        j,
                        i,
                        f"{val}\n({p_val:.1f}%)",
                        ha="center",
                        va="center",
                        color=text_color,
                        fontsize=10.5,
                        fontweight="bold",
                    )

            for spine in ax.spines.values():
                spine.set_edgecolor("#CCCCCC")
                spine.set_linewidth(0.8)

    fig.suptitle(
        f"Ma trận nhầm lẫn theo môn học: Baseline (Gói 4) vs Logistic Regression (ML)\n"
        f"Nguồn dữ liệu: {source_tag} | Tổng cỡ mẫu n = {n_total}",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.92])
    fig.savefig(out_png, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _plot_feature_weights(
    std_weights: dict[str, float],
    out_png: Path,
    source_tag: str,
    n_total: int,
) -> None:
    """Plot horizontal bar chart of Logistic Regression standardized coefficients."""
    items = sorted(std_weights.items(), key=lambda kv: kv[1])
    labels = [FEATURE_LABELS_VI.get(k, k) for k, _ in items]
    values = [v for _, v in items]
    colors = ["#00629B" if v >= 0 else "#C62828" for v in values]

    fig, ax = plt.subplots(figsize=(10.2, 5.4))
    y_pos = np.arange(len(labels))
    bars = ax.barh(y_pos, values, color=colors, height=0.62, edgecolor="#1C1D1F", linewidth=0.4)

    ax.axvline(0.0, color="#1C1D1F", linewidth=1.0, linestyle="-")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=9.8)
    ax.set_xlabel("Trọng số chuẩn hóa Logistic Regression (dương = thiên về Hiểu, âm = thiên về Chưa hiểu)", fontsize=9.5)
    ax.set_title(
        f"Trọng số đặc trưng học từ Logistic Regression (không tự ghi đè scoring.py)\n"
        f"Nguồn dữ liệu: {source_tag} | Cỡ mẫu n = {n_total}",
        fontsize=11.5,
        fontweight="bold",
        pad=12,
    )
    ax.grid(axis="x", linestyle="--", alpha=0.45, color="#999999")
    ax.set_axisbelow(True)

    max_abs = max((abs(v) for v in values), default=1.0)
    pad = max(0.18, max_abs * 0.16)
    ax.set_xlim(-max_abs - pad * 1.4, max_abs + pad * 1.4)

    for bar, val in zip(bars, values):
        offset = pad * 0.18 if val >= 0 else -pad * 0.18
        ha = "left" if val >= 0 else "right"
        ax.text(
            val + offset,
            bar.get_y() + bar.get_height() / 2.0,
            f"{val:+.3f}",
            va="center",
            ha=ha,
            fontsize=9.2,
            fontweight="bold",
            color="#1C1D1F",
        )

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.tight_layout()
    fig.savefig(out_png, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _plot_probability_distribution(
    records: list[dict[str, Any]],
    oof_probs: np.ndarray,
    t_low: float,
    t_high: float,
    out_png: Path,
    source_tag: str,
    n_total: int,
) -> None:
    """Plot out-of-fold P(Hiểu) by scenario with 2 selected thresholds."""
    scenario_order = ["A_TuLam", "C_DungAICoHieu", "D_HocThuoc", "B_ChepAI"]
    scenario_colors = {
        "A_TuLam": "#00629B",
        "C_DungAICoHieu": "#2E7D32",
        "D_HocThuoc": "#EF6C00",
        "B_ChepAI": "#C62828",
    }

    fig, ax = plt.subplots(figsize=(10.0, 4.6))
    ax.axvspan(0.0, t_low, color="#FFEBEE", alpha=0.55, label=f"ChuaHieu (< {t_low:.2f})")
    ax.axvspan(t_low, t_high, color="#FFF8E1", alpha=0.70, label=f"ChuaChac ({t_low:.2f}–{t_high:.2f})")
    ax.axvspan(t_high, 1.0, color="#E8F5E9", alpha=0.55, label=f"Hieu (≥ {t_high:.2f})")

    ax.axvline(t_low, color="#C62828", linestyle="--", linewidth=1.3)
    ax.axvline(t_high, color="#2E7D32", linestyle="--", linewidth=1.3)

    rng = np.random.default_rng(42)
    y_ticks: list[int] = []
    y_labels: list[str] = []
    for idx, scen in enumerate(scenario_order):
        pts = [float(p) for r, p in zip(records, oof_probs) if r["scenario_label"] == scen]
        y_ticks.append(idx)
        y_labels.append(f"{scen} (n={len(pts)})")
        if pts:
            jitter = rng.uniform(-0.16, 0.16, size=len(pts))
            ax.scatter(
                pts,
                np.full(len(pts), idx, dtype=float) + jitter,
                color=scenario_colors[scen],
                s=58,
                alpha=0.88,
                edgecolors="white",
                linewidth=0.7,
                zorder=4,
            )

    ax.set_yticks(y_ticks)
    ax.set_yticklabels(y_labels, fontsize=9.8, fontweight="bold")
    ax.set_xlim(-0.03, 1.03)
    ax.set_xlabel("Xác suất dự đoán P(Hiểu) ngoài tập huấn luyện (OOF Group CV)", fontsize=9.5)
    ax.set_title(
        f"Phân bố xác suất ML theo 4 kịch bản & 2 ngưỡng phân 3 mức đề xuất\n"
        f"Nguồn dữ liệu: {source_tag} | Cỡ mẫu n = {n_total}",
        fontsize=11.3,
        fontweight="bold",
        pad=12,
    )
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.27), ncol=3, frameon=False, fontsize=9.2)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.tight_layout()
    fig.savefig(out_png, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Report Generation (Markdown + JSON + Misclassified CSV)
# ---------------------------------------------------------------------------

def _fmt_pct(val: Optional[float]) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "N/A"
    return f"{val * 100:.1f}%"


def _fmt_num(val: Optional[float], digits: int = 3) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "N/A"
    return f"{val:.{digits}f}"


def _write_misclassified_csv(cases: list[dict[str, Any]], out_csv: Path) -> None:
    cols = [
        "session_id",
        "problem_id",
        "subject",
        "scenario_label",
        "true_binary",
        "tier1_score",
        "tier2_score",
        "tier3_score",
        "tier3_triggered",
        "contradiction_flags",
        "baseline_score",
        "baseline_level",
        "baseline_status",
        "ml_prob",
        "ml_level",
        "ml_status",
        "comparison_note",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        writer.writerows(cases)


def _render_markdown_report(
    csv_path: Path,
    source_label: str,
    records: list[dict[str, Any]],
    cv_res: dict[str, Any],
    overall_metrics: dict[str, Any],
    subject_metrics: dict[str, dict[str, Any]],
    scenario_breakdown: dict[str, dict[str, Any]],
    misclassified: list[dict[str, Any]],
    suggested_weights: dict[str, Any],
    generated_at: str,
) -> str:
    n_total = len(records)
    n_users = len({r["student_code_hash"] for r in records})

    source_banner = (
        f"> **THÔNG TIN NGUỒN DỮ LIỆU:** Báo cáo này được huấn luyện và đánh giá trên "
        f"**{source_label}** (`{csv_path.as_posix()}`, cỡ mẫu `n = {n_total}`, "
        f"`{n_users}` người dùng ẩn danh). Trọng số và 2 ngưỡng chỉ được xuất ra file "
        "cấu hình JSON đề xuất để rà soát, không tự ghi đè vào `src/core/scoring.py`."
    )

    base_all = overall_metrics["baseline"]
    ml_all = overall_metrics["ml"]

    lines: list[str] = [
        "# Báo cáo Đánh giá & Hiệu chỉnh ML — Socra (Gói 6)",
        "",
        source_banner,
        "",
        "## 1. Tổng quan dữ liệu & Thiết lập Cross-Validation",
        "",
        f"- **File dữ liệu đầu vào:** `{csv_path.as_posix()}`",
        f"- **Nguồn dữ liệu:** `{source_label}`",
        f"- **Cỡ mẫu:** `n = {n_total}` phiên (Giải tích 1: `{subject_metrics.get('calculus', {}).get('baseline', {}).get('n', 0)}`, Đại số tuyến tính: `{subject_metrics.get('algebra', {}).get('baseline', {}).get('n', 0)}`)",
        f"- **Số người dùng duy nhất (`student_code_hash`):** `{n_users}`",
        "- **Quy nhãn nhị phân:**",
        "  - `Hiểu (1)`: `A_TuLam`, `C_DungAICoHieu`",
        "  - `Chưa hiểu (0)`: `B_ChepAI`, `D_HocThuoc`",
        f"- **Chiến lược Cross-Validation:** `{cv_res['cv_strategy']}` chia tuyệt đối theo `student_code_hash` — **Rò rỉ người dùng giữa train/test:** `0` (`user_leakage_detected = False`).",
        f"- **2 ngưỡng ML đề xuất:** `ChuaHieu < {cv_res['threshold_chua_chac']:.2f}` | `ChuaChac: [{cv_res['threshold_chua_chac']:.2f}, {cv_res['threshold_hieu']:.2f})` | `Hieu >= {cv_res['threshold_hieu']:.2f}` (Baseline Gói 4: `{BASELINE_T_LOW:.2f}` / `{BASELINE_T_HIGH:.2f}`).",
        f"- **Thời điểm xuất báo cáo (UTC):** `{generated_at}`",
        "",
        "## 2. So sánh tổng thể: Baseline Gói 4 vs Logistic Regression (ML)",
        "",
        "| Chỉ số đánh giá | Baseline Gói 4 (Công thức đặt tay) | Logistic Regression (ML — OOF Group CV) |",
        "|---|---:|---:|",
        f"| **Tỉ lệ nghi oan nặng** (`ChuaHieu \\| Hiểu thật`) | {_fmt_pct(base_all['false_accusation_severe_rate'])} ({base_all['false_accusation_severe_count']}/{base_all['n_true_hieu']}) | {_fmt_pct(ml_all['false_accusation_severe_rate'])} ({ml_all['false_accusation_severe_count']}/{ml_all['n_true_hieu']}) |",
        f"| **Tỉ lệ chưa đạt `Hieu` trên nhóm Hiểu thật** (`≠ Hieu \\| Hiểu thật`, gồm `ChuaChac`) | {_fmt_pct(base_all['false_accusation_non_hieu_rate'])} ({base_all['false_accusation_non_hieu_count']}/{base_all['n_true_hieu']}) | {_fmt_pct(ml_all['false_accusation_non_hieu_rate'])} ({ml_all['false_accusation_non_hieu_count']}/{ml_all['n_true_hieu']}) |",
        f"| **Độ nhạy nhận diện Hiểu** (`Hieu \\| Hiểu thật`) | {_fmt_pct(base_all['sensitivity_hieu_recall'])} | {_fmt_pct(ml_all['sensitivity_hieu_recall'])} |",
        f"| **Độ nhạy phát hiện Chưa hiểu (gắn cờ `ChuaHieu` hoặc `ChuaChac`)** | {_fmt_pct(base_all['sensitivity_detect_chua_hieu_flagged'])} | {_fmt_pct(ml_all['sensitivity_detect_chua_hieu_flagged'])} |",
        f"| **Độ nhạy phát hiện Chưa hiểu nghiêm ngặt (`ChuaHieu \\| Chưa hiểu`)** | {_fmt_pct(base_all['sensitivity_detect_chua_hieu_strict'])} | {_fmt_pct(ml_all['sensitivity_detect_chua_hieu_strict'])} |",
        f"| **Tỉ lệ bắt ca `D_HocThuoc` (không lọt `Hieu`)** | {_fmt_pct(base_all['d_hoc_thuoc_catch_rate_flagged'])} ({base_all['d_hoc_thuoc_caught_flagged_count']}/{base_all['n_d_hoc_thuoc']}) | {_fmt_pct(ml_all['d_hoc_thuoc_catch_rate_flagged'])} ({ml_all['d_hoc_thuoc_caught_flagged_count']}/{ml_all['n_d_hoc_thuoc']}) |",
        f"| **Tỉ lệ bắt ca `D_HocThuoc` nghiêm ngặt (`ChuaHieu`)** | {_fmt_pct(base_all['d_hoc_thuoc_catch_rate_strict'])} ({base_all['d_hoc_thuoc_caught_strict_count']}/{base_all['n_d_hoc_thuoc']}) | {_fmt_pct(ml_all['d_hoc_thuoc_catch_rate_strict'])} ({ml_all['d_hoc_thuoc_caught_strict_count']}/{ml_all['n_d_hoc_thuoc']}) |",
        f"| **Binary Accuracy** (Baseline ≥ {BASELINE_T_HIGH:.2f} vs ML ≥ 0.50) | {_fmt_pct(base_all['binary_accuracy'])} | {_fmt_pct(ml_all['binary_accuracy'])} |",
        f"| **Binary F1-score** | {_fmt_num(base_all['binary_f1'])} | {_fmt_num(ml_all['binary_f1'])} |",
        f"| **ROC-AUC** | {_fmt_num(base_all['roc_auc'])} | {_fmt_num(ml_all['roc_auc'])} |",
        f"| **Tỉ lệ bật Tầng 3** | {_fmt_pct(base_all['tier3_trigger_rate'])} ({base_all['tier3_triggered_count']}/{base_all['n']}) | {_fmt_pct(ml_all['tier3_trigger_rate'])} ({ml_all['tier3_triggered_count']}/{ml_all['n']}) |",
        f"| **Thời lượng trung bình (ms / giây)** | {base_all['avg_duration_ms']:.2f} ms ({base_all['avg_duration_ms']/1000:.2f} s) | {ml_all['avg_duration_ms']:.2f} ms ({ml_all['avg_duration_ms']/1000:.2f} s) |",
        f"| **Tỉ lệ đạt SLA ≤ 10 phút** | {_fmt_pct(base_all['within_10min_sla_rate'])} | {_fmt_pct(ml_all['within_10min_sla_rate'])} |",
        "",
        "## 3. Phân tích tách riêng theo môn: Giải tích 1 vs Đại số tuyến tính",
        "",
        "| Môn học | Mô hình | Cỡ mẫu (`n`) | Nghi oan nặng (`ChuaHieu\\|Hiểu`) | Độ nhạy Hiểu (`Hieu\\|Hiểu`) | Độ nhạy bắt Chưa hiểu (`≠Hieu\\|Chưa hiểu`) | Bắt `D_HocThuoc` (`≠Hieu`) | ROC-AUC | Tỉ lệ bật Tầng 3 | Thời lượng TB (ms) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for subj in ("calculus", "algebra"):
        if subj not in subject_metrics:
            continue
        subj_vi = SUBJECT_LABELS.get(subj, subj)
        for m_key, m_label in (("baseline", "Baseline Gói 4"), ("ml", "ML (LogReg CV)")):
            m = subject_metrics[subj][m_key]
            lines.append(
                f"| {subj_vi} (`{subj}`) | {m_label} | {m['n']} | "
                f"{_fmt_pct(m['false_accusation_severe_rate'])} | "
                f"{_fmt_pct(m['sensitivity_hieu_recall'])} | "
                f"{_fmt_pct(m['sensitivity_detect_chua_hieu_flagged'])} | "
                f"{_fmt_pct(m['d_hoc_thuoc_catch_rate_flagged'])} ({m['d_hoc_thuoc_caught_flagged_count']}/{m['n_d_hoc_thuoc']}) | "
                f"{_fmt_num(m['roc_auc'])} | "
                f"{_fmt_pct(m['tier3_trigger_rate'])} | "
                f"{m['avg_duration_ms']:.2f} |"
            )

    lines.extend(
        [
            "",
            "## 4. Phân bố dự đoán theo 4 kịch bản",
            "",
            "| Kịch bản | Nhãn nhị phân | `n` | Tỉ lệ bật Tầng 3 | Baseline (`ChuaHieu / ChuaChac / Hieu`) | ML (`ChuaHieu / ChuaChac / Hieu`) |",
            "|---|---|---:|---:|---|---|",
        ]
    )

    for scen in ALL_SCENARIOS:
        sb = scenario_breakdown.get(scen)
        if not sb:
            continue
        b_dist = sb["baseline_levels"]
        m_dist = sb["ml_levels"]
        bin_lbl = "Hiểu (1)" if scen in POSITIVE_SCENARIOS else "Chưa hiểu (0)"
        lines.append(
            f"| `{scen}` | {bin_lbl} | {sb['n']} | {_fmt_pct(sb['tier3_trigger_rate'])} | "
            f"{b_dist['ChuaHieu']} / {b_dist['ChuaChac']} / {b_dist['Hieu']} | "
            f"{m_dist['ChuaHieu']} / {m_dist['ChuaChac']} / {m_dist['Hieu']} |"
        )

    lines.extend(
        [
            "",
            "## 5. Trọng số đặc trưng & 2 ngưỡng đề xuất (Logistic Regression)",
            "",
            "Các tham số đầy đủ (chuẩn hóa & quy về thang gốc) được lưu tại `proposed_model_config.json`. "
            "Hệ thống **không tự ghi đè** vào `src/core/scoring.py`.",
            "",
            "| Đặc trưng | Mô tả | Trọng số chuẩn hóa (`coef_std`) | Trọng số thang gốc (`coef_raw`) |",
            "|---|---|---:|---:|",
        ]
    )
    for feat in FEATURE_NAMES:
        lines.append(
            f"| `{feat}` | {FEATURE_LABELS_VI[feat]} | "
            f"{cv_res['standardized_weights'][feat]:+.4f} | "
            f"{cv_res['raw_weights'][feat]:+.4f} |"
        )

    lines.extend(
        [
            "",
            f"- **Hệ số chặn chuẩn hóa (`intercept_std`):** `{cv_res['standardized_intercept']:+.4f}` "
            f"(thang gốc: `{cv_res['raw_intercept']:+.4f}`).",
            f"- **Ngưỡng đề xuất 3 mức:** `threshold_chua_chac = {cv_res['threshold_chua_chac']:.2f}`, "
            f"`threshold_hieu = {cv_res['threshold_hieu']:.2f}`.",
            f"- **Tham khảo tỉ trọng Tầng quy đổi từ ML:** "
            f"2 tầng = `{suggested_weights['two_tier_suggested']}` (Baseline: `{suggested_weights['baseline_two_tier']}`); "
            f"3 tầng = `{suggested_weights['three_tier_suggested']}` (Baseline: `{suggested_weights['baseline_three_tier']}`).",
            "",
            "## 6. Kiểm chứng chia Fold theo `student_code_hash` (Không rò rỉ người dùng)",
            "",
            "| Fold | Train (`n` / users) | Test (`n` / users) | Trùng người dùng | Test Pos / Neg | Fold ROC-AUC |",
            "|---:|---|---|---:|---|---:|",
        ]
    )
    for f in cv_res["fold_summaries"]:
        lines.append(
            f"| {f['fold']} | {f['n_train']} / {f['n_train_users']} | "
            f"{f['n_test']} / {f['n_test_users']} | {f['user_overlap']} | "
            f"{f['test_pos']} / {f['test_neg']} | {_fmt_num(f['fold_roc_auc'])} |"
        )

    lines.extend(
        [
            "",
            "## 7. Biểu đồ trực quan",
            "",
            "### 7.1. Ma trận nhầm lẫn theo môn học (Baseline vs ML)",
            "![Ma trận nhầm lẫn theo môn học](confusion_matrix_by_subject.png)",
            "",
            "### 7.2. Trọng số đặc trưng Logistic Regression",
            "![Trọng số đặc trưng Logistic Regression](feature_weights.png)",
            "",
            "### 7.3. Phân bố xác suất ML theo 4 kịch bản & 2 ngưỡng đề xuất",
            "![Phân bố xác suất ML theo kịch bản](score_distribution_thresholds.png)",
            "",
            "## 8. Danh sách các ca đoán sai & ca biên (`ChuaChac`)",
            "",
            f"Tổng số ca cần lưu ý (sai nặng hoặc rơi vùng `ChuaChac` ở ít nhất một mô hình): "
            f"**{len(misclassified)}/{n_total}** (chi tiết đầy đủ lưu tại `misclassified_cases.csv`).",
            "",
        ]
    )

    if misclassified:
        lines.extend(
            [
                "| `session_id` | Đề | Môn | Kịch bản | Thực tế | T1 / T2 / T3 | Cờ mâu thuẫn | Baseline | ML (`P(Hiểu)`) | Nhận xét |",
                "|---|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for c in misclassified:
            t3_disp = "-" if c["tier3_score"] == "" else f"{c['tier3_score']:.2f}"
            flags_disp = c["contradiction_flags"] or "-"
            lines.append(
                f"| `{c['session_id']}` | `{c['problem_id']}` | `{c['subject']}` | "
                f"`{c['scenario_label']}` | `{c['true_binary']}` | "
                f"{c['tier1_score']:.2f} / {c['tier2_score']:.2f} / {t3_disp} | "
                f"`{flags_disp}` | `{c['baseline_level']}` ({c['baseline_score']:.2f}) | "
                f"`{c['ml_level']}` ({c['ml_prob']:.2f}) | {c['comparison_note']} |"
            )
    else:
        lines.append("Không ghi nhận ca sai nặng hay ca biên nào trên tập đánh giá này.")

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main Pipeline Orchestrator
# ---------------------------------------------------------------------------

def run_train_eval(
    csv_path: str | Path,
    out_dir: str | Path,
    source_label: Optional[str] = None,
    n_splits: int = 5,
    seed: int = 42,
    label_col: str = "scenario_label",
) -> dict[str, Any]:
    """Run full Socra Goi 6 ML training, Group CV evaluation, and report generation."""
    csv_file = Path(csv_path)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    source_tag = resolve_source_label(csv_file, source_label=source_label)

    records = load_dataset(csv_file, label_col=label_col)
    X, y, groups = build_feature_matrix(records)
    scenarios = [r["scenario_label"] for r in records]

    cv_res = run_group_cv_logreg(
        X=X,
        y=y,
        groups=groups,
        scenarios=scenarios,
        requested_splits=n_splits,
        seed=seed,
    )

    oof_probs: np.ndarray = cv_res["oof_probs"]
    oof_levels: list[str] = cv_res["oof_levels"]
    base_levels = [r["baseline_level"] for r in records]
    base_scores = [float(r["final_score"]) for r in records]

    overall_metrics = {
        "baseline": compute_method_metrics(
            records, base_levels, base_scores, score_cutoff_binary=BASELINE_T_HIGH
        ),
        "ml": compute_method_metrics(
            records,
            oof_levels,
            oof_probs.tolist(),
            score_cutoff_binary=0.50,
        ),
    }

    ordered_subjects = [s for s in ("calculus", "algebra") if any(r["subject"] == s for r in records)]
    for extra_s in sorted({r["subject"] for r in records} - set(ordered_subjects)):
        ordered_subjects.append(extra_s)

    subject_metrics: dict[str, dict[str, Any]] = {}
    for subj in ordered_subjects:
        idxs = [i for i, r in enumerate(records) if r["subject"] == subj]
        if not idxs:
            continue
        sub_recs = [records[i] for i in idxs]
        subject_metrics[subj] = {
            "baseline": compute_method_metrics(
                sub_recs,
                [base_levels[i] for i in idxs],
                [base_scores[i] for i in idxs],
                score_cutoff_binary=BASELINE_T_HIGH,
            ),
            "ml": compute_method_metrics(
                sub_recs,
                [oof_levels[i] for i in idxs],
                [float(oof_probs[i]) for i in idxs],
                score_cutoff_binary=0.50,
            ),
        }

    scenario_breakdown: dict[str, dict[str, Any]] = {}
    for scen in ALL_SCENARIOS:
        idxs = [i for i, r in enumerate(records) if r["scenario_label"] == scen]
        if not idxs:
            continue
        t3_cnt = sum(int(records[i]["tier3_triggered"]) for i in idxs)
        b_cnt = Counter(base_levels[i] for i in idxs)
        m_cnt = Counter(oof_levels[i] for i in idxs)
        scenario_breakdown[scen] = {
            "n": len(idxs),
            "tier3_triggered_count": t3_cnt,
            "tier3_trigger_rate": _safe_rate(t3_cnt, len(idxs)),
            "baseline_levels": {lvl: int(b_cnt.get(lvl, 0)) for lvl in LEVEL_ORDER},
            "ml_levels": {lvl: int(m_cnt.get(lvl, 0)) for lvl in LEVEL_ORDER},
        }

    suggested_weights = _compute_suggested_tier_weights(cv_res["standardized_weights"])
    misclassified = collect_misclassified_cases(records, oof_probs, oof_levels)
    generated_at = datetime.now(timezone.utc).isoformat()

    # Output paths
    report_md_path = out_path / "ml_evaluation_report.md"
    config_json_path = out_path / "proposed_model_config.json"
    cm_png_path = out_path / "confusion_matrix_by_subject.png"
    weights_png_path = out_path / "feature_weights.png"
    dist_png_path = out_path / "score_distribution_thresholds.png"
    misclassified_csv_path = out_path / "misclassified_cases.csv"

    # Generate charts
    _plot_confusion_matrices_by_subject(
        metrics_by_subject=subject_metrics,
        out_png=cm_png_path,
        source_tag=source_tag,
        n_total=len(records),
    )
    _plot_feature_weights(
        std_weights=cv_res["standardized_weights"],
        out_png=weights_png_path,
        source_tag=source_tag,
        n_total=len(records),
    )
    _plot_probability_distribution(
        records=records,
        oof_probs=oof_probs,
        t_low=cv_res["threshold_chua_chac"],
        t_high=cv_res["threshold_hieu"],
        out_png=dist_png_path,
        source_tag=source_tag,
        n_total=len(records),
    )

    # Save misclassified CSV
    _write_misclassified_csv(misclassified, misclassified_csv_path)

    # Save proposed JSON config (NEVER modifies src/core/scoring.py)
    config_payload: dict[str, Any] = {
        "metadata": {
            "source_csv": csv_file.as_posix(),
            "source_label": source_tag,
            "n_samples": len(records),
            "n_unique_users": len({r["student_code_hash"] for r in records}),
            "cv_strategy": cv_res["cv_strategy"],
            "n_splits": cv_res["n_splits"],
            "user_leakage_detected": cv_res["user_leakage_detected"],
            "generated_at": generated_at,
            "applied_to_scoring_py": False,
        },
        "label_mapping": {
            "positive_scenarios": sorted(POSITIVE_SCENARIOS),
            "negative_scenarios": sorted(NEGATIVE_SCENARIOS),
        },
        "features": [
            {"name": name, "description": desc} for name, desc in FEATURE_SPEC
        ],
        "scaler": {
            "mean": cv_res["scaler_mean"],
            "scale": cv_res["scaler_scale"],
        },
        "logistic_regression": {
            "C": 1.0,
            "class_weight": "balanced",
            "standardized_weights": cv_res["standardized_weights"],
            "standardized_intercept": cv_res["standardized_intercept"],
            "raw_weights": cv_res["raw_weights"],
            "raw_intercept": cv_res["raw_intercept"],
        },
        "proposed_thresholds": {
            "threshold_chua_chac": cv_res["threshold_chua_chac"],
            "threshold_hieu": cv_res["threshold_hieu"],
            "baseline_threshold_chua_chac": BASELINE_T_LOW,
            "baseline_threshold_hieu": BASELINE_T_HIGH,
            "selection_meta": cv_res["threshold_selection_meta"],
        },
        "suggested_tier_weights_reference": suggested_weights,
        "metrics_summary": {
            "overall": overall_metrics,
            "by_subject": subject_metrics,
            "by_scenario": scenario_breakdown,
        },
        "cv_folds": cv_res["fold_summaries"],
        "n_misclassified_or_borderline": len(misclassified),
    }
    config_json_path.write_text(
        json.dumps(config_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Save Markdown report
    report_md = _render_markdown_report(
        csv_path=csv_file,
        source_label=source_tag,
        records=records,
        cv_res=cv_res,
        overall_metrics=overall_metrics,
        subject_metrics=subject_metrics,
        scenario_breakdown=scenario_breakdown,
        misclassified=misclassified,
        suggested_weights=suggested_weights,
        generated_at=generated_at,
    )
    report_md_path.write_text(report_md, encoding="utf-8")

    return {
        "out_dir": str(out_path),
        "report_md": str(report_md_path),
        "config_json": str(config_json_path),
        "confusion_matrix_png": str(cm_png_path),
        "feature_weights_png": str(weights_png_path),
        "score_distribution_png": str(dist_png_path),
        "misclassified_csv": str(misclassified_csv_path),
        "config_payload": config_payload,
        "misclassified_cases": misclassified,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Socra Goi 6 — Train & evaluate Logistic Regression with user-grouped CV"
    )
    parser.add_argument(
        "--csv",
        required=True,
        help="Path to labeled session CSV following scripts/export_ml_csv.py schema + scenario_label",
    )
    parser.add_argument(
        "--out",
        default="ml_report",
        help="Output directory for Markdown report, JSON config, PNG charts, and error CSV",
    )
    parser.add_argument(
        "--source-label",
        default=None,
        help="Optional human-readable dataset source label recorded in the report and JSON metadata",
    )
    parser.add_argument(
        "--n-splits",
        type=int,
        default=5,
        help="Maximum number of user-grouped CV folds (default: 5)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)",
    )
    parser.add_argument(
        "--label-col",
        default="scenario_label",
        help="Column name containing the 4 scenario labels (default: scenario_label)",
    )
    args = parser.parse_args()

    result = run_train_eval(
        csv_path=args.csv,
        out_dir=args.out,
        source_label=args.source_label,
        n_splits=args.n_splits,
        seed=args.seed,
        label_col=args.label_col,
    )
    cfg = result["config_payload"]
    m_base = cfg["metrics_summary"]["overall"]["baseline"]
    m_ml = cfg["metrics_summary"]["overall"]["ml"]
    print(f"Completed Goi 6 ML train & eval -> {result['out_dir']}")
    print(
        f"  Dataset          : {cfg['metadata']['source_csv']} "
        f"(label={cfg['metadata']['source_label']!r}, n={cfg['metadata']['n_samples']}, "
        f"users={cfg['metadata']['n_unique_users']})"
    )
    print(
        f"  CV               : {cfg['metadata']['cv_strategy']} "
        f"(user_leakage={cfg['metadata']['user_leakage_detected']})"
    )
    print(
        f"  Thresholds (ML)  : ChuaHieu < {cfg['proposed_thresholds']['threshold_chua_chac']:.2f} "
        f"| ChuaChac | Hieu >= {cfg['proposed_thresholds']['threshold_hieu']:.2f}"
    )
    print(
        f"  Baseline vs ML   : Severe False Accuse {_fmt_pct(m_base['false_accusation_severe_rate'])} vs "
        f"{_fmt_pct(m_ml['false_accusation_severe_rate'])} | "
        f"D_HocThuoc catch {_fmt_pct(m_base['d_hoc_thuoc_catch_rate_flagged'])} vs "
        f"{_fmt_pct(m_ml['d_hoc_thuoc_catch_rate_flagged'])} | "
        f"ROC-AUC {_fmt_num(m_base['roc_auc'])} vs {_fmt_num(m_ml['roc_auc'])}"
    )


if __name__ == "__main__":
    main()
