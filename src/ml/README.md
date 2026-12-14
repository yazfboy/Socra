# Socra — Gói 6: Huấn luyện & Đánh giá ML (`src/ml/`)

Module Gói 6 cung cấp pipeline huấn luyện và đánh giá mô hình **Logistic Regression** cho hệ thống vấn đáp 3 tầng Socra:
1. Đọc file CSV phiên vấn đáp có gán nhãn theo chuẩn **31 cột của `scripts/export_ml_csv.py`** kèm thêm cột `scenario_label`.
2. Quy nhãn nhị phân và chạy **Cross-Validation chia tuyệt đối theo người dùng (`student_code_hash`)** (`StratifiedGroupKFold` / `GroupKFold`) để không rò rỉ dữ liệu cùng sinh viên giữa tập huấn luyện và tập kiểm thử.
3. Chọn **2 ngưỡng phân 3 mức** (`ChuaHieu` / `ChuaChac` / `Hieu`) và so sánh trực tiếp **Baseline Gói 4 (công thức đặt tay)** vs **Logistic Regression (ML)**.
4. Xuất báo cáo Markdown, cấu hình JSON trọng số & 2 ngưỡng đề xuất, biểu đồ PNG và danh sách các ca đoán sai vào thư mục đầu ra `--out`.

> **Lưu ý an toàn:** Pipeline **không bao giờ tự ghi đè** trọng số hay ngưỡng vào `src/core/scoring.py`. Trọng số và 2 ngưỡng chỉ được xuất ra `proposed_model_config.json` để giảng viên / nhóm rà soát trước khi quyết định cập nhật.

---

## 1. Cài đặt thư viện

```powershell
python -m pip install -r requirements.txt
```

Thư viện bổ sung cho Gói 6: `scikit-learn>=1.4.0`, `matplotlib>=3.8.0`.

---

## 2. Định dạng CSV đầu vào

File CSV truyền vào `--csv` cần tuân thủ đúng **31 cột chuẩn** xuất từ `scripts/export_ml_csv.py`, cộng thêm cột nhãn kịch bản `scenario_label` gồm 4 giá trị:

- Nhóm `Hiểu (1)`: `A_TuLam`, `C_DungAICoHieu`
- Nhóm `Chưa hiểu (0)`: `B_ChepAI`, `D_HocThuoc`

Các cột nhận diện sinh viên chỉ dùng mã băm ẩn danh `student_code_hash` (không chứa PII gốc).

---

## 3. Chạy huấn luyện & xuất báo cáo

```powershell
python -m src.ml.train_eval --csv <đường_dẫn_csv> --out <thư_mục_xuất>
```

Các tham số tùy chọn:
- `--source-label <chuỗi>`: nhãn mô tả nguồn dữ liệu ghi vào báo cáo & JSON (tùy chọn).
- `--n-splits <int>`: số fold tối đa cho Group CV theo `student_code_hash` (mặc định `5`).
- `--seed <int>`: seed cố định để tái lập kết quả (mặc định `42`).
- `--label-col <str>`: tên cột nhãn kịch bản (mặc định `scenario_label`).

### Các tệp sinh ra trong `<thư_mục_xuất>`:
- `ml_evaluation_report.md` — Báo cáo đầy đủ (nguồn dữ liệu & cỡ mẫu `n`, tỉ lệ nghi oan, độ nhạy, tỉ lệ bắt `D_HocThuoc`, tỉ lệ bật Tầng 3, thời lượng trung bình, tách riêng Giải tích 1 & Đại số tuyến tính, so sánh Baseline vs ML, bảng ca sai).
- `proposed_model_config.json` — Trọng số chuẩn hóa & thang gốc, tham số scaler, 2 ngưỡng đề xuất (`threshold_chua_chac`, `threshold_hieu`), tóm tắt chỉ số và kết quả kiểm chứng từng fold.
- `confusion_matrix_by_subject.png` — Ma trận nhầm lẫn 3 mức tách riêng theo môn học (Baseline vs ML).
- `feature_weights.png` — Biểu đồ trọng số đặc trưng của Logistic Regression.
- `score_distribution_thresholds.png` — Phân bố xác suất `P(Hiểu)` ngoài tập huấn luyện theo 4 kịch bản cùng 2 ngưỡng phân 3 mức.
- `misclassified_cases.csv` — Bảng chi tiết các ca đoán sai / ca biên (`ChuaChac`).

---

## 4. Chạy kiểm thử tự động

```powershell
python -m pytest tests/test_ml.py -v
```
