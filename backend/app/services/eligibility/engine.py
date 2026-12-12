"""Deterministic eligibility engine (guide section 10).

The LLM never decides eligibility. This module evaluates human-reviewed rule
conditions against facts the user supplied, and explains every condition.

Outcome order of precedence for one rule:
    RULE_NOT_REVIEWED  -> rule is not approved for automated evaluation
    RULE_NOT_IN_EFFECT -> approved, but outside its effective dates (extension of the guide's states)
    NOT_MATCHED        -> at least one condition definitely fails
    NEEDS_INFORMATION  -> nothing fails, but a fact is missing or unusable
    POTENTIALLY_MATCHED

Across a scheme, all approved in-effect rules must hold. If two of them put
different limits on the same field, the result is CONFLICTING_RULES and a
reviewer must resolve it (see evaluate_scheme for full precedence).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any


class Outcome(str, Enum):
    POTENTIALLY_MATCHED = "POTENTIALLY_MATCHED"
    NOT_MATCHED = "NOT_MATCHED"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    RULE_NOT_REVIEWED = "RULE_NOT_REVIEWED"
    RULE_NOT_IN_EFFECT = "RULE_NOT_IN_EFFECT"
    CONFLICTING_RULES = "CONFLICTING_RULES"
    NO_RULES = "NO_RULES"


class ConditionStatus(str, Enum):
    MET = "met"
    NOT_MET = "not_met"
    MISSING = "missing"  # fact not supplied
    INVALID = "invalid"  # fact supplied but wrong type for this operator


NUMERIC_OPS = {"lt", "lte", "gt", "gte", "between"}
SUPPORTED_OPS = NUMERIC_OPS | {"eq", "ne", "in", "not_in"}


class RuleDefinitionError(ValueError):
    pass


@dataclass
class Rule:
    rule_id: str
    version: int
    scheme_id: str
    status: str
    conditions: list[dict[str, Any]]
    source_document_id: str
    source_pages: list[int]
    effective_from: date | None = None
    effective_to: date | None = None


@dataclass
class ConditionResult:
    field: str
    operator: str
    expected: Any
    supplied: Any
    status: ConditionStatus


@dataclass
class RuleResult:
    rule_id: str
    version: int
    status: Outcome
    conditions: list[ConditionResult] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    source_document_id: str = ""
    source_pages: list[int] = field(default_factory=list)


def validate_conditions(conditions: list[dict[str, Any]]) -> None:
    """Reject malformed rules at authoring time, not at evaluation time."""
    if not conditions:
        raise RuleDefinitionError("A rule needs at least one condition.")
    for i, c in enumerate(conditions):
        if not isinstance(c, dict) or not {"field", "operator", "value"} <= c.keys():
            raise RuleDefinitionError(f"Condition {i} needs field, operator and value.")
        op, value = c["operator"], c["value"]
        if op not in SUPPORTED_OPS:
            raise RuleDefinitionError(f"Condition {i}: unsupported operator {op!r}.")
        if op == "between":
            if not (isinstance(value, list) and len(value) == 2 and all(_is_number(v) for v in value)):
                raise RuleDefinitionError(f"Condition {i}: 'between' needs [low, high] numbers.")
            if value[0] > value[1]:
                raise RuleDefinitionError(f"Condition {i}: 'between' low is greater than high.")
        elif op in NUMERIC_OPS and not _is_number(value):
            raise RuleDefinitionError(f"Condition {i}: {op!r} needs a numeric value.")
        elif op in {"in", "not_in"} and not (isinstance(value, list) and value):
            raise RuleDefinitionError(f"Condition {i}: {op!r} needs a non-empty list.")


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _norm(v: Any) -> Any:
    return v.strip().casefold() if isinstance(v, str) else v


def evaluate_condition(condition: dict[str, Any], facts: dict[str, Any]) -> ConditionResult:
    fld, op, expected = condition["field"], condition["operator"], condition["value"]
    supplied = facts.get(fld)

    def result(status: ConditionStatus) -> ConditionResult:
        return ConditionResult(fld, op, expected, supplied, status)

    if supplied is None or (isinstance(supplied, str) and not supplied.strip()):
        return result(ConditionStatus.MISSING)

    if op in NUMERIC_OPS:
        if not _is_number(supplied):
            return result(ConditionStatus.INVALID)
        ok = {
            "lt": lambda: supplied < expected,
            "lte": lambda: supplied <= expected,
            "gt": lambda: supplied > expected,
            "gte": lambda: supplied >= expected,
            "between": lambda: expected[0] <= supplied <= expected[1],
        }[op]()
    elif op == "eq":
        ok = _norm(supplied) == _norm(expected)
    elif op == "ne":
        ok = _norm(supplied) != _norm(expected)
    elif op == "in":
        ok = _norm(supplied) in {_norm(v) for v in expected}
    elif op == "not_in":
        ok = _norm(supplied) not in {_norm(v) for v in expected}
    else:  # validated at authoring time; defensive
        return result(ConditionStatus.INVALID)

    return result(ConditionStatus.MET if ok else ConditionStatus.NOT_MET)


def evaluate_rule(rule: Rule, facts: dict[str, Any], today: date) -> RuleResult:
    base = dict(
        rule_id=rule.rule_id,
        version=rule.version,
        source_document_id=rule.source_document_id,
        source_pages=list(rule.source_pages),
    )
    if rule.status != "approved":
        return RuleResult(status=Outcome.RULE_NOT_REVIEWED, **base)
    if (rule.effective_from and today < rule.effective_from) or (rule.effective_to and today > rule.effective_to):
        return RuleResult(status=Outcome.RULE_NOT_IN_EFFECT, **base)

    results = [evaluate_condition(c, facts) for c in rule.conditions]
    missing = [r.field for r in results if r.status in (ConditionStatus.MISSING, ConditionStatus.INVALID)]

    if any(r.status == ConditionStatus.NOT_MET for r in results):
        status = Outcome.NOT_MATCHED
    elif missing:
        status = Outcome.NEEDS_INFORMATION
    else:
        status = Outcome.POTENTIALLY_MATCHED
    return RuleResult(status=status, conditions=results, missing_fields=missing, **base)


def find_conflicts(rules: list[Rule]) -> list[tuple[str, str]]:
    """Two in-effect rules that constrain the same field with the same operator but
    different values (e.g. income <= 2.5L in one, <= 3L in another) need a human."""
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    conflicts = []
    for r in rules:
        for c in r.conditions:
            key = (c["field"], c["operator"])
            val = repr(c["value"])
            if key in seen and seen[key][0] != r.rule_id and seen[key][1] != val:
                conflicts.append(key)
            seen.setdefault(key, (r.rule_id, val))
    return conflicts


def evaluate_scheme(rules: list[Rule], facts: dict[str, Any], today: date) -> tuple[Outcome, list[RuleResult]]:
    """Evaluate the current rules of one scheme. All in-effect approved rules must hold (AND).

    `rules` should hold the latest version per rule_id (approved, or draft if none approved).
    Precedence: CONFLICTING_RULES > NOT_MATCHED > RULE_NOT_REVIEWED > NEEDS_INFORMATION
    > POTENTIALLY_MATCHED. An unreviewed rule can never lead to POTENTIALLY_MATCHED.
    """
    if not rules:
        return Outcome.NO_RULES, []

    results = [evaluate_rule(r, facts, today) for r in rules]
    in_effect = [r for r, res in zip(rules, results) if res.status not in (Outcome.RULE_NOT_REVIEWED, Outcome.RULE_NOT_IN_EFFECT)]
    statuses = {res.status for res in results}

    if find_conflicts(in_effect):
        return Outcome.CONFLICTING_RULES, results
    if not in_effect:
        any_approved = any(r.status == "approved" for r in rules)
        return (Outcome.RULE_NOT_IN_EFFECT if any_approved else Outcome.RULE_NOT_REVIEWED), results
    if Outcome.NOT_MATCHED in statuses:
        return Outcome.NOT_MATCHED, results
    if Outcome.RULE_NOT_REVIEWED in statuses:
        return Outcome.RULE_NOT_REVIEWED, results
    if Outcome.NEEDS_INFORMATION in statuses:
        return Outcome.NEEDS_INFORMATION, results
    return Outcome.POTENTIALLY_MATCHED, results
