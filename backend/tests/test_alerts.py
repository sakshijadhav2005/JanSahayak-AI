"""Opt-in scheme alerts over Web Push: subscribe without personal details, push on approval."""
import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.api.routes.admin import push_http_factory
from app.core.config import get_settings
from app.services.alerts import webpush
from app.services.alerts.service import AlertError, check_endpoint
from tests.conftest import REVIEWER
from tests.test_checklists import _draft, _source
from tests.test_webpush import AUTH, UA_PRIVATE, UA_PUBLIC

ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-123"
SUB = {"endpoint": ENDPOINT, "keys": {"p256dh": UA_PUBLIC, "auth": AUTH}, "language": "mr"}


def _decrypt(body: bytes) -> dict:
    """What the browser does with the push (RFC 8291), using the RFC's user-agent keys."""
    salt, as_public = body[:16], body[21:86]
    ua = ec.derive_private_key(int.from_bytes(webpush.b64u_decode(UA_PRIVATE), "big"), ec.SECP256R1())
    secret = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    info = b"WebPush: info\x00" + webpush.b64u_decode(UA_PUBLIC) + as_public + b"\x01"
    prk = webpush._hmac(salt, webpush._hmac(webpush._hmac(webpush.b64u_decode(AUTH), secret), info))
    cek = webpush._hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = webpush._hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    return json.loads(AESGCM(cek).decrypt(nonce, body[86:], None)[:-1])


@pytest.fixture
def push(client):
    """Alerts switched on, with a fake push service that records what it receives."""
    settings = get_settings().model_copy(update={
        "vapid_private_key": webpush.new_vapid_private_key(), "vapid_subject": "mailto:ops@example.gov.in"})
    received: list[httpx.Request] = []
    state = {"status": 201}

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(state["status"])

    client.app.dependency_overrides[get_settings] = lambda: settings
    client.app.dependency_overrides[push_http_factory] = lambda: (lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    yield received, state
    client.app.dependency_overrides.pop(get_settings, None)
    client.app.dependency_overrides.pop(push_http_factory, None)


def test_alerts_are_off_without_keys(client):
    assert client.get("/api/v1/alerts/options").json() == {"enabled": False, "public_key": None}
    assert client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": []}).status_code == 404


def test_only_known_push_services_over_https():
    allowed = get_settings().push_allowed_host_list
    check_endpoint(ENDPOINT, allowed)
    check_endpoint("https://wns2-bl2p.notify.windows.com/w/?token=x", allowed)
    for bad in ("http://fcm.googleapis.com/x", "https://evil.example/x", "https://fcm.googleapis.com.evil.example/x",
                "https://user@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://localhost/x",
                "https://169.254.169.254/latest"):
        with pytest.raises(AlertError):
            check_endpoint(bad, allowed)


def test_approval_pushes_an_encrypted_alert_in_the_followers_language(client, pdf_bytes, push):
    received, state = push
    doc_id = _source(client, pdf_bytes)
    opts = client.get("/api/v1/alerts/options").json()
    assert opts["enabled"] and len(webpush.b64u_decode(opts["public_key"])) == 65

    assert client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": ["NOPE"]}).status_code == 400
    assert client.put("/api/v1/alerts/subscription",
                      json={**SUB, "endpoint": "https://evil.example/x", "scheme_ids": ["TEST-SCHEME-1"]}).status_code == 400
    ok = client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": ["TEST-SCHEME-1"]})
    assert ok.status_code == 200 and ok.json() == {"scheme_ids": ["TEST-SCHEME-1"]}

    draft = _draft(client, source_document_id=doc_id).json()
    assert not received  # drafts don't alert anyone
    client.post(f"/api/v1/admin/checklists/{draft['id']}/review", headers=REVIEWER, json={"decision": "approved"})
    assert len(received) == 1
    req = received[0]
    assert str(req.url) == ENDPOINT
    assert req.headers["content-encoding"] == "aes128gcm" and req.headers["authorization"].startswith("vapid t=")
    assert req.headers["authorization"].endswith("k=" + opts["public_key"])
    payload = _decrypt(req.content)
    assert payload["scheme_id"] == "TEST-SCHEME-1"
    assert payload["title"] == "योजनेची माहिती अद्ययावत झाली"

    # A second approval within the hour stays quiet.
    again = _draft(client, source_document_id=doc_id, language="hi").json()
    client.post(f"/api/v1/admin/checklists/{again['id']}/review", headers=REVIEWER, json={"decision": "approved"})
    assert len(received) == 1


def test_expired_subscriptions_are_dropped_and_people_can_stop(client, pdf_bytes, push):
    received, state = push
    doc_id = _source(client, pdf_bytes)
    client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": ["TEST-SCHEME-1"]})
    state["status"] = 410  # the browser has unsubscribed at the push service
    draft = _draft(client, source_document_id=doc_id).json()
    client.post(f"/api/v1/admin/checklists/{draft['id']}/review", headers=REVIEWER, json={"decision": "approved"})
    assert len(received) == 1

    from app.db.models import AlertSubscription
    from app.db.session import session_factory
    with session_factory()() as db:
        assert db.query(AlertSubscription).count() == 0

    client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": ["TEST-SCHEME-1"]})
    assert client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": []}).json() == {"scheme_ids": []}
    client.put("/api/v1/alerts/subscription", json={**SUB, "scheme_ids": ["TEST-SCHEME-1"]})
    assert client.post("/api/v1/alerts/unsubscribe", json={"endpoint": ENDPOINT}).json() == {"scheme_ids": []}
    with session_factory()() as db:
        assert db.query(AlertSubscription).count() == 0
