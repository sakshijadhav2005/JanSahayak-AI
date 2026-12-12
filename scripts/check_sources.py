"""Check every approved source against its official URL; email admins about changes.
Run it daily from cron / Task Scheduler:

    cd backend
    python ../scripts/check_sources.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import httpx  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import init_db, session_factory  # noqa: E402
from app.services.email.sender import get_sender  # noqa: E402
from app.services.notify import change_alerts, send_all  # noqa: E402
from app.services.sources.registry import MAX_PDF_BYTES  # noqa: E402
from app.services.sources.watch import check_sources  # noqa: E402


def main() -> int:
    settings = get_settings()
    init_db()
    db = session_factory()()
    with httpx.Client(timeout=30.0, follow_redirects=False) as http:
        checks = check_sources(db, http, settings.source_watch_dir, MAX_PDF_BYTES)
    for c in checks:
        print(f"{c.status:<12} {c.source_document_id} {c.detail or ''} {c.saved_as or ''}")
    sent = send_all(get_sender(settings), change_alerts(db, checks, settings))
    changed = sum(c.status == "changed" for c in checks)
    print(f"{len(checks)} checked, {changed} changed, {sent} alert email(s) sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
