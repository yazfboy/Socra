# Gói 1 – Ngân hàng đề Toán, Rubric & Ca kiểm thử (Socra – HKT)

Thư mục bàn giao: `data/problems/` (nhánh `feat/goi-1-problems`).

## Danh sách file bàn giao

| File | Nội dung |
|---|---|
| `problems_calculus.json` | 8 đề Giải tích 1 (`CALC_01` – `CALC_08`): giới hạn (dạng $0/0$, lượng giác, $1^\infty$), đạo hàm (tích, hàm hợp), tích phân (từng phần, đổi biến, suy rộng) |
| `problems_algebra.json` | 8 đề Đại số (`ALG_01` – `ALG_08`): định thức cấp 3, ma trận nghịch đảo, hạng ma trận, hệ phương trình tuyến tính (Cramer/Kronecker–Capelli, khử Gauss), không gian vectơ (độc lập tuyến tính, cơ sở không gian nghiệm, tọa độ theo cơ sở) |
| `edge_cases.json` | 36 ca cố tình sai & ca biên cho Gói 2 (`test_sympy_judge.py`) và Gói 4 (`sanitizer.py`, `engine.py`) |

## Cách đọc dữ liệu (Python – dành cho Gói 2, 3, 4)

```python
import json

with open("data/problems/problems_calculus.json", encoding="utf-8") as f:
    calculus_problems = json.load(f)["problems"]

with open("data/problems/problems_algebra.json", encoding="utf-8") as f:
    algebra_problems = json.load(f)["problems"]

with open("data/problems/edge_cases.json", encoding="utf-8") as f:
    edge_cases = json.load(f)["cases"]
```

## Cấu trúc chuẩn mỗi đề (`problems_*.json`)

Tất cả các trường bắt buộc theo đặc tả Gói 1 đều đầy đủ 100%:

- `problem_id`: Mã đề (`CALC_01`..`CALC_08`, `ALG_01`..`ALG_08`).
- `subject`: `"calculus"` hoặc `"algebra"`.
- `topic`: `"limit"`, `"derivative"`, `"integral"`, `"determinant"`, `"matrix"`, `"rank"`, `"linear_system"`, `"vector_space"`.
- `prompt_latex`: Đề bài chuẩn LaTeX hiển thị trên Streamlit UI.
- `expected_answer_latex`: **Chỉ chứa biểu thức LaTeX toán học thuần túy** (không kèm tiền tố `f'(x) =`, `\det(A) =` hay chữ giải thích) để `parse_latex_safe` của Gói 2 đọc trực tiếp. Nếu UI cần hiển thị đầy đủ ký hiệu có thể dùng trường phụ `display_answer_latex`.
- `expected_answer_sympy` & `sympy_spec`: Cú pháp SymPy chuẩn để đối chiếu và tự tính lại đáp án.
- `check_type`: Kiểu chấm cho `verify_answer(student_latex, expected_latex, subject, check_type)`:
  - `"limit"`, `"value"`, `"definite_integral"`, `"derivative"`: rút gọn hiệu `simplify(student - expected) == 0` (chấp nhận số thập phân tương đương như `0.5 == 1/2`).
  - `"antiderivative"`: kiểm tra `simplify(diff(student, x) - integrand) == 0` (bỏ qua hằng số `C`).
  - `"matrix"`: so sánh từng phần tử ma trận.
  - `"vector"`, `"tuple_values"`: so sánh bộ có thứ tự.
  - `"condition"`: so sánh điều kiện tham số (`Eq`, `Ne`, tập hợp `ℝ \ {2}`).
  - `"nullspace_basis"`: kiểm tra đúng số chiều, hệ độc lập tuyến tính và thỏa `A * v = 0` (chấp nhận mọi cơ sở tương đương).
- `solution_steps_latex`: Các bước giải mẫu phục vụ Tầng 1 và đối chiếu OCR (Gói 3).
- `rubric`: Thang điểm `[0, 2]`, gồm `tier1_question`, mô tả mức `score_2`, `score_1`, `score_0` và danh sách `keywords`.
- `variant_templates`: Mẫu biến thể Tầng 2 & Tầng 3:
  - Placeholder tham số viết dạng `[[a]]` để không xung đột với dấu `{}` của LaTeX.
  - `params` + `constraints` (viết bằng `Ne`, `Gt`, `Eq` của SymPy) được thiết kế để tỉ lệ mẫu ngẫu nhiên hợp lệ đạt **> 92%** (vượt mục tiêu ≥ 80% của Gói 2).
  - Bám sát kịch bản Demo Chung kết: **Phụ lục A** (`ALG_04`) và **Phụ lục B** (`CALC_01`).
