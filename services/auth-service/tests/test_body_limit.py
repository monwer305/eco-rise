"""Request bodies over MAX_BODY_BYTES are a 413; picture uploads keep their own limit."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_a_body_over_the_limit_is_413(client: TestClient, test_settings) -> None:
    limit = test_settings.MAX_BODY_BYTES
    headers = {"X-Request-ID": "big-1", "Origin": "http://localhost:3000"}
    refused = client.post("/auth/login", content=b" " * (limit + 1), headers=headers)
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "body_too_large"
    assert refused.headers["X-Request-ID"] == "big-1"
    assert refused.headers["Access-Control-Allow-Origin"]
    assert client.post("/auth/login", content=b" " * limit).status_code == 422


def test_picture_uploads_are_left_to_their_route(client: TestClient, test_settings) -> None:
    picture = {"file": ("a.png", b"x" * (test_settings.MAX_BODY_BYTES + 1), "image/png")}
    assert client.put("/users/me/avatar", files=picture).status_code in (401, 403)  # the route's answer
    for method, path in (("POST", "/users/me/avatar"), ("PUT", "/users/me/avatar/x"), ("PATCH", "/users/me")):
        response = client.request(method, path, files=picture)
        assert (response.status_code, response.json()["error"]["code"]) == (413, "body_too_large")
