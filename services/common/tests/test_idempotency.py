"""The Idempotency-Key header."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from eco_common.idempotency import parse_idempotency_key


@pytest.mark.parametrize("value", ["", "has space", "x" * 256, "tab\t", "k\n", "ünïcode"])
def test_unusable_keys_are_rejected(value):
    with pytest.raises(HTTPException) as exc:
        parse_idempotency_key(value)
    assert exc.value.status_code == 400
    assert exc.value.detail["code"] == "invalid_idempotency_key"


@pytest.mark.parametrize("value", [None, "k", "x" * 255, "0b6f3c1e-7a51-4f0e-9d0a-2f1f7f5f3a10"])
def test_usable_keys_are_kept_as_they_are(value):
    assert parse_idempotency_key(value) == value
