# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase & Phiên Subagent thực (Phase 7)
- **Gói 1–6, G6-QA, G6-DEMO, G6-PITCH, G6-REPORT:** Đã xong — PASS AC (nền nhánh `feat/goi-6-pitch-deck`, commit `6dfe39a`, `284/284` test nền).
- **Phase 7 — Mở rộng LMS, Phân quyền, Đa dạng đề & Vòng lặp ôn tập FSRS:** **HOÀN TẤT — PASS AC 100%** (`315/315` pytest pass, E2E trình duyệt thật 0 lỗi console/traceback).
  - **Bước 0 Baseline QA** (`phase-qa`, `6554c9fb`): **PASS AC** (`284/284`, Streamlit OK, khóa SHA-256 `problems_*.json` & `docs/pitch/`).
  - **Phase 7.1 — Nền LMS, Auth & Schema 16 bảng:** `phase-coder` (`f9fee1a0`) → `phase-qa` (`34eca5bd`) **PASS AC** (`293/293` + E2E Playwright đăng nhập, cô lập SV/GV, tạo lớp/ghi danh, `ALG_04` bền vững sau reload).
  - **Phase 7.2A — Đa dạng đề, Kho chung/riêng & Chọn lọc vấn đáp 3 tiêu chí:** `phase-coder` (`45b6ca6f`) → `phase-qa` L1 (`0b881934`) `FAIL` (2 lỗi: `_derive_safe_sympy_expr` + rò rỉ `scope='class'` ở `list_problems`) → sửa L2 (`45b6ca6f`) → `phase-qa` L2 (`45c06cc4`) **PASS AC** (15/15 ca đủ 10 `check_type`, cô lập chặt `scope='class'`, `54/54` pass).
  - **Phase 7.2B — Vòng lặp ôn tập (Mastery Gap Map + FSRS + Kho câu sai + Kiểm tra tổng Trước/Sau):** `phase-coder` (`e9c86652`) → `phase-qa` (`0cde326c`) **PASS AC** (`44/44` + 4 ca biên, 0 sửa `scoring.py`/`engine.py`).
  - **Phase 7.3 — Tích hợp toàn hệ thống & Nghiệm thu cuối:** `phase-coder` (`e6207b71`) → `phase-qa` cuối (`d5a588a4`) **PASS AC** (`315/315` pytest + E2E trình duyệt thật liên hoàn GV→SV1→FSRS reload→Trước/Sau→cô lập SV2→GV chốt điểm + hồi quy `ALG_04`/`CALC_01`).

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, Streamlit, SQLite3 (16 bảng), SymPy, OpenCV, Pillow, NumPy, Pandas, Scikit-learn, Matplotlib, Google GenAI, OpenAI, Pydantic, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Chạy Web App (Gemini API thật theo `.env`):** `streamlit run src/ui/app.py` (`http://localhost:8501`).
- **Chạy Demo Phase 7 offline (Mock + DB riêng an toàn):** `$env:LLM_PROVIDER="mock"; $env:SOCRA_DB_PATH="$env:TEMP\socra_demo.db"; streamlit run src/ui/app.py` (tài khoản điền nhanh: GV `gv_demo`, SV `sv_an`, SV `sv_minh` / `Socra@2026`).
- **Chạy Dashboard dự phòng Chung kết:** `$env:SOCRA_DB_PATH="docs/pitch/demo_backup.db"; streamlit run src/ui/app.py`
- **Chạy toàn bộ bộ test tự động (offline):** `$env:LLM_PROVIDER="mock"; $env:SOCRA_DB_PATH="$env:TEMP\socra_test.db"; python -m pytest -v` (`315/315` pass: SymPy 208, OCR 31, Core 19, UI 16, ML 10, Auth/LMS 9, Exams 10, Learning Loop 9, Phase 7 E2E 3).
- **Chạy CLI & ML (Gói 4/6):** `python -m src.core.cli --demo --mock` | `python -m src.ml.train_eval --csv <csv> --out <dir>`

