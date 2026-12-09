"""CLI runner for Socra 3-tier oral examination (Goi 4).

Usage:
    # Interactive 1-session oral exam (Calculus 1):
    python -m src.core.cli --problem CALC_01 --user sv_001

    # Interactive with handwritten OCR image (Goi 3):
    python -m src.core.cli --problem CALC_01 --image data/handwritten_samples/calc_01_binh_01.jpg

    # Non-interactive end-to-end demo (both Calculus & Algebra EDGE_28):
    python -m src.core.cli --demo --mock
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

from src.core.db import DEFAULT_DB_PATH
from src.core.engine import LLMGraderClient, SocraEngine


def run_demo(db_path: Path, provider: str = "mock") -> None:
    """Run two complete E2E sessions (CALC_01 2-tier Hieu + ALG_04 EDGE_28 3-tier)."""
    engine = SocraEngine(
        db_path=db_path,
        llm_client=LLMGraderClient(provider=provider),
        variant_seed=42,
    )

    print("=" * 72)
    print("SOCRA E2E CLI DEMO #1 — CALCULUS (CALC_01, 2-TIER -> Hieu)")
    print("=" * 72)
    s1 = engine.start_session(
        user_id="sv_demo_01",
        problem_id="CALC_01",
        submitted_answer_latex="1",
        submitted_reasoning="Thay x=0 được dạng vô định 0/0, dùng L'Hopital ra lim e^x/1 = 1.",
    )
    print(f"Session ID   : {s1.session_id}")
    print(f"Problem      : {s1.problem_prompt_latex}")
    print(f"Initial SymPy: {s1.initial_sympy_result.status if s1.initial_sympy_result else 'skipped'}")
    print(f"Tier 1 Q     : {s1.tier1_question}")

    r1 = engine.submit_answer(
        session_id=s1.session_id,
        reasoning_text=(
            "Giới hạn có dạng vô định 0/0, tử và mẫu khả vi quanh x=0, "
            "đạo hàm mẫu khác 0 và giới hạn tỉ số đạo hàm tồn tại."
        ),
        tier2_template_id="CALC_01_V1",
    )
    print(f"Tier 1 Rubric: {r1.rubric_eval.score}/2 | Feedback: {r1.rubric_eval.feedback}")
    assert r1.next_variant is not None
    print(f"Tier 2 Q     : {r1.next_variant.prompt_latex}")
    print(f"  (Expected) : {r1.next_variant.expected_answer_latex}")

    r2 = engine.submit_answer(
        session_id=s1.session_id,
        answer_latex=r1.next_variant.expected_answer_latex,
        reasoning_text="Dạng vô định 0/0, áp dụng L'Hopital lấy đạo hàm tử và mẫu.",
    )
    print(f"Tier 2 SymPy : {r2.sympy_result.status} ({r2.sympy_result.eval_time_ms:.1f} ms)")
    print(f"Tier 3 Trig? : {r2.tier3_triggered}")

    f1 = engine.finish_session(s1.session_id)
    print(f"Final Result : {f1.score_breakdown.level} (score={f1.score_breakdown.final_score:.2f})")
    print(f"Summary      : {f1.summary_feedback}")

    print("\n" + "=" * 72)
    print("SOCRA E2E CLI DEMO #2 — ALGEBRA (ALG_04, EDGE_28 -> TIER 3 TRIGGERED)")
    print("=" * 72)
    s2 = engine.start_session(
        user_id="sv_demo_02",
        problem_id="ALG_04",
        submitted_answer_latex=r"m \neq 2",
    )
    print(f"Session ID   : {s2.session_id}")
    print(f"Tier 1 Q     : {s2.tier1_question}")

    r2_1 = engine.submit_answer(
        session_id=s2.session_id,
        reasoning_text="Hệ vuông có nghiệm duy nhất khi và chỉ khi det(A) != 0 theo định lý Cramer.",
        tier2_template_id="ALG_04_V1",
    )
    assert r2_1.next_variant is not None
    print(f"Tier 2 Q     : {r2_1.next_variant.prompt_latex}")

    # EDGE_28: right numerical answer (2, 8) but WRONG reasoning det(A+2I) = det(A) + det(2I)
    r2_2 = engine.submit_answer(
        session_id=s2.session_id,
        answer_latex="(2, 8)",
        reasoning_text=r"\operatorname{rank}(A) = 2; \det(A + 2I) = \det(A) + \det(2I) = 0 + 8 = 8",
    )
    print(f"Tier 2 SymPy : {r2_2.sympy_result.status}")
    print(f"Reasoning OK?: {r2_2.rubric_eval.reasoning_valid} ({r2_2.rubric_eval.detected_flaw})")
    print(f"Tier 3 Trig? : {r2_2.tier3_triggered} | Reason: {r2_2.tier3_reason}")
    assert r2_2.next_variant is not None
    print(f"Tier 3 Q     : {r2_2.next_variant.prompt_latex}")

    r2_3 = engine.submit_answer(
        session_id=s2.session_id,
        answer_latex=r2_2.next_variant.expected_answer_latex,
        reasoning_text="Áp dụng định lý Kronecker-Capelli so sánh hạng ma trận A và ma trận bổ sung.",
    )
    print(f"Tier 3 SymPy : {r2_3.sympy_result.status}")

    f2 = engine.finish_session(s2.session_id)
    print(f"Final Result : {f2.score_breakdown.level} (score={f2.score_breakdown.final_score:.2f})")
    print(f"Summary      : {f2.summary_feedback}")
    print(f"Saved DB     : {db_path}")


def run_interactive(
    problem_id: str,
    user_id: str,
    db_path: Path,
    image_path: Optional[str] = None,
    provider: Optional[str] = None,
) -> None:
    """Run an interactive 1-session oral exam through the terminal."""
    engine = SocraEngine(
        db_path=db_path,
        llm_client=LLMGraderClient(provider=provider),
    )

    submitted_latex = ""
    if not image_path:
        submitted_latex = input("Nhập đáp án bài làm ban đầu (LaTeX, Enter để bỏ qua): ").strip()

    started = engine.start_session(
        user_id=user_id,
        problem_id=problem_id,
        image_path=image_path,
        submitted_answer_latex=submitted_latex,
    )

    print("\n" + "=" * 72)
    print(f"PHIÊN VẤN ĐÁP SOCRA | Session: {started.session_id} | Đề: {started.problem_id}")
    print("=" * 72)
    print(f"Đề bài: {started.problem_prompt_latex}")
    if started.ocr_result:
        print(f"OCR Answer: {started.ocr_result.final_answer_latex} | Flags: {started.ocr_result.error_flags}")
    if started.initial_sympy_result:
        print(f"SymPy Check ban đầu: {started.initial_sympy_result.status} ({started.initial_sympy_result.detail})")
    if started.sanitization_warnings:
        print(f"Cảnh báo bảo mật: {started.sanitization_warnings}")

    print(f"\n[TẦNG 1] {started.tier1_question}")
    t1_answer = input("Câu trả lời Tầng 1 của bạn: ").strip()
    resp = engine.submit_answer(session_id=started.session_id, reasoning_text=t1_answer)
    print(f"-> Điểm Rubric Tầng 1: {resp.rubric_eval.score}/2 | {resp.rubric_eval.feedback}")

    while not resp.ready_to_finish and resp.next_tier is not None:
        tier = resp.next_tier
        print(f"\n[TẦNG {tier}] {resp.next_question_latex}")
        if resp.tier3_triggered and tier == 3:
            print(f"  (Kích hoạt Tầng 3 do: {resp.tier3_reason})")
        ans_latex = input(f"Đáp án LaTeX Tầng {tier}: ").strip()
        ans_reason = input(f"Giải thích ngắn Tầng {tier}: ").strip()
        resp = engine.submit_answer(
            session_id=started.session_id,
            answer_latex=ans_latex,
            reasoning_text=ans_reason,
        )
        print(
            f"-> SymPy: {resp.sympy_result.status} ({resp.sympy_result.detail}) | "
            f"Rubric: {resp.rubric_eval.score}/2 | {resp.rubric_eval.feedback}"
        )

    final = engine.finish_session(started.session_id)
    print("\n" + "=" * 72)
    print(f"KẾT THÚC PHIÊN | Mức hiểu: {final.score_breakdown.level} | Điểm: {final.score_breakdown.final_score:.2f}")
    print(f"Chi tiết: {final.score_breakdown.explanation}")
    print(f"Nhận xét: {final.summary_feedback}")
    print(f"Thời gian: {final.total_duration_ms:.1f} ms (LLM: {final.total_llm_latency_ms:.1f} ms) | SLA <=10p: {final.within_sla_10min}")
    print("=" * 72)


def main() -> None:
    parser = argparse.ArgumentParser(description="Socra 3-tier oral examination CLI (Goi 4)")
    parser.add_argument("--problem", default="CALC_01", help="Problem ID (e.g. CALC_01, ALG_04)")
    parser.add_argument("--user", default="sv_cli_01", help="User ID")
    parser.add_argument("--image", default=None, help="Optional handwritten solution image path (Goi 3 OCR)")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")
    parser.add_argument("--mock", action="store_true", help="Force offline mock/heuristic LLM grader")
    parser.add_argument("--demo", action="store_true", help="Run non-interactive E2E demo sessions")
    args = parser.parse_args()

    provider = "mock" if args.mock else None
    db_path = Path(args.db)

    if args.demo:
        run_demo(db_path=db_path, provider=provider or "mock")
    else:
        run_interactive(
            problem_id=args.problem,
            user_id=args.user,
            db_path=db_path,
            image_path=args.image,
            provider=provider,
        )


if __name__ == "__main__":
    main()
