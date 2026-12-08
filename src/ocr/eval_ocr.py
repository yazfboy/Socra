"""Evaluation script for Socra Package 3 (Handwritten Math OCR).

Compares OCR outputs from `extract_solution(image_path, subject)` against a
ground-truth CSV file (`ground_truth.csv`) using both normalized string matching
and SymPy mathematical equivalence.

Expected CSV columns:
    filename,subject,expected_final_latex,expected_steps_latex,expect_blurry,notes
    - `filename`: image filename inside `--images-dir` (or relative/absolute path)
    - `subject`: "calculus" | "algebra"
    - `expected_final_latex`: ground-truth final answer LaTeX
    - `expected_steps_latex` (optional): step LaTeX expressions separated by `||`
    - `expect_blurry` (optional): "true"/"false" (rows marked true are evaluated on blur detection
      and excluded from clean-image OCR accuracy if expected_final_latex is empty)
    - `notes` (optional): free-text description

Usage:
    python -m src.ocr.eval_ocr \\
        --csv data/handwritten_samples/ground_truth.csv \\
        --images-dir data/handwritten_samples \\
        --out-json eval_report.json
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Callable, Optional

from src.ocr.ocr_pipeline import extract_solution
from src.ocr.sympy_validator import check_latex_equivalence

TARGET_ACCURACY = 0.90


def _parse_bool(val: str) -> bool:
    return (val or "").strip().lower() in ("1", "true", "yes", "y")


def _evaluate_steps(
    pred_steps: list[dict[str, Any]], expected_steps_raw: str
) -> tuple[int, int]:
    """Compare predicted step LaTeX list against `||`-separated expected step LaTeX."""
    expected_list = [s.strip() for s in expected_steps_raw.split("||") if s.strip()]
    if not expected_list:
        return 0, 0

    pred_latexes = [str(s.get("latex", "") or "").strip() for s in pred_steps]
    matched = 0
    used_indices: set[int] = set()
    for exp_tex in expected_list:
        for idx, pred_tex in enumerate(pred_latexes):
            if idx in used_indices or not pred_tex:
                continue
            ok, _ = check_latex_equivalence(pred_tex, exp_tex)
            if ok:
                matched += 1
                used_indices.add(idx)
                break
    return matched, len(expected_list)


def evaluate_dataset(
    csv_path: str | Path,
    images_dir: Optional[str | Path] = None,
    *,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    predictions_by_filename: Optional[dict[str, dict[str, Any]]] = None,
    extractor: Callable[[str | Path, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate OCR pipeline against `ground_truth.csv`.

    Args:
        csv_path: Path to ground truth CSV.
        images_dir: Directory containing sample images. Defaults to CSV parent dir.
        provider: Optional Vision LLM provider override.
        model: Optional Vision LLM model override.
        predictions_by_filename: Optional precomputed OCR outputs keyed by filename
            (for offline evaluation / CI).
        extractor: Optional custom function `(image_path, subject) -> ocr_dict`.

    Returns:
        Summary dictionary with overall metrics, per-subject breakdown, and per-sample rows.
    """
    csv_file = Path(csv_path)
    if not csv_file.exists():
        raise FileNotFoundError(f"Ground truth CSV not found: {csv_file}")

    base_dir = Path(images_dir) if images_dir else csv_file.parent

    rows: list[dict[str, str]] = []
    with csv_file.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("filename"):
                rows.append(row)

    results: list[dict[str, Any]] = []
    per_subject: dict[str, dict[str, int]] = {
        "calculus": {"total": 0, "correct": 0},
        "algebra": {"total": 0, "correct": 0},
    }

    total_clean = 0
    correct_clean = 0
    total_steps_expected = 0
    total_steps_matched = 0
    blur_expected_total = 0
    blur_detected_correct = 0
    unparseable_count = 0
    latencies: list[float] = []

    for row in rows:
        filename = row["filename"].strip()
        subject = row["subject"].strip().lower()
        expected_final = (row.get("expected_final_latex") or "").strip()
        expected_steps = (row.get("expected_steps_latex") or "").strip()
        expect_blurry = _parse_bool(row.get("expect_blurry") or "")
        notes = (row.get("notes") or "").strip()

        img_path = Path(filename)
        if not img_path.is_absolute():
            img_path = base_dir / filename

        if predictions_by_filename is not None and filename in predictions_by_filename:
            ocr_out = predictions_by_filename[filename]
        elif extractor is not None:
            ocr_out = extractor(img_path, subject)
        else:
            ocr_out = extract_solution(
                img_path,
                subject,
                provider=provider,
                model=model,
            )

        pred_final = str(ocr_out.get("final_answer_latex", "") or "")
        flags = list(ocr_out.get("error_flags", []))
        is_flagged_blurry = "BLURRY_IMAGE" in flags
        is_unparseable = bool(ocr_out.get("sympy_unparseable", False))
        latency_ms = float(ocr_out.get("meta", {}).get("latency_ms", 0.0) or 0.0)
        if latency_ms > 0:
            latencies.append(latency_ms)

        if is_unparseable:
            unparseable_count += 1

        if expect_blurry:
            blur_expected_total += 1
            if is_flagged_blurry:
                blur_detected_correct += 1

        final_match = False
        match_method = "skipped_blurry_case"
        if expected_final:
            final_match, match_method = check_latex_equivalence(
                pred_final, expected_final
            )
            total_clean += 1
            if final_match:
                correct_clean += 1
            if subject in per_subject:
                per_subject[subject]["total"] += 1
                if final_match:
                    per_subject[subject]["correct"] += 1

        step_matched, step_total = _evaluate_steps(
            ocr_out.get("steps", []), expected_steps
        )
        total_steps_matched += step_matched
        total_steps_expected += step_total

        results.append(
            {
                "filename": filename,
                "subject": subject,
                "expected_final_latex": expected_final,
                "predicted_final_latex": pred_final,
                "final_match": final_match,
                "match_method": match_method,
                "step_matched": step_matched,
                "step_total": step_total,
                "expect_blurry": expect_blurry,
                "flagged_blurry": is_flagged_blurry,
                "sympy_unparseable": is_unparseable,
                "needs_manual_confirm": bool(ocr_out.get("needs_manual_confirm", True)),
                "error_flags": flags,
                "latency_ms": latency_ms,
                "notes": notes,
            }
        )

    final_accuracy = (correct_clean / total_clean) if total_clean > 0 else 0.0
    step_accuracy = (
        (total_steps_matched / total_steps_expected)
        if total_steps_expected > 0
        else None
    )
    blur_recall = (
        (blur_detected_correct / blur_expected_total)
        if blur_expected_total > 0
        else None
    )
    avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0

    subject_summary = {
        subj: {
            "total": counts["total"],
            "correct": counts["correct"],
            "accuracy": round(counts["correct"] / counts["total"], 4)
            if counts["total"] > 0
            else None,
        }
        for subj, counts in per_subject.items()
    }

    return {
        "summary": {
            "total_rows": len(rows),
            "evaluated_formula_samples": total_clean,
            "correct_final_answers": correct_clean,
            "final_answer_accuracy": round(final_accuracy, 4),
            "meets_90pct_target": final_accuracy >= TARGET_ACCURACY,
            "step_matched": total_steps_matched,
            "step_total": total_steps_expected,
            "step_accuracy": round(step_accuracy, 4)
            if step_accuracy is not None
            else None,
            "blur_expected": blur_expected_total,
            "blur_detected": blur_detected_correct,
            "blur_detection_recall": round(blur_recall, 4)
            if blur_recall is not None
            else None,
            "sympy_unparseable_count": unparseable_count,
            "avg_latency_ms": avg_latency_ms,
            "by_subject": subject_summary,
        },
        "samples": results,
    }


