# Kịch Bản Lời Thoại Thuyết Minh Video Demo (Bản 2 Phút Đầy Đủ) — Socra (Nhóm HKT)

- **File video tương ứng:** `docs/pitch/Socra_Demo_Backup.mp4` (Full HD `1920×1080`, `30 fps`, H.264/MP4, thời lượng **`01:57`** / `116.89 giây`, `8.33 MB`)
- **Cơ sở dữ liệu dự phòng đồng bộ:** `docs/pitch/demo_backup.db` (8 sinh viên đã ghi danh, 2 đề đánh dấu bắt buộc có ghim biến thể, 7 phiên hoàn tất đủ 3 mức `Hiểu / Chưa chắc / Chưa hiểu` trên cả 2 môn, 3 phiên đã được Giảng viên chốt điểm cuối)
- **Nhịp đọc khuyến nghị:** Gọn, dứt khoát (~145–160 từ/phút); các đoạn gõ câu trả lời & chờ API đã tua nhanh mượt để Ban Giám Khảo theo dõi trọn vẹn vòng khép kín **Giảng viên thiết lập → Sinh viên vấn đáp 3 tầng + OCR → Giảng viên kiểm toán & chốt điểm cuối**.

---

## Bảng Tóm Tắt Các Phân Đoạn

| Phân đoạn | Mốc thời gian | Thời lượng | Nội dung chính |
| --- | --- | --- | --- |
| **0. Mở màn** | `00:00 – 00:08` | 8s | Bìa mở đầu, giao diện LMS light mode, 2 vai trò Sinh viên / Giảng viên, trạng thái Gemini API thật & 16 đề |
| **1. Giảng viên thiết lập lớp** | `00:08 – 00:25` | 17s | Tab **Danh sách sinh viên** (thêm `SV2024_Bao` · Phạm Gia Bảo · `K69-CNTT01`) → Tab **Câu hỏi bắt buộc** (đánh dấu `ALG_04` bắt buộc & ghim Tầng 2 `ALG_04_V1`, Tầng 3 `ALG_04_V3`) |
| **2A. Đại số `ALG_04` — Hiểu thật** | `00:25 – 00:42` | 17s | `SV2024_An`: Nộp `m ≠ 2` + LaTeX preview → Tầng 1 (`2/2`) → Tầng 2 `ALG_04_V1` `(2, 8)` chuẩn → **Hiểu (100%)** |
| **2B. Đại số `ALG_04` — Ca `EDGE_28`** | `00:42 – 01:01` | 19s | `SV2024_Minh`: Đúng đáp số `(2, 8)` nhưng sai lập luận `det(A+2I)=det(A)+det(2I)` → Tự bật Tầng 3 → **Chưa hiểu (26.5%)** |
| **3. Giải tích 1 `CALC_01` + OCR** | `01:01 – 01:26` | 25s | `SV2024_Linh`: Ảnh viết tay thật → Gemini Vision OCR (`98%`) → Tầng 1 đúng → Tầng 2 mất dạng `0/0` → Tầng 3 → **Chưa chắc (65%)** |
| **4. Giảng viên kiểm toán & chốt điểm** | `01:26 – 01:57` | 31s | Tổng quan 7 phiên đủ 3 mức → kiểm toán `SV2024_Minh` (`EDGE_28`) & chốt **2.5/10** → kiểm tra `SV2024_Linh` (tab **Ảnh và OCR**) & chốt **7.0/10** → toàn cảnh lớp & kết |

---

## Kịch Bản Chi Tiết Khớp Từng Mốc Giây

### Phần 0 — Mở màn & Giới thiệu (`00:00 – 00:08`)

- **`00:00 – 00:08`** *(Bìa mở đầu → Trang chủ Socra light mode chuẩn LMS, 2 vai Sinh viên / Giảng viên → Popover `Máy chấm: Gemini (gemini-3.5-flash-lite)`, 16 bài thuộc 2 môn)*
  > "Xin chào Ban Giám Khảo. Đây là **Socra** — hệ thống vấn đáp toán ba tầng giúp kiểm chứng hiểu thật trong 10 phút, chạy trực tiếp **Gemini API thật** với hai không gian **Sinh viên** và **Giảng viên**."

