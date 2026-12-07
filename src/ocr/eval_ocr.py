"""Đánh giá và kiểm tra dữ liệu OCR bài giải viết tay Giải tích 1."""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from src.ocr.llm_client import DEFAULT_MODEL
from src.ocr.ocr_pipeline import PROMPT_VERSION, extract_solution

DEFAULT_CONVENTIONS_PATH = Path(__file__).with_name("latex_conventions.md")

DEFAULT_NORMALIZATION_RULES = [
    r"[Mặc định] Bỏ mọi khoảng trắng.",
    r"[Mặc định] Bỏ \left, \right, \displaystyle, \,, \;, \!, \quad.",
    r"[Mặc định] Quy đổi \dfrac và \tfrac về \frac.",
    r"[Mặc định] Quy đổi \rightarrow về \to.",
    r"[Mặc định] Bỏ ngoặc nhọn quanh đúng 1 ký tự trong chỉ số và số mũ (^{x} -> ^x, _{x} -> _x).",
]

_REQUIRED_GT_COLUMNS = {
    "image",
    "problem_id",
    "split",
    "row_type",
    "step_no",
    "text",
    "latex",
}
_VALID_SPLITS = {"dev", "test"}
_VALID_ROW_TYPES = {"step", "final"}
_APPROVED_PREFIX = "- [ĐÃ DUYỆT]"


def load_approved_supplemental_rules(
    conventions_path: Path | None = None,
) -> list[str]:
    """Đọc các quy tắc có nhãn [ĐÃ DUYỆT] trong mục 'Chuẩn hóa bổ sung'."""
    path = conventions_path or DEFAULT_CONVENTIONS_PATH
    if not path.is_file():
        return []

    lines = path.read_text(encoding="utf-8").splitlines()
    in_section = False
    approved: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            in_section = stripped.startswith("## Chuẩn hóa bổ sung")
            continue
        if in_section and stripped.startswith(_APPROVED_PREFIX):
            rule_text = stripped[len(_APPROVED_PREFIX) :].strip()
            if rule_text:
                approved.append(rule_text)
    return approved


def get_active_normalization_rules(
    conventions_path: Path | None = None,
) -> list[str]:
    """Trả về danh sách đầy đủ các quy tắc chuẩn hóa đang áp dụng (mặc định + đã duyệt)."""
    approved = load_approved_supplemental_rules(conventions_path)
    return list(DEFAULT_NORMALIZATION_RULES) + [
        f"[ĐÃ DUYỆT] {rule}" for rule in approved
    ]


