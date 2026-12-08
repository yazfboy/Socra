# Socra

Nhóm HKT – Internal Hackathon SoDiTEC 2026  
**Hệ thống vấn đáp hai tầng tự động đánh giá mức độ hiểu bài (Giải tích 1 & Đại số tuyến tính).**

---

## Gói 3 – Đọc ảnh viết tay (Vision LLM OCR)

Module Python độc lập (`src/ocr/`) giúp tiền xử lý ảnh bài giải viết tay và gọi Vision LLM API chuyển thành từng bước giải + LaTeX chuẩn, kèm kiểm tra khả năng parse sang **SymPy** và gắn cờ lỗi chất lượng ảnh (`BLURRY_IMAGE`, `LOW_CONFIDENCE`, `SYMPY_UNPARSEABLE`, `PROMPT_INJECTION_SUSPECTED`, ...).

### Cấu trúc thư mục Gói 3

```text
src/ocr/
├── __init__.py          # Export công khai cho Gói 4 (Backend) & Gói 5 (UI)
├── preprocess.py        # Xoay ảnh EXIF + deskew, tăng tương phản LAB/CLAHE, phát hiện ảnh mờ
├── sympy_validator.py   # Kiểm tra parse LaTeX -> SymPy an toàn (không eval/exec) & so sánh tương đương
├── ocr_pipeline.py      # Hàm chính extract_solution(image_path, subject)
├── eval_ocr.py          # Script đánh giá độ chính xác OCR so với ground_truth.csv (mục tiêu >= 90%)
└── README.md            # Tài liệu kỹ thuật chi tiết của module OCR
data/handwritten_samples/
├── calc_01_binh_01.jpg ... alg_03_binh_01.jpg, calc_05_binh_blur_01.jpg
└── ground_truth.csv     # Đáp án chuẩn cho bộ 8 ảnh test mẫu
tests/
└── test_ocr.py          # Bộ 30 unit tests (pytest)
```

---

## Hướng dẫn cài đặt & sử dụng

### 1. Cài đặt thư viện (Python 3.10+)

```bash
pip install -r requirements.txt
```

### 2. Cấu hình API Key (`.env`)

Tạo file `.env` ở thư mục gốc từ file mẫu `.env.example`:

- **Windows (PowerShell):**
  ```powershell
  Copy-Item .env.example .env
  ```
- **Linux / macOS:**
  ```bash
  cp .env.example .env
  ```

Mở `.env` và điền key theo nhà cung cấp bạn muốn dùng:

- **Google Gemini (mặc định, khuyên dùng):**
  ```env
  OCR_PROVIDER=gemini
  OCR_MODEL=gemini-3.5-flash-lite
  GEMINI_API_KEY=your_gemini_api_key_here
  ```
- **Hoặc OpenAI / gateway OpenAI-compatible (FreeLLMAPI, OpenRouter, ...):**
  ```env
  OCR_PROVIDER=openai
  OCR_MODEL=gpt-4o-mini
  OPENAI_API_KEY=your_api_key_here
  OPENAI_BASE_URL=
  ```

### 3. Chạy thử OCR qua dòng lệnh (CLI)

```bash
# Đọc 1 ảnh bài Giải tích 1
python -m src.ocr.ocr_pipeline data/handwritten_samples/calc_01_binh_01.jpg --subject calculus

# Đọc 1 ảnh bài Đại số tuyến tính
python -m src.ocr.ocr_pipeline data/handwritten_samples/alg_02_binh_01.jpg --subject algebra
```

### 4. Gọi trong code Python (tích hợp cho Gói 4 & Gói 5)

```python
from src.ocr.ocr_pipeline import extract_solution

result = extract_solution(
    image_path="data/handwritten_samples/calc_01_binh_01.jpg",
    subject="calculus",  # "calculus" hoặc "algebra"
)

print(result["steps"])                # [{"step_no", "text", "latex", "confidence"}, ...]
print(result["final_answer_latex"])   # "1"
print(result["needs_manual_confirm"]) # bool
print(result["sympy_unparseable"])    # bool
print(result["error_flags"])          # list[str]
```

### 5. Đánh giá độ chính xác (`eval_ocr.py`)

```bash
python -m src.ocr.eval_ocr \
  --csv data/handwritten_samples/ground_truth.csv \
  --images-dir data/handwritten_samples \
  --out-json eval_report.json
```

### 6. Chạy kiểm thử tự động (`pytest`)

```bash
pytest -v tests/test_ocr.py
```

Xem thêm hợp đồng JSON, ý nghĩa từng cờ trong `error_flags` và hướng dẫn chi tiết tại [`src/ocr/README.md`](src/ocr/README.md).
