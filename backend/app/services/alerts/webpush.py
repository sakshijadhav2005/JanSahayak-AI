"""Web Push without a push library: RFC 8291 message encryption (aes128gcm, RFC 8188) and
RFC 8292 VAPID signing, on the `cryptography` and PyJWT packages the app already uses.

Only the encrypted body ever leaves the server; the push service can't read it.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import struct
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RECORD_SIZE = 4096
# One record: header + payload + delimiter + 16-byte tag must fit; push services accept 4096 bytes.
MAX_PAYLOAD = RECORD_SIZE - 86 - 1 - 16


def b64u_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


@dataclass
class Derived:
    """Intermediate values, exposed for the RFC 8291 Appendix A test."""

    ecdh_secret: bytes
    ikm: bytes
    prk: bytes
    cek: bytes
    nonce: bytes


def derive(ua_public: bytes, auth_secret: bytes, as_private: ec.EllipticCurvePrivateKey, salt: bytes) -> Derived:
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = as_private.exchange(ec.ECDH(), ua_key)
    key_info = b"WebPush: info\x00" + ua_public + _public_bytes(as_private.public_key())
    ikm = _hmac(_hmac(auth_secret, ecdh_secret), key_info + b"\x01")  # HKDF, one 32-byte block
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    return Derived(ecdh_secret, ikm, prk, cek, nonce)


def encrypt(
    payload: bytes, p256dh: str, auth: str, *,
    as_private: ec.EllipticCurvePrivateKey | None = None, salt: bytes | None = None,
) -> bytes:
    """The aes128gcm body for one subscription. as_private and salt are only fixed in tests."""
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("Push payload is too large.")
    ua_public, auth_secret = b64u_decode(p256dh), b64u_decode(auth)
    if len(ua_public) != 65 or ua_public[0] != 4 or len(auth_secret) != 16:
        raise ValueError("The subscription keys are malformed.")
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    d = derive(ua_public, auth_secret, as_private, salt)
    as_public = _public_bytes(as_private.public_key())
    header = salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public
    return header + AESGCM(d.cek).encrypt(d.nonce, payload + b"\x02", None)


class Vapid:
    """The server's identity towards push services (RFC 8292)."""

    def __init__(self, private_key_b64u: str, subject: str):
        raw = b64u_decode(private_key_b64u)
        if len(raw) != 32:
            raise ValueError("VAPID_PRIVATE_KEY must be the 32-byte raw key, base64url (see scripts/make_vapid_keys.py).")
        self.key = ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
        self.public_key = b64u_encode(_public_bytes(self.key.public_key()))
        if not subject.startswith(("mailto:", "https://")):
            raise ValueError("VAPID_SUBJECT must be a mailto: or https: contact for the push service operators.")
        self.subject = subject

    def headers(self, endpoint: str, now: int | None = None) -> dict[str, str]:
        parts = urlsplit(endpoint)
        now = int(time.time()) if now is None else now
        token = jwt.encode({"aud": f"{parts.scheme}://{parts.netloc}", "exp": now + 12 * 3600, "sub": self.subject},
                           self.key, algorithm="ES256")
        return {"Authorization": f"vapid t={token}, k={self.public_key}"}


def new_vapid_private_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return b64u_encode(key.private_numbers().private_value.to_bytes(32, "big"))
