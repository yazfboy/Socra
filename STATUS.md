# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase
- **Gói 1 (Ngân hàng đề Toán, Rubric & Ca kiểm thử):** Đã xong (merge `main`, `4e27ef1`).
- **Gói 2 (Trọng tài Toán SymPy & Bộ sinh biến thể):** Đã xong (merge `main`, `75e63e8`).
- **Gói 3 (Pipeline OCR chữ viết tay & đánh giá `eval_ocr`):** Đã xong (merge `main`, `81280dd`).
- **Gói 4 (Backend Core: Schemas, SQLite 5 bảng, Sanitizer, Scoring, Engine 3 tầng & ML CSV Export):** Đã xong (merge `main`, `2ee139c`).
- **Gói 5 (Web App Streamlit: Luồng Sinh viên & Dashboard Giảng viên):** Đã xong (merge `main`, `9529b88`).
- **Gói 5.2 (Nâng cấp UI/UX theo mẫu Figma LMS):** Đã xong (merge `main`, `308cfb6`).
- **Gói 6 (Đánh giá & ML hiệu chỉnh trọng số):** Đã xong (merge `main`, `fd89a03`).
- **Gói 6-QA (G6-04: Tích hợp API thật `.env`, QA E2E & Fix Bug P0):** Đã xong — PASS AC, 0 bug P0 (merge nhánh `feat/goi-6-qa-live-api` vào `main`, `7aae50a`).
- **Gói 6-DEMO (G6-06: Video Demo Full HD, Dữ liệu dự phòng & Nâng cấp Quản trị Giảng viên):** Đã xong — PASS AC, 0 bug (nhánh `feat/goi-6-demo-video`, sẵn sàng merge `main`).

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, Streamlit (`streamlit`), SymPy (`sympy`), OpenCV (`opencv-python`), Pillow, NumPy, Pandas, Scikit-learn (`scikit-learn`), Matplotlib (`matplotlib`), Google GenAI (`google-genai`), OpenAI (`openai`), Pydantic, SQLite3, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Chạy Web App (API Gemini thật theo `.env`):** `streamlit run src/ui/app.py` (URL `http://localhost:8501`).
- **Chạy Web App (Mock offline):** `$env:LLM_PROVIDER="mock"; streamlit run src/ui/app.py`
- **Dùng cơ sở dữ liệu riêng khi thử:** đặt thêm `$env:SOCRA_DB_PATH="đường_dẫn.db"` trước lệnh chạy.
- **Chạy Dashboard dự phòng Chung kết (8 SV, 2 đề bắt buộc, 7 phiên đủ 3 mức):** `$env:SOCRA_DB_PATH="docs/pitch/demo_backup.db"; streamlit run src/ui/app.py` (thêm `$env:LLM_PROVIDER="mock"` nếu chạy offline).
- **Chạy CLI demo E2E:** `python -m src.core.cli --demo --mock`
- **Chạy huấn luyện & đánh giá ML (Gói 6):** `python -m src.ml.train_eval --csv <đường_dẫn_csv> --out <thư_mục_xuất>` (CSV chuẩn 31 cột của `scripts/export_ml_csv.py` + `scenario_label`).
- **Chạy toàn bộ test (offline):** `python -m pytest tests/test_sympy_judge.py tests/test_ocr.py tests/test_core.py tests/test_ui.py tests/test_ml.py -v` (284/284 pass).

## 3. Bản đồ file/thư mục chính (toàn dự án)
- `data/problems/` — 16 đề gốc (`problems_calculus.json`, `problems_algebra.json`), 45 template biến thể Tầng 2/3, 39 ca biên (`edge_cases.json`).
- `data/handwritten_samples/` — Ảnh bài giải viết tay mẫu & `ground_truth.csv`.
- `src/schemas.py` & `src/gemini_keys.py` — Hợp đồng Pydantic chung (`calculus | algebra`, `Hieu | ChuaChac | ChuaHieu`) và bộ quản lý pool key Gemini (`GEMINI_API_KEY` / `GEMINI_API_KEYS`, xoay vòng khi `429`/quota/`503`, che secret).
- `src/sympy_judge/` — Gói 2: `safe_parser.py`, `judge.py`, `variant_gen.py`.
- `src/ocr/` — Gói 3: `preprocess.py`, `sympy_validator.py`, `ocr_pipeline.py`, `eval_ocr.py`.
- `src/core/` — Gói 4: `schema.sql`, `db.py`, `sanitizer.py`, `scoring.py`, `prompts.py`, `engine.py`, `cli.py`.
- `src/ui/` & `.streamlit/config.toml` — Gói 5: `app.py`, `api_client.py`, `styles.py`, `theme.css`, `pages/student_flow.py`, `pages/teacher_dashboard.py`, `README.md`.
- `src/ml/` — Gói 6: `train_eval.py`, `README.md`.
- `scripts/export_ml_csv.py` — Xuất log phiên ẩn danh từ SQLite ra CSV 31 cột cho Gói 6.
- `docs/pitch/` — Kịch bản thuyết minh `demo_voiceover_script.md` (video `Socra_Demo_Backup.mp4` và DB `demo_backup.db` lưu cục bộ, bị chặn bởi `.gitignore`).
- `tests/` — `test_sympy_judge.py`, `test_ocr.py`, `test_core.py`, `test_ui.py`, `test_ml.py`.

