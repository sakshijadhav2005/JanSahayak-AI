"""Change detection for official documents, staff notifications and the dashboard."""
import httpx

from app.db.models import SourceDocument
from app.db.session import session_factory
from app.services.notify import change_alerts, review_digests
from app.services.sources.watch import check_sources, latest_checks
from tests.conftest import ADMIN, REVIEWER, SYNTHETIC_GUIDELINE, make_pdf
from tests.test_api_flow import _approve_source, _setup_scheme, _upload

URL = "https://example.maharashtra.gov.in/synthetic.pdf"


def _mock(routes: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        r = routes.get(str(request.url))
        return r() if callable(r) else (r or httpx.Response(404))
    return httpx.Client(transport=httpx.MockTransport(handler))


def _approved(client, pdf_bytes):
    _setup_scheme(client)
    _approve_source(client, _upload(client, pdf_bytes).json()["id"])
    return session_factory()()


def test_unchanged_changed_and_unreachable(client, pdf_bytes, tmp_path):
    db = _approved(client, pdf_bytes)
    same = check_sources(db, _mock({URL: httpx.Response(200, content=pdf_bytes)}), tmp_path, 10_000_000)
    assert [c.status for c in same] == ["unchanged"]

    changed_pdf = make_pdf(SYNTHETIC_GUIDELINE[:2])
    changed = check_sources(db, _mock({URL: httpx.Response(200, content=changed_pdf)}), tmp_path, 10_000_000)
    assert changed[0].status == "changed" and (tmp_path / changed[0].saved_as.split("\\")[-1].split("/")[-1]).exists()
    assert db.query(SourceDocument).one().review_status == "approved"  # still cited until a new version is reviewed

    down = check_sources(db, _mock({URL: httpx.Response(503)}), tmp_path, 10_000_000)
    assert down[0].status == "unreachable" and down[0].detail == "HTTP 503"
    assert latest_checks(db)[down[0].source_document_id].status == "unreachable"


def test_refuses_non_pdf_oversized_and_off_domain_redirects(client, pdf_bytes, tmp_path):
    db = _approved(client, pdf_bytes)
    html = check_sources(db, _mock({URL: httpx.Response(200, content=b"<html>moved</html>")}), tmp_path, 10_000_000)
    assert html[0].status == "refused" and "PDF" in html[0].detail
    big = check_sources(db, _mock({URL: httpx.Response(200, content=pdf_bytes)}), tmp_path, 100)
    assert big[0].status == "refused"
    off = check_sources(db, _mock({URL: httpx.Response(302, headers={"location": "https://evil.example.com/x.pdf"})}),
                        tmp_path, 10_000_000)
    assert off[0].status == "refused" and "official domain" in off[0].detail
    hop = "https://cdn.maharashtra.gov.in/x.pdf"
    ok = check_sources(db, _mock({URL: httpx.Response(302, headers={"location": hop}),
                                  hop: httpx.Response(200, content=pdf_bytes)}), tmp_path, 10_000_000)
    assert ok[0].status == "unchanged"


def test_change_alert_goes_to_admins_and_digest_skips_own_drafts(client, pdf_bytes, tmp_path):
    from app.core.config import get_settings

    db = _approved(client, pdf_bytes)
    checks = check_sources(db, _mock({URL: httpx.Response(200, content=make_pdf(SYNTHETIC_GUIDELINE[:1]))}),
                           tmp_path, 10_000_000)
    alerts = change_alerts(db, checks, get_settings())
    assert [e.to for e in alerts] == ["admin@test.gov.in"] and URL in alerts[0].body

    doc_id = db.query(SourceDocument).one().id
    client.post("/api/v1/admin/schemes/TEST-SCHEME-1/summaries", headers=ADMIN, json={
        "language": "en", "text": "Helps students pay hostel fees.", "source_document_id": doc_id, "source_pages": [1]})
    digests = {e.to: e.body for e in review_digests(db, get_settings())}
    assert "1 summaries" in digests["reviewer@test.gov.in"]
    assert "admin@test.gov.in" not in digests  # the admin wrote it, so it isn't theirs to review


def test_dashboard_counts_and_check_status(client, pdf_bytes, tmp_path):
    db = _approved(client, pdf_bytes)
    check_sources(db, _mock({URL: httpx.Response(503)}), tmp_path, 10_000_000)
    d = client.get("/api/v1/admin/dashboard", headers=REVIEWER).json()
    assert d["published"]["sources"] == 1 and d["waiting"]["sources"] == 0
    assert d["sources"][0]["last_check"]["status"] == "unreachable"
    assert client.post("/api/v1/admin/source-checks/run", headers=REVIEWER).status_code == 403
