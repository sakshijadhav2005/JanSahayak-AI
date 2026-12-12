"""Section-aware chunking (guide section 7.3/7.4).

Chunks follow headings. A long section is split at line boundaries, and every
piece keeps its heading and the real pages it spans.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.sources.pdf_parser import Line

MAX_CHUNK_CHARS = 1500


@dataclass
class Chunk:
    ordinal: int
    section_heading: str
    page_start: int
    page_end: int
    text: str


def chunk_lines(lines: list[Line], max_chars: int = MAX_CHUNK_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    heading = ""
    buf: list[Line] = []

    def flush() -> None:
        if not buf:
            return
        text = "\n".join(l.text for l in buf).strip()
        if text:
            chunks.append(Chunk(len(chunks), heading, buf[0].page, buf[-1].page, text))
        buf.clear()

    for line in lines:
        if line.is_heading:
            flush()
            heading = line.text
            continue
        if buf and sum(len(l.text) + 1 for l in buf) + len(line.text) > max_chars:
            flush()
        buf.append(line)
    flush()
    return chunks
