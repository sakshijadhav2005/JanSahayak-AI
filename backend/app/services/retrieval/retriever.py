"""Hybrid retrieval: filtered BM25 + optional vectors, fused with RRF (guide section 8)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import DocumentChunk, SourceDocument
from app.services.retrieval.bm25 import BM25Index, LexicalHit
from app.services.retrieval.glossary import cross_lingual_variants
from app.services.retrieval.rerank import Candidate, HeadingReranker, Reranker

# Central-government sources apply in every state.
CENTRAL_JURISDICTIONS = ("India", "Central")

# Abstention thresholds (calibrate against data/evaluation before changing):
MIN_CHUNK_COVERAGE = 0.25  # a single chunk must match at least this share of the query's IDF weight
MIN_SET_COVERAGE = 0.5  # the lexical evidence set together must cover at least this share
MIN_VECTOR_SIMILARITY = 0.6  # calibrate against the evaluation set before changing
RRF_K = 60


@dataclass
class Evidence:
    chunk_id: str
    text: str
    section_heading: str
    page_start: int
    page_end: int
    source_document_id: str
    source_id: str
    title: str
    publisher: str
    url: str
    version_label: str
    effective_from: date | None
    published_date: date | None
    language: str
    score: float
    matched_by: list[str] = field(default_factory=list)


def reciprocal_rank_fusion(*rankings: list[str], k: int = RRF_K) -> dict[str, float]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return scores


def approved_chunks(
    db: Session, jurisdiction: str | None, scheme_id: str | None, today: date
) -> dict[str, tuple[DocumentChunk, SourceDocument]]:
    """Chunks citizens may see: approved sources, in effect today, matching jurisdiction/scheme."""
    stmt = (
        select(DocumentChunk, SourceDocument)
        .join(SourceDocument, DocumentChunk.source_document_id == SourceDocument.id)
        .where(SourceDocument.review_status == "approved")
        .where(or_(SourceDocument.effective_from.is_(None), SourceDocument.effective_from <= today))
        .where(or_(SourceDocument.effective_to.is_(None), SourceDocument.effective_to >= today))
    )
    if jurisdiction:
        stmt = stmt.where(SourceDocument.jurisdiction.in_((jurisdiction, *CENTRAL_JURISDICTIONS)))
    if scheme_id:
        stmt = stmt.where(SourceDocument.scheme_id == scheme_id)
    return {c.id: (c, d) for c, d in db.execute(stmt).all()}


class Retriever:
    def __init__(self, vector_index=None, reranker: Reranker | None = None):
        self.vector_index = vector_index
        self.reranker = reranker if reranker is not None else HeadingReranker()
        self._bm25_cache: tuple[tuple, BM25Index] | None = None

    def _bm25(self, chunks: dict[str, tuple[DocumentChunk, SourceDocument]]) -> BM25Index:
        signature = tuple(sorted(chunks))
        if self._bm25_cache is None or self._bm25_cache[0] != signature:
            corpus = {cid: f"{c.section_heading}\n{c.text}" for cid, (c, _) in chunks.items()}
            self._bm25_cache = (signature, BM25Index(corpus))
        return self._bm25_cache[1]

    @staticmethod
    def _lexical(bm25: BM25Index, query: str, top_k: int, candidates: int) -> list[LexicalHit]:
        """Keyword hits for one phrasing of the question, or nothing if the evidence doesn't
        cover enough of it (each chunk on its own, and the top set together)."""
        hits = [h for h in bm25.search(query, candidates) if h.coverage >= MIN_CHUNK_COVERAGE]
        weights = bm25.query_weights(query)
        covered = set().union(*(h.matched_terms for h in hits[:top_k])) if hits else set()
        if not weights or sum(weights[t] for t in covered) / sum(weights.values()) < MIN_SET_COVERAGE:
            return []
        return hits

    def retrieve(
        self,
        db: Session,
        query: str,
        *,
        jurisdiction: str | None = None,
        scheme_id: str | None = None,
        top_k: int = 6,
        candidates: int = 20,
        today: date | None = None,
        extra_queries: list[str] | tuple[str, ...] = (),
        intent: str | None = None,
    ) -> list[Evidence]:
        """`extra_queries`: other phrasings (a standalone rewrite of a follow-up, a translation).
        Each phrasing is searched and checked on its own; the rankings are then fused."""
        chunks = approved_chunks(db, jurisdiction, scheme_id, today or date.today())
        if not chunks:
            return []

        bm25 = self._bm25(chunks)
        phrasings = list(dict.fromkeys(q for q in (query, *extra_queries) if q and q.strip()))
        translated = [v for p in phrasings for v in cross_lingual_variants(p, lambda t: t in bm25.idf)]
        rankings: dict[str, list[str]] = {}
        for i, q in enumerate(dict.fromkeys([*phrasings, *translated])):
            ids = [h.doc_id for h in self._lexical(bm25, q, top_k, candidates)]
            if ids:
                rankings[f"lexical:{i}" if q in phrasings else f"translated:{i}"] = ids
        if self.vector_index is not None:
            for i, q in enumerate(phrasings):
                ids = [h.doc_id for h in self.vector_index.search(q, candidates * 3)
                       if h.doc_id in chunks and h.similarity >= MIN_VECTOR_SIMILARITY][:candidates]
                if ids:
                    rankings[f"semantic:{i}"] = ids

        fused = reciprocal_rank_fusion(*rankings.values())
        pool = [Candidate(cid, chunks[cid][0].section_heading, chunks[cid][0].text, fused[cid])
                for cid in sorted(fused, key=fused.get, reverse=True)[: max(top_k * 2, top_k)]]
        ranked = [c.chunk_id for c in self.reranker.rerank(query, intent, pool)][:top_k]

        out = []
        for cid in ranked:
            c, d = chunks[cid]
            out.append(
                Evidence(
                    chunk_id=c.id, text=c.text, section_heading=c.section_heading,
                    page_start=c.page_start, page_end=c.page_end,
                    source_document_id=d.id, source_id=d.source_id, title=d.title, publisher=d.publisher,
                    url=d.source_url, version_label=d.version_label, effective_from=d.effective_from,
                    published_date=d.published_date, language=c.language, score=fused[cid],
                    matched_by=sorted({k.split(":")[0] for k, ids in rankings.items() if cid in ids}),
                )
            )
        return out
