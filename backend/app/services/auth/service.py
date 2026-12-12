"""Staff accounts and sessions."""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, PasswordResetToken, User, UserSession, as_utc, utcnow
from app.services.auth import mfa
from app.services.auth.passwords import (
    DUMMY_HASH, hash_password, needs_rehash, password_problem, verify_password,
)

ROLES = ("reviewer", "admin")
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(ValueError):
    pass


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _audit(db: Session, actor: str, action: str, user_id: str, **detail) -> None:
    db.add(AuditEvent(actor_id=actor, action=action, entity_type="user", entity_id=user_id, detail=detail))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def create_user(
    db: Session, *, email: str, display_name: str, role: str, password: str, actor_id: str,
    must_change_password: bool = True,
) -> User:
    email = normalize_email(email)
    display_name = " ".join(display_name.split())
    if not _EMAIL.match(email):
        raise AuthError("Enter a valid email address.")
    if not display_name:
        raise AuthError("Enter the person's name.")
    if role not in ROLES:
        raise AuthError("Role must be reviewer or admin.")
    if problem := password_problem(password, email):
        raise AuthError(problem)
    if db.scalar(select(User).where(User.email == email)):
        raise AuthError("An account with that email already exists.")
    user = User(email=email, display_name=display_name, role=role, password_hash=hash_password(password),
                must_change_password=must_change_password)
    db.add(user)
    db.flush()
    _audit(db, actor_id, "user.create", user.id, role=role)
    db.commit()
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    """Returns the user, or raises AuthError with one generic message whatever went wrong,
    so the response does not reveal whether an account exists or is locked."""
    generic = AuthError("Email or password is incorrect, or the account is locked after too many attempts. "
                        "Try again in 15 minutes or ask an admin.")
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    now = utcnow()
    if user is None or not user.is_active:
        verify_password(password, DUMMY_HASH)  # same work as a real check
        raise generic
    if as_utc(user.locked_until) and as_utc(user.locked_until) > now:
        verify_password(password, DUMMY_HASH)
        raise generic
    if not verify_password(password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = now + LOCKOUT
            user.failed_logins = 0
            _audit(db, user.id, "user.locked", user.id)
        db.commit()
        raise generic
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    _audit(db, user.id, "user.login", user.id)
    db.commit()
    return user


def start_session(db: Session, user: User, hours: int) -> tuple[str, UserSession]:
    token = secrets.token_urlsafe(32)
    sess = UserSession(token_hash=_hash_token(token), user_id=user.id, csrf_token=secrets.token_urlsafe(32),
                       expires_at=utcnow() + timedelta(hours=hours))
    db.add(sess)
    db.commit()
    return token, sess


def session_for_token(db: Session, token: str) -> tuple[User, UserSession] | None:
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash_token(token)))
    if sess is None or sess.revoked_at is not None or as_utc(sess.expires_at) <= utcnow():
        return None
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        return None
    return user, sess


def revoke_session(db: Session, sess: UserSession) -> None:
    sess.revoked_at = utcnow()
    db.commit()


def revoke_all_sessions(db: Session, user_id: str, except_session_id: str | None = None) -> None:
    stmt = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_session_id:
        stmt = stmt.where(UserSession.id != except_session_id)
    db.execute(stmt.values(revoked_at=utcnow()))


def change_password(db: Session, user: User, current: str, new: str, keep_session_id: str) -> None:
    if not verify_password(current, user.password_hash):
        raise AuthError("Your current password is incorrect.")
    if problem := password_problem(new, user.email):
        raise AuthError(problem)
    if verify_password(new, user.password_hash):
        raise AuthError("Choose a password different from your current one.")
    user.password_hash = hash_password(new)
    user.must_change_password = False
    revoke_all_sessions(db, user.id, except_session_id=keep_session_id)
    cancel_reset_links(db, user.id)
    _audit(db, user.id, "user.change_password", user.id)
    db.commit()


def update_user(db: Session, admin: User, user_id: str, *, role: str | None = None,
                is_active: bool | None = None, display_name: str | None = None) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AuthError("Account not found.")
    if user.id == admin.id and (role == "reviewer" or is_active is False):
        raise AuthError("You can't remove your own admin role or deactivate yourself. Ask another admin.")
    changes = {}
    if role is not None:
        if role not in ROLES:
            raise AuthError("Role must be reviewer or admin.")
        changes["role"] = [user.role, role]
        user.role = role
    if display_name is not None and display_name.strip():
        user.display_name = " ".join(display_name.split())
        changes["display_name"] = True
    if is_active is not None:
        changes["is_active"] = [user.is_active, is_active]
        user.is_active = is_active
        if not is_active:
            revoke_all_sessions(db, user.id)
            cancel_reset_links(db, user.id)
        else:
            user.failed_logins = 0
            user.locked_until = None
    _audit(db, admin.id, "user.update", user.id, **changes)
    db.commit()
    return user


