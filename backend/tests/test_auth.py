"""Staff accounts, sessions, CSRF and roles."""
from datetime import timedelta

from sqlalchemy import select

from app.db.models import AuditEvent, User, UserSession, utcnow
from app.db.session import session_factory
from tests.auth_state import ADMIN, REVIEWER, login_headers

GENERIC = "Email or password is incorrect"


def _login(client, email, password):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    client.cookies.clear()
    return r


def _new_user(client, email="new@test.gov.in", role="reviewer", pw="temporary pass 12345"):
    r = client.post("/api/v1/admin/users", headers=ADMIN,
                    json={"email": email, "display_name": "New Person", "role": role, "temporary_password": pw})
    assert r.status_code == 201, r.text
    return r.json()


def test_cookie_is_httponly_strict_and_scoped(client):
    r = client.post("/api/v1/auth/login", json={"email": "ADMIN@test.gov.in ", "password": "correct horse battery staple"})
    client.cookies.clear()
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 200 and "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
    assert "csrf_token" in r.json() and "password_hash" not in r.text


def test_wrong_password_and_unknown_email_look_the_same(client):
    bad_pw = _login(client, "admin@test.gov.in", "wrong password here")
    no_user = _login(client, "nobody@test.gov.in", "wrong password here")
    assert bad_pw.status_code == no_user.status_code == 401
    assert bad_pw.json() == no_user.json() and GENERIC in bad_pw.json()["detail"]


def test_lockout_after_repeated_failures_and_admin_reset(client):
    user = _new_user(client)
    for _ in range(5):
        assert _login(client, "new@test.gov.in", "not the password").status_code == 401
    assert _login(client, "new@test.gov.in", "temporary pass 12345").status_code == 401  # locked, even with the right one
    listed = {u["email"]: u for u in client.get("/api/v1/admin/users", headers=ADMIN).json()}
    assert listed["new@test.gov.in"]["locked"] is True
    r = client.post(f"/api/v1/admin/users/{user['id']}/reset-password", headers=ADMIN,
                    json={"temporary_password": "fresh temporary 678"})
    assert r.status_code == 200 and r.json()["locked"] is False and r.json()["must_change_password"] is True
    assert _login(client, "new@test.gov.in", "fresh temporary 678").status_code == 200


def test_state_changes_need_the_csrf_token(client):
    no_csrf = {"Cookie": ADMIN["Cookie"]}
    assert client.get("/api/v1/admin/sources", headers=no_csrf).status_code == 200  # reads are fine
    r = client.post("/api/v1/admin/schemes", headers=no_csrf, json={"id": "X-SCHEME-1", "name": "X", "jurisdiction": "Maharashtra"})
    assert r.status_code == 403
    wrong = {**ADMIN, "X-CSRF-Token": REVIEWER["X-CSRF-Token"]}  # another session's token
    assert client.post("/api/v1/admin/schemes", headers=wrong, json={"id": "X-SCHEME-1", "name": "X", "jurisdiction": "Maharashtra"}).status_code == 403


def test_logout_revokes_the_session(client):
    h = login_headers(client, "reviewer@test.gov.in")
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 200  # other sessions unaffected


def test_expired_session_is_rejected(client):
    h = login_headers(client, "reviewer@test.gov.in")
    db = session_factory()()
    for s in db.scalars(select(UserSession)):
        s.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    db.close()
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_only_admins_manage_accounts(client):
    assert client.get("/api/v1/admin/users", headers=REVIEWER).status_code == 403
    r = client.post("/api/v1/admin/users", headers=REVIEWER,
                    json={"email": "x@test.gov.in", "display_name": "X", "role": "admin", "temporary_password": "temporary pass 12345"})
    assert r.status_code == 403
    users = {u["email"]: u for u in client.get("/api/v1/admin/users", headers=ADMIN).json()}
    assert users["reviewer@test.gov.in"]["role"] == "reviewer"


def test_temporary_password_must_be_changed_first(client):
    _new_user(client)
    h = login_headers(client, "new@test.gov.in", "temporary pass 12345")
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["user"]["must_change_password"] is True
    assert client.get("/api/v1/admin/sources", headers=h).status_code == 403

    bad = client.post("/api/v1/auth/password", headers=h, json={"current_password": "temporary pass 12345", "new_password": "short"})
    assert bad.status_code == 400 and "12" in bad.json()["detail"]
    same = client.post("/api/v1/auth/password", headers=h,
                       json={"current_password": "temporary pass 12345", "new_password": "temporary pass 12345"})
    assert same.status_code == 400
    ok = client.post("/api/v1/auth/password", headers=h,
                     json={"current_password": "temporary pass 12345", "new_password": "my own new passphrase"})
    assert ok.status_code == 200 and ok.json()["user"]["must_change_password"] is False
    assert client.get("/api/v1/admin/sources", headers=h).status_code == 200


def test_changing_password_signs_out_other_sessions(client):
    other = login_headers(client, "reviewer@test.gov.in")
    r = client.post("/api/v1/auth/password", headers=REVIEWER,
                    json={"current_password": "another long passphrase 42", "new_password": "a brand new passphrase"})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=other).status_code == 401
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 200  # the session that changed it stays


def test_deactivating_signs_the_person_out_immediately(client):
    users = {u["email"]: u for u in client.get("/api/v1/admin/users", headers=ADMIN).json()}
    rid = users["reviewer@test.gov.in"]["id"]
    assert client.post(f"/api/v1/admin/users/{rid}", headers=ADMIN, json={"is_active": False}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=REVIEWER).status_code == 401
    assert _login(client, "reviewer@test.gov.in", "another long passphrase 42").status_code == 401


def test_admin_cannot_lock_themselves_out(client):
    me = client.get("/api/v1/auth/me", headers=ADMIN).json()["user"]
    r = client.post(f"/api/v1/admin/users/{me['id']}", headers=ADMIN, json={"role": "reviewer"})
    assert r.status_code == 400
    assert client.post(f"/api/v1/admin/users/{me['id']}", headers=ADMIN, json={"is_active": False}).status_code == 400


def test_duplicate_and_weak_accounts_rejected(client):
    base = {"display_name": "Y", "role": "reviewer", "temporary_password": "temporary pass 12345"}
    assert client.post("/api/v1/admin/users", headers=ADMIN, json={**base, "email": "Reviewer@test.gov.in"}).status_code == 400
    assert client.post("/api/v1/admin/users", headers=ADMIN, json={**base, "email": "y@test.gov.in", "temporary_password": "aaaaaaaaaaaaaa"}).status_code == 400
    assert client.post("/api/v1/admin/users", headers=ADMIN, json={**base, "email": "y@test.gov.in", "role": "superuser"}).status_code == 400


def test_audit_records_real_user_ids(client, pdf_bytes):
    client.post("/api/v1/admin/schemes", headers=ADMIN, json={"id": "AUD-SCHEME-1", "name": "Audit", "jurisdiction": "Maharashtra"})
    me = client.get("/api/v1/auth/me", headers=ADMIN).json()["user"]
    db = session_factory()()
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "scheme.create"))
    assert event.actor_id == me["id"] and db.get(User, event.actor_id).email == "admin@test.gov.in"
    db.close()
