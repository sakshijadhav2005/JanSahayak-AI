"""Opt-in alerts: a browser subscribes to schemes; when a scheme's reviewed information is
approved, each subscribed browser gets a push saying so. Nothing identifies the person."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.messages import msg
from app.db.models import AlertSubscription, Scheme
from app.services.alerts.webpush import Vapid, encrypt

log = logging.getLogger(__name__)

MAX_SCHEMES = 50
MAX_FAILURES = 5
# At most one alert per browser in this time: several approvals for one update shouldn't buzz five times.
QUIET_PERIOD = timedelta(hours=1)
TTL_S = 7 * 24 * 3600


class AlertError(ValueError):
    pass


def check_endpoint(endpoint: str, allowed_hosts: list[str]) -> None:
    """The server will POST to this address, so it must be a known push service over HTTPS."""
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password or parts.port not in (None, 443):
        raise AlertError("That isn't a browser push address.")
    if not any(host == h or (h.startswith(".") and host.endswith(h)) for h in allowed_hosts):
        raise AlertError("This browser's push service isn't supported.")


def subscribe(db: Session, settings: Settings, *, endpoint: str, p256dh: str, auth: str,
              scheme_ids: list[str], language: str) -> AlertSubscription | None:
    """Create or replace this browser's subscription. An empty scheme list removes it."""
    check_endpoint(endpoint, settings.push_allowed_host_list)
    try:
        encrypt(b"x", p256dh, auth)  # proves the keys are usable before storing them
    except ValueError as e:
        raise AlertError(str(e)) from e
    wanted = sorted(set(scheme_ids))
    if len(wanted) > MAX_SCHEMES:
        raise AlertError(f"You can follow at most {MAX_SCHEMES} schemes.")
    known = set(db.scalars(select(Scheme.id).where(Scheme.id.in_(wanted)))) if wanted else set()
    if unknown := [s for s in wanted if s not in known]:
        raise AlertError(f"Unknown scheme: {unknown[0]}.")
    row = db.scalar(select(AlertSubscription).where(AlertSubscription.endpoint == endpoint))
    if not wanted:
        if row:
            db.delete(row)
            db.commit()
        return None
    if row is None:
        row = AlertSubscription(endpoint=endpoint)
        db.add(row)
    row.p256dh, row.auth, row.scheme_ids, row.language, row.failures = p256dh, auth, wanted, language, 0
    db.commit()
    return row


def unsubscribe(db: Session, endpoint: str) -> bool:
    row = db.scalar(select(AlertSubscription).where(AlertSubscription.endpoint == endpoint))
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def notify_scheme(db: Session, settings: Settings, scheme_id: str, http: httpx.Client,
                  now: datetime | None = None) -> dict[str, int]:
    """Push "this scheme changed" to every browser following it. Returns counts by outcome."""
    counts = {"sent": 0, "quiet": 0, "removed": 0, "failed": 0}
    if not settings.alerts_enabled:
        return counts
    scheme = db.get(Scheme, scheme_id)
    if scheme is None:
        return counts
    vapid = Vapid(settings.vapid_private_key, settings.vapid_subject)
    now = now or datetime.now(timezone.utc)
    # JSON membership isn't portable across SQLite and PostgreSQL, so filter here. Fine at the
    # scale of one state's followers per scheme; move to a join table if it grows past that.
    rows = [r for r in db.scalars(select(AlertSubscription)) if scheme_id in (r.scheme_ids or [])]
    for row in rows:
        if row.last_sent_at and now - _as_utc(row.last_sent_at) < QUIET_PERIOD:
            counts["quiet"] += 1
            continue
        try:
            check_endpoint(row.endpoint, settings.push_allowed_host_list)  # the allowlist may have shrunk
            payload = json.dumps({
                "scheme_id": scheme_id,
                "title": msg("alert_title", row.language),
                "body": msg("alert_body", row.language).format(name=scheme.name),
            }, ensure_ascii=False).encode()
            res = http.post(row.endpoint, content=encrypt(payload, row.p256dh, row.auth), headers={
                **vapid.headers(row.endpoint), "TTL": str(TTL_S), "Urgency": "low",
                "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
            })
            status = res.status_code
        except (httpx.HTTPError, AlertError, ValueError) as e:
            log.warning("Alert to a %s subscriber failed: %s", urlsplit(row.endpoint).hostname, e)
            status = 0
        if status in (200, 201, 202):
            row.last_sent_at, row.failures = now, 0
            counts["sent"] += 1
        elif status in (404, 410):  # the browser unsubscribed or the address expired
            db.delete(row)
            counts["removed"] += 1
        else:
            row.failures += 1
            if row.failures >= MAX_FAILURES:
                db.delete(row)
                counts["removed"] += 1
            else:
                counts["failed"] += 1
    db.commit()
    return counts
