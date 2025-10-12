"""Utility helpers for working with object storage."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import HTTPException, status


ALLOWED_SCHEMES = {"http", "https"}


def validate_proof_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Proof URL must be http or https",
        )
