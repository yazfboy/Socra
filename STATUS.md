# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase
- **Gói 1 (Ngân hàng đề Toán, Rubric & Ca kiểm thử):** Đã xong (merge `main`, `4e27ef1`).
- **Gói 2 (Trọng tài Toán SymPy & Bộ sinh biến thể):** Đã xong (merge `main`, `75e63e8`).
- **Gói 3 (Pipeline OCR chữ viết tay & đánh giá `eval_ocr`):** Đã xong (merge `main`, `81280dd`).
- **Gói 4 (Backend Core: Schemas, SQLite 5 bảng, Sanitizer, Scoring, Engine 3 tầng & ML CSV Export):** Đã xong (merge `main`, `2ee139c`).
- **Gói 5 (Web App Streamlit: Luồng Sinh viên & Dashboard Giảng viên):** Đã xong (merge `main`, `9529b88`).
- **Gói 5.2 (Nâng cấp UI/UX theo mẫu Figma LMS):** Đã xong (merge `main`, `308cfb6`).
- **Gói 6 (Đánh giá & ML hiệu chỉnh trọng số):** Đã xong — PASS AC (merge nhánh `feat/goi-6-ml` vào `main`).

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, Streamlit (`streamlit`), SymPy (`sympy`), OpenCV (`opencv-python`), Pillow, NumPy, Pandas, Scikit-learn (`scikit-learn`), Matplotlib (`matplotlib`), Google GenAI (`google-genai`), OpenAI (`openai`), Pydantic, SQLite3, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Chạy Web App (Mock offline):** `$env:LLM_PROVIDER="mock"; streamlit run src/ui/app.py` (URL `http://localhost:8501`).
- **Dùng cơ sở dữ liệu riêng khi thử:** đặt thêm `$env:SOCRA_DB_PATH="đường_dẫn.db"` trước lệnh chạy.
- **Chạy CLI demo E2E:** `python -m src.core.cli --demo --mock`
- **Chạy huấn luyện & đánh giá ML (Gói 6):** `python -m src.ml.train_eval --csv <đường_dẫn_csv> --out <thư_mục_xuất>` (CSV theo chuẩn 31 cột của `scripts/export_ml_csv.py` kèm cột `scenario_label`).
- **Chạy toàn bộ test:** `python -m pytest tests/test_ml.py tests/test_ui.py tests/test_core.py tests/test_sympy_judge.py tests/test_ocr.py -v`

## 3. Bản đồ file/thư mục chính (toàn dự án)
- `data/problems/` — 16 đề gốc (`problems_calculus.json`, `problems_algebra.json`), 45 template biến thể Tầng 2/3, 39 ca biên (`edge_cases.json`).
- `data/handwritten_samples/` — Ảnh bài giải viết tay mẫu & `ground_truth.csv`.
- `src/schemas.py` — Hợp đồng Pydantic chung (`subject: "calculus" | "algebra"`, 3 mức `Hieu | ChuaChac | ChuaHieu`).
- `src/sympy_judge/` — Gói 2: `safe_parser.py`, `judge.py`, `variant_gen.py`.
- `src/ocr/` — Gói 3: `preprocess.py`, `sympy_validator.py`, `ocr_pipeline.py`, `eval_ocr.py`.
- `src/core/` — Gói 4: `schema.sql`, `db.py`, `sanitizer.py`, `scoring.py`, `prompts.py`, `engine.py`, `cli.py`.
- `src/ui/` & `.streamlit/config.toml` — Gói 5: `app.py`, `api_client.py`, `styles.py`, `theme.css`, `pages/student_flow.py`, `pages/teacher_dashboard.py`, `README.md`.
- `src/ml/` — Gói 6: `train_eval.py` (Logistic Regression, Group CV theo `student_code_hash`, chọn 2 ngưỡng 3 mức, so sánh Baseline vs ML, xuất báo cáo/JSON/biểu đồ), `README.md`.
- `scripts/export_ml_csv.py` — Xuất log phiên ẩn danh từ SQLite ra CSV 31 cột cho Gói 6.
- `tests/` — `test_sympy_judge.py`, `test_ocr.py`, `test_core.py`, `test_ui.py`, `test_ml.py`.

## 4. Thư viện & Quyết định kỹ thuật quan trọng (cộng dồn)
- **Tách lớp UI chặt (`src/ui/api_client.py`):** Trang Streamlit chỉ gọi `SocraApiClient`; không viết SQL hay gọi SymPy/LLM/OCR trực tiếp trong UI.
- **Thiết kế & màu/phông (G5.2):** nền trắng, xanh `#00629B`, chữ `#1C1D1F`, góc vuông; token đồng bộ giữa `src/ui/theme.css` và `.streamlit/config.toml`; 3 mức hiểu luôn đi kèm nhãn và biểu tượng.
- **Không lộ đáp án khi đang thi:** ẩn `subtopic` và đáp án chuẩn khỏi phản hồi sinh viên; đồng hồ chạy client, khóa nộp quá 600s do server quyết định.
- **An toàn & Xác minh:** Parser SymPy không dùng `eval`/`exec` (`< 1.5s`, chặn `%` `EDGE_38`); Sanitizer chặn prompt injection (`EDGE_36`–`EDGE_39`) và ẩn danh PII; phát hiện `EDGE_28` kích hoạt Tầng 3.
- **Pipeline ML không rò rỉ & không tự ghi đè lõi (`src/ml/train_eval.py`):** Cross-Validation chia tuyệt đối theo `student_code_hash` (`StratifiedGroupKFold`/`GroupKFold`), không dùng cột đầu ra Baseline làm đặc trưng; trọng số và 2 ngưỡng chỉ xuất ra JSON cấu hình đề xuất, không ghi đè `src/core/scoring.py`.
- **Bảo mật dữ liệu phiên trên Git:** `.gitignore` loại trừ toàn bộ CSV dữ liệu phiên và thư mục kết quả đánh giá cục bộ khỏi repo công khai; `tests/test_ml.py` tự tạo fixture trong `tmp_path`.

## 5. Mock tạm / Nợ kỹ thuật / Điểm lệch `PLAN.md`
- `PLAN.md` chưa lưu trong repo gốc; đối chiếu theo đặc tả Manager từng Phase và `STATUS.md`.
- Gói 5 chưa kiểm với API key thật (Vision OCR / Gemini / OpenAI) và chưa kiểm trên Firefox/Safari; đã nghiệm thu E2E bằng `LLM_PROVIDER=mock` trên Chromium & Edge.
- `theme.css` bám vào `data-testid` nội bộ của Streamlit (đã kiểm trên bản 1.68.0); cần rà lại khi nâng bản lớn Streamlit.
- Gói 6 đã hoàn thiện pipeline ML sẵn sàng nhận CSV gắn nhãn từ thí điểm sinh viên thật; trọng số trong `src/core/scoring.py` giữ nguyên cấu hình đặt tay của Gói 4 cho đến khi có dữ liệu thực tế đủ lớn để chốt hiệu chỉnh.
- ALG_04: sai lập luận Tầng 2 (`RIGHT_ANSWER_WRONG_REASONING`) nhưng đúng Tầng 3 vẫn có thể xếp `Hieu` (0.79) theo công thức Baseline Gói 4.
