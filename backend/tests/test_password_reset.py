"""Password reset by email: single-use links, no account enumeration, two-factor stays on."""
import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.db.models import PasswordResetToken, User, utcnow
from app.services.email.sender import OUTBOX
from tests.auth_state import ADMIN, PASSWORDS, REVIEWER, login_headers

NEW_PW = "a brand new passphrase 77"


@pytest.fixture(autouse=True)
def _empty_outbox():
    OUTBOX.clear()


def _request(client, email):
    return client.post("/api/v1/auth/password-reset/request", json={"email": email})


def _token_from_outbox() -> str:
    m = re.search(r"#/admin/reset/(\S+)", OUTBOX[-1].body)
    assert m, OUTBOX[-1].body
    return m.group(1)


def _confirm(client, token, pw=NEW_PW):
    return client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": pw})


def _db():
    from app.db.session import session_factory
    return session_factory()()


def test_options_say_reset_is_available(client):
    assert client.get("/api/v1/auth/options").json()["password_reset_by_email"] is True


def test_same_answer_for_known_unknown_and_inactive_accounts(client):
    known = _request(client, "Reviewer@Test.gov.in ")
    assert known.status_code == 202 and len(OUTBOX) == 1
    assert OUTBOX[0].to == "reviewer@test.gov.in"
    assert "http://localhost:5173/#/admin/reset/" in OUTBOX[0].body

    unknown = _request(client, "nobody@test.gov.in")
    assert unknown.status_code == 202 and unknown.json() == known.json()

    db = _db()
    db.scalar(select(User).where(User.email == "reviewer@test.gov.in")).is_active = False
    db.commit()
    db.close()
    inactive = _request(client, "reviewer@test.gov.in")
    assert inactive.json() == known.json()
    assert len(OUTBOX) == 1  # nothing sent for unknown or inactive accounts


def test_reset_sets_password_signs_out_everywhere_and_works_once(client):
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 200
    _request(client, "reviewer@test.gov.in")
    token = _token_from_outbox()

    db = _db()
    assert db.scalar(select(PasswordResetToken)).token_hash != token  # only a hash is stored
    db.close()

    r = _confirm(client, token)
    assert r.status_code == 200
    assert "cookie" not in {k.lower() for k in r.headers}  # doesn't sign anyone in
    client.cookies.clear()
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 401  # old session gone
    assert OUTBOX[-1].subject == "Your JanSahayak staff password was changed"

    old = client.post("/api/v1/auth/login", json={"email": "reviewer@test.gov.in",
                                                 "password": PASSWORDS["reviewer@test.gov.in"]})
    assert old.status_code == 401
    login_headers(client, "reviewer@test.gov.in", NEW_PW)

    again = _confirm(client, token, "yet another passphrase 99")
    assert again.status_code == 400 and "expired or has already been used" in again.json()["detail"]


def test_two_factor_still_needed_after_reset(client):
    _request(client, "admin@test.gov.in")
    assert _confirm(client, _token_from_outbox()).status_code == 200
    r = client.post("/api/v1/auth/login", json={"email": "admin@test.gov.in", "password": NEW_PW})
    assert r.status_code == 200
    assert r.json()["mfa"] == {**r.json()["mfa"], "enabled": True, "verified": False}
    client.cookies.clear()
    assert client.get("/api/v1/admin/summaries", headers=ADMIN).status_code == 401  # old session revoked


def test_expired_link_is_refused(client):
    _request(client, "reviewer@test.gov.in")
    token = _token_from_outbox()
    db = _db()
    db.scalar(select(PasswordResetToken)).expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()
    assert _confirm(client, token).status_code == 400


def test_only_the_newest_link_works(client):
    _request(client, "reviewer@test.gov.in")
    first = _token_from_outbox()
    _request(client, "reviewer@test.gov.in")
    second = _token_from_outbox()
    assert _confirm(client, first).status_code == 400
    assert _confirm(client, second).status_code == 200


def test_requests_are_limited_per_account(client):
    for _ in range(4):
        assert _request(client, "reviewer@test.gov.in").status_code == 202
    assert len(OUTBOX) == 3


