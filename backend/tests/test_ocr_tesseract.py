"""Real OCR through Tesseract on a scanned (image-only) page in English, Hindi and Marathi.
Skipped when no Tesseract language data is installed; see OCR_TESSDATA_DIR in .env.example."""
import os
from pathlib import Path

import fitz
import pytest

from app.services.sources.pdf_parser import OcrUnavailable, parse_pdf, tesseract_ocr

FONT = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "Nirmala.ttc"
TESSDATA = os.environ.get("OCR_TESSDATA_DIR", "")


def _ocr():
    try:
        return tesseract_ocr("eng+hin+mar", tessdata_dir=TESSDATA)
    except OcrUnavailable as e:
        pytest.skip(f"Tesseract language data not available: {e}")


def _scanned_pdf() -> bytes:
    """Page 1 has a text layer; page 2 is only a picture of text, like a scan."""
    src = fitz.open()
    page = src.new_page()
    css = f"@font-face {{font-family: dev; src: url({FONT.name});}} * {{font-family: dev; font-size: 20px;}}"
    html = ("<p>4. Eligibility</p>"
            "<p>Annual family income must not exceed Rs 250000.</p>"
            "<p>वार्षिक पारिवारिक आय 250000 रुपये से अधिक नहीं होनी चाहिए।</p>"
            "<p>अर्जदार महाराष्ट्राचा रहिवासी असावा.</p>")
    page.insert_htmlbox(fitz.Rect(50, 60, 560, 500), html, css=css, archive=fitz.Archive(str(FONT.parent)))
    picture = page.get_pixmap(dpi=200)

    out = fitz.open()
    first = out.new_page()
    first.insert_text((72, 72), "1. About the scheme\nThis demo scheme helps students with hostel fees.", fontsize=12)
    scan = out.new_page()
    scan.insert_image(scan.rect, pixmap=picture)
    return out.tobytes()


@pytest.mark.skipif(not FONT.exists(), reason="needs the Nirmala UI font to draw Devanagari")
def test_tesseract_reads_a_scanned_page_in_three_languages():
    pdf = _scanned_pdf()
    assert parse_pdf(pdf).pages_needing_ocr == [2]  # no text layer on the scan

    parsed = parse_pdf(pdf, ocr=_ocr())
    assert parsed.pages_ocr == [2] and parsed.pages_needing_ocr == []
    text = " ".join(line.text for line in parsed.lines if line.page == 2)
    assert "250000" in text
    assert "income" in text.lower()
    words = text.split()
    assert "आय" in words                  # Hindi "income", as its own word
    assert "महाराष्ट्राचा" in words         # Marathi "of Maharashtra"
    assert "रहिवासी" in words              # Marathi "resident"


def test_missing_language_data_is_reported_up_front(tmp_path):
    from app.services.sources.pdf_parser import find_tesseract

    with pytest.raises(OcrUnavailable, match="not found"):
        find_tesseract(str(tmp_path / "no-such-tesseract.exe"))
    try:
        find_tesseract()
    except OcrUnavailable:
        pytest.skip("Tesseract isn't installed")
    (tmp_path / "eng.traineddata").write_bytes(b"")  # Tesseract lists it, even though it's empty
    with pytest.raises(OcrUnavailable, match="hin, mar"):
        tesseract_ocr("eng+hin+mar", tessdata_dir=str(tmp_path))
    with pytest.raises(OcrUnavailable, match="doesn't exist"):
        tesseract_ocr("eng", tessdata_dir=str(tmp_path / "nope"))
