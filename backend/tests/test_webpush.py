"""Web Push encryption against RFC 8291 Appendix A, and VAPID signing (RFC 8292)."""
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.services.alerts.webpush import MAX_PAYLOAD, Vapid, b64u_decode, b64u_encode, derive, encrypt

# RFC 8291, Appendix A.
PLAINTEXT = "V2hlbiBJIGdyb3cgdXAsIEkgd2FudCB0byBiZSBhIHdhdGVybWVsb24"
AS_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
AS_PUBLIC = "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"
UA_PUBLIC = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
UA_PRIVATE = "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"
SALT = "DGv6ra1nlYgDCS1FRnbzlw"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
HEADER = "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"
CIPHERTEXT = "8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ"


def _key(b64u: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(b64u_decode(b64u), "big"), ec.SECP256R1())


def test_intermediate_values_match_rfc_8291():
    d = derive(b64u_decode(UA_PUBLIC), b64u_decode(AUTH), _key(AS_PRIVATE), b64u_decode(SALT))
    assert b64u_encode(d.ecdh_secret) == "kyrL1jIIOHEzg3sM2ZWRHDRB62YACZhhSlknJ672kSs"
    assert b64u_encode(d.ikm) == "S4lYMb_L0FxCeq0WhDx813KgSYqU26kOyzWUdsXYyrg"
    assert b64u_encode(d.prk) == "09_eUZGrsvxChDCGRCdkLiDXrReGOEVeSCdCcPBSJSc"
    assert b64u_encode(d.cek) == "oIhVW04MRdy2XN9CiKLxTg"
    assert b64u_encode(d.nonce) == "4h_95klXJ5E_qnoN"


def test_message_matches_rfc_8291():
    body = encrypt(b64u_decode(PLAINTEXT), UA_PUBLIC, AUTH, as_private=_key(AS_PRIVATE), salt=b64u_decode(SALT))
    assert body == b64u_decode(HEADER) + b64u_decode(CIPHERTEXT)


def test_the_user_agent_can_decrypt_a_random_message():
    """Receiver side, as a browser does it, with the RFC's user-agent keys."""
    body = encrypt(b'{"scheme_id":"X"}', UA_PUBLIC, AUTH)
    salt, as_public = body[:16], body[21:86]
    ua = _key(UA_PRIVATE)
    secret = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    assert secret  # derive() from the receiving side:
    from app.services.alerts import webpush
    ikm = webpush._hmac(webpush._hmac(b64u_decode(AUTH), secret), b"WebPush: info\x00" + b64u_decode(UA_PUBLIC) + as_public + b"\x01")
    prk = webpush._hmac(salt, ikm)
    cek = webpush._hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = webpush._hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    assert AESGCM(cek).decrypt(nonce, body[86:], None) == b'{"scheme_id":"X"}\x02'


def test_bad_keys_and_big_payloads_are_refused():
    with pytest.raises(ValueError):
        encrypt(b"x", "AAAA", AUTH)
    with pytest.raises(ValueError):
        encrypt(b"x" * (MAX_PAYLOAD + 1), UA_PUBLIC, AUTH)


def test_vapid_header_is_a_valid_es256_token_for_the_push_origin():
    v = Vapid(UA_PRIVATE, "mailto:ops@example.gov.in")
    assert v.public_key == UA_PUBLIC  # public key derived from the raw private key
    auth = v.headers("https://fcm.googleapis.com/fcm/send/abc", now=1_000)["Authorization"]
    token = auth.removeprefix("vapid t=").split(", k=")[0]
    claims = jwt.decode(token, v.key.public_key(), algorithms=["ES256"], audience="https://fcm.googleapis.com",
                        options={"verify_exp": False})
    assert claims["sub"] == "mailto:ops@example.gov.in" and claims["exp"] == 1_000 + 12 * 3600
    with pytest.raises(ValueError):
        Vapid(UA_PRIVATE, "ops@example.gov.in")
