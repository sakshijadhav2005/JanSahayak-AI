"""Create and recover staff accounts from the server's command line.

There are no default accounts. Use this to create the first admin; after that,
admins add reviewers from the admin screen (#/admin, "People").

    cd backend
    python ../scripts/manage_users.py create-admin --email you@department.gov.in --name "Your Name"
    python ../scripts/manage_users.py reset-password --email someone@department.gov.in
    python ../scripts/manage_users.py list
    python ../scripts/manage_users.py generate-mfa-key        # once, for MFA_ENCRYPTION_KEY
    python ../scripts/manage_users.py reset-2fa --email someone@department.gov.in   # lost phone, no other admin

Admins must set up two-factor sign-in (an authenticator app) the first time they sign in.

Passwords are typed at a hidden prompt, never passed as arguments (which end up
in shell history and process listings).
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sqlalchemy import select  # noqa: E402

from app.db.models import AuditEvent, User  # noqa: E402
from app.db.session import init_db, session_factory  # noqa: E402
from app.services.auth.passwords import hash_password, password_problem  # noqa: E402
from app.services.auth.mfa import generate_key  # noqa: E402
from app.services.auth.service import AuthError, create_user, normalize_email, reset_mfa, revoke_all_sessions  # noqa: E402

CLI_ACTOR = "cli:manage_users"


def prompt_password(email: str) -> str:
    while True:
        pw = getpass.getpass("Password (12+ characters): ")
        if problem := password_problem(pw, email):
            print(problem)
            continue
        if getpass.getpass("Repeat password: ") != pw:
            print("Passwords didn't match.")
            continue
        return pw


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    r = sub.add_parser("reset-password", help="Set a new password and unlock the account (signs it out everywhere)")
    r.add_argument("--email", required=True)
    sub.add_parser("list")
    sub.add_parser("generate-mfa-key", help="Print a new random MFA_ENCRYPTION_KEY")
    m = sub.add_parser("reset-2fa", help="Turn off two-factor for an account so it is set up again at next sign-in")
    m.add_argument("--email", required=True)
    args = p.parse_args()

    if args.cmd == "generate-mfa-key":
        print(generate_key())
        print("Put this in MFA_ENCRYPTION_KEY (secret manager, with a backup). "
              "Changing or losing it means every two-factor setup has to be reset.", file=sys.stderr)
        return 0

    init_db()
    db = session_factory()()
    try:
        if args.cmd == "create-admin":
            email = normalize_email(args.email)
            pw = prompt_password(email)
            # The person creating the account at the console chose this password, so no forced change.
            user = create_user(db, email=email, display_name=args.name, role="admin", password=pw,
                               actor_id=CLI_ACTOR, must_change_password=False)
            print(f"Created admin {user.email}. Sign in at /#/admin.")
        elif args.cmd == "reset-password":
            user = db.scalar(select(User).where(User.email == normalize_email(args.email)))
            if user is None:
                print("No account with that email.", file=sys.stderr)
                return 1
            user.password_hash = hash_password(prompt_password(user.email))
            user.failed_logins, user.locked_until, user.is_active = 0, None, True
            revoke_all_sessions(db, user.id)
            db.add(AuditEvent(actor_id=CLI_ACTOR, action="user.reset_password", entity_type="user", entity_id=user.id))
            db.commit()
            print(f"Password reset for {user.email}; the account is active and unlocked.")
        elif args.cmd == "reset-2fa":
            user = db.scalar(select(User).where(User.email == normalize_email(args.email)))
            if user is None:
                print("No account with that email.", file=sys.stderr)
                return 1
            reset_mfa(db, CLI_ACTOR, user)
            print(f"Two-factor sign-in reset for {user.email}. They'll set it up again at next sign-in.")
        elif args.cmd == "list":
            for u in db.scalars(select(User).order_by(User.email)):
                state = "active" if u.is_active else "inactive"
                two_fa = "2FA on" if u.totp_enabled else "2FA off"
                print(f"{u.email:<40} {u.role:<9} {state:<9} {two_fa:<8} {u.display_name}")
        return 0
    except AuthError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
