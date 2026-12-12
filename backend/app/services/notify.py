"""Email notifications for staff. Citizens have no accounts and get none.

- change alerts: an official document changed (sent to active admins)
- review digest: what's waiting for review that each person is allowed to decide
  (drafts written by someone else), sent only to people with something waiting
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import EligibilityRule, SchemeChecklist, SchemeSummary, SourceCheck, SourceDocument, User
from app.services.email.sender import Email, EmailSender, send_quietly


def _admin_link(settings: Settings) -> str:
    return f"{settings.public_base_url.rstrip('/')}/#/admin"


def change_alerts(db: Session, checks: list[SourceCheck], settings: Settings) -> list[Email]:
    changed = [c for c in checks if c.status == "changed"]
    if not changed:
        return []
    lines = []
    for c in changed:
        d = db.get(SourceDocument, c.source_document_id)
        lines.append(f"- {d.title} ({d.source_id}, version {d.version_label or 'unlabelled'})\n  {d.source_url}")
    body = ("The official file at these addresses no longer matches the approved version:\n\n" + "\n".join(lines) +
            "\n\nThe app keeps citing the approved version until someone registers the new file and it's reviewed. "
            f"The new files were saved on the server for you. Open the dashboard: {_admin_link(settings)}\n")
    admins = db.scalars(select(User).where(User.role == "admin", User.is_active.is_(True)))
    return [Email(to=a.email, subject=f"{len(changed)} official document(s) changed", body=f"Hello {a.display_name},\n\n{body}")
            for a in admins]


def review_digests(db: Session, settings: Settings) -> list[Email]:
    sources = db.scalars(select(SourceDocument).where(SourceDocument.review_status == "pending")).all()
    drafts = {
        "summaries": db.scalars(select(SchemeSummary).where(SchemeSummary.status == "draft")).all(),
        "checklists": db.scalars(select(SchemeChecklist).where(SchemeChecklist.status == "draft")).all(),
        "eligibility rules": db.scalars(select(EligibilityRule).where(EligibilityRule.status == "draft")).all(),
    }
    out = []
    for u in db.scalars(select(User).where(User.is_active.is_(True))):
        counts = {k: sum(1 for r in rows if r.created_by != u.id) for k, rows in drafts.items()}
        counts["source documents"] = len(sources)
        waiting = {k: n for k, n in counts.items() if n}
        if not waiting:
            continue
        lines = "\n".join(f"- {n} {k}" for k, n in waiting.items())
        out.append(Email(to=u.email, subject="Waiting for your review in JanSahayak",
                         body=f"Hello {u.display_name},\n\nThese are waiting for a reviewer other than their author:\n\n"
                              f"{lines}\n\nNothing reaches citizens until it's approved. Review them at {_admin_link(settings)}\n"))
    return out


def send_all(sender: EmailSender | None, emails: list[Email]) -> int:
    if sender is None:
        return 0
    for e in emails:
        send_quietly(sender, e)
    return len(emails)
