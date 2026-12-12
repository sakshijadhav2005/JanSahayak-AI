"""Optional semantic index (Chroma) behind a small interface.

The vector store only maps chunk ids to embeddings. Review status, effective
dates and jurisdiction are always re-checked against PostgreSQL/SQLite, so a
stale vector index can never surface an unapproved or superseded chunk.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: list[str], *, is_query: bool) -> list[list[float]]: ...


@dataclass
class VectorHit:
    doc_id: str
    similarity: float


class GeminiEmbedder:
    """Embeddings through the google-genai SDK. Benchmark on en/hi/mr before relying on it."""

    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0):
        from google import genai
        from google.genai import types

        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))
        self._types = types
        self._model = model

    def embed(self, texts: list[str], *, is_query: bool) -> list[list[float]]:
        config = self._types.EmbedContentConfig(task_type="RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT")
        result = self._client.models.embed_content(model=self._model, contents=texts, config=config)
        return [e.values for e in result.embeddings]


class ChromaVectorIndex:
    def __init__(self, embedder: Embedder, path: str | None = None, collection: str = "jansahayak_chunks"):
        import chromadb

        client = chromadb.PersistentClient(path=path) if path else chromadb.EphemeralClient()
        self._col = client.get_or_create_collection(collection, metadata={"hnsw:space": "cosine"})
        self._embedder = embedder

    def upsert(self, items: dict[str, str], batch_size: int = 64) -> None:
        ids = list(items)
        for i in range(0, len(ids), batch_size):
            batch = ids[i : i + batch_size]
            texts = [items[k] for k in batch]
            self._col.upsert(ids=batch, embeddings=self._embedder.embed(texts, is_query=False), documents=texts)

    def search(self, query: str, limit: int) -> list[VectorHit]:
        if self._col.count() == 0:
            return []
        [qvec] = self._embedder.embed([query], is_query=True)
        res = self._col.query(query_embeddings=[qvec], n_results=min(limit, self._col.count()))
        return [VectorHit(i, 1.0 - d) for i, d in zip(res["ids"][0], res["distances"][0])]