def reset_password(db: Session, admin: User, user_id: str, temporary_password: str) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AuthError("Account not found.")
    if problem := password_problem(temporary_password, user.email):
        raise AuthError(problem)
    user.password_hash = hash_password(temporary_password)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    revoke_all_sessions(db, user.id)
    cancel_reset_links(db, user.id)
    _audit(db, admin.id, "user.reset_password", user.id)
    db.commit()
    return user


# ---------- Password reset by email ----------

MAX_RESET_REQUESTS_PER_HOUR = 3
RESET_LINK_INVALID = "This reset link has expired or has already been used. Ask for a new one from the sign-in page."


def cancel_reset_links(db: Session, user_id: str) -> None:
    db.execute(update(PasswordResetToken)
               .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
               .values(used_at=utcnow()))


def _recent_reset_count(db: Session, user_id: str) -> int:
    since = utcnow() - timedelta(hours=1)
    return len(db.scalars(select(PasswordResetToken.id).where(
        PasswordResetToken.user_id == user_id, PasswordResetToken.created_at > since)).all())


def _issue_reset_token(db: Session, user: User, minutes: int, actor_id: str) -> str:
    cancel_reset_links(db, user.id)  # only the newest link works
    token = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(token_hash=_hash_token(token), user_id=user.id,
                              expires_at=utcnow() + timedelta(minutes=minutes)))
    _audit(db, actor_id, "user.password_reset_requested", user.id)
    db.commit()
    return token


def request_password_reset(db: Session, email: str, minutes: int) -> tuple[User, str] | None:
    """Returns (user, token) when a link should be emailed, otherwise None. The caller answers the
    same way either way, so nobody can use this to find out which emails have accounts."""
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not user.is_active:
        return None
    if _recent_reset_count(db, user.id) >= MAX_RESET_REQUESTS_PER_HOUR:
        _audit(db, "anonymous", "user.password_reset_throttled", user.id)
        db.commit()
        return None
    return user, _issue_reset_token(db, user, minutes, "anonymous")


def admin_send_reset_link(db: Session, admin: User, user_id: str, minutes: int) -> tuple[User, str]:
    """An admin emails someone a reset link. Unlike the sign-in page, the admin is told plainly why
    it can't be sent. The password stays as it is until the person uses the link."""
    user = db.get(User, user_id)
    if user is None:
        raise AuthError("Account not found.")
    if not user.is_active:
        raise AuthError("This account is deactivated. Reactivate it before sending a reset link.")
    if _recent_reset_count(db, user.id) >= MAX_RESET_REQUESTS_PER_HOUR:
        raise AuthError(f"{MAX_RESET_REQUESTS_PER_HOUR} reset links went to this account in the last hour. "
                        "Wait a while, or give them a temporary password instead.")
    return user, _issue_reset_token(db, user, minutes, admin.id)


def reset_password_with_link(db: Session, token: str, new_password: str) -> User:
    """Sets a new password from an emailed link and signs the person out everywhere.
    It does not sign them in, and it leaves two-factor sign-in and any lockout in place:
    someone who controls the mailbox still needs the authenticator to get into an admin account."""
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_token(token)))
    now = utcnow()
    if row is None or row.used_at is not None or as_utc(row.expires_at) <= now:
        raise AuthError(RESET_LINK_INVALID)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError(RESET_LINK_INVALID)
    if problem := password_problem(new_password, user.email):
        raise AuthError(problem)  # the link stays usable so they can try another password
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.failed_logins = 0
    revoke_all_sessions(db, user.id)
    cancel_reset_links(db, user.id)
    _audit(db, user.id, "user.password_reset_by_email", user.id)
    db.commit()
    return user


def display_names(db: Session, ids: set[str]) -> dict[str, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))}


def user_out(u: User) -> dict:
    return {
        "id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role, "is_active": u.is_active,
        "must_change_password": u.must_change_password, "mfa_enabled": bool(u.totp_enabled),
        "locked": bool(as_utc(u.locked_until) and as_utc(u.locked_until) > datetime.now(timezone.utc)),
        "last_login_at": as_utc(u.last_login_at).isoformat() if u.last_login_at else None,
    }


# ---------- Two-factor sign-in ----------

MAX_MFA_FAILURES = 5


def mfa_required(user: User) -> bool:
    """Admins must use two-factor sign-in. Reviewers may turn it on."""
    return user.role == "admin"


def mfa_state(user: User, sess: UserSession) -> dict:
    return {
        "enabled": bool(user.totp_enabled),
        "required": mfa_required(user),
        "verified": bool(sess.mfa_verified),
        "recovery_codes_left": len(user.recovery_code_hashes or []) if user.totp_enabled else 0,
    }


