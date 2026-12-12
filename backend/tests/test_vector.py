import uuid

from app.services.retrieval.vector import ChromaVectorIndex

VOCAB = ["hostel", "fee", "crop", "insurance", "farmer", "student"]


class BagOfWordsEmbedder:
    """Deterministic fake embedder for tests; no network or model download."""

    def embed(self, texts, *, is_query):
        return [[float(w in t.lower()) + 1e-3 for w in VOCAB] for t in texts]


def test_chroma_index_roundtrip():
    idx = ChromaVectorIndex(BagOfWordsEmbedder(), collection=f"t{uuid.uuid4().hex}")
    idx.upsert({"a": "hostel fee for student", "b": "crop insurance for farmer"})
    hits = idx.search("student hostel", 2)
    assert hits[0].doc_id == "a" and hits[0].similarity > hits[1].similarity
