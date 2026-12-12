"""Reviewed document checklists and application steps."""
from tests.conftest import ADMIN, REVIEWER
from tests.test_api_flow import _approve_source, _chat, _setup_scheme, _upload

DOCS = [{"text": "Domicile certificate", "pages": [3]}, {"text": "Income certificate", "pages": [3]},
        {"text": "College admission receipt", "pages": [3]}]


def _draft(client, headers=ADMIN, **kw):
    body = {"kind": "documents", "language": "en", "items": DOCS, **kw}
    return client.post("/api/v1/admin/schemes/TEST-SCHEME-1/checklists", headers=headers, json=body)


def _source(client, pdf_bytes, approve=True):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    if approve:
        _approve_source(client, doc["id"])
    return doc["id"]


def test_checklist_needs_review_then_answers_chat_and_endpoint(client, pdf_bytes):
    doc_id = _source(client, pdf_bytes)
    url = "/api/v1/schemes/TEST-SCHEME-1/checklist/documents"
    draft = _draft(client, source_document_id=doc_id)
    assert draft.status_code == 201, draft.text
    assert client.get(url).json() is None  # drafts are invisible

    cid = draft.json()["id"]
    own = client.post(f"/api/v1/admin/checklists/{cid}/review", headers=ADMIN, json={"decision": "approved"})
    assert own.status_code == 400 and "other than the author" in own.json()["detail"]
    ok = client.post(f"/api/v1/admin/checklists/{cid}/review", headers=REVIEWER, json={"decision": "approved"})
    assert ok.status_code == 200 and ok.json()["reviewed_by_name"] == "Ravi Reviewer"

    published = client.get(url + "?language=mr").json()
    assert [i["text"] for i in published["items"]] == [d["text"] for d in DOCS]
    assert published["language"] == "en"  # falls back to English

    res = _chat(client, "Which documents do I need?", scheme_id="TEST-SCHEME-1")
    assert res["generation_mode"] == "reviewed_checklist"
    assert "Income certificate" in res["answer"] and res["citations"][0]["pages"] == "3"


def test_without_checklist_chat_falls_back_to_retrieval(client, pdf_bytes):
    _source(client, pdf_bytes)
    res = _chat(client, "How to apply for this?", scheme_id="TEST-SCHEME-1")
    assert res["generation_mode"] == "extractive" and res["citations"]


def test_items_need_real_pages_and_supported_numbers(client, pdf_bytes):
    doc_id = _source(client, pdf_bytes)
    bad_page = _draft(client, source_document_id=doc_id, items=[{"text": "Income certificate", "pages": [9]}])
    assert bad_page.status_code == 400 and "real pages" in bad_page.json()["detail"]
    bad_number = _draft(client, source_document_id=doc_id,
                        items=[{"text": "Income below Rs 500000", "pages": [2]}])
    assert bad_number.status_code == 400 and "500000" in bad_number.json()["detail"]
    good_number = _draft(client, source_document_id=doc_id, kind="steps",
                         items=[{"text": "Check your family income is at most Rs 250000", "pages": [2]},
                                {"text": "Apply online on the official portal", "pages": [3]}])
    assert good_number.status_code == 201


def test_unapproved_source_blocks_approval_and_new_version_supersedes(client, pdf_bytes):
    doc_id = _source(client, pdf_bytes, approve=False)
    cid = _draft(client, source_document_id=doc_id).json()["id"]
    r = client.post(f"/api/v1/admin/checklists/{cid}/review", headers=REVIEWER, json={"decision": "approved"})
    assert r.status_code == 400 and "source document is approved" in r.json()["detail"]

    _approve_source(client, doc_id)
    client.post(f"/api/v1/admin/checklists/{cid}/review", headers=REVIEWER, json={"decision": "approved"})
    second = _draft(client, source_document_id=doc_id, items=DOCS[:2]).json()["id"]
    ctx = client.get(f"/api/v1/admin/checklists/{second}", headers=REVIEWER).json()
    assert ctx["current_approved"]["id"] == cid and ctx["cited_text"]
    client.post(f"/api/v1/admin/checklists/{second}/review", headers=REVIEWER, json={"decision": "approved"})
    statuses = {c["id"]: c["status"] for c in client.get("/api/v1/admin/checklists", headers=ADMIN).json()}
    assert statuses == {cid: "superseded", second: "approved"}
