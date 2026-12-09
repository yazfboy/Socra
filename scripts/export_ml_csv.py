"""Export anonymized Socra session logs from SQLite to clean CSV for Goi 6 ML/Evaluation.

Usage:
    python -m scripts.export_ml_csv --db data/socra.db --out data/ml_sessions_log.csv
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from src.core.db import DEFAULT_DB_PATH, Database
from src.core.engine import SESSION_SLA_MS

CSV_COLUMNS: list[str] = [
    "session_id",
    "student_code_hash",
    "problem_id",
    "subject",
    "topic",
    "difficulty",
    "submission_mode",
    "initial_sympy_status",
    "tier1_score",
    "tier2_score",
    "tier3_score",
    "final_score",
    "understanding_level",
    "tier3_triggered",
    "tier3_reason",
    "tier2_sympy_status",
    "tier2_reasoning_valid",
    "tier3_sympy_status",
    "tier3_reasoning_valid",
    "student_turn_count",
    "contradiction_count",
    "contradiction_flags",
    "injection_count",
    "sympy_parse_error_count",
    "ocr_error_count",
    "ocr_error_flags",
    "total_duration_ms",
    "total_llm_latency_ms",
    "within_10min_sla",
    "started_at",
    "finished_at",
]


def _normalize_row(raw: dict[str, Any]) -> dict[str, Any]:
    contradictions = json.loads(raw.get("contradiction_flags_json") or "[]")
    ocr_flags = json.loads(raw.get("ocr_error_flags_json") or "[]")
    duration_ms = float(raw.get("total_duration_ms") or 0.0)
    return {
        "session_id": raw["session_id"],
        "student_code_hash": raw["student_code_hash"],
        "problem_id": raw["problem_id"],
        "subject": raw["subject"],
        "topic": raw.get("topic", ""),
        "difficulty": raw.get("difficulty", ""),
        "submission_mode": raw.get("submission_mode", "text"),
        "initial_sympy_status": raw.get("initial_sympy_status", "skipped"),
        "tier1_score": round(float(raw.get("tier1_score") or 0.0), 4),
        "tier2_score": round(float(raw.get("tier2_score") or 0.0), 4),
        "tier3_score": ""
        if raw.get("tier3_score") is None
        else round(float(raw["tier3_score"]), 4),
        "final_score": round(float(raw.get("final_score") or 0.0), 4),
        "understanding_level": raw["understanding_level"],
        "tier3_triggered": int(bool(raw.get("tier3_triggered", 0))),
        "tier3_reason": raw.get("tier3_reason") or "",
        "tier2_sympy_status": raw.get("tier2_sympy_status") or "",
        "tier2_reasoning_valid": ""
        if raw.get("tier2_reasoning_valid") is None
        else int(bool(raw["tier2_reasoning_valid"])),
        "tier3_sympy_status": raw.get("tier3_sympy_status") or "",
        "tier3_reasoning_valid": ""
        if raw.get("tier3_reasoning_valid") is None
        else int(bool(raw["tier3_reasoning_valid"])),
        "student_turn_count": int(raw.get("student_turn_count") or 0),
        "contradiction_count": len(contradictions),
        "contradiction_flags": "|".join(contradictions),
        "injection_count": int(raw.get("injection_count") or 0),
        "sympy_parse_error_count": int(raw.get("sympy_parse_error_count") or 0),
        "ocr_error_count": len(ocr_flags),
        "ocr_error_flags": "|".join(ocr_flags),
        "total_duration_ms": round(duration_ms, 2),
        "total_llm_latency_ms": round(float(raw.get("total_llm_latency_ms") or 0.0), 2),
        "within_10min_sla": int(duration_ms <= SESSION_SLA_MS),
        "started_at": raw.get("started_at") or "",
        "finished_at": raw.get("finished_at") or "",
    }


def export_ml_csv(db_path: str | Path, out_csv: str | Path) -> int:
    """Export all completed session evaluations from SQLite to a clean CSV file.

    Returns:
        Number of exported rows.
    """
    db = Database(db_path=db_path)
    raw_rows = db.fetch_ml_export_rows()
    out_path = Path(out_csv)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for raw in raw_rows:
            writer.writerow(_normalize_row(raw))

    return len(raw_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Socra SQLite logs to ML CSV (G4-05)")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parents[1] / "data" / "ml_sessions_log.csv"),
        help="Output CSV file path",
    )
    args = parser.parse_args()

    count = export_ml_csv(args.db, args.out)
    print(f"Exported {count} session evaluation row(s) to {args.out}")


if __name__ == "__main__":
    main()