---

### Phần 1 — Giảng Viên Thiết Lập Lớp & Câu Hỏi Bắt Buộc (`00:08 – 00:25`)

- **`00:08 – 00:16`** *(Chuyển cảnh → Tab **Danh sách sinh viên** → Điền `SV2024_Bao`, `Phạm Gia Bảo`, `K69-CNTT01` → Bấm **Thêm sinh viên** → Danh sách lớp cập nhật ngay 8 sinh viên)*
  > "Trước buổi vấn đáp, ở Dashboard **Giảng viên**, thầy cô có thể thêm sinh viên vào lớp ngay trên web — ví dụ ghi danh bạn **Phạm Gia Bảo** (`SV2024_Bao`) vào lớp `K69-CNTT01`."

- **`00:16 – 00:25`** *(Chuyển tab **Câu hỏi bắt buộc** → Chọn Đại số `ALG_04` → Bật *Đánh dấu là đề bắt buộc* & ghim sẵn Tầng 2 `ALG_04_V1`, Tầng 3 `ALG_04_V3` → Bấm **Lưu cấu hình câu hỏi** → Hiện nhãn xanh `Bắt buộc hỏi` & bảng tổng hợp)*
  > "Tiếp theo, ở mục **Câu hỏi bắt buộc**, giảng viên đánh dấu đề `ALG_04` là **bắt buộc hỏi** và ghim sẵn biến thể Tầng 2, Tầng 3 để hệ thống hỏi nhất quán cho cả lớp."

---

### Phần 2A — Đại số `ALG_04` · Ca Hiểu Thật (`00:25 – 00:42`)

- **`00:25 – 00:35`** *(Chuyển cảnh → `SV2024_An` chọn `ALG_04`, gõ `m \neq 2` xem LaTeX preview → Bắt đầu vấn đáp: đồng hồ `10:00`, SymPy **Đúng** → Tầng 1 giải thích $X = A^{-1}B$ đạt `2/2`)*
  > "Chuyển sang vai **Sinh viên** với bài `ALG_04`. Bạn **An** nộp $m \neq 2$ có xem trước LaTeX tức thì; đồng hồ **10 phút** bắt đầu chạy, SymPy xác nhận đúng và An đạt **2/2** ở Tầng 1."

- **`00:35 – 00:42`** *(Tầng 2 hiện đúng biến thể `ALG_04_V1` → An tính trực tiếp $A + 2I$ ra đúng `(2, 8)` → Kết thúc sau 2 tầng: **Hiểu 100%**)*
  > "Hệ thống phát đúng biến thể Tầng 2 đã ghim. An tính trực tiếp ma trận $A + 2I$ ra đúng $(2, 8)$, nên chốt ngay **Hiểu — 100%** chỉ sau 2 tầng."

---

### Phần 2B — Đại số `ALG_04` · Ca Sai Bản Chất / Chép AI `EDGE_28` (`00:42 – 01:01`)

- **`00:42 – 00:52`** *(Chuyển cảnh → `SV2024_Minh` nộp `ALG_04`, Tầng 1 sơ sài `1/2` → Tầng 2 nhập đúng `(2, 8)` nhưng viết lập luận sai $\det(A+2I)=\det(A)+\det(2I)$)*
  > "Cùng đề đó với bạn **Minh** — ca chép AI **`EDGE_28`**. Tầng 2 Minh ghi trùng đáp số $(2, 8)$ nhưng lại lập luận sai bản chất $\det(A + 2I) = \det(A) + \det(2I)$."