def normalize_latex(s: str, conventions_path: Path | None = None) -> str:
    """Chuẩn hóa hình thức biểu thức LaTeX (không xét tương đương toán học)."""
    if not s:
        return ""

    approved_text = "\n".join(load_approved_supplemental_rules(conventions_path))

    out = s.strip()

    # Quy tắc bổ sung: bỏ \left., \right. (cả dấu chấm) và lệnh kích thước \big/\Big/\bigg/\Bigg
    if any(k in approved_text for k in (r"\big", r"\Big", r"\left.")):
        out = re.sub(r"\\(?:left|right)\.", "", out)
        out = re.sub(r"\\(?:Bigg|bigg|Big|big)[lrm]?(?![a-zA-Z])", "", out)

    # Mặc định: bỏ \left, \right, \displaystyle
    out = re.sub(r"\\(?:left|right)(?![a-zA-Z])", "", out)
    out = re.sub(r"\\displaystyle(?![a-zA-Z])", "", out)

    # Quy tắc bổ sung: bỏ \limits, \nolimits
    if r"\limits" in approved_text or r"\nolimits" in approved_text:
        out = re.sub(r"\\(?:nolimits|limits)(?![a-zA-Z])", "", out)

    # Quy tắc bổ sung: bỏ \: và \qquad ngoài bộ mặc định
    if r"\:" in approved_text or r"\qquad" in approved_text:
        out = re.sub(r"\\(?:qquad|:)", "", out)

    # Mặc định: bỏ \,, \;, \!, \quad
    out = re.sub(r"\\(?:quad|[,;!])", "", out)

    # Quy tắc bổ sung: bỏ khoảng trắng LaTeX '\ ' (backslash + space), không làm hỏng '\\'
    if r"\ " in approved_text:
        out = re.sub(r"(?<!\\)\\ ", "", out)

    # Mặc định: \dfrac, \tfrac -> \frac; \rightarrow -> \to
    out = re.sub(r"\\(?:dfrac|tfrac)(?![a-zA-Z])", r"\\frac", out)
    out = re.sub(r"\\rightarrow(?![a-zA-Z])", r"\\to", out)

    # Quy tắc bổ sung: \mathrm{d} -> d, \mathrm{e} -> e
    if r"\mathrm{d}" in approved_text or r"\mathrm{e}" in approved_text:
        out = re.sub(r"\\mathrm\{([de])\}", r"\1", out)

    # Quy tắc bổ sung: \leq -> \le, \geq -> \ge, \neq -> \ne
    if r"\leq" in approved_text or r"\geq" in approved_text or r"\neq" in approved_text:
        out = re.sub(r"\\leq(?![a-zA-Z])", r"\\le", out)
        out = re.sub(r"\\geq(?![a-zA-Z])", r"\\ge", out)
        out = re.sub(r"\\neq(?![a-zA-Z])", r"\\ne", out)

    # Quy tắc bổ sung: \implies, \Longrightarrow -> \Rightarrow
    if r"\implies" in approved_text or r"\Longrightarrow" in approved_text:
        out = re.sub(r"\\(?:implies|Longrightarrow)(?![a-zA-Z])", r"\\Rightarrow", out)

    # Mặc định: bỏ mọi khoảng trắng
    out = re.sub(r"\s+", "", out)

    # Quy tắc bổ sung: bỏ ngoặc nhọn quanh đúng 1 lệnh LaTeX trong chỉ số/số mũ (^{\infty} -> ^\infty)
    if "1 lệnh LaTeX" in approved_text:
        out = re.sub(r"([\^_])\{(\\[a-zA-Z]+)\}", r"\1\2", out)

    # Mặc định: bỏ ngoặc nhọn quanh đúng 1 ký tự trong chỉ số và số mũ (^{x} -> ^x, _{x} -> _x)
    out = re.sub(r"([\^_])\{([^{}\\])\}", r"\1\2", out)

    return out


def _normalize_text(text: str) -> str:
    """Hạ chữ thường và gộp khoảng trắng để so sánh text."""
    return " ".join(text.lower().split())


def align_steps(
    gt_steps: list[dict[str, Any]],
    pred_steps: list[dict[str, Any]],
    conventions_path: Path | None = None,
    min_similarity: float = 0.5,
) -> dict[str, Any]:
    """Căn chỉnh theo thứ tự bằng Needleman-Wunsch tối đa hóa tổng difflib ratio (>= 0.5)."""
    n = len(gt_steps)
    m = len(pred_steps)

    norm_gt = [normalize_latex(str(s.get("latex", "")), conventions_path) for s in gt_steps]
    norm_pred = [normalize_latex(str(s.get("latex", "")), conventions_path) for s in pred_steps]

    sim = [[0.0] * m for _ in range(n)]
    for i in range(n):
        for j in range(m):
            sim[i][j] = difflib.SequenceMatcher(None, norm_gt[i], norm_pred[j]).ratio()

    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    choice = [[""] * (m + 1) for _ in range(n + 1)]

    for i in range(1, n + 1):
        choice[i][0] = "up"
    for j in range(1, m + 1):
        choice[0][j] = "left"

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best = dp[i - 1][j]
            act = "up"
            if dp[i][j - 1] > best:
                best = dp[i][j - 1]
                act = "left"
            pair_sim = sim[i - 1][j - 1]
            if pair_sim >= min_similarity:
                diag = dp[i - 1][j - 1] + pair_sim
                if diag >= best:
                    best = diag
                    act = "diag"
            dp[i][j] = best
            choice[i][j] = act

    matched: list[tuple[int, int, float]] = []
    matched_gt: set[int] = set()
    matched_pred: set[int] = set()

    i, j = n, m
    while i > 0 or j > 0:
        act = choice[i][j]
        if act == "diag":
            matched.append((i - 1, j - 1, sim[i - 1][j - 1]))
            matched_gt.add(i - 1)
            matched_pred.add(j - 1)
            i -= 1
            j -= 1
        elif act == "up":
            i -= 1
        else:
            j -= 1

    matched.reverse()
    unmatched_gt = [idx for idx in range(n) if idx not in matched_gt]
    unmatched_pred = [idx for idx in range(m) if idx not in matched_pred]

    return {
        "matched": matched,
        "unmatched_gt": unmatched_gt,
        "unmatched_pred": unmatched_pred,
        "norm_gt": norm_gt,
        "norm_pred": norm_pred,
    }


