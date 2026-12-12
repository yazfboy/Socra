# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase
- **Gói 1 (Ngân hàng đề Toán, Rubric & Ca kiểm thử):** Đã xong (merge `main`, `4e27ef1`).
- **Gói 2 (Trọng tài Toán SymPy & Bộ sinh biến thể):** Đã xong (merge `main`, `75e63e8`).
- **Gói 3 (Pipeline OCR chữ viết tay & đánh giá `eval_ocr`):** Đã xong (merge `main`, `81280dd`).
- **Gói 4 (Backend Core: Schemas, SQLite 5 bảng, Sanitizer, Scoring, Engine 3 tầng & ML CSV Export):** Đã xong (merge `main`, `2ee139c`).
- **Gói 5 (Web App Streamlit: Luồng Sinh viên & Dashboard Giảng viên):** Đã xong — PASS AC (merge nhánh `feat/goi-5-ui` vào `main`).
- **Gói 5.2 (Nâng cấp UI/UX theo mẫu Figma LMS):** Đã xong — PASS AC trên nhánh `feat/goi-5-ui-redesign` (đã push `origin`, chờ Manager duyệt & merge `main`).
- **Gói 6 (Đánh giá & ML hiệu chỉnh trọng số):** Chưa làm.

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, Streamlit (`streamlit`), SymPy (`sympy`), OpenCV (`opencv-python`), Pillow, Pandas, Google GenAI (`google-genai`), OpenAI (`openai`), Pydantic, SQLite3, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Chạy Web App (Mock offline):** `$env:LLM_PROVIDER="mock"; streamlit run src/ui/app.py` (URL `http://localhost:8501`).
- **Dùng cơ sở dữ liệu riêng khi thử:** đặt thêm `$env:SOCRA_DB_PATH="đường_dẫn.db"` trước lệnh chạy.
- **Chạy toàn bộ test:** `python -m pytest tests/test_ui.py tests/test_sympy_judge.py tests/test_ocr.py tests/test_core.py -v` (264/264 pass).
- **Chạy CLI demo E2E:** `python -m src.core.cli --demo --mock`

## 3. Bản đồ file/thư mục chính (toàn dự án)
- `data/problems/` — 16 đề gốc (`problems_calculus.json`, `problems_algebra.json`), 45 template biến thể Tầng 2/3, 39 ca biên (`edge_cases.json`).
- `data/handwritten_samples/` — Ảnh bài giải viết tay mẫu & `ground_truth.csv`.
- `src/schemas.py` — Hợp đồng Pydantic chung (`subject: "calculus" | "algebra"`, 3 mức `Hieu | ChuaChac | ChuaHieu`).
- `src/sympy_judge/` — Gói 2: `safe_parser.py`, `judge.py`, `variant_gen.py`.
- `src/ocr/` — Gói 3: `preprocess.py`, `sympy_validator.py`, `ocr_pipeline.py`, `eval_ocr.py`.
- `src/core/` — Gói 4: `schema.sql`, `db.py`, `sanitizer.py`, `scoring.py`, `prompts.py`, `engine.py`, `cli.py`.
- `src/ui/` & `.streamlit/config.toml` — Gói 5: `app.py`, `api_client.py`, `styles.py` (câu chữ, biểu tượng, khối HTML), `theme.css` (toàn bộ CSS), `pages/student_flow.py`, `pages/teacher_dashboard.py`, `README.md`.
- `scripts/export_ml_csv.py` — Xuất log phiên ẩn danh từ SQLite ra CSV cho Gói 6.
- `tests/` — `test_sympy_judge.py`, `test_ocr.py`, `test_core.py`, `test_ui.py`.

## 4. Thư viện & Quyết định kỹ thuật quan trọng (cộng dồn)
- **Tách lớp UI chặt (`src/ui/api_client.py`):** Các trang Streamlit chỉ gọi `SocraApiClient`; không viết SQL, không gọi SymPy/LLM/OCR trực tiếp trong UI; hỗ trợ truyền kết quả OCR đã xác nhận qua `ocr_extractor` tránh gọi Vision API 2 lần.
- **Ngôn ngữ thiết kế (G5.2, theo mẫu Figma LMS):** nền trắng, xanh `#00629B`, chữ `#1C1D1F`, góc vuông. Nền xanh nhạt `#F1F9FC` là phần để đọc (đề bài), nền trắng là phần để nhập.
- **Màu và phông:** token nằm ở cả `src/ui/theme.css` và `.streamlit/config.toml`, đổi thì đổi cả hai. Chữ thường dùng `Montserrat` (Google Fonts, mất mạng thì về `Source Sans`); tiêu đề và đề bài dùng `Source Serif` có sẵn trong Streamlit.
- **Điều hướng:** vẫn là `st.sidebar` (test tìm nút chuyển vai ở đó), `theme.css` xếp nó thành thanh trên cùng.
- **Phiên vấn đáp:** đề gốc luôn hiển thị ở cả 3 tầng; đồng hồ chạy ở trình duyệt, còn khóa nộp khi quá 600s do phía server quyết định.
- **Phản hồi khi bấm nút:** vòng xoay chờ, lời nhắc và lỗi luôn đặt ngay trên hàng nút (`_feedback_slot`), vì đặt dưới nút sẽ khuất khỏi màn hình 768px. Trang kiểm tra ảnh không cho bắt đầu khi ô đáp án còn trống.
- **Không lộ đáp án khi đang thi:** màn hình sinh viên bỏ tên phương pháp giải (`subtopic`) và phần đáp án chuẩn trong nhận xét của máy chấm (`student_feedback`); giảng viên vẫn xem đủ.
- **Ba mức hiểu:** luôn có tên mức và biểu tượng ba cột đi kèm màu, không phân biệt chỉ bằng màu.
- **An toàn & Xác minh:** Parser SymPy không dùng `eval`/`exec` (`< 1.5s`, chặn `%` `EDGE_38`); Sanitizer chặn prompt injection (`EDGE_36`–`EDGE_39`) và ẩn danh PII; trọng tài phát hiện `EDGE_28` kích hoạt Tầng 3.

## 5. Mock tạm / Nợ kỹ thuật / Điểm lệch `PLAN.md`
- `PLAN.md` chưa lưu trong repo gốc; đối chiếu theo đặc tả Manager từng Phase và `STATUS.md`.
- Gói 5 không có mock tạm ở lớp UI; chế độ `LLM_PROVIDER=mock` của Gói 4 và fallback thiếu API key OCR đã kiểm chứng E2E trên trình duyệt (chạy API thật cần bổ sung key vào `.env`).
- **Bản Streamlit:** `requirements.txt` ghi `streamlit>=1.38.0` nhưng giao diện G5.2 mới kiểm trên 1.68.0, chưa thử bản cũ hơn.
- `theme.css` bám vào tên `data-testid` nội bộ của Streamlit: nâng bản Streamlit thì phải xem lại giao diện.
- G5.2 chưa kiểm với API key thật (đọc ảnh, chấm bằng Gemini/OpenAI) và chưa kiểm trên Firefox, Safari; đã nghiệm thu E2E bằng Mock trên Chromium (Playwright) & Microsoft Edge.
- ALG_04: sai lập luận ở Tầng 2 nhưng đúng Tầng 3 vẫn có thể được xếp "Hiểu" (79%) kèm cờ `RIGHT_ANSWER_WRONG_REASONING`. Đây là cách tính điểm của Gói 4, G5.2 không đổi.
