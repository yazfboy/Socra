# Socra – Gói 4: Lõi hệ thống (Backend Core)

Module lõi (`src/schemas.py`, `src/core/`, `scripts/export_ml_csv.py`) tích hợp hoàn chỉnh **Gói 1** (Ngân hàng đề & Rubric), **Gói 2** (Trọng tài SymPy & Bộ sinh biến thể), **Gói 3** (Vision LLM OCR) và **SQLite 5 bảng** thành Backend vấn đáp 3 tầng chạy E2E.

## 1. Cấu trúc file bàn giao

```text
src/
├── schemas.py                 # Khóa kiểu dữ liệu chung (subject: "calculus" | "algebra")
└── core/
    ├── __init__.py            # Public exports cho Gói 5 (UI) & CLI
    ├── schema.sql             # 5 bảng SQLite: users, problems, sessions, turns, evaluations
    ├── db.py                  # Lớp truy cập SQLite an toàn + seed 16 đề Gói 1
    ├── sanitizer.py           # Chống prompt injection (EDGE_36–EDGE_39) & ẩn danh PII
    ├── scoring.py             # Công thức trọng số 2/3 tầng -> Hieu | ChuaChac | ChuaHieu
    ├── prompts.py             # Prompt chấm rubric có rào <student_input> chống chèn lệnh
    ├── engine.py              # State machine 3 tầng: start_session, submit_answer, finish_session
    └── cli.py                 # Chạy thử 1 phiên vấn đáp thật hoặc --demo E2E qua CLI
scripts/
└── export_ml_csv.py           # Xuất log phiên ẩn danh từ SQLite ra CSV sạch cho Gói 6 ML
tests/
└── test_core.py               # Bộ pytest kiểm thử toàn diện G4-01 -> G4-05
```

## 2. Chạy nhanh qua CLI & Kiểm thử

```bash
# Cài đặt thư viện (Python 3.10+)
python -m pip install -r requirements.txt

# Chạy bộ unit & E2E test Gói 4
python -m pytest tests/test_core.py -v

# Chạy E2E demo tự động (CALC_01 2 tầng & ALG_04 EDGE_28 kích hoạt Tầng 3)
python -m src.core.cli --demo --mock

# Chạy 1 phiên vấn đáp tương tác qua CLI (Giải tích 1 hoặc Đại số)
python -m src.core.cli --problem CALC_01 --user sv_001
python -m src.core.cli --problem ALG_04 --user sv_002 --image data/handwritten_samples/alg_02_binh_01.jpg

# Xuất dữ liệu phiên từ SQLite ra CSV sạch cho Gói 6
python -m scripts.export_ml_csv --db data/socra.db --out data/ml_sessions_log.csv
```

## 3. Gọi từ Gói 5 (Streamlit UI)

```python
from src.core import start_session, submit_answer, finish_session

s = start_session(
    user_id="sv_001",
    problem_id="CALC_01",
    image_path="data/handwritten_samples/calc_01_binh_01.jpg",  # hoặc truyền submitted_answer_latex
)
r1 = submit_answer(session_id=s.session_id, reasoning_text="...")
r2 = submit_answer(session_id=s.session_id, answer_latex="...", reasoning_text="...")
if not r2.ready_to_finish:  # Tầng 3 chỉ bật khi mâu thuẫn / ChuaChac / EDGE_28
    r3 = submit_answer(session_id=s.session_id, answer_latex="...", reasoning_text="...")
final = finish_session(session_id=s.session_id)
print(final.score_breakdown.level, final.score_breakdown.final_score)
```
