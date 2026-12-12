"""Print a new VAPID key pair for opt-in scheme alerts (Web Push).

    python scripts/make_vapid_keys.py

Put the private key in VAPID_PRIVATE_KEY (a secret: keep it out of git and out of the
browser) and set VAPID_SUBJECT to a mailto: or https: contact. Changing the key later
invalidates every existing subscription, so browsers would have to subscribe again.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services.alerts.webpush import Vapid, new_vapid_private_key  # noqa: E402

private = new_vapid_private_key()
print(f"VAPID_PRIVATE_KEY={private}")
print(f"# Public key (served to browsers by /api/v1/alerts/options): {Vapid(private, 'mailto:x@example.invalid').public_key}")
