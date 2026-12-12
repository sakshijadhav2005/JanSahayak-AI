"""Email each staff member what's waiting for their review (drafts by someone else).
Run it once a working day from cron / Task Scheduler:

    cd backend
    python ../scripts/notify_reviewers.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.db.session import init_db, session_factory  # noqa: E402
from app.services.email.sender import get_sender  # noqa: E402
from app.services.notify import review_digests, send_all  # noqa: E402


def main() -> int:
    settings = get_settings()
    sender = get_sender(settings)
    if sender is None:
        print("Email isn't configured (EMAIL_BACKEND); nothing sent.", file=sys.stderr)
        return 1
    init_db()
    print(f"{send_all(sender, review_digests(session_factory()(), settings))} digest email(s) sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
