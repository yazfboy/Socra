# BÁO CÁO HOÀN THIỆN DỰ ÁN: SOCRA (VẤN ĐÁP ĐỂ HIỂU THẬT)

**Đơn vị tổ chức:** Internal Hackathon SoDiTEC 2026
**Chủ đề dự thi:** Hướng 5: Đánh giá mức độ hiểu khi dùng AI bằng vấn đáp và biến thể bài toán
**Tên dự án:** Socra: Vấn đáp để hiểu thật (Socra: Ask to Truly Understand)
**Đội thi:** HKT (Đại học Bách khoa Hà Nội)
**Thời điểm hoàn thiện:** Tháng 12/2026

## Thông tin đội thi

| STT | Họ và tên | MSSV | Lớp | Vai trò trong dự án | Liên hệ |
| :-: | --- | --- | :-: | --- | --- |
| 1 | Đào Trọng Sơn | 202615674 | IT1 | Trưởng nhóm, Ban Hệ thống | controltrongson@gmail.com |
| 2 | Nguyễn Gia Bình | 202615838 | IT-E6 | Ban Hệ thống | binh.ng2615838@sis.hust.edu.vn |
| 3 | Nguyễn Anh Tuấn | 202617744 | IT1 | Ban Chuyên môn | anhtuanng04050405@gmail.com |
| 4 | Vũ Nam Huy | 202617913 | IT1 | Ban Truyền thông | namhuykrnl@gmail.com |
| 5 | Lê Anh Tài | 202617461 | IT1 | Ban Hệ thống | leanhtaistudy@gmail.com |

---

## Mục lục

