# Kịch Bản Lời Thoại Thuyết Minh Video Demo — Socra (Nhóm HKT)

- **File video tương ứng:** `docs/pitch/Socra_Demo_Backup.mp4` (Full HD `1920×1080`, `30 fps`, H.264/MP4, thời lượng **`04:30`** / `269.7 giây`)
- **Cơ sở dữ liệu dự phòng đồng bộ:** `docs/pitch/demo_backup.db` (7 phiên hoàn tất, đủ 3 mức `Hiểu / Chưa chắc / Chưa hiểu` trên cả 2 môn *Đại số tuyến tính* và *Giải tích 1*)
- **Tốc độ đọc khuyến nghị:** Tự nhiên, rõ chữ (~135–155 từ/phút), nhấn mạnh các điểm kỹ thuật cốt lõi (*SymPy xác minh toán học*, *phát hiện `EDGE_28` tự bật Tầng 3*, *Vision OCR thật*, *Minh chứng kiểm toán cho Giảng viên*).

---

## Bảng Tóm Tắt Các Phân Đoạn

| Phân đoạn | Mốc thời gian | Thời lượng | Nội dung chính |
| --- | --- | --- | --- |
| **0. Mở màn** | `00:00 – 00:17` | 17s | Bìa mở đầu, giao diện LMS chuẩn sáng, 2 vai trò Sinh viên / Giảng viên & trạng thái Gemini API thật |
| **1A. Đại số `ALG_04` — Hiểu thật** | `00:17 – 01:12` | 55s | `SV2024_An`: Nộp `m ≠ 2` → Tầng 1 (2/2) → Tầng 2 `ALG_04_V1` `(2, 8)` chuẩn → Kết luận **Hiểu (100%)** |
| **1B. Đại số `ALG_04` — Ca `EDGE_28`** | `01:12 – 02:12` | 60s | `SV2024_Minh`: Đúng đáp số `(2, 8)` nhưng sai lập luận `det(A+2I)=det(A)+det(2I)` → Tự bật Tầng 3 → **Chưa hiểu (26.5%)** |
| **2. Giải tích 1 `CALC_01` + OCR** | `02:12 – 03:31` | 79s | `SV2024_Linh`: Ảnh viết tay thật → Gemini Vision OCR (98%) → Tầng 1 đúng → Tầng 2 bẫy mất dạng `0/0` → Tầng 3 → **Chưa chắc (65%)** |
| **3. Dashboard Giảng viên & Kết** | `03:31 – 04:30` | 59s | Phân bố lớp 3 mức, lọc theo môn, kiểm toán minh chứng `EDGE_28` (Tầng 1–2–3 + SymPy) & tab `Ảnh và OCR` |

---

## Kịch Bản Chi Tiết Khớp Từng Mốc Giây

### Phần 0 — Mở màn & Giới thiệu Hệ thống (`00:00 – 00:17`)

- **`00:00 – 00:03`** *(Bìa mở đầu: SOCRA — Vấn đáp Toán Ba Tầng)*
  > "Xin kính chào Ban Giám Khảo. Sau đây là bản demo chạy thực tế của **Socra** — hệ thống vấn đáp toán ba tầng giúp phân biệt sinh viên hiểu thật với học thuộc hoặc chép lời giải từ AI chỉ trong tối đa 10 phút."

- **`00:03 – 00:08`** *(Trang chủ Socra light mode chuẩn LMS, con trỏ lướt qua logo và thanh chọn vai Sinh viên / Giảng viên)*
  > "Đây là giao diện Web App của Socra được thiết kế sáng rõ theo chuẩn LMS đại học, chia tách rõ hai vai trò **Sinh viên** và **Giảng viên** ngay trên thanh điều hướng."

- **`00:08 – 00:17`** *(Mở bảng trạng thái Máy chấm: Gemini `gemini-3.5-flash-lite`, 16 bài thuộc 2 môn, chuyển tab sang Đại số tuyến tính)*
  > "Toàn bộ phiên demo đang chạy trực tiếp với **Gemini API thật** cho cả chấm rubric và đọc ảnh viết tay, trên ngân hàng 16 bài toán chuẩn gồm 8 bài Giải tích 1 và 8 bài Đại số tuyến tính."

---

### Phần 1A — Luồng 1: Đại số tuyến tính `ALG_04` · Ca Hiểu Thật (`00:17 – 01:12`)

