# STATUS — Socra (Nhóm HKT)

## 1. Trạng thái các Phase & Phiên Subagent thực
- **Gói 1–6 & Phase 7 (LMS, Phân quyền RBAC, Đa dạng đề & Vòng lặp FSRS):** **HOÀN TẤT — PASS AC 100%** (nhánh `main` commit `1def717`, `315/315` pytest pass, E2E trình duyệt thật 0 lỗi console/traceback).
  - Phase 7 subagents: Baseline QA (`6554c9fb` PASS) → 7.1 (`f9fee1a0`→`34eca5bd` PASS) → 7.2A (`45b6ca6f`→`0b881934` FAIL→`45c06cc4` PASS) → 7.2B (`e9c86652`→`0cde326c` PASS) → 7.3 E2E (`e6207b71`→`d5a588a4` PASS).
- **Đồng bộ Tài liệu Chung kết sau Phase 7 (`PITCH-P7`):** **HOÀN TẤT — 3/3 CỔNG ĐỒNG LOẠT PASS AC (Vòng 3)** trên cùng bản đóng băng cuối (`0` sửa code lõi `src/`/`data/problems/`/`tests/`, `315/315` pytest pass).
  - **Coder** (`phase-coder`, `7a17fcef`, `Pitch & Report Author`): thực hiện 3 vòng L1 → L2 → L3.
  - **Vòng 1:** Cổng 1 QA Kỹ thuật (`9505d8e5`, `FAIL`: vỡ Bảng ML do `\|`, lộ backtick trên `.docx`) · Cổng 2 AI Slop (`6a65fc5a`, `FAIL`: ảnh Phase 7 dọc dài, 6/11 slide dày chữ, 40 bullet đậm/13 `---`, tốc độ script) · Cổng 3 Khán giả/BGK (`60f8b48c`, `FAIL`: `8.0/8.3/8.0`, 4 `[BLOCKER]`).
  - **Vòng 2:** Cổng 1 QA Kỹ thuật (`6c5d553a`, **`PASS AC`**) · Cổng 2 AI Slop (`fc13df4d`, `FAIL`: 0 nặng, còn 2 `[TRUNG BÌNH]` câu >60 từ & 6 nhãn SVG `<12px`/căn Slide 6) · Cổng 3 Khán giả/BGK (`654a7e8f`, **`PASS AC`**, `9.0/9.4/9.2`).
  - **Vòng 3 (Chốt cuối đồng bộ 10/10 SHA-256):** Cổng 1 QA Kỹ thuật (`b308280b`, **`PASS AC`**: 11/11 slide 0 lỗi console/overflow, 0 `net::ERR_ABORTED`, `01:57`, 6/6 mốc tự dừng + `seeked`, Bảng ML 4 cột sạch, 0 backtick/Markdown thô, `315/315` pytest) · Cổng 2 AI Slop (`217bbfd8`, **`PASS AC`**: 0 nặng, 0 trung bình, 0 câu >55 từ, 129/129 SVG `<text> ≥ 12.0px`, 3 khung Slide 6 thẳng hàng, 11/11 footer HTML=PPTX) · Cổng 3 Khán giả/BGK (`6d7f42b8`, **`PASS AC`**: **`9.3 / 9.5 / 9.4`**, 0 `[BLOCKER]`, `1.402` từ / `600s`, max `153.8 wpm`, 16 Q&A `≤ 30s`).

  - **Rút gọn & Chuẩn hóa hồ sơ thi (7 phút + Báo cáo XeLaTeX ĐHBK–SoICT 26 trang):** Báo cáo XeLaTeX ĐHBK–SoICT 26 trang (`d37f269c`→`30928658` FAIL header tr.2→`3c76483f` **`PASS AC`**, 23/23 Mục lục khớp trang, 25/25 trang nội dung đồng bộ header/footer, 15 hình, 9 bảng xám nhạt, 6 công thức LaTeX, 12 TLTK, 19/19 font nhúng, 0 tràn lề); Slide 12 trang chuẩn nhịp Dark↔Light + Video Demo trung tâm Slide 8 & Script đúng `07:00` (`d666c05a`→`d2584ef8` **`PASS AC`**, 25–57 từ nội dung/slide, 10/10 ảnh méo `0.00%`, MP4 nhúng byte-for-byte, `967` từ / `420s` / max `148.0 wpm`, 17 Q&A `≤ 30s`).