## 3. Bản đồ file/thư mục chính
- `PLAN.md` & `STATUS.md` — Bản đồ 3 phase và trạng thái kiểm chứng toàn dự án.
- `data/problems/` — 16 đề gốc bảo toàn nguyên vẹn (`problems_calculus.json`, `problems_algebra.json`), 39 ca biên (`edge_cases.json`), và **mới (7.2A):** `objective_questions.json` (24 câu MCQ + Đúng/Sai đủ 2 môn).
- `src/schemas.py` & `src/gemini_keys.py` — Hợp đồng Pydantic chung (mở rộng Auth/Class) & xoay vòng `GEMINI_API_KEYS`.
- `src/sympy_judge/`, `src/ocr/`, `src/ml/` — Trọng tài SymPy (10 `check_type`), OCR viết tay (`95%` trên `n=100`), huấn luyện ML (`train_eval.py`) — bảo toàn nguyên vẹn.
- `src/core/` — `schema.sql` (16 bảng + migrate an toàn DB cũ), `db.py`, `sanitizer.py`, `scoring.py`, `prompts.py`, `engine.py`, `cli.py`, và **mới (Phase 7):** `auth.py` (PBKDF2 + token phiên + RBAC), `exam_engine.py` (thi hỗn hợp + kho chung/riêng + chọn lọc 3 tiêu chí), `learning_loop.py` (Bản đồ lỗ hổng + FSRS-4.5 + Kho câu sai/Lịch sử + Kiểm tra tổng Trước/Sau).
- `src/ui/` — `app.py` (đăng nhập + 3 không gian SV + bảo vệ vai trò GV), `api_client.py` (cầu nối duy nhất + lazy facade `exams`/`learning`), `styles.py`, `theme.css` (Figma LMS light mode `#00629B`), `pages/student_flow.py`, `pages/teacher_dashboard.py` (5 tab gồm Lớp & Kho đề), và **mới (Phase 7):** `pages/exam_flow.py`, `pages/learning_hub.py`.
- `docs/pitch/` — Toàn bộ slide, script, báo cáo `.docx/.pdf/.html/.md`, video, DB backup giữ nguyên vẹn.
- `tests/` — `test_sympy_judge.py`, `test_ocr.py`, `test_core.py`, `test_ui.py`, `test_ml.py`, và **mới (Phase 7):** `test_auth_lms.py`, `test_lms_exams.py`, `test_learning_loop.py`, `test_phase7_e2e.py`.

## 4. Quyết định kỹ thuật & Số liệu kiểm chứng chuẩn
- **Bảo mật & Phân quyền LMS (7.1):** Mật khẩu băm `PBKDF2-HMAC-SHA256` (`200_000` vòng, salt ngẫu nhiên 16 byte/tài khoản, `hmac.compare_digest`); bảng `auth_sessions` chỉ lưu SHA-256 `token_hash` (TTL 24h, thu hồi khi đăng xuất + xóa sạch `query_params`); cô lập chặt dữ liệu SV/GV và giữa các lớp (`scope='shared'` vs `scope='class'`).
- **Đa dạng đề & Chọn lọc vấn đáp (7.2A):** 24 câu MCQ + Đúng/Sai chuẩn LaTeX, ẩn sạch đáp án/rubric/`subtopic` khi đang thi; tự suy diễn SymPy an toàn trên đủ 10 `check_type` cho đề tự luận riêng; chọn lọc tối đa 2 câu trọng tâm theo 3 tiêu chí (`MANDATORY_TEACHER`, `OBJECTIVE_WEAK_TOPIC`, `HIGH_RISK_OR_WRONG_ESSAY`) giữ SLA ≤ 10 phút.
- **Vòng lặp ôn tập FSRS (7.2B):** Tổng hợp 3 nguồn không đếm trùng (`evaluations`, `exam_item_responses`, `comprehensive_tests`); bảo toàn bất biến `0%` ≠ `Chưa đủ dữ liệu` (câu bỏ trống/`parse_error` có `is_valid_evidence=0`, không vào mẫu số); FSRS-4.5 4 mức nhớ (`Quên/Khó/Tốt/Dễ`) chỉ tạo thẻ khi có dữ liệu hợp lệ và kẹp lịch theo ngày thi mục tiêu; Kiểm tra tổng chấm 100% server-side, chỉ mở Trước/Sau khi ≥ 2 mốc hợp lệ.
- **Số liệu kiểm chứng Gói 1–6 giữ nguyên đồng bộ:** Vision OCR `95%` (`n=100`); `315/315` pytest pass; ML mô phỏng (`n=48`, `StratifiedGroupKFold(5)`): nghi oan nặng `0.0%`, nhạy Chưa hiểu `91.7%`, bắt `D_HocThuoc` `83.3%`, ROC-AUC `0.985`.
- **Kiến trúc & Bảo mật Git:** Toàn bộ `src/ui/` (trừ `api_client.py`) có 0 import trực tiếp `src.core`/`sqlite3`/`sympy`; `.gitignore` chặn `.env`, `*.db`, `data/sessions_*.csv`, `docs/pitch/ml_report/`, `docs/pitch/*.mp4`.

## 5. Mock tạm / Nợ kỹ thuật / Giới hạn còn lại
- Các lượt QA Phase 7 chạy offline với `LLM_PROVIDER=mock` và SQLite tạm cô lập (`SOCRA_DB_PATH`) để không đụng `.env`/DB gốc; khi chạy thật với Gemini API chỉ cần bỏ `LLM_PROVIDER=mock`.
- Giao diện LMS light mode (`#00629B`) mới nghiệm thu E2E trên Chromium (Playwright), chưa kiểm tra trên Firefox/Safari; `theme.css` bám `data-testid` của Streamlit (`1.68.0`).
- Trọng số chấm điểm trong `src/core/scoring.py` giữ nguyên Baseline Gói 4 cho đến khi có dữ liệu lớp học thật; bộ thay đổi Phase 7 hiện ở working tree (chưa commit/push theo nguyên tắc an toàn Git).
- `[NGOÀI AC]` (từ G6-REPORT trên `docs/pitch/Socra_Pitch_Deck.html` Slide 9): chuyển nhanh Slide 9 → 10 phát sinh 1 `net::ERR_ABORTED` range media và hiển thị `1:56` vs chân trang `01:57` (giữ nguyên `docs/pitch/` không sửa).
