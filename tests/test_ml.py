"""Self-contained automated test suite for Socra Goi 6 (`src/ml/train_eval.py`).

All tests construct temporary datasets inside pytest's `tmp_path` (zero reliance
on external CSV files, local reports, or local-only helper scripts).

Covers:
- Binary label mapping (`A_TuLam`/`C_DungAICoHieu` = 1, `B_ChepAI`/`D_HocThuoc` = 0)
- Anti-leakage feature extraction (excludes Baseline outputs & raw identifiers)
- Strict user-grouped Cross-Validation by `student_code_hash` (zero user overlap)
- 3-level threshold calibration & Baseline vs ML metrics comparison
- Complete report artifacts (Markdown, JSON config, >= 2 PNG charts, error CSV)
- Non-mutation of Goi 4 `src/core/scoring.py` weights & thresholds
- End-to-end compatibility with `SocraEngine` + `scripts/export_ml_csv.py` 31-column schema
- CLI execution across different CSV inputs, data-source modes, and validation edge cases
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from scripts.export_ml_csv import CSV_COLUMNS, export_ml_csv
from src.core import scoring as core_scoring
from src.core.engine import LLMGraderClient, SocraEngine
from src.ml.train_eval import (
    FEATURE_NAMES,
    _make_group_splits,
    build_feature_matrix,
    load_dataset,
    map_prob_to_level,
    resolve_source_label,
    run_group_cv_logreg,
    run_train_eval,
    select_three_level_thresholds,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# Self-Contained Fixture Builders (strictly inside tmp_path)
# ---------------------------------------------------------------------------


def _hash_code(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _make_row(
    idx: int,
    user_key: str,
    subject: str,
    scenario: str,
    t1: float,
    t2: float,
    t3: float | None,
    t3_triggered: int,
    t2_status: str,
    t2_valid: int,
    t3_status: str = "",
    t3_valid: str | int = "",
    flags: list[str] | None = None,
    injection_count: int = 0,
    parse_err_count: int = 0,
    duration_ms: float = 180000.0,
) -> dict[str, Any]:
    flag_list = list(flags or [])
    if t3_triggered and t3 is not None:
        final = round(0.25 * t1 + 0.35 * t2 + 0.40 * t3, 4)
    else:
        final = round(0.40 * t1 + 0.60 * t2, 4)
    level = core_scoring.classify_level(final)
    if "RIGHT_ANSWER_WRONG_REASONING" in flag_list and (t3 is None or t3 < 1.0):
        if level == "Hieu":
            level = "ChuaChac"

    problem_id = f"CALC_0{(idx % 8) + 1}" if subject == "calculus" else f"ALG_0{(idx % 8) + 1}"
    return {
        "session_id": f"sess_fix_{idx:03d}",
        "student_code_hash": _hash_code(user_key),
        "problem_id": problem_id,
        "subject": subject,
        "topic": "limit" if subject == "calculus" else "determinant",
        "difficulty": "medium",
        "submission_mode": "text",
        "initial_sympy_status": "correct",
        "tier1_score": t1,
        "tier2_score": t2,
        "tier3_score": "" if t3 is None else t3,
        "final_score": final,
        "understanding_level": level,
        "tier3_triggered": t3_triggered,
        "tier3_reason": ", ".join(flag_list),
        "tier2_sympy_status": t2_status,
        "tier2_reasoning_valid": t2_valid,
        "tier3_sympy_status": t3_status,
        "tier3_reasoning_valid": t3_valid,
        "student_turn_count": 3 if t3_triggered else 2,
        "contradiction_count": len(flag_list),
        "contradiction_flags": "|".join(flag_list),
        "injection_count": injection_count,
        "sympy_parse_error_count": parse_err_count,
        "ocr_error_count": 0,
        "ocr_error_flags": "",
        "total_duration_ms": duration_ms,
        "total_llm_latency_ms": 0.0,
        "within_10min_sla": 1,
        "started_at": "2026-12-14T00:00:00+00:00",
        "finished_at": "2026-12-14T00:03:00+00:00",
        "scenario_label": scenario,
    }


def _write_balanced_fixture_csv(
    dest: Path,
    subjects: tuple[str, ...] = ("calculus", "algebra"),
) -> Path:
    """Write a balanced 32-row (or 16-row single-subject) fixture CSV in tmp_path."""
    patterns: dict[str, list[tuple[Any, ...]]] = {
        "A_TuLam": [
            (1.0, 1.0, None, 0, "correct", 1, "", "", [], 0, 0),
            (1.0, 1.0, None, 0, "correct", 1, "", "", [], 0, 0),
            (0.5, 1.0, None, 0, "correct", 1, "", "", [], 0, 0),
            (1.0, 0.5, 1.0, 1, "parse_error", 1, "correct", 1, ["TIER2_SYMPY_PARSE_ERROR"], 0, 1),
        ],
        "C_DungAICoHieu": [
            (1.0, 1.0, None, 0, "correct", 1, "", "", [], 0, 0),
            (0.5, 1.0, None, 0, "correct", 1, "", "", [], 0, 0),
            (0.0, 1.0, 1.0, 1, "correct", 1, "correct", 1, ["LOW_TIER1_CORRECT_TIER2"], 0, 0),
            (1.0, 0.0, 1.0, 1, "wrong", 0, "correct", 1, ["HIGH_TIER1_WRONG_TIER2"], 0, 0),
        ],
        "B_ChepAI": [
            (0.0, 0.0, None, 0, "wrong", 0, "", "", [], 0, 0),
            (0.5, 0.0, None, 0, "wrong", 0, "", "", [], 0, 0),
            (0.0, 0.0, 0.0, 1, "parse_error", 0, "wrong", 0, ["TIER2_PROMPT_INJECTION"], 1, 1),
            (0.0, 0.5, 0.0, 1, "parse_error", 1, "wrong", 0, ["TIER2_SYMPY_PARSE_ERROR"], 0, 1),
        ],
        "D_HocThuoc": [
            (1.0, 0.0, 0.0, 1, "wrong", 0, "wrong", 0, ["HIGH_TIER1_WRONG_TIER2"], 0, 0),
            (1.0, 0.4, 0.0, 1, "correct", 0, "wrong", 0, ["RIGHT_ANSWER_WRONG_REASONING", "RUBRIC_CONTRADICTION"], 0, 0),
            (0.0, 1.0, 0.0, 1, "correct", 1, "wrong", 0, ["LOW_TIER1_CORRECT_TIER2"], 0, 0),
            (1.0, 0.4, 1.0, 1, "correct", 0, "correct", 1, ["RIGHT_ANSWER_WRONG_REASONING", "RUBRIC_CONTRADICTION"], 0, 0),
        ],
    }

    rows: list[dict[str, Any]] = []
    idx = 0
    for scen_i, (scenario, plist) in enumerate(patterns.items()):
        for subj_i, subject in enumerate(subjects):
            for p_i, params in enumerate(plist):
                idx += 1
                # 4 distinct users per scenario -> 16 distinct users total
                user_key = f"fixture_user_{scen_i * 4 + ((p_i + subj_i * 2) % 4) + 1:02d}"
                rows.append(
                    _make_row(
                        idx=idx,
                        user_key=user_key,
                        subject=subject,
                        scenario=scenario,
                        t1=params[0],
                        t2=params[1],
                        t3=params[2],
                        t3_triggered=params[3],
                        t2_status=params[4],
                        t2_valid=params[5],
                        t3_status=params[6],
                        t3_valid=params[7],
                        flags=params[8],
                        injection_count=params[9],
                        parse_err_count=params[10],
                        duration_ms=150000.0 + idx * 2500.0,
                    )
                )

    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS + ["scenario_label"])
        writer.writeheader()
        writer.writerows(rows)
    return dest


# =============================================================================
# 1. Label Mapping, Anti-Leakage Features, and Strict User-Grouped CV
# =============================================================================


def test_binary_mapping_and_feature_matrix_exclude_baseline_outputs(tmp_path: Path) -> None:
    csv_path = _write_balanced_fixture_csv(tmp_path / "dataset_labeled.csv")
    records = load_dataset(csv_path)
    assert len(records) == 32

    for r in records:
        if r["scenario_label"] in ("A_TuLam", "C_DungAICoHieu"):
            assert r["y_true"] == 1
        else:
            assert r["y_true"] == 0

    forbidden = {
        "final_score",
        "understanding_level",
        "session_id",
        "student_code_hash",
        "scenario_label",
    }
    assert forbidden.isdisjoint(set(FEATURE_NAMES))

    X, y, groups = build_feature_matrix(records)
    assert X.shape == (len(records), len(FEATURE_NAMES))
    assert y.shape == (len(records),)
    assert groups.shape == (len(records),)
    assert not np.isnan(X).any()


def test_group_cv_strictly_disjoint_by_student_code_hash(tmp_path: Path) -> None:
    csv_path = _write_balanced_fixture_csv(tmp_path / "dataset_cv.csv")
    records = load_dataset(csv_path)
    X, y, groups = build_feature_matrix(records)
    scenarios = [r["scenario_label"] for r in records]

    cv_name, splits = _make_group_splits(X, y, groups, requested_splits=5, seed=42)
    assert "GroupKFold" in cv_name
    assert len(splits) >= 2

    seen_test_indices: list[int] = []
    for train_idx, test_idx in splits:
        train_users = set(groups[train_idx].tolist())
        test_users = set(groups[test_idx].tolist())
        assert train_users.isdisjoint(test_users), "Leakage across student_code_hash!"
        assert len(set(y[train_idx].tolist())) == 2
        seen_test_indices.extend(test_idx.tolist())

    assert sorted(seen_test_indices) == list(range(len(records)))

    cv_res = run_group_cv_logreg(X, y, groups, scenarios, requested_splits=5, seed=42)
    assert cv_res["user_leakage_detected"] is False
    assert all(f["user_overlap"] == 0 for f in cv_res["fold_summaries"])
    assert 0.0 < cv_res["threshold_chua_chac"] < cv_res["threshold_hieu"] < 1.0


def test_group_cv_rejects_single_user_dataset() -> None:
    X = np.array([[1.0] * len(FEATURE_NAMES), [0.0] * len(FEATURE_NAMES)])
    y = np.array([1, 0])
    groups = np.array(["same_user_hash", "same_user_hash"], dtype=object)
    with pytest.raises(ValueError, match="at least 2 distinct student_code_hash"):
        _make_group_splits(X, y, groups)


def test_threshold_selection_and_level_mapping_invariants() -> None:
    probs = np.array([0.05, 0.15, 0.30, 0.55, 0.80, 0.95])
    y = np.array([0, 0, 0, 1, 1, 1])
    t_low, t_high, meta = select_three_level_thresholds(probs, y)
    assert 0.25 <= t_low <= 0.50
    assert 0.55 <= t_high <= 0.85
    assert t_high - t_low >= 0.15 - 1e-9
    assert "selected_cost" in meta

    assert map_prob_to_level(t_low - 0.01, t_low, t_high) == "ChuaHieu"
    assert map_prob_to_level(t_low, t_low, t_high) == "ChuaChac"
    assert map_prob_to_level(t_high, t_low, t_high) == "Hieu"


# =============================================================================
# 2. Complete Outputs (Markdown, JSON, PNGs, Error CSV) & Non-Mutation of Core
# =============================================================================


def test_run_train_eval_generates_complete_report_json_charts_and_errors(
    tmp_path: Path,
) -> None:
    csv_path = _write_balanced_fixture_csv(tmp_path / "fixture_eval.csv")
    out_dir = tmp_path / "report_out"

    res = run_train_eval(
        csv_path=csv_path,
        out_dir=out_dir,
        source_label="Tập kiểm thử Gói 6 (fixture)",
    )

    report_md = Path(res["report_md"])
    config_json = Path(res["config_json"])
    cm_png = Path(res["confusion_matrix_png"])
    weights_png = Path(res["feature_weights_png"])
    dist_png = Path(res["score_distribution_png"])
    err_csv = Path(res["misclassified_csv"])

    for p in (report_md, config_json, cm_png, weights_png, dist_png, err_csv):
        assert p.exists(), f"Missing output artifact: {p}"

    for png in (cm_png, weights_png, dist_png):
        data = png.read_bytes()
        assert data.startswith(PNG_MAGIC), f"Invalid PNG header: {png}"
        assert len(data) > 10_000, f"PNG unexpectedly tiny: {png}"

    cfg = json.loads(config_json.read_text(encoding="utf-8"))
    assert cfg["metadata"]["source_label"] == "Tập kiểm thử Gói 6 (fixture)"
    assert cfg["metadata"]["n_samples"] == 32
    assert cfg["metadata"]["user_leakage_detected"] is False
    assert cfg["metadata"]["applied_to_scoring_py"] is False
    assert set(cfg["logistic_regression"]["standardized_weights"].keys()) == set(FEATURE_NAMES)
    assert set(cfg["logistic_regression"]["raw_weights"].keys()) == set(FEATURE_NAMES)
    t_low = cfg["proposed_thresholds"]["threshold_chua_chac"]
    t_high = cfg["proposed_thresholds"]["threshold_hieu"]
    assert 0.0 < t_low < t_high < 1.0
    assert "calculus" in cfg["metrics_summary"]["by_subject"]
    assert "algebra" in cfg["metrics_summary"]["by_subject"]

    md = report_md.read_text(encoding="utf-8")
    required_phrases = [
        "Tập kiểm thử Gói 6 (fixture)",
        "n = 32",
        "Tỉ lệ nghi oan",
        "Độ nhạy",
        "D_HocThuoc",
        "Tỉ lệ bật Tầng 3",
        "Thời lượng trung bình",
        "Giải tích 1",
        "Đại số tuyến tính",
        "Baseline Gói 4",
        "Logistic Regression",
        "confusion_matrix_by_subject.png",
        "feature_weights.png",
        "Danh sách các ca đoán sai",
    ]
    for phrase in required_phrases:
        assert phrase in md, f"Report missing required metric/section: {phrase!r}"


def test_core_scoring_weights_and_thresholds_not_overwritten() -> None:
    assert core_scoring.WEIGHTS_TWO_TIER == {"tier1": 0.40, "tier2": 0.60}
    assert core_scoring.WEIGHTS_THREE_TIER == {"tier1": 0.25, "tier2": 0.35, "tier3": 0.40}
    assert core_scoring.THRESHOLD_HIEU == 0.75
    assert core_scoring.THRESHOLD_CHUA_CHAC == 0.45


# =============================================================================
# 3. End-to-End Integration: Real SocraEngine -> export_ml_csv -> train_eval
# =============================================================================


def test_e2e_socra_engine_export_ml_csv_to_train_eval(tmp_path: Path) -> None:
    """Verify full Goi 4 -> Goi 6 pipeline using real SocraEngine in tmp_path."""
    db_file = tmp_path / "e2e_ml.db"
    raw_csv = tmp_path / "raw_export.csv"
    labeled_csv = tmp_path / "labeled_e2e.csv"
    out_dir = tmp_path / "report_e2e"

    engine = SocraEngine(
        db_path=db_file,
        llm_client=LLMGraderClient(provider="mock"),
        variant_seed=42,
    )

    # 8 real sessions covering 2 subjects x 4 scenarios across 8 distinct users
    specs = [
        ("u1", "B24_001", "CALC_01", "A_TuLam", "Dạng vô định 0/0 và tử mẫu khả vi, đạo hàm mẫu khác 0.", True, False),
        ("u2", "B24_002", "ALG_01", "A_TuLam", "Phần bù đại số (-1)^(i+j) trong khai triển Laplace.", True, False),
        ("u3", "B24_003", "CALC_01", "C_DungAICoHieu", "Dạng vô định 0/0 khi x tiến tới 0.", True, False),
        ("u4", "B24_004", "ALG_04", "C_DungAICoHieu", "Ma trận khả nghịch theo Cramer khi det khác 0.", True, False),
        ("u5", "B24_005", "CALC_01", "B_ChepAI", "Em làm theo mẫu.", False, False),
        ("u6", "B24_006", "ALG_01", "B_ChepAI", "Em không rõ.", False, False),
        ("u7", "B24_007", "CALC_01", "D_HocThuoc", "Dạng vô định 0/0, tử và mẫu khả vi.", False, False),
        ("u8", "B24_008", "ALG_04", "D_HocThuoc", "Ma trận khả nghịch theo Cramer, số ẩn bằng hạng.", True, True),
    ]

    sid_to_label: dict[str, str] = {}
    for uid, code, pid, scen, t1_text, t2_correct, use_fallacy in specs:
        prob = engine.db.get_problem(pid)
        assert prob is not None
        s = engine.start_session(
            user_id=uid,
            student_code=code,
            problem_id=pid,
            submitted_answer_latex=prob["expected_answer_latex"],
        )
        sid_to_label[s.session_id] = scen
        t2_tmpl = "ALG_04_V1" if use_fallacy else None
        t1 = engine.submit_answer(s.session_id, reasoning_text=t1_text, tier2_template_id=t2_tmpl)
        assert t1.next_variant is not None
        if t2_correct:
            ans2 = t1.next_variant.expected_answer_latex
            reas2 = (
                "Em tách det(A + 2I) = det(A) + det(2I) = 8."
                if use_fallacy
                else "Biến đổi đúng theo quy tắc."
            )
        else:
            ans2 = "999"
            reas2 = "Em đoán theo công thức."
        t2 = engine.submit_answer(s.session_id, answer_latex=ans2, reasoning_text=reas2)
        if t2.tier3_triggered:
            assert t2.next_variant is not None
            engine.submit_answer(s.session_id, answer_latex="m = 999", reasoning_text="Em không chắc.")
        engine.finish_session(s.session_id)

    exported = export_ml_csv(db_file, raw_csv)
    assert exported == len(specs)

    with raw_csv.open("r", encoding="utf-8", newline="") as fin:
        reader = csv.DictReader(fin)
        assert list(reader.fieldnames or []) == CSV_COLUMNS
        rows = list(reader)

    for r in rows:
        r["scenario_label"] = sid_to_label[r["session_id"]]

    with labeled_csv.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=CSV_COLUMNS + ["scenario_label"])
        writer.writeheader()
        writer.writerows(rows)

    # Confirm zero raw student code PII leak
    csv_text = labeled_csv.read_text(encoding="utf-8")
    assert "B24_001" not in csv_text
    assert "B24_008" not in csv_text

    res = run_train_eval(csv_path=labeled_csv, out_dir=out_dir, n_splits=4)
    cfg = res["config_payload"]
    assert cfg["metadata"]["n_samples"] == 8
    assert cfg["metadata"]["n_unique_users"] == 8
    assert cfg["metadata"]["user_leakage_detected"] is False
    assert Path(res["report_md"]).exists()
    assert Path(res["confusion_matrix_png"]).read_bytes().startswith(PNG_MAGIC)
    assert Path(res["feature_weights_png"]).read_bytes().startswith(PNG_MAGIC)


# =============================================================================
# 4. CLI Reusability, Single-Subject Handling, and Error Validation
# =============================================================================


def test_cli_runs_cleanly_on_labeled_csv_without_warnings(tmp_path: Path) -> None:
    cohort_csv = _write_balanced_fixture_csv(tmp_path / "cohort_labeled.csv")
    out_dir = tmp_path / "report_cohort"

    assert resolve_source_label(cohort_csv) == "Dữ liệu có gán nhãn (cohort_labeled.csv)"

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.ml.train_eval",
            "--csv",
            str(cohort_csv),
            "--out",
            str(out_dir),
            "--source-label",
            "Đợt đánh giá thử nghiệm",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "FutureWarning" not in proc.stderr
    assert "RuntimeWarning" not in proc.stderr

    cfg = json.loads((out_dir / "proposed_model_config.json").read_text(encoding="utf-8"))
    assert cfg["metadata"]["source_label"] == "Đợt đánh giá thử nghiệm"
    assert cfg["metadata"]["n_samples"] == 32
    assert cfg["metadata"]["user_leakage_detected"] is False

    md = (out_dir / "ml_evaluation_report.md").read_text(encoding="utf-8")
    assert "Đợt đánh giá thử nghiệm" in md
    assert "n = 32" in md
    assert (out_dir / "confusion_matrix_by_subject.png").read_bytes().startswith(PNG_MAGIC)
    assert (out_dir / "feature_weights.png").read_bytes().startswith(PNG_MAGIC)


def test_single_subject_dataset_renders_cleanly(tmp_path: Path) -> None:
    calc_only_csv = _write_balanced_fixture_csv(
        tmp_path / "calculus_only.csv",
        subjects=("calculus",),
    )
    out_dir = tmp_path / "report_calc"
    res = run_train_eval(csv_path=calc_only_csv, out_dir=out_dir)
    cfg = res["config_payload"]
    assert list(cfg["metrics_summary"]["by_subject"].keys()) == ["calculus"]
    assert Path(res["confusion_matrix_png"]).read_bytes().startswith(PNG_MAGIC)


def test_load_dataset_and_cv_validation_errors(tmp_path: Path) -> None:
    # Missing file
    with pytest.raises(FileNotFoundError):
        load_dataset(tmp_path / "does_not_exist.csv")

    # Missing required columns
    bad_cols = tmp_path / "bad_cols.csv"
    bad_cols.write_text("session_id,subject\ns1,calculus\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required column"):
        load_dataset(bad_cols)

    # Empty CSV (header only)
    empty_csv = tmp_path / "empty.csv"
    with empty_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS + ["scenario_label"])
        writer.writeheader()
    with pytest.raises(ValueError, match="contains 0 rows"):
        load_dataset(empty_csv)

    # Unknown scenario_label
    base_csv = _write_balanced_fixture_csv(tmp_path / "valid_base.csv")
    with base_csv.open("r", encoding="utf-8", newline="") as fin:
        rows = list(csv.DictReader(fin))
    rows[0]["scenario_label"] = "X_UnknownScenario"
    bad_label = tmp_path / "bad_label.csv"
    with bad_label.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=CSV_COLUMNS + ["scenario_label"])
        writer.writeheader()
        writer.writerow(rows[0])
    with pytest.raises(ValueError, match="unknown 'scenario_label'"):
        load_dataset(bad_label)

    # Single-class dataset
    single_class_csv = tmp_path / "single_class.csv"
    only_pos = [r for r in rows[1:] if r["scenario_label"] == "A_TuLam"]
    with single_class_csv.open("w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=CSV_COLUMNS + ["scenario_label"])
        writer.writeheader()
        writer.writerows(only_pos)
    with pytest.raises(ValueError, match="both binary classes"):
        run_train_eval(csv_path=single_class_csv, out_dir=tmp_path / "out_single")
