"""Sign-in, sessions and account management for staff."""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import SESSION_COOKIE, Staff, current_staff, require_admin_role
from app.db.models import User, UserSession
from app.db.session import get_db
from app.services.auth.mfa import MfaConfigError
from app.services.auth.oidc import OidcClient, OidcError
from app.services.email.sender import Email, get_sender, send_quietly
from app.services.auth.service import (
    AuthError, admin_reset_mfa, admin_send_reset_link, authenticate, begin_mfa_setup, change_password, create_user, enable_mfa, mfa_state,
    regenerate_recovery_codes, request_password_reset, reset_password, reset_password_with_link, revoke_session, start_session, update_user, user_out,
    verify_second_factor,
)

router = APIRouter(prefix="/api/v1")
log = logging.getLogger(__name__)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class UserIn(BaseModel):
    email: str = Field(max_length=254)
    display_name: str = Field(min_length=1, max_length=100)
    role: str
    temporary_password: str = Field(max_length=256)


class UserUpdate(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    display_name: str | None = Field(default=None, max_length=100)


class ResetIn(BaseModel):
    temporary_password: str = Field(max_length=256)


class ResetRequestIn(BaseModel):
    email: str = Field(max_length=254)


class ResetConfirmIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(max_length=256)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)


def _me(staff_user: User, sess: UserSession) -> dict:
    return {"user": user_out(staff_user), "csrf_token": sess.csrf_token, "mfa": mfa_state(staff_user, sess)}


def _mfa_key(settings: Settings) -> str:
    if not settings.mfa_encryption_key:
        raise HTTPException(503, "Two-factor sign-in isn't configured on this server (MFA_ENCRYPTION_KEY). "
                                 "Ask whoever runs the server to set it.")
    return settings.mfa_encryption_key


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=settings.session_hours * 3600, path="/api",
        httponly=True, samesite="strict", secure=settings.secure_cookies,
    )


@router.post("/auth/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)) -> dict:
    if not settings.password_login_enabled:
        raise HTTPException(403, f"Password sign-in is turned off. Use “{settings.oidc_button_label}”.")
    try:
        user = authenticate(db, body.email, body.password)
    except AuthError as e:
        raise HTTPException(401, str(e)) from e
    token, sess = start_session(db, user, settings.session_hours)
    _set_session_cookie(response, token, settings)
    return _me(user, sess)


# ---------- Sign-in through the identity provider ----------

OIDC_COOKIE = "jansahayak_oidc"
OIDC_COOKIE_PATH = "/api/v1/auth/oidc"
_oidc: tuple[int, OidcClient] | None = None


def get_oidc_client(settings: Settings = Depends(get_settings)) -> OidcClient:
    global _oidc
    if _oidc is None or _oidc[0] != id(settings):
        _oidc = (id(settings), OidcClient(settings))
    return _oidc[1]


def _admin_url(settings: Settings, suffix: str = "") -> str:
    return f"{settings.public_base_url.rstrip('/')}/#/admin{suffix}"


@router.get("/auth/oidc/start")
def oidc_start(db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
               client: OidcClient = Depends(get_oidc_client)) -> RedirectResponse:
    if not settings.oidc_enabled:
        return RedirectResponse(_admin_url(settings, "/signin-error/not_configured"), status_code=302)
    try:
        url, state = client.start(db)
    except OidcError as e:
        log.warning("SSO start failed: %s", e)
        return RedirectResponse(_admin_url(settings, f"/signin-error/{e.code}"), status_code=302)
    resp = RedirectResponse(url, status_code=302)
    # Lax, not Strict: the provider's redirect back is a cross-site navigation, and this cookie
    # has to come with it. It only ties the callback to this browser; it isn't a session.
    resp.set_cookie(OIDC_COOKIE, state, max_age=600, path=OIDC_COOKIE_PATH, httponly=True, samesite="lax",
                    secure=settings.secure_cookies)
    return resp


@router.get("/auth/oidc/callback")
def oidc_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None,
                  db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
                  client: OidcClient = Depends(get_oidc_client)) -> RedirectResponse:
    if not settings.oidc_enabled:
        return RedirectResponse(_admin_url(settings, "/signin-error/not_configured"), status_code=302)
    try:
        user, claims = client.finish(db, code=code, state=state, cookie_state=request.cookies.get(OIDC_COOKIE),
                                     error=error)
    except OidcError as e:
        log.warning("SSO sign-in refused (%s): %s", e.code, e)
        resp = RedirectResponse(_admin_url(settings, f"/signin-error/{e.code}"), status_code=302)
        resp.delete_cookie(OIDC_COOKIE, path=OIDC_COOKIE_PATH)
        return resp
    token, sess = start_session(db, user, settings.session_hours)
    if client.idp_did_mfa(claims):
        sess.mfa_verified = True
        db.commit()
    resp = RedirectResponse(_admin_url(settings), status_code=302)
    resp.delete_cookie(OIDC_COOKIE, path=OIDC_COOKIE_PATH)
    _set_session_cookie(resp, token, settings)
    return resp


