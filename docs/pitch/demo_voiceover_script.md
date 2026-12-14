# Kịch Bản Lời Thoại Thuyết Minh Video Demo (Bản 2 Phút) — Socra (Nhóm HKT)

- **File video tương ứng:** `docs/pitch/Socra_Demo_Backup.mp4` (Full HD `1920×1080`, `30 fps`, H.264/MP4, thời lượng **`01:57`** / `116.95 giây`, `7.37 MB`)
- **Cơ sở dữ liệu dự phòng đồng bộ:** `docs/pitch/demo_backup.db` (7 phiên hoàn tất, đủ 3 mức `Hiểu / Chưa chắc / Chưa hiểu` trên cả 2 môn *Đại số tuyến tính* và *Giải tích 1*)
- **Nhịp đọc khuyến nghị:** Gọn, dứt khoát (~140–155 từ/phút); các đoạn gõ câu trả lời & chờ API đã tua nhanh mượt để Ban Giám Khảo tập trung hoàn toàn vào các điểm công nghệ lõi.

---

## Bảng Tóm Tắt Các Phân Đoạn

| Phân đoạn | Mốc thời gian | Thời lượng | Nội dung chính |
| --- | --- | --- | --- |
| **0. Mở màn** | `00:00 – 00:10` | 10s | Bìa mở đầu, giao diện LMS light mode, 2 vai trò Sinh viên / Giảng viên, trạng thái Gemini API thật & 16 bài |
| **1A. Đại số `ALG_04` — Hiểu thật** | `00:10 – 00:32` | 22s | `SV2024_An`: Nộp `m ≠ 2` + LaTeX preview → Tầng 1 (`2/2`) → Tầng 2 `ALG_04_V1` `(2, 8)` chuẩn → **Hiểu (100%)** |
| **1B. Đại số `ALG_04` — Ca `EDGE_28`** | `00:32 – 00:56` | 24s | `SV2024_Minh`: Đúng đáp số `(2, 8)` nhưng sai lập luận `det(A+2I)=det(A)+det(2I)` → Tự bật Tầng 3 → **Chưa hiểu (26.5%)** |
| **2. Giải tích 1 `CALC_01` + OCR** | `00:56 – 01:26` | 30s | `SV2024_Linh`: Ảnh viết tay thật → Gemini Vision OCR (`98%`) → Tầng 1 đúng → Tầng 2 mất dạng `0/0` → Tầng 3 → **Chưa chắc (65%)** |
| **3. Dashboard Giảng viên & Kết** | `01:26 – 01:57` | 31s | Tổng quan 7 phiên đủ 3 mức, lọc môn, kiểm toán minh chứng `EDGE_28` (Tầng 1–2–3 + SymPy) & tab `Ảnh và OCR` |

---

## Kịch Bản Chi Tiết Khớp Từng Mốc Giây

### Phần 0 — Mở màn & Giới thiệu (`00:00 – 00:10`)

- **`00:00 – 00:05`** *(Bìa mở đầu → Trang chủ Socra light mode chuẩn LMS, lướt logo & 2 vai Sinh viên / Giảng viên)*
  > "Xin chào Ban Giám Khảo. Đây là **Socra** — hệ thống vấn đáp toán ba tầng giúp kiểm chứng hiểu thật trong 10 phút, thiết kế sáng rõ chuẩn LMS với hai vai **Sinh viên** và **Giảng viên**."

- **`00:05 – 00:10`** *(Mở popover `Máy chấm: Gemini (gemini-3.5-flash-lite)`, 16 bài thuộc 2 môn → chuyển tab sang Đại số tuyến tính)*
  > "Bản demo chạy trực tiếp **Gemini API thật** cho cả chấm rubric lẫn đọc ảnh viết tay, trên 16 đề chuẩn Đại số tuyến tính và Giải tích 1."

---

### Phần 1A — Đại số `ALG_04` · Ca Hiểu Thật (`00:10 – 00:32`)

- **`00:10 – 00:18`** *(Chuyển cảnh → `SV2024_An` chọn `ALG_04`, gõ `m \neq 2` xem LaTeX preview trực tiếp → Bắt đầu vấn đáp)*
  > "Đầu tiên là bài Đại số `ALG_04` theo Phụ lục A. Bạn **An** nộp đáp án $m \neq 2$ có xem trước công thức LaTeX tức thì; bấm bắt đầu sẽ chạy đồng hồ **10 phút** và SymPy xác nhận bài nộp **Đúng**."

