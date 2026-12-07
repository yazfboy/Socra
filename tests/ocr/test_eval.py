"""Unit test cho src.ocr.eval_ocr (không gọi API thật)."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.ocr.eval_ocr import (
    DEFAULT_CONVENTIONS_PATH,
    normalize_latex,
    score_all,
    score_image,
    validate_gt_csv,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load_grouped_gt(csv_path: Path, split: str = "dev") -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    with open(csv_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["split"] == split:
                grouped.setdefault(row["image"], []).append(row)
    return grouped


def _load_preds(preds_dir: Path, images: list[str]) -> dict[str, dict]:
    preds = {}
    for img in images:
        preds[img] = json.loads((preds_dir / f"{img}_run1.json").read_text(encoding="utf-8"))
    return preds


def test_perfect_predictions_score_100() -> None:
    """Dự đoán hoàn hảo (chỉ khác hình thức được phép) đạt 100%."""
    gt_by_image = _load_grouped_gt(FIXTURES_DIR / "gt_ok.csv", "dev")
    preds = _load_preds(FIXTURES_DIR / "preds_perfect", list(gt_by_image.keys()))
    res = score_all(gt_by_image, {1: preds}, conventions_path=DEFAULT_CONVENTIONS_PATH)
    assert res["summary"]["avg_step_accuracy"] == pytest.approx(1.0)
    assert res["summary"]["avg_final_match_rate"] == pytest.approx(1.0)
    assert res["summary"]["total_extra_steps_all_runs"] == 0
    assert res["runs"][0]["exact_match_images"] == 2


def test_formal_differences_still_match() -> None:
    """Khác nhau chỉ về hình thức (\\dfrac, khoảng trắng, \\left() vẫn khớp."""
    a = normalize_latex(r"\dfrac{1}{2} \left( x + 1 \right)", DEFAULT_CONVENTIONS_PATH)
    b = normalize_latex(r"\frac{1}{2}(x+1)", DEFAULT_CONVENTIONS_PATH)
    assert a == b


def test_merged_steps_both_wrong() -> None:
    """Hai bước ground truth bị gộp thành một bước dự đoán thì cả hai tính sai."""
    gt_rows = [
        {"image": "a.jpg", "problem_id": "P1", "split": "dev", "row_type": "step", "step_no": "1", "text": "", "latex": "u = a + 1"},
        {"image": "a.jpg", "problem_id": "P1", "split": "dev", "row_type": "step", "step_no": "2", "text": "", "latex": "du = da"},
    ]
    pred = {
        "steps": [
            {"step_no": 1, "text": "", "latex": "u = a + 1, du = da", "confidence": 0.9}
        ],
        "final_answer_latex": "",
        "error_flags": [],
    }
    res = score_image(gt_rows, pred, conventions_path=DEFAULT_CONVENTIONS_PATH)
    assert res["correct_steps"] == 0
    assert res["wrong_steps"] == 2
    assert res["step_accuracy"] == 0.0


def test_extra_step_counted_without_raising_score() -> None:
    """Bước dự đoán thừa được đếm vào extra_steps và không làm tăng điểm."""
    gt_rows = [
        {"image": "a.jpg", "problem_id": "P1", "split": "dev", "row_type": "step", "step_no": "1", "text": "", "latex": "y = 2a"},
    ]
    pred = {
        "steps": [
            {"step_no": 1, "text": "", "latex": "y = 2a", "confidence": 0.95},
            {"step_no": 2, "text": "", "latex": "y = 3a", "confidence": 0.8},
        ],
        "final_answer_latex": "",
        "error_flags": [],
    }
    res = score_image(gt_rows, pred, conventions_path=DEFAULT_CONVENTIONS_PATH)
    assert res["correct_steps"] == 1
    assert res["extra_steps"] == 1
    assert res["step_accuracy"] == pytest.approx(1.0)
    assert res["exact_match"] is False


def test_empty_or_invalid_json_prediction_scores_zero() -> None:
    """Dự đoán rỗng hoặc llm_invalid_json thì điểm 0, không crash."""
    gt_rows = [
        {"image": "a.jpg", "problem_id": "P1", "split": "dev", "row_type": "step", "step_no": "1", "text": "", "latex": "y = 2a"},
        {"image": "a.jpg", "problem_id": "P1", "split": "dev", "row_type": "final", "step_no": "", "text": "", "latex": "2a"},
    ]
    empty_pred = {"steps": [], "final_answer_latex": "", "error_flags": []}
    bad_pred = {"steps": [], "final_answer_latex": "", "error_flags": ["llm_invalid_json"]}

    for pred in (empty_pred, bad_pred, None):
        res = score_image(gt_rows, pred, conventions_path=DEFAULT_CONVENTIONS_PATH)
        assert res["step_accuracy"] == 0.0
        assert res["correct_steps"] == 0
        assert res["wrong_steps"] == 1
        assert res["final_match"] is False


def test_proposed_vs_approved_rules_in_fake_conventions(tmp_path: Path) -> None:
    """Quy tắc [ĐỀ XUẤT] không được áp dụng; quy tắc [ĐÃ DUYỆT] được áp dụng."""
    conv_proposed = tmp_path / "conv_proposed.md"
    conv_proposed.write_text(
        "# Test\n## Chuẩn hóa bổ sung\n- [ĐỀ XUẤT] Quy đổi \\leq thành \\le.\n",
        encoding="utf-8",
    )
    conv_approved = tmp_path / "conv_approved.md"
    conv_approved.write_text(
        "# Test\n## Chuẩn hóa bổ sung\n- [ĐÃ DUYỆT] Quy đổi \\leq thành \\le, \\geq thành \\ge, \\neq thành \\ne.\n",
        encoding="utf-8",
    )

    assert normalize_latex(r"a \leq b", conv_proposed) == r"a\leqb"
    assert normalize_latex(r"a \leq b", conv_approved) == r"a\leb"


def test_validate_ok_and_broken_gt() -> None:
    """--validate báo OK trên gt_ok.csv và bắt đủ lỗi trên gt_broken.csv."""
    ok_errors = validate_gt_csv(FIXTURES_DIR / "gt_ok.csv", FIXTURES_DIR)
    assert ok_errors == []

    broken_errors = validate_gt_csv(FIXTURES_DIR / "gt_broken.csv", FIXTURES_DIR)
    joined = "\n".join(broken_errors)
    assert "không tìm thấy file ảnh 'missing_img.jpg'" in joined
    assert "'split' không hợp lệ 'invalid_split'" in joined
    assert "'row_type' không hợp lệ 'bad_type'" in joined
    assert "trùng step_no=1" in joined
    assert "step_no không liên tục từ 1" in joined
    assert "có 2 dòng 'final'" in joined
    assert "nhiều hơn một giá trị split" in joined


def test_preds_flawed_exact_hand_calculated_scores() -> None:
    """Điểm trên preds_flawed khớp chính xác giá trị tính tay."""
    gt_by_image = _load_grouped_gt(FIXTURES_DIR / "gt_ok.csv", "dev")
    preds = _load_preds(FIXTURES_DIR / "preds_flawed", list(gt_by_image.keys()))
    res = score_all(gt_by_image, {1: preds}, conventions_path=DEFAULT_CONVENTIONS_PATH)

    # 2/4 bước đúng (0.5), 1/2 đáp án cuối đúng (0.5), 1 bước thừa, 0 ảnh đúng hoàn toàn
    assert res["summary"]["total_gt_steps_all_runs"] == 4
    assert res["summary"]["total_correct_steps_all_runs"] == 2
    assert res["summary"]["avg_step_accuracy"] == pytest.approx(0.5)
    assert res["summary"]["avg_final_match_rate"] == pytest.approx(0.5)
    assert res["summary"]["total_extra_steps_all_runs"] == 1
    assert res["summary"]["avg_exact_match_images"] == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("raw_input", "expected"),
    [
        # 1. Quy đổi \dfrac và \tfrac về \frac
        (r"\dfrac{a}{b} + \tfrac{c}{d}", r"\frac{a}{b}+\frac{c}{d}"),
        # 2. Bỏ \displaystyle, \limits, \nolimits
        (r"\displaystyle \lim\limits_{n \to \infty} \sum\nolimits_{k=1}^{n} a_k", r"\lim_{n\to\infty}\sum_{k=1}^na_k"),
        # 3. Bỏ ngoặc nhọn quanh đúng 1 ký tự hoặc đúng 1 lệnh LaTeX; giữ nguyên ^{-1}
        (r"a^{2} + x_{0} + b^{\infty} + c^{-1}", r"a^2+x_0+b^\infty+c^{-1}"),
        # 4. Bỏ \left, \right, \big/\Big/\bigg/\Bigg (kể cả l/r) và \left. / \right.
        (r"\left. F(x) \right|_{a}^{b} = \Big|_{a}^{b} + \bigl(x\bigr) + \Bigg[y\Bigg]", r"F(x)|_a^b=|_a^b+(x)+[y]"),
        # 5. Bỏ mọi khoảng trắng và lệnh khoảng cách \,, \;, \:, \!, \quad, \qquad, '\ '
        (r"a \, b \; c \: d \! e \quad f \qquad g, h", r"abcdefg,h"),
        (r"u = x,\ dv = e^{x}", r"u=x,dv=e^x"),
        # 6. Quy đổi \mathrm{d} -> d và \mathrm{e} -> e
        (r"\int \mathrm{e}^{u}\,\mathrm{d}u", r"\inte^udu"),
        # 7. Quy đổi \rightarrow -> \to
        (r"x \rightarrow a", r"x\toa"),
        # 8. Quy đổi \leq -> \le, \geq -> \ge, \neq -> \ne
        (r"a \leq b \geq c \neq d", r"a\leb\gec\ned"),
        # 9. Quy đổi \implies và \Longrightarrow -> \Rightarrow
        (r"A \implies B \Longrightarrow C", r"A\RightarrowB\RightarrowC"),
    ],
)
def test_each_approved_supplemental_rule(raw_input: str, expected: str) -> None:
    """Mỗi quy tắc [ĐÃ DUYỆT] trong mục Chuẩn hóa bổ sung có test riêng."""
    assert normalize_latex(raw_input, DEFAULT_CONVENTIONS_PATH) == expected


@pytest.mark.parametrize(
    ("expr_a", "expr_b"),
    [
        # 1. Dấu nhân \cdot so với viết liền
        (r"a \cdot b", r"ab"),
        # 2. Có ngoặc đối số so với không có
        (r"\sin x", r"\sin(x)"),
        # 3. Phân số hai tầng so với dấu gạch chéo
        (r"\frac{a}{b}", r"a/b"),
        # 4. Biểu thức tương đương toán học nhưng viết khác
        (r"\frac{x}{2}", r"\frac{1}{2}x"),
        # 5. Dạng thế cận khác loại
        (r"[F(x)]_{a}^{b}", r"F(x)|_{a}^{b}"),
    ],
)
def test_non_normalized_pairs_do_not_match(expr_a: str, expr_b: str) -> None:
    """Mỗi mục trong phần KHÔNG chuẩn hóa phải không khớp nhau sau chuẩn hóa."""
    assert normalize_latex(expr_a, DEFAULT_CONVENTIONS_PATH) != normalize_latex(
        expr_b, DEFAULT_CONVENTIONS_PATH
    )


def test_normalize_backslash_space_preserves_double_backslash() -> None:
    """Bỏ '\\ ' (backslash + space) nhưng không làm hỏng '\\\\'."""
    assert normalize_latex(r"u = x,\ dv = e^{x}", DEFAULT_CONVENTIONS_PATH) == r"u=x,dv=e^x"
    assert normalize_latex(r"a \\ b", DEFAULT_CONVENTIONS_PATH) == r"a\\b"


def test_cli_from_preds_writes_report_and_results(tmp_path: Path) -> None:
    """Chạy CLI --from-preds xuất report.md và results.json đầy đủ."""
    out_dir = tmp_path / "out_perfect"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.ocr.eval_ocr",
            "--from-preds",
            str(FIXTURES_DIR / "preds_perfect"),
            "--gt",
            str(FIXTURES_DIR / "gt_ok.csv"),
            "--split",
            "dev",
            "--out",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert (out_dir / "report.md").is_file()
    assert (out_dir / "results.json").is_file()
    data = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    assert data["summary"]["avg_step_accuracy"] == pytest.approx(1.0)
