"""End-to-end vertical slice: register -> review -> ask -> cite -> evaluate (synthetic data)."""
import json

from app.api import deps
from tests.conftest import ADMIN, REVIEWER, SYNTHETIC_GUIDELINE, make_pdf, manifest


def _setup_scheme(client):
    r = client.post("/api/v1/admin/schemes", headers=ADMIN, json={
        "id": "TEST-SCHEME-1", "name": "Example Student Support Scheme (synthetic)",
        "jurisdiction": "Maharashtra", "official_url": "https://example.maharashtra.gov.in/",
    })
    assert r.status_code == 201, r.text


def _upload(client, pdf, **mf):
    return client.post("/api/v1/admin/sources", headers=ADMIN,
                       data={"manifest": json.dumps(manifest(**mf))},
                       files={"file": ("g.pdf", pdf, "application/pdf")})


def _approve_source(client, doc_id):
    r = client.post(f"/api/v1/admin/sources/{doc_id}/review", headers=ADMIN, json={"decision": "approved"})
    assert r.status_code == 200, r.text


def _chat(client, message, **kw):
    r = client.post("/api/v1/chat", json={"message": message, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_admin_routes_need_a_signed_in_staff_member(client):
    assert client.get("/api/v1/admin/sources").status_code == 401
    assert client.get("/api/v1/admin/sources", headers={"Cookie": "jansahayak_session=forged"}).status_code == 401
    assert client.get("/api/v1/admin/sources", headers=REVIEWER).status_code == 200


def test_pending_source_is_invisible_then_cited_after_approval(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    assert doc["review_status"] == "pending"

    before = _chat(client, "What documents are required for the hostel fee support?")
    assert before["generation_mode"] == "abstain" and before["citations"] == []

    _approve_source(client, doc["id"])
    after = _chat(client, "What documents are required for the hostel fee support?")
    assert after["intent"] == "documents"
    assert after["generation_mode"] == "extractive"
    cited = {(c["section"], c["pages"]) for c in after["citations"]}
    assert ("3. Required documents", "3") in cited
    assert all(c["url"].startswith("https://") for c in after["citations"])
    assert "final decision" in after["disclaimer"]


def test_unrelated_question_abstains(client, pdf_bytes):
    _setup_scheme(client)
    _approve_source(client, _upload(client, pdf_bytes).json()["id"])
    res = _chat(client, "Tell me about pension for widows", language="mr")
    assert res["generation_mode"] == "abstain"
    assert "सापडली नाही" in res["answer"]


def test_superseded_version_not_cited(client, pdf_bytes):
    _setup_scheme(client)
    v1 = _upload(client, pdf_bytes).json()
    _approve_source(client, v1["id"])
    new_pages = [p[:] for p in SYNTHETIC_GUIDELINE]
    new_pages[2] = [("h", "3. Required documents"), ("p", "Domicile certificate and bonafide certificate only.")]
    v2 = _upload(client, make_pdf(new_pages), version_label="v2").json()
    _approve_source(client, v2["id"])

    res = _chat(client, "Which documents are required?")
    assert {c["version"] for c in res["citations"]} == {"v2"}
    statuses = {s["id"]: s["review_status"] for s in client.get("/api/v1/admin/sources", headers=ADMIN).json()}
    assert statuses[v1["id"]] == "superseded"


def test_duplicate_and_non_pdf_rejected(client, pdf_bytes):
    _setup_scheme(client)
    assert _upload(client, pdf_bytes).status_code == 201
    assert _upload(client, pdf_bytes).status_code == 400
    assert _upload(client, b"not a pdf", source_id="TEST-SRC-0002").status_code == 400


def test_eligibility_flow_requires_reviewed_rules(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    rule = {
        "rule_id": "TEST-RULE-1", "scheme_id": "TEST-SCHEME-1", "source_document_id": doc["id"], "source_pages": [2],
        "conditions": [{"field": "residence_state", "operator": "eq", "value": "Maharashtra"},
                       {"field": "annual_income", "operator": "lte", "value": 250000}],
    }
    assert client.post("/api/v1/admin/rules", headers=ADMIN, json={**rule, "source_pages": [9]}).status_code == 400
    row = client.post("/api/v1/admin/rules", headers=ADMIN, json=rule).json()

    facts = {"residence_state": "Maharashtra", "annual_income": 100000}
    ev = client.post("/api/v1/eligibility/evaluate", json={"scheme_id": "TEST-SCHEME-1", "facts": facts}).json()
    assert ev["status"] == "RULE_NOT_REVIEWED"

    # Rule cannot be approved while its source is still pending.
    assert client.post(f"/api/v1/admin/rules/{row['id']}/review", headers=ADMIN, json={"decision": "approved"}).status_code == 400
    _approve_source(client, doc["id"])
    # The author can't approve their own rule; a second reviewer can.
    own = client.post(f"/api/v1/admin/rules/{row['id']}/review", headers=ADMIN, json={"decision": "approved"})
    assert own.status_code == 400 and "other than the author" in own.json()["detail"]
    assert client.post(f"/api/v1/admin/rules/{row['id']}/review", headers=REVIEWER, json={"decision": "approved"}).status_code == 200

    ev = client.post("/api/v1/eligibility/evaluate", json={"scheme_id": "TEST-SCHEME-1", "facts": facts}).json()
    assert ev["status"] == "POTENTIALLY_MATCHED"
    assert ev["sources"][0]["pages"] == "2"

    ev = client.post("/api/v1/eligibility/evaluate",
                     json={"scheme_id": "TEST-SCHEME-1", "facts": {"residence_state": "Maharashtra"}}).json()
    assert ev["status"] == "NEEDS_INFORMATION"

    fields = client.get("/api/v1/schemes/TEST-SCHEME-1/eligibility-fields").json()
    assert {f["field"]: f["type"] for f in fields} == {"residence_state": "text", "annual_income": "number"}

    chat = _chat(client, "Am I eligible?", scheme_id="TEST-SCHEME-1", facts={"residence_state": "Gujarat"})
    assert chat["generation_mode"] == "deterministic"
    assert chat["eligibility"]["status"] == "NOT_MATCHED"


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate(self, system, prompt):
        self.prompts.append(prompt)
        return self.reply


def test_llm_answer_used_only_when_verified(client, pdf_bytes):
    _setup_scheme(client)
    _approve_source(client, _upload(client, pdf_bytes).json()["id"])
    services = deps.get_services()

    services.llm = FakeLLM("Family income must be at most Rs 250000 [S1].")
    good = _chat(client, "What is the income limit for eligibility?")
    assert good["generation_mode"] == "llm" and good["citations"][0]["pages"] == "2"
    assert "untrusted" not in services.llm.prompts[0].lower()  # evidence sent as data blocks

    services.llm = FakeLLM("Family income must be at most Rs 800000 [S1].")  # invented number
    bad = _chat(client, "What is the income limit for eligibility?")
    assert bad["generation_mode"] == "extractive"
    assert "800000" not in bad["answer"]


def test_scheme_sections_quote_official_headings(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    url = "/api/v1/schemes/TEST-SCHEME-1/sections/documents"
    assert client.get(url).json() == []  # pending source is not shown
    _approve_source(client, doc["id"])
    [docs] = client.get(url).json()
    assert docs["section"] == "3. Required documents" and docs["pages"] == "3"
    assert [s["section"] for s in client.get("/api/v1/schemes/TEST-SCHEME-1/sections/application").json()] == ["4. How to apply"]
    assert client.get("/api/v1/schemes/TEST-SCHEME-1/sections/bogus").status_code == 422


def _summary(client, doc_id, **kw):
    body = {"language": "en", "text": "Helps college students pay hostel fees.", "source_document_id": doc_id,
            "source_pages": [1], **kw}
    return client.post("/api/v1/admin/schemes/TEST-SCHEME-1/summaries", headers=ADMIN, json=body)


def _card(client, language="en"):
    [scheme] = client.get(f"/api/v1/schemes?jurisdiction=Maharashtra&language={language}").json()
    return scheme["summary"]


def test_summary_needs_review_and_an_approved_source(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    draft = _summary(client, doc["id"])
    assert draft.status_code == 201 and draft.json()["status"] == "draft"
    assert _card(client) is None  # drafts are never shown

    review = f"/api/v1/admin/summaries/{draft.json()['id']}/review"
    assert client.post(review, headers=REVIEWER, json={"decision": "approved"}).status_code == 400  # source pending
    _approve_source(client, doc["id"])
    self_review = client.post(review, headers=ADMIN, json={"decision": "approved"})
    assert self_review.status_code == 400 and "other than the author" in self_review.json()["detail"]
    assert client.post(review, headers=REVIEWER, json={"decision": "approved"}).status_code == 200

    card = _card(client)
    assert card["text"] == "Helps college students pay hostel fees." and card["pages"] == "1"
    assert client.get("/api/v1/schemes/TEST-SCHEME-1?language=en").json()["summary"]["text"] == card["text"]
    assert _card(client, "mr")["language"] == "en"  # falls back to English when no Marathi summary exists


def test_summary_rejects_numbers_not_on_cited_pages(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    ok = _summary(client, doc["id"], text="For families earning up to Rs 2,50,000 a year.", source_pages=[2])
    assert ok.status_code == 201
    wrong_page = _summary(client, doc["id"], text="For families earning up to Rs 250000 a year.", source_pages=[1])
    assert wrong_page.status_code == 400 and "250000" in wrong_page.json()["detail"]
    invented = _summary(client, doc["id"], text="Gives Rs 50000 to every student.", source_pages=[2])
    assert invented.status_code == 400
    assert _summary(client, doc["id"], source_pages=[7]).status_code == 400


def test_new_summary_supersedes_and_superseded_source_hides_it(client, pdf_bytes):
    _setup_scheme(client)
    v1 = _upload(client, pdf_bytes).json()
    _approve_source(client, v1["id"])
    for text in ("Helps college students pay hostel fees.", "Support for hostel fees of college students."):
        sid = _summary(client, v1["id"], text=text).json()["id"]
        client.post(f"/api/v1/admin/summaries/{sid}/review", headers=REVIEWER, json={"decision": "approved"})
    assert _card(client)["text"] == "Support for hostel fees of college students."

    new_pages = [p[:] for p in SYNTHETIC_GUIDELINE]
    new_pages[0] = [("h", "1. Introduction"), ("p", "Revised synthetic introduction for version two of the test.")]
    _approve_source(client, _upload(client, make_pdf(new_pages), version_label="v2").json()["id"])
    assert _card(client) is None  # its source was superseded, so it needs re-review


def test_summary_review_context_shows_cited_text_and_current(client, pdf_bytes):
    _setup_scheme(client)
    doc = _upload(client, pdf_bytes).json()
    _approve_source(client, doc["id"])
    first = _summary(client, doc["id"]).json()
    client.post(f"/api/v1/admin/summaries/{first['id']}/review", headers=REVIEWER, json={"decision": "approved"})
    draft = _summary(client, doc["id"], text="For families earning up to Rs 2,50,000 a year.", source_pages=[2]).json()

    ctx = client.get(f"/api/v1/admin/summaries/{draft['id']}", headers=ADMIN).json()
    assert ctx["status"] == "draft" and ctx["created_by_name"] == "Asha Admin"
    assert ctx["scheme"]["name"].startswith("Example Student Support")
    assert ctx["source"]["review_status"] == "approved"
    assert [c["section"] for c in ctx["cited_text"]] == ["2. Eligibility"]
    assert ctx["current_approved"]["text"] == "Helps college students pay hostel fees."
    assert client.get(f"/api/v1/admin/summaries/{draft['id']}").status_code == 401


def test_feedback_and_health(client):
    assert client.post("/api/v1/feedback", json={"rating": "helpful"}).status_code == 201
    assert client.get("/api/v1/health").json() == {"status": "ok", "llm": False, "semantic_search": False}
