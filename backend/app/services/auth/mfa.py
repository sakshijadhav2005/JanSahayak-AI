"""Two-factor sign-in: time-based one-time codes (TOTP, RFC 6238) and recovery codes.

- Works with any standard authenticator app (6 digits, 30 seconds, SHA-1).
- Secrets are encrypted at rest with AES-256-GCM under MFA_ENCRYPTION_KEY, with the
  user id as associated data, so a secret copied onto another account won't decrypt.
- A code is accepted for the previous, current or next 30-second step (clock drift),
  and never twice: the last used step is stored.
- Recovery codes are random (50 bits each), shown once, and stored as SHA-256 hashes.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

DIGITS = 6
PERIOD = 30
WINDOW = 1  # steps either side
ISSUER = "JanSahayak"
RECOVERY_CODE_COUNT = 10
_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


class MfaConfigError(RuntimeError):
    pass


# ---------- encryption of stored secrets ----------

def generate_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def _aes(key_b64: str) -> AESGCM:
    if not key_b64:
        raise MfaConfigError("MFA_ENCRYPTION_KEY is not set. Generate one with scripts/manage_users.py generate-mfa-key.")
    try:
        key = base64.urlsafe_b64decode(key_b64)
    except ValueError as e:
        raise MfaConfigError("MFA_ENCRYPTION_KEY is not valid base64.") from e
    if len(key) != 32:
        raise MfaConfigError("MFA_ENCRYPTION_KEY must decode to 32 bytes.")
    return AESGCM(key)


def encrypt_secret(secret: str, user_id: str, key_b64: str) -> str:
    nonce = os.urandom(12)
    ct = _aes(key_b64).encrypt(nonce, secret.encode(), user_id.encode())
    return "v1:" + base64.b64encode(nonce + ct).decode()


def decrypt_secret(blob: str, user_id: str, key_b64: str) -> str:
    if not blob.startswith("v1:"):
        raise MfaConfigError("Unknown secret format.")
    raw = base64.b64decode(blob[3:])
    return _aes(key_b64).decrypt(raw[:12], raw[12:], user_id.encode()).decode()


# ---------- TOTP ----------

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def verify_totp(secret: str, code: str, last_used_step: int | None, now: float | None = None) -> int | None:
    """Returns the matched step if the code is valid and not reused, else None."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != DIGITS:
        return None
    step = current_step(now)
    for s in range(step - WINDOW, step + WINDOW + 1):
        if hmac.compare_digest(_code_at(secret, s), code):
            if last_used_step is not None and s <= last_used_step:
                return None  # replay of a code already used
            return s
    return None


def provisioning_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}", safe=":@")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}")


# ---------- recovery codes ----------

def _normalize_recovery(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch in _B32)


def hash_recovery(code: str) -> str:
    return hashlib.sha256(_normalize_recovery(code).encode()).hexdigest()


def new_recovery_codes() -> tuple[list[str], list[str]]:
    """Returns (codes to show once, hashes to store)."""
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(_B32) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes, [hash_recovery(c) for c in codes]


def looks_like_recovery_code(code: str) -> bool:
    return len(_normalize_recovery(code)) == 10
