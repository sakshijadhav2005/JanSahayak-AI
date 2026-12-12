"""Change detection for official documents (GRs, guidelines, notifications).

Re-downloads each approved source from its official URL and compares the SHA-256 with the
registered file. A change is NOT registered automatically: the new file is saved for staff,
who register it as a new version and review it like any other source. Until then the app
keeps citing the approved version, and the dashboard shows the change.

Downloads only follow redirects that stay on official domains, stop at the upload size
limit, and must be PDFs.
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from urllib.parse import urljoin

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, SourceCheck, SourceDocument
from app.services.sources.manifest import is_official_url

log = logging.getLogger(__name__)
MAX_REDIRECTS = 3


class Refused(Exception):
    pass


def download(http: httpx.Client, url: str, max_bytes: int) -> tuple[int, bytes]:
    for _ in range(MAX_REDIRECTS + 1):
        if not is_official_url(url):
            raise Refused(f"{url} is not an https URL on an official domain")
        with http.stream("GET", url, headers={"User-Agent": "JanSahayak source checker"}) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            if r.status_code != 200:
                return r.status_code, b""
            data = bytearray()
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > max_bytes:
                    raise Refused(f"file is larger than {max_bytes // (1024 * 1024)} MB")
            if not bytes(data[:5]) == b"%PDF-":
                raise Refused("the URL no longer returns a PDF")
            return 200, bytes(data)
    raise Refused("too many redirects")


def sources_to_watch(db: Session) -> list[SourceDocument]:
    return list(db.scalars(select(SourceDocument).where(SourceDocument.review_status == "approved")
                           .order_by(SourceDocument.source_id)))


def check_sources(db: Session, http: httpx.Client, save_dir: str | Path, max_bytes: int) -> list[SourceCheck]:
    out = []
    for doc in sources_to_watch(db):
        check = SourceCheck(source_document_id=doc.id, status="unchanged")
        try:
            status, data = download(http, doc.source_url, max_bytes)
            check.http_status = status
            if status != 200:
                check.status, check.detail = "unreachable", f"HTTP {status}"
            else:
                sha = hashlib.sha256(data).hexdigest()
                check.new_sha256 = sha
                if sha != doc.sha256:
                    check.status = "changed"
                    folder = Path(save_dir)
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"{doc.source_id}-{sha[:12]}.pdf"
                    path.write_bytes(data)
                    check.saved_as = str(path)
                    db.add(AuditEvent(actor_id="source-checker", action="source.change_detected",
                                      entity_type="source_document", entity_id=doc.id,
                                      detail={"old_sha256": doc.sha256, "new_sha256": sha}))
        except Refused as e:
            check.status, check.detail = "refused", str(e)
        except httpx.HTTPError as e:
            check.status, check.detail = "unreachable", type(e).__name__
        db.add(check)
        out.append(check)
        log.info("Source %s: %s %s", doc.source_id, check.status, check.detail)
    db.commit()
    return out


def latest_checks(db: Session) -> dict[str, SourceCheck]:
    """The newest check per source document."""
    newest = (select(SourceCheck.source_document_id, func.max(SourceCheck.checked_at).label("at"))
              .group_by(SourceCheck.source_document_id).subquery())
    rows = db.scalars(select(SourceCheck).join(
        newest, (SourceCheck.source_document_id == newest.c.source_document_id) & (SourceCheck.checked_at == newest.c.at)))
    return {c.source_document_id: c for c in rows}