def score_image(
    gt_rows: list[dict[str, Any]],
    pred: dict[str, Any] | None,
    conventions_path: Path | None = None,
) -> dict[str, Any]:
    """Chấm điểm OCR cho một ảnh dựa trên các dòng ground truth và dict dự đoán."""
    image_name = gt_rows[0]["image"] if gt_rows else ""
    problem_id = gt_rows[0]["problem_id"] if gt_rows else ""

    gt_steps = sorted(
        [r for r in gt_rows if r["row_type"] == "step"],
        key=lambda r: int(r["step_no"]),
    )
    gt_finals = [r for r in gt_rows if r["row_type"] == "final"]
    gt_final_latex = gt_finals[0]["latex"] if gt_finals else ""
    has_final = bool(gt_finals and str(gt_final_latex).strip() != "")

    norm_gt_steps = [
        normalize_latex(str(r.get("latex", "")), conventions_path) for r in gt_steps
    ]
    gt_nonempty_indices = [
        idx for idx, val in enumerate(norm_gt_steps) if val != ""
    ]
    total_gt_steps = len(gt_nonempty_indices)

    is_invalid = (
        pred is None
        or not isinstance(pred, dict)
        or "llm_invalid_json" in pred.get("error_flags", [])
        or (not pred.get("steps") and not str(pred.get("final_answer_latex", "")).strip())
    )

    if is_invalid:
        wrong_details = [
            {
                "image": image_name,
                "step_no": gt_steps[idx]["step_no"],
                "gt_latex": norm_gt_steps[idx],
                "pred_latex": "",
                "reason": "dự đoán rỗng hoặc lỗi JSON",
            }
            for idx in gt_nonempty_indices
        ]
        return {
            "image": image_name,
            "problem_id": problem_id,
            "gt_steps": total_gt_steps,
            "correct_steps": 0,
            "wrong_steps": total_gt_steps,
            "extra_steps": 0,
            "step_accuracy": 0.0,
            "has_final": has_final,
            "final_match": False if has_final else None,
            "text_similarities": [],
            "exact_match": False,
            "wrong_details": wrong_details,
        }

    pred_steps: list[dict[str, Any]] = list(pred.get("steps", []))
    alignment = align_steps(gt_steps, pred_steps, conventions_path=conventions_path)
    matched_map = {gi: (pi, sim_val) for gi, pi, sim_val in alignment["matched"]}
    norm_pred = alignment["norm_pred"]

    correct_steps = 0
    wrong_details: list[dict[str, Any]] = []
    text_similarities: list[float] = []

    for gi in gt_nonempty_indices:
        gt_norm = norm_gt_steps[gi]
        if gi in matched_map:
            pi, _ = matched_map[gi]
            pred_norm = norm_pred[pi]
            if gt_norm == pred_norm:
                correct_steps += 1
            else:
                wrong_details.append(
                    {
                        "image": image_name,
                        "step_no": gt_steps[gi]["step_no"],
                        "gt_latex": gt_norm,
                        "pred_latex": pred_norm,
                        "reason": "sai nội dung sau căn chỉnh",
                    }
                )
        else:
            wrong_details.append(
                {
                    "image": image_name,
                    "step_no": gt_steps[gi]["step_no"],
                    "gt_latex": gt_norm,
                    "pred_latex": "",
                    "reason": "thiếu hoặc bị gộp",
                }
            )

    for gi, pi, _ in alignment["matched"]:
        gt_text = _normalize_text(str(gt_steps[gi].get("text", "")))
        if gt_text:
            pred_text = _normalize_text(str(pred_steps[pi].get("text", "")))
            ratio = difflib.SequenceMatcher(None, gt_text, pred_text).ratio()
            text_similarities.append(ratio)

    wrong_steps = total_gt_steps - correct_steps
    extra_steps = len(alignment["unmatched_pred"])
    step_accuracy = (correct_steps / total_gt_steps) if total_gt_steps > 0 else 0.0

    final_match: bool | None = None
    if has_final:
        norm_gt_final = normalize_latex(str(gt_final_latex), conventions_path)
        norm_pred_final = normalize_latex(
            str(pred.get("final_answer_latex", "")), conventions_path
        )
        final_match = norm_gt_final == norm_pred_final

    exact_match = (
        wrong_steps == 0
        and extra_steps == 0
        and (final_match is True or final_match is None)
    )

    return {
        "image": image_name,
        "problem_id": problem_id,
        "gt_steps": total_gt_steps,
        "correct_steps": correct_steps,
        "wrong_steps": wrong_steps,
        "extra_steps": extra_steps,
        "step_accuracy": step_accuracy,
        "has_final": has_final,
        "final_match": final_match,
        "text_similarities": text_similarities,
        "exact_match": exact_match,
        "wrong_details": wrong_details,
    }


