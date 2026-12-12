"""Seed a clearly SYNTHETIC scheme, source and rule so the UI can be tried locally.

Nothing here is real policy. Every title is marked "[SYNTHETIC DEMO]" so it can't
be mistaken for an official document. Delete the dev database to remove it.

    cd backend
    python ../scripts/seed_synthetic_demo.py
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import fitz  # noqa: E402

from app.db.models import Scheme  # noqa: E402
from app.db.session import init_db, session_factory  # noqa: E402
from app.services.eligibility.service import create_draft_rule, review_rule  # noqa: E402
from app.services.sources.manifest import SourceManifest  # noqa: E402
from app.services.sources.registry import register_source, review_source  # noqa: E402
from app.services.sources.checklists import create_draft_checklist, review_checklist  # noqa: E402
from app.services.sources.summaries import create_draft_summary, review_summary  # noqa: E402

PAGES = [
    [("h", "1. About this demo"),
     ("p", "[SYNTHETIC DEMO] This is not a real government scheme. It exists only to test JanSahayak."),
     ("p", "The Demo Hostel Fee Support Scheme helps college students pay hostel fees.")],
    [("h", "2. Eligibility"),
     ("p", "The applicant must be a resident of Maharashtra."),
     ("p", "Annual family income must not exceed Rs 250000 (demo value, not real policy).")],
    [("h", "3. Required documents"),
     ("p", "Domicile certificate, income certificate and college admission receipt."),
     ("h", "4. How to apply"),
     ("p", "Apply online on the department portal and upload the documents listed above.")],
]


PAGES_2 = [
    [("h", "1. About this demo"),
     ("p", "[SYNTHETIC DEMO] This is not a real government scheme. It exists only to test JanSahayak."),
     ("p", "The Demo Farm Tools Grant helps small farmers buy hand tools.")],
    [("h", "2. Eligibility"),
     ("p", "The applicant must be a farmer and a resident of Maharashtra."),
     ("p", "Land held must not exceed 2 hectares (demo value, not real policy).")],
    [("h", "3. Required documents"),
     ("p", "Land record extract, domicile certificate and a quotation for the tools."),
     ("h", "4. How to apply"),
     ("p", "Submit the form at the taluka agriculture office with the documents listed above.")],
]


def make_pdf(pages=PAGES) -> bytes:
    doc = fitz.open()
    for items in pages:
        page, y = doc.new_page(), 72
        for kind, text in items:
            page.insert_text((72, y), text, fontsize=16 if kind == "h" else 10, fontname="hebo" if kind == "h" else "helv")
            y += 28 if kind == "h" else 16
    return doc.tobytes()


def main() -> None:
    init_db()
    db = session_factory()()
    if db.get(Scheme, "DEMO-SCHEME-1"):
        print("Demo data already present.")
        return
    db.add(Scheme(id="DEMO-SCHEME-1", name="[SYNTHETIC DEMO] Hostel Fee Support", jurisdiction="Maharashtra",
                  department="Demo Department"))
    db.commit()
    manifest = SourceManifest(
        source_id="DEMO-SRC-0001", scheme_id="DEMO-SCHEME-1",
        title="[SYNTHETIC DEMO] Hostel Fee Support Guideline", publisher="Demo Department (not real)",
        source_url="https://demo.invalid.gov.in/synthetic-demo.pdf", document_type="guideline",
        jurisdiction="Maharashtra", language="en", retrieved_at=date.today(), version_label="demo-v1",
    )
    doc = register_source(db, manifest, make_pdf(), actor_id="seed-script")
    review_source(db, doc.id, "approved", reviewer_id="seed-script", notes="synthetic demo")
    rule = create_draft_rule(
        db, rule_id="DEMO-RULE-1", scheme_id="DEMO-SCHEME-1", source_document_id=doc.id, source_pages=[2],
        conditions=[{"field": "residence_state", "operator": "eq", "value": "Maharashtra"},
                    {"field": "annual_income", "operator": "lte", "value": 250000}],
        effective_from=None, effective_to=None, actor_id="seed-author",
    )
    review_rule(db, rule.id, "approved", reviewer_id="seed-script", notes="synthetic demo")
    demo_summaries = {
        "en": "[Demo] Helps college students pay their hostel fees.",
        "mr": "[डेमो] महाविद्यालयीन विद्यार्थ्यांना वसतिगृह शुल्क भरण्यास मदत.",  # needs native-speaker review
    }
    for language, text in demo_summaries.items():
        s = create_draft_summary(db, scheme_id="DEMO-SCHEME-1", language=language, text=text,
                                 source_document_id=doc.id, source_pages=[1], actor_id="seed-author")
        review_summary(db, s.id, "approved", reviewer_id="seed-reviewer", notes="synthetic demo")
    # One pending draft so the admin review screen has something in its queue.
    create_draft_summary(db, scheme_id="DEMO-SCHEME-1", language="hi",
                         text="[डेमो] कॉलेज के छात्रों को छात्रावास शुल्क भरने में मदद।",  # needs native-speaker review
                         source_document_id=doc.id, source_pages=[1], actor_id="seed-author")
    for kind, items in (
        ("documents", [{"text": "Domicile certificate", "pages": [3]}, {"text": "Income certificate", "pages": [3]},
                       {"text": "College admission receipt", "pages": [3]}]),
        ("steps", [{"text": "Apply online on the department portal", "pages": [3]},
                   {"text": "Upload the documents listed above", "pages": [3]}]),
    ):
        c = create_draft_checklist(db, scheme_id="DEMO-SCHEME-1", kind=kind, language="en", items=items,
                                   source_document_id=doc.id, actor_id="seed-author")
        review_checklist(db, c.id, "approved", reviewer_id="seed-reviewer", notes="synthetic demo")

    # A second scheme, so the compare screen has something to compare.
    db.add(Scheme(id="DEMO-SCHEME-2", name="[SYNTHETIC DEMO] Farm Tools Grant", jurisdiction="Maharashtra",
                  department="Demo Department"))
    db.commit()
    doc2 = register_source(db, manifest.model_copy(update={
        "source_id": "DEMO-SRC-0002", "scheme_id": "DEMO-SCHEME-2",
        "title": "[SYNTHETIC DEMO] Farm Tools Grant Guideline",
        "source_url": "https://demo.invalid.gov.in/synthetic-demo-2.pdf"}), make_pdf(PAGES_2), actor_id="seed-script")
    review_source(db, doc2.id, "approved", reviewer_id="seed-script", notes="synthetic demo")
    rule2 = create_draft_rule(
        db, rule_id="DEMO-RULE-2", scheme_id="DEMO-SCHEME-2", source_document_id=doc2.id, source_pages=[2],
        conditions=[{"field": "residence_state", "operator": "eq", "value": "Maharashtra"},
                    {"field": "land_hectares", "operator": "lte", "value": 2}],
        effective_from=None, effective_to=None, actor_id="seed-author",
    )
    review_rule(db, rule2.id, "approved", reviewer_id="seed-script", notes="synthetic demo")
    s2 = create_draft_summary(db, scheme_id="DEMO-SCHEME-2", language="en", text="[Demo] Helps small farmers buy hand tools.",
                              source_document_id=doc2.id, source_pages=[1], actor_id="seed-author")
    review_summary(db, s2.id, "approved", reviewer_id="seed-reviewer", notes="synthetic demo")
    c2 = create_draft_checklist(db, scheme_id="DEMO-SCHEME-2", kind="documents", language="en", items=[
        {"text": "Land record extract", "pages": [3]}, {"text": "Domicile certificate", "pages": [3]},
        {"text": "Quotation for the tools", "pages": [3]}], source_document_id=doc2.id, actor_id="seed-author")
    review_checklist(db, c2.id, "approved", reviewer_id="seed-reviewer", notes="synthetic demo")
    print("Seeded synthetic demo schemes DEMO-SCHEME-1 and DEMO-SCHEME-2.")


if __name__ == "__main__":
    main()