## 4. Thư viện & Quyết định kỹ thuật quan trọng (cộng dồn)
- **Tích hợp API thật & chịu lỗi (G6-04):** Chuẩn hóa model mặc định `gemini-3.5-flash-lite` cho cả Vision OCR (Gói 3, timeout `OCR_TIMEOUT_SECONDS=45s`) và LLM Grader (Gói 4, timeout `LLM_TIMEOUT_SECONDS=20s`, `max_output_tokens=1024`); hỗ trợ pool `GEMINI_API_KEYS` tự xoay vòng khi `429`/quota/`503`; che secret trong log & thông báo UI; chặn gọi trùng `submit_answer` khi `ready_to_finish=True`.
- **Kết quả QA API thật trên Web App (G6-04):** 0 bug P0; OCR thật `~2.2–6.0s`, LLM chấm rubric thật `~1.1–6.6s/lượt`, toàn phiên Demo `CALC_01` (OCR ảnh viết tay thật) và `ALG_04` (`EDGE_28` bật Tầng 3) hoàn tất trong `~29–98s` (đạt SLA `<= 10 phút`); vượt qua đủ ca biên ảnh mờ (`BLURRY_IMAGE`), prompt injection (`EDGE_36`–`EDGE_39` + ca mềm gửi thẳng LLM thật), `D_HocThuoc`, gọi trùng `submit_answer` và fallback khi rớt mạng.
- **Tách lớp UI chặt (`src/ui/api_client.py`) & thiết kế G5.2:** Trang Streamlit chỉ gọi `SocraApiClient`; nền trắng, xanh `#00629B`, chữ `#1C1D1F`; ẩn `subtopic`, template ghim và đáp án chuẩn khỏi sinh viên khi đang thi; khóa nộp quá 600s do server quyết định.
- **Quyền chủ động của Giảng viên (bổ sung G6-DEMO):** Giữ nguyên 5 bảng SQLite (di trú cột tự động tương thích ngược): (1) *Danh sách sinh viên* ghi danh lớp & tự nhận diện bên Luồng Sinh viên (không lọt PII ra CSV ML 31 cột), (2) *Câu hỏi bắt buộc* đánh dấu đề + ghim biến thể Tầng 2/3 & câu Tầng 1 tùy chỉnh được `SocraEngine` áp dụng tất định, (3) *Chốt điểm cuối* lưu mức/điểm `0..10`/nhận xét của giảng viên mà vẫn giữ nguyên bản điểm AI đề xuất.
- **An toàn & Xác minh:** Parser SymPy không `eval`/`exec` (`< 1.5s`); Sanitizer chặn prompt injection & ẩn danh PII; phát hiện `EDGE_28` kích hoạt Tầng 3.
- **Pipeline ML & Bảo mật Git:** Group CV theo `student_code_hash`, không tự ghi đè `src/core/scoring.py`; `.gitignore` chặn `.env`, DB (`*.db`, `docs/pitch/*.db`), video (`docs/pitch/*.mp4`), upload và dữ liệu phiên cục bộ khỏi GitHub.
- **Gói tài nguyên Demo Chung kết (G6-06):** Video dự phòng Full HD `1920×1080` (`30fps`, H.264/MP4, `01:57`, `8.33 MB`) ghi trực tiếp từ Web App + Gemini API thật (Mở màn, Thêm SV & Ghim câu hỏi bắt buộc, `ALG_04` Hiểu vs `EDGE_28` bật Tầng 3, `CALC_01` Vision OCR thật + bẫy L'Hôpital, Kiểm toán & Chốt điểm cuối), đồng bộ mốc giây với `docs/pitch/demo_voiceover_script.md` và `docs/pitch/demo_backup.db` (8 SV, 2 đề bắt buộc, 7 phiên đủ 3 mức, 3 phiên đã chốt điểm, ảnh OCR đường dẫn tương đối).

## 5. Mock tạm / Nợ kỹ thuật / Điểm lệch `PLAN.md`
- `PLAN.md` chưa lưu trong repo gốc; đối chiếu theo đặc tả Manager từng Phase và `STATUS.md`.
- Giao diện G5.2 mới nghiệm thu E2E (API thật & Mock) trên Chromium/Edge; chưa kiểm trên Firefox/Safari; `theme.css` bám `data-testid` nội bộ của Streamlit (đã kiểm bản 1.68.0).
- Trọng số trong `src/core/scoring.py` giữ nguyên cấu hình đặt tay Gói 4 cho đến khi có dữ liệu thí điểm sinh viên thật đủ lớn để chốt hiệu chỉnh từ Gói 6.
- ALG_04: sai lập luận Tầng 2 (`RIGHT_ANSWER_WRONG_REASONING`) nhưng đúng Tầng 3 vẫn có thể xếp `Hieu` (0.79) theo công thức Baseline Gói 4.