def score_all(
    gt_by_image: dict[str, list[dict[str, Any]]],
    preds_by_run: dict[int, dict[str, dict[str, Any] | None]],
    conventions_path: Path | None = None,
    problem_topics: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Chấm điểm toàn bộ các lần lặp và tổng hợp kết quả theo ảnh, topic và toàn tập."""
    run_results: list[dict[str, Any]] = []
    topics_map = problem_topics or {}

    for run_idx in sorted(preds_by_run.keys()):
        run_preds = preds_by_run[run_idx]
        image_scores: list[dict[str, Any]] = []
        for image_name in sorted(gt_by_image.keys()):
            img_score = score_image(
                gt_by_image[image_name],
                run_preds.get(image_name),
                conventions_path=conventions_path,
            )
            img_score["topic"] = topics_map.get(img_score["problem_id"], "unknown")
            image_scores.append(img_score)

        tot_gt = sum(s["gt_steps"] for s in image_scores)
        tot_correct = sum(s["correct_steps"] for s in image_scores)
        tot_wrong = sum(s["wrong_steps"] for s in image_scores)
        tot_extra = sum(s["extra_steps"] for s in image_scores)
        step_acc = (tot_correct / tot_gt) if tot_gt > 0 else 0.0

        finals = [s["final_match"] for s in image_scores if s["final_match"] is not None]
        final_rate = (
            sum(1 for f in finals if f) / len(finals) if finals else None
        )

        all_text_sims = [
            sim for s in image_scores for sim in s["text_similarities"]
        ]
        avg_text_sim = (
            sum(all_text_sims) / len(all_text_sims) if all_text_sims else None
        )
        text_match_rate = (
            sum(1 for sim in all_text_sims if sim >= 0.85) / len(all_text_sims)
            if all_text_sims
            else None
        )
        exact_images = sum(1 for s in image_scores if s["exact_match"])

        run_results.append(
            {
                "run": run_idx,
                "total_gt_steps": tot_gt,
                "total_correct_steps": tot_correct,
                "total_wrong_steps": tot_wrong,
                "total_extra_steps": tot_extra,
                "step_accuracy": step_acc,
                "final_match_count": sum(1 for f in finals if f),
                "final_total_count": len(finals),
                "final_match_rate": final_rate,
                "avg_text_similarity": avg_text_sim,
                "text_match_rate": text_match_rate,
                "exact_match_images": exact_images,
                "total_images": len(image_scores),
                "images": image_scores,
            }
        )

    num_runs = len(run_results)
    avg_step_acc = (
        sum(r["step_accuracy"] for r in run_results) / num_runs if num_runs else 0.0
    )
    final_rates = [
        r["final_match_rate"] for r in run_results if r["final_match_rate"] is not None
    ]
    avg_final_rate = (
        sum(final_rates) / len(final_rates) if final_rates else None
    )
    text_sims = [
        r["avg_text_similarity"]
        for r in run_results
        if r["avg_text_similarity"] is not None
    ]
    avg_text_sim = sum(text_sims) / len(text_sims) if text_sims else None
    text_match_rates = [
        r["text_match_rate"] for r in run_results if r["text_match_rate"] is not None
    ]
    avg_text_match_rate = (
        sum(text_match_rates) / len(text_match_rates) if text_match_rates else None
    )

    topic_summary: dict[str, dict[str, Any]] = {}
    if problem_topics:
        by_topic: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rr in run_results:
            for im in rr["images"]:
                by_topic[im["topic"]].append(im)
        for topic, items in sorted(by_topic.items()):
            t_gt = sum(x["gt_steps"] for x in items)
            t_ok = sum(x["correct_steps"] for x in items)
            t_extra = sum(x["extra_steps"] for x in items)
            topic_summary[topic] = {
                "gt_steps": t_gt,
                "correct_steps": t_ok,
                "extra_steps": t_extra,
                "step_accuracy": (t_ok / t_gt) if t_gt > 0 else 0.0,
            }

    return {
        "runs": run_results,
        "summary": {
            "num_runs": num_runs,
            "avg_step_accuracy": avg_step_acc,
            "avg_final_match_rate": avg_final_rate,
            "avg_text_similarity": avg_text_sim,
            "avg_text_match_rate": avg_text_match_rate,
            "total_gt_steps_all_runs": sum(r["total_gt_steps"] for r in run_results),
            "total_correct_steps_all_runs": sum(
                r["total_correct_steps"] for r in run_results
            ),
            "total_extra_steps_all_runs": sum(
                r["total_extra_steps"] for r in run_results
            ),
            "avg_exact_match_images": (
                sum(r["exact_match_images"] for r in run_results) / num_runs
                if num_runs
                else 0.0
            ),
        },
        "by_topic": topic_summary,
        "active_normalization_rules": get_active_normalization_rules(conventions_path),
    }


def validate_gt_csv(
    gt_path: Path,
    images_dir: Path,
    problems_path: Path | None = None,
) -> list[str]:
    """Kiểm tra tính hợp lệ của file ground truth CSV, trả về danh sách lỗi kèm số dòng."""
    errors: list[str] = []
    if not gt_path.is_file():
        return [f"Không tìm thấy file ground truth: {gt_path}"]

    valid_problem_ids: set[str] | None = None
    if problems_path is not None:
        with open(problems_path, encoding="utf-8") as pf:
            valid_problem_ids = {p["problem_id"] for p in json.load(pf)["problems"]}

    with open(gt_path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = set(reader.fieldnames or [])
        missing_cols = sorted(_REQUIRED_GT_COLUMNS - fieldnames)
        if missing_cols:
            return [f"Dòng 1: thiếu cột bắt buộc {', '.join(missing_cols)}"]

        image_splits: dict[str, set[tuple[str, int]]] = defaultdict(set)
        image_steps: dict[str, list[tuple[int, int]]] = defaultdict(list)
        image_finals: dict[str, list[int]] = defaultdict(list)
        checked_missing_images: set[str] = set()

        for line_no, row in enumerate(reader, start=2):
            image = (row.get("image") or "").strip()
            pid = (row.get("problem_id") or "").strip()
            split = (row.get("split") or "").strip()
            row_type = (row.get("row_type") or "").strip()
            step_no_raw = (row.get("step_no") or "").strip()

            if not image:
                errors.append(f"Dòng {line_no}: cột 'image' bị rỗng.")
                continue

            if image not in checked_missing_images:
                if not (images_dir / image).is_file():
                    errors.append(
                        f"Dòng {line_no}: không tìm thấy file ảnh '{image}' trong '{images_dir}'."
                    )
                checked_missing_images.add(image)

            if split not in _VALID_SPLITS:
                errors.append(
                    f"Dòng {line_no} ({image}): 'split' không hợp lệ '{split}' (chỉ nhận dev/test)."
                )
            else:
                image_splits[image].add((split, line_no))

            if valid_problem_ids is not None and pid not in valid_problem_ids:
                errors.append(
                    f"Dòng {line_no} ({image}): problem_id '{pid}' không có trong file đề."
                )

            if row_type not in _VALID_ROW_TYPES:
                errors.append(
                    f"Dòng {line_no} ({image}): 'row_type' không hợp lệ '{row_type}' (chỉ nhận step/final)."
                )
            elif row_type == "step":
                try:
                    step_no = int(step_no_raw)
                    if step_no < 1:
                        raise ValueError
                    image_steps[image].append((step_no, line_no))
                except ValueError:
                    errors.append(
                        f"Dòng {line_no} ({image}): 'step_no' phải là số nguyên >= 1, nhận '{step_no_raw}'."
                    )
            elif row_type == "final":
                if step_no_raw != "":
                    errors.append(
                        f"Dòng {line_no} ({image}): dòng 'final' phải có 'step_no' rỗng, nhận '{step_no_raw}'."
                    )
                image_finals[image].append(line_no)

        for image, split_entries in sorted(image_splits.items()):
            distinct_splits = {sp for sp, _ in split_entries}
            if len(distinct_splits) > 1:
                lines_str = ", ".join(str(ln) for _, ln in sorted(split_entries, key=lambda x: x[1]))
                errors.append(
                    f"Ảnh '{image}' (các dòng {lines_str}): có nhiều hơn một giá trị split ({', '.join(sorted(distinct_splits))})."
                )

        for image, step_entries in sorted(image_steps.items()):
            seen: dict[int, int] = {}
            for sno, ln in step_entries:
                if sno in seen:
                    errors.append(
                        f"Dòng {ln} ({image}): trùng step_no={sno} (đã xuất hiện ở dòng {seen[sno]})."
                    )
                else:
                    seen[sno] = ln
            expected = list(range(1, len(step_entries) + 1))
            actual = sorted(sno for sno, _ in step_entries)
            if actual != expected:
                first_ln = min(ln for _, ln in step_entries)
                errors.append(
                    f"Ảnh '{image}' (từ dòng {first_ln}): step_no không liên tục từ 1 (hiện có: {actual})."
                )

        for image, final_lines in sorted(image_finals.items()):
            if len(final_lines) > 1:
                errors.append(
                    f"Ảnh '{image}' (các dòng {', '.join(map(str, final_lines))}): có {len(final_lines)} dòng 'final' (tối đa 1)."
                )

    return errors


def _load_gt_by_image(gt_path: Path, split: str) -> dict[str, list[dict[str, Any]]]:
    """Đọc ground truth CSV và lọc theo split."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with open(gt_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("split") or "").strip() == split:
                grouped[(row.get("image") or "").strip()].append(row)
    return dict(grouped)


def _load_problem_topics(problems_path: Path | None) -> dict[str, str]:
    """Đọc ánh xạ problem_id -> topic từ file đề."""
    if problems_path is None:
        return {}
    with open(problems_path, encoding="utf-8") as f:
        return {p["problem_id"]: p.get("topic", "unknown") for p in json.load(f)["problems"]}


def _format_pct(val: float | None) -> str:
    return f"{val * 100:.2f}%" if val is not None else "N/A"


def render_report_markdown(
    eval_data: dict[str, Any],
    meta: dict[str, Any],
) -> str:
    """Tạo nội dung report.md từ kết quả đánh giá."""
    summary = eval_data["summary"]
    runs = eval_data["runs"]
    by_topic = eval_data.get("by_topic", {})
    rules = eval_data.get("active_normalization_rules", [])

    lines: list[str] = [
        "# Báo cáo đánh giá OCR Giải tích 1",
        "",
        "## Thông tin chung",
        f"- **Model (`OCR_MODEL`)**: `{meta.get('ocr_model', '')}`",
        f"- **`OCR_MOCK`**: `{meta.get('ocr_mock', '0')}`",
        f"- **`PROMPT_VERSION`**: `{meta.get('prompt_version', 'N/A')}`",
        f"- **Split**: `{meta.get('split', '')}`",
        f"- **Số lần lặp (`repeat`)**: {meta.get('repeat', 1)}",
        f"- **Thời gian**: {meta.get('timestamp', '')}",
        "",
        "## Tổng hợp các lần lặp",
        f"- **Step accuracy trung bình**: {_format_pct(summary['avg_step_accuracy'])} "
        f"({summary['total_correct_steps_all_runs']}/{summary['total_gt_steps_all_runs']} bước trên tất cả lần lặp)",
        f"- **Final-answer match rate trung bình**: {_format_pct(summary['avg_final_match_rate'])}",
        f"- **Text similarity trung bình**: "
        + (f"{summary['avg_text_similarity']:.4f}" if summary["avg_text_similarity"] is not None else "N/A")
        + f" (khớp >= 0.85: {_format_pct(summary['avg_text_match_rate'])})",
        f"- **Tổng số bước thừa**: {summary['total_extra_steps_all_runs']}",
        f"- **Số ảnh đúng hoàn toàn (trung bình/lần)**: {summary['avg_exact_match_images']:.2f}",
        "",
        "### Chi tiết từng lần lặp",
        "| Lần | Step accuracy | Đúng / Tổng | Thừa | Final match | Ảnh đúng hoàn toàn |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for rr in runs:
        fm_str = (
            f"{rr['final_match_count']}/{rr['final_total_count']} ({_format_pct(rr['final_match_rate'])})"
            if rr["final_total_count"] > 0
            else "N/A"
        )
        lines.append(
            f"| {rr['run']} | {_format_pct(rr['step_accuracy'])} | "
            f"{rr['total_correct_steps']}/{rr['total_gt_steps']} | {rr['total_extra_steps']} | "
            f"{fm_str} | {rr['exact_match_images']}/{rr['total_images']} |"
        )

    lines.extend(
        [
            "",
            "## Kết quả từng ảnh (theo từng lần lặp)",
            "| Lần | Ảnh | Mã đề | GT bước | Đúng | Sai | Thừa | Step accuracy | Final match |",
            "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for rr in runs:
        for im in rr["images"]:
            fm = (
                "Đúng"
                if im["final_match"] is True
                else ("Sai" if im["final_match"] is False else "N/A")
            )
            lines.append(
                f"| {rr['run']} | {im['image']} | {im['problem_id']} | {im['gt_steps']} | "
                f"{im['correct_steps']} | {im['wrong_steps']} | {im['extra_steps']} | "
                f"{_format_pct(im['step_accuracy'])} | {fm} |"
            )

    if by_topic:
        lines.extend(
            [
                "",
                "## Kết quả theo topic",
                "| Topic | GT bước | Đúng | Thừa | Step accuracy |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for topic, stats in by_topic.items():
            lines.append(
                f"| {topic} | {stats['gt_steps']} | {stats['correct_steps']} | "
                f"{stats['extra_steps']} | {_format_pct(stats['step_accuracy'])} |"
            )

    lines.extend(
        [
            "",
            "## Danh sách bước sai",
            "| Lần | Ảnh | Bước GT | Ground truth (chuẩn hóa) | Dự đoán (chuẩn hóa) | Lý do |",
            "| ---: | --- | ---: | --- | --- | --- |",
        ]
    )
    has_wrong = False
    for rr in runs:
        for im in rr["images"]:
            for wd in im["wrong_details"]:
                has_wrong = True
                gt_disp = wd["gt_latex"].replace("|", r"\|")
                pred_disp = wd["pred_latex"].replace("|", r"\|")
                lines.append(
                    f"| {rr['run']} | {wd['image']} | {wd['step_no']} | "
                    f"`{gt_disp}` | `{pred_disp}` | {wd['reason']} |"
                )
    if not has_wrong:
        lines.append("| - | - | - | - | - | Không có bước sai |")

    lines.extend(["", "## Quy tắc chuẩn hóa đang áp dụng"])
    for rule in rules:
        lines.append(f"- {rule}")
    lines.append("")
    return "\n".join(lines)


def _find_pred_file(preds_dir: Path, image_name: str, run_idx: int) -> Path | None:
    """Tìm file dự đoán theo tên ảnh đầy đủ hoặc stem."""
    candidates = [
        preds_dir / f"{image_name}_run{run_idx}.json",
        preds_dir / f"{Path(image_name).stem}_run{run_idx}.json",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _detect_runs(preds_dir: Path, images: list[str]) -> list[int]:
    """Tự động phát hiện các chỉ số run có trong thư mục preds_dir."""
    run_nums: set[int] = set()
    pattern = re.compile(r"_run(\d+)\.json$")
    for p in preds_dir.glob("*.json"):
        m = pattern.search(p.name)
        if m:
            run_nums.add(int(m.group(1)))
    return sorted(run_nums) if run_nums else [1]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Kiểm tra ground truth và đánh giá OCR Giải tích 1."
    )
    parser.add_argument("--validate", action="store_true", help="Kiểm tra file ground truth CSV.")
    parser.add_argument("--gt", required=True, help="Đường dẫn file ground_truth.csv.")
    parser.add_argument("--images", help="Thư mục chứa ảnh bài giải.")
    parser.add_argument("--split", choices=["dev", "test"], help="Tập cần đánh giá.")
    parser.add_argument("--repeat", type=int, default=None, help="Số lần lặp mỗi ảnh.")
    parser.add_argument("--out", help="Thư mục xuất báo cáo.")
    parser.add_argument("--problems", help="File problems_calculus.json (tùy chọn).")
    parser.add_argument("--from-preds", help="Thư mục chứa JSON dự đoán có sẵn (không gọi API).")
    parser.add_argument("--mock", action="store_true", help="Bật OCR_MOCK=1 khi chạy pipeline.")
    parser.add_argument(
        "--enhance",
        action="store_true",
        dest="enhance",
        help="Bật enhance ảnh trước khi gửi Vision LLM.",
    )
    parser.add_argument(
        "--no-enhance",
        action="store_false",
        dest="enhance",
        help="Gửi ảnh gốc (đã xoay đúng hướng EXIF) thay vì ảnh đã enhance (mặc định).",
    )
    parser.set_defaults(enhance=False)
    return parser


def main() -> None:
    """Điểm vào CLI cho python -m src.ocr.eval_ocr."""
    parser = _build_parser()
    args = parser.parse_args()

    gt_path = Path(args.gt)
    problems_path = Path(args.problems) if args.problems else None

    if args.validate:
        if not args.images:
            parser.error("--validate yêu cầu --images.")
        errors = validate_gt_csv(gt_path, Path(args.images), problems_path=problems_path)
        if errors:
            for err in errors:
                print(f"LOI: {err}")
            sys.exit(1)
        print("OK: ground truth hop le.")
        return

    if not args.split or not args.out:
        parser.error("Cần --split và --out khi chấm điểm.")

    gt_by_image = _load_gt_by_image(gt_path, args.split)
    if not gt_by_image:
        print(f"Khong co anh nao thuoc split '{args.split}' trong {gt_path}", file=sys.stderr)
        sys.exit(1)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    problem_topics = _load_problem_topics(problems_path)

    preds_by_run: dict[int, dict[str, dict[str, Any] | None]] = {}

    if args.from_preds:
        preds_dir = Path(args.from_preds)
        run_indices = (
            list(range(1, args.repeat + 1))
            if args.repeat
            else _detect_runs(preds_dir, list(gt_by_image.keys()))
        )
        for run_idx in run_indices:
            preds_by_run[run_idx] = {}
            for image_name in gt_by_image:
                pred_file = _find_pred_file(preds_dir, image_name, run_idx)
                if pred_file is None:
                    preds_by_run[run_idx][image_name] = None
                else:
                    try:
                        preds_by_run[run_idx][image_name] = json.loads(
                            pred_file.read_text(encoding="utf-8")
                        )
                    except (json.JSONDecodeError, OSError):
                        preds_by_run[run_idx][image_name] = {
                            "steps": [],
                            "final_answer_latex": "",
                            "error_flags": ["llm_invalid_json"],
                        }
    else:
        if not args.images:
            parser.error("Chấm trực tiếp yêu cầu --images.")
        if args.mock:
            os.environ["OCR_MOCK"] = "1"
        images_dir = Path(args.images)
        repeat_n = args.repeat or 1
        preds_out_dir = out_dir / "preds"
        preds_out_dir.mkdir(parents=True, exist_ok=True)

        for run_idx in range(1, repeat_n + 1):
            preds_by_run[run_idx] = {}
            for image_name in sorted(gt_by_image.keys()):
                result = extract_solution(
                    str(images_dir / image_name),
                    "calculus",
                    enhance=args.enhance,
                )
                preds_by_run[run_idx][image_name] = result
                pred_path = preds_out_dir / f"{image_name}_run{run_idx}.json"
                pred_path.write_text(
                    json.dumps(result, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

    eval_data = score_all(
        gt_by_image,
        preds_by_run,
        conventions_path=DEFAULT_CONVENTIONS_PATH,
        problem_topics=problem_topics if problem_topics else None,
    )

    ocr_mock = os.getenv("OCR_MOCK", "0").strip()
    ocr_model = "mock" if ocr_mock == "1" else (os.getenv("OCR_MODEL", "").strip() or DEFAULT_MODEL)
    prompt_version = os.getenv("PROMPT_VERSION", "").strip() or PROMPT_VERSION
    meta = {
        "ocr_model": ocr_model,
        "ocr_mock": ocr_mock,
        "prompt_version": prompt_version,
        "split": args.split,
        "repeat": len(preds_by_run),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    report_md = render_report_markdown(eval_data, meta)
    (out_dir / "report.md").write_text(report_md, encoding="utf-8")
    (out_dir / "results.json").write_text(
        json.dumps({"meta": meta, **eval_data}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Da xuat bao cao tai {out_dir / 'report.md'} (step accuracy: {_format_pct(eval_data['summary']['avg_step_accuracy'])})")


if __name__ == "__main__":
    main()