@router.get("/auth/options")
def auth_options(settings: Settings = Depends(get_settings)) -> dict:
    """What the sign-in page can offer. Public; says nothing about any account."""
    return {"password_reset_by_email": settings.password_reset_enabled and settings.password_login_enabled,
            "password_reset_minutes": settings.password_reset_minutes,
            "password_login": settings.password_login_enabled,
            "sso": {"label": settings.oidc_button_label} if settings.oidc_enabled else None}


RESET_REQUESTED = ("If there's an active staff account for that email, we've sent it a link to reset the password. "
                   "Check your inbox and spam folder.")


def _password_changed_email(user: User) -> Email:
    when = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    return Email(
        to=user.email,
        subject="Your JanSahayak staff password was changed",
        body=(f"Hello {user.display_name},\n\nThe password for your JanSahayak staff account ({user.email}) "
              f"was changed on {when}, and your other signed-in devices were signed out.\n\n"
              "If you did this, you don't need to do anything.\n"
              "If you didn't, tell an admin straight away so they can lock the account.\n"),
    )


def _reset_email(user: User, token: str, settings: Settings, sent_by: User | None = None) -> Email:
    # The token goes in the URL fragment (#...), which browsers never send to a server or in a Referer.
    link = f"{settings.public_base_url.rstrip('/')}/#/admin/reset/{token}"
    why = (f"{sent_by.display_name}, an admin, sent you a link to reset the password for your JanSahayak staff "
           f"account ({user.email})." if sent_by else
           f"Someone asked to reset the password for the JanSahayak staff account {user.email}.")
    return Email(
        to=user.email,
        subject="Reset your JanSahayak staff password",
        body=(f"Hello {user.display_name},\n\n{why} "
              f"To choose a new password, open this link within {settings.password_reset_minutes} minutes:\n\n"
              f"{link}\n\n"
              "The link works once. If you weren't expecting this, ignore this email: your password hasn't changed.\n"
              "Resetting your password doesn't turn off two-factor sign-in; you'll still need your authenticator app.\n"),
    )


def _sender_or_503(settings: Settings):
    sender = get_sender(settings)
    if sender is None:
        raise HTTPException(503, "Password reset by email isn't set up on this server. Ask an admin to reset your password.")
    return sender


@router.post("/auth/password-reset/request", status_code=202)
def password_reset_request(body: ResetRequestIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
                           settings: Settings = Depends(get_settings)) -> dict:
    sender = _sender_or_503(settings)
    found = request_password_reset(db, body.email, settings.password_reset_minutes)
    if found:
        user, token = found
        tasks.add_task(send_quietly, sender, _reset_email(user, token, settings))
    return {"detail": RESET_REQUESTED}


@router.post("/auth/password-reset/confirm")
def password_reset_confirm(body: ResetConfirmIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
                           settings: Settings = Depends(get_settings)) -> dict:
    try:
        user = reset_password_with_link(db, body.token, body.new_password)
    except AuthError as e:
        raise HTTPException(400, str(e)) from e
    if sender := get_sender(settings):
        tasks.add_task(send_quietly, sender, _password_changed_email(user))
    return {"ok": True}


@router.post("/auth/logout")
def logout(response: Response, staff: Staff = Depends(current_staff), db: Session = Depends(get_db)) -> dict:
    revoke_session(db, staff.session)
    response.delete_cookie(SESSION_COOKIE, path="/api")
    return {"ok": True}


@router.get("/auth/me")
def me(staff: Staff = Depends(current_staff)) -> dict:
    return _me(staff.user, staff.session)


