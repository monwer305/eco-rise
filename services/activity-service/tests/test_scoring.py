"""Scoring rules: safe formula evaluation, validation at save time, and point clamping."""

import pytest
from fastapi import HTTPException

from app.api.routes.submissions import _validate_metadata
from app.services.safe_expression import (
    ExpressionEvaluationError,
    UnsafeExpressionError,
    evaluate_expression,
)
from app.services.scoring import score_submission, validate_scoring_rule


@pytest.mark.parametrize(
    ("expression", "variables", "expected"),
    [
        ("trees * 20", {"trees": 3}, 60),
        ("min(distance * 5, 100)", {"distance": 30}, 100),
        ("round(km / 3)", {"km": 10}, 3),
        ("abs(-4) + 2 ** 3", {}, 12),
        ("50 if attendees >= 10 else 10", {"attendees": 12}, 50),
        ("50 if attendees >= 10 else 10", {"attendees": 2}, 10),
        ("10 if 1 < x <= 5 else 0", {"x": 3}, 10),
    ],
)
def test_allowed_expressions(expression, variables, expected):
    assert evaluate_expression(expression, variables) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "().__class__.__mro__[1].__subclasses__()",  # classic eval sandbox escape
        "__import__('os').system('id')",
        "open('/etc/passwd').read()",
        "(lambda: 1)()",
        "[x for x in range(10)]",
        "'a' * 10",
        "trees.real",
        "values[0]",
        "max(1, key=abs)",
        "_secret + 1",
        "x" * 600,
    ],
)
def test_unsafe_expressions_rejected(expression):
    with pytest.raises(UnsafeExpressionError):
        evaluate_expression(expression, {"trees": 1, "values": 1, "_secret": 1, "x": 1})


@pytest.mark.parametrize(
    ("expression", "variables"),
    [
        ("9 ** 9 ** 9", {}),  # would hang plain eval
        ("trees / 0", {"trees": 1}),
        ("missing * 2", {}),
        ("flag * 10", {"flag": True}),
        ("10 ** 10 * 10 ** 10", {}),
        ("x > 1", {"x": 3}),  # comparisons alone are not a score
    ],
)
def test_expression_evaluation_errors(expression, variables):
    with pytest.raises(ExpressionEvaluationError):
        evaluate_expression(expression, variables)


def test_unsafe_formula_rejected_when_activity_is_saved():
    with pytest.raises(HTTPException) as exc:
        validate_scoring_rule({"type": "formula", "expression": "__import__('os')"})
    assert exc.value.status_code == 422


def test_formula_score_and_error_mapping():
    rule = {"type": "formula", "expression": "trees * 20"}
    assert score_submission(default_points=5, scoring_rule=rule, metadata={"trees": 2}) == 40
    with pytest.raises(HTTPException) as exc:
        score_submission(default_points=5, scoring_rule=rule, metadata={})
    assert exc.value.status_code == 422


def test_points_never_negative():
    rule = {"type": "formula", "expression": "kg - 100"}
    assert score_submission(default_points=5, scoring_rule=rule, metadata={"kg": 1}) == 0
    rule = {"type": "linear", "field": "km", "multiplier": 2, "offset": -50}
    assert score_submission(default_points=5, scoring_rule=rule, metadata={"km": 1}) == 0


def test_bool_is_not_a_number_for_linear_rule():
    rule = {"type": "linear", "field": "km", "multiplier": 10}
    with pytest.raises(HTTPException):
        score_submission(default_points=5, scoring_rule=rule, metadata={"km": True})


@pytest.mark.parametrize("schema_type", ["integer", "number"])
def test_bool_rejected_for_numeric_metadata(schema_type):
    schema = {"type": "object", "properties": {"count": {"type": schema_type}}}
    with pytest.raises(HTTPException) as exc:
        _validate_metadata(schema, {"count": True})
    assert exc.value.status_code == 422
    assert _validate_metadata(schema, {"count": 3}) == {"count": 3}
