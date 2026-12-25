"""The names client of circles (ADR 0013): POST auth-service /internal/users/names."""

from __future__ import annotations

import json
import logging
import uuid

import httpx
import pytest

from app.circles import names
from app.config_utils import ConfigMapper

ME = uuid.uuid4()


@pytest.mark.asyncio
async def test_names_are_batched_cached_and_bounded(auth_names, monkeypatch) -> None:
    people = [uuid.uuid4() for _ in range(450)]
    assert await names.names(people) == dict.fromkeys(people, "Zoe")
    assert [len(json.loads(c.request.content)["ids"]) for c in auth_names.calls] == [200, 200, 50]
    assert auth_names.calls.last.request.headers["X-Internal-Secret"] == "test-secret"
    await names.names(people)
    assert auth_names.call_count == 3  # all from the cache

    monkeypatch.setattr(names, "MAX_CACHED", 100)
    await names.names([ME])
    assert len(names._cache) == 100 and ME in names._cache  # the oldest went first
    names._cache[ME] = (0.0, "Zoe")  # expired
    await names.names([ME])
    assert auth_names.call_count == 5


@pytest.mark.asyncio
async def test_failures_raise_and_never_log_ids_or_names(auth_names, monkeypatch, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    good, everyone = {"id": str(ME), "name": "Zoe"}, auth_names.side_effect
    for answer in (
        httpx.Response(500, text=f"Zoe {ME}"),
        httpx.Response(200, text=f"Zoe {ME}"),
        httpx.Response(200, json={"items": [good, {"id": f"Zoe {ME}", "name": "Zoe"}]}),
        httpx.Response(200, json=["Zoe"]),
        httpx.ReadTimeout(f"Zoe {ME}"),
    ):
        auth_names.side_effect = [answer]
        with pytest.raises(names.NamesUnavailable) as failure:
            await names.names([ME])
        assert "Zoe" not in str(failure.value) and str(ME) not in str(failure.value)
    auth_names.side_effect = [httpx.Response(200, json={"items": []})]
    assert await names.names([ME]) == {}
    auth_names.side_effect = everyone  # whoever sets a name can go on at once: its absence wasn't cached
    assert await names.names([ME]) == {ME: "Zoe"}
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert logged.count("Names lookup failed") >= 5 and "Zoe" not in logged and str(ME) not in logged

    names.clear_cache()
    monkeypatch.setattr(ConfigMapper.get(), "AUTH_SERVICE_URL", None)
    with pytest.raises(names.NamesUnavailable):
        await names.names([ME])
