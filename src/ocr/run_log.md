# Nhật ký chạy thử nghiệm Mốc M4

## 1. Kết quả chạy API thật trên ảnh #1

Lệnh đã chạy:

```powershell
python -m src.ocr.ocr_pipeline tests/ocr/samples/01_calculus_sharp.jpg --subject calculus
```

Output JSON thực tế:

```json
{
  "steps": [
    {
      "step_no": 1,
      "text": "CHƯƠNG 2. PHÉP TÍCH PHÂN HÀM 1 BỊS",
      "latex": "",
      "confidence": 0.99
    },
    {
      "step_no": 2,
      "text": "1) Tích phân bất định:",
      "latex": "",
      "confidence": 0.99
    },
    {
      "step_no": 3,
      "text": "",
      "latex": "58a) \\int \\frac{2x+1}{\\sqrt[5]{x^2+x}} \\, dx \\quad b) \\int 2x e^{x^2+1} \\, dx",
      "confidence": 0.95
    },
    {
      "step_no": 4,
      "text": "Đặt",
      "latex": "t = x^2+x \\implies dt = (2x+1)dx \\quad \\text{Đặt } t = x^2+1 \\implies dt = 2x \\, dx",
      "confidence": 0.9
    },
    {
      "step_no": 5,
      "text": "",
      "latex": "\\implies \\int \\frac{dt}{\\sqrt[5]{t}} = \\frac{5}{4} \\sqrt[5]{t^4} = \\frac{5}{4} \\sqrt[5]{(x^2+x)^4} + C \\implies \\int e^t \\, dt = e^t = e^{x^2+1} + C",
      "confidence": 0.9
    },
    {
      "step_no": 6,
      "text": "",
      "latex": "c) \\int \\tanh x \\, dx = \\int \\frac{\\sinh x}{\\cosh x} \\, dx \\quad d) \\int \\frac{(\\ln x - 1)^2}{x} \\, dx",
      "confidence": 0.9
    },
    {
      "step_no": 7,
      "text": "Đặt",
      "latex": "t = \\sinh x \\implies dt = \\cosh x \\, dx \\quad \\text{Đặt } t = \\ln x \\implies dt = \\frac{1}{x} \\, dx",
      "confidence": 0.9
    },
    {
      "step_no": 8,
      "text": "",
      "latex": "\\implies \\int \\frac{dt}{t} = \\ln |t| + C = \\ln |\\cosh x| + C \\quad = \\int (t-1)^2 \\, dt = \\frac{1}{3}(t-1)^3 = \\frac{1}{3}(\\ln x - 1)^3",
      "confidence": 0.9
    },
    {
      "step_no": 9,
      "text": "",
      "latex": "e) \\int \\frac{\\sin(\\tan x)}{\\cos^2 x} \\, dx = \\int \\frac{\\sin(\\frac{\\sin x}{\\cos x})}{\\cos^2 x} \\, dx \\quad f) \\int \\frac{\\arcsin x}{\\sqrt{1-x^2}} \\, dx",
      "confidence": 0.9
    },
    {
      "step_no": 10,
      "text": "Đặt",
      "latex": "t = \\tan x \\implies dt = \\frac{1}{\\cos^2 x} \\, dx \\quad \\text{Đặt } x = \\sin t \\implies \\int \\frac{t}{\\sqrt{\\cos^2 x}} \\cdot \\cos t \\, dt",
      "confidence": 0.85
    },
    {
      "step_no": 11,
      "text": "",
      "latex": "\\implies \\int \\sin t \\, dt = -\\cos t = -\\cos(\\tan x) \\quad = \\frac{1}{2} t^2 = -\\frac{1}{2} \\sin^2 \\arcsin^2 x",
      "confidence": 0.8
    }
  ],
  "final_answer_latex": "",
  "needs_manual_confirm": false,
  "sympy_unparseable": false,
  "error_flags": []
}
```

## 2. Kết quả chạy `preprocess` trên 5 ảnh mẫu

| Tên ảnh | blur_score | Góc xoay ước lượng | is_blurry |
| --- | ---: | ---: | --- |
| `01_calculus_sharp.jpg` | 1731.26 | 0.00 | False |
| `03_calculs_tilt5.jpg` | 2308.33 | 7.80 | False |
| `05_calculus_tilt15.jpg` | 2530.82 | 12.10 | False |
| `06_calculus_light_blur.jpg` | 266.81 | -1.20 | False |
| `07_calculus_heavy_blur.jpg` | 27.02 | 2.20 | True |

## 3. Hiệu chỉnh `BLUR_THRESHOLD`

- Điểm thấp nhất nhóm **mờ nhẹ** (`06_calculus_light_blur.jpg`): `266.81`
- Điểm cao nhất nhóm **mờ nặng** (`07_calculus_heavy_blur.jpg`): `27.02`
- Hai nhóm tách biệt rõ, không chồng lấn.
- Ngưỡng đề xuất (trung điểm `(266.81 + 27.02) / 2 = 146.915`): **`BLUR_THRESHOLD = 147.0`**.


## 4. Kết quả tinh chỉnh và chốt Giải tích 1 (T4 & T5)

- **Model**: `gemini-3.5-flash-lite`, **`OCR_MOCK`**: `0`, **`enhance`**: `False` (mặc định).
- **Quá trình tinh chỉnh trên `dev`**:
  - `calc-v0` (T3b, 2 lần): Step accuracy **60.53%**, Final match **25.00%**.
  - `calc-v1` (T4 V1, 3 lần): Step accuracy **85.96%**, Final match **100.00%**.
  - `calc-v2` (T4 V2, 3 lần): Step accuracy **92.98%**, Final match **100.00%** (đạt ngưỡng dừng `dev >= 92%`).
- **Kết quả chốt trên `dev` và `test` với `calc-v2` (2026-12-07)**:
  - `final_dev` (`split=dev`, `--repeat 1`): Step accuracy **94.74%** (18/19), Final match **100.00%** (4/4), bước thừa **0**.
  - `final_test` (`split=test`, `--repeat 3`, bản GT trước hiệu chỉnh): Step accuracy trung bình **57.78%** (52/90; từng lần: 56.67% / 60.00% / 56.67%), Final match **100.00%** (12/12), bước thừa **0**.
  - `final_test_v2` (chấm lại từ `final_test/preds` bằng `--from-preds` sau khi hiệu chỉnh `ground_truth.csv` khớp ảnh, không gọi lại API): Step accuracy trung bình **71.60%** (58/81; từng lần: 70.37% / 74.07% / 70.37%), Final match **100.00%** (12/12), Text similarity **0.9225**, bước thừa **0**, ảnh đúng hoàn toàn **0/4** — **FAIL** mục tiêu ≥ 90% trên `test`.
