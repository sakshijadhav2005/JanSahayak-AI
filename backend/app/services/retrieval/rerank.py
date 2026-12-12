"""Reranking after fusion. Deterministic by default; a cross-encoder can replace it by
implementing the same `rerank` method (benchmark it on the evaluation set first)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.services.retrieval.text import content_tokens

# Which section heading answers which intent (keywords as in services/sources/sections.py).
INTENT_SECTION = {"documents": "documents", "application_process": "application", "eligibility": "eligibility",
                  "scheme_discovery": "about"}


@dataclass
class Candidate:
    chunk_id: str
    heading: str
    text: str
    score: float


class Reranker(Protocol):
    def rerank(self, query: str, intent: str | None, candidates: list[Candidate]) -> list[Candidate]: ...


class HeadingReranker:
    """Prefers chunks under the heading that answers the question type, then chunks that
    contain the question's word pairs in order. Fusion score stays the main signal."""

    SECTION_BOOST = 0.5
    PAIR_BOOST = 0.1

    def rerank(self, query: str, intent: str | None, candidates: list[Candidate]) -> list[Candidate]:
        from app.services.sources.sections import HEADING_KEYWORDS

        section = INTENT_SECTION.get(intent or "")
        keywords = HEADING_KEYWORDS.get(section, ()) if section else ()
        q = content_tokens(query)
        pairs = set(zip(q, q[1:]))

        def score(c: Candidate) -> float:
            boost = 1.0
            if keywords and any(k in c.heading.casefold() for k in keywords):
                boost += self.SECTION_BOOST
            if pairs:
                t = content_tokens(c.text)
                boost += self.PAIR_BOOST * min(3, len(pairs & set(zip(t, t[1:]))))
            return c.score * boost

        return sorted(candidates, key=score, reverse=True)
