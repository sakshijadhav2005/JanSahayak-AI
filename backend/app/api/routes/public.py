"""Citizen-facing routes. No account is needed for public information (guide 15.2)."""
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.graph import Deps, run
from app.api.deps import Services, get_services
from app.core.config import Settings, get_settings
from app.core.messages import msg
from app.db.models import EligibilityRule, Feedback, Scheme, SchemeChecklist, SchemeSummary, SourceDocument
from app.db.session import get_db
from app.schemas.api import (
    AlertSubscriptionIn, AlertUnsubscribeIn, ChatRequest, ChatResponse, EligibilityRequest, FeedbackIn, Language, SchemeOut,
)
from app.services.sources.summaries import published_summaries
from app.services.eligibility.service import evaluate_for_scheme, required_fields
from app.services.sources.checklists import published_checklist
from app.services.sources.sections import SectionKind, scheme_section

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health(services: Services = Depends(get_services)) -> dict:
    return {
        "status": "ok",
        "llm": services.llm is not None,
        "semantic_search": services.vector_index is not None,
    }


@router.post("/chat", response_model=ChatResponse)
def chat(
    req: ChatRequest,
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    if req.scheme_id and db.get(Scheme, req.scheme_id) is None:
        raise HTTPException(404, "Unknown scheme.")
    deps = Deps(db=db, retriever=services.retriever, llm=services.llm, today=services.today(),
                top_k=settings.retrieval_top_k)
    state = run(
        {
            "user_query": req.message,
            "language": req.language,
            "jurisdiction": req.jurisdiction,
            "scheme_id": req.scheme_id,
            "user_facts": req.facts,
            "history": [t.model_dump() for t in req.history],
        },
        deps,
    )
    return ChatResponse(
        answer=state["response"],
        intent=state.get("intent", "general"),
        generation_mode=state.get("generation_mode", ""),
        verification_status=state.get("verification_status", ""),
        citations=state.get("citations", []),
        eligibility=state.get("eligibility"),
        missing_information=state.get("missing_information", []),
        disclaimer=msg("disclaimer", req.language),
    )


def updated_at(db: Session, scheme_ids: list[str]) -> dict[str, str]:
    """Latest approval time of anything citizens see for each scheme (status 'approved' only)."""
    latest: dict[str, object] = {}
    for model, status_col in ((SourceDocument, SourceDocument.review_status), (SchemeSummary, SchemeSummary.status),
                              (SchemeChecklist, SchemeChecklist.status), (EligibilityRule, EligibilityRule.status)):
        rows = db.execute(select(model.scheme_id, func.max(model.reviewed_at))
                          .where(model.scheme_id.in_(scheme_ids), status_col == "approved")
                          .group_by(model.scheme_id)).all()
        for sid, at in rows:
            if at is not None and (sid not in latest or at > latest[sid]):
                latest[sid] = at
    return {sid: at.isoformat() for sid, at in latest.items()}


def _with_summaries(db: Session, schemes: list[Scheme], language: str) -> list[SchemeOut]:
    ids = [s.id for s in schemes]
    summaries = published_summaries(db, ids, language)
    updated = updated_at(db, ids) if ids else {}
    return [
        SchemeOut(
            id=s.id, name=s.name, department=s.department, jurisdiction=s.jurisdiction, category=s.category,
            official_url=s.official_url, status=s.status, summary=summaries.get(s.id), updated_at=updated.get(s.id),
        )
        for s in schemes
    ]


@router.get("/compare")
def compare(ids: str = Query(max_length=300, description="2-3 scheme ids, comma-separated"),
            language: Language = "en", db: Session = Depends(get_db),
            services: Services = Depends(get_services)) -> list[dict]:
    """Side-by-side facts from reviewed data only: summary, reviewed eligibility conditions,
    reviewed checklists. Anything not reviewed is left empty rather than guessed."""
    from app.services.eligibility.service import current_rules

    wanted = list(dict.fromkeys(i.strip() for i in ids.split(",") if i.strip()))
    if not 2 <= len(wanted) <= 3:
        raise HTTPException(400, "Compare two or three schemes.")
    schemes = [db.get(Scheme, i) for i in wanted]
    if any(s is None for s in schemes):
        raise HTTPException(404, "Unknown scheme.")
    cards = {c.id: c for c in _with_summaries(db, schemes, language)}
    today = services.today()
    out = []
    for s in schemes:
        rules = [r for r in current_rules(db, s.id) if r.status == "approved"
                 and (r.effective_from is None or r.effective_from <= today)
                 and (r.effective_to is None or r.effective_to >= today)]
        out.append({
            **cards[s.id].model_dump(),
            "conditions": [{**c, "source_pages": r.source_pages} for r in rules for c in r.conditions],
            "documents": published_checklist(db, s.id, "documents", language),
            "steps": published_checklist(db, s.id, "steps", language),
        })
    return out


@router.get("/schemes", response_model=list[SchemeOut])
def list_schemes(
    jurisdiction: str | None = Query(default=None, max_length=100),
    q: str | None = Query(default=None, max_length=200),
    language: Language = "en",
    db: Session = Depends(get_db),
) -> list[SchemeOut]:
    stmt = select(Scheme).where(Scheme.status == "active")
    if jurisdiction:
        stmt = stmt.where(Scheme.jurisdiction.in_((jurisdiction, "India", "Central")))
    if q:
        stmt = stmt.where(Scheme.name.ilike(f"%{q}%"))
    return _with_summaries(db, list(db.scalars(stmt.order_by(Scheme.name))), language)


@router.get("/schemes/{scheme_id}", response_model=SchemeOut)
def get_scheme(scheme_id: str, language: Language = "en", db: Session = Depends(get_db)) -> SchemeOut:
    scheme = db.get(Scheme, scheme_id)
    if scheme is None:
        raise HTTPException(404, "Unknown scheme.")
    return _with_summaries(db, [scheme], language)[0]


@router.get("/schemes/{scheme_id}/eligibility-fields")
def eligibility_fields(scheme_id: str, db: Session = Depends(get_db)) -> list[dict]:
    if db.get(Scheme, scheme_id) is None:
        raise HTTPException(404, "Unknown scheme.")
    return required_fields(db, scheme_id)


@router.get("/schemes/{scheme_id}/sections/{kind}")
def section(
    scheme_id: str, kind: SectionKind, db: Session = Depends(get_db), services: Services = Depends(get_services)
) -> list[dict]:
    if db.get(Scheme, scheme_id) is None:
        raise HTTPException(404, "Unknown scheme.")
    return scheme_section(db, scheme_id, kind, services.today())


@router.post("/eligibility/evaluate")
def evaluate(req: EligibilityRequest, db: Session = Depends(get_db), services: Services = Depends(get_services)) -> dict:
    if db.get(Scheme, req.scheme_id) is None:
        raise HTTPException(404, "Unknown scheme.")
    outcome, results, sources = evaluate_for_scheme(db, req.scheme_id, req.facts, services.today())
    return {
        "status": outcome.value,
        "summary": msg(f"elig_{outcome.value}", req.language),
        "rules": [asdict(r) for r in results],
        "sources": sources,
        "disclaimer": msg("disclaimer", req.language),
    }


@router.post("/feedback", status_code=201)
def feedback(body: FeedbackIn, db: Session = Depends(get_db)) -> dict:
    row = Feedback(**body.model_dump())
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/schemes/{scheme_id}/checklist/{kind}")
def scheme_checklist(scheme_id: str, kind: Literal["documents", "steps"], language: Language = "en",
                     db: Session = Depends(get_db)) -> dict | None:
    """The reviewed checklist (documents to bring, or steps to apply), or null if none is published."""
    if db.get(Scheme, scheme_id) is None:
        raise HTTPException(404, "Unknown scheme.")
    return published_checklist(db, scheme_id, kind, language)


@router.get("/alerts/options")
def alert_options(settings: Settings = Depends(get_settings)) -> dict:
    """Whether the server can send alerts, and the key browsers subscribe with."""
    if not settings.alerts_enabled:
        return {"enabled": False, "public_key": None}
    from app.services.alerts.webpush import Vapid

    return {"enabled": True, "public_key": Vapid(settings.vapid_private_key, settings.vapid_subject).public_key}


@router.put("/alerts/subscription")
def save_alert_subscription(body: AlertSubscriptionIn, db: Session = Depends(get_db),
                            settings: Settings = Depends(get_settings)) -> dict:
    from app.services.alerts.service import AlertError, subscribe

    if not settings.alerts_enabled:
        raise HTTPException(404, "Alerts are not available.")
    try:
        row = subscribe(db, settings, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth,
                        scheme_ids=body.scheme_ids, language=body.language)
    except AlertError as e:
        raise HTTPException(400, str(e)) from e
    return {"scheme_ids": row.scheme_ids if row else []}


@router.post("/alerts/unsubscribe")
def remove_alert_subscription(body: AlertUnsubscribeIn, db: Session = Depends(get_db)) -> dict:
    from app.services.alerts.service import unsubscribe

    unsubscribe(db, body.endpoint)
    return {"scheme_ids": []}  # same answer either way: the endpoint is the only thing that names a subscription
