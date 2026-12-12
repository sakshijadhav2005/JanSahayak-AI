"""Sign-in through an OpenID Connect provider, against a fake provider with real signatures."""
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.api.routes.auth import get_oidc_client
from app.core.config import get_settings
from app.core.security import SESSION_COOKIE
from app.services.auth.oidc import OidcClient

ISSUER = "https://idp.example.gov.in/realms/staff"


def _key(kid):
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(k.public_key()))
    return k, {**jwk, "kid": kid, "alg": "RS256", "use": "sig"}


SIGNING, SIGNING_JWK = _key("k1")
OTHER, _ = _key("k2")


class FakeIdP:
    def __init__(self):
        self.claims: dict = {}
        self.sign_with = SIGNING
        self.token_requests: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json={
                "issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/auth", "token_endpoint": f"{ISSUER}/token",
                "jwks_uri": f"{ISSUER}/certs", "id_token_signing_alg_values_supported": ["RS256"]})
        if url.endswith("/certs"):
            return httpx.Response(200, json={"keys": [SIGNING_JWK]})
        if url.endswith("/token"):
            self.token_requests.append(dict(parse_qs(request.content.decode())))
            now = int(time.time())
            claims = {"iss": ISSUER, "aud": "jansahayak", "sub": "u1", "iat": now, "exp": now + 300, **self.claims}
            token = jwt.encode(claims, self.sign_with, algorithm="RS256", headers={"kid": "k1"})
            return httpx.Response(200, json={"id_token": token, "access_token": "x", "token_type": "Bearer"})
        return httpx.Response(404)


@pytest.fixture
def idp(client, monkeypatch):
    for k, v in {"OIDC_ISSUER": ISSUER, "OIDC_CLIENT_ID": "jansahayak", "OIDC_CLIENT_SECRET": "s3cret",
                 "PUBLIC_BASE_URL": "http://localhost:5173"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    fake = FakeIdP()
    oidc = OidcClient(get_settings(), http=httpx.Client(transport=httpx.MockTransport(fake.handler)))
    client.app.dependency_overrides[get_oidc_client] = lambda: oidc
    yield fake
    client.app.dependency_overrides.clear()


def _start(client):
    r = client.get("/api/v1/auth/oidc/start", follow_redirects=False)
    assert r.status_code == 302, r.text
    q = parse_qs(urlparse(r.headers["location"]).query)
    state_cookie = r.cookies.get("jansahayak_oidc")
    client.cookies.clear()
    return q, state_cookie


def _callback(client, state, cookie_state, code="c0de"):
    headers = {"Cookie": f"jansahayak_oidc={cookie_state}"} if cookie_state else {}
    r = client.get("/api/v1/auth/oidc/callback", params={"code": code, "state": state},
                   headers=headers, follow_redirects=False)
    session = r.cookies.get(SESSION_COOKIE)
    client.cookies.clear()
    return r, session


def _sign_in(client, idp, **claims):
    q, cookie = _start(client)
    idp.claims = {"email": "reviewer@test.gov.in", "nonce": q["nonce"][0], **claims}
    return _callback(client, q["state"][0], cookie)


def test_start_redirects_with_pkce_and_state(client, idp):
    q, cookie = _start(client)
    assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == ["http://localhost:5173/api/v1/auth/oidc/callback"]
    assert cookie == q["state"][0]
    assert client.get("/api/v1/auth/options").json()["sso"]["label"]


def test_existing_staff_member_signs_in(client, idp):
    r, session = _sign_in(client, idp)
    assert r.status_code == 302 and r.headers["location"] == "http://localhost:5173/#/admin"
    me = client.get("/api/v1/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={session}"})
    assert me.status_code == 200 and me.json()["user"]["email"] == "reviewer@test.gov.in"
    assert idp.token_requests[0]["code_verifier"]  # PKCE verifier sent with the code


def test_admin_still_needs_this_apps_code_unless_idp_mfa_is_trusted(client, idp, monkeypatch):
    _, session = _sign_in(client, idp, email="admin@test.gov.in", amr=["pwd", "otp"])
    me = client.get("/api/v1/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={session}"}).json()
    assert me["mfa"]["verified"] is False

    monkeypatch.setenv("OIDC_TRUST_IDP_MFA", "true")
    get_settings.cache_clear()
    client.app.dependency_overrides[get_oidc_client] = lambda: OidcClient(
        get_settings(), http=httpx.Client(transport=httpx.MockTransport(idp.handler)))
    _, session = _sign_in(client, idp, email="admin@test.gov.in", amr=["pwd", "otp"])
    me = client.get("/api/v1/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={session}"}).json()
    assert me["mfa"]["verified"] is True
    _, session = _sign_in(client, idp, email="admin@test.gov.in", amr=["pwd"])  # password only at the IdP
    me = client.get("/api/v1/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={session}"}).json()
    assert me["mfa"]["verified"] is False


@pytest.mark.parametrize("claims,reason", [
    ({"email": "stranger@test.gov.in"}, "no_account"),
    ({"email_verified": False}, "failed"),
    ({"aud": "someone-else"}, "failed"),
    ({"iss": "https://evil.example"}, "failed"),
    ({"nonce": "replayed"}, "failed"),
    ({"exp": 1}, "failed"),
])
def test_bad_tokens_are_refused(client, idp, claims, reason):
    r, session = _sign_in(client, idp, **claims)
    assert r.headers["location"].endswith(f"/signin-error/{reason}") and session is None


def test_token_signed_by_another_key_is_refused(client, idp):
    idp.sign_with = OTHER
    r, session = _sign_in(client, idp)
    assert r.headers["location"].endswith("/signin-error/failed") and session is None


def test_state_must_match_this_browser_and_works_once(client, idp):
    q, cookie = _start(client)
    idp.claims = {"email": "reviewer@test.gov.in", "nonce": q["nonce"][0]}
    r, _ = _callback(client, q["state"][0], None)  # e.g. a link someone else started
    assert r.headers["location"].endswith("/signin-error/expired")
    # A request without this browser's cookie doesn't use up the login, so the real person can finish…
    r, session = _callback(client, q["state"][0], cookie)
    assert r.headers["location"].endswith("/#/admin") and session
    # …and a replay of the same callback is refused.
    r, session = _callback(client, q["state"][0], cookie)
    assert r.headers["location"].endswith("/signin-error/expired") and session is None


def test_password_login_can_be_turned_off(client, idp, monkeypatch):
    monkeypatch.setenv("PASSWORD_LOGIN_ENABLED", "false")
    get_settings.cache_clear()
    r = client.post("/api/v1/auth/login", json={"email": "reviewer@test.gov.in", "password": "whatever long one"})
    assert r.status_code == 403
    assert client.get("/api/v1/auth/options").json()["password_login"] is False
