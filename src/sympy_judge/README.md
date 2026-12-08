# Trọng tài Toán SymPy & Bộ sinh biến thể (`src/sympy_judge`)

Module Pure Python độc lập của **Gói 2** (không UI, không gọi LLM, không dùng `eval`/`exec`), cung cấp 3 chức năng lõi: phân tích an toàn chuỗi LaTeX sang SymPy, chấm tương đương toán học cho Giải tích 1 & Đại số, và sinh đề biến thể Tầng 2 / Tầng 3 từ ngân hàng đề Gói 1.

## Cài đặt

Từ thư mục gốc dự án:

```bash
python -m pip install -r requirements.txt
```

## 3 hàm chính

### 1. `parse_latex_safe(latex_str, timeout=1.4)` (`src/sympy_judge/safe_parser.py`)

Phân tích an toàn chuỗi LaTeX sang đối tượng SymPy (`Expr`, `Matrix`, `Tuple`, `Relational`, `Set`, `VectorBasis`, `MembershipCondition`, `DNE`, `oo`). Chặn trước comment LaTeX `%`, văn bản lạ trong `\text{...}`, chuỗi rỗng, ngoặc lệch và giới hạn thời gian < 1.5s.

```python
from src.sympy_judge import parse_latex_safe

res = parse_latex_safe(r"\frac{1}{2}\ln 2")
# {'status': 'ok', 'expr': log(2)/2, 'kind': 'expr', 'error': None, 'parse_time_ms': ...}

bad = parse_latex_safe(r"m \neq 2 % injection comment")
# {'status': 'parse_error', 'expr': None, 'kind': None, 'error': "LaTeX comments ('%') are not allowed", 'parse_time_ms': ...}
```

### 2. `verify_answer(student_latex, expected_latex, subject, check_type, timeout=1.4)` (`src/sympy_judge/judge.py`)

Chấm tương đương toán học cho cả `subject="calculus"` và `subject="algebra"` trên đầy đủ 10 `check_type`:
`limit`, `derivative`, `definite_integral`, `antiderivative`, `value`, `condition`, `matrix`, `vector`, `tuple_values`, `nullspace_basis`.

```python
from src.sympy_judge import verify_answer

verdict = verify_answer(
    student_latex=r"m \in \mathbb{R} \setminus \{2\}",
    expected_latex=r"m \neq 2",
    subject="algebra",
    check_type="condition",
)
# {'status': 'correct', 'detail': 'Conditions are logically equivalent', 'eval_time_ms': ...}
```

### 3. `generate_variant(problem_dict, tier=None, template_id=None, seed=None, max_attempts=50)` (`src/sympy_judge/variant_gen.py`)

Sinh một biến thể hợp lệ (hỗ trợ cả `tier=2`, `tier=3` và mẫu cố định `params: {}`), lọc ràng buộc `constraints` qua SymPy, thay placeholder `[[param]]` vào `prompt_template_latex` và tính rút gọn đáp án chuẩn LaTeX từ `answer_template_sympy`.

```python
import json
from src.sympy_judge import generate_variant

with open("data/problems/problems_calculus.json", encoding="utf-8") as f:
    problems = json.load(f)["problems"]

variant = generate_variant(problems[4], template_id="CALC_05_V3", seed=42)
# variant["prompt_latex"], variant["expected_answer_latex"], variant["check_type"], variant["params"], ...
```

## Chạy kiểm thử

```bash
python -m pytest tests/test_sympy_judge.py -v
```

Chạy kiểm thử hồi quy toàn bộ repo (Gói 2 + Gói 3):

```bash
python -m pytest tests/test_sympy_judge.py tests/ocr -v
```
