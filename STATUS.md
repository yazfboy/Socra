# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase
- **Gói 1 (Ngân hàng đề Toán, Rubric & Ca kiểm thử):** Đã xong (đã merge `main`, commit `4e27ef1`).
- **Gói 3 (Pipeline OCR chữ viết tay & đánh giá `eval_ocr`):** Đã xong (đã merge `main`, commit `0a7a7f9`).
- **Gói 2 (Trọng tài Toán SymPy & Bộ sinh biến thể):** Đã xong — PASS AC (merge nhánh `feat/goi-2-sympy` vào `main`).
- **Gói 4 (Lõi hệ thống: Schemas, SQLite 5 bảng, Sanitizer, Scoring, Engine 3 tầng & CSV ML Export):** Đã hoàn thành trên nhánh `feat/goi-4-core` (thư mục `F:\socra\goi-4`).
- **Gói 5+ (UI Streamlit & Đánh giá/ML):** Chưa làm.

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, SymPy (`sympy`), OpenCV (`opencv-python-headless`), Pillow, Google GenAI (`google-genai`), Pydantic, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Test Gói 2 (SymPy Judge):** `python -m pytest tests/test_sympy_judge.py -v` (208/208 pass).
- **Test Gói 3 (OCR):** `python -m pytest tests/ocr -v` (44/44 pass).
- **Chạy OCR mock:** `python -m src.ocr.ocr_pipeline tests/ocr/samples/calculus/calc_01_test.jpg --subject calculus --mock`

## 3. Bản đồ file/thư mục chính (toàn dự án)
- `data/problems/` — Ngân hàng 16 đề gốc (`problems_calculus.json`, `problems_algebra.json`), 45 template biến thể Tầng 2/3, 39 ca biên (`edge_cases.json`).
- `src/sympy_judge/` — Module Pure Python Gói 2:
  - `safe_parser.py` (`parse_latex_safe`), `judge.py` (`verify_answer`), `variant_gen.py` (`generate_variant`, `instantiate_template`), `README.md`.
- `src/ocr/` — Module OCR chữ viết tay Gói 3 (`preprocess.py`, `llm_client.py`, `ocr_pipeline.py`, `eval_ocr.py`, `latex_conventions.md`).
- `tests/test_sympy_judge.py` — Bộ kiểm thử tự động Gói 2 (208 tests).
- `tests/ocr/` — Bộ kiểm thử và mẫu ảnh/ground truth Gói 3 (44 tests).
- `requirements.txt`, `.env.example` — Khai báo phụ thuộc và cấu hình mẫu.

## 4. Thư viện & Quyết định kỹ thuật quan trọng (cộng dồn)
- **Dependency gốc:** `opencv-python-headless`, `numpy`, `Pillow`, `python-dotenv`, `google-genai`, `httpx`, `pydantic`, `pytest`, `sympy`.
- **Parser LaTeX an toàn (`safe_parser.py`):** Tự viết recursive-descent thuần Python sang SymPy, cấm tuyệt đối `eval`/`exec`, chặn comment `%` trước khi parse (`EDGE_38`), whitelist chặt `\text{DNE}`, giới hạn độ sâu/số mũ và timeout `< 1.5s`.
- **Trọng tài SymPy (`judge.py`):** Offline 100%, không gọi LLM; hỗ trợ đủ 10 `check_type` (`limit`, `derivative`, `definite_integral`, `antiderivative` bỏ qua `+ C`, `value`, `condition` so sánh tập nghiệm thực tương đương, `matrix`, `vector`, `tuple_values`, `nullspace_basis` kiểm tra cùng hạng & cùng không gian sinh).
- **Bộ sinh biến thể (`variant_gen.py`):** Lọc `constraints` và rút gọn `answer_template_sympy` qua AST evaluator thuần Python (không dùng `eval`/`exec`), xử lý an toàn `Rational(b, a)` (`CALC_05_V3`) và template cố định `params: {}`.
- **OCR (`src/ocr/`):** Quy ước LaTeX tại `src/ocr/latex_conventions.md`; `final_answer_latex` không kèm tiền tố vế trái để nối thẳng vào `parse_latex_safe`.

## 5. Mock tạm / Nợ kỹ thuật / Điểm lệch `PLAN.md`
- `PLAN.md` chưa được đưa vào repo gốc (`main`); hợp đồng Gói 2 đối chiếu trực tiếp từ đặc tả Manager và `data/problems/README.md`.
- Gói 2 không có mock tạm và không phát sinh lỗi `[NGOÀI AC]` sau phiên QA.
- Các bước tiếp theo ở Gói 4: xây `sanitizer.py` chặn prompt injection tầng LLM (dùng 4 ca `EDGE_36`–`EDGE_39` và `EDGE_28` `right_answer_wrong_reasoning`), nối `src/ocr` + `src/sympy_judge` vào engine vấn đáp 3 tầng.