- **`00:18 – 00:26`** *(Tầng 1 hỏi điều kiện `det(A) ≠ 0` → An giải thích tính khả nghịch `A^{-1}B` đạt `2/2` → Tầng 2 `ALG_04_V1`)*
  > "Ở **Tầng 1**, An giải thích đúng bản chất tính khả nghịch $X = A^{-1}B$ đạt **2/2 điểm**. Hệ thống sinh biến thể **Tầng 2**: với $m = 2$, tính $\operatorname{rank}(A)$ và $\det(A + 2I)$."

- **`00:26 – 00:32`** *(An nộp `(2, 8)` kèm cách cộng trực tiếp ma trận `A + 2I` → Kết thúc 2 tầng → Trang kết quả **Hiểu 100%**)*
  > "An tính trực tiếp ma trận $A + 2I$ ra đúng $(2, 8)$. SymPy và LLM xác nhận khớp nên chốt luôn **Hiểu — 100%** sau 2 tầng."

---

### Phần 1B — Đại số `ALG_04` · Ca Sai Bản Chất / Chép AI `EDGE_28` (`00:32 – 00:56`)

- **`00:32 – 00:44`** *(Chuyển cảnh → `SV2024_Minh` nộp `ALG_04`, Tầng 1 trả lời sơ sài `1/2` → Tầng 2 nhập đúng `(2, 8)` nhưng viết lập luận sai `det(A+2I) = det(A) + det(2I)`)*
  > "Cùng bài `ALG_04` với bạn **Minh** — ca chép AI **`EDGE_28`**. Tầng 1 chỉ nhắc tên Cramer (`1/2`); sang Tầng 2, Minh ra đúng đáp số $(2, 8)$ nhưng lại viết sai bản chất $\det(A + 2I) = \det(A) + \det(2I)$."

- **`00:44 – 00:50`** *(Cảnh báo vàng: **Cần thêm một câu ở Tầng 3 để kết luận** · `Đúng đáp số, sai lập luận`, thanh tiến độ bật **Tầng 3**)*
  > "Dù SymPy xác nhận đáp số khớp, hệ thống vẫn bắt lỗi lập luận, gắn cờ **`RIGHT_ANSWER_WRONG_REASONING`** và **tự động bật Tầng 3**."

- **`00:50 – 00:56`** *(Minh trả lời sai Tầng 3 `(2, 2)` → Trang kết quả **Chưa hiểu 26.5%** chỉ rõ lỗi từng tầng)*
  > "Sang Tầng 3, Minh tiếp tục sai hạng ma trận mở rộng nên bị kết luận **Chưa hiểu — 26.5%** kèm cảnh báo rõ ràng."

---

### Phần 2 — Giải tích 1 `CALC_01` · OCR Viết Tay Thật & Ca Học Thuộc (`00:56 – 01:26`)

- **`00:56 – 01:06`** *(Chuyển cảnh → `SV2024_Linh` chọn `CALC_01`, tải ảnh viết tay thật `calc_01_binh_01.jpg` → Gemini Vision OCR thật → Màn hình **Kiểm tra bản máy đọc** `Đọc rõ, 98%`)*
  > "Sang Giải tích 1, bài `CALC_01` theo Phụ lục B. Bạn **Linh** tải trực tiếp **ảnh bài viết tay thật**. **Gemini Vision OCR** tách đủ 3 bước với độ tin cậy **98%**, đi kèm màn hình cho sinh viên kiểm tra và sửa LaTeX trước khi thi."

