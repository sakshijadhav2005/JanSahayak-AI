"""Register, review and supersede source documents.

New sources start as `pending`; their chunks are invisible to citizens until a
reviewer approves them. Approving a new version of a source_id supersedes the
previous approved version.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, DocumentChunk, Scheme, SourceDocument
from app.services.sources.chunker import chunk_lines
from app.services.sources.manifest import SourceManifest
from app.services.sources.pdf_parser import parse_pdf

MAX_PDF_BYTES = 25 * 1024 * 1024


class SourceError(ValueError):
    pass


def register_source(db: Session, manifest: SourceManifest, pdf_bytes: bytes, actor_id: str,
                    ocr=None) -> SourceDocument:
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise SourceError("PDF is larger than the 25 MB ingestion limit.")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SourceError("File is not a PDF.")
    if manifest.scheme_id and db.get(Scheme, manifest.scheme_id) is None:
        raise SourceError(f"Unknown scheme_id {manifest.scheme_id!r}; register the scheme first.")

    sha = hashlib.sha256(pdf_bytes).hexdigest()
    existing = db.scalar(
        select(SourceDocument).where(SourceDocument.source_id == manifest.source_id, SourceDocument.sha256 == sha)
    )
    if existing:
        raise SourceError(f"This exact file is already registered as {existing.id}.")

    parsed = parse_pdf(pdf_bytes, ocr=ocr)
    chunks = chunk_lines(parsed.lines)
    if not chunks:
        raise SourceError("No text found. This looks like a scan: turn on OCR (OCR_ENABLED=true, with Tesseract "
                          "installed) or get a text PDF from the department.")

    doc = SourceDocument(
        **manifest.model_dump(),
        sha256=sha,
        page_count=parsed.page_count,
        pages_needing_ocr=parsed.pages_needing_ocr,
        pages_ocr=parsed.pages_ocr,
        review_status="pending",
    )
    doc.chunks = [
        DocumentChunk(
            ordinal=c.ordinal,
            page_start=c.page_start,
            page_end=c.page_end,
            section_heading=c.section_heading,
            language=manifest.language,
            text=c.text,
        )
        for c in chunks
    ]
    db.add(doc)
    db.flush()
    db.add(AuditEvent(actor_id=actor_id, action="source.register", entity_type="source_document",
                      entity_id=doc.id, detail={"source_id": doc.source_id, "sha256": sha,
                                                "ocr_pages": parsed.pages_ocr}))
    db.commit()
    return doc


def review_source(db: Session, document_id: str, decision: str, reviewer_id: str, notes: str = "") -> SourceDocument:
    doc = db.get(SourceDocument, document_id)
    if doc is None:
        raise SourceError("Source document not found.")
    if doc.review_status != "pending":
        raise SourceError(f"Only pending documents can be reviewed (status is {doc.review_status}).")
    if decision not in {"approved", "rejected"}:
        raise SourceError("decision must be 'approved' or 'rejected'.")

    if decision == "approved":
        previous = db.scalars(
            select(SourceDocument).where(
                SourceDocument.source_id == doc.source_id,
                SourceDocument.review_status == "approved",
                SourceDocument.id != doc.id,
            )
        ).all()
        for old in previous:
            old.review_status = "superseded"
            db.add(AuditEvent(actor_id=reviewer_id, action="source.supersede", entity_type="source_document",
                              entity_id=old.id, detail={"superseded_by": doc.id}))

    doc.review_status = decision
    doc.reviewed_by = reviewer_id
    doc.reviewed_at = datetime.now(timezone.utc)
    db.add(AuditEvent(actor_id=reviewer_id, action=f"source.{decision}", entity_type="source_document",
                      entity_id=doc.id, detail={"notes": notes}))
    db.commit()
    return doc