- **G7-HOTFIX (Chống trùng Element Key, Double-submit guard & Upload câu hỏi `.json`/`.csv`):** **HOÀN TẤT — `322/322` pytest pass & Chromium E2E 0 lỗi console.**
  - Sửa triệt để `StreamlitDuplicateElementKey` ở `teacher_dashboard.py` (`_render_turns`/`_render_turn` giữ tiền tố CSS `sc_turn_`/`sc_read_turn_`), `student_flow.py` (`sc_step_{safe_number}_{idx}` + nhãn expander khi trùng tầng), `exam_flow.py` (`ef_hist_{sid}_{t_no}_{idx}` + chống trùng key item đề thi), `learning_hub.py` (chống trùng key câu hỏi & đặt key bảng).
  - Thêm khóa theo `session_id` + `DuplicateTurnError` ở `api_client.py` (`submit_answer(..., expected_tier=...)`) và đồng bộ tự phục hồi từ SQLite khi sinh viên bấm đúp nút gửi.
  - Bổ sung khung **Tải câu hỏi hàng loạt (`.json`/`.csv`)** ngay đầu tab `Kho đề & Bài thi` (giữ nguyên form nhập tay, nút tắt trên màn hình chính GV, 2 nút tải file mẫu `.json`/`.csv` UTF-8-BOM, validate từng dòng & công thức SymPy, chọn nạp **Kho chung** / **Kho riêng theo lớp**, RBAC chặn SV `PermissionError`).

## 2. Stack & Lệnh chạy
- **Stack:** Python 3.12+, Streamlit, SQLite3 (16 bảng), SymPy, OpenCV, Pillow, NumPy, Pandas, Scikit-learn, Matplotlib, Google GenAI, OpenAI, Pydantic, Pytest.
- **Cài đặt:** `python -m pip install -r requirements.txt`
- **Chạy Web App (Gemini API thật theo `.env`):** `streamlit run src/ui/app.py` (`http://localhost:8501`).
- **Chạy Demo Phase 7 offline (Mock + DB riêng an toàn):** `$env:LLM_PROVIDER="mock"; $env:SOCRA_DB_PATH="$env:TEMP\socra_demo.db"; streamlit run src/ui/app.py` (tài khoản điền nhanh: GV `gv_demo`, SV `sv_an`, SV `sv_minh` / `Socra@2026`).
- **Chạy Dashboard dự phòng Chung kết:** `$env:SOCRA_DB_PATH="data/demo_backup.db"; streamlit run src/ui/app.py`
- **Chạy toàn bộ bộ test tự động (offline):** `$env:LLM_PROVIDER="mock"; $env:SOCRA_DB_PATH="$env:TEMP\socra_test.db"; python -m pytest -v` (`322/322` pass: SymPy 208, OCR 31, Core 19, UI 23, ML 10, Auth/LMS 9, Exams 10, Learning Loop 9, Phase 7 E2E 3).
- **Chạy CLI & ML (Gói 4/6):** `python -m src.core.cli --demo --mock` | `python -m src.ml.train_eval --csv <csv> --out <dir>`

## 3. Bản đồ file/thư mục chính
- `PLAN.md` & `STATUS.md` — Bản đồ 3 phase và trạng thái kiểm chứng toàn dự án.
- `data/problems/` — 16 đề gốc bảo toàn nguyên vẹn (`problems_calculus.json`, `problems_algebra.json`), 39 ca biên (`edge_cases.json`), và **mới (7.2A):** `objective_questions.json` (24 câu MCQ + Đúng/Sai đủ 2 môn).
- `src/schemas.py` & `src/gemini_keys.py` — Hợp đồng Pydantic chung (mở rộng Auth/Class) & xoay vòng `GEMINI_API_KEYS`.
- `src/sympy_judge/`, `src/ocr/`, `src/ml/` — Trọng tài SymPy (10 `check_type`), OCR viết tay (`95%` trên `n=100`), huấn luyện ML (`train_eval.py`) — bảo toàn nguyên vẹn.
- `src/core/` — `schema.sql` (16 bảng + migrate an toàn DB cũ), `db.py`, `sanitizer.py`, `scoring.py`, `prompts.py`, `engine.py`, `cli.py`, và **mới (Phase 7):** `auth.py` (PBKDF2 + token phiên + RBAC), `exam_engine.py` (thi hỗn hợp + kho chung/riêng + chọn lọc 3 tiêu chí), `learning_loop.py` (Bản đồ lỗ hổng + FSRS-4.5 + Kho câu sai/Lịch sử + Kiểm tra tổng Trước/Sau).
- `src/ui/` — `app.py` (đăng nhập + 3 không gian SV + bảo vệ vai trò GV), `api_client.py` (cầu nối duy nhất + lazy facade `exams`/`learning`), `styles.py`, `theme.css` (Figma LMS light mode `#00629B`), `pages/student_flow.py`, `pages/teacher_dashboard.py` (5 tab gồm Lớp & Kho đề), và **mới (Phase 7):** `pages/exam_flow.py`, `pages/learning_hub.py`.
- `docs/pitch/` — Đã dọn gọn còn đúng **4 file chính thức** mang đi thi (đều thuộc `.gitignore` nhị phân): `BaoCao_DuAn_Socra_HKT.pdf` (26 trang A4 biên dịch XeLaTeX chuẩn ĐHBK–SoICT, 15 hình, 9 bảng, 6 phương trình LaTeX, 12 TLTK), `Socra_Pitch_Script_7min.docx` (đúng `07:00` khớp 12 slide tính cả video `01:57` + 17 Q&A), `Socra_Demo_Backup.mp4` (`01:57`), `Socra_Pitch_Deck.pptx` (12 slide cấu trúc Dark↔Light 25–57 từ/slide, nhúng sẵn MP4 trung tâm tại Slide 8 kèm 3 mốc dừng). DB dự phòng offline ở `data/demo_backup.db` (gitignored).
- `tests/` — `test_sympy_judge.py`, `test_ocr.py`, `test_core.py`, `test_ui.py`, `test_ml.py`, và **mới (Phase 7):** `test_auth_lms.py`, `test_lms_exams.py`, `test_learning_loop.py`, `test_phase7_e2e.py`.

