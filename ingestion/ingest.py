"""Command-line ingestion for official source documents.

Registers a PDF with its manifest directly into the database as `pending`. A
reviewer must still approve it (admin API or `review` command below) before it
can appear in citizen answers.

    cd backend
    python ../ingestion/ingest.py register ../data/source_manifest/MH-EXAMPLE-0001.json path/to/file.pdf --actor you@department.gov.in
    python ../ingestion/ingest.py preview <document_id>          # inspect chunks + pages before approving
    python ../ingestion/ingest.py review <document_id> approved --actor reviewer@department.gov.in
    python ../ingestion/ingest.py list

Run from the backend/ directory so the backend .env and database are used.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.db.models import SourceDocument, User  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import init_db, session_factory  # noqa: E402
from app.services.sources.manifest import SourceManifest  # noqa: E402
from app.services.auth.service import normalize_email  # noqa: E402
from app.services.sources.registry import register_source, review_source  # noqa: E402


def staff_id(db, email: str) -> str:
    """--actor must be the email of an active staff account, so the audit log names a real person."""
    user = db.scalar(select(User).where(User.email == normalize_email(email), User.is_active.is_(True)))
    if user is None:
        raise ValueError(f"No active staff account for {email}. Create one first (scripts/manage_users.py).")
    return user.id


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("manifest", type=Path)
    r.add_argument("pdf", type=Path)
    r.add_argument("--actor", required=True, help="your staff account email")
    pv = sub.add_parser("preview")
    pv.add_argument("document_id")
    rv = sub.add_parser("review")
    rv.add_argument("document_id")
    rv.add_argument("decision", choices=["approved", "rejected"])
    rv.add_argument("--actor", required=True, help="reviewer staff account email")
    rv.add_argument("--notes", default="")
    sub.add_parser("list")
    args = p.parse_args()

    init_db()
    db = session_factory()()
    try:
        if args.cmd == "register":
            manifest = SourceManifest.model_validate(json.loads(args.manifest.read_text(encoding="utf-8")))
            ocr = None
            if get_settings().ocr_enabled:
                from app.services.sources.pdf_parser import tesseract_ocr
                ocr = tesseract_ocr(get_settings().ocr_languages, tessdata_dir=get_settings().ocr_tessdata_dir,
                                    cmd=get_settings().ocr_tesseract_cmd)  # stops here if Tesseract is missing
            doc = register_source(db, manifest, args.pdf.read_bytes(), staff_id(db, args.actor), ocr=ocr)
            print(f"Registered {doc.id} ({len(doc.chunks)} chunks, {doc.page_count} pages) as PENDING.")
            if doc.pages_ocr:
                print(f"NOTE: pages {doc.pages_ocr} were read by OCR. Check that text against the scan before approving.")
            if doc.pages_needing_ocr:
                print(f"WARNING: pages {doc.pages_needing_ocr} have no selectable text and were skipped (OCR needed).")
        elif args.cmd == "preview":
            doc = db.get(SourceDocument, args.document_id)
            if doc is None:
                print("Not found.")
                return 1
            for c in sorted(doc.chunks, key=lambda c: c.ordinal):
                print(f"--- #{c.ordinal} pages {c.page_start}-{c.page_end} | {c.section_heading or '(no heading)'}")
                print(c.text[:400])
        elif args.cmd == "review":
            doc = review_source(db, args.document_id, args.decision, staff_id(db, args.actor), args.notes)
            print(f"{doc.id} is now {doc.review_status}.")
        elif args.cmd == "list":
            for d in db.scalars(select(SourceDocument).order_by(SourceDocument.created_at)):
                print(f"{d.id}  {d.review_status:<10} {d.source_id:<20} {d.version_label:<10} {d.title}")
        return 0
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