- **`00:17 – 00:24`** *(Chuyển cảnh Luồng 1A · Chọn môn Đại số tuyến tính, nhập `SV2024_An`, chọn đề `ALG_04`)*
  > "Chúng ta bắt đầu với luồng **Đại số tuyến tính**, bài `ALG_04` theo Phụ lục A: tìm tham số $m$ để hệ 3 phương trình tuyến tính có nghiệm duy nhất. Ca đầu tiên là bạn **An** — một sinh viên tự giải và hiểu bản chất."

- **`00:24 – 00:34`** *(Nhập đáp án `m \neq 2`, xem công thức LaTeX hiển thị trực tiếp, nhập tóm tắt cách làm và bấm Bắt đầu vấn đáp)*
  > "Sinh viên nộp đáp án $m \neq 2$ kèm tóm tắt cách làm. Hệ thống hiển thị công thức LaTeX tức thì để tránh lỗi gõ ký hiệu. Ngay khi bấm bắt đầu, đồng hồ đếm ngược **10 phút** kích hoạt và SymPy xác nhận bài nộp ban đầu là **Đúng**."

- **`00:34 – 00:47`** *(Màn hình Tầng 1: câu hỏi điều kiện `det(A) ≠ 0`, sinh viên giải thích tính khả nghịch `A^{-1}B` và định lý Kronecker–Capelli, gửi bài chấm)*
  > "Ở **Tầng 1**, Socra hỏi xoáy thẳng vào bản chất: *Tại sao điều kiện $\det(A) \neq 0$ lại đảm bảo hệ có nghiệm duy nhất?* Bạn An giải thích chính xác qua tính khả nghịch của ma trận $A$, nghiệm duy nhất $X = A^{-1}B$ và hạng ma trận theo Kronecker–Capelli. LLM chấm tuyệt đối **2/2 điểm**."

- **`00:47 – 01:02`** *(Hiển thị Tầng 2 `ALG_04_V1`: với `m = 2`, tính `rank(A)` và `det(A + 2I)`; nhập `(2, 8)` kèm lập luận cộng ma trận trực tiếp rồi khai triển)*
  > "Hệ thống lập tức sinh câu biến thể **Tầng 2**: khi $m = 2$, hãy tính hạng của $A$ và $\det(A + 2I)$. Bạn An tính đúng đáp số $(2, 8)$ bằng cách cộng trực tiếp ma trận $A + 2I$ rồi khai triển định thức theo cột 3."

- **`01:02 – 01:12`** *(Hoàn tất không cần Tầng 3 → bấm Xem kết quả → Trang kết luận **Hiểu 100%**)*
  > "Trọng tài SymPy xác nhận đáp số chính xác và LLM kiểm toán lập luận hợp lệ — không có mâu thuẫn nên hệ thống kết thúc gọn sau 2 tầng trong 31 giây và xếp loại **Hiểu — 100%**."

---

### Phần 1B — Luồng 1: Đại số tuyến tính `ALG_04` · Ca Sai Bản Chất / Chép AI `EDGE_28` (`01:12 – 02:12`)

- **`01:12 – 01:24`** *(Chuyển cảnh Luồng 1B · Nhập `SV2024_Minh`, chọn `ALG_04`, nộp `m ≠ 2` sơ sài và bắt đầu thi)*
  > "Bây giờ hãy xem cùng bài `ALG_04` đó với bạn **Minh** — trường hợp bài nộp ban đầu vẫn đúng $m \neq 2$ nhưng thực chất là chép lời giải từ AI."

- **`01:24 – 01:35`** *(Tầng 1 trả lời chung chung chỉ nhắc tên định lý Cramer → chấm 1/2 điểm → sang Tầng 2 `ALG_04_V1`)*
  > "Ở Tầng 1, Minh chỉ nêu chung chung tên định lý Cramer mà không giải thích được tính khả nghịch hay hạng ma trận, nên chỉ đạt 1/2 điểm."

- **`01:35 – 01:48`** *(Tầng 2: nhập đúng đáp số `(2, 8)` nhưng gõ lập luận sai `det(A + 2I) = det(A) + det(2I) = 0 + 8 = 8`)*
  > "Điểm nhấn kỹ thuật quan trọng nhất của Socra nằm ở đây — ca biên **`EDGE_28`**. Ở Tầng 2, Minh đoán hoặc chép đúng đáp số $(2, 8)$, nhưng lại viết lập luận sai bản chất: $\det(A + 2I) = \det(A) + \det(2I) = 0 + 8 = 8$ — dù định thức không hề có tính cộng tính."

