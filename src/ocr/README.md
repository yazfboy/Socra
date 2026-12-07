# Module OCR Bài Giải Viết Tay (`src/ocr`)

Module đọc ảnh bài giải viết tay (Giải tích 1 và Đại số tuyến tính) bằng Google Gemini Vision API (`google-genai`) và trả về từng bước giải dạng LaTeX theo schema JSON chuẩn.

## Cài đặt

Từ thư mục gốc dự án, cài đặt các thư viện cần thiết:

```bash
python -m pip install -r requirements.txt
```

## Cấu hình `.env`

Sao chép `.env.example` thành `.env` ở thư mục gốc dự án và điền các biến sau:

- `GEMINI_API_KEY`: API key của Google Gemini (bắt buộc khi chạy API thật, dạng `AIza...`).
- `OCR_MODEL`: Tên model Gemini sử dụng (mặc định: `gemini-3.5-flash-lite`).
- `OCR_MOCK`: Đặt `1` để chạy chế độ giả lập (không gọi API), `0` để gọi API thật.
- `OCR_THINKING_LEVEL`: Mức suy luận của model (`low`, `medium`, `high`; mặc định: `low`).
- `OCR_MEDIA_RESOLUTION`: Độ phân giải ảnh gửi lên model (mặc định: `MEDIA_RESOLUTION_HIGH`).
- `OCR_MAX_RETRIES`: Số lần retry khi gặp lỗi mạng, `429` hoặc `503` (mặc định: `2`, khuyến nghị `3` trong `.env`).

> **Lưu ý trên Windows nếu gặp lỗi `401 UNAUTHENTICATED`**: Nếu Windows Environment Variables (User/System) hoặc phiên PowerShell hiện tại đang lưu sẵn một `GEMINI_API_KEY` cũ, Python sẽ ưu tiên biến đó thay vì `.env`. Hãy xóa biến `GEMINI_API_KEY` cũ trong Environment Variables của Windows (hoặc chạy `Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue` trong PowerShell) rồi chạy lại.

## Cách chạy

### 1. Chạy chế độ mock (không cần API key)

```bash
python -m src.ocr.ocr_pipeline tests/ocr/samples/calculus/calc_01_test.jpg --subject calculus --mock
```

### 2. Chạy với Gemini API thật

```bash
python -m src.ocr.ocr_pipeline tests/ocr/samples/calculus/calc_01_test.jpg --subject calculus
```

Giá trị `--subject` hợp lệ: `calculus` hoặc `algebra`. Mặc định `enhance=False` (gửi ảnh gốc đã xoay đúng hướng EXIF); thêm `--enhance` nếu muốn bật deskew + tăng tương phản.

### 3. Chạy tiền xử lý ảnh riêng lẻ

```bash
python -m src.ocr.preprocess tests/ocr/samples/calculus/calc_01_test.jpg --out tmp_out
```

### 4. Chạy unit test

```bash
python -m pytest tests/ocr -v
```

## Đánh giá Giải tích 1

### 1. Cấu trúc ground truth và quy tắc dev/test
- File ground truth chuẩn: `tests/ocr/ground_truth.csv` (UTF-8), gồm các cột `image,problem_id,split,row_type,step_no,text,latex`.
  - `row_type`: `step` (từng dòng trên giấy, `step_no` liên tục từ `1`) hoặc `final` (`step_no` rỗng, tối đa 1 dòng/ảnh).
  - `split`: `dev` hoặc `test`, nhất quán trong cùng một ảnh.
- Quy tắc dev/test:
  - Tập `dev` (`CALC_02`, `CALC_03`, `CALC_05`, `CALC_07`): dùng để chẩn đoán lỗi và tinh chỉnh `PROMPT_CALCULUS`.
  - Tập `test` (`CALC_01`, `CALC_04`, `CALC_06`, `CALC_08`): dùng để đánh giá độc lập.

### 2. Cách chạy `eval_ocr`
- Kiểm tra tính hợp lệ của ground truth:
```bash
python -m src.ocr.eval_ocr --validate --gt tests/ocr/ground_truth.csv --images tests/ocr/samples/calculus
```
- Chạy đánh giá bằng API thật (`OCR_MOCK=0`):
```bash
python -m src.ocr.eval_ocr --gt tests/ocr/ground_truth.csv --images tests/ocr/samples/calculus --split dev --repeat 3 --out tmp_eval_dev
```
- Chấm lại từ dự đoán đã lưu (không gọi API):
```bash
python -m src.ocr.eval_ocr --from-preds tmp_eval_dev/preds --gt tests/ocr/ground_truth.csv --split dev --out tmp_eval_dev
```

## Lưu ý sử dụng & Hạn chế đã biết

1. **Cách chụp ảnh**: Mỗi ảnh chỉ nên chụp hoặc cắt gọn **1 bài giải (1 ý hoàn chỉnh)** trên nền rõ nét, đủ sáng; tránh chụp nhiều bài dày đặc trên cùng một trang hoặc để dính chữ/bài cắt dở ở mép ảnh để đạt độ chính xác cao nhất.
2. **Lỗi `503 UNAVAILABLE`**: Đây là lỗi quá tải tạm thời từ máy chủ Google Gemini (không phải lỗi máy local hay lỗi code). Khi gặp lỗi này, hãy đợi 5–10 giây rồi chạy lại, dùng `OCR_MODEL=gemini-3.5-flash-lite` với `OCR_THINKING_LEVEL=low`, tăng `OCR_MAX_RETRIES=3` (hoặc `4`), hoặc dùng cờ `--mock` khi kiểm thử offline.
3. **Các lỗi OCR còn tồn tại ở Giải tích 1**: Trên tập chẩn đoán với `calc-v3`, model đôi khi bỏ sót dấu nhân nhỏ (`\cdot`), bỏ sót dấu `=` ở dòng kết luận ngắn, hoặc tự sửa nhẹ biểu thức viết nhầm trên giấy khi `OCR_THINKING_LEVEL` đặt quá cao.
