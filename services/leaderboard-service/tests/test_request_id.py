"""X-Request-ID is returned to the caller (eco_common.request_id)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_responses_carry_the_request_id(client: TestClient) -> None:
    assert client.get("/health", headers={"X-Request-ID": "from-gateway-1"}).headers["X-Request-ID"] == "from-gateway-1"
    generated = client.get("/health", headers={"X-Request-ID": "not valid!"}).headers["X-Request-ID"]
    assert generated != "not valid!" and len(generated) == 32
