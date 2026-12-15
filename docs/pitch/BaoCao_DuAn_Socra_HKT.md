# BÁO CÁO HOÀN THIỆN DỰ ÁN: SOCRA (VẤN ĐÁP ĐỂ HIỂU THẬT)

**Đơn vị tổ chức:** Internal Hackathon SoDiTEC 2026
**Chủ đề dự thi:** Hướng 5: Đánh giá mức độ hiểu khi dùng AI bằng vấn đáp và biến thể bài toán
**Tên dự án:** Socra: Vấn đáp để hiểu thật (Socra: Ask to Truly Understand)
**Phiên bản báo cáo:** Bản phát hành hoàn chỉnh (Gói 1–6 cộng Phase 7 LMS, Đa dạng đề và Vòng lặp ôn tập FSRS)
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

## Mục lục

1. Tóm tắt điều hành
2. Phần 1. Bối cảnh và phát biểu bài toán
3. Phần 2. Giải pháp Socra và điểm khác biệt
4. Phần 3. Kiến trúc hệ thống và thiết kế kỹ thuật (Gói 1–6 và Phase 7)
5. Phần 4. Minh họa chức năng sản phẩm thực tế (13 hình sản phẩm và biểu đồ)
6. Phần 5. Quy trình kiểm thử và kết quả thực nghiệm (315/315 pytest và ML Group CV)
7. Phần 6. An toàn, bảo mật, đạo đức AI và quản trị rủi ro
8. Phần 7. Tác động, mô hình bền vững và hướng mở rộng
9. Phần 8. Kết luận
10. Tài liệu tham khảo
11. Phụ lục A. Kịch bản minh họa chi tiết môn Đại số (`ALG_04` và ca biên `EDGE_28`)
12. Phụ lục B. Kịch bản minh họa chi tiết môn Giải tích 1 (`CALC_01`, OCR và bẫy L'Hôpital)

## Tóm tắt điều hành

Các phần mềm phát hiện văn bản do AI viết có độ chính xác thấp và dễ gây nghi oan cho sinh viên. Thay vì cố đoán bài làm có phải do AI tạo ra hay không, đội HKT xây dựng Socra theo Hướng 5 để kiểm chứng trực tiếp mức độ hiểu bài trong hai môn Giải tích 1 và Đại số tuyến tính. Kết quả kiểm tra đồng thời được nối thẳng sang lộ trình ôn tập cá nhân hóa cho từng sinh viên.

Bản phát hành hoàn chỉnh (Gói 1–6 cộng Phase 7) chạy thuần Python 3.12+ trên Streamlit, dùng SQLite 16 bảng, SymPy, OpenCV, Scikit-learn và Gemini `gemini-3.5-flash-lite`, không sử dụng Judge0. Hệ thống áp dụng xác thực phân quyền bằng mật khẩu băm `PBKDF2-HMAC-SHA256` (200.000 vòng, muối 16 byte mỗi tài khoản) và phiên lưu mã băm SHA-256 hết hạn sau 24 giờ. Dữ liệu được cô lập chặt giữa Sinh viên, Giảng viên và giữa các lớp học phần. Giảng viên quản lý riêng Kho đề dùng chung (16 đề tự luận gốc và 24 câu khách quan Trắc nghiệm, Đúng/Sai) với Kho đề riêng theo lớp (`scope='class'`).

Với bài kiểm tra hỗn hợp ở Phase 7, hệ thống chấm tự động phần Trắc nghiệm và Đúng/Sai phía server. Sau đó, bộ chọn lọc 3 tiêu chí (`MANDATORY_TEACHER`, `OBJECTIVE_WEAK_TOPIC`, `HIGH_RISK_OR_WRONG_ESSAY`) chọn tối đa 2 câu tự luận trọng tâm để đưa vào phiên vấn đáp kéo dài tối đa 10 phút. Phiên vấn đáp gồm Tầng 1 hỏi vào bài vừa nộp, Tầng 2 phát bài biến thể đổi giả thiết và Tầng 3 chỉ mở khi có mâu thuẫn, điểm rơi vùng *Chưa chắc* hoặc phát hiện ca ngụy biện `EDGE_28`. Trọng tài SymPy chấm toàn bộ đáp án toán học (0% `eval`/`exec`, dưới 1.5 giây, đủ 10 `check_type`), còn LLM chấm lập luận theo rubric qua Pool `GEMINI_API_KEYS` xoay vòng chịu lỗi `429` và `503`.

Ngay sau bài thi, dữ liệu cập nhật sang Không gian Ôn tập gồm Bản đồ lỗ hổng (`0% ≠ Chưa đủ dữ liệu`) và lịch giãn cách FSRS-4.5 kẹp ngày thi mục tiêu. Sinh viên còn có Kho câu sai riêng và Bài kiểm tra tổng đo tiến bộ Trước/Sau. Trên Dashboard, giảng viên kiểm toán từng lượt hỏi đáp, xem ảnh viết tay gốc và chốt điểm cuối thang 10.

Các chỉ số đo thực tế xác nhận độ tin cậy của hệ thống. Vision OCR đạt **95%** trên `n = 100` ảnh viết tay thật (độ trễ API thật `2.2–6.0s`). Bộ kiểm thử tự động đạt **315/315 pytest pass** trên đủ 9 phân hệ. SymPy chặn **100%** ca cố tình sai, còn Sanitizer chặn **4/4** mẫu Prompt Injection Anh/Việt và ẩn danh 5 loại PII. Kiểm thử đầu cuối trên Gemini API thật ghi nhận **0 lỗi nghiêm trọng** với thời lượng trọn phiên **29–98 giây**. Ở phần học máy, Logistic Regression chạy `StratifiedGroupKFold(5)` trên tập **mô phỏng có nhãn `n = 48`** gồm 24 Giải tích 1, 24 Đại số và 16 người dùng ẩn danh (0 rò rỉ, chưa ghi đè `scoring.py`). Kết quả giữ tỉ lệ nghi oan nặng ở **0.0%** (`0/24`), độ nhạy Chưa hiểu **91.7%** (`22/24`), bắt học thuộc `D_HocThuoc` **83.3%** (`10/12`) và bắt chép AI `B_ChepAI` **100%**. Độ nhạy Hiểu tăng từ `79.2%` lên **100.0%**, F1 đạt `0.960`, Binary Accuracy đạt `95.8%` và ROC-AUC đạt **0.985**.

## Phần 1. Bối cảnh và phát biểu bài toán

### 1.1. Thực trạng đánh giá toán đại cương trong bối cảnh AI tạo sinh

Sinh viên năm nhất và năm hai học Giải tích 1 và Đại số tuyến tính thường làm nhiều bài tập về giới hạn, đạo hàm, tích phân, định thức, hạng ma trận và hệ phương trình tuyến tính. Các mô hình AI tạo sinh hiện nay giải xong phần lớn dạng bài này trong vài giây. Theo khảo sát Student Generative AI Survey 2025 của Higher Education Policy Institute (HEPI), **92%** sinh viên đại học đã dùng AI và **88%** dùng AI vào các hoạt động đánh giá học tập [1]. Bài nộp đúng đáp số vì vậy không còn đủ căn cứ để kết luận người nộp hiểu bài.

Hướng dùng phần mềm phát hiện văn bản AI cũng bộc lộ hạn chế lớn. Tháng 7/2023, OpenAI phải ngừng công cụ AI Classifier vì độ chính xác chỉ đạt **26%** [2]. Cùng năm đó, nhóm nghiên cứu Đại học Stanford công bố trên tạp chí *Patterns* cho thấy các bộ phát hiện văn bản GPT báo sai tới **61.3%** với người viết tiếng Anh không phải bản ngữ [3]. Trong môn Toán, lời giải ngắn gọn và chuẩn hóa theo công thức nên rất ít dấu vết ngôn ngữ, khiến việc đoán nguồn gốc AI càng dễ gây nghi oan.

Vấn đáp trực tiếp giữa giảng viên và sinh viên cho độ tin cậy cao vì thầy cô hỏi thẳng vào bước biến đổi và đổi nhanh giả thiết. Tuy vậy, nếu mỗi sinh viên cần tối thiểu 5 phút hỏi miệng, một lớp đại cương 100 sinh viên tốn hơn **8 giờ** liên tục. Giảng viên và trợ giảng không thể duy trì phương pháp thủ công này qua nhiều lớp đại cương trong cùng học kỳ.

Ngoài khâu kiểm tra, nhiều nền tảng LMS hiện nay dừng lại ngay sau khi báo điểm. Sinh viên biết tổng điểm nhưng không rõ mình hổng ở chuyên đề nào. Thậm chí nhiều hệ thống tính cả câu bỏ trống hoặc chưa học thành 0%, làm sai lệch mức đánh giá năng lực. Khi thiếu lịch ôn tập giãn cách nối liền với kết quả chấm thật, lỗi sai cũ thường lặp lại vào kỳ thi cuối kỳ.

### 1.2. Đối tượng chịu tác động

Sinh viên năm nhất và năm hai là nhóm chịu ảnh hưởng đầu tiên. Việc chép lời giải sẵn từ AI dễ tạo cảm giác đã làm xong bài, nhưng thực chất để lại lỗ hổng kiến thức nền ở Giải tích 1 và Đại số mà bản thân không tự phát hiện kịp trước kỳ thi.

Giảng viên và trợ giảng chịu áp lực trực tiếp về thời gian và bằng chứng chấm điểm. Thầy cô cần quản lý nhiều lớp học phần, giữ riêng bộ đề của từng lớp, lọc nhanh những ca cần kiểm toán và giữ quyền chốt điểm cuối có cơ sở đối chiếu rõ ràng.

Ở cấp nhà trường, ban đào tạo cần một quy trình đánh giá công bằng và dễ triển khai trên lớp đại cương. Quy trình đó phải lưu vết minh chứng cục bộ, bảo vệ thông tin cá nhân sinh viên (PII) và khuyến khích người học dùng AI đúng cách thay vì đặt ra lệnh cấm khó kiểm soát.

### 1.3. Phát biểu bài toán

Socra giải quyết trọn vòng đánh giá và ôn tập cho hai môn Giải tích 1 và Đại số tuyến tính. Đầu vào gồm tài khoản theo lớp học phần, đề thi hỗn hợp (Trắc nghiệm, Đúng/Sai, Tự luận) hoặc đề tự luận đơn lẻ kèm biểu thức SymPy. Sinh viên nộp bài bằng LaTeX hoặc ảnh viết tay rồi trả lời phiên vấn đáp 5 đến 10 phút trên lớp.

Đầu ra gồm hai nhánh rõ ràng. Với giảng viên, hệ thống trả kết luận gợi ý ba mức *Hiểu*, *Chưa chắc*, *Chưa hiểu* lưu kèm minh chứng từng lượt hỏi đáp và ảnh gốc để kiểm toán và chốt điểm cuối thang 10. Với sinh viên, hệ thống cập nhật Bản đồ lỗ hổng theo chuyên đề, lịch ôn giãn cách FSRS-4.5, Kho câu sai theo tài khoản và bảng đối chiếu tiến bộ Trước/Sau.

Hệ thống hướng tới bốn mục tiêu định lượng. Trước hết, cần tách công bằng nhóm hiểu thật (kể cả khi có tham khảo AI để học) khỏi nhóm sao chép và học thuộc. Đồng thời, hệ thống giữ tỉ lệ nghi oan nặng dưới 10%, duy trì thời lượng vấn đáp dưới 10 phút và bảo toàn quy tắc `0% ≠ Chưa đủ dữ liệu`.

## Phần 2. Giải pháp Socra và điểm khác biệt

### 2.1. Vấn đáp 2 tầng chuẩn, Tầng 3 điều kiện và chọn lọc câu trọng tâm

Socra mô hình hóa hai câu hỏi quen thuộc của giảng viên Toán trên lớp ("Vì sao em làm bước này?" và "Nếu đổi giả thiết thì kết quả đổi thế nào?") thành phiên vấn đáp tự động dài tối đa 10 phút.

#### Tầng 1: Hỏi trực tiếp vào bài sinh viên vừa nộp

Hệ thống hỏi vào điều kiện áp dụng định lý hoặc lý do thực hiện một bước giải trong chính bài nộp. Chẳng hạn, sinh viên cần nêu điều kiện áp dụng quy tắc L'Hôpital hoặc giải thích vì sao `det(A) ≠ 0` đảm bảo hệ tuyến tính có nghiệm duy nhất. Mô hình ngôn ngữ chấm phần diễn đạt theo rubric thang `0–2`.

#### Tầng 2: Phát bài biến thể đổi giả thiết hoặc điều kiện biên

Hệ thống đưa ra một bài biến thể đổi tham số hoặc làm thay đổi điều kiện biên để kiểm tra khả năng vận dụng. Ở Giải tích 1, đề gốc `lim(x → 0) (eˣ - 1)/x` có dạng `0/0` được đổi thành `lim(x → 0) (eˣ + 2)/x` làm mất dạng vô định. Người áp dụng L'Hôpital máy móc sẽ tính ra `1` và bị SymPy bắt sai ngay vì giới hạn thực tế không tồn tại (`DNE`). Khi sinh viên vượt qua cả hai tầng, phiên thi dừng sớm ở mức *Hiểu*.

#### Tầng 3: Câu đào sâu có điều kiện

Tầng 3 chỉ mở khi phát sinh một trong năm tín hiệu bất thường. Các tín hiệu gồm mâu thuẫn giữa Tầng 1 và Tầng 2 (dấu hiệu học thuộc), điểm sơ bộ rơi vào vùng *Chưa chắc*, lỗi cú pháp chưa đọc được bằng SymPy, hoặc dấu hiệu chèn lệnh. Ngoài ra, ca biên `EDGE_28` (đáp số đúng trên SymPy nhưng lập luận sai tính chất toán học) cũng kích hoạt ngay Tầng 3.

#### Chọn lọc tối đa 2 câu trọng tâm cho bài thi đa định dạng

Ở Phase 7, một đề kiểm tra hỗn hợp gồm Trắc nghiệm, Đúng/Sai và nhiều câu Tự luận. Nếu hỏi vấn đáp tất cả câu tự luận, thời gian sẽ vượt khung 10 phút trên lớp. Socra xử lý bằng bộ chọn lọc 3 tiêu chí rõ ràng, chọn tối đa **2 câu tự luận trọng tâm** theo thứ tự ưu tiên:
1. Câu giảng viên đánh dấu bắt buộc vấn đáp (`MANDATORY_TEACHER`).
2. Câu tự luận thuộc chuyên đề sinh viên vừa làm sai ở phần khách quan (`OBJECTIVE_WEAK_TOPIC`).
3. Câu tự luận sai kết quả sơ bộ trên SymPy hoặc có mức rủi ro cao (`HIGH_RISK_OR_WRONG_ESSAY`).

### 2.2. Nối liền kiểm chứng hiểu thật sang vòng lặp ôn tập FSRS-4.5

Sau khi sinh viên nộp bài thi hoặc hoàn thành phiên vấn đáp, Socra tổng hợp kết quả từ ba nguồn dữ liệu độc lập (`evaluations`, `exam_item_responses`, `comprehensive_tests`) mà không đếm trùng. Từ tập bằng chứng này, hệ thống cập nhật Bản đồ lỗ hổng theo chuyên đề và Lịch ôn giãn cách FSRS-4.5 (4 mức nhớ *Quên, Khó, Tốt, Dễ* kẹp theo ngày thi mục tiêu). Sinh viên còn có Kho câu sai cô lập theo tài khoản cùng Bài kiểm tra tổng chấm 100% phía server để đo tiến bộ Trước/Sau.

### 2.3. So sánh Socra với các nhóm công cụ phổ biến

| Tiêu chí | Công cụ phát hiện AI (Turnitin, GPTZero) | LMS / Trắc nghiệm chấm đáp số (Moodle, Quiz) | Ứng dụng thẻ nhớ (Anki, Quizlet) | Hệ thống Socra (Đội HKT) |
| --- | --- | --- | --- | --- |
| Đối tượng cốt lõi | Đoán nguồn gốc văn bản do AI hay người viết | Chấm đáp số cuối hoặc câu hỏi khách quan | Ôn thẻ nhớ lặp lại thụ động do người học tự tạo | Kiểm chứng hiểu bản chất Toán và nối thẳng sang ôn tập |
| Xử lý sinh viên dùng AI học hiểu | Dễ nghi oan (báo sai 61.3% với người không bản ngữ) | Không phân biệt được chép đáp số với hiểu bài | Không có cơ chế đánh giá bài nộp | Tách bạch nhóm *Dùng AI có hiểu* khỏi *Chép AI* và *Học thuộc* |
| Độ tin cậy chấm Toán | Không kiểm tra tính đúng sai của công thức | Lọt ca trùng đáp số nhưng sai bản chất (`EDGE_28`) | Không có bộ chấm toán | Trọng tài SymPy độc lập (0% AI chấm số) và LLM chấm logic lập luận |
| Phân quyền và Ôn tập sau thi | Không quản lý lớp học phần hay lịch ôn | Quản lý lớp tốt nhưng thiếu lịch ôn giãn cách FSRS | Có lặp lại giãn cách nhưng không biết lỗ hổng thật | RBAC theo lớp, Kho đề riêng, Bản đồ lỗ hổng (`0% ≠ Chưa đủ dữ liệu`) và FSRS-4.5 |
| Quyền quyết định cuối | Trả xác suất khó kiểm chứng | Chấm tự động cố định | Không áp dụng | Lưu trọn minh chứng từng lượt và ảnh gốc; giảng viên chốt điểm cuối thang 10 |

## Phần 3. Kiến trúc hệ thống và thiết kế kỹ thuật (Gói 1–6 và Phase 7)

### 3.1. Kiến trúc tổng quan 5 vùng (không sử dụng Judge0)

Socra dùng chung một lõi Python cho cả Giải tích 1 và Đại số tuyến tính, bỏ toàn bộ thành phần ngoài phạm vi toán đại cương (không dùng Judge0). Kiến trúc hoàn chỉnh gồm năm vùng liên thông như minh họa ở Hình 1.

Vùng 1 là Cổng lớp học và Tiếp nhận bài, đảm nhiệm đăng nhập phân quyền RBAC, bài thi đa định dạng, chọn lọc vấn đáp 3 tiêu chí và đầu vào LaTeX hoặc Vision OCR có xác nhận. Vùng 2 là Lớp lọc an toàn và Ẩn danh (Sanitizer), chặn Prompt Injection và che 5 loại PII trước khi gửi ra API ngoài. Vùng 3 là Động cơ vấn đáp 3 tầng, kết hợp Trọng tài SymPy tất định với LLM chấm rubric qua Pool Key xoay vòng. Vùng 4 gồm cơ sở dữ liệu SQLite **16 bảng**, Vòng lặp ôn tập FSRS-4.5 và mô-đun hiệu chỉnh trọng số ML ngoại tuyến. Vùng 5 là Dashboard Giảng viên để quản lý lớp, kho đề riêng, kiểm toán minh chứng và chốt điểm cuối thang 10.

![Hình 1. Kiến trúc tổng quan hệ thống Socra sau Phase 7](report_assets/fig1_architecture.png)

*Hình 1. Kiến trúc tổng quan hệ thống Socra sau Phase 7 cho hai môn Giải tích 1 và Đại số tuyến tính (không sử dụng Judge0), gồm 5 vùng liên thông từ Cổng lớp học PBKDF2/RBAC, Lớp lọc an toàn Sanitizer, Vấn đáp 3 tầng (SymPy và LLM), Lưu trữ 16 bảng cùng Ôn tập FSRS-4.5 đến Dashboard Kiểm toán và Chốt điểm của Giảng viên.*

### 3.2. Thiết kế chi tiết 9 phân hệ (Gói 1–6 và Phase 7.1–7.3)

Tầng giao diện trong `src/ui/` tuân thủ ranh giới kiến trúc rõ ràng: mọi màn hình chỉ gọi qua cầu nối duy nhất `src/ui/api_client.py`. Bài kiểm tra AST tự động xác nhận không có import trực tiếp `src.core`, `sqlite3`, `sympy`, `google.genai` hay `openai` trong mã giao diện. Các kiểu dữ liệu dùng chung định nghĩa bằng Pydantic tại `src/schemas.py`.

| Phân hệ | Đường dẫn mã nguồn | Thành phần và cơ chế kỹ thuật chính | Thông số kiểm chứng |
| --- | --- | --- | --- |
| Gói 1: Ngân hàng đề và Ca biên | `data/problems/` | `problems_calculus.json`, `problems_algebra.json`, `edge_cases.json`; mỗi đề gồm đề LaTeX, đáp án chuẩn, biểu thức SymPy, `check_type`, bước giải, rubric 0–2 và mẫu biến thể `[[param]]`. | 16 đề tự luận gốc (8 GT1, 8 ĐS), 45 mẫu biến thể (29 T2, 16 T3), 39 ca biên (gồm 4 mẫu Prompt Injection `EDGE_36–39`). |
| Gói 2: Trọng tài SymPy và Sinh biến thể | `src/sympy_judge/` | `safe_parser.py` phân tích LaTeX an toàn (0% `eval`/`exec`, chặn comment `%`, timeout `< 1.5s`); `judge.py` chấm tương đương toán học; `variant_gen.py` lấy mẫu tham số thỏa ràng buộc SymPy. | Đủ 10 `check_type`; biến thể hợp lệ **> 92%**; chặn 100% ca cố tình sai; **208/208** unit test pass. |
| Gói 3: Đọc ảnh viết tay (Vision OCR) | `src/ocr/` | `preprocess.py` (OpenCV xoay EXIF/deskew, CLAHE, lọc ảnh mờ `BLURRY_IMAGE`); `ocr_pipeline.py` gọi `gemini-3.5-flash-lite` (timeout 45s) tách từng bước; `sympy_validator.py` kiểm tra cú pháp SymPy. | Độ chính xác **95%** trên `n = 100` ảnh viết tay thật; API thật `2.2–6.0s`; **31/31** unit test pass. |
| Gói 4: Lõi vấn đáp, DB và An toàn | `src/core/`, `src/gemini_keys.py` | `engine.py` (máy trạng thái 3 tầng và đồng hồ 600s server); `sanitizer.py` (chặn 4/4 Prompt Injection và ẩn danh 5 loại PII); `scoring.py` (công thức điểm và quy tắc `EDGE_28`); `gemini_keys.py` xoay vòng pool key `429`/`503`. | Timeout rubric 20s (`max_output_tokens=1024`); 0% rò rỉ API key trên log và UI; **19/19** unit test pass. |
| Gói 5: Giao diện Web LMS | `src/ui/` | Giao diện nền sáng học thuật (`#00629B`, nền trắng, chữ `#1C1D1F`, 3 mức hiểu kèm màu và nhãn riêng); tách lớp qua `api_client.py`; không gian SV và Dashboard GV 5 tab. | Ẩn `subtopic`, mẫu ghim và đáp án khi thi; chặn gửi trùng `submit_answer`; **16/16** unit test pass. |
| Gói 6: Hiệu chỉnh trọng số ML | `src/ml/`, `scripts/export_ml_csv.py` | Xuất CSV ẩn danh 31 cột (`student_code_hash`, 0 PII); huấn luyện Logistic Regression nhị phân với `StratifiedGroupKFold(5)` và tối ưu 2 ngưỡng 3 mức; xuất JSON tham khảo, không ghi đè `scoring.py`. | 0 rò rỉ người dùng; nghi oan nặng **0.0%**; ROC-AUC **0.985** (`n=48` mô phỏng); **10/10** unit test pass. |
| Phase 7.1: Auth, RBAC và Lớp học | `src/core/auth.py`, `schema.sql`, `db.py` | Băm mật khẩu `PBKDF2-HMAC-SHA256` (`200.000` vòng, muối 16 byte mỗi tài khoản, `hmac.compare_digest`); `auth_sessions` lưu SHA-256 `token_hash` (TTL 24h); quản lý nhiều lớp và ghi danh SV. | Chặn giả mạo vai trò qua URL; đăng xuất thu hồi token và xóa sạch `query_params`; **9/9** test pass. |
| Phase 7.2A: Đa dạng đề và Lọc 3 tiêu chí | `src/core/exam_engine.py`, `objective_questions.json`, `exam_flow.py` | Kho 24 câu khách quan (12 GT1, 12 ĐS; 13 MCQ và 11 Đúng/Sai); tách Kho chung (`shared`) với Kho lớp (`class`); tự suy diễn SymPy đủ 10 `check_type` cho đề riêng; chọn lọc `≤ 2` câu theo 3 tiêu chí. | Ẩn sạch đáp án, rubric và `subtopic` khi thi; cô lập chặt `scope='class'`; **10/10** test pass. |
| Phase 7.2B–7.3: Vòng lặp FSRS và E2E | `src/core/learning_loop.py`, `learning_hub.py`, `app.py` | Bản đồ lỗ hổng gộp 3 nguồn không đếm trùng (`0% ≠ Chưa đủ dữ liệu`); FSRS-4.5 (17 tham số, 4 mức nhớ, kẹp ngày thi); Kho câu sai cô lập SV; Kiểm tra tổng server-side (Trước/Sau mở khi `≥ 2` mốc). | Bảo toàn `is_valid_evidence=0` không vào mẫu số; **9/9** test Learning Loop và **3/3** test E2E liên hoàn pass. |

### 3.3. Chi tiết các cơ chế kỹ thuật trọng tâm

#### 1. Cơ sở dữ liệu SQLite 16 bảng (4 nhóm liên kết khóa ngoại)

Để hệ thống gọn nhẹ, không cần máy chủ cơ sở dữ liệu phức tạp mà vẫn đủ nghiệp vụ LMS và ôn tập, `src/core/schema.sql` tổ chức 16 bảng SQLite chia thành 4 nhóm kèm cơ chế migrate an toàn từ cơ sở dữ liệu cũ.

| Nhóm bảng | Số bảng | Danh sách bảng và vai trò chính |
| --- | :-: | --- |
| Lõi vấn đáp và minh chứng | 5 | `users` (tài khoản, vai trò, mật khẩu băm PBKDF2, mã băm SHA-256), `problems` (16 đề gốc cộng đề riêng theo lớp `scope`/`class_id`, câu bắt buộc, biến thể ghim), `sessions` (trạng thái, ảnh OCR, mốc giờ server), `turns` (lượt T1–T3, phán quyết SymPy, rubric, cờ mâu thuẫn), `evaluations` (gợi ý AI lưu song song điểm thang 10 do giảng viên chốt). |
| Xác thực và Lớp học phần | 3 | `auth_sessions` (chỉ lưu `token_hash` SHA-256, hạn `expires_at`, cờ `revoked`), `classes` (mã lớp duy nhất, môn học, giảng viên phụ trách), `class_enrollments` (quan hệ ghi danh nhiều-nhiều giữa sinh viên và lớp). |
| Bài thi đa định dạng | 5 | `objective_questions` (24 câu dùng chung và câu MCQ, Đúng/Sai riêng theo lớp), `exams` (đề hỗn hợp theo `shared`/`class`), `exam_items` (cấu trúc câu, điểm, cờ `is_mandatory_oral`), `exam_attempts` (lượt làm, điểm khách quan, danh sách câu chọn vấn đáp `oral_selection_json`), `exam_item_responses` (chi tiết câu làm kèm cột `is_valid_evidence`). |
| Vòng lặp ôn tập sau kiểm tra | 3 | `fsrs_cards` (độ bền `stability`, độ khó `difficulty`, số lần ôn `reps`, số lần quên `lapses`, hạn `due_at` theo cặp sinh viên–chuyên đề), `study_goals` (ngày thi mục tiêu `target_exam_date`, hạn mức thẻ/ngày), `comprehensive_tests` (bài kiểm tra tổng chấm phía server và mốc tiến bộ Trước/Sau). |

#### 2. Trọng tài SymPy an toàn đủ 10 `check_type` và tự suy diễn cho đề riêng

Mô-đun `src/sympy_judge/safe_parser.py` không dùng `eval` hay `exec`. Chuỗi LaTeX của sinh viên đi qua bộ phân tích cú pháp an toàn có chặn comment `%` và giới hạn thời gian xử lý dưới `1.5 giây`. Bộ chấm `judge.py` thẩm định tương đương toán học trên đủ **10 `check_type`**.

Ở Giải tích 1, hệ thống hỗ trợ năm kiểu kiểm tra. Ba kiểu đầu là `limit` (giới hạn hữu hạn, vô cùng và `DNE`), `derivative` (đạo hàm) và `definite_integral` (tích phân xác định). Hai kiểu còn lại là `antiderivative` (kiểm tra bằng đạo hàm `simplify(diff(student, x) - integrand) == 0`, bỏ qua hằng số C) và `value` (chấp nhận biểu diễn số tương đương như `0.5` và `1/2`).

Ở Đại số tuyến tính, hệ thống hỗ trợ năm kiểu còn lại. Ba kiểu đầu gồm `matrix` (so sánh từng phần tử), `vector` và `tuple_values` (so sánh bộ giá trị có thứ tự). Hai kiểu chuyên sâu hơn là `condition` (tương đương logic tham số như `m ≠ 2` khớp với `m ∈ ℝ \ {2}`) và `nullspace_basis` (kiểm tra số chiều, độc lập tuyến tính và `A·v = 0` cho mọi cơ sở tương đương).

Khi giảng viên tạo đề tự luận riêng cho lớp (`scope='class'`) chỉ gõ đáp án LaTeX mà để trống biểu thức SymPy, hàm `_derive_safe_sympy_expr` ở Phase 7.2A tự suy diễn và kiểm định biểu thức SymPy an toàn trên đủ cả 10 `check_type`. Nhờ vậy, đề do giảng viên tự soạn vẫn được trọng tài SymPy chấm chính xác như 16 đề gốc.

#### 3. Công thức chấm điểm, quy tắc `EDGE_28` và bất biến `0% ≠ Chưa đủ dữ liệu`

Ở Baseline Gói 4 (`src/core/scoring.py`), điểm tổng hợp nằm trên thang `[0, 1]`. Phiên 2 tầng tính theo `0.40 × Tầng 1 + 0.60 × Tầng 2`; phiên 3 tầng tính theo `0.25 × Tầng 1 + 0.35 × Tầng 2 + 0.40 × Tầng 3`. Ngưỡng phân loại chia làm ba vùng: *Chưa hiểu* dưới `0.45`, *Chưa chắc* từ `0.45` đến dưới `0.75` và *Hiểu* từ `0.75` trở lên.

Quy tắc `EDGE_28` chặn tình huống đoán trúng hoặc tính may rủi. Khi SymPy xác nhận đáp số Tầng 2 đúng nhưng LLM phát hiện lập luận sai tính chất toán học (`reasoning_valid = False`), điểm Tầng 2 bị chặn trần ở `0.40`. Hệ thống gắn cờ `RIGHT_ANSWER_WRONG_REASONING` và tự động mở Tầng 3. Nếu Tầng 3 không đạt trọn `1.0`, chốt chặn an toàn không cho phép xếp mức *Hiểu*.

Ở Phase 7.2B (`src/core/learning_loop.py`), hệ thống bảo toàn hai bất biến sư phạm quan trọng. Thứ nhất là quy tắc **`0% ≠ Chưa đủ dữ liệu`**: khi gộp mức nắm vững từng chuyên đề từ ba nguồn (`evaluations`, `exam_item_responses`, `comprehensive_tests`), các phiên vấn đáp phát sinh từ bài thi hỗn hợp được loại trùng theo `oral_session_id`. Mọi câu bỏ trống, phiên bỏ dở hoặc lỗi cú pháp `parse_error` đều gắn `is_valid_evidence = 0` và `score_ratio = None`, không bao giờ đưa vào mẫu số. Một chuyên đề chỉ hiện `0%` khi sinh viên thực sự đã làm và sai trên ít nhất một bằng chứng hợp lệ.

Thứ hai là lịch giãn cách **FSRS-4.5 kẹp ngày thi mục tiêu**: hệ thống chỉ khởi tạo thẻ FSRS cho các chuyên đề đã có ít nhất một bằng chứng hợp lệ. Mỗi khi sinh viên tự đánh giá theo 4 mức (*Quên = 1*, *Khó = 2*, *Tốt = 3*, *Dễ = 4*), 17 tham số FSRS-4.5 tính lại độ bền `stability`, độ khó `difficulty` và ngày ôn tiếp theo `due_at`. Nếu người học thiết lập ngày thi mục tiêu, khoảng giãn cách được kẹp để mọi lượt ôn diễn ra trước ngày thi.

## Phần 4. Minh họa chức năng sản phẩm thực tế

Toàn bộ Web App dùng giao diện nền sáng chuẩn học thuật (`#FFFFFF`, vùng đề bài `#F1F9FC`, màu nhấn `#00629B`, chữ `#1C1D1F`). Dưới đây là 9 hình ảnh chụp trực tiếp từ sản phẩm thật, phủ trọn cả 5 màn hình mở rộng Phase 7 lẫn 4 cụm màn hình lõi từ video chạy Gemini API thật (`Socra_Demo_Backup.mp4`, Full HD `1920×1080`).

> **Chú thích nguồn ảnh chụp thực tế:** Các ảnh giao diện Phase 7 (Hình 2, Hình 3, Hình 4, Hình 8 và Hình 9) được chụp trực tiếp từ Web App chạy đầy đủ backend thật. Hệ thống chạy thật toàn bộ SQLite 16 bảng, xác thực PBKDF2/RBAC, chấm khách quan phía server, SymPy và FSRS-4.5 ở chế độ offline (`LLM_PROVIDER=mock`). Góc trên phải hiện nhãn `Máy chấm: Mock` vì chỉ giả lập phản hồi LLM để kiểm thử hồi quy ổn định không tốn quota API. Khi vận hành thực tế, hệ thống tắt cờ `mock` để gọi trực tiếp `gemini-3.5-flash-lite`, đúng như ở các hình lõi vấn đáp (Hình 5, Hình 6, Hình 7, Hình 10) và video demo `01:57`.

### 4.1. Đăng nhập bảo mật PBKDF2/RBAC và Không gian LMS của Sinh viên (Phase 7.1)

Khi truy cập ứng dụng, người dùng đăng nhập qua màn hình xác thực phân quyền (Hình 2a). Các nút điền nhanh tài khoản dùng thử (`SV Demo (An)`, `SV Demo (Minh)`, `GV Demo`) giúp kiểm chứng nhanh trong buổi chấm thi nhưng vẫn đi qua đầy đủ quy trình kiểm tra mật khẩu băm `PBKDF2-HMAC-SHA256` (`200.000` vòng) và tạo phiên lưu mã băm SHA-256 trên SQLite.

Sau khi đăng nhập bằng tài khoản Sinh viên, giao diện mở đúng ba khu vực học tập: *Vấn đáp từng bài*, *Bài kiểm tra đa định dạng* và *Ôn tập & Lỗ hổng* (Hình 2b). Thanh trạng thái liệt kê hai lớp học phần đã ghi danh (`MI1111-K69`, `MI1141-K69`), đồng thời backend chặn quyền truy cập Dashboard Giảng viên ngay cả khi người dùng tự sửa tham số trên thanh địa chỉ trình duyệt.

![Hình 2. Màn hình đăng nhập RBAC PBKDF2 và Không gian LMS 3 khu vực của Sinh viên](report_assets/fig_p7_login_lms.png)

*Hình 2. Giao diện xác thực và không gian học tập Phase 7.1: (a) màn hình đăng nhập dùng `PBKDF2-HMAC-SHA256` kèm nút điền nhanh tài khoản dùng thử; (b) không gian LMS của sinh viên Nguyễn Minh An (`SV2024_An`) hiển thị 3 khu vực học tập và 2 lớp học phần đã ghi danh.*

### 4.2. Giảng viên quản trị Lớp học phần và Kho đề riêng theo lớp (Phase 7.1–7.2A)

Dashboard Giảng viên bổ sung hai tab chuyên biệt cho nghiệp vụ quản trị nhiều lớp đại cương. Tại tab **Lớp học phần** (Hình 3a), thầy cô tạo mới lớp theo môn (`MI1111-K69`, `MI1141-K69`) và ghi danh hoặc gỡ sinh viên khỏi lớp.

Tại tab **Kho đề & Bài thi** (Hình 3b), giao diện tách rõ *Kho đề dùng chung* (16 đề tự luận gốc cùng 24 câu Trắc nghiệm và Đúng/Sai) với *Kho đề riêng theo lớp* (`scope='class'`). Khi giảng viên thêm câu Trắc nghiệm, Đúng/Sai hoặc đề Tự luận riêng cho lớp `MI1141-K69` (kèm tùy chọn tự suy diễn SymPy trên 10 `check_type`), hệ thống gắn nhãn cô lập *Sinh viên lớp khác không thể thấy* và kiểm soát chặt ở tầng truy vấn SQLite.

![Hình 3. Dashboard Giảng viên quản lý Lớp học phần và Kho đề riêng theo lớp](report_assets/fig_p7_teacher_classes_bank.png)

*Hình 3. Quản trị lớp và kho đề của Giảng viên (Phase 7): (a) tab Lớp học phần quản lý 2 lớp `MI1111-K69`, `MI1141-K69` và danh sách ghi danh; (b) tab Kho đề riêng theo lớp cho phép tạo câu MCQ, Đúng/Sai và Tự luận có tự suy diễn SymPy, cô lập chặt giữa các lớp.*

### 4.3. Bài kiểm tra đa định dạng và Chọn lọc vấn đáp 3 tiêu chí (Phase 7.2A)

Khi mở bài *Kiểm tra giữa kỳ Đại số tuyến tính* của lớp `MI1141-K69`, sinh viên làm tuần tự ba phần: Trắc nghiệm (MCQ), Đúng/Sai và Tự luận có khung xem trước LaTeX (Hình 4a). Phía trên hiển thị nhãn khóa *Không hiển thị đáp án khi đang thi*; toàn bộ đáp án, rubric và `subtopic` đều bị lược bỏ ngay từ phản hồi backend.

Khi sinh viên nhấn *Nộp bài viết & Chấm tự động*, hệ thống chấm ngay phần khách quan (`2/4 điểm`), mở lời giải chi tiết từng câu và kiểm tra sơ bộ phần tự luận bằng SymPy. Ngay bên dưới, bộ chọn lọc chọn đúng 2 câu tự luận trọng tâm đưa vào phiên vấn đáp (Hình 4b). Đề `ALG_04` gắn nhãn *Bắt buộc (GV)* cùng *Tự luận trọng tâm*, còn đề riêng lớp `PROB_CLS_939B25BA` gắn nhãn *Sai phần khách quan* cùng *Tự luận trọng tâm*. Cách chọn lọc này giữ trọn phiên vấn đáp tiếp nối trong giới hạn 10 phút.

![Hình 4. Bài kiểm tra đa định dạng và Bộ chọn lọc vấn đáp 3 tiêu chí](report_assets/fig_p7_hybrid_exam.png)

*Hình 4. Bài thi đa định dạng Phase 7.2A: (a) màn hình làm bài gồm Phần I Trắc nghiệm, Phần II Đúng/Sai và Phần III Tự luận ẩn sạch đáp án khi đang thi; (b) kết quả chấm khách quan tự động (`2/4 điểm`) và bộ chọn lọc 2 câu tự luận trọng tâm theo đủ 3 tiêu chí để đưa vào vấn đáp.*

### 4.4. Giảng viên ghi danh và ghim câu hỏi bắt buộc trước buổi vấn đáp

Trước buổi kiểm tra trên lớp, giảng viên dùng tab **Danh sách sinh viên** (Hình 5a) để ghi danh nhanh sinh viên mới như Phạm Gia Bảo (`SV2024_Bao`, lớp `K69-CNTT01`) vào danh sách 8 sinh viên. Tại tab **Câu hỏi bắt buộc** (Hình 5b), thầy cô đánh dấu đề Đại số `ALG_04` bắt buộc hỏi và ghim cố định biến thể Tầng 2 (`ALG_04_V1`, bẫy `EDGE_28`) cùng biến thể Tầng 3 (`ALG_04_V3`, định lý Kronecker-Capelli) để cả lớp nhận đúng cặp câu hỏi trọng tâm.

![Hình 5. Giao diện Giảng viên ghi danh sinh viên và ghim câu hỏi bắt buộc ALG_04](report_assets/fig2_teacher_setup.png)

*Hình 5. Thiết lập buổi vấn đáp của Giảng viên (trích từ video chạy Gemini API thật): (a) ghi danh sinh viên `SV2024_Bao` vào lớp `K69-CNTT01`; (b) đánh dấu đề `ALG_04` bắt buộc hỏi và ghim cố định biến thể Tầng 2 (`ALG_04_V1`) cùng Tầng 3 (`ALG_04_V3`).*

### 4.5. Luồng vấn đáp môn Đại số (`ALG_04`): đối chiếu Hiểu thật và ca biên `EDGE_28`

Trên cùng bài toán `ALG_04` (tìm điều kiện tham số `m` để hệ phương trình tuyến tính 3 ẩn có nghiệm duy nhất), lõi vấn đáp 3 tầng tách rõ hai trường hợp trái ngược.

Ở ca hiểu thật (`SV2024_An`, Hình 6a), sinh viên nộp `m ≠ 2` có xem trước LaTeX, đạt `2/2` ở Tầng 1 nhờ giải thích chuẩn tính khả nghịch `X = A⁻¹B`, rồi tính đúng cặp `(2, 8)` ở Tầng 2 (`ALG_04_V1`). Hệ thống chốt ngay **Hiểu (100%)** sau đúng 2 tầng trong **31 giây** và không bật Tầng 3.

Ở ca ngụy biện `EDGE_28` (`SV2024_Minh`, Hình 6b và 6c), Minh chỉ nêu sơ sài tên định lý Cramer ở Tầng 1 (`1/2`). Sang Tầng 2, Minh nhập đúng `(2, 8)` khớp 100% trên SymPy nhưng viết lập luận sai `det(A + 2I) = det(A) + det(2I) = 0 + 8 = 8`. Hệ thống bắt lỗi cộng định thức, hiện cảnh báo vàng *Đúng đáp số, sai lập luận* và mở ngay Tầng 3 (`ALG_04_V3`). Khi Minh tiếp tục tính sai hạng ma trận mở rộng ở Tầng 3, phiên thi kết thúc sau 39 giây ở mức **Chưa hiểu (26.5%)** kèm mục *Cần ôn lại* giải thích vì sao `det(A + B) ≠ det(A) + det(B)`.

![Hình 6. Luồng Sinh viên môn Đại số ALG_04 đối chiếu ca Hiểu thật và ca biên EDGE_28](report_assets/fig3_algebra_hieu_vs_edge28.png)

*Hình 6. Minh họa lõi vấn đáp trên đề Đại số `ALG_04`: (a) ca hiểu thật `SV2024_An` chốt Hiểu 100% sau 2 tầng trong 31 giây; (b) ca `EDGE_28` `SV2024_Minh` nhận cảnh báo vàng Đúng đáp số, sai lập luận và tự kích hoạt Tầng 3; (c) kết quả Chưa hiểu 26.5% kèm mục Cần ôn lại chỉ rõ lỗi bản chất.*

### 4.6. Luồng vấn đáp môn Giải tích 1 (`CALC_01`): xác nhận OCR 98% và xử lý ca học thuộc

Trên bài `CALC_01` tính `lim(x → 0) (eˣ - 1)/x`, sinh viên Lê Thảo Linh (`SV2024_Linh`) tải ảnh bài giải viết tay lên hệ thống. Gemini Vision OCR tách đầy đủ 3 bước lời giải với độ tin cậy `98%` và mở màn hình cho sinh viên kiểm tra, chỉnh sửa công thức LaTeX trước khi nhấn *Xác nhận và bắt đầu* cho đồng hồ 10 phút chạy (Hình 7a).

Ở Tầng 1, Linh nêu đúng điều kiện áp dụng quy tắc L'Hôpital (`2/2`). Tuy nhiên sang Tầng 2, khi đề đổi thành `lim(x → 0) (eˣ + 2)/x` làm mất dạng `0/0`, Linh vẫn đạo hàm tử và mẫu máy móc ra `1` và bị SymPy bắt sai ngay. Tầng 3 tự mở hỏi tìm `a` sao cho `lim(x → 0) (eᵃˣ - 1)/x = 2`; Linh giải đúng `a = 2`. Sau 40 giây, hệ thống xếp công bằng mức **Chưa chắc (65%)** kèm mục *Cần ôn lại* chỉ rõ đáp án đúng Tầng 2 là `DNE` (Hình 7b).

![Hình 7. Luồng Sinh viên môn Giải tích 1 CALC_01 với xác nhận OCR 98% và phản hồi Cần ôn lại](report_assets/fig4_calculus_ocr_feedback.png)

*Hình 7. Minh họa lõi vấn đáp trên đề Giải tích 1 `CALC_01`: (a) màn hình kiểm tra bản Vision OCR 98% cho phép sinh viên tự sửa LaTeX trước khi đồng hồ chạy; (b) kết quả Chưa chắc 65% kèm mục Cần ôn lại (`Đáp án đúng là DNE`) sau khi dính bẫy mất dạng `0/0` ở Tầng 2 và gỡ đúng ở Tầng 3.*

### 4.7. Bản đồ lỗ hổng kiến thức: tách bạch `0%` với `Chưa đủ dữ liệu` (Phase 7.2B)

Trong không gian **Ôn tập & Lỗ hổng**, tab Bản đồ lỗ hổng hiển thị mức nắm vững theo từng chuyên đề của môn học (Hình 8). Trên môn Giải tích 1 của sinh viên `SV2024_An`, ba chuyên đề hiện rõ ba trạng thái tách biệt. *Giới hạn* đạt `100% — Vững` (1 lượt hợp lệ), còn *Đạo hàm* ở mức `0% — Lỗ hổng` (1 lượt hợp lệ làm sai). Riêng *Tích phân* hiển thị nhãn **`Chưa đủ dữ liệu`** kèm ghi chú *1 mục bỏ trống / chưa hoàn tất / lỗi cú pháp (không đưa vào mẫu số)*. Giao diện cho thấy trực quan quy tắc `0% ≠ Chưa đủ dữ liệu` được bảo vệ đến tận màn hình người học.

![Hình 8. Bản đồ lỗ hổng kiến thức Phase 7.2B phân biệt 100%, 0% và Chưa đủ dữ liệu](report_assets/fig_p7_gap_map.png)

*Hình 8. Bản đồ lỗ hổng kiến thức môn Giải tích 1 (Phase 7.2B): chuyên đề Giới hạn đạt `100%`, Đạo hàm ở `0%` do làm sai bằng chứng hợp lệ, còn Tích phân gắn nhãn `Chưa đủ dữ liệu` vì mục bỏ trống bị gắn `is_valid_evidence = 0` và không đưa vào mẫu số.*

### 4.8. Lịch ôn giãn cách FSRS-4.5 và Đối chiếu Kiểm tra tổng Trước/Sau (Phase 7.2B)

Bên cạnh Bản đồ lỗ hổng, hai tab còn lại của Không gian Ôn tập giúp sinh viên tự lấp lỗ hổng và đo tiến bộ định lượng (Hình 9). Ở tab **Lịch ôn FSRS-4.5** trên môn Đại số tuyến tính (Hình 9a), sinh viên đặt ngày thi mục tiêu (`29/12/2026`, còn 14 ngày tới kỳ thi, hạn mức 8 thẻ/ngày). Hệ thống chỉ tạo đúng 3 thẻ FSRS cho 3 chuyên đề đã có dữ liệu hợp lệ (không tạo thẻ cho 2 chuyên đề chưa học), hiển thị độ bền `S`, độ khó `D`, hạn ôn và 4 nút tự đánh giá *Quên / Khó / Tốt / Dễ*.

Ở tab **Kiểm tra tổng Trước/Sau** (Hình 9b), hệ thống chấm 100% phía server và chỉ mở bảng đối chiếu tiến bộ khi sinh viên hoàn tất ít nhất 2 mốc hợp lệ. Ví dụ thực tế ghi nhận điểm tổng tăng từ `0%` lên `66.7%` (`+66.7%`) cùng chi tiết từng chuyên đề, trong khi hai chuyên đề chưa thi (*Hạng ma trận*, *Không gian vectơ*) vẫn giữ nguyên nhãn *Chưa đủ dữ liệu*.

![Hình 9. Lịch ôn giãn cách FSRS-4.5 và Đối chiếu Kiểm tra tổng Trước/Sau Phase 7.2B](report_assets/fig_p7_fsrs_before_after.png)

*Hình 9. Vòng lặp tự học và đo tiến bộ Phase 7.2B môn Đại số tuyến tính: (a) Lịch ôn giãn cách FSRS-4.5 với ngày thi mục tiêu, chỉ tạo 3 thẻ cho chuyên đề có dữ liệu hợp lệ và 4 nút đánh giá mức nhớ; (b) bảng Đối chiếu tiến bộ Trước/Sau (`0% → 66.7%`, `+66.7%`) mở khóa sau 2 mốc kiểm tra tổng hợp lệ.*

### 4.9. Dashboard Giảng viên: kiểm toán minh chứng và Chốt điểm cuối thang 10

Ở góc nhìn kiểm toán lớp học, Dashboard Giảng viên hiển thị thống kê 3 mức hiểu (*Hiểu*, *Chưa chắc*, *Chưa hiểu*) cùng số phiên có cảnh báo cần rà soát. Khi bấm vào một sinh viên, thầy cô kiểm tra đủ ba lớp bằng chứng trước khi quyết định điểm số.

Tại tab **Các lượt hỏi đáp** của `SV2024_Minh` (Hình 10a), giao diện đặt cạnh nhau đáp án `(2, 8)`, phán quyết `SymPy: Đúng (3 ms)` với loạt nhãn cảnh báo `Rubric 0/2`, `Lập luận sai`, `Có mâu thuẫn` và nguyên văn lời giải cộng định thức sai. Tại tab **Ảnh và OCR** của `SV2024_Linh` (Hình 10b), thầy cô đối chiếu trực tiếp ảnh viết tay gốc với bản trích xuất OCR (98%). Cuối cùng, tab **Chốt điểm cuối** (Hình 10c) cho phép giảng viên chốt mức chính thức và điểm thang 10 (`2.5/10` cho Minh, `7/10` cho Linh, `10/10` cho An), đồng thời lưu song song dòng *AI ước lượng ban đầu* để phục vụ hậu kiểm.

![Hình 10. Dashboard Giảng viên kiểm toán minh chứng, đối chiếu ảnh OCR và Chốt điểm cuối thang 10](report_assets/fig5_teacher_audit_grade.png)

*Hình 10. Dashboard Giảng viên kiểm toán và chốt điểm cuối: (a) chi tiết Tầng 2 của `SV2024_Minh` với `SymPy: Đúng (3 ms)` đặt cạnh cảnh báo `Lập luận sai`; (b) đối chiếu ảnh viết tay gốc ở tab Ảnh và OCR của `SV2024_Linh`; (c) bảng tổng quan 7 phiên toàn lớp sau khi Giảng viên Chốt điểm cuối thang 10 (`2.5/10`, `7/10`, `10/10`).*

## Phần 5. Quy trình kiểm thử và kết quả thực nghiệm

### 5.1. Kiểm thử kỹ thuật, OCR và nghiệm thu toàn hệ thống (315/315 pytest pass)

Nhóm tổ chức kiểm thử theo bốn lớp nối tiếp. Hai lớp đầu gồm kiểm thử đơn vị tự động offline trên đủ 9 phân hệ bằng `pytest` và đo độ chính xác Vision OCR trên tập ảnh viết tay thật. Hai lớp tiếp theo là kiểm thử E2E trình duyệt thật trên luồng Phase 7 liên hoàn và kiểm thử đầu cuối trực tiếp trên Web App nối Gemini API thật (`gemini-3.5-flash-lite`).

| Hạng mục kiểm thử | Mục tiêu | Kết quả đo thực tế | Trạng thái |
| --- | --- | --- | :-: |
| Độ chính xác Vision OCR ảnh viết tay | ≥ 90% | **95%** trên `n = 100` ảnh viết tay thật; độ trễ API thật `2.2–6.0s` | Đạt |
| Biến thể hợp lệ qua SymPy và 10 `check_type` | ≥ 80% | **> 92%** mẫu hợp lệ; 0% `eval`/`exec`; `< 1.5s`; tự suy diễn SymPy đủ 10 `check_type` cho đề riêng | Đạt |
| Loại ca cố tình sai và Chống Prompt Injection | 100% | **100%** chặn ca cố tình sai trên SymPy; chặn **4/4** mẫu Prompt Injection Anh/Việt (`EDGE_36–39`) | Đạt |
| Bộ kiểm thử tự động toàn repo (`pytest`, offline) | Pass 100% | **315/315 pytest pass** (SymPy 208, OCR 31, Core 19, UI 16, ML 10, Auth/LMS 9, Exams 10, Learning Loop 9, Phase 7 E2E 3) | Đạt |
| Kiểm thử đầu cuối Web App chạy Gemini API thật | 0 lỗi nghiêm trọng (mức P0), ≤ 10 phút | **0 lỗi nghiêm trọng**; chấm rubric `1.1–6.6s/lượt`; trọn phiên demo **29–98s** | Đạt |
| Bảo mật RBAC, Cô lập lớp và Bất biến FSRS (Phase 7) | 0 rò rỉ, 0 lỗi UI | Chặn 100% truy cập chéo SV/GV và chéo `scope='class'`; bảo toàn `0% ≠ Chưa đủ dữ liệu`; E2E trình duyệt thật 0 lỗi console | Đạt |

### 5.2. Đánh giá mô hình chấm điểm và hiệu chỉnh trọng số ML (Logistic Regression)

Nhóm xây dựng pipeline huấn luyện và đánh giá Logistic Regression (`src/ml/train_eval.py`) để đối chiếu khách quan với công thức trọng số đặt tay ở Gói 4. Toàn bộ quy trình sử dụng kiểm định chéo phân tầng theo nhóm `StratifiedGroupKFold(n_splits=5)` chia theo `student_code_hash`, bảo đảm **0 rò rỉ người dùng** giữa tập huấn luyện và tập kiểm tra trên cả 5 fold.

> **Công bố nguồn dữ liệu ML:** Báo cáo ML dùng tập **mô phỏng có nhãn `n = 48` phiên** xuất từ `SocraEngine`, không phải dữ liệu sinh viên thật trên lớp. Tập dữ liệu gồm 24 phiên Giải tích 1, 24 phiên Đại số và 16 người dùng ẩn danh chia đều 4 kịch bản (`A_TuLam`, `C_DungAICoHieu`, `B_ChepAI`, `D_HocThuoc`). Vì vậy, trọng số và hai ngưỡng ML đề xuất (`0.40` / `0.70`) chỉ xuất ra tệp `proposed_model_config.json` để rà soát và **chưa ghi đè** vào `src/core/scoring.py`.

#### Đối chiếu Baseline Gói 4 và Logistic Regression (OOF Group CV, `n = 48`)

| Chỉ số đánh giá | Mục tiêu đề xuất | Baseline Gói 4 (Công thức đặt tay) | Logistic Regression (ML Group CV) |
| --- | :-: | :-: | :-: |
| Tỉ lệ nghi oan nặng (`ChuaHieu` khi thực tế Hiểu) | ≤ 10% | **0.0%** (0/24) | **0.0%** (0/24) |
| Hiểu thật rơi vào vùng `ChuaChac` (`≠ Hieu` khi thực tế Hiểu) | Càng thấp càng tốt | 20.8% (5/24) | **0.0%** (0/24) |
| Độ nhạy nhận diện nhóm Hiểu (`Hieu` khi thực tế Hiểu) | Càng cao càng tốt | 79.2% (19/24) | **100.0%** (24/24) |
| Độ nhạy phát hiện nhóm Chưa hiểu | ≥ 75% | **91.7%** (22/24) | **91.7%** (22/24) |
| Tỉ lệ bắt ca học thuộc (`D_HocThuoc`) | ≥ 60% | **83.3%** (10/12) | **83.3%** (10/12) |
| Tỉ lệ bắt ca chép AI thuần (`B_ChepAI`) | Càng cao càng tốt | **100.0%** (12/12) | **100.0%** (12/12) |
| Binary Accuracy / Binary F1-score | Cải thiện | 85.4% / 0.844 | **95.8%** / **0.960** |
| ROC-AUC tổng thể (Giải tích 1 / Đại số) | Cải thiện | 0.968 (0.969 / 0.965) | **0.985** (**0.972** / **0.993**) |

#### Phân tích biểu đồ theo môn học, trọng số đặc trưng và giới hạn thực nghiệm

Kết quả tách riêng hai môn (Hình 11) cho thấy Logistic Regression cải thiện đồng đều trên cả hai học phần và giữ nguyên `0/24` ca nghi oan nặng. Ở Giải tích 1 (`n = 24`), độ nhạy Hiểu tăng từ `83.3%` lên `100.0%` với ROC-AUC `0.972`. Ở Đại số tuyến tính (`n = 24`), độ nhạy Hiểu tăng từ `75.0%` lên `100.0%` với ROC-AUC `0.993`.

![Hình 11. Ma trận nhầm lẫn 3 mức theo môn Giải tích 1 và Đại số giữa Baseline và Logistic Regression](report_assets/fig6_ml_confusion_matrix.png)

*Hình 11. Ma trận nhầm lẫn 3 mức tách riêng môn Giải tích 1 (`n = 24`) và Đại số tuyến tính (`n = 24`), đối chiếu Baseline Gói 4 (cột trái) với Logistic Regression 5-fold Group CV (cột phải).*

Biểu đồ trọng số chuẩn hóa của Logistic Regression (Hình 12) giúp giảng viên giải trình trực tiếp từng kết luận. Các tín hiệu hướng về *Hiểu* mang trọng số dương rõ rệt gồm điểm vượt Tầng 3 (`+1.215`), điểm giải thích Tầng 1 (`+1.017`), lập luận Tầng 2 hợp lệ (`+0.937`) và điểm biến thể Tầng 2 (`+0.824`). Ở chiều ngược lại, tín hiệu cảnh báo *Chưa hiểu* mang trọng số âm mạnh gồm mức trượt Tầng 3 (`-1.003`), cờ ngụy biện `EDGE_28` (`-0.856`) và số cờ mâu thuẫn (`-0.297`).

![Hình 12. Trọng số đặc trưng chuẩn hóa của Logistic Regression](report_assets/fig7_ml_feature_weights.png)

*Hình 12. Trọng số đặc trưng chuẩn hóa học từ Logistic Regression (dương hướng về Hiểu, âm hướng về Chưa hiểu), cho thấy rõ đóng góp của từng tầng vấn đáp và cờ ngụy biện `EDGE_28`.*

Trên biểu đồ phân bố xác suất dự đoán theo 4 kịch bản (Hình 13), hai ngưỡng `0.40` và `0.70` phân tách sạch 12/12 ca `A_TuLam`, 12/12 ca `C_DungAICoHieu` và 12/12 ca `B_ChepAI`. Quá trình đánh giá cũng ghi nhận hai giới hạn cần hiệu chỉnh tiếp khi có dữ liệu lớp thật.

Giới hạn thứ nhất là còn 2/12 ca `D_HocThuoc` lọt lên mức *Hiểu*: một ca `ALG_04` dính cờ `EDGE_28` ở Tầng 2 nhưng giải đúng Tầng 3 (`0.79` ở Baseline, `0.81` ở ML), và một ca `CALC_05` giải đúng Tầng 2. Ở bản thí điểm lớp thật, nhóm sẽ bổ sung chốt khóa trần ở mức *Chưa chắc* cho mọi phiên đã phát sinh lỗi bản chất `EDGE_28`, bắt buộc giảng viên kiểm toán thay vì chốt tự động sang *Hiểu*.

Giới hạn thứ hai nằm ở tỉ lệ bật Tầng 3: tính chung trên cả tập cân bằng 4 kịch bản, tỉ lệ này là **52.1%** vì nhóm cố tình học thuộc `D_HocThuoc` chiếm 25% tập và kích hoạt Tầng 3 tới `91.7%` để đào sâu. Tuy nhiên, nếu xét riêng nhóm sinh viên tự làm và hiểu thật (`A_TuLam`), tỉ lệ mở Tầng 3 chỉ là **25.0%**, nằm gọn dưới ngưỡng `≤ 30%` để không làm mất thời gian của người học nghiêm túc.

![Hình 13. Phân bố xác suất dự đoán P(Hiểu) theo 4 kịch bản và 2 ngưỡng đề xuất](report_assets/fig8_ml_score_distribution.png)

*Hình 13. Phân bố xác suất dự đoán `P(Hiểu)` ngoài tập huấn luyện (OOF Group CV) theo 4 kịch bản người dùng cùng 2 ngưỡng phân 3 mức `Chưa hiểu < 0.40`, `Chưa chắc [0.40, 0.70)`, `Hiểu ≥ 0.70`.*

## Phần 6. An toàn, bảo mật, đạo đức AI và quản trị rủi ro

### 6.1. Năm lớp bảo vệ kỹ thuật và đạo đức học thuật

#### Lớp 1: Xác thực mật khẩu và phân quyền cô lập (RBAC)

Mật khẩu được băm bằng `PBKDF2-HMAC-SHA256` với `200.000` vòng lặp, muối ngẫu nhiên 16 byte cho từng tài khoản và so sánh thời gian hằng qua `hmac.compare_digest`. Bảng `auth_sessions` chỉ lưu mã băm SHA-256 `token_hash` có thời hạn 24 giờ; khi đăng xuất, token bị thu hồi ngay và `query_params` được xóa sạch. Mọi truy vấn dữ liệu sinh viên, kho câu sai, bài kiểm tra tổng và kho đề riêng (`scope='class'`) đều khóa quyền ở tầng backend.

#### Lớp 2: Thực thi toán học cô lập (0% `eval`/`exec`)

Toàn bộ chuỗi LaTeX do sinh viên nhập hoặc đọc từ ảnh đi qua bộ phân tích cú pháp an toàn có chặn comment `%` và giới hạn thời gian chạy dưới `1.5 giây`. Thiết kế này loại trừ rủi ro tiêm mã Python hay gây treo máy chủ.

#### Lớp 3: Phòng thủ 3 lớp chống Prompt Injection

Mô-đun OCR gắn cờ `PROMPT_INJECTION_SUSPECTED` nếu phát hiện chữ viết tay chứa chỉ thị nhắm vào AI. Sau đó, `src/core/sanitizer.py` quét 5 nhóm quy tắc tiếng Anh và tiếng Việt (chặn 4/4 ca `EDGE_36–39`), lọc comment `%` cùng khối `\text{}`, rồi bọc nội dung trong thẻ `<student_input>` có thoát thẻ đóng giả mạo. Quan trọng nhất, đáp số toán do SymPy chấm độc lập nên văn bản chèn thêm không thể thay đổi phán quyết toán học.

#### Lớp 4: Ẩn danh thông tin cá nhân (PII) và bảo vệ khóa API

Trước mọi lời gọi API AI ra ngoài, `sanitizer.py` tự che 5 loại PII (Email, SĐT Việt Nam, MSSV, CCCD 12 số và họ tên có nhãn). Mật khẩu, token phiên và danh sách họ tên thật chỉ nằm trên SQLite cục bộ; tệp CSV xuất cho ML dùng mã băm một chiều SHA-256 (`student_code_hash`). Bộ quản lý khóa `src/gemini_keys.py` che API key trên log và giao diện, đồng thời tự xoay vòng pool `GEMINI_API_KEYS` khi gặp lỗi `429` hoặc `503`.

#### Lớp 5: Nguyên tắc Human-in-the-Loop

Socra không gán nhãn "gian lận". Hệ thống chỉ cung cấp ước lượng mức độ hiểu kèm minh chứng từng lượt và ảnh gốc; quyền quyết định điểm cuối thang 10 luôn thuộc về giảng viên.

### 6.2. Ma trận rủi ro và biện pháp giảm thiểu đã triển khai

| Rủi ro / Hạn chế | Mức độ | Biện pháp giảm thiểu đã triển khai trong sản phẩm |
| --- | :-: | --- |
| Lộ đáp án hoặc truy cập chéo dữ liệu giữa lớp và giữa sinh viên | Cao | Khóa RBAC backend bằng token SHA-256; lọc bỏ đáp án, rubric và `subtopic` khi đang thi; cô lập truy vấn `scope='class'` và `user_id`. |
| AI sinh đề biến thể sai toán học | Cao | Không để AI tự do sinh đề lúc thi; 45 mẫu biến thể kiểm định ràng buộc bằng SymPy trước khi phát; đề tự luận riêng của GV tự suy diễn SymPy trên 10 `check_type`. |
| Đọc sai ảnh viết tay mờ, nghiêng | Cao | OpenCV xoay ảnh, tăng tương phản CLAHE, gắn cờ `BLURRY_IMAGE`; bắt buộc màn hình SV xác nhận và sửa LaTeX trước khi tính giờ; không parse được thì bỏ qua thay vì đoán mò. |
| Báo oan lỗ hổng 0% hoặc nghi oan sinh viên hiểu thật | Cao | Bảo toàn `is_valid_evidence=0` không vào mẫu số (`0% ≠ Chưa đủ dữ liệu`); vùng đệm Chưa chắc bật Tầng 3; hàm chọn ngưỡng ML phạt nặng nghi oan; giảng viên chốt điểm cuối. |
| Sinh viên mở tab AI khác khi vấn đáp | Cao | Thiết kế cho kiểm tra nhanh 5–10 phút ngay trên lớp có coi thi; đồng hồ 600s khóa phía server; Tầng 1 bám thẳng bài sinh viên vừa nộp. |
| Quá tải API (`429`/`503`) hoặc rớt mạng khi trình diễn | Trung bình | Pool nhiều `GEMINI_API_KEYS` xoay vòng tự động; timeout `20s`/`45s`; có chế độ `LLM_PROVIDER=mock` offline và cơ sở dữ liệu dự phòng `docs/pitch/demo_backup.db`. |
| Mô hình ML học vẹt do dữ liệu mô phỏng giai đoạn đầu ít | Trung bình | Chọn Logistic Regression gọn nhẹ, chia `StratifiedGroupKFold(5)` theo `student_code_hash`; giữ Baseline trong `scoring.py` và chỉ xuất JSON tham khảo cho đến khi có dữ liệu lớp thật. |

## Phần 7. Tác động, mô hình bền vững và hướng mở rộng

### 7.1. Giá trị thực tiễn cho ba nhóm đối tượng

Sinh viên nhận lợi ích trực tiếp sau mỗi bài kiểm tra: vừa kiểm chứng được năng lực hiểu bản chất, vừa có ngay Bản đồ lỗ hổng và lịch ôn tập FSRS-4.5 kẹp sát ngày thi. Kho câu sai riêng cùng bài kiểm tra tổng Trước/Sau giúp người học tự đo mức tiến bộ qua từng tuần.

Giảng viên và trợ giảng chủ động quản lý nhiều lớp học phần và giữ kho đề riêng theo lớp. Bộ chọn lọc tự động tối đa 2 câu trọng tâm giúp giữ trọn phiên vấn đáp trong 10 phút, để thầy cô dồn thời gian kiểm toán vào những ca có cảnh báo như `EDGE_28` hay mâu thuẫn Tầng 1–2.

Nhà trường có một quy trình đánh giá công bằng, lưu vết minh chứng ngay trên SQLite cục bộ và không để lộ thông tin cá nhân sinh viên ra dịch vụ bên ngoài.

### 7.2. Mô hình triển khai bền vững

Sau cuộc thi, đội HKT đề xuất thí điểm miễn phí trên 1 đến 2 lớp đại cương Giải tích 1 và Đại số tuyến tính. Đợt thí điểm cho phép đo hiệu quả sư phạm thực tế qua mức tăng điểm Trước/Sau ở Không gian Ôn tập, đồng thời thu thập tập dữ liệu sinh viên thật có nhãn để hiệu chỉnh chính thức bộ trọng số Logistic Regression.

Chi phí vận hành được giữ ở mức thấp ngay từ khâu thiết kế. Toàn bộ 45 mẫu biến thể tự luận và 24 câu khách quan đều chạy cục bộ và tái sử dụng qua nhiều khóa mà không tốn token tạo đề. Khâu Vision OCR và chấm rubric chỉ gọi bản gọn `gemini-3.5-flash-lite` với giới hạn `1024` output token. Nhờ mã nguồn thuần Python cùng SQLite 16 bảng không cần hạ tầng máy chủ phức tạp, câu lạc bộ sinh viên có thể duy trì kho đề và vận hành dài hạn.

### 7.3. Hướng mở rộng sau cuộc thi

Hướng mở rộng đầu tiên là bổ sung môn học theo kiến trúc plugin. Hệ thống giữ nguyên lõi vấn đáp 3 tầng, Sanitizer, RBAC, FSRS-4.5 và Dashboard; nhóm chỉ cần thêm tệp ngân hàng đề cùng hàm kiểm chứng SymPy cho Vật lý đại cương, Xác suất Thống kê và Đại số nâng cao.

Hướng tiếp theo là đồng bộ trực tiếp với LMS cấp trường như Moodle và Google Classroom qua API chuẩn. Khi đó, danh sách lớp được nhập tự động và điểm cuối thang 10 do giảng viên chốt sẽ cập nhật thẳng về bảng điểm học phần.

Cuối cùng, nhóm dự kiến tích hợp nhận dạng giọng nói tiếng Việt cho phần giải thích. Sinh viên có thể trả lời miệng nhanh hơn thay vì gõ dài, giúp mở rộng Socra từ bài kiểm tra nhanh trên lớp sang công cụ tự luyện tập tại nhà.

## Phần 8. Kết luận

Đội HKT đã hoàn thiện hệ thống Socra qua toàn bộ 6 gói lõi và Phase 7 mở rộng cho hai môn Giải tích 1 và Đại số tuyến tính. Ứng dụng web thuần Python tích hợp đủ SQLite 16 bảng, xác thực PBKDF2/RBAC và bài thi đa định dạng chọn lọc 3 tiêu chí. Bên dưới là lõi vấn đáp 2+1 tầng kết hợp trọng tài SymPy (0% `eval`/`exec`, 10 `check_type`), Vision OCR có xác nhận, Sanitizer chống Prompt Injection và vòng lặp FSRS-4.5 bảo toàn quy tắc `0% ≠ Chưa đủ dữ liệu`.

Các phép đo định lượng xác nhận độ ổn định của sản phẩm. Vision OCR đạt **95%** trên `n = 100` ảnh thật, **315/315** pytest pass trên đủ 9 phân hệ và Sanitizer chặn **4/4** Prompt Injection. Kiểm thử trên Gemini API thật ghi nhận **0 lỗi nghiêm trọng** với thời lượng phiên **29–98 giây**. Trên tập mô phỏng `n = 48`, mô hình ML Group CV đạt **0.0%** nghi oan nặng và ROC-AUC **0.985**.

Ngay sau vòng Chung kết, đội dự kiến phối hợp với giảng viên Toán đại cương để thí điểm miễn phí trên 1 đến 2 lớp Giải tích 1 và Đại số tuyến tính. Dữ liệu lớp thật có nhãn thu được sẽ dùng để hiệu chỉnh chính thức `scoring.py` và bổ sung khóa trần kiểm toán cho các ca `EDGE_28`.

## Tài liệu tham khảo

[1] Freeman, J. (2025). *Student Generative AI Survey 2025* (HEPI Policy Note 61). Higher Education Policy Institute. https://www.hepi.ac.uk/reports/student-generative-ai-survey-2025/

[2] OpenAI (2023). *New AI classifier for indicating AI-written text* (cập nhật ngày 20/07/2023). https://openai.com/blog/new-ai-classifier-for-indicating-ai-written-text/

[3] Liang, W., Yuksekgonul, M., Mao, Y., Wu, E., & Zou, J. (2023). GPT detectors are biased against non-native English writers. *Patterns*, 4(7), 100779. https://arxiv.org/abs/2304.02819

## Phụ lục A. Kịch bản minh họa chi tiết môn Đại số (`ALG_04` và ca biên `EDGE_28`)

Đề bài gốc (`ALG_04`) cho hệ phương trình tuyến tính 3 ẩn `x + y = 1`, `(m - 1)x + y = 2`, `2x + y - z = 0`, yêu cầu tìm điều kiện của tham số `m` để hệ có nghiệm duy nhất. Bài nộp chuẩn tính định thức ma trận hệ số `det(A) = m - 2` và kết luận hệ có nghiệm duy nhất khi `m ≠ 2` (SymPy xác nhận tương đương logic với `m ∈ ℝ \ {2}`).

Ở Tầng 1, hệ thống hỏi vào chính bài nộp: *"Tại sao điều kiện `det(A) ≠ 0` lại đảm bảo hệ phương trình tuyến tính vuông có nghiệm duy nhất?"*

Để đạt trọn `2/2` điểm theo rubric, sinh viên cần nêu `det(A) ≠ 0` suy ra ma trận `A` khả nghịch (tồn tại `A⁻¹`), từ đó nghiệm duy nhất là `X = A⁻¹B`. Lập luận tương đương qua hạng ma trận `rank(A) = rank(Ā) = n` cũng đạt điểm tối đa.

Ở Tầng 2, hệ thống phát biến thể ghim `ALG_04_V1` (bẫy `EDGE_28`): *"Với `m = 2` ở hệ trên, tính hạng `r = rank(A)` và định thức `d = det(A + 2I)` với `I` là ma trận đơn vị cấp 3 (viết dạng cặp `(r, d)`)."*

Đáp án chuẩn trên SymPy là `(2, 8)`. Sinh viên hiểu thật (`SV2024_An`) tính trực tiếp ma trận `A + 2I` rồi tính định thức ra `8`, nên hệ thống chốt ngay mức **Hiểu (100%)** trong 31 giây mà không mở Tầng 3. Ngược lại, sinh viên `SV2024_Minh` nộp đúng `(2, 8)` nhưng giải thích sai `det(A + 2I) = det(A) + det(2I) = 0 + 8 = 8`. SymPy xác nhận đáp số khớp trong 3 ms, nhưng LLM rubric phát hiện lỗi cộng định thức, gắn cờ `RIGHT_ANSWER_WRONG_REASONING` và tự động mở Tầng 3.

Ở Tầng 3, hệ thống phát biến thể ghim `ALG_04_V3` dựa trên định lý Kronecker-Capelli: *"Với `m = 2` ở hệ ban đầu, tìm cặp giá trị `(rank(A), rank(Ā))`, trong đó `Ā` là ma trận mở rộng."* Đáp án chuẩn là `(2, 3)`. Minh trả lời sai `(2, 2)`, khiến phiên thi kết thúc ở mức **Chưa hiểu (26.5%)**. Sau khi đối chiếu minh chứng từng lượt trên Dashboard, giảng viên chốt điểm cuối **2.5/10**.

## Phụ lục B. Kịch bản minh họa chi tiết môn Giải tích 1 (`CALC_01`, OCR và bẫy L'Hôpital)

Đề bài gốc (`CALC_01`) yêu cầu tính giới hạn `lim(x → 0) (eˣ - 1)/x`. Sinh viên `SV2024_Linh` tải ảnh bài giải viết tay gồm 3 bước: nhận dạng vô định `0/0`, áp dụng L'Hôpital ra `lim(x → 0) eˣ/1` và kết luận `1`. Gemini Vision OCR đọc rõ cả 3 bước với độ tin cậy **98%**, sau đó mở màn hình để sinh viên tự kiểm tra và chỉnh sửa LaTeX trước khi nhấn bắt đầu tính giờ.

Ở Tầng 1, hệ thống hỏi: *"Ở bước dùng L'Hôpital, điều kiện nào cho phép em áp dụng quy tắc này?"*

Linh nêu đủ dạng vô định `0/0` hoặc `∞/∞`, tử và mẫu khả vi gần `x = 0`, đạo hàm mẫu khác `0` và giới hạn tỉ số đạo hàm tồn tại, nên đạt trọn `2/2` điểm.

Ở Tầng 2, hệ thống phát biến thể ghim `CALC_01_V2` (bẫy mất dạng vô định): *"Tính giới hạn `lim(x → 0) (eˣ + 2)/x` (nếu không tồn tại giới hạn hữu hạn hay vô cùng xác định, ghi `DNE`)."*

Khi `x → 0`, tử tiến tới `3` còn mẫu tiến tới `0` nên bài toán không còn dạng `0/0` (giới hạn phải là `+∞`, giới hạn trái là `-∞`, kết quả là `DNE`). Linh áp dụng L'Hôpital máy móc ra `1` và bị SymPy bắt sai ngay. Hệ thống gắn cờ `HIGH_TIER1_WRONG_TIER2` và tự động mở Tầng 3.

Ở Tầng 3, hệ thống phát biến thể ghim `CALC_01_V3`: *"Tìm tham số `a` để `lim(x → 0) (eᵃˣ - 1)/x = 2`."* Linh giải đúng `a = 2` và được SymPy xác nhận khớp. Phiên thi khép lại ở mức **Chưa chắc (65%)** kèm gợi ý *Cần ôn lại: Đáp án đúng Tầng 2 là DNE*. Trên Dashboard, giảng viên đối chiếu tab Ảnh và OCR rồi chốt điểm cuối **7.0/10**.