- **`01:48 – 01:58`** *(Cảnh báo vàng xuất hiện: **Cần thêm một câu ở Tầng 3 để kết luận** · `Đúng đáp số, sai lập luận`, thanh tiến độ bật sáng **Tầng 3**)*
  > "Dù SymPy xác nhận đáp số $(2, 8)$ khớp, tầng kiểm toán lập luận vẫn bắt gọn lỗi sai bản chất, gắn cờ **`RIGHT_ANSWER_WRONG_REASONING`** và **tự động kích hoạt Tầng 3** để kiểm chứng sâu hơn."

- **`01:58 – 02:12`** *(Tầng 3 `ALG_04_V3`: hỏi `(rank(A), rank(Ā))`, Minh trả lời sai `(2, 2)` → Xem kết quả → **Chưa hiểu 26.5%** kèm cảnh báo rõ ràng)*
  > "Sang câu đào sâu Tầng 3 yêu cầu tính cặp hạng ma trận hệ số và ma trận mở rộng khi $m = 2$, Minh trả lời sai thành $(2, 2)$ thay vì $(2, 3)$. Hệ thống kết luận **Chưa hiểu — 26.5%**, chỉ rõ lỗi sai ở từng tầng và ghi nhận cảnh báo `Đúng đáp số, sai lập luận`."

---

### Phần 2 — Luồng 2: Giải tích 1 `CALC_01` · OCR Chữ Viết Tay Thật & Ca Học Thuộc (`02:12 – 03:31`)

- **`02:12 – 02:26`** *(Chuyển cảnh Luồng 2 · Chọn môn Giải tích 1, nhập `SV2024_Linh`, chọn `CALC_01`, mở tab `Tải ảnh viết tay` và tải ảnh `calc_01_binh_01.jpg`)*
  > "Chuyển sang luồng **Giải tích 1**, bài `CALC_01` theo Phụ lục B: tính giới hạn $\lim_{x \to 0} \frac{e^x - 1}{x}$. Lần này bạn **Linh** nộp trực tiếp **ảnh chụp bài giải viết tay** thay vì gõ LaTeX."

- **`02:26 – 02:37`** *(Bấm `Đọc ảnh` → Gemini Vision OCR chạy thật → Màn hình **Kiểm tra bản máy đọc** với 3 bước đạt 98% tin cậy, cuộn xem ô sửa đáp án & các bước)*
  > "Khi bấm *Đọc ảnh*, pipeline **Gemini Vision OCR thật** phân tích bài viết tay trong khoảng 2 giây, tách rõ 3 bước giải với độ tin cậy **98%**. Socra luôn đưa ra màn hình **xác nhận bản máy đọc** để sinh viên đối chiếu với ảnh gốc và chỉnh sửa nếu cần trước khi tính giờ."

