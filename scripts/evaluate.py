"""Run the evaluation set against the configured database (DATABASE_URL).

    cd backend
    python ../scripts/evaluate.py ../data/evaluation/questions.jsonl            # report
    python ../scripts/evaluate.py ../data/evaluation/questions.jsonl --llm      # with the configured LLM
    python ../scripts/evaluate.py ../data/evaluation/questions.jsonl --sweep    # calibrate thresholds
    python ../scripts/evaluate.py questions.jsonl --report out.json             # full per-question JSON

Exit code 1 if accuracy is below --min-accuracy (default 0), so it can gate CI.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.api.deps import build_services  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import init_db, session_factory  # noqa: E402
from app.services.evaluation import evaluate, load_questions, sweep_thresholds  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("questions")
    p.add_argument("--llm", action="store_true", help="use the configured LLM (default: extractive only)")
    p.add_argument("--sweep", action="store_true", help="try a grid of abstention thresholds")
    p.add_argument("--report", help="write the full report as JSON here")
    p.add_argument("--min-accuracy", type=float, default=0.0)
    args = p.parse_args()

    questions = load_questions(args.questions)
    settings = get_settings()
    init_db()
    db = session_factory()()
    services = build_services(settings)

    if args.sweep:
        rows = sweep_thresholds(questions, db, services.retriever)
        print(f"{'chunk':>6} {'set':>5} {'balanced':>9} {'accuracy':>9} {'recall':>7} {'abstain':>8}")
        for r in rows:
            print(f"{r['min_chunk_coverage']:>6} {r['min_set_coverage']:>5} {r['balanced']!s:>9} "
                  f"{r['accuracy']:>9} {r['recall_source']!s:>7} {r['abstain_accuracy']!s:>8}")
        print("\nSet the best row in backend/app/services/retrieval/retriever.py, then re-run without --sweep.")
        return 0

    report = evaluate(questions, db, services.retriever, llm=services.llm if args.llm else None,
                      top_k=settings.retrieval_top_k)
    print(f"{report.correct}/{report.total} correct ({report.accuracy:.1%})")
    for label, value in [("Source recall@k", report.recall_source), ("Page recall@k", report.recall_page),
                         ("Abstention accuracy", report.abstain_accuracy),
                         ("Answered when answerable", report.answer_rate_on_answerable),
                         ("Citation precision", report.citation_precision)]:
        print(f"  {label:<26} {'n/a' if value is None else f'{value:.1%}'}")
    print("By category:")
    for cat, v in report.by_category.items():
        print(f"  {cat:<18} {v['correct']}/{v['total']}")
    wrong = [o for o in report.outcomes if not o.correct]
    if wrong:
        print("Wrong:")
        for o in wrong:
            print(f"  {o.id}: expected {o.expected}, got {o.got} ({o.generation_mode})")
    if args.report:
        Path(args.report).write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return 1 if report.accuracy < args.min_accuracy else 0


if __name__ == "__main__":
    raise SystemExit(main())