def format_report_text(report: dict[str, Any]) -> str:
    """Format evaluation report as a readable terminal / PR log summary."""
    s = report["summary"]
    lines = [
        "=" * 72,
        "SOCRA - PACKAGE 3 (VISION LLM OCR) EVALUATION REPORT",
        "=" * 72,
        f"Total samples in CSV     : {s['total_rows']}",
        f"Formula samples scored   : {s['evaluated_formula_samples']}",
        f"Final answer accuracy    : {s['correct_final_answers']}/{s['evaluated_formula_samples']} "
        f"({s['final_answer_accuracy'] * 100:.1f}%)  "
        f"[Target >= 90%: {'PASS' if s['meets_90pct_target'] else 'FAIL'}]",
    ]
    if s["step_accuracy"] is not None:
        lines.append(
            f"Step-level LaTeX accuracy: {s['step_matched']}/{s['step_total']} "
            f"({s['step_accuracy'] * 100:.1f}%)"
        )
    if s["blur_detection_recall"] is not None:
        lines.append(
            f"Blur detection recall    : {s['blur_detected']}/{s['blur_expected']} "
            f"({s['blur_detection_recall'] * 100:.1f}%)"
        )
    lines.append(f"SymPy unparseable count  : {s['sympy_unparseable_count']}")
    lines.append(f"Average latency          : {s['avg_latency_ms']:.1f} ms/image")
    lines.append("-" * 72)
    for subj, stats in s["by_subject"].items():
        acc_str = (
            f"{stats['accuracy'] * 100:.1f}%"
            if stats["accuracy"] is not None
            else "N/A"
        )
        lines.append(
            f"  Subject [{subj:8s}]     : {stats['correct']}/{stats['total']} ({acc_str})"
        )
    lines.append("-" * 72)
    lines.append("Per-sample breakdown:")
    for item in report["samples"]:
        status = (
            "BLUR_OK"
            if (item["expect_blurry"] and not item["expected_final_latex"] and item["flagged_blurry"])
            else ("PASS" if item["final_match"] else "FAIL")
        )
        lines.append(
            f"  [{status:7s}] {item['filename']} ({item['subject']}) | "
            f"exp=`{item['expected_final_latex']}` | pred=`{item['predicted_final_latex']}` | "
            f"flags={item['error_flags']}"
        )
    lines.append("=" * 72)
    return "\n".join(lines)


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate Socra Package 3 OCR accuracy against ground_truth.csv"
    )
    parser.add_argument(
        "--csv",
        required=True,
        help="Path to ground_truth.csv",
    )
    parser.add_argument(
        "--images-dir",
        default=None,
        help="Directory containing sample images (defaults to CSV folder)",
    )
    parser.add_argument("--provider", choices=["gemini", "openai"], default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--predictions",
        default=None,
        help="Optional JSON file mapping filename -> OCR output dict (offline eval)",
    )
    parser.add_argument(
        "--out-json",
        default=None,
        help="Optional path to save full evaluation report JSON",
    )
    args = parser.parse_args()

    preds = None
    if args.predictions:
        preds = json.loads(Path(args.predictions).read_text(encoding="utf-8"))

    report = evaluate_dataset(
        csv_path=args.csv,
        images_dir=args.images_dir,
        provider=args.provider,
        model=args.model,
        predictions_by_filename=preds,
    )
    print(format_report_text(report))

    if args.out_json:
        out_path = Path(args.out_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Saved JSON report to: {out_path}")


if __name__ == "__main__":
    _main()
