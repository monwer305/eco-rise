"""The data export follows the shared personal-data registry (ADR 0012)."""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from eco_common.personal_data import PERSONAL_DATA_SERVICES, PersonalDataService

from app.api.routes import gateway
from app.api.schemas.gateway import Export
from tests.conftest import ACTIVITY, AUTH, LEADERBOARD

BEARER = {"Authorization": "Bearer token-abc"}
# Fields of Export the gateway adds itself; every other field is one service's part.
GATEWAY_FIELDS = {"exported_at"}


def test_every_export_key_is_documented_and_every_part_comes_from_the_registry() -> None:
    keys = [service.export_key for service in PERSONAL_DATA_SERVICES if service.export_path]
    assert len(keys) == len(set(keys)), "two registry entries share an export_key"
    assert set(keys) == set(Export.model_fields) - GATEWAY_FIELDS


@pytest.mark.asyncio
@respx.mock
async def test_an_extra_registry_entry_is_exported_under_its_key(client, monkeypatch) -> None:
    extra = PersonalDataService("extra", "AUTH_SERVICE_URL", "/extra/me/export", "extra", deletes=True)
    monkeypatch.setattr(gateway, "PERSONAL_DATA_SERVICES", (*PERSONAL_DATA_SERVICES, extra))
    respx.get(f"{AUTH}/users/me/export").mock(return_value=Response(200, json={"id": "user"}))
    respx.get(f"{ACTIVITY}/activities/my/export").mock(return_value=Response(200, json={"submissions": []}))
    respx.get(f"{LEADERBOARD}/leaderboard/me/export").mock(return_value=Response(200, json={"cheers": []}))
    route = respx.get(f"{AUTH}/extra/me/export").mock(return_value=Response(200, json={"things": [1]}))

    response = await client.get("/v1/me/export", headers=BEARER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["extra"] == {"things": [1]}
    # Documented parts first, in the schema's order; the new one after them.
    assert list(body) == ["exported_at", "profile", "activities", "community", "extra"]
    assert route.calls.last.request.headers["authorization"] == "Bearer token-abc"


@pytest.mark.asyncio
async def test_an_extra_registry_entry_that_fails_fails_the_export(client, monkeypatch) -> None:
    extra = PersonalDataService("extra", "AUTH_SERVICE_URL", "/extra/me/export", "extra", deletes=True)
    monkeypatch.setattr(gateway, "PERSONAL_DATA_SERVICES", (*PERSONAL_DATA_SERVICES, extra))
    with respx.mock:
        respx.get(f"{AUTH}/users/me/export").mock(return_value=Response(200, json={"id": "user"}))
        respx.get(f"{ACTIVITY}/activities/my/export").mock(return_value=Response(200, json={}))
        respx.get(f"{LEADERBOARD}/leaderboard/me/export").mock(return_value=Response(200, json={}))
        respx.get(f"{AUTH}/extra/me/export").mock(return_value=Response(500))
        response = await client.get("/v1/me/export", headers=BEARER)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "export_unavailable"
