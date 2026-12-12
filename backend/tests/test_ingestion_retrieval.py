import fitz
import pytest
from pydantic import ValidationError

from app.agents.nodes.classify import classify_intent
from app.agents.nodes.compose import verify_draft
from app.services.retrieval.bm25 import BM25Index
from app.services.retrieval.retriever import reciprocal_rank_fusion
from app.services.retrieval.text import tokenize
from app.services.sources.chunker import chunk_lines
from app.services.sources.manifest import SourceManifest
from app.services.sources.pdf_parser import parse_pdf
from tests.conftest import manifest


def test_parse_keeps_real_pages_and_headings(pdf_bytes):
    parsed = parse_pdf(pdf_bytes)
    assert parsed.page_count == 3
    headings = [(l.page, l.text) for l in parsed.lines if l.is_heading]
    assert headings == [(1, "1. Introduction"), (2, "2. Eligibility"), (3, "3. Required documents"), (3, "4. How to apply")]


def test_chunks_follow_sections(pdf_bytes):
    chunks = chunk_lines(parse_pdf(pdf_bytes).lines)
    by_heading = {c.section_heading: c for c in chunks}
    assert by_heading["2. Eligibility"].page_start == 2
    assert "250000" in by_heading["2. Eligibility"].text
    assert "Domicile" not in by_heading["2. Eligibility"].text


def test_blank_page_flagged_for_ocr():
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Some real text on the first page of the document here.", fontsize=10)
    doc.new_page()
    parsed = parse_pdf(doc.tobytes())
    assert parsed.pages_needing_ocr == [2]


def test_devanagari_tokens_stay_whole():
    assert tokenize("शिष्यवृत्ती योजना, पात्रता?") == ["शिष्यवृत्ती", "योजना", "पात्रता"]
    assert tokenize("छात्रवृत्ति के लिए आवेदन") == ["छात्रवृत्ति", "के", "लिए", "आवेदन"]


def test_bm25_coverage_supports_abstention():
    idx = BM25Index({"a": "hostel fee support for students", "b": "crop insurance for farmers"})
    hits = idx.search("hostel fees students", 5)
    assert hits[0].doc_id == "a"
    assert idx.search("what is the", 5) == []  # only stopwords
    unrelated = idx.search("pension for widows students", 5)
    assert all(h.coverage < 0.5 for h in unrelated)
    assert idx.search("fees", 5)[0].matched_terms == {"fee"}  # plural folding


def test_rrf_rewards_agreement():
    scores = reciprocal_rank_fusion(["a", "b"], ["b", "c"])
    assert max(scores, key=scores.get) == "b"


@pytest.mark.parametrize("query,intent", [
    ("Am I eligible for the hostel scheme?", "eligibility"),
    ("मी या योजनेसाठी पात्र आहे का?", "eligibility"),
    ("What documents do I need?", "documents"),
    ("How to apply online", "application_process"),
    ("शेतकऱ्यांसाठी कोणत्या योजना आहेत", "scheme_discovery"),
    ("hello", "general"),
])
def test_intents(query, intent):
    assert classify_intent(query) == intent


def test_manifest_rejects_non_official_domains():
    with pytest.raises(ValidationError):
        SourceManifest.model_validate(manifest(source_url="https://gov.in.evil.example/x.pdf"))
    with pytest.raises(ValidationError):
        SourceManifest.model_validate(manifest(source_url="http://example.maharashtra.gov.in/x.pdf"))
    SourceManifest.model_validate(manifest(source_url="https://www.myscheme.gov.in/schemes/x"))


class _E:
    def __init__(self, text):
        self.text = text


def test_verifier_blocks_invented_numbers_and_bad_citations():
    ev = [_E("Annual family income must not exceed Rs 2,50,000.")]
    assert verify_draft("Income must be at most Rs 250000 [S1].", ev)[0]
    assert verify_draft("Income must be at most Rs 300000 [S1].", ev)[1].startswith("unsupported_numbers")
    assert verify_draft("Income limit applies [S2].", ev)[1] == "invalid_citation"
    assert verify_draft("Income limit applies.", ev)[1] == "no_citations"


def test_scanned_page_read_by_ocr_and_marked():
    from app.services.sources.pdf_parser import parse_pdf

    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Some real text on the first page of the document here.", fontsize=10)
    doc.new_page()  # a "scan": no selectable text
    fake_ocr = lambda page: ["3. Required documents", "Income certificate and domicile certificate from the scan."]
    parsed = parse_pdf(doc.tobytes(), ocr=fake_ocr)
    assert parsed.pages_ocr == [2] and parsed.pages_needing_ocr == []
    assert [(l.page, l.is_heading) for l in parsed.lines if l.page == 2] == [(2, True), (2, False)]
    assert parse_pdf(doc.tobytes(), ocr=lambda page: []).pages_needing_ocr == [2]  # OCR found nothing
