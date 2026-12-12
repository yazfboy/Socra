# Socra – Gói 5: Web App Streamlit (Sinh viên & Dashboard Giảng viên)

Ứng dụng web học thuật nền sáng (light mode mặc định) được xây dựng thuần Python bằng **Streamlit**, kết nối trực tiếp Backend Gói 4 (`src/core/`) và OCR Gói 3 (`src/ocr/`) thông qua lớp giao tiếp duy nhất `src/ui/api_client.py`.

## 1. Cấu trúc thư mục

```text
.streamlit/
└── config.toml                 # Màu, phông, góc vuông của widget Streamlit & ẩn điều hướng tự động
src/ui/
├── __init__.py
├── app.py                      # Điểm vào chính điều hướng Sinh viên & Giảng viên
├── api_client.py               # Lớp giao tiếp duy nhất gọi Backend Gói 4 & OCR Gói 3
├── styles.py                   # Câu chữ dùng chung, biểu tượng, các khối HTML & bộ đếm SLA
├── theme.css                   # Toàn bộ CSS: màu, phông, bố cục, màn hình hẹp, chuyển động
├── pages/
│   ├── student_flow.py         # Luồng Sinh viên: chọn đề (16 đề), nộp LaTeX/OCR, xác nhận OCR, 3 tầng, kết quả
│   └── teacher_dashboard.py    # Dashboard Giảng viên: thống kê lớp 3 mức (SQLite), bộ lọc & minh chứng chi tiết
└── README.md
```

## 2. Cài đặt & Khởi chạy

Từ thư mục gốc dự án:

```bash
python -m pip install -r requirements.txt
```

### Chạy ở chế độ Mock offline (không cần API key)

PowerShell (Windows):
```powershell
$env:LLM_PROVIDER="mock"
streamlit run src/ui/app.py
```

Bash (Linux/macOS):
```bash
LLM_PROVIDER=mock streamlit run src/ui/app.py
```

### Chạy với API thật (Gemini / OpenAI)

1. Sao chép `.env.example` thành `.env` và điền `GEMINI_API_KEY` (hoặc `OPENAI_API_KEY`), đặt `LLM_PROVIDER=gemini` (hoặc `openai`).
2. Chạy lệnh:
```bash
streamlit run src/ui/app.py
```

Mở trình duyệt tại `http://localhost:8501`.

### Lưu ý khi chạy

- Giao diện đã kiểm trên **Streamlit 1.68.0**. Bản cũ hơn có thể thiếu một số tùy chọn bố cục và chủ đề; kiểm tra bằng `streamlit version`, nâng cấp bằng `python -m pip install -U streamlit`.
- Chạy lệnh từ thư mục gốc dự án, vì Streamlit đọc `.streamlit/config.toml` ở thư mục đang đứng.
- Sửa `config.toml` thì phải tắt và chạy lại ứng dụng. Sửa `theme.css` chỉ cần tải lại trang.
- Phông chữ thường (`Montserrat`) tải từ Google Fonts. Mất mạng thì ứng dụng tự dùng `Source Sans` có sẵn trong Streamlit, tiếng Việt vẫn hiển thị đúng.
- Muốn thử mà không đụng dữ liệu thật, đặt biến `SOCRA_DB_PATH` trỏ tới một file `.db` khác trước khi chạy.

## 3. Quy ước giao diện

Thiết kế theo mẫu Figma "Online Education LMS".

- Nền xanh nhạt là phần để đọc (đề bài, bài đã nộp). Nền trắng là phần để nhập.
- Màu và phông khai báo ở đầu `theme.css` và trong `config.toml`. Đổi thì đổi cả hai file.
- Thanh trên cùng là `st.sidebar` được `theme.css` xếp lại theo chiều ngang.
- Ba mức `Hiểu / Chưa chắc / Chưa hiểu` luôn có chữ và biểu tượng ba cột đi kèm màu.
- Biểu tượng vẽ bằng CSS mask (`.sc-ico-*`) vì `st.html` loại bỏ thẻ `<svg>`.

## 4. Luồng sử dụng nhanh (Demo Chung kết)

1. **Sinh viên (`CALC_01` Giải tích 1 hoặc `ALG_04` Đại số)**:
   - Chọn môn, chọn đề trong 16 đề thật Gói 1.
   - Nộp bài ở thẻ **Nhập đáp án LaTeX** hoặc **Tải ảnh viết tay** (có bước rà soát, cảnh báo ảnh mờ/SymPy và chỉnh sửa trước khi vào Tầng 1).
   - Hoàn thành phiên vấn đáp Tầng 1 → Tầng 2 (→ Tầng 3 nếu hệ thống phát hiện mâu thuẫn hoặc vùng *Chưa chắc*, kèm đồng hồ đếm ngược 10 phút và đề gốc luôn hiển thị).
   - Nhấn **Xem kết quả** để xem phân loại `Hiểu / Chưa chắc / Chưa hiểu`, điểm tổng hợp và chỗ chưa vững.
2. **Giảng viên**:
   - Chọn **Giảng viên** ở thanh trên cùng để xem thống kê cả lớp đọc trực tiếp từ SQLite, lọc theo mức độ / môn / cảnh báo, rồi bấm một dòng trong bảng để xem minh chứng của phiên đó ở bên phải.

## 5. Chạy kiểm thử tự động

```bash
python -m pytest tests/test_ui.py tests/test_sympy_judge.py tests/test_ocr.py tests/test_core.py -v
```