def session_needs_mfa(user: User, sess: UserSession) -> bool:
    return not sess.mfa_verified and (user.totp_enabled or mfa_required(user))


def begin_mfa_setup(db: Session, user: User, key: str) -> dict:
    if user.totp_enabled:
        raise AuthError("Two-factor sign-in is already on. Ask an admin to reset it if you've lost your device.")
    secret = mfa.new_secret()
    user.totp_pending_secret_enc = mfa.encrypt_secret(secret, user.id, key)
    db.commit()
    return {"secret": secret, "otpauth_uri": mfa.provisioning_uri(secret, user.email)}


def enable_mfa(db: Session, user: User, sess: UserSession, code: str, key: str) -> list[str]:
    if user.totp_enabled:
        raise AuthError("Two-factor sign-in is already on.")
    if not user.totp_pending_secret_enc:
        raise AuthError("Start setup first.")
    secret = mfa.decrypt_secret(user.totp_pending_secret_enc, user.id, key)
    step = mfa.verify_totp(secret, code, None)
    if step is None:
        raise AuthError("That code didn't match. Check the time on your phone is set automatically, then try the newest code.")
    codes, hashes = mfa.new_recovery_codes()
    user.totp_secret_enc = user.totp_pending_secret_enc
    user.totp_pending_secret_enc = None
    user.totp_enabled = True
    user.totp_last_step = step
    user.recovery_code_hashes = hashes
    user.mfa_failures = 0
    sess.mfa_verified = True
    revoke_all_sessions(db, user.id, except_session_id=sess.id)  # older sessions were password-only
    _audit(db, user.id, "user.mfa_enabled", user.id)
    db.commit()
    return codes


def verify_second_factor(db: Session, user: User, sess: UserSession, code: str, key: str) -> None:
    """Accepts an authenticator code or a one-time recovery code.
    After MAX_MFA_FAILURES wrong codes the account locks and this session ends."""
    if not user.totp_enabled:
        raise AuthError("Two-factor sign-in isn't set up for this account.")
    ok = False
    used_recovery = False
    if mfa.looks_like_recovery_code(code):
        h = mfa.hash_recovery(code)
        if h in (user.recovery_code_hashes or []):
            user.recovery_code_hashes = [x for x in user.recovery_code_hashes if x != h]
            ok = used_recovery = True
    else:
        secret = mfa.decrypt_secret(user.totp_secret_enc, user.id, key)
        step = mfa.verify_totp(secret, code, user.totp_last_step)
        if step is not None:
            user.totp_last_step = step
            ok = True

    if not ok:
        user.mfa_failures += 1
        if user.mfa_failures >= MAX_MFA_FAILURES:
            user.mfa_failures = 0
            user.locked_until = utcnow() + LOCKOUT
            revoke_all_sessions(db, user.id)
            _audit(db, user.id, "user.locked", user.id, reason="mfa_failures")
            db.commit()
            raise AuthError("Too many wrong codes. The account is locked for 15 minutes.")
        db.commit()
        raise AuthError("That code didn't work. Use the newest code from your authenticator app, or a recovery code.")

    user.mfa_failures = 0
    sess.mfa_verified = True
    if used_recovery:
        _audit(db, user.id, "user.mfa_recovery_code_used", user.id, remaining=len(user.recovery_code_hashes))
    db.commit()


def regenerate_recovery_codes(db: Session, user: User, code: str, key: str) -> list[str]:
    secret = mfa.decrypt_secret(user.totp_secret_enc, user.id, key) if user.totp_enabled else None
    step = mfa.verify_totp(secret, code, user.totp_last_step) if secret else None
    if step is None:
        raise AuthError("Enter a current code from your authenticator app to make new recovery codes.")
    user.totp_last_step = step
    codes, hashes = mfa.new_recovery_codes()
    user.recovery_code_hashes = hashes
    _audit(db, user.id, "user.mfa_recovery_codes_regenerated", user.id)
    db.commit()
    return codes


def reset_mfa(db: Session, actor_id: str, user: User) -> None:
    """Turns two-factor off so the person sets it up again at next sign-in (admins must)."""
    user.totp_enabled = False
    user.totp_secret_enc = None
    user.totp_pending_secret_enc = None
    user.totp_last_step = None
    user.recovery_code_hashes = []
    user.mfa_failures = 0
    revoke_all_sessions(db, user.id)
    _audit(db, actor_id, "user.mfa_reset", user.id)
    db.commit()


def admin_reset_mfa(db: Session, admin: User, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AuthError("Account not found.")
    if user.id == admin.id:
        raise AuthError("Another admin has to reset your two-factor sign-in.")
    reset_mfa(db, admin.id, user)
    return user
