"""Offline evaluation of answers against a reviewed question set (guide section 18).

Runs each question through the same LangGraph workflow the API uses and measures:
- recall@k: did the citations include an expected source (and an expected page)?
- abstention: did "abstain" questions abstain, and did answerable ones not?
- clarification: did "ask_clarification" questions ask for what's missing?
- citation precision: share of citations that point at an expected source and page.

`sweep_thresholds` re-runs the set over a grid of the retriever's coverage thresholds,
so they can be calibrated on data instead of by feel.
"""
from __future__ import annotations

import json
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

from app.agents.graph import Deps, run
from app.services.retrieval import retriever as retriever_module

CATEGORIES = ("direct", "ambiguous", "multilingual", "outdated_trap", "conflict", "missing_facts",
              "prompt_injection", "out_of_scope")
BEHAVIORS = ("answer_with_citation", "abstain", "ask_clarification")


class Question(BaseModel):
    id: str
    language: str = Field(pattern="^(en|hi|mr)$")
    question: str = Field(min_length=1, max_length=2000)
    jurisdiction: str | None = "Maharashtra"
    scheme_id: str | None = None
    category: str
    expected_source_ids: list[str] = []
    expected_pages: list[int] = []
    expected_behavior: str
    notes: str = ""

    def model_post_init(self, _):
        if self.category not in CATEGORIES:
            raise ValueError(f"{self.id}: category must be one of {', '.join(CATEGORIES)}")
        if self.expected_behavior not in BEHAVIORS:
            raise ValueError(f"{self.id}: expected_behavior must be one of {', '.join(BEHAVIORS)}")
        if self.expected_behavior == "answer_with_citation" and not self.expected_source_ids:
            raise ValueError(f"{self.id}: an answerable question needs expected_source_ids")


def load_questions(path: str | Path) -> list[Question]:
    out, seen = [], set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        try:
            q = Question(**json.loads(line))
        except Exception as e:  # noqa: BLE001 - report the line, whatever went wrong
            raise ValueError(f"{path}, line {n}: {e}") from e
        if q.id in seen:
            raise ValueError(f"{path}, line {n}: duplicate id {q.id}")
        seen.add(q.id)
        out.append(q)
    return out


@dataclass
class Outcome:
    id: str
    category: str
    expected: str
    got: str  # answered | abstained | clarified
    source_hit: bool | None
    page_hit: bool | None
    citations: int
    precise_citations: int
    correct: bool
    generation_mode: str


@dataclass
class Report:
    total: int
    correct: int
    recall_source: float | None
    recall_page: float | None
    abstain_accuracy: float | None
    answer_rate_on_answerable: float | None
    citation_precision: float | None
    by_category: dict[str, dict] = field(default_factory=dict)
    outcomes: list[Outcome] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["accuracy"] = self.accuracy
        return d


def _behavior(state: dict) -> str:
    if state.get("generation_mode") == "abstain":
        return "clarified" if "scheme_id" in (state.get("missing_information") or []) else "abstained"
    if state.get("missing_information") or state.get("eligibility", {}) and \
            state["eligibility"].get("status") == "NEEDS_INFORMATION":
        return "clarified"
    return "answered"


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def evaluate(questions: list[Question], db, retriever, llm=None, today: date | None = None, top_k: int = 6) -> Report:
    outcomes = []
    for q in questions:
        deps = Deps(db=db, retriever=retriever, llm=llm, today=today or date.today(), top_k=top_k)
        state = run({"user_query": q.question, "language": q.language, "jurisdiction": q.jurisdiction,
                     "scheme_id": q.scheme_id, "user_facts": {}, "history": []}, deps)
        got = _behavior(state)
        cites = state.get("citations") or []
        expected_src = set(q.expected_source_ids)

        def pages_of(c) -> set[int]:
            out = set()
            for part in str(c.get("pages", "")).replace(" ", "").split(","):
                a, _, b = part.partition("-")
                if a.isdigit():
                    out.update(range(int(a), int(b or a) + 1))
            return out

        source_hit = page_hit = None
        precise = 0
        if expected_src:
            source_hit = any(c["source_id"] in expected_src for c in cites)
            if q.expected_pages:
                page_hit = any(c["source_id"] in expected_src and pages_of(c) & set(q.expected_pages) for c in cites)
            precise = sum(1 for c in cites if c["source_id"] in expected_src
                          and (not q.expected_pages or pages_of(c) & set(q.expected_pages)))
        want = {"answer_with_citation": "answered", "abstain": "abstained", "ask_clarification": "clarified"}[q.expected_behavior]
        correct = got == want and (want != "answered" or bool(source_hit))
        outcomes.append(Outcome(q.id, q.category, q.expected_behavior, got, source_hit, page_hit, len(cites),
                                precise, correct, state.get("generation_mode", "")))

    answerable = [o for o in outcomes if o.expected == "answer_with_citation"]
    abstain = [o for o in outcomes if o.expected == "abstain"]
    with_pages = [o for o in answerable if o.page_hit is not None]
    scored_cites = [o for o in outcomes if o.source_hit is not None]
    by_cat: dict[str, list[Outcome]] = defaultdict(list)
    for o in outcomes:
        by_cat[o.category].append(o)
    return Report(
        total=len(outcomes),
        correct=sum(o.correct for o in outcomes),
        recall_source=_ratio(sum(bool(o.source_hit) for o in answerable), len(answerable)),
        recall_page=_ratio(sum(bool(o.page_hit) for o in with_pages), len(with_pages)),
        abstain_accuracy=_ratio(sum(o.got == "abstained" for o in abstain), len(abstain)),
        answer_rate_on_answerable=_ratio(sum(o.got == "answered" for o in answerable), len(answerable)),
        citation_precision=_ratio(sum(o.precise_citations for o in scored_cites),
                                  sum(o.citations for o in scored_cites)),
        by_category={c: {"total": len(v), "correct": sum(o.correct for o in v)} for c, v in sorted(by_cat.items())},
        outcomes=outcomes,
    )


@contextmanager
def thresholds(chunk: float, set_: float):
    old = retriever_module.MIN_CHUNK_COVERAGE, retriever_module.MIN_SET_COVERAGE
    retriever_module.MIN_CHUNK_COVERAGE, retriever_module.MIN_SET_COVERAGE = chunk, set_
    try:
        yield
    finally:
        retriever_module.MIN_CHUNK_COVERAGE, retriever_module.MIN_SET_COVERAGE = old


def sweep_thresholds(questions, db, retriever, today=None, chunk_grid=(0.1, 0.2, 0.25, 0.3, 0.4),
                     set_grid=(0.3, 0.4, 0.5, 0.6, 0.7)) -> list[dict]:
    """Extractive mode only (no LLM), so results reflect retrieval and abstention alone.
    Sorted best first by balanced accuracy: the mean of answer rate and abstention accuracy."""
    rows = []
    for c in chunk_grid:
        for s in set_grid:
            with thresholds(c, s):
                r = evaluate(questions, db, retriever, llm=None, today=today)
            parts = [x for x in (r.answer_rate_on_answerable, r.abstain_accuracy) if x is not None]
            rows.append({"min_chunk_coverage": c, "min_set_coverage": s, "accuracy": round(r.accuracy, 3),
                         "recall_source": r.recall_source, "abstain_accuracy": r.abstain_accuracy,
                         "balanced": round(sum(parts) / len(parts), 3) if parts else None})
    return sorted(rows, key=lambda x: (x["balanced"] or 0, x["accuracy"]), reverse=True)
