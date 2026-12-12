"""Two-factor sign-in (TOTP + recovery codes)."""
import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import User
from app.db.session import session_factory
from app.services.auth import mfa
from tests.auth_state import ADMIN, PASSWORDS, RECOVERY_CODES, REVIEWER, TOTP_SECRETS, login_headers, totp_now

ADMIN_EMAIL = "admin@test.gov.in"
KEY = "dGVzdC1vbmx5LWtleS1kby1ub3QtdXNlLTAxMjM0NTY="


def _user(email):
    db = session_factory()()
    u = db.scalar(select(User).where(User.email == email))
    db.close()
    return u


def _verify(client, h, code):
    return client.post("/api/v1/auth/mfa/verify", headers=h, json={"code": code})


# ---------- the algorithm ----------

def test_rfc6238_sha1_vectors():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # ASCII "12345678901234567890"
    assert mfa._code_at(secret, 59 // 30) == "287082"
    assert mfa._code_at(secret, 1111111109 // 30) == "081804"
    assert mfa._code_at(secret, 2000000000 // 30) == "279037"


def test_window_and_replay():
    s = mfa.new_secret()
    now = 1_700_000_000
    step = mfa.current_step(now)
    assert mfa.verify_totp(s, mfa._code_at(s, step - 1), None, now) == step - 1  # 30 s of clock drift is fine
    assert mfa.verify_totp(s, mfa._code_at(s, step - 2), None, now) is None
    assert mfa.verify_totp(s, mfa._code_at(s, step), step, now) is None  # already used
    assert mfa.verify_totp(s, "12345", None, now) is None


def test_secret_encryption_is_bound_to_the_user():
    blob = mfa.encrypt_secret("ABCDEFGH", "user-1", KEY)
    assert "ABCDEFGH" not in blob and mfa.decrypt_secret(blob, "user-1", KEY) == "ABCDEFGH"
    with pytest.raises(InvalidTag):
        mfa.decrypt_secret(blob, "user-2", KEY)


# ---------- sign-in flow ----------

def test_admin_is_stopped_until_two_factor_is_set_up(client):
    db = session_factory()()
    from app.services.auth.service import create_user

    create_user(db, email="admin2@test.gov.in", display_name="Second Admin", role="admin",
                password="second admin passphrase", actor_id="test", must_change_password=False)
    db.close()
    h = login_headers(client, "admin2@test.gov.in", "second admin passphrase", complete_mfa=False)
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["mfa"] == {"enabled": False, "required": True, "verified": False, "recovery_codes_left": 0}
    r = client.get("/api/v1/admin/sources", headers=h)
    assert r.status_code == 403 and r.json()["detail"].startswith("Set up two-factor")

    setup = client.post("/api/v1/auth/mfa/setup", headers=h).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/JanSahayak:admin2@test.gov.in?secret=")
    assert client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": "000000"}).status_code == 400
    ok = client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": mfa._code_at(setup["secret"], mfa.current_step())})
    assert ok.status_code == 200 and len(ok.json()["recovery_codes"]) == 10 and ok.json()["mfa"]["verified"]
    assert client.get("/api/v1/admin/sources", headers=h).status_code == 200

    stored = _user("admin2@test.gov.in")
    assert setup["secret"] not in (stored.totp_secret_enc or "")  # encrypted at rest
    assert all(c.replace("-", "") not in str(stored.recovery_code_hashes) for c in ok.json()["recovery_codes"])


def test_password_alone_is_not_enough_for_an_enrolled_admin(client):
    h = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    r = client.get("/api/v1/admin/sources", headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Two-factor code required."
    # With only the password you can't change the password either.
    pw = client.post("/api/v1/auth/password", headers=h,
                     json={"current_password": PASSWORDS[ADMIN_EMAIL], "new_password": "attacker chosen password"})
    assert pw.status_code == 403
    assert client.post("/api/v1/auth/mfa/setup", headers=h).status_code == 400  # can't re-enrol over it
    assert _verify(client, h, totp_now(ADMIN_EMAIL)).status_code == 200
    assert client.get("/api/v1/admin/sources", headers=h).status_code == 200


def test_a_code_cannot_be_used_twice(client):
    h1 = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    h2 = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    code = totp_now(ADMIN_EMAIL)
    assert _verify(client, h1, code).status_code == 200
    assert _verify(client, h2, code).status_code == 400


def test_recovery_codes_work_once(client):
    code = RECOVERY_CODES[ADMIN_EMAIL][0]
    h = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    ok = _verify(client, h, code.lower().replace("-", " "))  # forgiving about case and spacing
    assert ok.status_code == 200 and ok.json()["mfa"]["recovery_codes_left"] == 9
    h2 = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    assert _verify(client, h2, code).status_code == 400


def test_wrong_codes_lock_the_account_even_across_new_sign_ins(client):
    h = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    for _ in range(4):
        assert _verify(client, h, "000000").status_code == 400
    # Signing in again with the right password does not reset the count.
    h2 = login_headers(client, ADMIN_EMAIL, complete_mfa=False)
    locked = _verify(client, h2, "000000")
    assert locked.status_code == 401 and "locked" in locked.json()["detail"]
    assert client.get("/api/v1/auth/me", headers=h2).status_code == 401
    assert client.get("/api/v1/auth/me", headers=ADMIN).status_code == 401  # every session ended
    r = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORDS[ADMIN_EMAIL]})
    assert r.status_code == 401


def test_reviewers_may_opt_in_and_are_then_asked_for_codes(client):
    me = client.get("/api/v1/auth/me", headers=REVIEWER).json()
    assert me["mfa"]["required"] is False and me["mfa"]["enabled"] is False
    setup = client.post("/api/v1/auth/mfa/setup", headers=REVIEWER).json()
    TOTP_SECRETS["reviewer@test.gov.in"] = setup["secret"]
    assert client.post("/api/v1/auth/mfa/enable", headers=REVIEWER,
                       json={"code": mfa._code_at(setup["secret"], mfa.current_step())}).status_code == 200
    h = login_headers(client, "reviewer@test.gov.in", complete_mfa=False)
    assert client.get("/api/v1/admin/sources", headers=h).status_code == 403
    assert _verify(client, h, totp_now("reviewer@test.gov.in")).status_code == 200


def test_promotion_to_admin_requires_two_factor(client):
    rid = _user("reviewer@test.gov.in").id
    assert client.post(f"/api/v1/admin/users/{rid}", headers=ADMIN, json={"role": "admin"}).status_code == 200
    r = client.get("/api/v1/admin/sources", headers=REVIEWER)
    assert r.status_code == 403 and r.json()["detail"].startswith("Set up two-factor")


def test_admin_resets_someone_elses_two_factor_not_their_own(client):
    me = client.get("/api/v1/auth/me", headers=ADMIN).json()["user"]
    assert client.post(f"/api/v1/admin/users/{me['id']}/reset-2fa", headers=ADMIN).status_code == 400

    setup = client.post("/api/v1/auth/mfa/setup", headers=REVIEWER).json()
    client.post("/api/v1/auth/mfa/enable", headers=REVIEWER, json={"code": mfa._code_at(setup["secret"], mfa.current_step())})
    rid = _user("reviewer@test.gov.in").id
    r = client.post(f"/api/v1/admin/users/{rid}/reset-2fa", headers=ADMIN)
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 401  # signed out everywhere


def test_new_recovery_codes_need_a_current_code(client):
    bad = client.post("/api/v1/auth/mfa/recovery-codes", headers=ADMIN, json={"code": "000000"})
    assert bad.status_code == 400
    good = client.post("/api/v1/auth/mfa/recovery-codes", headers=ADMIN, json={"code": totp_now(ADMIN_EMAIL)})
    assert good.status_code == 200 and len(set(good.json()["recovery_codes"]) - set(RECOVERY_CODES[ADMIN_EMAIL])) == 10


def test_missing_server_key_is_reported_clearly(client, monkeypatch):
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", "")
    get_settings.cache_clear()
    try:
        r = client.post("/api/v1/auth/mfa/setup", headers=REVIEWER)
        assert r.status_code == 503 and "MFA_ENCRYPTION_KEY" in r.json()["detail"]
    finally:
        monkeypatch.setenv("MFA_ENCRYPTION_KEY", KEY)
        get_settings.cache_clear()
