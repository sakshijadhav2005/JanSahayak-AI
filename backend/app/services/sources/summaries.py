"""Reviewed scheme summaries for cards and the scheme header.

Guardrails:
- A draft must cite real pages of a registered source document.
- Every number in the summary (amounts, ages, dates) must appear on those pages,
  the same check the answer verifier uses, so a typo like ₹5,00,000 for ₹50,000
  is caught before a reviewer even sees it.
- Only a reviewer can approve, and only while the source is approved. If the source
  is later superseded or archived, the summary stops showing until it is re-reviewed.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.compose import _numbers
from app.db.models import AuditEvent, DocumentChunk, Scheme, SchemeSummary, SourceDocument

MAX_SUMMARY_CHARS = 240
LANGUAGES = ("en", "hi", "mr")


class SummaryError(ValueError):
    pass


def _source_text(db: Session, doc_id: str, pages: list[int]) -> str:
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.source_document_id == doc_id)).all()
    return "\n".join(c.text for c in chunks if any(c.page_start <= p <= c.page_end for p in pages))


def create_draft_summary(
    db: Session, *, scheme_id: str, language: str, text: str, source_document_id: str,
    source_pages: list[int], actor_id: str,
) -> SchemeSummary:
    text = " ".join(text.split())
    if not text:
        raise SummaryError("Summary text is empty.")
    if len(text) > MAX_SUMMARY_CHARS:
        raise SummaryError(f"Keep summaries to {MAX_SUMMARY_CHARS} characters so they fit a card.")
    if language not in LANGUAGES:
        raise SummaryError("language must be en, hi or mr.")
    if db.get(Scheme, scheme_id) is None:
        raise SummaryError("Unknown scheme.")
    source = db.get(SourceDocument, source_document_id)
    if source is None:
        raise SummaryError("Unknown source document.")
    if source.scheme_id and source.scheme_id != scheme_id:
        raise SummaryError("That source document belongs to a different scheme.")
    if not source_pages or any(p < 1 or p > source.page_count for p in source_pages):
        raise SummaryError(f"source_pages must be real pages of the source (1-{source.page_count}).")

    unsupported = _numbers(text) - _numbers(_source_text(db, source.id, source_pages))
    if unsupported:
        raise SummaryError(
            f"These numbers do not appear on the cited pages: {', '.join(sorted(unsupported))}. "
            "Fix the summary or cite the page they come from."
        )

    row = SchemeSummary(
        scheme_id=scheme_id, language=language, text=text, source_document_id=source.id,
        source_pages=sorted(set(source_pages)), status="draft", created_by=actor_id,
    )
    db.add(row)
    db.flush()
    db.add(AuditEvent(actor_id=actor_id, action="summary.create_draft", entity_type="scheme_summary",
                      entity_id=row.id, detail={"scheme_id": scheme_id, "language": language}))
    db.commit()
    return row


def review_summary(db: Session, summary_id: str, decision: str, reviewer_id: str, notes: str = "") -> SchemeSummary:
    row = db.get(SchemeSummary, summary_id)
    if row is None:
        raise SummaryError("Summary not found.")
    if row.status != "draft":
        raise SummaryError(f"Only draft summaries can be reviewed (status is {row.status}).")
    if decision not in {"approved", "rejected"}:
        raise SummaryError("decision must be 'approved' or 'rejected'.")
    if reviewer_id == row.created_by:
        raise SummaryError("Someone other than the author has to review this summary.")
    if decision == "approved":
        source = db.get(SourceDocument, row.source_document_id)
        if source is None or source.review_status != "approved":
            raise SummaryError("A summary can only be approved when its source document is approved.")
        for old in db.scalars(select(SchemeSummary).where(
            SchemeSummary.scheme_id == row.scheme_id, SchemeSummary.language == row.language,
            SchemeSummary.status == "approved",
        )):
            old.status = "superseded"

    row.status = decision
    row.reviewed_by = reviewer_id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_notes = notes
    db.add(AuditEvent(actor_id=reviewer_id, action=f"summary.{decision}", entity_type="scheme_summary",
                      entity_id=row.id, detail={"notes": notes}))
    db.commit()
    return row


def review_context(db: Session, summary_id: str) -> dict:
    """Everything a reviewer needs on one screen: the draft, its source, the cited
    page text, and the summary it would replace."""
    row = db.get(SchemeSummary, summary_id)
    if row is None:
        raise SummaryError("Summary not found.")
    source = db.get(SourceDocument, row.source_document_id)
    scheme = db.get(Scheme, row.scheme_id)
    chunks = db.scalars(
        select(DocumentChunk).where(DocumentChunk.source_document_id == row.source_document_id)
        .order_by(DocumentChunk.ordinal)
    ).all()
    cited = [
        {"pages": [c.page_start, c.page_end], "section": c.section_heading, "text": c.text}
        for c in chunks if any(c.page_start <= p <= c.page_end for p in row.source_pages)
    ]
    current = db.scalar(select(SchemeSummary).where(
        SchemeSummary.scheme_id == row.scheme_id, SchemeSummary.language == row.language,
        SchemeSummary.status == "approved", SchemeSummary.id != row.id,
    ))
    return {
        "scheme": {"id": scheme.id, "name": scheme.name} if scheme else None,
        "source": {
            "id": source.id, "source_id": source.source_id, "title": source.title, "url": source.source_url,
            "version": source.version_label, "review_status": source.review_status, "language": source.language,
        } if source else None,
        "cited_text": cited,
        "current_approved": {"id": current.id, "text": current.text, "reviewed_by": current.reviewed_by} if current else None,
    }


def published_summaries(db: Session, scheme_ids: list[str], language: str) -> dict[str, dict]:
    """Approved summaries whose source is still approved, preferring the requested language,
    then English, then any other language. Returns {scheme_id: summary payload}."""
    if not scheme_ids:
        return {}
    rows = db.execute(
        select(SchemeSummary, SourceDocument)
        .join(SourceDocument, SchemeSummary.source_document_id == SourceDocument.id)
        .where(SchemeSummary.scheme_id.in_(scheme_ids), SchemeSummary.status == "approved",
               SourceDocument.review_status == "approved")
    ).all()
    preference = {language: 0, "en": 1}
    best: dict[str, tuple[int, SchemeSummary, SourceDocument]] = {}
    for s, d in rows:
        rank = preference.get(s.language, 2)
        if s.scheme_id not in best or rank < best[s.scheme_id][0]:
            best[s.scheme_id] = (rank, s, d)
    return {
        sid: {
            "text": s.text,
            "language": s.language,
            "source_id": d.source_id,
            "source_title": d.title,
            "pages": ", ".join(map(str, s.source_pages)),
            "url": d.source_url,
        }
        for sid, (_, s, d) in best.items()
    }
