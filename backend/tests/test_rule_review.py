"""Eligibility rules: four-eyes review and the context a reviewer sees."""
from tests.conftest import ADMIN, REVIEWER
from tests.test_api_flow import _approve_source, _setup_scheme, _upload

CONDITIONS = [{"field": "residence_state", "operator": "eq", "value": "Maharashtra"},
              {"field": "annual_income", "operator": "lte", "value": 250000}]


def _rule(client, doc_id, headers=ADMIN, **kw):
    body = {"rule_id": "TEST-RULE-1", "scheme_id": "TEST-SCHEME-1", "source_document_id": doc_id,
            "source_pages": [2], "conditions": CONDITIONS, **kw}
    return client.post("/api/v1/admin/rules", headers=headers, json=body)


def test_rule_context_shows_cited_pages_and_author(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    created = _rule(client, doc["id"])
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["status"] == "draft" and row["created_by_name"]

    ctx = client.get(f"/api/v1/admin/rules/{row['id']}", headers=REVIEWER).json()
    assert ctx["scheme"]["id"] == "TEST-SCHEME-1"
    assert ctx["source"]["review_status"] == "pending"
    assert ctx["cited_text"] and all(c["pages"][0] <= 2 <= c["pages"][1] for c in ctx["cited_text"])
    assert ctx["current_approved"] is None
    assert client.get("/api/v1/admin/rules/nope", headers=REVIEWER).status_code == 404
    assert client.get(f"/api/v1/admin/rules/{row['id']}").status_code == 401


def test_new_version_shows_the_one_it_replaces_and_rejection_notes(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    _approve_source(client, doc["id"])
    first = _rule(client, doc["id"]).json()
    assert client.post(f"/api/v1/admin/rules/{first['id']}/review", headers=REVIEWER,
                       json={"decision": "approved"}).status_code == 200

    second = _rule(client, doc["id"], headers=REVIEWER,
                   conditions=[{"field": "annual_income", "operator": "lte", "value": 300000}]).json()
    assert second["version"] == 2
    ctx = client.get(f"/api/v1/admin/rules/{second['id']}", headers=ADMIN).json()
    assert ctx["current_approved"]["version"] == 1

    own = client.post(f"/api/v1/admin/rules/{second['id']}/review", headers=REVIEWER, json={"decision": "rejected", "notes": "x"})
    assert own.status_code == 400
    rejected = client.post(f"/api/v1/admin/rules/{second['id']}/review", headers=ADMIN,
                           json={"decision": "rejected", "notes": "300000 is not on page 2"})
    assert rejected.json()["status"] == "rejected"
    ctx = client.get(f"/api/v1/admin/rules/{second['id']}", headers=ADMIN).json()
    assert ctx["review_notes"] == "300000 is not on page 2"
    assert ctx["reviewed_by_name"]
    # The approved version stays in force.
    listed = client.get("/api/v1/admin/rules?status=approved", headers=ADMIN).json()
    assert [r["version"] for r in listed] == [1]
