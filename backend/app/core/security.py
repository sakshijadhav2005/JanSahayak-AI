"""Staff authentication and authorisation (guide section 16).

- Session cookie: HTTP-only, SameSite=Strict, Secure outside development, scoped to /api.
  Only a SHA-256 of its value is stored server-side.
- CSRF: every state-changing request must send X-CSRF-Token matching the session.
  The token is returned by /auth/login and /auth/me and kept in page memory.
- Roles are checked server-side on every route; the UI hiding a button is not security.
- Two-factor sign-in: admins (and reviewers who turned it on) get a limited session after
  their password. Until the second factor is checked, or set up for an admin who has none,
  only the two-factor and sign-out routes work.
- An account with a temporary password can only change its password until it does.
"""
import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db.models import User, UserSession
from app.db.session import get_db
from app.services.auth.service import session_for_token, session_needs_mfa

SESSION_COOKIE = "jansahayak_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Allowed before the second factor is checked.
MFA_PATHS = {"/api/v1/auth/me", "/api/v1/auth/logout", "/api/v1/auth/mfa/verify", "/api/v1/auth/mfa/setup",
             "/api/v1/auth/mfa/enable"}
# Allowed while must_change_password is set.
PASSWORD_CHANGE_PATHS = {"/api/v1/auth/me", "/api/v1/auth/password", "/api/v1/auth/logout", "/api/v1/auth/mfa/verify"}

MFA_CODE_NEEDED = "Two-factor code required."
MFA_SETUP_NEEDED = "Set up two-factor sign-in before continuing."


@dataclass
class Staff:
    user: User
    session: UserSession

    @property
    def id(self) -> str:
        return self.user.id


def current_staff(request: Request, db: Session = Depends(get_db)) -> Staff:
    token = request.cookies.get(SESSION_COOKIE)
    found = session_for_token(db, token) if token else None
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    user, sess = found
    if request.method not in SAFE_METHODS:
        sent = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(sent.encode(), sess.csrf_token.encode()):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token. Reload the page and try again.")
    path = request.url.path
    if session_needs_mfa(user, sess):
        # Someone who has only the password can't change it, or do anything else, until the
        # second factor is checked. An admin who has none yet must set it up first; if they
        # still have a temporary password, they replace that first.
        allowed = MFA_PATHS | (PASSWORD_CHANGE_PATHS if not user.totp_enabled else set())
        if path not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, MFA_CODE_NEEDED if user.totp_enabled else MFA_SETUP_NEEDED)
    if user.must_change_password and path not in PASSWORD_CHANGE_PATHS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set a new password before continuing.")
    return Staff(user, sess)


def require_staff(staff: Staff = Depends(current_staff)) -> str:
    """Any reviewer or admin. Returns the user id, which is recorded as the actor."""
    return staff.id


def require_admin_role(staff: Staff = Depends(current_staff)) -> User:
    if staff.user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can manage accounts.")
    return staff.user
