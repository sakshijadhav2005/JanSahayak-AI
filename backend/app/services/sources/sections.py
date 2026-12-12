"""Scheme detail sections pulled straight from approved official documents.

Sections are matched by the document's own headings, deterministically, and
returned as quoted text with page references. Nothing is summarised or invented:
if an official document has no matching heading, the section is empty and the
UI says so.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from app.services.retrieval.retriever import approved_chunks

SectionKind = Literal["about", "eligibility", "documents", "application"]

# Lowercase substrings matched against section headings (English, Hindi, Marathi).
HEADING_KEYWORDS: dict[str, tuple[str, ...]] = {
    "about": ("about", "introduction", "objective", "overview", "benefit", "उद्देश", "परिचय", "लाभ", "प्रस्तावना"),
    "eligibility": ("eligib", "criteria", "पात्रता", "योग्यता", "अटी", "निकष"),
    "documents": ("document", "certificate", "दस्तावेज", "कागदपत्र", "प्रमाणपत्र"),
    "application": ("apply", "application", "procedure", "process", "how to", "आवेदन", "अर्ज", "प्रक्रिया", "नोंदणी"),
}


def scheme_section(db: Session, scheme_id: str, kind: SectionKind, today: date) -> list[dict]:
    keywords = HEADING_KEYWORDS[kind]
    chunks = approved_chunks(db, None, scheme_id, today)
    matches = [
        (c, d) for c, d in chunks.values()
        if any(k in c.section_heading.casefold() for k in keywords)
    ]
    matches.sort(key=lambda cd: (cd[1].source_id, cd[0].ordinal))
    return [
        {
            "section": c.section_heading,
            "text": c.text,
            "pages": str(c.page_start) if c.page_start == c.page_end else f"{c.page_start}-{c.page_end}",
            "language": c.language,
            "source_id": d.source_id,
            "title": d.title,
            "publisher": d.publisher,
            "url": d.source_url,
            "version": d.version_label,
            "effective_from": d.effective_from.isoformat() if d.effective_from else None,
        }
        for c, d in matches
    ]
