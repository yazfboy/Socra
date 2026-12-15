# PLAN — Socra Phase 7: Mở Rộng LMS, Phân Quyền, Đa Dạng Đề & Vòng Lặp Ôn Tập (FSRS)

## 1. Mục tiêu và phạm vi
- **Luồng chính:** Người dùng đăng nhập đúng vai trò (Giảng viên / Sinh viên) → Giảng viên tạo lớp, quản lý kho đề chung/riêng và giao bài đa định dạng (Trắc nghiệm, Đúng/Sai, Tự luận) → Sinh viên làm bài, hệ thống chọn lọc câu trọng tâm để vấn đáp 2–3 tầng bằng SymPy/LLM, lưu SQLite → Sinh viên mở không gian Ôn tập xem Bản đồ lỗ hổng (tách `0%` vs `Chưa đủ dữ liệu`), ôn giãn cách FSRS, xem Kho câu sai/Lịch sử và làm Bài kiểm tra tổng đối chiếu tiến bộ Trước/Sau → tải lại trang vẫn giữ đúng quyền và dữ liệu.
- **In-scope:**
  1. **LMS, Phân quyền & Đa dạng đề thi:** Đăng nhập SV/GV có mật khẩu băm + cô lập dữ liệu theo tài khoản; quản lý nhiều lớp học phần & ghi danh; tách Kho đề dùng chung (16 đề Gói 1) vs Kho đề riêng theo lớp (GV tạo đề mới trên UI); bài kiểm tra kết hợp Trắc nghiệm (MCQ), Đúng/Sai và Tự luận (LaTeX/OCR) kèm bộ chọn lọc câu trọng tâm để vấn đáp (giữ phiên ≤ 10 phút).
  2. **Vòng lặp ôn tập sau kiểm tra:** Bản đồ lỗ hổng theo chuyên đề (`topic`) phân biệt rạch ròi `0%` với `Chưa đủ dữ liệu`; lịch ôn giãn cách FSRS (4 mức nhớ `Quên/Khó/Tốt/Dễ` + ngày thi mục tiêu); Kho câu sai & Lịch sử làm bài hợp nhất; Bài kiểm tra tổng theo môn chấm phía backend & đối chiếu Trước/Sau (chỉ mở khi có ≥ 2 mốc đo hợp lệ).
- **Out-of-scope:** Không đổi stack sang Next.js/Supabase; không sửa đổi nội dung bộ đề gốc `data/problems/problems_*.json` hay phá hợp đồng `src/sympy_judge/`, `src/ocr/`, `src/ml/`; không sửa các file pitch trong `docs/pitch/`; không commit `.env`, file `.db`, `.mp4`, hay dữ liệu nội bộ lên GitHub.

## 2. Ràng buộc
- **Stack & Hạ tầng:** Thuần Python 3.12+ **Streamlit + SQLite3 + SymPy + Gemini API** (hỗ trợ chạy offline 100% với `LLM_PROVIDER=mock` và dùng DB riêng qua `SOCRA_DB_PATH`). Không thêm dependency nặng gây xung đột `requirements.txt`.
- **Giao diện chung:** Giữ nguyên nhận diện **Figma LMS light mode** (`#00629B`, nền trắng, chữ `#1C1D1F`, công thức LaTeX sắc nét, không nền tối/neon AI slop); các file UI chỉ gọi qua `src/ui/api_client.py` (không viết SQL/LLM/SymPy trực tiếp trong giao diện).
- **Bảo mật & Công bằng đánh giá:** Mật khẩu băm có salt (`pbkdf2_hmac`/`scrypt`); SV chỉ truy cập lớp/phiên/lịch sử của chính mình; không lộ đáp án chuẩn, rubric hay `subtopic` cho SV khi đang làm bài; không gửi PII hay mật khẩu lên Gemini API; giữ nguyên quy tắc `0%` ≠ `Chưa đủ dữ liệu` (không đưa ca chưa làm/`parse_error` vào mẫu số).
- **Hồi quy bắt buộc:** Không làm hỏng 280/280 unit test hiện có và 2 kịch bản Demo cốt lõi (`ALG_04` `EDGE_28` bật Tầng 3, `CALC_01` OCR + xác nhận + vấn đáp, Dashboard GV chốt điểm cuối).

## 3. Bản đồ phase
- **Mốc 0 (Baseline QA):** `phase-qa` xác minh toàn bộ 280 test và luồng ứng dụng hiện tại trước khi sửa code.
- **Mốc thông luồng (Phase 7.1 — Tuần tự):**

| Mã | Mục tiêu & Kết quả Demo | Phụ thuộc | Vùng sửa (Chủ sở hữu) | AC đo được & AC-Reg |
|---|---|---|---|---|
| **7.1** | **Nền LMS, Phân quyền & Schema SQLite:** Đăng nhập SV/GV thật (kèm nút điền nhanh tài khoản demo), quản lý lớp/ghi danh, mở rộng `schema.sql` đủ bảng cho đa dạng đề & vòng lặp FSRS, giữ nguyên phiên sau reload. | Mốc 0 | `src/core/schema.sql`, `src/core/db.py`, `src/core/auth.py`, `src/schemas.py`, `src/ui/api_client.py`, `src/ui/app.py`, `tests/test_auth_lms.py` (Coder-1) | **AC1:** Đăng nhập đúng vai trò (sai mật khẩu từ chối, SV không truy cập trang/dữ liệu GV hay SV khác). **AC2:** GV tạo lớp & ghi danh SV; SV đăng nhập thấy đúng lớp, làm xong `ALG_04` tải lại trang vẫn giữ phiên & dữ liệu trong SQLite. **AC-Reg:** 280 test cũ pass 100%; luồng `ALG_04`/`CALC_01` cũ không hỏng. |

