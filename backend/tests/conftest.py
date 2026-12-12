"""Test fixtures. All documents and rules here are SYNTHETIC and are not real scheme policy."""
import os
from datetime import date

import fitz
import pytest

os.environ["VECTOR_BACKEND"] = "none"
os.environ["MFA_ENCRYPTION_KEY"] = "dGVzdC1vbmx5LWtleS1kby1ub3QtdXNlLTAxMjM0NTY="  # 32 bytes, tests only
os.environ["LLM_API_KEY"] = ""
os.environ["RATE_LIMIT_ENABLED"] = "false"  # tests sign in many times; test_limits.py turns it on
os.environ["EMAIL_BACKEND"] = "console"
os.environ["PUBLIC_BASE_URL"] = "http://localhost:5173"

TODAY = date(2026, 6, 1)
# Shared sign-in state lives in its own module: pytest imports this conftest twice
# (as `conftest` and as `tests.conftest`), which would otherwise give two copies.
from tests.auth_state import ADMIN, PASSWORDS, RECOVERY_CODES, REVIEWER, TOTP_SECRETS, login_headers  # noqa: E402,F401


def make_pdf(pages: list[list[tuple[str, str]]]) -> bytes:
    """pages: list of [(kind, text)] where kind is 'h' (heading) or 'p' (paragraph)."""
    doc = fitz.open()
    for items in pages:
        page = doc.new_page()
        y = 72
        for kind, text in items:
            if kind == "h":
                page.insert_text((72, y), text, fontsize=16, fontname="hebo")
                y += 28
            else:
                page.insert_text((72, y), text, fontsize=10, fontname="helv")
                y += 16
    data = doc.tobytes()
    doc.close()
    return data


SYNTHETIC_GUIDELINE = [
    [
        ("h", "1. Introduction"),
        ("p", "SYNTHETIC TEST DOCUMENT. The Example Student Support Scheme helps students pay hostel fees."),
        ("p", "It is administered by the Example Department for testing purposes only."),
    ],
    [
        ("h", "2. Eligibility"),
        ("p", "The applicant must be a resident of Maharashtra."),
        ("p", "Annual family income must not exceed Rs 250000 for this synthetic example."),
    ],
    [
        ("h", "3. Required documents"),
        ("p", "Domicile certificate, income certificate and college admission receipt."),
        ("h", "4. How to apply"),
        ("p", "Apply online through the official portal and upload the documents listed above."),
    ],
]


@pytest.fixture
def pdf_bytes() -> bytes:
    return make_pdf(SYNTHETIC_GUIDELINE)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    from app.core.config import get_settings

    get_settings.cache_clear()
    from fastapi.testclient import TestClient

    from app.api import deps
    from app.main import create_app

    from app.db.session import session_factory
    from app.services.auth.service import create_user

    with TestClient(create_app()) as c:
        deps.get_services().today = lambda: TODAY
        db = session_factory()()
        create_user(db, email="admin@test.gov.in", display_name="Asha Admin", role="admin",
                    password=PASSWORDS["admin@test.gov.in"], actor_id="test", must_change_password=False)
        create_user(db, email="reviewer@test.gov.in", display_name="Ravi Reviewer", role="reviewer",
                    password=PASSWORDS["reviewer@test.gov.in"], actor_id="test", must_change_password=False)
        db.close()
        TOTP_SECRETS.clear()
        RECOVERY_CODES.clear()
        ADMIN.clear()
        ADMIN.update(login_headers(c, "admin@test.gov.in"))
        REVIEWER.clear()
        REVIEWER.update(login_headers(c, "reviewer@test.gov.in"))
        yield c
    get_settings.cache_clear()


def manifest(**overrides) -> dict:
    m = {
        "source_id": "TEST-SRC-0001",
        "scheme_id": "TEST-SCHEME-1",
        "title": "Synthetic Student Support Guideline",
        "publisher": "Example Department (synthetic)",
        "source_url": "https://example.maharashtra.gov.in/synthetic.pdf",
        "document_type": "guideline",
        "jurisdiction": "Maharashtra",
        "language": "en",
        "effective_from": "2026-01-01",
        "retrieved_at": "2026-05-01",
        "version_label": "v1",
    }
    m.update(overrides)
    return m
