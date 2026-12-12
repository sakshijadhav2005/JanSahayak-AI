"""OpenID Connect sign-in (authorization code flow with PKCE).

Checks on the way back: the state matches this browser's cookie and a single-use stored
record less than 10 minutes old; the ID token's signature verifies against the provider's
published keys; issuer, audience, expiry and nonce match; and the email belongs to an
active staff account here. The provider never creates accounts.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import OidcLogin, User, as_utc, utcnow
from app.services.auth.service import _audit, normalize_email

LOGIN_TTL = timedelta(minutes=10)
ALLOWED_ALGS = ("RS256", "RS384", "RS512", "PS256", "ES256", "ES384")
MFA_AMR = {"mfa", "otp", "hwk", "sc"}  # RFC 8176 values that mean a second factor was used
DISCOVERY_TTL_S = 3600


class OidcError(Exception):
    """`code` is shown to the browser as a short reason; details go to the log only."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


@dataclass
class Provider:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    algs: tuple[str, ...]


class OidcClient:
    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        self.s = settings
        self.http = http or httpx.Client(timeout=10.0, follow_redirects=False)
        self._provider: tuple[float, Provider] | None = None

    def provider(self) -> Provider:
        if self._provider and time.monotonic() - self._provider[0] < DISCOVERY_TTL_S:
            return self._provider[1]
        url = self.s.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration"
        try:
            doc = self.http.get(url).raise_for_status().json()
        except Exception as e:
            raise OidcError("unavailable", f"discovery failed: {e}") from e
        if doc.get("issuer", "").rstrip("/") != self.s.oidc_issuer.rstrip("/"):
            raise OidcError("failed", f"discovery issuer {doc.get('issuer')!r} doesn't match OIDC_ISSUER")
        algs = tuple(a for a in doc.get("id_token_signing_alg_values_supported", ["RS256"]) if a in ALLOWED_ALGS)
        p = Provider(doc["issuer"], doc["authorization_endpoint"], doc["token_endpoint"], doc["jwks_uri"],
                     algs or ("RS256",))
        self._provider = (time.monotonic(), p)
        return p

    # ---- step 1: send the browser to the provider ----
    def start(self, db: Session) -> tuple[str, str]:
        """Returns (redirect URL, state). The caller puts `state` in a short-lived cookie."""
        p = self.provider()
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        db.add(OidcLogin(state_hash=_sha(state), nonce=nonce, code_verifier=verifier))
        db.commit()
        query = urlencode({
            "response_type": "code", "client_id": self.s.oidc_client_id, "redirect_uri": self.s.oidc_redirect_uri,
            "scope": self.s.oidc_scopes, "state": state, "nonce": nonce,
            "code_challenge": challenge, "code_challenge_method": "S256",
        })
        return f"{p.authorization_endpoint}?{query}", state

    # ---- step 2: the provider sends the browser back ----
    def finish(self, db: Session, *, code: str | None, state: str | None, cookie_state: str | None,
               error: str | None = None) -> tuple[User, dict]:
        if error:
            raise OidcError("cancelled", f"provider returned error={error}")
        if not code or not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
            raise OidcError("expired", "state missing or doesn't match this browser")
        login = db.scalar(select(OidcLogin).where(OidcLogin.state_hash == _sha(state)))
        if login is None or login.used_at is not None or as_utc(login.created_at) < utcnow() - LOGIN_TTL:
            raise OidcError("expired", "unknown, used or stale state")
        login.used_at = utcnow()
        db.commit()

        p = self.provider()
        auth = (self.s.oidc_client_id, self.s.oidc_client_secret) if self.s.oidc_client_secret else None
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": self.s.oidc_redirect_uri,
                "code_verifier": login.code_verifier}
        if not auth:
            form["client_id"] = self.s.oidc_client_id
        try:
            tokens = self.http.post(p.token_endpoint, data=form, auth=auth).raise_for_status().json()
            id_token = tokens["id_token"]
        except Exception as e:
            raise OidcError("failed", f"token exchange failed: {e}") from e

        claims = self._verify(p, id_token, login.nonce)
        if claims.get("email_verified") is False:
            raise OidcError("failed", "provider says the email isn't verified")
        email = normalize_email(str(claims.get("email") or ""))
        user = db.scalar(select(User).where(User.email == email)) if email else None
        if user is None or not user.is_active:
            raise OidcError("no_account", f"no active staff account for {email or 'missing email'}")
        if as_utc(user.locked_until) and as_utc(user.locked_until) > utcnow():
            raise OidcError("locked", "account locked")
        user.last_login_at = utcnow()
        _audit(db, user.id, "user.login_sso", user.id, amr=claims.get("amr"))
        db.commit()
        return user, claims

    def _verify(self, p: Provider, id_token: str, nonce: str) -> dict:
        try:
            header = jwt.get_unverified_header(id_token)
            if header.get("alg") not in p.algs:
                raise OidcError("failed", f"unexpected token algorithm {header.get('alg')}")
            keys = jwt.PyJWKSet.from_dict(self.http.get(p.jwks_uri).raise_for_status().json())
            key = next((k for k in keys.keys if k.key_id == header.get("kid")), None)
            if key is None:
                raise OidcError("failed", "signing key not found in the provider's key set")
            claims = jwt.decode(id_token, key.key, algorithms=list(p.algs), audience=self.s.oidc_client_id,
                                issuer=p.issuer, options={"require": ["exp", "iat", "iss", "aud", "sub"]}, leeway=60)
        except OidcError:
            raise
        except Exception as e:
            raise OidcError("failed", f"ID token rejected: {e}") from e
        if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise OidcError("failed", "nonce mismatch")
        aud = claims.get("aud")
        if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != self.s.oidc_client_id:
            raise OidcError("failed", "token issued to another client")
        return claims

    def idp_did_mfa(self, claims: dict) -> bool:
        return self.s.oidc_trust_idp_mfa and bool(MFA_AMR & set(claims.get("amr") or []))
