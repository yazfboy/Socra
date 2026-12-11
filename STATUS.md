# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase
- **Gói 1 (Ngân hàng đề Toán, Rubric & Ca kiểm thử):** Đã xong (merge `main`, `4e27ef1`).
- **Gói 2 (Trọng tài Toán SymPy & Bộ sinh biến thể):** Đã xong (merge `main`, `75e63e8`).
- **Gói 3 (Pipeline OCR chữ viết tay & đánh giá `eval_ocr`):** Đã xong (merge `main`, `81280dd`).
- **Gói 4 (Backend Core: Schemas, SQLite 5 bảng, Sanitizer, Scoring, Engine 3 tầng & ML CSV Export):** Đã xong (merge `main`, `2ee139c`).
- **Gói 5 (Web App Streamlit: Luồng Sinh viên & Dashboard Giảng viên):** Đã xong — PASS AC (merge nhánh `feat/goi-5-ui` vào `main`).
- **Gói 6 (Đánh giá & ML hiệu chỉnh trọng số):** Chưa làm.

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, Streamlit (`streamlit`), SymPy (`sympy`), OpenCV (`opencv-python`), Pillow, Pandas, Google GenAI (`google-genai`), OpenAI (`openai`), Pydantic, SQLite3, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Chạy Web App (Mock offline):** `$env:LLM_PROVIDER="mock"; streamlit run src/ui/app.py` (URL `http://localhost:8501`).
- **Chạy toàn bộ test:** `python -m pytest tests/test_ui.py tests/test_sympy_judge.py tests/test_ocr.py tests/test_core.py -v` (257/257 pass).
- **Chạy CLI demo E2E:** `python -m src.core.cli --demo --mock`

## 3. Bản đồ file/thư mục chính (toàn dự án)
- `data/problems/` — 16 đề gốc (`problems_calculus.json`, `problems_algebra.json`), 45 template biến thể Tầng 2/3, 39 ca biên (`edge_cases.json`).
- `data/handwritten_samples/` — Ảnh bài giải viết tay mẫu & `ground_truth.csv`.
- `src/schemas.py` — Hợp đồng Pydantic chung (`subject: "calculus" | "algebra"`, 3 mức `Hieu | ChuaChac | ChuaHieu`).
- `src/sympy_judge/` — Gói 2: `safe_parser.py`, `judge.py`, `variant_gen.py`.
- `src/ocr/` — Gói 3: `preprocess.py`, `sympy_validator.py`, `ocr_pipeline.py`, `eval_ocr.py`.
- `src/core/` — Gói 4: `schema.sql`, `db.py`, `sanitizer.py`, `scoring.py`, `prompts.py`, `engine.py`, `cli.py`.
- `src/ui/` & `.streamlit/config.toml` — Gói 5: `app.py`, `api_client.py`, `styles.py`, `pages/student_flow.py`, `pages/teacher_dashboard.py`, `README.md`.
- `scripts/export_ml_csv.py` — Xuất log phiên ẩn danh từ SQLite ra CSV cho Gói 6.
- `tests/` — `test_sympy_judge.py`, `test_ocr.py`, `test_core.py`, `test_ui.py`.

## 4. Thư viện & Quyết định kỹ thuật quan trọng (cộng dồn)
- **Tách lớp UI chặt (`src/ui/api_client.py`):** Các trang Streamlit chỉ gọi `SocraApiClient`; không viết SQL, không gọi SymPy/LLM/OCR trực tiếp trong UI; hỗ trợ truyền kết quả OCR đã xác nhận qua `ocr_extractor` tránh gọi Vision API 2 lần.
- **UI/UX học thuật light mode:** Nền sáng `#F8FAFC` / thẻ trắng / navy `#1E3A5F`, font tiếng Việt (`Source Serif 4` + `Be Vietnam Pro`), SVG icons thay emoji, bộ đếm ngược SLA 600s (`st.iframe` + khóa phía server), luôn ghim đề gốc xuyên suốt Tầng 1–3.
- **An toàn & Xác minh:** Parser SymPy không dùng `eval`/`exec` (`< 1.5s`, chặn `%` `EDGE_38`); Sanitizer chặn prompt injection (`EDGE_36`–`EDGE_39`) và ẩn danh PII; trọng tài phát hiện `EDGE_28` kích hoạt Tầng 3.

## 5. Mock tạm / Nợ kỹ thuật / Điểm lệch `PLAN.md`
- `PLAN.md` chưa lưu trong repo gốc; đối chiếu theo đặc tả Manager từng Phase và `STATUS.md`.
- Gói 5 không có mock tạm ở lớp UI; chế độ `LLM_PROVIDER=mock` của Gói 4 và fallback thiếu API key OCR đã kiểm chứng E2E trên trình duyệt (chạy API thật cần bổ sung key vào `.env`).
- Đã xử lý triệt để cả 2 lỗi `[NGOÀI AC]` từ QA Gói 5 (bố cục bộ lọc 2 hàng + KPI đồng đều ở ~1024px và thay `use_container_width` / `components.v1.html` hết cảnh báo deprecation Streamlit 1.68).
