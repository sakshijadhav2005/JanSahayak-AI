"""Scheme comparison and the 'updated' timestamp."""
from tests.conftest import ADMIN, REVIEWER
from tests.test_api_flow import _approve_source, _setup_scheme, _upload


def _second_scheme(client):
    r = client.post("/api/v1/admin/schemes", headers=ADMIN, json={
        "id": "TEST-SCHEME-2", "name": "Second synthetic scheme", "jurisdiction": "Maharashtra"})
    assert r.status_code == 201, r.text


def test_compare_uses_only_reviewed_data(client, pdf_bytes):
    _setup_scheme(client)
    _second_scheme(client)
    doc_id = _upload(client, pdf_bytes).json()["id"]
    _approve_source(client, doc_id)
    rule = client.post("/api/v1/admin/rules", headers=ADMIN, json={
        "rule_id": "RULE-1", "scheme_id": "TEST-SCHEME-1", "source_document_id": doc_id, "source_pages": [2],
        "conditions": [{"field": "annual_income", "operator": "lte", "value": 250000}]}).json()
    draft_rule = client.post("/api/v1/admin/rules", headers=ADMIN, json={
        "rule_id": "RULE-2", "scheme_id": "TEST-SCHEME-1", "source_document_id": doc_id, "source_pages": [2],
        "conditions": [{"field": "residence_state", "operator": "eq", "value": "Maharashtra"}]}).json()
    client.post(f"/api/v1/admin/rules/{rule['id']}/review", headers=REVIEWER, json={"decision": "approved"})

    res = client.get("/api/v1/compare", params={"ids": "TEST-SCHEME-1,TEST-SCHEME-2"})
    assert res.status_code == 200
    one, two = res.json()
    assert [c["field"] for c in one["conditions"]] == ["annual_income"]  # the draft rule RULE-2 isn't shown
    assert one["updated_at"] and two["updated_at"] is None
    assert two["conditions"] == [] and two["documents"] is None
    assert draft_rule["status"] == "draft"


def test_compare_needs_two_or_three_known_schemes(client):
    _setup_scheme(client)
    assert client.get("/api/v1/compare", params={"ids": "TEST-SCHEME-1"}).status_code == 400
    assert client.get("/api/v1/compare", params={"ids": "TEST-SCHEME-1,NOPE"}).status_code == 404