## 4. Quyết định kỹ thuật & Số liệu kiểm chứng chuẩn
- **Bảo mật & Phân quyền LMS (7.1):** Mật khẩu băm `PBKDF2-HMAC-SHA256` (`200_000` vòng, salt ngẫu nhiên 16 byte/tài khoản, `hmac.compare_digest`); bảng `auth_sessions` chỉ lưu SHA-256 `token_hash` (TTL 24h, thu hồi khi đăng xuất + xóa sạch `query_params`); cô lập chặt dữ liệu SV/GV và giữa các lớp (`scope='shared'` vs `scope='class'`).
- **Đa dạng đề & Chọn lọc vấn đáp (7.2A):** 24 câu MCQ + Đúng/Sai chuẩn LaTeX, ẩn sạch đáp án/rubric/`subtopic` khi đang thi; tự suy diễn SymPy an toàn trên đủ 10 `check_type` cho đề tự luận riêng; chọn lọc tối đa 2 câu trọng tâm theo 3 tiêu chí (`MANDATORY_TEACHER`, `OBJECTIVE_WEAK_TOPIC`, `HIGH_RISK_OR_WRONG_ESSAY`) giữ SLA ≤ 10 phút.
- **Vòng lặp ôn tập FSRS (7.2B):** Tổng hợp 3 nguồn không đếm trùng (`evaluations`, `exam_item_responses`, `comprehensive_tests`); bảo toàn bất biến `0%` ≠ `Chưa đủ dữ liệu` (câu bỏ trống/`parse_error` có `is_valid_evidence=0`, không vào mẫu số); FSRS-4.5 4 mức nhớ (`Quên/Khó/Tốt/Dễ`) chỉ tạo thẻ khi có dữ liệu hợp lệ và kẹp lịch theo ngày thi mục tiêu; Kiểm tra tổng chấm 100% server-side, chỉ mở Trước/Sau khi ≥ 2 mốc hợp lệ.
- **Số liệu kiểm chứng Gói 1–6 giữ nguyên đồng bộ:** Vision OCR `95%` (`n=100`); `315/315` pytest (mốc Gói 1–7, `322/322` sau G7-HOTFIX); ML mô phỏng (`n=48`, `StratifiedGroupKFold(5)`): nghi oan nặng `0.0%`, nhạy Chưa hiểu `91.7%`, bắt `D_HocThuoc` `83.3%`, ROC-AUC `0.985`.
- **Kiến trúc & Bảo mật Git:** Toàn bộ `src/ui/` (trừ `api_client.py`) có 0 import trực tiếp `src.core`/`sqlite3`/`sympy`; `.gitignore` chặn `.env`, `*.db`, `data/sessions_*.csv`, `docs/pitch/ml_report/`, `docs/pitch/report_assets/`, `docs/pitch/*.mp4`, `docs/pitch/*.docx`, `docs/pitch/*.pdf`, `docs/pitch/*.pptx`.

## 5. Mock tạm / Nợ kỹ thuật / Giới hạn còn lại
- Các lượt QA Phase 7 và 5 ảnh chụp Phase 7 (`fig_p7_*.png`, có nhãn `Máy chấm: Mock` góc trên phải, đã công bố minh bạch trong Báo cáo, Slide 6 và Q&A Câu 16) chạy trên backend thật (SQLite 16 bảng, PBKDF2/RBAC, SymPy, FSRS-4.5) với `LLM_PROVIDER=mock`; chạy thật với Gemini API chỉ cần tắt cờ `mock`.
- Giao diện LMS light mode (`#00629B`) nghiệm thu E2E trên Chromium (Playwright), chưa kiểm tra Firefox/Safari; `theme.css` bám `data-testid` của Streamlit (`1.68.0`).
- Trọng số chấm điểm trong `src/core/scoring.py` giữ nguyên Baseline Gói 4 (báo cáo ML `n=48` mô phỏng chỉ xuất JSON tham khảo) cho đến khi có dữ liệu thí điểm lớp học thật.
- Lỗi cũ ở Slide Video (`net::ERR_ABORTED` khi chuyển slide nhanh & hiển thị `1:56` vs `01:57`) đã được sửa dứt điểm ở `PITCH-P7` (`preload="none"` + `poster` + làm tròn `01:57` + `seeked`).