- **`01:06 – 01:17`** *(Tầng 1 trả lời đúng điều kiện L'Hôpital `2/2` → Tầng 2 biến thể mất dạng `0/0`: $\lim_{x \to 0} \frac{e^x+2}{x}$ → Linh áp máy móc ra `1` bị SymPy bắt sai)*
  > "Ở Tầng 1, Linh nêu thuộc lòng rất tốt điều kiện L'Hôpital (`2/2`). Nhưng khi Tầng 2 đổi đề làm **mất dạng vô định $0/0$**, Linh vẫn đạo hàm máy móc ra `1` và bị **SymPy bắt sai** ngay."

- **`01:17 – 01:26`** *(Tự bật Tầng 3 cảnh báo `Giải thích tốt, sai bài biến thể` → Linh làm đúng câu tìm `a = 2` → Kết quả **Chưa chắc 65%** + mục **Cần ôn lại**)*
  > "Hệ thống tự bật **Tầng 3** để kiểm tra lại. Linh giải đúng câu tìm $a = 2$, nên được xếp công bằng **Chưa chắc — 65%** kèm phản hồi chỉ đúng lỗ hổng ở Tầng 2 (`DNE`)."

---

### Phần 3 — Dashboard Giảng Viên & Kiểm Toán Minh Chứng (`01:26 – 01:57`)

- **`01:26 – 01:33`** *(Chuyển cảnh → Vai **Giảng viên** → Tổng quan 7 phiên phân bố 3 mức `Hiểu 43% / Chưa chắc 29% / Chưa hiểu 29%`)*
  > "Ở **Dashboard Giảng viên**, bức tranh toàn lớp gồm 7 phiên hiển thị ngay theo 3 mức **Hiểu — Chưa chắc — Chưa hiểu** cùng số phiên có cảnh báo."

- **`01:33 – 01:43`** *(Lọc môn **Đại số tuyến tính** → Mở `SV2024_Minh` → Highlight `Đúng đáp số, sai lập luận` → Xem Tầng 2 `SymPy: Đúng` + `Lập luận sai` và Tầng 3 `SymPy: Chưa đúng`)*
  > "Lọc môn *Đại số*, giảng viên kiểm toán trọn vẹn phiên `EDGE_28` của Minh: cờ cảnh báo, từng lượt Tầng 1–2–3, **SymPy chấm trong 3 mili-giây** đi kèm nhận xét chỉ thẳng lỗi cộng định thức."

- **`01:43 – 01:57`** *(Lọc **Giải tích 1** → Mở `SV2024_Linh` xem SymPy `1` vs `DNE` → Tab **Ảnh và OCR** xem ảnh viết tay gốc & 3 bước 98% → Toàn cảnh lớp & Bìa kết)*
  > "Lọc sang *Giải tích 1*, giảng viên xem được phán quyết SymPy của Linh và mở tab **Ảnh và OCR** đối chiếu trực tiếp ảnh viết tay gốc. Cảm ơn Ban Giám Khảo đã theo dõi demo của nhóm HKT!"

---

## Hướng Dẫn Chạy Bộ Dữ Liệu Mẫu Dự Phòng (Phòng Rớt Mạng Lúc Thi)

Từ thư mục gốc repo `Socra/`:

- **Windows PowerShell (API thật nếu có mạng):**
  ```powershell
  $env:SOCRA_DB_PATH = "docs/pitch/demo_backup.db"
  streamlit run src/ui/app.py
  ```
- **Windows PowerShell (hoàn toàn offline):**
  ```powershell
  $env:SOCRA_DB_PATH = "docs/pitch/demo_backup.db"
  $env:LLM_PROVIDER = "mock"
  streamlit run src/ui/app.py
  ```
- **Linux / macOS:**
  ```bash
  SOCRA_DB_PATH=docs/pitch/demo_backup.db streamlit run src/ui/app.py
  ```

### Danh sách 7 phiên có sẵn trong `docs/pitch/demo_backup.db`

| Sinh viên | Môn | Mã đề | Chế độ nộp | Kết luận | Điểm | Tầng 3 | Cảnh báo nổi bật |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `SV2024_Linh` | Giải tích 1 | `CALC_01` | Ảnh viết tay + OCR (`calc_01_binh_01.jpg`) | **Chưa chắc** | 65% | Có | `HIGH_TIER1_WRONG_TIER2`, `RUBRIC_CONTRADICTION` |
| `SV2024_Minh` | Đại số | `ALG_04` | LaTeX | **Chưa hiểu** | 26.5% | Có | `RIGHT_ANSWER_WRONG_REASONING` (`EDGE_28`), `RUBRIC_CONTRADICTION` |
| `SV2024_An` | Đại số | `ALG_04` | LaTeX | **Hiểu** | 100% | Không | Không có |
| `SV2024_Duc` | Giải tích 1 | `CALC_05` | LaTeX | **Chưa hiểu** | 0% | Không | Không có |
| `SV2024_Huy` | Giải tích 1 | `CALC_02` | LaTeX | **Hiểu** | 100% | Không | Không có |
| `SV2024_Hoa` | Đại số | `ALG_02` | LaTeX | **Chưa chắc** | 65% | Có | `HIGH_TIER1_WRONG_TIER2` |
| `SV2024_Nam` | Đại số | `ALG_06` | LaTeX | **Hiểu** | 100% | Không | Không có |
