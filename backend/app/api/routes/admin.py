"""Admin routes: register/review sources, rules and summaries. Every route requires a signed-in reviewer or admin (server-side)."""
import json
import logging

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Services, get_services
from app.core.config import Settings, get_settings
from app.core.security import require_admin_role, require_staff
from app.db.models import (
    AuditEvent, EligibilityRule, Feedback, Scheme, SchemeChecklist, SchemeSummary, SourceDocument, User, utcnow,
)
from app.db.session import get_db, session_factory
from app.schemas.api import ChecklistIn, ReviewDecision, RuleIn, SchemeIn, SummaryIn
from app.services.sources.checklists import (
    ChecklistError, checklist_context, create_draft_checklist, review_checklist,
)
from app.services.sources.summaries import SummaryError, create_draft_summary, review_context, review_summary
from app.services.eligibility.engine import RuleDefinitionError
from app.services.eligibility.service import RuleError, create_draft_rule, review_rule, rule_context
from app.services.auth.service import display_names
from app.services.sources.manifest import SourceManifest
from app.services.sources.registry import MAX_PDF_BYTES, SourceError, register_source, review_source

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/admin")


def push_http_factory():
    """How alert sends reach push services; tests replace it with a fake transport."""
    import httpx

    return lambda: httpx.Client(timeout=10.0, follow_redirects=False)


def _send_alerts(settings: Settings, scheme_id: str, make_http) -> None:
    from app.services.alerts.service import notify_scheme

    db = session_factory()()
    try:
        with make_http() as http:
            counts = notify_scheme(db, settings, scheme_id, http)
        if any(counts.values()):
            log.info("Alerts for %s: %s", scheme_id, counts)
    except Exception:  # noqa: BLE001 - alerts must never undo or fail an approval
        log.exception("Sending alerts for %s failed", scheme_id)
    finally:
        db.close()


def _alert_when_approved(tasks: BackgroundTasks, settings: Settings, make_http, status: str, scheme_id: str | None) -> None:
    """Citizens who follow the scheme hear about it once the response has gone back to the reviewer."""
    if status == "approved" and scheme_id and settings.alerts_enabled:
        tasks.add_task(_send_alerts, settings, scheme_id, make_http)


def _source_out(d: SourceDocument) -> dict:
    return {
        "id": d.id, "source_id": d.source_id, "scheme_id": d.scheme_id, "title": d.title,
        "language": d.language, "review_status": d.review_status,
        "page_count": d.page_count, "pages_needing_ocr": d.pages_needing_ocr, "pages_ocr": d.pages_ocr or [],
        "chunks": len(d.chunks),
        "sha256": d.sha256, "version_label": d.version_label,
    }


