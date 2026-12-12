from datetime import date

import pytest

from app.services.eligibility.engine import (
    ConditionStatus, Outcome, Rule, RuleDefinitionError, evaluate_rule, evaluate_scheme, validate_conditions,
)

TODAY = date(2026, 6, 1)
# Illustrative values only; not real scheme criteria.
CONDS = [
    {"field": "residence_state", "operator": "eq", "value": "Maharashtra"},
    {"field": "annual_income", "operator": "lte", "value": 250000},
]


def rule(conditions=CONDS, status="approved", rule_id="R-1", **kw) -> Rule:
    return Rule(rule_id=rule_id, version=1, scheme_id="S", status=status, conditions=conditions,
                source_document_id="doc", source_pages=[2], **kw)


def test_all_conditions_met():
    r = evaluate_rule(rule(), {"residence_state": "maharashtra ", "annual_income": 250000}, TODAY)
    assert r.status == Outcome.POTENTIALLY_MATCHED


def test_boundary_just_over_fails():
    r = evaluate_rule(rule(), {"residence_state": "Maharashtra", "annual_income": 250001}, TODAY)
    assert r.status == Outcome.NOT_MATCHED


def test_missing_fact_needs_information():
    r = evaluate_rule(rule(), {"residence_state": "Maharashtra"}, TODAY)
    assert r.status == Outcome.NEEDS_INFORMATION
    assert r.missing_fields == ["annual_income"]


def test_failure_takes_precedence_over_missing():
    r = evaluate_rule(rule(), {"residence_state": "Gujarat"}, TODAY)
    assert r.status == Outcome.NOT_MATCHED


def test_wrong_type_is_not_guessed():
    r = evaluate_rule(rule(), {"residence_state": "Maharashtra", "annual_income": "about 2 lakh"}, TODAY)
    assert r.status == Outcome.NEEDS_INFORMATION
    assert r.conditions[1].status == ConditionStatus.INVALID


def test_bool_is_not_a_number():
    r = evaluate_rule(rule(), {"residence_state": "Maharashtra", "annual_income": True}, TODAY)
    assert r.status == Outcome.NEEDS_INFORMATION


def test_unreviewed_rule_never_matches():
    r = evaluate_rule(rule(status="draft"), {"residence_state": "Maharashtra", "annual_income": 1}, TODAY)
    assert r.status == Outcome.RULE_NOT_REVIEWED


def test_expired_rule_not_in_effect():
    r = evaluate_rule(rule(effective_to=date(2025, 12, 31)), {"residence_state": "Maharashtra", "annual_income": 1}, TODAY)
    assert r.status == Outcome.RULE_NOT_IN_EFFECT


def test_scheme_rules_are_combined_with_and():
    rules = [rule(CONDS[:1], rule_id="R-1"), rule(CONDS[1:], rule_id="R-2")]
    assert evaluate_scheme(rules, {"residence_state": "Maharashtra", "annual_income": 100}, TODAY)[0] == Outcome.POTENTIALLY_MATCHED
    assert evaluate_scheme(rules, {"residence_state": "Maharashtra", "annual_income": 10**7}, TODAY)[0] == Outcome.NOT_MATCHED


def test_draft_rule_blocks_potential_match():
    rules = [rule(CONDS[:1], rule_id="R-1"), rule(CONDS[1:], rule_id="R-2", status="draft")]
    outcome, _ = evaluate_scheme(rules, {"residence_state": "Maharashtra", "annual_income": 100}, TODAY)
    assert outcome == Outcome.RULE_NOT_REVIEWED


def test_conflicting_limits_need_review():
    other = [{"field": "annual_income", "operator": "lte", "value": 300000}]
    outcome, _ = evaluate_scheme([rule(), rule(other, rule_id="R-2")], {}, TODAY)
    assert outcome == Outcome.CONFLICTING_RULES


def test_no_rules():
    assert evaluate_scheme([], {}, TODAY)[0] == Outcome.NO_RULES


@pytest.mark.parametrize("bad", [
    [],
    [{"field": "x", "operator": "lte", "value": "high"}],
    [{"field": "x", "operator": "between", "value": [5, 1]}],
    [{"field": "x", "operator": "in", "value": []}],
    [{"field": "x", "operator": "regex", "value": ".*"}],
])
def test_malformed_rules_rejected(bad):
    with pytest.raises(RuleDefinitionError):
        validate_conditions(bad)


def test_between_and_in():
    conds = [{"field": "age", "operator": "between", "value": [18, 35]},
             {"field": "category", "operator": "in", "value": ["SC", "ST"]}]
    validate_conditions(conds)
    assert evaluate_rule(rule(conds), {"age": 18, "category": "sc"}, TODAY).status == Outcome.POTENTIALLY_MATCHED
    assert evaluate_rule(rule(conds), {"age": 36, "category": "SC"}, TODAY).status == Outcome.NOT_MATCHED
