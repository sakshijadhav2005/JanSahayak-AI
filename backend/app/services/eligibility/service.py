"""DB-facing eligibility operations: create draft rules, review them, evaluate a scheme."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, DocumentChunk, EligibilityRule, RuleReview, Scheme, SourceDocument
from app.services.eligibility.engine import Outcome, Rule, RuleResult, evaluate_scheme, validate_conditions


class RuleError(ValueError):
    pass


def create_draft_rule(
    db: Session,
    *,
    rule_id: str,
    scheme_id: str,
    conditions: list[dict[str, Any]],
    source_document_id: str,
    source_pages: list[int],
    effective_from: date | None,
    effective_to: date | None,
    actor_id: str,
) -> EligibilityRule:
    validate_conditions(conditions)
    if db.get(Scheme, scheme_id) is None:
        raise RuleError("Unknown scheme.")
    source = db.get(SourceDocument, source_document_id)
    if source is None:
        raise RuleError("Unknown source document.")
    if not source_pages or any(p < 1 or p > source.page_count for p in source_pages):
        raise RuleError(f"source_pages must be real pages of the source (1-{source.page_count}).")
    latest = db.scalar(select(func.max(EligibilityRule.version)).where(EligibilityRule.rule_id == rule_id)) or 0
    row = EligibilityRule(
        rule_id=rule_id, version=latest + 1, scheme_id=scheme_id, conditions=conditions,
        source_document_id=source_document_id, source_pages=sorted(set(source_pages)),
        effective_from=effective_from, effective_to=effective_to, status="draft", created_by=actor_id,
    )
    db.add(row)
    db.flush()
    db.add(AuditEvent(actor_id=actor_id, action="rule.create_draft", entity_type="eligibility_rule",
                      entity_id=row.id, detail={"rule_id": rule_id, "version": row.version}))
    db.commit()
    return row


def review_rule(db: Session, row_id: str, decision: str, reviewer_id: str, notes: str = "") -> EligibilityRule:
    row = db.get(EligibilityRule, row_id)
    if row is None:
        raise RuleError("Rule not found.")
    if row.status != "draft":
        raise RuleError(f"Only draft rules can be reviewed (status is {row.status}).")
    if decision not in {"approved", "rejected"}:
        raise RuleError("decision must be 'approved' or 'rejected'.")
    if row.created_by is not None and reviewer_id == row.created_by:
        raise RuleError("Someone other than the author has to review this rule.")
    source = db.get(SourceDocument, row.source_document_id)
    if decision == "approved" and (source is None or source.review_status != "approved"):
        raise RuleError("A rule can only be approved when its source document is approved.")

    if decision == "approved":
        for old in db.scalars(
            select(EligibilityRule).where(EligibilityRule.rule_id == row.rule_id, EligibilityRule.status == "approved")
        ):
            old.status = "superseded"
    row.status = decision
    row.reviewed_by = reviewer_id
    row.reviewed_at = datetime.now(timezone.utc)
    db.add(RuleReview(rule_row_id=row.id, reviewer_id=reviewer_id, decision=decision, notes=notes))
    db.add(AuditEvent(actor_id=reviewer_id, action=f"rule.{decision}", entity_type="eligibility_rule",
                      entity_id=row.id, detail={"notes": notes}))
    db.commit()
    return row


def rule_context(db: Session, row_id: str) -> dict:
    """What a reviewer needs beside a draft rule: the cited page text, the version it replaces, past decisions."""
    row = db.get(EligibilityRule, row_id)
    if row is None:
        raise RuleError("Rule not found.")
    source = db.get(SourceDocument, row.source_document_id)
    scheme = db.get(Scheme, row.scheme_id)
    pages = set(row.source_pages or [])
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.source_document_id == row.source_document_id)
                        .order_by(DocumentChunk.ordinal)).all()
    current = db.scalar(select(EligibilityRule).where(
        EligibilityRule.rule_id == row.rule_id, EligibilityRule.status == "approved", EligibilityRule.id != row.id))
    others = db.scalars(select(EligibilityRule).where(
        EligibilityRule.scheme_id == row.scheme_id, EligibilityRule.status == "approved",
        EligibilityRule.rule_id != row.rule_id)).all()
    reviews = db.scalars(select(RuleReview).where(RuleReview.rule_row_id == row.id)
                         .order_by(RuleReview.reviewed_at.desc())).all()
    return {
        "scheme": {"id": scheme.id, "name": scheme.name} if scheme else None,
        "source": {"id": source.id, "source_id": source.source_id, "title": source.title, "url": source.source_url,
                   "version": source.version_label, "review_status": source.review_status,
                   "language": source.language} if source else None,
        "cited_text": [{"pages": [c.page_start, c.page_end], "section": c.section_heading, "text": c.text}
                       for c in chunks if any(c.page_start <= p <= c.page_end for p in pages)],
        "current_approved": {"id": current.id, "version": current.version, "conditions": current.conditions}
        if current else None,
        # Other approved rules on the same scheme: all of them must hold, so a reviewer should see them together.
        "other_rules": [{"rule_id": o.rule_id, "version": o.version, "conditions": o.conditions} for o in others],
        "review_notes": reviews[0].notes if reviews else "",
    }


def _to_rule(row: EligibilityRule) -> Rule:
    return Rule(
        rule_id=row.rule_id, version=row.version, scheme_id=row.scheme_id, status=row.status,
        conditions=row.conditions, source_document_id=row.source_document_id, source_pages=row.source_pages,
        effective_from=row.effective_from, effective_to=row.effective_to,
    )


def current_rules(db: Session, scheme_id: str) -> list[EligibilityRule]:
    """Latest version of each rule_id that is approved or still a draft; superseded/rejected are history."""
    rows = db.scalars(
        select(EligibilityRule)
        .where(EligibilityRule.scheme_id == scheme_id, EligibilityRule.status.in_(("approved", "draft")))
        .order_by(EligibilityRule.rule_id, EligibilityRule.version.desc())
    ).all()
    approved = {r.rule_id: r for r in rows if r.status == "approved"}
    drafts_only = {r.rule_id: r for r in rows if r.rule_id not in approved}
    return [*approved.values(), *drafts_only.values()]


def evaluate_for_scheme(
    db: Session, scheme_id: str, facts: dict[str, Any], today: date
) -> tuple[Outcome, list[RuleResult], list[dict]]:
    rows = current_rules(db, scheme_id)
    outcome, results = evaluate_scheme([_to_rule(r) for r in rows], facts, today)
    sources = []
    seen = set()
    for r in results:
        doc = db.get(SourceDocument, r.source_document_id)
        if doc and (doc.id, tuple(r.source_pages)) not in seen:
            seen.add((doc.id, tuple(r.source_pages)))
            sources.append({
                "source_id": doc.source_id, "title": doc.title, "publisher": doc.publisher, "url": doc.source_url,
                "pages": ", ".join(map(str, r.source_pages)), "version": doc.version_label,
                "effective_from": doc.effective_from.isoformat() if doc.effective_from else None,
                "review_status": doc.review_status,
            })
    return outcome, results, sources


def required_fields(db: Session, scheme_id: str) -> list[dict[str, Any]]:
    """Fields the eligibility wizard should ask for (from approved rules only)."""
    fields: dict[str, dict[str, Any]] = {}
    for row in current_rules(db, scheme_id):
        if row.status != "approved":
            continue
        for c in row.conditions:
            f = fields.setdefault(c["field"], {"field": c["field"], "type": "text", "options": None})
            if c["operator"] in {"lt", "lte", "gt", "gte", "between"}:
                f["type"] = "number"
            elif c["operator"] in {"in", "eq"} and f["type"] == "text":
                f["options"] = sorted(set((f["options"] or []) + (c["value"] if c["operator"] == "in" else [c["value"]])), key=str)
    return list(fields.values())