- **`00:52 – 01:01`** *(Cảnh báo vàng: **Cần thêm một câu ở Tầng 3 để kết luận** · `Đúng đáp số, sai lập luận` → Minh trả lời sai Tầng 3 `(2, 2)` → Kết quả **Chưa hiểu 26.5%**)*
  > "Dù SymPy xác nhận đáp số khớp, Socra vẫn bắt lỗi lập luận, gắn cờ **`RIGHT_ANSWER_WRONG_REASONING`** và **tự động bật Tầng 3**. Minh tiếp tục sai nên bị kết luận **Chưa hiểu — 26.5%**."

---

### Phần 3 — Giải tích 1 `CALC_01` · OCR Viết Tay Thật & Ca Học Thuộc (`01:01 – 01:26`)

- **`01:01 – 01:11`** *(Chuyển cảnh → `SV2024_Linh` chọn `CALC_01`, tải ảnh viết tay thật `calc_01_binh_01.jpg` → Gemini Vision OCR thật → Màn hình **Kiểm tra bản máy đọc** 3 bước `Đọc rõ, 98%` + ô sửa LaTeX)*
  > "Sang Giải tích 1 bài `CALC_01`, bạn **Linh** nộp **ảnh bài viết tay thật**. **Gemini Vision OCR** tách đủ 3 bước với độ tin cậy **98%**, cho phép sinh viên kiểm tra và chỉnh LaTeX trước khi thi."