def test_weak_password_keeps_the_link_usable(client):
    _request(client, "reviewer@test.gov.in")
    token = _token_from_outbox()
    weak = _confirm(client, token, "short")
    assert weak.status_code == 400 and "expired" not in weak.json()["detail"]
    assert _confirm(client, token).status_code == 200


def test_changing_password_cancels_outstanding_links(client):
    _request(client, "reviewer@test.gov.in")
    token = _token_from_outbox()
    r = client.post("/api/v1/auth/password", headers=REVIEWER, json={
        "current_password": PASSWORDS["reviewer@test.gov.in"], "new_password": "changed while link was out 5"})
    assert r.status_code == 200
    assert OUTBOX[-1].subject == "Your JanSahayak staff password was changed"
    assert _confirm(client, token).status_code == 400


def test_reset_does_not_lift_a_lockout(client):
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": "reviewer@test.gov.in", "password": "wrong guess every time"})
    _request(client, "reviewer@test.gov.in")
    assert _confirm(client, _token_from_outbox()).status_code == 200
    r = client.post("/api/v1/auth/login", json={"email": "reviewer@test.gov.in", "password": NEW_PW})
    assert r.status_code == 401  # still locked for the rest of the 15 minutes


def test_reset_off_without_email_settings(client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setenv("EMAIL_BACKEND", "none")
    get_settings.cache_clear()
    assert client.get("/api/v1/auth/options").json()["password_reset_by_email"] is False
    assert _request(client, "reviewer@test.gov.in").status_code == 503


def test_console_email_and_plain_http_links_refused_outside_development():
    from app.core.config import Settings
    assert not Settings(app_env="production", email_backend="console", public_base_url="https://x.gov.in").password_reset_enabled
    smtp = dict(email_backend="smtp", smtp_host="smtp.example.gov.in", email_from="no-reply@example.gov.in")
    assert not Settings(app_env="production", public_base_url="http://x.gov.in", **smtp).password_reset_enabled
    assert Settings(app_env="production", public_base_url="https://x.gov.in", **smtp).password_reset_enabled


def _reviewer_id(client) -> str:
    users = client.get("/api/v1/admin/users", headers=ADMIN).json()
    return next(u["id"] for u in users if u["email"] == "reviewer@test.gov.in")


def test_admin_emails_a_reset_link(client):
    rid = _reviewer_id(client)
    r = client.post(f"/api/v1/admin/users/{rid}/send-reset-link", headers=ADMIN)
    assert r.status_code == 200 and "reviewer@test.gov.in" in r.json()["detail"]
    assert OUTBOX[-1].to == "reviewer@test.gov.in"
    assert "Asha Admin, an admin, sent you a link" in OUTBOX[-1].body
    # Nothing changes until the link is used: the old password and session still work.
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 200
    assert _confirm(client, _token_from_outbox()).status_code == 200
    login_headers(client, "reviewer@test.gov.in", NEW_PW)


def test_only_admins_can_send_reset_links(client):
    rid = _reviewer_id(client)
    r = client.post(f"/api/v1/admin/users/{rid}/send-reset-link", headers=REVIEWER)
    assert r.status_code == 403 and not OUTBOX


def test_admin_told_plainly_when_a_link_cant_be_sent(client):
    rid = _reviewer_id(client)
    for _ in range(3):
        assert client.post(f"/api/v1/admin/users/{rid}/send-reset-link", headers=ADMIN).status_code == 200
    r = client.post(f"/api/v1/admin/users/{rid}/send-reset-link", headers=ADMIN)
    assert r.status_code == 400 and "last hour" in r.json()["detail"]

    client.post(f"/api/v1/admin/users/{rid}", headers=ADMIN, json={"is_active": False})
    r = client.post(f"/api/v1/admin/users/{rid}/send-reset-link", headers=ADMIN)
    assert r.status_code == 400 and "deactivated" in r.json()["detail"]
    assert len(OUTBOX) == 3


def test_admin_reset_link_needs_email_configured(client, monkeypatch):
    from app.core.config import get_settings
    rid = _reviewer_id(client)
    monkeypatch.setenv("EMAIL_BACKEND", "none")
    get_settings.cache_clear()
    assert client.post(f"/api/v1/admin/users/{rid}/send-reset-link", headers=ADMIN).status_code == 503
