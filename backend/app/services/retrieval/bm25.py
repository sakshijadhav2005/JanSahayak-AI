"""Small BM25 implementation with an always-positive IDF.

rank-bm25's Okapi variant can give zero or negative IDF on small corpora, which
makes "is anything relevant?" hard to answer. This version also reports which
query terms each document matched, so the retriever can measure how much of the
question the evidence covers, and abstain when it covers too little.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from app.services.retrieval.text import content_tokens


@dataclass
class LexicalHit:
    doc_id: str
    score: float
    coverage: float  # share of the query's IDF weight found in this document (0..1)
    matched_terms: set[str] = field(default_factory=set)


class BM25Index:
    def __init__(self, docs: dict[str, str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.ids = list(docs)
        self.tfs = [Counter(content_tokens(docs[i])) for i in self.ids]
        self.lens = [sum(tf.values()) for tf in self.tfs]
        self.avg_len = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        df: Counter[str] = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        n = len(self.ids)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def query_weights(self, query: str) -> dict[str, float]:
        """IDF weight per distinct query term. Unknown terms get the maximum IDF, so a
        query about something absent from the corpus is not considered covered."""
        max_idf = max(self.idf.values(), default=1.0)
        return {t: self.idf.get(t, max_idf) for t in dict.fromkeys(content_tokens(query))}

    def search(self, query: str, limit: int) -> list[LexicalHit]:
        weights = self.query_weights(query)
        if not weights or not self.ids:
            return []
        total_weight = sum(weights.values())

        hits = []
        for doc_id, tf, length in zip(self.ids, self.tfs, self.lens):
            score, matched = 0.0, set()
            for t in weights:
                f = tf.get(t)
                if not f:
                    continue
                matched.add(t)
                norm = self.k1 * (1 - self.b + self.b * length / (self.avg_len or 1))
                score += self.idf[t] * f * (self.k1 + 1) / (f + norm)
            if score > 0:
                hits.append(LexicalHit(doc_id, score, sum(weights[t] for t in matched) / total_weight, matched))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]
