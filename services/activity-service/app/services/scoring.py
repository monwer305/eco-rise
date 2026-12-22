from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from jsonata import JsonataException, transform

from app.services.safe_expression import (
    ExpressionEvaluationError,
    UnsafeExpressionError,
    evaluate_expression,
    parse_expression,
)


def _is_number(value: Any) -> bool:
    # bool is a subclass of int; True must not count as 1 point-unit.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_scoring_rule(rule: dict[str, Any] | None) -> None:
    if not rule:
        return
    rule_type = rule.get("type", "fixed").lower()
    if rule_type == "fixed":
        points = rule.get("points")
        if not _is_number(points):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Fixed scoring rule requires numeric 'points'",
            )
    elif rule_type in {"linear", "per_item"}:
        field = rule.get("field")
        multiplier = rule.get("multiplier") or rule.get("points_per_unit")
        if not isinstance(field, str) or not field:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Linear scoring rule requires a 'field' name",
            )
        if not _is_number(multiplier):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Linear scoring rule requires numeric 'multiplier' or 'points_per_unit'",
            )
    elif rule_type == "formula":
        expression = rule.get("expression")
        if not isinstance(expression, str) or not expression.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Formula scoring rule requires an 'expression'",
            )
        try:
            parse_expression(expression)
        except UnsafeExpressionError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid scoring formula: {exc}",
            ) from exc
    elif rule_type == "jsonata":
        expression = rule.get("expression")
        if not isinstance(expression, str) or not expression.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="JSONata scoring rule requires an 'expression'",
            )
        fallback = rule.get("default")
        if fallback is not None and not _is_number(fallback):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="JSONata scoring rule 'default' must be numeric when provided",
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported scoring rule type '{rule_type}'",
        )


def score_submission(
    *,
    default_points: int,
    scoring_rule: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
) -> int:
    """Points for a submission. Never negative: the leaderboard only accepts awards > 0."""

    return max(
        0,
        _compute_points(
            default_points=default_points, scoring_rule=scoring_rule, metadata=metadata
        ),
    )


def _compute_points(
    *,
    default_points: int,
    scoring_rule: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
) -> int:
    if not scoring_rule:
        return default_points

    metadata = metadata or {}
    rule_type = scoring_rule.get("type", "fixed").lower()

    if rule_type == "fixed":
        return int(round(float(scoring_rule["points"])))

    if rule_type in {"linear", "per_item"}:
        field = scoring_rule.get("field")
        multiplier = scoring_rule.get("multiplier") or scoring_rule.get("points_per_unit")
        offset = scoring_rule.get("offset", 0)
        value = metadata.get(field)
        if not _is_number(value):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Submission metadata must include numeric field '{field}' for scoring",
            )
        result = float(value) * float(multiplier) + float(offset)
        min_points = scoring_rule.get("min_points")
        max_points = scoring_rule.get("max_points")
        if min_points is not None:
            result = max(result, float(min_points))
        if max_points is not None:
            result = min(result, float(max_points))
        return int(round(result))

    if rule_type == "formula":
        try:
            result = evaluate_expression(scoring_rule["expression"], metadata)
        except (UnsafeExpressionError, ExpressionEvaluationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Failed to evaluate scoring formula: {exc}",
            ) from exc
        return int(round(float(result)))

    if rule_type == "jsonata":
        expression = scoring_rule["expression"]
        context: dict[str, Any] = {
            "metadata": metadata,
            "default_points": default_points,
        }
        if isinstance(metadata, dict):
            # Allow referencing metadata fields directly without the metadata. prefix.
            context.update(metadata)
        fallback = scoring_rule.get("default", default_points)
        try:
            result = transform(expression, context)
        except (JsonataException, KeyError, ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Failed to evaluate JSONata scoring expression: {exc}",
            ) from exc
        if result is None:
            result = fallback
        if not _is_number(result):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="JSONata scoring expression must resolve to a numeric value",
            )
        return int(round(float(result)))

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"Unsupported scoring rule type '{rule_type}'",
    )
