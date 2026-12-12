"""Source manifest validation (guide section 7.2)."""
from datetime import date
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

# Only documents hosted on official Indian government domains are accepted.
# Extend deliberately, with review, if an authorised source lives elsewhere.
OFFICIAL_DOMAIN_SUFFIXES = (".gov.in", ".nic.in")
OFFICIAL_EXACT_DOMAINS = {"gov.in", "nic.in"}

DocumentType = Literal["guideline", "gr", "notification", "faq", "procedure_manual", "scheme_page"]


def is_official_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host in OFFICIAL_EXACT_DOMAINS or any(host.endswith(s) for s in OFFICIAL_DOMAIN_SUFFIXES)
    )


class SourceManifest(BaseModel):
    source_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,63}$")
    scheme_id: str | None = None
    title: str = Field(min_length=3, max_length=500)
    publisher: str = Field(min_length=2, max_length=300)
    source_url: str
    document_type: DocumentType
    jurisdiction: str = Field(min_length=2, max_length=100)
    language: Literal["en", "hi", "mr"]
    published_date: date | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    retrieved_at: date
    version_label: str = ""

    @field_validator("source_url")
    @classmethod
    def _official(cls, v: str) -> str:
        if not is_official_url(v):
            raise ValueError("source_url must be an https URL on an official government domain (.gov.in / .nic.in)")
        return v

    @model_validator(mode="after")
    def _dates(self) -> "SourceManifest":
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        return self
