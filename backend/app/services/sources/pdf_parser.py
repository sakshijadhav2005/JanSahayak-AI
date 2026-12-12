"""PDF parsing with page provenance (guide section 7.3).

Each line keeps its real 1-based page number and a heading flag, so chunks can
cite actual pages. Pages with almost no selectable text (scans) are read with OCR
when an OCR function is given (Tesseract, see `tesseract_ocr`); otherwise they're
reported as needing OCR and skipped. OCR text is never silently mixed in: the pages
it came from are listed, so reviewers check them against the scan.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

from collections.abc import Callable

import fitz  # PyMuPDF

MIN_TEXT_CHARS_PER_PAGE = 40
_NUMBERED_HEADING = re.compile(r"^\s*(\d{1,2}|[०-९]{1,2}|[A-Z]|[IVX]{1,4})[.)]\s+\S")


@dataclass
class Line:
    page: int
    text: str
    is_heading: bool


@dataclass
class ParsedDocument:
    page_count: int
    lines: list[Line]
    pages_needing_ocr: list[int]
    pages_ocr: list[int] = None  # pages whose text came from OCR

    def __post_init__(self):
        self.pages_ocr = self.pages_ocr or []


OcrFn = Callable[[fitz.Page], list[str]]


class OcrUnavailable(RuntimeError):
    pass


def tesseract_ocr(languages: str = "eng+hin+mar", dpi: int = 300) -> OcrFn:
    """OCR through Tesseract (must be installed, with the language data for `languages`).
    Raises OcrUnavailable now rather than failing halfway through a document."""
    try:
        tessdata = fitz.get_tessdata()
    except Exception as e:  # noqa: BLE001 - PyMuPDF raises a generic error when Tesseract is missing
        raise OcrUnavailable("Tesseract isn't installed or TESSDATA_PREFIX isn't set.") from e

    def run(page: fitz.Page) -> list[str]:
        tp = page.get_textpage_ocr(language=languages, dpi=dpi, full=True, tessdata=tessdata)
        return [" ".join(l.split()) for l in page.get_text("text", textpage=tp).splitlines() if l.strip()]

    return run


def parse_pdf(data: bytes, ocr: OcrFn | None = None) -> ParsedDocument:
    doc = fitz.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        raise ValueError("Encrypted PDFs are not accepted.")
    try:
        raw: list[tuple[int, str, float, bool]] = []
        needs_ocr: list[int] = []
        ocr_pages: list[int] = []
        ocr_lines: list[Line] = []
        for index, page in enumerate(doc):
            page_no = index + 1
            if len(page.get_text("text").strip()) < MIN_TEXT_CHARS_PER_PAGE:
                text_lines = ocr(page) if ocr else []
                if sum(len(t) for t in text_lines) >= MIN_TEXT_CHARS_PER_PAGE:
                    ocr_pages.append(page_no)
                    # OCR gives no font sizes, so only numbered lines ("3. Documents") count as headings.
                    ocr_lines += [Line(page_no, t, bool(_NUMBERED_HEADING.match(t)) and len(t) <= 80
                                       and not t.endswith((".", ",", ";", "।"))) for t in text_lines]
                else:
                    needs_ocr.append(page_no)
                continue
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    text = " ".join(" ".join(s["text"].split()) for s in spans).strip()
                    size = max(s["size"] for s in spans)
                    bold = all(s["flags"] & 16 for s in spans)
                    raw.append((page_no, text, size, bold))

        body_size = statistics.median([r[2] for r in raw]) if raw else 0
        lines = [
            Line(page=p, text=t, is_heading=_looks_like_heading(t, size, bold, body_size)) for p, t, size, bold in raw
        ]
        lines = sorted(lines + ocr_lines, key=lambda l: l.page)  # stable: keeps order within a page
        return ParsedDocument(page_count=doc.page_count, lines=lines, pages_needing_ocr=needs_ocr, pages_ocr=ocr_pages)
    finally:
        doc.close()


def _looks_like_heading(text: str, size: float, bold: bool, body_size: float) -> bool:
    if len(text) > 120 or text.endswith((".", ",", ";", "।")) and not _NUMBERED_HEADING.match(text):
        return False
    larger = body_size and size >= body_size * 1.15
    return bool(larger or (bold and len(text) <= 80))