1. Tóm tắt điều hành
2. Phần 1. Bối cảnh và phát biểu bài toán
3. Phần 2. Giải pháp Socra và điểm khác biệt
4. Phần 3. Kiến trúc hệ thống và thiết kế kỹ thuật
5. Phần 4. Minh họa chức năng sản phẩm thực tế
6. Phần 5. Quy trình kiểm thử và kết quả thực nghiệm
7. Phần 6. An toàn, bảo mật, đạo đức AI và quản trị rủi ro
8. Phần 7. Tác động, mô hình bền vững và hướng mở rộng
9. Phần 8. Kết luận
10. Tài liệu tham khảo
11. Phụ lục A. Kịch bản minh họa chi tiết môn Đại số (ALG_04 và ca biên EDGE_28)
12. Phụ lục B. Kịch bản minh họa chi tiết môn Giải tích 1 (CALC_01, OCR và bẫy L'Hôpital)

---

## Tóm tắt điều hành

Các công cụ phát hiện văn bản do AI tạo ra hiện có độ chính xác thấp và dễ gây nghi oan cho sinh viên. Thay vì đoán xem bài làm có phải do AI viết hay không, đội HKT xây dựng Socra theo Hướng 5 để kiểm chứng trực tiếp mức độ hiểu bài của sinh viên trong hai môn toán đại cương là Giải tích 1 và Đại số tuyến tính.

Sau khi sinh viên nộp lời giải dưới dạng gõ công thức LaTeX hoặc tải ảnh bài làm, hệ thống tổ chức một phiên vấn đáp tự động kéo dài tối đa 10 phút ngay trên lớp. Phiên thi gồm hai tầng chuẩn là Tầng 1 (hỏi giải thích bước làm trong bài gốc) và Tầng 2 (giải bài biến thể đổi giả thiết). Tầng 3 chỉ kích hoạt khi phát hiện mâu thuẫn giữa hai tầng đầu, khi kết quả rơi vào vùng đệm Chưa chắc, hoặc khi sinh viên rơi vào trường hợp đúng đáp số nhưng sai bản chất lập luận (mã ca biên EDGE_28). Mọi đáp án tính toán và đề biến thể đều do trọng tài toán học SymPy thẩm định hoàn toàn độc lập với AI, không dùng hàm thực thi mã động eval hoặc exec. Mô hình ngôn ngữ lớn (LLM) chỉ chấm phần giải thích bằng lời theo rubric và hỗ trợ nhận diện lỗi ngụy biện. Kết quả cuối phân thành ba mức Hiểu, Chưa chắc và Chưa hiểu, lưu đầy đủ minh chứng trên Dashboard để giảng viên kiểm toán và tự tay chốt điểm cuối thang 10.

Toàn bộ 6 gói tính năng đã hoàn thiện thành ứng dụng web thuần Python chạy ổn định với Gemini API thật (mô hình gemini-3.5-flash-lite). Các kết quả đo thực tế gồm: độ chính xác Vision OCR đạt 95% trên cỡ mẫu n = 100 ảnh viết tay thật; 284/284 bài kiểm thử tự động đạt 100%; trọng tài SymPy loại bỏ 100% ca cố tình sai và Sanitizer chặn 4/4 mẫu tấn công chèn lệnh (Prompt Injection) tiếng Anh và tiếng Việt; kiểm thử đầu cuối trên API thật ghi nhận 0 lỗi nghiêm trọng (P0) với thời lượng trọn phiên từ 29 đến 98 giây. Ở mô-đun học máy đánh giá bằng Logistic Regression với kiểm định chéo 5-fold chia theo mã băm người dùng (n = 48 phiên mô phỏng có nhãn, 0 rò rỉ người dùng), tỉ lệ nghi oan nặng giữ ở mức 0.0%, độ nhạy phát hiện nhóm chưa hiểu đạt 91.7%, tỉ lệ bắt nhóm học thuộc đạt 83.3% và ROC-AUC đạt 0.985.

---

## Phần 1. Bối cảnh và phát biểu bài toán

### 1.1. Thực trạng đánh giá toán đại cương trong bối cảnh AI tạo sinh

Sinh viên năm nhất và năm hai khi học Giải tích 1 và Đại số tuyến tính thường cần làm nhiều bài tập tính giới hạn, đạo hàm, tích phân, định thức, hạng ma trận và giải hệ phương trình. Các mô hình AI tạo sinh hiện nay có thể giải trọn vẹn phần lớn dạng bài này chỉ trong vài giây. Theo khảo sát Student Generative AI Survey 2025 của Higher Education Policy Institute (HEPI), 92% sinh viên đại học đã sử dụng AI và 88% dùng AI vào các hoạt động đánh giá học tập [1]. Khi đó, một bài nộp đúng đáp số không còn đủ căn cứ để kết luận người nộp thực sự hiểu bài.

Hướng tiếp cận phổ biến trước đây là dùng phần mềm phát hiện nội dung do AI tạo ra, nhưng thực tế kiểm chứng cho thấy cách làm này thiếu tin cậy. Tháng 7/2023, chính OpenAI đã ngừng cung cấp công cụ AI Classifier vì tỉ lệ nhận diện đúng chỉ đạt 26% [2]. Cùng năm 2023, nghiên cứu của nhóm tác giả Đại học Stanford công bố trên tạp chí Patterns ghi nhận các bộ phát hiện văn bản GPT báo sai tới 61.3% đối với người viết tiếng Anh không phải bản ngữ [3]. Với môn Toán, lời giải vốn ngắn gọn và chuẩn hóa theo công thức nên dấu vết ngôn ngữ càng ít, khiến việc đoán nguồn gốc AI càng dễ gây nghi oan cho sinh viên tự làm bài nghiêm túc.

Ngược lại, vấn đáp trực tiếp giữa giảng viên và sinh viên là phương pháp đánh giá chính xác nhất vì giảng viên có thể hỏi xoáy vào từng bước biến đổi và đổi nhanh giả thiết đề bài. Tuy nhiên, nếu mỗi lượt hỏi mất tối thiểu 5 phút, một lớp đại cương 100 sinh viên sẽ tiêu tốn hơn 8 giờ làm việc liên tục. Với quy mô nhiều lớp đại cương mỗi học kỳ, giảng viên và trợ giảng không thể duy trì vấn đáp thủ công cho tất cả sinh viên.

### 1.2. Đối tượng chịu tác động

Ba nhóm người dùng trong trường đại học đang chịu ảnh hưởng trực tiếp từ khoảng trống đánh giá này:

- Sinh viên năm nhất và năm hai dễ phụ thuộc vào lời giải sẵn từ AI, dẫn tới hổng kiến thức nền tảng Giải tích 1 và Đại số mà bản thân không nhận ra cho đến kỳ thi cuối kỳ.
- Giảng viên và trợ giảng thiếu công cụ sàng lọc nhanh theo quy mô lớp, khó xác định đúng sinh viên cần hỗ trợ phụ đạo và không có hồ sơ minh chứng lưu vết cho từng buổi kiểm tra.
- Nhà trường cần một quy trình đánh giá công bằng và minh bạch, phù hợp với việc sinh viên được phép dùng AI làm trợ lý học tập, thay vì ban hành lệnh cấm khó kiểm soát.

### 1.3. Phát biểu bài toán

Socra giải quyết bài toán đánh giá mức độ hiểu bài tự động cho hai môn Giải tích 1 và Đại số tuyến tính với định nghĩa đầu vào, đầu ra và mục tiêu cụ thể:

- Đầu vào: đề bài chuẩn kèm đáp án và biểu thức SymPy; bài nộp của sinh viên dưới dạng gõ LaTeX hoặc ảnh chụp bài giải; các câu trả lời của sinh viên trong phiên vấn đáp 5 đến 10 phút trên lớp.
- Đầu ra: phân loại ba mức Hiểu, Chưa chắc hoặc Chưa hiểu kèm toàn bộ minh chứng từng lượt hỏi đáp cho giảng viên kiểm toán; phản hồi cụ thể về phần kiến thức chưa vững để sinh viên tự ôn tập.
- Mục tiêu: phân biệt được nhóm sinh viên hiểu bài thật (kể cả khi có tham khảo AI trong lúc học) với nhóm sao chép hoặc học thuộc vẹt, ưu tiên kiểm soát tỉ lệ nghi oan ở mức thấp (mục tiêu dưới 10%) và chứng minh bằng số liệu kiểm thử minh bạch.

---

## Phần 2. Giải pháp Socra và điểm khác biệt

### 2.1. Ý tưởng cốt lõi: vấn đáp 2 tầng chuẩn và Tầng 3 có điều kiện

Về mặt sư phạm, một giảng viên có kinh nghiệm thường kiểm tra người học qua hai câu hỏi: "Tại sao em làm bước này?" và "Nếu thầy đổi điều kiện đi một chút thì kết quả thế nào?". Socra mô hình hóa đúng quy trình đó thành phiên vấn đáp tự động kéo dài tối đa 10 phút ngay trên lớp:

1. Tầng 1 (hỏi vào bài gốc): Hệ thống hỏi trực tiếp vào một bước giải hoặc điều kiện áp dụng định lý trong bài nộp của sinh viên. Ví dụ với bài giới hạn dùng quy tắc L'Hôpital, hệ thống hỏi những điều kiện nào cho phép áp dụng quy tắc này; với bài hệ phương trình tuyến tính, hệ thống hỏi vì sao điều kiện det(A) ≠ 0 bảo đảm hệ có nghiệm duy nhất. Câu trả lời bằng lời được LLM chấm theo rubric thang 0 đến 2 điểm.
2. Tầng 2 (bài biến thể đổi giả thiết): Hệ thống sinh một biến thể cùng dạng nhưng thay đổi tham số hoặc điều kiện biên để kiểm tra năng lực vận dụng thực sự. Chẳng hạn, ở Giải tích 1, đề gốc lim(x → 0) (eˣ - 1)/x có dạng vô định 0/0 được đổi thành lim(x → 0) (eˣ + 2)/x làm mất dạng 0/0; ai áp dụng L'Hôpital máy móc sẽ ra 1 và bị bắt sai ngay vì giới hạn thực tế không tồn tại (DNE). Nếu sinh viên làm đúng và giải thích khớp ở cả Tầng 1 và Tầng 2, phiên thi kết thúc ngay ở mức Hiểu mà không cần làm thêm câu hỏi phụ.
3. Tầng 3 (câu đào sâu có điều kiện): Tầng 3 chỉ kích hoạt khi xuất hiện dấu hiệu bất thường hoặc thiếu chắc chắn: mâu thuẫn giữa điểm cao ở Tầng 1 nhưng sai Tầng 2 (dấu hiệu học thuộc lời giải), điểm sơ bộ rơi vào vùng đệm Chưa chắc, lỗi cú pháp chưa đọc được bằng SymPy, phát hiện hành vi chèn lệnh, hoặc bắt được ca EDGE_28 (đáp số khớp hoàn toàn nhưng phần lập luận dùng sai tính chất toán học).

### 2.2. Bốn điểm khác biệt so với cách tiếp cận truyền thống

| Tiêu chí | Công cụ phát hiện AI (AI Detector) | Bài trắc nghiệm / tự luận chấm đáp số thuần túy | Hệ thống vấn đáp Socra |
| --- | --- | --- | --- |
| Đối tượng đánh giá | Dự đoán nguồn gốc văn bản do AI hay người viết | Chỉ kiểm tra kết quả số cuối cùng | Kiểm chứng trực tiếp mức độ hiểu bản chất bài nộp |
| Thái độ với sinh viên dùng AI để học | Dễ báo sai và nghi oan người không bản ngữ (61.3%) | Không phân biệt được chép AI với tự làm | Ghi nhận công bằng nhóm Dùng AI có hiểu (C_DungAICoHieu) |
| Độ tin cậy chấm toán | Không kiểm tra tính đúng sai của công thức | Có thể bị lọt ca trùng đáp số nhưng sai lập luận (EDGE_28) | Trọng tài SymPy độc lập (0% AI chấm số) kết hợp LLM kiểm tra logic lập luận |
| Quyền quyết định cuối | Thường trả về một con số xác suất khó đối chiếu | Điểm tự động khép kín | Lưu trọn minh chứng từng lượt và ảnh gốc; giảng viên tự chốt điểm cuối thang 10 |

---

## Phần 3. Kiến trúc hệ thống và thiết kế kỹ thuật

### 3.1. Kiến trúc tổng quan dùng chung lõi cho hai môn Toán

Hệ thống được thiết kế thống nhất trên một lõi xử lý bằng Python cho cả Giải tích 1 và Đại số tuyến tính. Toàn bộ kiến trúc hoàn chỉnh hiện tại loại bỏ hoàn toàn các thành phần không thuộc phạm vi toán đại cương (không sử dụng Judge0) và tổ chức thành năm vùng xử lý khép kín từ tiếp nhận bài nộp, lọc an toàn, vấn đáp 3 tầng phối hợp hai bộ chấm độc lập, lưu trữ SQLite kết hợp học máy ngoại tuyến, cho đến Dashboard Giảng viên quản trị lớp và chốt điểm cuối (Hình 1).

![Hình 1. Kiến trúc tổng quan hệ thống Socra cho hai môn Giải tích 1 và Đại số tuyến tính](report_assets/fig1_architecture.png)

*Hình 1. Kiến trúc tổng quan hệ thống Socra cho hai môn Giải tích 1 và Đại số tuyến tính (không sử dụng Judge0), thể hiện luồng xử lý từ Sinh viên nộp bài, cổng Sanitizer, Động cơ 3 tầng phối hợp Trọng tài SymPy và LLM chấm rubric, CSDL SQLite 5 bảng, hiệu chỉnh ML ngoại tuyến tới Dashboard Giảng viên.*

### 3.2. Thiết kế chi tiết 6 phân hệ đã triển khai

Để bảo đảm tính ổn định khi chạy thật và dễ bảo trì giữa 5 thành viên, mã nguồn được tách thành 6 gói độc lập kết nối qua hợp đồng dữ liệu chặt chẽ bằng Pydantic tại tệp `src/schemas.py` (khóa cứng hai môn `calculus`, `algebra` và ba mức `Hieu`, `ChuaChac`, `ChuaHieu`).

| Phân hệ (Gói) | Đường dẫn mã nguồn | Thành phần và cơ chế kỹ thuật chính | Thông số kiểm chứng |
| --- | --- | --- | --- |
| Gói 1: Ngân hàng đề & Ca biên | `data/problems/` | `problems_calculus.json`, `problems_algebra.json`, `edge_cases.json`; mỗi đề có đề LaTeX, đáp án chuẩn, biểu thức SymPy, `check_type`, các bước giải, rubric 0-2 và mẫu biến thể Tầng 2/3 dùng placeholder `[[param]]`. | 16 đề chuẩn (8 GT1, 8 ĐS), 45 mẫu biến thể (29 T2, 16 T3), 39 ca biên (gồm 4 mẫu Prompt Injection Anh/Việt). |
| Gói 2: Trọng tài Toán SymPy & Sinh biến thể | `src/sympy_judge/` | `safe_parser.py` phân tích LaTeX an toàn (0% `eval`/`exec`, chặn comment `%`, timeout < 1.5s); `judge.py` chấm tương đương đại số/giải tích; `variant_gen.py` lấy mẫu tham số thỏa ràng buộc SymPy và tự tính đáp án rút gọn. | Hỗ trợ đủ 10 `check_type`; tỉ lệ sinh biến thể hợp lệ > 92% (mục tiêu ≥ 80%); 208/208 unit test pass. |
| Gói 3: Đọc ảnh viết tay (Vision OCR) | `src/ocr/` | `preprocess.py` dùng OpenCV xoay EXIF/deskew, tăng tương phản LAB/CLAHE, đo độ nét phát hiện ảnh mờ (`BLURRY_IMAGE`); `ocr_pipeline.py` gọi `gemini-3.5-flash-lite` (timeout 45s) tách từng bước giải và LaTeX; `sympy_validator.py` kiểm tra khả năng parse sang SymPy. | Độ chính xác 95% trên n = 100 ảnh viết tay thật; độ trễ API thật 2.2-6.0s; 31/31 unit test pass. |
| Gói 4: Lõi vấn đáp, DB & An toàn | `src/core/`, `src/gemini_keys.py` | `engine.py` quản lý máy trạng thái 3 tầng và đồng hồ 600s phía server; `sanitizer.py` chặn Prompt Injection và ẩn danh 5 loại PII; `scoring.py` tính điểm trọng số và quy tắc bật Tầng 3; `db.py` + `schema.sql` quản lý SQLite 5 bảng; `gemini_keys.py` xoay vòng pool API key chịu lỗi `429`/`503`. | 5 bảng SQLite (`users`, `problems`, `sessions`, `turns`, `evaluations`); LLM rubric timeout 20s (`max_output_tokens=1024`); 19/19 unit test pass. |
| Gói 5: Web App Streamlit LMS | `src/ui/`, `.streamlit/config.toml` | Tách lớp chặt qua `api_client.py`; giao diện nền sáng đồng bộ màu xanh học thuật `#00629B`, chữ `#1C1D1F`; gồm `student_flow.py` (LaTeX preview, xác nhận OCR, thi 3 tầng, mục Cần ôn lại) và `teacher_dashboard.py` (ghi danh lớp, ghim câu bắt buộc, kiểm toán minh chứng, Chốt điểm cuối). | Ẩn `subtopic`, mẫu ghim và đáp án khỏi sinh viên khi đang thi; chặn gửi trùng `submit_answer`; 16/16 unit test pass. |
| Gói 6: Hiệu chỉnh trọng số ML | `src/ml/`, `scripts/export_ml_csv.py` | Xuất log ẩn danh 31 cột (mã băm `student_code_hash`, 0 PII); huấn luyện Logistic Regression nhị phân với `StratifiedGroupKFold(n_splits=5)` và tìm 2 ngưỡng 3 mức tối ưu chi phí nghi oan; chỉ xuất cấu hình ra `proposed_model_config.json`, không tự ghi đè `scoring.py`. | 0 rò rỉ người dùng giữa train/test; ROC-AUC 0.985; nghi oan nặng 0.0%; 10/10 unit test pass. |

### 3.3. Chi tiết các cơ chế kỹ thuật trọng tâm

#### Trọng tài SymPy an toàn với 10 kiểu chấm toán học

Thay vì đánh giá chuỗi nhập của sinh viên bằng `eval` hay `exec` (nguy cơ thực thi mã độc Python), mô-đun `src/sympy_judge/safe_parser.py` phân tích trực tiếp cú pháp LaTeX sang đối tượng biểu thức SymPy có kiểm soát và giới hạn thời gian chạy dưới 1.5 giây. Mô-đun `judge.py` thẩm định tương đương toán học thay vì so chuỗi ký tự máy móc, phủ đủ 10 `check_type`:

- Giải tích 1: `limit` (giới hạn hữu hạn, vô cùng và `DNE`), `derivative` (đạo hàm), `definite_integral` (tích phân xác định), `antiderivative` (nguyên hàm kiểm tra bằng cách lấy đạo hàm `simplify(diff(student, x) - integrand) == 0`, không phụ thuộc hằng số C), và `value` (chấp nhận biểu diễn tương đương như `0.5` và `1/2`).
- Đại số tuyến tính: `matrix` (so sánh từng phần tử ma trận), `vector` và `tuple_values` (so sánh bộ giá trị có thứ tự), `condition` (tương đương logic điều kiện tham số, ví dụ `m ≠ 2` tương đương `m ∈ ℝ \ {2}`), và `nullspace_basis` (kiểm tra số chiều, tính độc lập tuyến tính và thỏa `A·v = 0`, chấp nhận mọi cơ sở tương đương thay vì ép một bộ vectơ cố định).

#### Công thức chấm điểm và quy tắc phát hiện ca biên EDGE_28

Ở phiên bản Baseline (Gói 4), điểm tổng hợp nằm trên thang `[0, 1]` tính theo công thức trọng số:

- Phiên 2 tầng (khi không có mâu thuẫn): `Điểm = 0.40 × Tầng 1 + 0.60 × Tầng 2`.
- Phiên 3 tầng (khi kích hoạt Tầng 3): `Điểm = 0.25 × Tầng 1 + 0.35 × Tầng 2 + 0.40 × Tầng 3`.
- Ngưỡng phân loại Baseline: `Chưa hiểu < 0.45`, `Chưa chắc trong [0.45, 0.75)`, `Hiểu ≥ 0.75`.

Điểm quan trọng nằm ở cơ chế xử lý ca `EDGE_28`: khi SymPy xác nhận đáp số Tầng 2 khớp đáp án chuẩn nhưng LLM chấm rubric phát hiện lập luận sai tính chất toán học (`reasoning_valid = False`), điểm Tầng 2 bị chặn trần ở mức `0.40` (thay vì `1.00`), hệ thống gắn cờ `RIGHT_ANSWER_WRONG_REASONING` và bắt buộc kích hoạt Tầng 3. Ngoài ra, nếu Tầng 3 không đạt trọn vẹn `1.0`, chốt chặn an toàn trong `scoring.py` tuyệt đối không cho phép xếp mức `Hiểu`.

#### Cơ sở dữ liệu SQLite 5 bảng và quyền chủ động của giảng viên

Cơ sở dữ liệu lưu cục bộ trong 5 bảng liên kết khóa ngoại: `users` (mã sinh viên, mã băm SHA-256, họ tên, lớp học phần), `problems` (16 đề chuẩn kèm cờ đề bắt buộc `is_mandatory`, mẫu Tầng 2/3 ghim sẵn và câu Tầng 1 tùy chỉnh), `sessions` (trạng thái phiên, chế độ nộp, ảnh OCR, mốc thời gian server), `turns` (toàn bộ từng lượt Tầng 1-2-3, phán quyết SymPy, điểm rubric, cờ mâu thuẫn và cờ chèn lệnh), và `evaluations` (điểm AI đề xuất lưu song song với mức độ, điểm thang 10 và nhận xét do giảng viên chốt cuối). Việc lưu song song hai lớp điểm giúp quá trình chấm có thể kiểm toán lại bất kỳ lúc nào mà không làm mất vết đánh giá gốc của hệ thống.

---

## Phần 4. Minh họa chức năng sản phẩm thực tế

Toàn bộ giao diện Web App được xây dựng theo ngôn ngữ thiết kế LMS sáng sủa (nền trắng cho vùng nhập liệu, nền xanh nhạt `#F1F9FC` cho vùng đề bài và tài liệu đọc, màu nhấn `#00629B`, ba mức hiểu đi kèm đồng thời tên nhãn, màu tách biệt cho người mù màu và biểu tượng ba cột). Các hình ảnh dưới đây được trích trực tiếp từ video ghi màn hình sản phẩm thật chạy Gemini API (`docs/pitch/Socra_Demo_Backup.mp4`, độ phân giải Full HD 1920×1080).

### 4.1. Giảng viên thiết lập danh sách lớp và ghim câu hỏi bắt buộc

Trước giờ kiểm tra trên lớp, giảng viên mở Dashboard và thực hiện hai bước chuẩn bị ngay trên trình duyệt. Tại tab Danh sách sinh viên (Hình 2a), thầy cô ghi danh sinh viên vào lớp học phần, ví dụ thêm sinh viên Phạm Gia Bảo (`SV2024_Bao`, lớp `K69-CNTT01`) để danh sách lớp cập nhật lên 8 sinh viên; khi sinh viên nhập đúng mã ở màn hình thi, hệ thống tự nhận diện lớp và hồ sơ. Tại tab Câu hỏi bắt buộc (Hình 2b), giảng viên đánh dấu đề Đại số `ALG_04` là bài bắt buộc hỏi, đồng thời ghim cố định biến thể Tầng 2 (`ALG_04_V1`, bẫy `EDGE_28`) và biến thể Tầng 3 (`ALG_04_V3`, định lý Kronecker-Capelli) để bảo đảm cả lớp được đánh giá nhất quán trên đúng câu trọng tâm.

![Hình 2. Giao diện Giảng viên thiết lập danh sách lớp và ghim câu hỏi bắt buộc cho đề ALG_04](report_assets/fig2_teacher_setup.png)

*Hình 2. Giao diện quản trị của Giảng viên trước buổi thi: (a) ghi danh sinh viên `SV2024_Bao` vào lớp `K69-CNTT01` trên tab Danh sách sinh viên; (b) đánh dấu đề `ALG_04` bắt buộc hỏi và ghim cố định biến thể Tầng 2 (`ALG_04_V1`) cùng Tầng 3 (`ALG_04_V3`).*

### 4.2. Luồng Sinh viên môn Đại số (`ALG_04`): đối chiếu ca Hiểu thật và ca ngụy biện `EDGE_28`

Với cùng bài toán `ALG_04` (tìm tham số `m` để hệ phương trình tuyến tính 3 ẩn có nghiệm duy nhất), giao diện sinh viên thể hiện rõ khả năng phân tách hai trường hợp trái ngược nhau:

- Trường hợp hiểu bài thật (`SV2024_An`, Hình 3a): Sinh viên nhập đáp án `m ≠ 2` có xem trước công thức LaTeX tức thì, giải thích chuẩn ở Tầng 1 về tính khả nghịch của ma trận `A` (`X = A⁻¹B`, đạt 2/2 điểm) và tính trực tiếp ma trận `A + 2I` ở Tầng 2 (`ALG_04_V1`) ra đúng cặp `(2, 8)`. Hệ thống chốt ngay mức **Hiểu (100%)** chỉ sau 2 tầng trong **31 giây**, không kích hoạt Tầng 3.
- Trường hợp chép đáp án và ngụy biện (`SV2024_Minh`, Hình 3b và 3c): Ở Tầng 1, sinh viên chỉ nêu tên định lý Cramer sơ sài (1/2 điểm). Ở Tầng 2, sinh viên nhập đúng cặp `(2, 8)` khớp 100% với SymPy nhưng viết lập luận sai bản chất `det(A + 2I) = det(A) + det(2I) = 0 + 8 = 8`. Hệ thống phát hiện lỗi cộng định thức, hiện hộp cảnh báo vàng *Đúng đáp số, sai lập luận* và tự động mở Tầng 3 (`ALG_04_V3`). Khi sinh viên tiếp tục làm sai hạng ma trận mở rộng ở Tầng 3, phiên thi kết thúc sau 39 giây với mức **Chưa hiểu (26.5%)** kèm mục *Cần ôn lại* giải thích rõ vì sao `det(A + B) ≠ det(A) + det(B)`.

![Hình 3. Luồng Sinh viên môn Đại số ALG_04 so sánh ca Hiểu thật 100% và ca biên EDGE_28 tự bật Tầng 3](report_assets/fig3_algebra_hieu_vs_edge28.png)

*Hình 3. Minh họa luồng Sinh viên trên đề Đại số `ALG_04`: (a) ca hiểu thật `SV2024_An` chốt Hiểu 100% sau 2 tầng trong 31 giây; (b) ca `EDGE_28` `SV2024_Minh` nhận cảnh báo vàng Đúng đáp số, sai lập luận và tự kích hoạt Tầng 3; (c) kết quả Chưa hiểu 26.5% kèm mục Cần ôn lại chỉ rõ lỗi sai bản chất.*

### 4.3. Luồng Sinh viên môn Giải tích 1 (`CALC_01`): xác nhận OCR và xử lý công bằng ca học thuộc

Trên đề Giải tích 1 `CALC_01` tính `lim(x → 0) (eˣ - 1)/x`, sinh viên Lê Thảo Linh (`SV2024_Linh`) tải ảnh bài nộp giải tích lên hệ thống. Gemini Vision OCR bóc tách đầy đủ 3 bước lời giải kèm nhãn độ tin cậy `Đọc rõ, 98%` và mở màn hình xác nhận để sinh viên tự kiểm tra, chỉnh sửa trực tiếp đáp án hoặc công thức LaTeX nếu máy đọc nhầm ký hiệu (Hình 4a). Đồng hồ 10 phút chỉ bắt đầu đếm khi sinh viên bấm *Xác nhận và bắt đầu*.

Trong phiên vấn đáp, sinh viên trả lời chính xác điều kiện quy tắc L'Hôpital ở Tầng 1 (2/2 điểm), nhưng sang Tầng 2 khi đề biến thể đổi thành `lim(x → 0) (eˣ + 2)/x` làm mất dạng vô định `0/0`, sinh viên vẫn đạo hàm tử và mẫu máy móc ra `1` và bị trọng tài SymPy báo sai ngay lập tức. Hệ thống tự bật Tầng 3 hỏi bài tìm tham số `a` sao cho `lim(x → 0) (eᵃˣ - 1)/x = 2`; sinh viên trả lời đúng `a = 2`. Sau 40 giây, thay vì kết luận oan là chép bài, Socra xếp công bằng ở mức **Chưa chắc (65%)** và ghi cụ thể ở mục *Cần ôn lại* rằng đáp án đúng của Tầng 2 là `DNE` (Hình 4b).

![Hình 4. Luồng Sinh viên môn Giải tích 1 CALC_01 với màn hình xác nhận OCR 98% và phản hồi Cần ôn lại](report_assets/fig4_calculus_ocr_feedback.png)

*Hình 4. Minh họa luồng Sinh viên trên đề Giải tích 1 `CALC_01`: (a) màn hình kiểm tra kết quả Vision OCR 98% cho phép sinh viên đối chiếu và chỉnh sửa LaTeX trước khi đồng hồ 10 phút chạy; (b) kết quả Chưa chắc 65% kèm mục Cần ôn lại (`Đáp án đúng là DNE`) sau khi vướng bẫy mất dạng `0/0` ở Tầng 2 và sửa đúng ở Tầng 3.*

### 4.4. Dashboard Giảng viên: kiểm toán minh chứng và Chốt điểm cuối thang 10

Ở góc nhìn quản lý lớp học, Dashboard Giảng viên đọc trực tiếp dữ liệu từ SQLite và tổng hợp tỉ lệ ba mức Hiểu, Chưa chắc, Chưa hiểu cùng số phiên có cảnh báo cần xem lại. Khi bấm vào một sinh viên, thầy cô có đầy đủ bằng chứng để kiểm toán thay vì chỉ nhìn một điểm số duy nhất:

- Ở tab Các lượt hỏi đáp của `SV2024_Minh` (Hình 5a), màn hình đặt cạnh nhau đáp án sinh viên `(2, 8)`, đáp án chuẩn `(2, 8)`, phán quyết `SymPy: Đúng (3 ms)` cùng ba nhãn cảnh báo `Rubric 0/2`, `Lập luận sai`, `Có mâu thuẫn` và nguyên văn lời giải sai tính chất cộng định thức.
- Ở tab Ảnh và OCR của `SV2024_Linh` (Hình 5b), giảng viên xem lại trực tiếp ảnh bài nộp gốc song song bản OCR đã nhận dạng (98%).
- Ở tab Chốt điểm cuối (Hình 5c), giảng viên chọn kết luận chính thức, nhập điểm thang 10 (`2.5/10` cho Minh, `7/10` cho Linh, `10/10` cho An) và ghi nhận xét sư phạm. Nhãn xanh `Giảng viên đã chốt` cập nhật đồng bộ lên bảng tổng quan cả lớp trong khi dòng `AI ước lượng ban đầu` vẫn được giữ nguyên để phục vụ đối chiếu minh bạch.

![Hình 5. Dashboard Giảng viên kiểm toán minh chứng từng lượt, đối chiếu ảnh OCR và Chốt điểm cuối thang 10](report_assets/fig5_teacher_audit_grade.png)

*Hình 5. Dashboard Giảng viên hỗ trợ kiểm toán và quyết định cuối: (a) xem chi tiết Tầng 2 của `SV2024_Minh` với phán quyết `SymPy: Đúng (3 ms)` song song cảnh báo `Lập luận sai`; (b) đối chiếu ảnh bài nộp gốc ở tab Ảnh và OCR của `SV2024_Linh`; (c) bảng tổng quan 7 phiên toàn lớp sau khi Giảng viên Chốt điểm cuối thang 10 (`2.5/10`, `7/10`, `10/10`) giữ nguyên đề xuất ban đầu của AI.*

---

## Phần 5. Quy trình kiểm thử và kết quả thực nghiệm

### 5.1. Đối chiếu các chỉ tiêu kỹ thuật và kiểm thử tự động (284/284 pass)

Nhóm kiểm thử theo ba lớp liên tiếp: kiểm thử đơn vị ngoại tuyến từng phân hệ bằng `pytest`, đo độ chính xác Vision OCR trên bộ ảnh viết tay thật, và kiểm thử tích hợp đầu cuối (E2E QA) trực tiếp trên Web App nối với Gemini API thật (`gemini-3.5-flash-lite`).

| Hạng mục kiểm thử | Mục tiêu đề xuất | Kết quả đo thực tế | Trạng thái |
| --- | --- | --- | :-: |
| Độ chính xác đọc ảnh viết tay (Vision OCR) | ≥ 90% | **95%** (cỡ mẫu `n = 100` ảnh viết tay thật của Gói 3); độ trễ API thật `2.2-6.0s` | Đạt |
| Tỉ lệ câu biến thể hợp lệ qua trọng tài SymPy | ≥ 80% | **> 92%**; 0% `eval`/`exec`; thời gian parse và chấm `< 1.5s` | Đạt |
| Loại ca cố tình sai & Chống Prompt Injection | 100% | **100%** chặn ca cố tình sai trên SymPy; chặn **4/4** mẫu Prompt Injection Anh/Việt (`EDGE_36-39`) | Đạt |
| Bộ kiểm thử tự động toàn repo (`pytest`, offline) | Pass 100% | **284/284 test pass** (~38s offline): SymPy 208, OCR 31, Core/DB 19, UI/Quản trị GV 16, ML 10 | Đạt |
| QA Web App với Gemini API thật (G6-04) | 0 bug P0, ≤ 10 phút | **0 bug P0**; LLM chấm rubric `1.1-6.6s/lượt`; trọn phiên demo `29-98s` | Đạt |
| Kiểm thử ca biên vận hành thực tế | Xử lý an toàn | Vượt qua ảnh mờ (`BLURRY_IMAGE`), `EDGE_28`, học thuộc, chèn lệnh mềm, gọi trùng `submit_answer` và rớt mạng fallback | Đạt |

### 5.2. Đánh giá mô hình chấm điểm và hiệu chỉnh trọng số ML (Logistic Regression)

Nhóm xây dựng pipeline huấn luyện và đánh giá mô hình Logistic Regression (`src/ml/train_eval.py`) nhằm so sánh khách quan với công thức trọng số đặt tay ở Gói 4. Để tránh tạo ra các con số đẹp giả tạo do rò rỉ dữ liệu cùng một sinh viên giữa tập huấn luyện và tập kiểm tra, toàn bộ quy trình áp dụng kiểm định chéo phân tầng theo nhóm `StratifiedGroupKFold(n_splits=5)` chia tuyệt đối theo `student_code_hash`, xác nhận **0 rò rỉ người dùng** trên cả 5 fold.

> **Công bố minh bạch nguồn dữ liệu:** Báo cáo ML hiện tại được huấn luyện và đánh giá trên **n = 48 phiên mô phỏng có nhãn** xuất từ `SocraEngine` (24 phiên Giải tích 1, 24 phiên Đại số, 16 người dùng ẩn danh chia đều 4 kịch bản `A_TuLam`, `C_DungAICoHieu`, `B_ChepAI`, `D_HocThuoc`), không phải dữ liệu sinh viên thật trên lớp. Do đó, trọng số và hai ngưỡng ML đề xuất (`0.40` / `0.70`) chỉ xuất ra tệp `proposed_model_config.json` để rà soát và **không tự động ghi đè** vào `src/core/scoring.py` cho đến khi có dữ liệu thí điểm lớp thật.

#### So sánh tổng thể Baseline Gói 4 và Logistic Regression (OOF Group CV, n = 48)

| Chỉ số đánh giá | Mục tiêu đề xuất | Baseline Gói 4 (Công thức đặt tay) | Logistic Regression (ML Group CV) |
| --- | :-: | :-: | :-: |
| Tỉ lệ nghi oan nặng (`ChuaHieu` khi thực tế Hiểu) | ≤ 10% | **0.0%** (0/24) | **0.0%** (0/24) |
| Hiểu thật chưa đạt mức `Hieu` (rơi sang `ChuaChac`) | Càng thấp càng tốt | 20.8% (5/24) | **0.0%** (0/24) |
| Độ nhạy nhận diện nhóm Hiểu (`Hieu` khi thực tế Hiểu) | Càng cao càng tốt | 79.2% (19/24) | **100.0%** (24/24) |
| Độ nhạy phát hiện nhóm Chưa hiểu | ≥ 75% | **91.7%** (22/24) | **91.7%** (22/24) |
| Tỉ lệ bắt ca học thuộc (`D_HocThuoc`) | ≥ 60% | **83.3%** (10/12) | **83.3%** (10/12) |
| Tỉ lệ bắt ca chép AI thuần (`B_ChepAI`) | Càng cao càng tốt | **100.0%** (12/12) | **100.0%** (12/12) |
| Binary Accuracy / Binary F1-score | Cải thiện | 85.4% / 0.844 | **95.8%** / **0.960** |
| ROC-AUC tổng thể (Giải tích 1 / Đại số) | Cải thiện | 0.968 (0.969 / 0.965) | **0.985** (**0.972** / **0.993**) |

#### Phân tích kết quả theo môn học, trọng số đặc trưng và ca sai

Kết quả tách riêng theo môn học (Hình 6) cho thấy Logistic Regression cải thiện đồng đều cả hai môn: ở Giải tích 1 (`n = 24`), độ nhạy nhận diện nhóm Hiểu tăng từ 83.3% lên 100.0% (ROC-AUC 0.972); ở Đại số tuyến tính (`n = 24`), độ nhạy nhận diện nhóm Hiểu tăng từ 75.0% lên 100.0% (ROC-AUC 0.993), đồng thời duy trì 0/24 ca nghi oan nặng trên cả hai môn.

![Hình 6. Ma trận nhầm lẫn 3 mức tách riêng theo môn Giải tích 1 và Đại số giữa Baseline và Logistic Regression](report_assets/fig6_ml_confusion_matrix.png)

*Hình 6. Ma trận nhầm lẫn 3 mức tách riêng theo môn Giải tích 1 (`n = 24`) và Đại số tuyến tính (`n = 24`), đối chiếu Baseline Gói 4 (cột trái) với Logistic Regression 5-fold Group CV (cột phải).*

Biểu đồ trọng số chuẩn hóa của Logistic Regression (Hình 7) phản ánh đúng trực giác sư phạm, giúp giảng viên dễ dàng giải trình kết quả phân loại: các tín hiệu khẳng định năng lực hiểu có trọng số dương lớn nhất gồm điểm vượt Tầng 3 (`+1.215`), điểm giải thích Tầng 1 (`+1.017`), lập luận Tầng 2 hợp lệ (`+0.937`) và điểm biến thể Tầng 2 (`+0.824`); ngược lại, các tín hiệu cảnh báo không hiểu mang trọng số âm mạnh là mức trượt Tầng 3 (`-1.003`), cờ ngụy biện `EDGE_28` (`-0.856`) và số cờ mâu thuẫn (`-0.297`).

![Hình 7. Trọng số đặc trưng chuẩn hóa học từ Logistic Regression](report_assets/fig7_ml_feature_weights.png)

*Hình 7. Trọng số đặc trưng chuẩn hóa của mô hình Logistic Regression (dương hướng về Hiểu, âm hướng về Chưa hiểu), cho thấy rõ đóng góp của từng tầng hỏi đáp và cờ ngụy biện `EDGE_28`.*

Trên biểu đồ phân bố xác suất dự đoán ngoài tập huấn luyện theo 4 kịch bản (Hình 8), hai ngưỡng đề xuất `0.40` và `0.70` phân tách sạch 12/12 ca `A_TuLam`, 12/12 ca `C_DungAICoHieu` và 12/12 ca `B_ChepAI`. Báo cáo cũng ghi nhận rõ hai giới hạn cần tiếp tục cải thiện trên dữ liệu lớp thật:

1. Còn 2/12 ca thuộc kịch bản `D_HocThuoc` lọt lên mức `Hiểu`: một ca `ALG_04` dính cờ `EDGE_28` ở Tầng 2 nhưng lại làm đúng Tầng 3 (đạt 0.79 ở Baseline và 0.81 ở ML), và một ca `CALC_05` giải đúng Tầng 2. Khi tích lũy đủ dữ liệu thí điểm thật, nhóm sẽ cân chỉnh lại hệ số phạt riêng cho cờ `EDGE_28` khi đã xuất hiện lỗi sai bản chất ở Tầng 2.
2. Tỉ lệ bật Tầng 3 tính chung cả tập cân bằng 4 kịch bản là 52.1% (cao hơn mục tiêu ≤ 30% trong đề xuất) do tập dữ liệu chứa tới 25% ca cố tình học thuộc `D_HocThuoc`, nhóm vốn kích hoạt Tầng 3 tới 91.7% để phục vụ việc bóc tách học vẹt. Nếu xét riêng nhóm sinh viên tự làm và hiểu bài thật (`A_TuLam`), tỉ lệ phải hỏi thêm Tầng 3 chỉ là **25.0%**, đáp ứng đúng mục tiêu không gây phiền hà cho người học nghiêm túc.

![Hình 8. Phân bố xác suất dự đoán P(Hiểu) ngoài tập huấn luyện theo 4 kịch bản và 2 ngưỡng đề xuất](report_assets/fig8_ml_score_distribution.png)

*Hình 8. Phân bố xác suất dự đoán `P(Hiểu)` ngoài tập huấn luyện (OOF Group CV) theo 4 kịch bản người dùng cùng 2 ngưỡng phân 3 mức đề xuất `Chưa hiểu < 0.40`, `Chưa chắc [0.40, 0.70)`, `Hiểu ≥ 0.70`.*

---

## Phần 6. An toàn, bảo mật, đạo đức AI và quản trị rủi ro

### 6.1. Bốn lớp bảo vệ kỹ thuật và đạo đức học thuật

1. **Thực thi toán học cô lập (0% `eval`/`exec`):** Toàn bộ chuỗi LaTeX do sinh viên nhập hoặc đọc từ ảnh đi qua bộ phân tích cú pháp an toàn có chặn comment `%` và giới hạn thời gian chạy dưới 1.5 giây, loại trừ rủi ro tiêm mã Python và treo máy chủ khi biểu thức phức tạp.
2. **Phòng thủ 3 lớp chống Prompt Injection:** Ở đầu vào ảnh, mô-đun OCR gắn cờ `PROMPT_INJECTION_SUSPECTED` nếu phát hiện chữ viết tay chứa chỉ thị nhắm vào AI. Trước khi vào lõi chấm, `src/core/sanitizer.py` quét 5 nhóm quy tắc tiếng Anh và tiếng Việt (phủ 4/4 ca `EDGE_36-39`), lọc comment `%` và khối `\text{}` chứa lệnh, rồi bọc nội dung bài làm trong thẻ `<student_input>` có thoát ký tự thẻ đóng giả mạo. Quan trọng nhất, đáp số vẫn do SymPy chấm độc lập nên thao túng văn bản không thể thay đổi phán quyết toán học.
3. **Ẩn danh thông tin cá nhân (PII) và bảo mật bí mật hệ thống:** Trước mọi lời gọi API AI ra bên ngoài, `sanitizer.py` tự động thay thế 5 nhóm định danh cá nhân (Email, SĐT Việt Nam, MSSV, CCCD 12 số, họ tên có nhãn). Danh sách họ tên thật chỉ lưu cục bộ trong SQLite của nhà trường; khi xuất dữ liệu CSV cho ML, mã sinh viên được băm một chiều SHA-256 (`student_code_hash`). Bộ quản lý khóa `src/gemini_keys.py` che hoàn toàn API key trong log và thông báo lỗi UI, đồng thời tự xoay vòng pool khóa khi gặp giới hạn `429` hoặc lỗi máy chủ `503`.
4. **Nguyên tắc Human-in-the-loop (AI chỉ gợi ý, giảng viên chốt cuối):** Socra không kết luận sinh viên "gian lận" mà chỉ ước lượng mức độ hiểu bài kèm bằng chứng. Vùng đệm Chưa chắc giảm nguy cơ đánh giá oan, còn quyền xác lập điểm cuối cùng thang 10 hoàn toàn thuộc về giảng viên.

### 6.2. Tổng hợp rủi ro và biện pháp giảm thiểu đã triển khai

| Rủi ro / Hạn chế | Mức độ | Biện pháp giảm thiểu đã triển khai trong sản phẩm |
| --- | :-: | --- |
| AI sinh đề biến thể sai toán học | Cao | Không dùng AI tự do sinh đề lúc thi; 45 mẫu biến thể được lấy mẫu tham số và kiểm định ràng buộc bằng SymPy trước khi hiển thị cho sinh viên. |
| Đọc sai ảnh bài giải viết tay mờ, nghiêng | Cao | OpenCV xoay ảnh, tăng tương phản, gắn cờ `BLURRY_IMAGE`; bắt buộc bước sinh viên tự xem và sửa LaTeX trước khi thi; biểu thức không parse được SymPy sẽ bỏ qua bước kiểm thay vì đoán mò. |
| Nghi oan sinh viên hiểu bài thật | Cao | Có vùng đệm Chưa chắc bật Tầng 3; hàm mục tiêu chọn ngưỡng phạt nặng sai số nghi oan (trọng số 5.0); giảng viên kiểm toán minh chứng và chốt điểm cuối. |
| Sinh viên mở AI khác để trả lời lúc vấn đáp | Cao | Thiết kế cho bối cảnh làm bài 5-10 phút ngay trên lớp có giám sát; đồng hồ 600s khóa phía server; câu Tầng 1 bám vào chính bài sinh viên vừa nộp. |
| Quá tải giới hạn API (`429`/`503`) hoặc rớt mạng | Trung bình | Pool nhiều `GEMINI_API_KEYS` tự xoay vòng; timeout 20s/45s; có chế độ Mock offline và cơ sở dữ liệu dự phòng `docs/pitch/demo_backup.db`. |
| Mô hình ML học vẹt do dữ liệu giai đoạn đầu ít | Trung bình | Chọn Logistic Regression gọn nhẹ, chia Group CV theo `student_code_hash`; giữ Baseline làm mốc và không tự ghi đè `scoring.py` khi chưa có dữ liệu lớp thật. |

---

## Phần 7. Tác động, mô hình bền vững và hướng mở rộng

### 7.1. Giá trị mang lại cho ba nhóm đối tượng

Đối với sinh viên, mỗi phiên vấn đáp 5 đến 10 phút vừa là bài kiểm tra vừa là một lượt tự rà soát kiến thức ngắn gọn: mục *Cần ôn lại* chỉ rõ điều kiện định lý bị thiếu hoặc bước suy luận sai ngay sau khi kết thúc phiên. Đối với giảng viên và trợ giảng, thay vì phải hỏi miệng toàn bộ lớp trong nhiều giờ, thầy cô xem bức tranh 3 mức của cả lớp trên một màn hình và chỉ cần dành thời gian kiểm toán sâu các ca có cảnh báo (`EDGE_28`, mâu thuẫn Tầng 1-2). Đối với nhà trường, hệ thống cung cấp phương thức đánh giá minh bạch, lưu vết đầy đủ và phù hợp với việc hướng dẫn sinh viên sử dụng AI có trách nhiệm.

### 7.2. Mô hình triển khai bền vững

Sau cuộc thi, đội HKT đề xuất triển khai thí điểm miễn phí trên 1 đến 2 lớp đại cương Giải tích 1 và Đại số tuyến tính. Giai đoạn thí điểm có hai mục tiêu cụ thể: đo hiệu quả sư phạm trong điều kiện lớp học thật và thu thập bộ dữ liệu sinh viên thật có nhãn để hiệu chỉnh chính thức bộ trọng số Logistic Regression.

Về chi phí vận hành, khoản chi chính nằm ở API AI và đã được tối ưu sẵn từ kiến trúc: toàn bộ 45 mẫu biến thể được tái sử dụng và sinh tham số cục bộ qua SymPy nên không tốn token tạo đề mới, trong khi khâu OCR và chấm rubric đều dùng mô hình gọn `gemini-3.5-flash-lite` với giới hạn đầu ra 1024 token. Nhờ mã nguồn thuần Python và SQLite gọn nhẹ, câu lạc bộ sinh viên có thể duy trì kho đề và bảo trì hệ thống liên tục qua các khóa học.

### 7.3. Hướng mở rộng sau MVP

1. Mở rộng môn học theo kiến trúc plugin: giữ nguyên lõi vấn đáp 3 tầng, Sanitizer và Dashboard, chỉ bổ sung tệp ngân hàng đề cùng hàm kiểm chứng SymPy riêng cho các môn Đại số tuyến tính nâng cao, Vật lý đại cương và Xác suất Thống kê.
2. Tích hợp hệ thống quản trị học tập (LMS): kết nối Moodle và Google Classroom để tự động đồng bộ danh sách lớp học phần và đẩy điểm cuối đã chốt của giảng viên về bảng điểm môn học.
3. Vấn đáp giọng nói và bản đồ lỗ hổng kiến thức: bổ sung nhận dạng giọng nói tiếng Việt để rút ngắn thao tác gõ giải thích và mở rộng sang kịch bản ôn tập tại nhà, đồng thời khai thác dữ liệu các lượt trả lời sai trong bảng `turns` để gợi ý bài ôn tập cá nhân hóa cho từng sinh viên (kết nối với Hướng 2).

---

## Phần 8. Kết luận

Khi các công cụ AI tạo sinh có thể giải nhanh phần lớn bài tập toán đại cương, bài toán cốt lõi của giáo dục đại học là xác minh mức độ hiểu bài thực chất của sinh viên một cách công bằng và có thể mở rộng theo quy mô lớp. Đội HKT đã xây dựng hoàn chỉnh hệ thống Socra cho hai môn Giải tích 1 và Đại số tuyến tính với đầy đủ 6 gói tính năng chạy thực tế trên Web App kết nối Gemini API thật.

Nhờ kết hợp vấn đáp 2 tầng chuẩn cùng Tầng 3 kích hoạt có điều kiện, trọng tài toán học tất định SymPy (0% `eval`/`exec`), quy trình xác nhận Vision OCR (đạt 95% trên `n = 100` ảnh viết tay thật), hàng rào chống Prompt Injection và ẩn danh PII, cùng Dashboard Giảng viên kiểm toán minh chứng và chốt điểm cuối thang 10, Socra đáp ứng trọn vẹn cả độ tin cậy kỹ thuật (284/284 test pass, 0 bug P0, phiên chạy 29-98 giây) lẫn tiêu chí sư phạm ưu tiên không nghi oan (0.0% nghi oan nặng, ROC-AUC 0.985 trên bộ mô phỏng 5-fold Group CV). Hệ thống sẵn sàng bước vào giai đoạn thí điểm trên các lớp đại cương thực tế ngay sau cuộc thi.

---

## Tài liệu tham khảo

[1] Freeman, J. (2025). *Student Generative AI Survey 2025* (HEPI Policy Note 61). Higher Education Policy Institute. https://www.hepi.ac.uk/reports/student-generative-ai-survey-2025/

[2] OpenAI (2023). *New AI classifier for indicating AI-written text* (cập nhật ngày 20/07/2023). https://openai.com/blog/new-ai-classifier-for-indicating-ai-written-text/

[3] Liang, W., Yuksekgonul, M., Mao, Y., Wu, E., & Zou, J. (2023). GPT detectors are biased against non-native English writers. *Patterns*, 4(7), 100779. https://arxiv.org/abs/2304.02819

---

## Phụ lục A. Kịch bản minh họa chi tiết môn Đại số (`ALG_04` và ca biên `EDGE_28`)

- **Đề bài gốc (`ALG_04`):** Cho hệ phương trình tuyến tính 3 ẩn `x + y = 1`, `(m - 1)x + y = 2`, `2x + y - z = 0`. Tìm điều kiện của tham số `m` để hệ có nghiệm duy nhất.
- **Bài nộp chuẩn:** Tính định thức ma trận hệ số `det(A) = m - 2`, kết luận hệ có nghiệm duy nhất khi `m ≠ 2` (SymPy xác nhận tương đương logic với `m ∈ ℝ \ {2}`).
- **Tầng 1 (hỏi vào bài nộp):** "Tại sao điều kiện `det(A) ≠ 0` lại đảm bảo hệ phương trình tuyến tính vuông có nghiệm duy nhất?"
  - Tiêu chí rubric (2/2): nêu được `det(A) ≠ 0` suy ra ma trận `A` khả nghịch (tồn tại `A⁻¹`), từ đó nghiệm duy nhất là `X = A⁻¹B` (hoặc lập luận tương đương qua hạng ma trận `rank(A) = rank(Ā) = n`).
- **Tầng 2 (biến thể ghim `ALG_04_V1`, bẫy `EDGE_28`):** "Với `m = 2` ở hệ trên, tính hạng `r = rank(A)` và định thức `d = det(A + 2I)` với `I` là ma trận đơn vị cấp 3 (viết dạng cặp `(r, d)`)."
  - Đáp án chuẩn SymPy: `(2, 8)`.
  - Ca hiểu thật (`SV2024_An`): tính trực tiếp ma trận `A + 2I` rồi tính định thức ra `8` → chốt ngay **Hiểu (100%)** trong 31 giây, không bật Tầng 3.
  - Ca ngụy biện (`SV2024_Minh`, `EDGE_28`): nhập đúng `(2, 8)` nhưng giải thích `det(A + 2I) = det(A) + det(2I) = 0 + 8 = 8`. SymPy xác nhận đáp số khớp (3 ms) nhưng LLM rubric bắt sai tính chất cộng định thức → gắn cờ `RIGHT_ANSWER_WRONG_REASONING` và tự động bật Tầng 3.
- **Tầng 3 (biến thể ghim `ALG_04_V3`, định lý Kronecker-Capelli):** "Với `m = 2` ở hệ ban đầu, tìm cặp giá trị `(rank(A), rank(Ā))`, trong đó `Ā` là ma trận mở rộng."
  - Đáp án chuẩn SymPy: `(2, 3)`. Minh trả lời sai `(2, 2)` → kết luận **Chưa hiểu (26.5%)** → Giảng viên đối chiếu minh chứng và chốt **2.5/10**.

---

## Phụ lục B. Kịch bản minh họa chi tiết môn Giải tích 1 (`CALC_01`, OCR và bẫy L'Hôpital)

- **Đề bài gốc (`CALC_01`):** Tính giới hạn `lim(x → 0) (eˣ - 1)/x`.
- **Nộp bài bằng ảnh & xác nhận OCR:** Sinh viên `SV2024_Linh` tải ảnh bài nộp gồm 3 bước (nhận dạng vô định `0/0`, áp dụng L'Hôpital ra `lim(x → 0) eˣ/1`, kết luận `1`). Gemini Vision OCR đọc rõ 3 bước đạt độ tin cậy 98% và hiển thị màn hình cho sinh viên kiểm tra, chỉnh sửa LaTeX trước khi bấm bắt đầu.
- **Tầng 1 (hỏi vào bài nộp):** "Ở bước dùng L'Hôpital, điều kiện nào cho phép em áp dụng quy tắc này?"
  - Sinh viên nêu đầy đủ dạng vô định `0/0` hoặc `∞/∞`, tử và mẫu khả vi gần `x = 0`, đạo hàm mẫu khác 0 và giới hạn tỉ số đạo hàm tồn tại → đạt 2/2 điểm.
- **Tầng 2 (biến thể ghim `CALC_01_V2`, bẫy mất dạng vô định):** "Tính giới hạn `lim(x → 0) (eˣ + 2)/x` (nếu không tồn tại giới hạn hữu hạn hay vô cùng xác định, ghi `DNE`)."
  - Khi `x → 0`, tử tiến tới `3` còn mẫu tiến tới `0` nên không còn dạng `0/0` (giới hạn phải `+∞`, giới hạn trái `-∞`, kết quả là `DNE`). Sinh viên áp L'Hôpital máy móc ra `1` bị SymPy bắt sai ngay lập tức → gắn cờ `HIGH_TIER1_WRONG_TIER2` và tự động bật Tầng 3.
- **Tầng 3 (biến thể ghim `CALC_01_V3`):** "Tìm tham số `a` để `lim(x → 0) (eᵃˣ - 1)/x = 2`."
  - Sinh viên giải đúng `a = 2` (SymPy xác nhận khớp) → hệ thống xếp công bằng **Chưa chắc (65%)** kèm gợi ý *Cần ôn lại: Đáp án đúng Tầng 2 là DNE* → Giảng viên đối chiếu tab Ảnh và OCR và chốt **7.0/10**.
