"""Reviewed checklists: the documents to bring and the steps to apply, per scheme and language.

Same guardrails as summaries, applied to every item: each item cites real pages of the
source, its numbers must appear on those pages, the author can't approve their own draft,
and a checklist shows only while its source is approved.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.nodes.compose import _numbers
from app.db.models import AuditEvent, DocumentChunk, Scheme, SchemeChecklist, SourceDocument
from app.services.sources.summaries import LANGUAGES, SummaryError, _source_text

KINDS = ("documents", "steps")
MAX_ITEMS = 30
MAX_ITEM_CHARS = 300


class ChecklistError(SummaryError):
    pass


def create_draft_checklist(
    db: Session, *, scheme_id: str, kind: str, language: str, items: list[dict], source_document_id: str,
    actor_id: str,
) -> SchemeChecklist:
    if kind not in KINDS:
        raise ChecklistError("kind must be documents or steps.")
    if language not in LANGUAGES:
        raise ChecklistError("language must be en, hi or mr.")
    if db.get(Scheme, scheme_id) is None:
        raise ChecklistError("Unknown scheme.")
    source = db.get(SourceDocument, source_document_id)
    if source is None:
        raise ChecklistError("Unknown source document.")
    if source.scheme_id and source.scheme_id != scheme_id:
        raise ChecklistError("That source document belongs to a different scheme.")
    if not items or len(items) > MAX_ITEMS:
        raise ChecklistError(f"Add between 1 and {MAX_ITEMS} items.")

    clean = []
    for n, item in enumerate(items, start=1):
        text = " ".join(str(item.get("text", "")).split())
        pages = sorted({int(p) for p in item.get("pages") or []})
        if not text:
            raise ChecklistError(f"Item {n} is empty.")
        if len(text) > MAX_ITEM_CHARS:
            raise ChecklistError(f"Item {n} is longer than {MAX_ITEM_CHARS} characters.")
        if not pages or any(p < 1 or p > source.page_count for p in pages):
            raise ChecklistError(f"Item {n} must cite real pages of the source (1-{source.page_count}).")
        unsupported = _numbers(text) - _numbers(_source_text(db, source.id, pages))
        if unsupported:
            raise ChecklistError(f"Item {n}: these numbers don't appear on its cited pages: "
                                 f"{', '.join(sorted(unsupported))}.")
        clean.append({"text": text, "pages": pages})

    row = SchemeChecklist(scheme_id=scheme_id, kind=kind, language=language, items=clean,
                          source_document_id=source.id, status="draft", created_by=actor_id)
    db.add(row)
    db.flush()
    db.add(AuditEvent(actor_id=actor_id, action="checklist.create_draft", entity_type="scheme_checklist",
                      entity_id=row.id, detail={"scheme_id": scheme_id, "kind": kind, "language": language}))
    db.commit()
    return row


def review_checklist(db: Session, checklist_id: str, decision: str, reviewer_id: str, notes: str = "") -> SchemeChecklist:
    row = db.get(SchemeChecklist, checklist_id)
    if row is None:
        raise ChecklistError("Checklist not found.")
    if row.status != "draft":
        raise ChecklistError(f"Only drafts can be reviewed (status is {row.status}).")
    if decision not in {"approved", "rejected"}:
        raise ChecklistError("decision must be 'approved' or 'rejected'.")
    if reviewer_id == row.created_by:
        raise ChecklistError("Someone other than the author has to review this checklist.")
    if decision == "approved":
        source = db.get(SourceDocument, row.source_document_id)
        if source is None or source.review_status != "approved":
            raise ChecklistError("A checklist can only be approved when its source document is approved.")
        for old in db.scalars(select(SchemeChecklist).where(
            SchemeChecklist.scheme_id == row.scheme_id, SchemeChecklist.kind == row.kind,
            SchemeChecklist.language == row.language, SchemeChecklist.status == "approved",
        )):
            old.status = "superseded"
    row.status = decision
    row.reviewed_by = reviewer_id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_notes = notes
    db.add(AuditEvent(actor_id=reviewer_id, action=f"checklist.{decision}", entity_type="scheme_checklist",
                      entity_id=row.id, detail={"notes": notes}))
    db.commit()
    return row


def checklist_context(db: Session, checklist_id: str) -> dict:
    row = db.get(SchemeChecklist, checklist_id)
    if row is None:
        raise ChecklistError("Checklist not found.")
    source = db.get(SourceDocument, row.source_document_id)
    scheme = db.get(Scheme, row.scheme_id)
    pages = {p for item in row.items for p in item["pages"]}
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.source_document_id == row.source_document_id)
                        .order_by(DocumentChunk.ordinal)).all()
    current = db.scalar(select(SchemeChecklist).where(
        SchemeChecklist.scheme_id == row.scheme_id, SchemeChecklist.kind == row.kind,
        SchemeChecklist.language == row.language, SchemeChecklist.status == "approved", SchemeChecklist.id != row.id))
    return {
        "scheme": {"id": scheme.id, "name": scheme.name} if scheme else None,
        "source": {"id": source.id, "source_id": source.source_id, "title": source.title, "url": source.source_url,
                   "version": source.version_label, "review_status": source.review_status,
                   "language": source.language} if source else None,
        "cited_text": [{"pages": [c.page_start, c.page_end], "section": c.section_heading, "text": c.text}
                       for c in chunks if any(c.page_start <= p <= c.page_end for p in pages)],
        "current_approved": {"id": current.id, "items": current.items} if current else None,
    }


def published_checklist(db: Session, scheme_id: str, kind: str, language: str) -> dict | None:
    """The approved checklist whose source is still approved: requested language, then English, then any."""
    rows = db.execute(
        select(SchemeChecklist, SourceDocument)
        .join(SourceDocument, SchemeChecklist.source_document_id == SourceDocument.id)
        .where(SchemeChecklist.scheme_id == scheme_id, SchemeChecklist.kind == kind,
               SchemeChecklist.status == "approved", SourceDocument.review_status == "approved")
    ).all()
    if not rows:
        return None
    preference = {language: 0, "en": 1}
    c, d = min(rows, key=lambda r: preference.get(r[0].language, 2))
    return {
        "kind": c.kind, "language": c.language, "items": c.items,
        "source": {"source_id": d.source_id, "title": d.title, "publisher": d.publisher, "url": d.source_url,
                   "version": d.version_label,
                   "effective_from": d.effective_from.isoformat() if d.effective_from else None},
        "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
    }
