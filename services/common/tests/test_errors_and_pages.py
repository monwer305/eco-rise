from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from eco_common.errors import api_error, error_body, install_error_handlers, is_error_body
from eco_common.pagination import Page, PageParams


class Item(BaseModel):
    name: str
    points: int


app = FastAPI()
install_error_handlers(app)


@app.get("/missing")
def missing():
    raise HTTPException(status_code=404, detail="Activity not found")


@app.get("/protected")
def protected():
    raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})


@app.get("/specific")
def specific():
    raise api_error(409, "activity_logged", "Deactivate it instead")


@app.get("/odd-detail")
def odd_detail():
    raise HTTPException(status_code=400, detail=["not", "a", "string"])


@app.get("/boom")
def boom():
    raise RuntimeError("secret internal detail")


@app.post("/items")
def create(item: Item):
    return item


@app.get("/items", response_model=Page[Item])
def list_items(page: PageParams = Depends()):
    everything = [Item(name=f"i{n}", points=n) for n in range(7)]
    return Page.of(everything[page.offset : page.offset + page.limit], len(everything), page)


client = TestClient(app, raise_server_exceptions=False)


def test_http_exception_gets_code_from_status():
    r = client.get("/missing")
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "not_found", "message": "Activity not found"}}


def test_headers_are_kept():
    r = client.get("/protected")
    assert r.json()["error"]["code"] == "unauthorized"
    assert r.headers["www-authenticate"] == "Bearer"


def test_specific_code():
    assert client.get("/specific").json() == {
        "error": {"code": "activity_logged", "message": "Deactivate it instead"}
    }


def test_non_string_detail_gets_a_generic_message():
    assert client.get("/odd-detail").json() == {"error": {"code": "bad_request", "message": "Request failed"}}


def test_validation_errors_list_fields():
    r = client.post("/items", json={"name": "x", "points": "many"})
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "validation_error" and body["message"] == "Request is invalid"
    assert body["fields"][0]["field"] == "body.points"
    assert body["fields"][0]["message"]


def test_unknown_route_and_method_use_the_format():
    assert client.get("/nope").json()["error"]["code"] == "not_found"
    assert client.delete("/missing").json()["error"]["code"] == "method_not_allowed"


def test_unhandled_error_is_500_without_internals():
    r = client.get("/boom")
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "internal_error", "message": "Internal server error"}}
    assert "secret" not in r.text


def test_is_error_body():
    assert is_error_body(error_body(404))
    assert not is_error_body({"detail": "x"})


@pytest.mark.parametrize("query, names, limit, offset", [
    ("", ["i0", "i1", "i2", "i3", "i4", "i5", "i6"], 50, 0),
    ("?limit=2&offset=3", ["i3", "i4"], 2, 3),
    ("?offset=10", [], 50, 10),
    ("?offset=10000000", [], 50, 10_000_000),  # MAX_OFFSET
])
def test_page(query, names, limit, offset):
    body = client.get("/items" + query).json()
    assert [i["name"] for i in body["items"]] == names
    assert (body["total"], body["limit"], body["offset"]) == (7, limit, offset)


@pytest.mark.parametrize("query", [
    "?limit=0", "?limit=201", "?offset=-1",
    "?offset=10000001",  # past MAX_OFFSET
    "?offset=9223372036854775808",  # past Postgres bigint: was a database error (500/502)
    "?limit=99999999999999999999999",
])
def test_page_params_are_validated(query):
    r = client.get("/items" + query)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
