"""Signed-in staff headers shared by fixtures and tests (see conftest.py)."""
from sqlalchemy import select

# Request headers for two signed-in staff accounts, filled in by the `client` fixture:
# ADMIN is an admin (also the usual author); REVIEWER is a second person, for four-eyes review.
ADMIN: dict[str, str] = {}
REVIEWER: dict[str, str] = {}
PASSWORDS = {"admin@test.gov.in": "correct horse battery staple", "reviewer@test.gov.in": "another long passphrase 42"}
# Authenticator secrets of accounts that have set up two-factor sign-in, by email.
TOTP_SECRETS: dict[str, str] = {}
RECOVERY_CODES: dict[str, list[str]] = {}


def totp_now(email: str, allow_reuse: bool = True) -> str:
    """The current authenticator code for a test account. Real codes can't be reused within
    their 30 seconds; tests sign in many times quickly, so by default the replay marker is cleared."""
    from app.db.models import User
    from app.db.session import session_factory
    from app.services.auth import mfa

    if allow_reuse:
        db = session_factory()()
        user = db.scalar(select(User).where(User.email == email))
        user.totp_last_step = None
        db.commit()
        db.close()
    return mfa._code_at(TOTP_SECRETS[email], mfa.current_step())


def headers_for(r, client) -> dict[str, str]:
    from app.core.security import SESSION_COOKIE

    cookie = r.cookies.get(SESSION_COOKIE) or client.cookies.get(SESSION_COOKIE)
    client.cookies.clear()
    return {"Cookie": f"{SESSION_COOKIE}={cookie}", "X-CSRF-Token": r.json()["csrf_token"]}


def login_headers(client, email: str, password: str | None = None, complete_mfa: bool = True) -> dict[str, str]:
    """Sign in and return headers carrying that session's cookie and CSRF token.
    The client's own cookie jar is cleared, so each request says explicitly who is acting.
    With complete_mfa, the second factor is set up (first time) or entered, as the account needs."""
    from app.services.auth import mfa

    r = client.post("/api/v1/auth/login", json={"email": email, "password": password or PASSWORDS[email]})
    assert r.status_code == 200, r.text
    h = headers_for(r, client)
    state = r.json()["mfa"]
    if not complete_mfa or r.json()["user"]["must_change_password"]:
        return h
    if state["enabled"]:
        v = client.post("/api/v1/auth/mfa/verify", headers=h, json={"code": totp_now(email)})
        assert v.status_code == 200, v.text
    elif state["required"]:
        setup = client.post("/api/v1/auth/mfa/setup", headers=h).json()
        TOTP_SECRETS[email] = setup["secret"]
        e = client.post("/api/v1/auth/mfa/enable", headers=h,
                        json={"code": mfa._code_at(setup["secret"], mfa.current_step())})
        assert e.status_code == 200, e.text
        RECOVERY_CODES[email] = e.json()["recovery_codes"]
    return h
