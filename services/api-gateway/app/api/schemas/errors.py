"""The one error body every EcoRise API returns (``eco_common.errors``)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FieldError(BaseModel):
    """What was wrong with one part of the request."""

    field: str = Field(description="Where, e.g. `body.email` or `query.limit`")
    message: str


class ErrorDetail(BaseModel):
    """`code` is stable, for programs (switch on it); `message` is for people and may change."""

    code: str = Field(description="e.g. `not_found`, `validation_error`, `daily_limit_reached`")
    message: str = Field(description="Human-readable; safe to show")
    fields: list[FieldError] = Field(
        default_factory=list, description="Validation errors (422) only, per field; absent otherwise"
    )


class ErrorResponse(BaseModel):
    """Every error: `{"error": {"code", "message", "fields"?}}`."""

    error: ErrorDetail
