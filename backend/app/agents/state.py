from typing import Any, TypedDict


class JanSahayakState(TypedDict, total=False):
    # Inputs
    user_query: str
    language: str
    jurisdiction: str
    scheme_id: str | None
    user_facts: dict[str, Any]
    # Earlier turns, oldest first: [{"role": "user"|"assistant", "text": ...}]. Context only, never evidence.
    history: list[dict[str, str]]
    # Working state
    intent: str
    route: str
    retrieval_queries: list[str]  # other phrasings searched besides the question itself
    evidence: list[Any]  # list[Evidence]
    eligibility: dict[str, Any] | None
    missing_information: list[str]
    draft: str | None
    verification_status: str  # verified | failed | no_evidence | not_applicable
    generation_mode: str  # llm | extractive | deterministic | abstain
    # Outputs
    response: str
    citations: list[dict[str, Any]]