- **`02:37 – 02:49`** *(Xác nhận bắt đầu → Tầng 1 hỏi điều kiện dùng L'Hôpital → Linh trả lời thuộc lòng đầy đủ lý thuyết → 2/2 điểm)*
  > "Vào **Tầng 1**, hệ thống hỏi điều kiện áp dụng quy tắc L'Hôpital. Bạn Linh học thuộc lý thuyết rất tốt, nêu đầy đủ dạng vô định $0/0$, điều kiện khả vi và tồn tại giới hạn tỉ số đạo hàm nên đạt **2/2 điểm**."

- **`02:49 – 03:02`** *(Tầng 2 `CALC_01_V2`: $\lim_{x \to 0} \frac{e^x + 2}{x}$ mất dạng vô định `0/0` → Linh áp L'Hôpital máy móc nhập `1`)*
  > "Tuy nhiên ở **Tầng 2**, Socra cố tình đổi dấu thành $\lim_{x \to 0} \frac{e^x + 2}{x}$ để **phá vỡ dạng vô định $0/0$**. Vì chỉ học thuộc máy móc, Linh vẫn đạo hàm tử và mẫu theo L'Hôpital và nộp đáp án `1`."

- **`03:02 – 03:18`** *(SymPy bắt sai `1` vs `DNE` → Tự bật Tầng 3 với cảnh báo `Giải thích tốt, sai bài biến thể` → Tầng 3 `CALC_01_V3` tìm `a` để giới hạn bằng 2 → Linh giải đúng `a = 2`)*
  > "SymPy lập tức bắt sai vì giới hạn này không tồn tại (`DNE`). Hệ thống phát hiện mâu thuẫn giữa lý thuyết Tầng 1 và thực hành Tầng 2 nên **kích hoạt Tầng 3** với bài toán ngược tìm tham số $a$. Ở câu này Linh giải đúng $a = 2$."

- **`03:18 – 03:31`** *(Màn hình kết quả: **Chưa chắc — 65%**, hiển thị mục **Cần ôn lại**, bảng điểm 3 tầng và mở chi tiết câu Tầng 2)*
  > "Kết quả cuối cùng xếp loại công bằng ở mức **Chưa chắc — 65%** thay vì kết luận oan là *Chưa hiểu*, đồng thời hiển thị trang phản hồi chi tiết chỉ rõ chính xác lỗ hổng ở Tầng 2 để sinh viên tự ôn tập."

---

### Phần 3 — Luồng 3: Dashboard Giảng Viên & Kiểm Toán Minh Chứng (`03:31 – 04:30`)

- **`03:31 – 03:42`** *(Chuyển cảnh Luồng 3 · Bấm chuyển vai sang **Giảng viên** → Hiện tổng quan 7 phiên hoàn tất phân bố 3 mức: Hiểu 43%, Chưa chắc 29%, Chưa hiểu 29%)*
  > "Cuối cùng là góc nhìn **Dashboard Giảng viên**. Ngay lập tức giảng viên nắm được bức tranh toàn lớp gồm 7 phiên đã hoàn tất, phân loại trực quan theo 3 mức **Hiểu — Chưa chắc — Chưa hiểu** cùng số lượng phiên có cảnh báo cần xem lại."

- **`03:42 – 03:59`** *(Lọc môn **Đại số tuyến tính** → Mở phiên `SV2024_Minh` → Hover cờ `Đúng đáp số, sai lập luận` (`RIGHT_ANSWER_WRONG_REASONING`) → Cuộn xem Tầng 1, Tầng 2 `SymPy: Đúng` + `Lập luận sai`, Tầng 3 `SymPy: Chưa đúng`)*
  > "Giảng viên có thể lọc nhanh theo môn *Đại số tuyến tính* và mở ngay phiên của `SV2024_Minh`. Toàn bộ minh chứng kiểm toán hiện minh bạch: cờ cảnh báo `RIGHT_ANSWER_WRONG_REASONING`, từng lượt hỏi đáp Tầng 1–2–3, phán quyết **SymPy tính trong 3 mili-giây** đi kèm nhận xét chỉ thẳng lỗi $\det(A + 2I) \neq \det(A) + \det(2I)$ và lỗi sai hạng ma trận mở rộng ở Tầng 3."

- **`03:59 – 04:19`** *(Lọc môn **Giải tích 1** → Mở phiên `SV2024_Linh` → Xem verdict SymPy Tầng 2 `1` vs `DNE` → Chuyển sang tab **Ảnh và OCR** xem ảnh gốc và các bước đọc 98%)*
  > "Tương tự khi lọc sang *Giải tích 1*, giảng viên xem được trọn vẹn phiên của `SV2024_Linh`: đối chiếu đáp án `1` với đáp án chuẩn `DNE` của SymPy, và mở tab **Ảnh và OCR** để kiểm tra lại chính xác ảnh bài giải viết tay gốc cùng từng bước máy đọc."

- **`04:19 – 04:30`** *(Đưa bộ lọc về `Tất cả môn` trên bảng tổng quan lớp → Bìa kết SOCRA — Nhóm HKT)*
  > "Tất cả dữ liệu phiên đều được lưu cục bộ an toàn vào SQLite, sẵn sàng xuất CSV cho bộ hiệu chỉnh Machine Learning. Cảm ơn Ban Giám Khảo đã lắng nghe phần trình bày của nhóm HKT!"

---

## Hướng Dẫn Chạy Bộ Dữ Liệu Mẫu Dự Phòng (Phòng Trường Hợp Rớt Mạng Lúc Thi)

Từ thư mục gốc repo `Socra/`:

- **Windows PowerShell (chế độ đọc Dashboard trực tiếp với API thật nếu có mạng):**
  ```powershell
  $env:SOCRA_DB_PATH = "docs/pitch/demo_backup.db"
  streamlit run src/ui/app.py
  ```
- **Windows PowerShell (chế độ hoàn toàn offline, không cần mạng / API):**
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
