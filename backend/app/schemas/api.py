from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

Language = Literal["en", "hi", "mr"]

# Facts the app accepts. Aadhaar numbers, bank details and passwords are never accepted.
FactValue = str | int | float | bool | None


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: Language = "en"
    jurisdiction: str | None = Field(default="Maharashtra", max_length=100)
    scheme_id: str | None = Field(default=None, max_length=64)
    facts: dict[str, FactValue] = Field(default_factory=dict, max_length=30)
    # The last few turns, kept only in the citizen's browser tab; the server doesn't store them.
    history: list[ChatTurn] = Field(default_factory=list, max_length=6)


class ChatResponse(BaseModel):
    answer: str
    intent: str
    generation_mode: str
    verification_status: str
    citations: list[dict[str, Any]]
    eligibility: dict[str, Any] | None = None
    missing_information: list[str]
    disclaimer: str


class EligibilityRequest(BaseModel):
    scheme_id: str = Field(max_length=64)
    facts: dict[str, FactValue] = Field(default_factory=dict, max_length=30)
    language: Language = "en"


class SchemeIn(BaseModel):
    id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,63}$")
    name: str = Field(min_length=2, max_length=300)
    department: str = ""
    jurisdiction: str
    category: str = ""
    official_url: str = ""


class SchemeSummaryOut(BaseModel):
    text: str
    language: Language
    source_id: str
    source_title: str
    pages: str
    url: str


class SchemeOut(SchemeIn):
    status: str
    summary: SchemeSummaryOut | None = None  # only approved, sourced summaries
    # When reviewed information for this scheme last changed (a source, summary, checklist or
    # rule was approved). The app compares it with when the person last looked; nothing is tracked.
    updated_at: str | None = None


class SummaryIn(BaseModel):
    language: Language
    text: str = Field(min_length=10, max_length=240)
    source_document_id: str
    source_pages: list[int] = Field(min_length=1)


class ReviewDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    notes: str = Field(default="", max_length=2000)


class RuleCondition(BaseModel):
    field: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    operator: Literal["eq", "ne", "lt", "lte", "gt", "gte", "between", "in", "not_in"]
    value: Any


class RuleIn(BaseModel):
    rule_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,63}$")
    scheme_id: str
    conditions: list[RuleCondition] = Field(min_length=1, max_length=30)
    source_document_id: str
    source_pages: list[int] = Field(min_length=1)
    effective_from: date | None = None
    effective_to: date | None = None


class FeedbackIn(BaseModel):
    rating: Literal["helpful", "not_helpful", "incorrect"]
    comment: str = Field(default="", max_length=2000)
    intent: str = Field(default="", max_length=50)
    citation_source_ids: list[str] = Field(default_factory=list, max_length=20)


class ChecklistItemIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    pages: list[int] = Field(min_length=1, max_length=20)


class ChecklistIn(BaseModel):
    kind: Literal["documents", "steps"]
    language: Language
    source_document_id: str
    items: list[ChecklistItemIn] = Field(min_length=1, max_length=30)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=120, pattern=r"^[A-Za-z0-9_-]+=*$")
    auth: str = Field(min_length=16, max_length=32, pattern=r"^[A-Za-z0-9_-]+=*$")


class AlertSubscriptionIn(BaseModel):
    """What PushSubscription.toJSON() gives, plus the schemes to follow. No personal details."""

    endpoint: str = Field(min_length=12, max_length=1000)
    keys: PushKeys
    scheme_ids: list[str] = Field(max_length=50)
    language: Language = "en"


class AlertUnsubscribeIn(BaseModel):
    endpoint: str = Field(min_length=12, max_length=1000)