- **`01:11 – 01:18`** *(Tầng 1 đúng điều kiện L'Hôpital `2/2` → Tầng 2 biến thể mất dạng $0/0$: $\lim_{x \to 0} \frac{e^x+2}{x}$ → Linh áp máy móc ra `1` bị SymPy bắt sai)*
  > "Tầng 1 Linh nêu rất thuộc điều kiện L'Hôpital (`2/2`), nhưng sang Tầng 2 khi biến thể làm **mất dạng vô định $0/0$**, Linh vẫn đạo hàm máy móc ra `1` và bị **SymPy bắt sai** ngay."

- **`01:18 – 01:26`** *(Tự bật Tầng 3 cảnh báo `Giải thích tốt, sai bài biến thể` → Linh làm đúng câu tìm `a = 2` → Kết quả **Chưa chắc 65%** + mục **Cần ôn lại**)*
  > "Hệ thống tự bật **Tầng 3**. Linh giải đúng câu tìm $a = 2$, nên được xếp công bằng **Chưa chắc — 65%** kèm gợi ý đúng phần cần ôn lại (`DNE`)."

---

### Phần 4 — Dashboard Giảng Viên: Kiểm Toán Minh Chứng & Chốt Điểm Cuối (`01:26 – 01:57`)

- **`01:26 – 01:31`** *(Chuyển cảnh → Dashboard Giảng viên → Tổng quan lớp 7 phiên đủ 3 mức `Hiểu 43% / Chưa chắc 29% / Chưa hiểu 29%`, `3` cảnh báo)*
  > "Quay lại **Dashboard Giảng viên**, bức tranh lớp gồm 7 phiên hiển thị tức thì theo 3 mức **Hiểu — Chưa chắc — Chưa hiểu** cùng số ca cần lưu ý."

- **`01:31 – 01:42`** *(Lọc *Đại số* → Mở `SV2024_Minh` xem Tầng 2 `SymPy: Đúng` + `Lập luận sai`, Tầng 3 `SymPy: Chưa đúng` → Mở tab **Chốt điểm cuối** → Chọn `Chưa hiểu`, nhập `2.5/10` & nhận xét → Bấm **Lưu quyết định điểm cuối** → Hiện banner xanh **Giảng viên đã chốt: Chưa hiểu · 2.5/10 ✓**)*
  > "Lọc môn *Đại số*, thầy cô đối chiếu từng lượt Tầng 1–2–3 của Minh kèm phán quyết SymPy, rồi sang tab **Chốt điểm cuối** để quyết định chính thức **2.5/10 — Chưa hiểu**; AI chỉ đóng vai trò gợi ý, quyền chốt điểm luôn thuộc về giảng viên."

- **`01:42 – 01:51`** *(Lọc *Giải tích 1* → Mở `SV2024_Linh` → Tab **Ảnh và OCR** đối chiếu ảnh viết tay gốc & 3 bước 98% → Tab **Chốt điểm cuối** → Chốt `Chưa chắc · 7.0/10 ✓`)*
  > "Tương tự với bài Giải tích của Linh, giảng viên đối chiếu trực tiếp ảnh viết tay gốc ở tab **Ảnh và OCR** và chốt **7.0/10 — Chưa chắc**."

- **`01:51 – 01:57`** *(Đưa bộ lọc về *Tất cả* → Toàn cảnh bảng lớp hiển thị cột `Điểm cuối` và trạng thái `3/7 đã chốt điểm · 8 sinh viên · 2 đề bắt buộc` → Bìa kết)*
  > "Bảng tổng quan cập nhật đồng bộ ngay lập tức, hoàn thiện vòng khép kín hỗ trợ giảng dạy. Cảm ơn Ban Giám Khảo đã theo dõi demo của nhóm HKT!"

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

### Dữ liệu có sẵn trong `docs/pitch/demo_backup.db`

- **Danh sách lớp (8 sinh viên):** `SV2024_An` (Nguyễn Minh An), `SV2024_Bao` (Phạm Gia Bảo — mới ghi danh trong video demo), `SV2024_Hoa` (Đỗ Khánh Hòa), `SV2024_Linh` (Lê Thảo Linh), `SV2024_Minh` (Trần Quốc Minh) thuộc `K69-CNTT01`; `SV2024_Duc` (Bùi Anh Đức), `SV2024_Huy` (Phạm Đức Huy), `SV2024_Nam` (Vũ Hoàng Nam) thuộc `K69-CNTT02`.
- **Câu hỏi bắt buộc đã ghim (2 đề):** `ALG_04` (ghim Tầng 2 `ALG_04_V1`, Tầng 3 `ALG_04_V3`) và `CALC_01` (ghim Tầng 2 `CALC_01_V2`, Tầng 3 `CALC_01_V3`).

| Sinh viên | Môn | Mã đề | Chế độ nộp | AI đề xuất | GV chốt điểm cuối | Tầng 3 | Cảnh báo nổi bật |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `SV2024_Linh` (Lê Thảo Linh) | Giải tích 1 | `CALC_01` | Ảnh viết tay + OCR (`calc_01_binh_01.jpg`) | Chưa chắc (65%) | **Chưa chắc · 7.0/10 ✓** | Có | `HIGH_TIER1_WRONG_TIER2`, `RUBRIC_CONTRADICTION` |
| `SV2024_Minh` (Trần Quốc Minh) | Đại số | `ALG_04` | LaTeX | Chưa hiểu (26.5%) | **Chưa hiểu · 2.5/10 ✓** | Có | `RIGHT_ANSWER_WRONG_REASONING` (`EDGE_28`), `RUBRIC_CONTRADICTION` |
| `SV2024_An` (Nguyễn Minh An) | Đại số | `ALG_04` | LaTeX | Hiểu (100%) | **Hiểu · 10.0/10 ✓** | Không | Không có |
| `SV2024_Duc` (Bùi Anh Đức) | Giải tích 1 | `CALC_05` | LaTeX | Chưa hiểu (0%) | *(AI đề xuất)* | Không | Không có |
| `SV2024_Huy` (Phạm Đức Huy) | Giải tích 1 | `CALC_02` | LaTeX | Hiểu (100%) | *(AI đề xuất)* | Không | Không có |
| `SV2024_Hoa` (Đỗ Khánh Hòa) | Đại số | `ALG_02` | LaTeX | Chưa chắc (65%) | *(AI đề xuất)* | Có | `HIGH_TIER1_WRONG_TIER2` |
| `SV2024_Nam` (Vũ Hoàng Nam) | Đại số | `ALG_06` | LaTeX | Hiểu (100%) | *(AI đề xuất)* | Không | Không có |