@router.post("/auth/password")
def set_password(body: PasswordIn, tasks: BackgroundTasks, staff: Staff = Depends(current_staff),
                 db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    try:
        change_password(db, staff.user, body.current_password, body.new_password, keep_session_id=staff.session.id)
    except AuthError as e:
        raise HTTPException(400, str(e)) from e
    if sender := get_sender(settings):
        tasks.add_task(send_quietly, sender, _password_changed_email(staff.user))
    return _me(staff.user, staff.session)


@router.post("/auth/mfa/setup")
def mfa_setup(staff: Staff = Depends(current_staff), db: Session = Depends(get_db),
              settings: Settings = Depends(get_settings)) -> dict:
    try:
        return begin_mfa_setup(db, staff.user, _mfa_key(settings))
    except (AuthError, MfaConfigError) as e:
        raise HTTPException(400, str(e)) from e


@router.post("/auth/mfa/enable")
def mfa_enable(body: CodeIn, staff: Staff = Depends(current_staff), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)) -> dict:
    try:
        codes = enable_mfa(db, staff.user, staff.session, body.code, _mfa_key(settings))
    except (AuthError, MfaConfigError) as e:
        raise HTTPException(400, str(e)) from e
    return {**_me(staff.user, staff.session), "recovery_codes": codes}


@router.post("/auth/mfa/verify")
def mfa_verify(body: CodeIn, response: Response, staff: Staff = Depends(current_staff),
               db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    try:
        verify_second_factor(db, staff.user, staff.session, body.code, _mfa_key(settings))
    except AuthError as e:
        if staff.session.revoked_at is not None:  # locked out: end this session too
            response.delete_cookie(SESSION_COOKIE, path="/api")
            raise HTTPException(401, str(e)) from e
        raise HTTPException(400, str(e)) from e
    except MfaConfigError as e:
        raise HTTPException(503, str(e)) from e
    return _me(staff.user, staff.session)


@router.post("/auth/mfa/recovery-codes")
def mfa_new_recovery_codes(body: CodeIn, staff: Staff = Depends(current_staff), db: Session = Depends(get_db),
                           settings: Settings = Depends(get_settings)) -> dict:
    try:
        return {"recovery_codes": regenerate_recovery_codes(db, staff.user, body.code, _mfa_key(settings))}
    except (AuthError, MfaConfigError) as e:
        raise HTTPException(400, str(e)) from e


@router.get("/admin/users")
def list_users(_: User = Depends(require_admin_role), db: Session = Depends(get_db)) -> list[dict]:
    return [user_out(u) for u in db.scalars(select(User).order_by(User.display_name))]


@router.post("/admin/users", status_code=201)
def add_user(body: UserIn, admin: User = Depends(require_admin_role), db: Session = Depends(get_db)) -> dict:
    try:
        return user_out(create_user(db, email=body.email, display_name=body.display_name, role=body.role,
                                    password=body.temporary_password, actor_id=admin.id))
    except AuthError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/admin/users/{user_id}")
def edit_user(user_id: str, body: UserUpdate, admin: User = Depends(require_admin_role),
              db: Session = Depends(get_db)) -> dict:
    try:
        return user_out(update_user(db, admin, user_id, role=body.role, is_active=body.is_active,
                                    display_name=body.display_name))
    except AuthError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/admin/users/{user_id}/reset-password")
def reset_user_password(user_id: str, body: ResetIn, admin: User = Depends(require_admin_role),
                        db: Session = Depends(get_db)) -> dict:
    try:
        return user_out(reset_password(db, admin, user_id, body.temporary_password))
    except AuthError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/admin/users/{user_id}/send-reset-link")
def send_user_reset_link(user_id: str, tasks: BackgroundTasks, admin: User = Depends(require_admin_role),
                         db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    if not settings.password_reset_enabled:
        raise HTTPException(503, "Email isn't set up on this server (EMAIL_BACKEND). Use Reset password instead.")
    sender = get_sender(settings)
    try:
        user, token = admin_send_reset_link(db, admin, user_id, settings.password_reset_minutes)
    except AuthError as e:
        raise HTTPException(400, str(e)) from e
    tasks.add_task(send_quietly, sender, _reset_email(user, token, settings, sent_by=admin))
    return {"detail": f"Sent a reset link to {user.email}. It works once, for {settings.password_reset_minutes} minutes. "
                      "Their password stays the same until they use it."}


@router.post("/admin/users/{user_id}/reset-2fa")
def reset_user_mfa(user_id: str, admin: User = Depends(require_admin_role), db: Session = Depends(get_db)) -> dict:
    try:
        return user_out(admin_reset_mfa(db, admin, user_id))
    except AuthError as e:
        raise HTTPException(400, str(e)) from e