@router.post("/schemes", status_code=201)
def create_scheme(body: SchemeIn, actor: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    if db.get(Scheme, body.id):
        raise HTTPException(409, "Scheme already exists.")
    db.add(Scheme(**body.model_dump()))
    db.add(AuditEvent(actor_id=actor, action="scheme.create", entity_type="scheme", entity_id=body.id))
    db.commit()
    return {"id": body.id}


@router.post("/sources", status_code=201)
async def add_source(
    manifest: str = Form(..., description="Source manifest JSON (see data/source_manifest/README.md)"),
    file: UploadFile = File(...),
    actor: str = Depends(require_staff),
    db: Session = Depends(get_db),
    services: Services = Depends(get_services),
) -> dict:
    try:
        parsed = SourceManifest.model_validate(json.loads(manifest))
    except (json.JSONDecodeError, ValidationError) as e:
        raise HTTPException(422, f"Invalid manifest: {e}") from e
    data = await file.read(MAX_PDF_BYTES + 1)
    try:
        doc = register_source(db, parsed, data, actor, ocr=services.ocr)
    except SourceError as e:
        raise HTTPException(400, str(e)) from e
    except ValueError as e:  # PDF parser rejections (e.g. encrypted)
        raise HTTPException(400, str(e)) from e
    if services.vector_index is not None:
        services.vector_index.upsert({c.id: f"{c.section_heading}\n{c.text}" for c in doc.chunks})
    return _source_out(doc)


@router.get("/sources")
def list_sources(status: str | None = None, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(SourceDocument).order_by(SourceDocument.created_at.desc())
    if status:
        stmt = stmt.where(SourceDocument.review_status == status)
    return [_source_out(d) for d in db.scalars(stmt)]


@router.get("/sources/{document_id}/chunks")
def source_chunks(document_id: str, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> list[dict]:
    doc = db.get(SourceDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Not found.")
    return [
        {"ordinal": c.ordinal, "pages": [c.page_start, c.page_end], "section": c.section_heading, "text": c.text}
        for c in sorted(doc.chunks, key=lambda c: c.ordinal)
    ]


@router.post("/sources/{document_id}/review")
def review_source_route(
    document_id: str, body: ReviewDecision, tasks: BackgroundTasks, settings: Settings = Depends(get_settings), make_http=Depends(push_http_factory),
    actor: str = Depends(require_staff), db: Session = Depends(get_db),
) -> dict:
    try:
        doc = review_source(db, document_id, body.decision, actor, body.notes)
    except SourceError as e:
        raise HTTPException(400, str(e)) from e
    _alert_when_approved(tasks, settings, make_http, doc.review_status, doc.scheme_id)
    return _source_out(doc)


def _summary_out(s: SchemeSummary, names: dict[str, str] | None = None) -> dict:
    names = names or {}
    return {"id": s.id, "scheme_id": s.scheme_id, "language": s.language, "text": s.text, "status": s.status,
            "source_document_id": s.source_document_id, "source_pages": s.source_pages,
            "created_by": s.created_by, "created_at": s.created_at.isoformat(),
            "reviewed_by": s.reviewed_by, "reviewed_at": s.reviewed_at.isoformat() if s.reviewed_at else None,
            "review_notes": s.review_notes,
            "created_by_name": names.get(s.created_by, s.created_by),
            "reviewed_by_name": names.get(s.reviewed_by, s.reviewed_by) if s.reviewed_by else None}


def _names_for(db: Session, rows: list[SchemeSummary]) -> dict[str, str]:
    return display_names(db, {r.created_by for r in rows} | {r.reviewed_by for r in rows if r.reviewed_by})




@router.post("/schemes/{scheme_id}/summaries", status_code=201)
def add_summary(
    scheme_id: str, body: SummaryIn, actor: str = Depends(require_staff), db: Session = Depends(get_db)
) -> dict:
    try:
        row = create_draft_summary(
            db, scheme_id=scheme_id, language=body.language, text=body.text,
            source_document_id=body.source_document_id, source_pages=body.source_pages, actor_id=actor,
        )
        return _summary_out(row, _names_for(db, [row]))
    except SummaryError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/summaries")
def list_summaries(status: str | None = None, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(SchemeSummary).order_by(SchemeSummary.created_at.desc())
    if status:
        stmt = stmt.where(SchemeSummary.status == status)
    rows = list(db.scalars(stmt))
    names = _names_for(db, rows)
    return [_summary_out(s, names) for s in rows]


@router.get("/summaries/{summary_id}")
def get_summary(summary_id: str, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    row = db.get(SchemeSummary, summary_id)
    if row is None:
        raise HTTPException(404, "Summary not found.")
    ctx = review_context(db, summary_id)
    if ctx["current_approved"]:
        ctx["current_approved"]["reviewed_by_name"] = display_names(db, {ctx["current_approved"]["reviewed_by"]}).get(
            ctx["current_approved"]["reviewed_by"], ctx["current_approved"]["reviewed_by"])
    return {**_summary_out(row, _names_for(db, [row])), **ctx}


@router.post("/summaries/{summary_id}/review")
def review_summary_route(
    summary_id: str, body: ReviewDecision, tasks: BackgroundTasks, settings: Settings = Depends(get_settings), make_http=Depends(push_http_factory),
    actor: str = Depends(require_staff), db: Session = Depends(get_db),
) -> dict:
    try:
        row = review_summary(db, summary_id, body.decision, actor, body.notes)
    except SummaryError as e:
        raise HTTPException(400, str(e)) from e
    _alert_when_approved(tasks, settings, make_http, row.status, row.scheme_id)
    return _summary_out(row, _names_for(db, [row]))


def _rule_out(r: EligibilityRule, names: dict[str, str]) -> dict:
    return {
        "id": r.id, "rule_id": r.rule_id, "version": r.version, "scheme_id": r.scheme_id, "status": r.status,
        "conditions": r.conditions, "source_document_id": r.source_document_id, "source_pages": r.source_pages,
        "effective_from": r.effective_from.isoformat() if r.effective_from else None,
        "effective_to": r.effective_to.isoformat() if r.effective_to else None,
        "created_by": r.created_by, "created_by_name": names.get(r.created_by, r.created_by) if r.created_by else None,
        "created_at": r.created_at.isoformat(),
        "reviewed_by": r.reviewed_by, "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "reviewed_by_name": names.get(r.reviewed_by, r.reviewed_by) if r.reviewed_by else None,
    }


def _rule_names(db: Session, rows: list[EligibilityRule]) -> dict[str, str]:
    return display_names(db, {r.created_by for r in rows if r.created_by} | {r.reviewed_by for r in rows if r.reviewed_by})


@router.post("/rules", status_code=201)
def add_rule(body: RuleIn, actor: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    try:
        row = create_draft_rule(
            db, rule_id=body.rule_id, scheme_id=body.scheme_id,
            conditions=[c.model_dump() for c in body.conditions],
            source_document_id=body.source_document_id, source_pages=body.source_pages,
            effective_from=body.effective_from, effective_to=body.effective_to, actor_id=actor,
        )
    except (RuleError, RuleDefinitionError) as e:
        raise HTTPException(400, str(e)) from e
    return _rule_out(row, _rule_names(db, [row]))


@router.get("/rules")
def list_rules(status: str | None = None, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(EligibilityRule).order_by(EligibilityRule.rule_id, EligibilityRule.version)
    if status:
        stmt = stmt.where(EligibilityRule.status == status)
    rows = list(db.scalars(stmt))
    names = _rule_names(db, rows)
    return [_rule_out(r, names) for r in rows]


@router.get("/rules/{rule_row_id}")
def get_rule(rule_row_id: str, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    row = db.get(EligibilityRule, rule_row_id)
    if row is None:
        raise HTTPException(404, "Rule not found.")
    return {**_rule_out(row, _rule_names(db, [row])), **rule_context(db, rule_row_id)}


@router.post("/rules/{rule_row_id}/review")
def review_rule_route(
    rule_row_id: str, body: ReviewDecision, tasks: BackgroundTasks, settings: Settings = Depends(get_settings), make_http=Depends(push_http_factory),
    actor: str = Depends(require_staff), db: Session = Depends(get_db),
) -> dict:
    try:
        row = review_rule(db, rule_row_id, body.decision, actor, body.notes)
    except RuleError as e:
        raise HTTPException(400, str(e)) from e
    _alert_when_approved(tasks, settings, make_http, row.status, row.scheme_id)
    return _rule_out(row, _rule_names(db, [row]))


def _checklist_out(c: SchemeChecklist, names: dict[str, str]) -> dict:
    return {"id": c.id, "scheme_id": c.scheme_id, "kind": c.kind, "language": c.language, "items": c.items,
            "status": c.status, "source_document_id": c.source_document_id,
            "created_by": c.created_by, "created_at": c.created_at.isoformat(),
            "reviewed_by": c.reviewed_by, "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
            "review_notes": c.review_notes,
            "created_by_name": names.get(c.created_by, c.created_by),
            "reviewed_by_name": names.get(c.reviewed_by, c.reviewed_by) if c.reviewed_by else None}


@router.post("/schemes/{scheme_id}/checklists", status_code=201)
def add_checklist(scheme_id: str, body: ChecklistIn, actor: str = Depends(require_staff),
                  db: Session = Depends(get_db)) -> dict:
    try:
        row = create_draft_checklist(db, scheme_id=scheme_id, kind=body.kind, language=body.language,
                                     items=[i.model_dump() for i in body.items],
                                     source_document_id=body.source_document_id, actor_id=actor)
    except ChecklistError as e:
        raise HTTPException(400, str(e)) from e
    return _checklist_out(row, _names_for(db, [row]))


@router.get("/checklists")
def list_checklists(status: str | None = None, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(SchemeChecklist).order_by(SchemeChecklist.created_at.desc())
    if status:
        stmt = stmt.where(SchemeChecklist.status == status)
    rows = list(db.scalars(stmt))
    names = _names_for(db, rows)
    return [_checklist_out(c, names) for c in rows]


@router.get("/checklists/{checklist_id}")
def get_checklist(checklist_id: str, _: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    row = db.get(SchemeChecklist, checklist_id)
    if row is None:
        raise HTTPException(404, "Checklist not found.")
    return {**_checklist_out(row, _names_for(db, [row])), **checklist_context(db, checklist_id)}


@router.post("/checklists/{checklist_id}/review")
def review_checklist_route(checklist_id: str, body: ReviewDecision, tasks: BackgroundTasks, settings: Settings = Depends(get_settings), make_http=Depends(push_http_factory),
                           actor: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    try:
        row = review_checklist(db, checklist_id, body.decision, actor, body.notes)
    except ChecklistError as e:
        raise HTTPException(400, str(e)) from e
    _alert_when_approved(tasks, settings, make_http, row.status, row.scheme_id)
    return _checklist_out(row, _names_for(db, [row]))


# ---------- Dashboard and source change checks ----------

def _check_out(c) -> dict | None:
    if c is None:
        return None
    return {"status": c.status, "checked_at": c.checked_at.isoformat(), "http_status": c.http_status,
            "detail": c.detail, "saved_as": c.saved_as}


@router.get("/dashboard")
def dashboard(_: str = Depends(require_staff), db: Session = Depends(get_db)) -> dict:
    from sqlalchemy import func

    from app.services.sources.watch import latest_checks

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    since = utcnow() - timedelta(days=30)
    feedback = dict(db.execute(select(Feedback.rating, func.count()).where(Feedback.created_at >= since)
                               .group_by(Feedback.rating)).all())
    checks = latest_checks(db)
    sources = list(db.scalars(select(SourceDocument).where(SourceDocument.review_status.in_(("pending", "approved")))
                              .order_by(SourceDocument.review_status.desc(), SourceDocument.source_id)))
    return {
        "waiting": {
            "sources": count(SourceDocument, SourceDocument.review_status == "pending"),
            "summaries": count(SchemeSummary, SchemeSummary.status == "draft"),
            "checklists": count(SchemeChecklist, SchemeChecklist.status == "draft"),
            "rules": count(EligibilityRule, EligibilityRule.status == "draft"),
        },
        "published": {
            "schemes": count(Scheme),
            "sources": count(SourceDocument, SourceDocument.review_status == "approved"),
            "summaries": count(SchemeSummary, SchemeSummary.status == "approved"),
            "checklists": count(SchemeChecklist, SchemeChecklist.status == "approved"),
        },
        "feedback_30_days": {"helpful": feedback.get("helpful", 0), "not_helpful": feedback.get("not_helpful", 0),
                             "incorrect": feedback.get("incorrect", 0)},
        "sources": [{**_source_out(d), "last_check": _check_out(checks.get(d.id))} for d in sources],
        "last_checked_at": max((c.checked_at for c in checks.values()), default=None),
    }


def _run_source_checks(settings: Settings) -> None:
    """Runs after the response, with its own database session."""
    import httpx

    from app.services.email.sender import get_sender
    from app.services.notify import change_alerts, send_all
    from app.services.sources.watch import check_sources

    db = session_factory()()
    try:
        with httpx.Client(timeout=30.0, follow_redirects=False) as http:
            checks = check_sources(db, http, settings.source_watch_dir, MAX_PDF_BYTES)
        send_all(get_sender(settings), change_alerts(db, checks, settings))
    finally:
        db.close()


@router.post("/source-checks/run", status_code=202)
def run_source_checks(tasks: BackgroundTasks, admin: User = Depends(require_admin_role),
                      settings: Settings = Depends(get_settings)) -> dict:
    tasks.add_task(_run_source_checks, settings)
    return {"detail": "Checking every approved source against its official address. Reload in a minute to see results."}
