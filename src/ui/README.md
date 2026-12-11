# Socra – Gói 5: Web App Streamlit (Sinh viên & Dashboard Giảng viên)

Ứng dụng web học thuật nền sáng (light mode mặc định) được xây dựng thuần Python bằng **Streamlit**, kết nối trực tiếp Backend Gói 4 (`src/core/`) và OCR Gói 3 (`src/ocr/`) thông qua lớp giao tiếp duy nhất `src/ui/api_client.py`.

## 1. Cấu trúc thư mục

```text
.streamlit/
└── config.toml                 # Chủ đề light mode học thuật & ẩn điều hướng tự động
src/ui/
├── __init__.py
├── app.py                      # Điểm vào chính điều hướng Sinh viên & Giảng viên
├── api_client.py               # Lớp giao tiếp duy nhất gọi Backend Gói 4 & OCR Gói 3
├── styles.py                   # Hệ thống màu sắc, typography tiếng Việt, SVG icons & bộ đếm SLA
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

## 3. Luồng sử dụng nhanh (Demo Chung kết)

1. **Sinh viên (`CALC_01` Giải tích 1 hoặc `ALG_04` Đại số)**:
   - Chọn môn, chọn đề trong 16 đề thật Gói 1.
   - Nộp bài bằng **Nhập LaTeX trực tiếp** hoặc **Tải ảnh bài làm viết tay (OCR)** (có bước rà soát, cảnh báo ảnh mờ/SymPy và chỉnh sửa trước khi vào Tầng 1).
   - Hoàn thành phiên vấn đáp Tầng 1 → Tầng 2 (→ Tầng 3 nếu hệ thống phát hiện mâu thuẫn hoặc vùng *Chưa chắc*, kèm đồng hồ đếm ngược 10 phút và đề bài gốc luôn ghim cố định).
   - Nhấn **Hoàn tất phiên** để xem phân loại `Hiểu / Chưa chắc / Chưa hiểu`, điểm tổng hợp và chỗ chưa vững.
2. **Giảng viên**:
   - Chuyển sang cổng **Giảng viên** ở thanh bên trái để xem thống kê cả lớp đọc trực tiếp từ SQLite, lọc theo môn / mức độ / cờ cảnh báo và mở xem đầy đủ minh chứng từng phiên.

## 4. Chạy kiểm thử tự động

```bash
python -m pytest tests/test_ui.py tests/test_sympy_judge.py tests/test_ocr.py tests/test_core.py -v
```