- **Mở song song ngay sau khi QA xác nhận Phase 7.1 `PASS AC`:**

| Mã | Mục tiêu & Kết quả Demo | Phụ thuộc | Vùng sửa (Chủ sở hữu) | AC đo được & AC-Reg |
|---|---|---|---|---|
| **7.2A** | **Đa dạng đề thi, Kho đề chung/riêng & Chọn lọc vấn đáp:** Bài thi kết hợp Trắc nghiệm + Đúng/Sai + Tự luận; chọn lọc tối đa 3 tiêu chí để vấn đáp câu trọng tâm qua `SocraEngine`; GV tạo đề mới & tách Kho đề chung vs Kho đề lớp. | 7.1 (`PASS AC`) | `src/core/exam_engine.py`, `data/problems/objective_questions.json`, `src/ui/pages/exam_flow.py`, `src/ui/pages/teacher_dashboard.py` (tab Lớp & Kho đề), `tests/test_lms_exams.py` (Coder-2A) | **AC1:** Có ≥ 16 câu Trắc nghiệm + Đúng/Sai (đủ Giải tích 1 & Đại số) không lộ đáp án khi đang thi. **AC2:** Nộp bài hỗn hợp chấm tự động phần khách quan, chọn lọc đúng câu trọng tâm đưa vào vấn đáp 2–3 tầng và lưu SQLite. **AC3:** GV tạo đề riêng cho lớp, SV khác lớp không thấy. **AC-Reg:** Luồng đơn lẻ `ALG_04`/`CALC_01` & tab Chốt điểm cuối GV không hỏng. |
| **7.2B** | **Vòng lặp ôn tập sau kiểm tra (Mastery Gap Map + FSRS + Kho câu sai + Kiểm tra tổng Trước/Sau):** Tính mức hiểu theo chuyên đề, lập lịch FSRS 4 mức nhớ, xem kho câu sai & lịch sử, làm bài kiểm tra tổng đối chiếu Trước/Sau. | 7.1 (`PASS AC`) | `src/core/learning_loop.py`, `src/ui/pages/learning_hub.py`, `tests/test_learning_loop.py` (Coder-2B) | **AC1:** Bản đồ lỗ hổng phân biệt chính xác `0%` với `Chưa đủ dữ liệu` (ca chưa làm/`parse_error` không vào mẫu số). **AC2:** FSRS chỉ tạo thẻ cho chuyên đề có dữ liệu hợp lệ, bấm 4 mức nhớ cập nhật lịch & bền vững qua reload. **AC3:** Kho câu sai & Lịch sử chỉ hiển thị dữ liệu của đúng SV đang đăng nhập. **AC4:** Kiểm tra tổng chấm phía server; đối chiếu Trước/Sau chỉ hiện khi ≥ 2 mốc hợp lệ. **AC-Reg:** 0 ảnh hưởng tới `scoring.py` và `engine.py`. |

- **Điểm tích hợp & Chốt Goal (Phase 7.3 — Tuần tự):**

| Mã | Mục tiêu & Kết quả Demo | Phụ thuộc | Vùng sửa (Chủ sở hữu) | AC đo được & AC-Reg |
|---|---|---|---|---|
| **7.3** | **Tích hợp toàn hệ thống, đồng bộ UI Figma LMS & Nghiệm thu cuối:** Gắn hoàn chỉnh 7.2A + 7.2B vào điều hướng chung `app.py`/`api_client.py`/`theme.css`, kiểm tra tương tác chéo (làm bài đa dạng 7.2A → cập nhật ngay lỗ hổng/FSRS/kho câu sai ở 7.2B), cập nhật `STATUS.md`. | 7.2A & 7.2B (`PASS AC`) | `src/ui/app.py`, `src/ui/api_client.py`, `src/ui/theme.css`, `src/ui/styles.py`, `STATUS.md` (Coder-3) | **AC1:** Luồng liên hoàn E2E trên trình duyệt thật (GV tạo lớp/đề → SV đăng nhập làm bài đa dạng + vấn đáp chọn lọc → mở Ôn tập thấy lỗ hổng, chấm FSRS, làm kiểm tra tổng 2 lượt thấy Trước/Sau → GV xem kết quả & chốt điểm) chạy mượt, đúng chuẩn light mode `#00629B`. **AC2:** Toàn bộ test cũ + mới (`pytest`) pass 100%, 0 lỗi console/traceback. **AC-Reg:** Bảo toàn nguyên vẹn `docs/pitch/*`, `data/problems/problems_*.json`, và 2 kịch bản Demo `ALG_04` / `CALC_01`. |
