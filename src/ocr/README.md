# Socra – Gói 3: Đọc ảnh viết tay (Vision LLM OCR)

Module Python độc lập tiền xử lý ảnh bài làm viết tay và gọi Vision LLM API chuyển bài giải **Giải tích 1 (`calculus`)** và **Đại số (`algebra`)** thành từng bước giải + LaTeX chuẩn, đồng thời kiểm tra khả năng parse sang **SymPy** và gắn cờ lỗi chất lượng ảnh.

## 1. Cấu trúc thư mục

```text
src/ocr/
├── __init__.py          # Export API dùng chung cho Gói 4 / Gói 5
├── preprocess.py        # Xoay ảnh (EXIF + deskew), tăng tương phản (LAB + CLAHE), phát hiện ảnh mờ
├── sympy_validator.py   # Kiểm tra parse LaTeX -> SymPy an toàn (không eval/exec) & so sánh tương đương
├── ocr_pipeline.py      # Hàm chính extract_solution(image_path, subject)
├── eval_ocr.py          # Script đo độ chính xác OCR so với ground_truth.csv (mục tiêu >= 90%)
└── README.md
tests/
└── test_ocr.py          # Bộ pytest kiểm thử toàn bộ pipeline & ca biên
data/handwritten_samples/
├── calc_01_binh_01.jpg ... alg_03_binh_01.jpg, calc_05_binh_blur_01.jpg
└── ground_truth.csv
```

## 2. Cài đặt & Cấu hình API Key

```bash
pip install -r requirements.txt
copy .env.example .env
```

Mở `.env` và điền `GEMINI_API_KEY` (mặc định dùng `gemini-3.5-flash-lite`) hoặc đặt `OCR_PROVIDER=openai` và điền `OPENAI_API_KEY`.

## 3. Cách gọi từ Gói 4 (Backend Core) & Gói 5 (UI)

```python
from src.ocr.ocr_pipeline import extract_solution

result = extract_solution("data/handwritten_samples/calc_01_binh_01.jpg", subject="calculus")
```

**Định dạng `dict` trả về (đúng contract Gói 3):**

```json
{
  "steps": [
    {
      "step_no": 1,
      "text": "Thay x = 0 được dạng vô định 0/0",
      "latex": "\\lim_{x \\to 0} \\frac{e^x - 1}{x}",
      "confidence": 0.96
    }
  ],
  "final_answer_latex": "1",
  "needs_manual_confirm": false,
  "sympy_unparseable": false,
  "error_flags": [],
  "subject": "calculus",
  "meta": {
    "provider": "gemini",
    "model": "gemini-2.5-flash",
    "latency_ms": 1420.5,
    "blur_score": 218.4,
    "deskew_angle": 0.0,
    "avg_confidence": 0.96
  }
}
```

### Ý nghĩa các cờ trong `error_flags`
- `BLURRY_IMAGE`: Ảnh quá mờ (Laplacian variance & Tenengrad dưới ngưỡng).
- `LOW_CONTRAST` / `TOO_DARK` / `BLANK_OR_OVEREXPOSED` / `LOW_RESOLUTION`: Lỗi chất lượng ảnh.
- `LOW_CONFIDENCE`: Độ tin cậy Vision LLM dưới 0.85.
- `SYMPY_UNPARSEABLE`: Biểu thức kết quả cuối (hoặc toàn bộ các bước) không chuyển được sang SymPy → hệ thống bỏ qua bước kiểm SymPy, không đoán.
- `PARTIAL_SYMPY_UNPARSEABLE`: Có một số bước trung gian không parse được SymPy (xem `meta.unparseable_step_nos`).
- `PROMPT_INJECTION_SUSPECTED`: Phát hiện chữ viết tay chứa lệnh nghi ngờ nhắm vào AI chấm.
- `EMPTY_OCR` / `API_ERROR` / `MISSING_API_KEY` / `IMAGE_LOAD_ERROR` / `INVALID_SUBJECT`.

## 4. Chạy thử qua CLI & Đánh giá độ chính xác

### Chạy OCR trên 1 ảnh
```bash
python -m src.ocr.ocr_pipeline data/handwritten_samples/calc_01_binh_01.jpg --subject calculus
```

### Đo độ chính xác trên bộ mẫu `ground_truth.csv`
```bash
python -m src.ocr.eval_ocr \
  --csv data/handwritten_samples/ground_truth.csv \
  --images-dir data/handwritten_samples \
  --out-json eval_report.json
```

### Chạy bộ Unit Test
```bash
pytest -v tests/test_ocr.py
```

## 5. Bàn giao lên repo `https://github.com/yazfboy/Socra`

```bash
git checkout -b feat/goi-3-ocr
git add src/ocr/ tests/test_ocr.py data/handwritten_samples/ .env.example requirements.txt
git commit -m "feat(ocr): implement package 3 handwritten math OCR pipeline"
git push -u origin feat/goi-3-ocr
```
