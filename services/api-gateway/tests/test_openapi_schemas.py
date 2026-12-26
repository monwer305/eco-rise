"""openapi.json describes every body precisely (docs-only schemas in app/api/schemas).

These check the spec the app serves: no placeholder bodies, the standard error format
everywhere, clean component names (they become TypeScript type names), and that bodies shaped
like the services' real answers validate against the documented schemas.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

import pytest
import respx
from httpx import Response
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from tests.conftest import ACTIVITY, AUTH, LEADERBOARD

BEARER = {"Authorization": "Bearer token-abc"}
NOW = "2026-12-22T10:00:00Z"
METHODS = {"get", "post", "put", "patch", "delete"}


@pytest.fixture
def spec(app) -> dict[str, Any]:
    return app.openapi()


def _operations(spec: dict[str, Any], prefix: str = "/v1/"):
    for path, item in spec["paths"].items():
        if path.startswith(prefix):
            for method, operation in item.items():
                if method in METHODS:
                    yield f"{method.upper()} {path}", operation


def _validator(spec: dict[str, Any], schema: dict[str, Any]) -> Draft202012Validator:
    resource = Resource.from_contents(spec, default_specification=DRAFT202012)
    registry = Registry().with_resource("urn:spec", resource)
    return Draft202012Validator({"$ref": "urn:spec" + schema["$ref"]}, registry=registry)


def _response_schema(spec: dict[str, Any], path: str, method: str, status: int | str) -> dict[str, Any]:
    return spec["paths"][path][method]["responses"][str(status)]["content"]["application/json"]["schema"]


def _assert_valid(spec: dict[str, Any], schema: dict[str, Any], body: Any) -> None:
    errors = sorted(_validator(spec, schema).iter_errors(body), key=str)
    assert not errors, [f"{list(e.absolute_path)}: {e.message}" for e in errors]


def test_no_placeholder_or_empty_schemas(spec):
    for name, operation in _operations(spec):
        for media, content in operation.get("requestBody", {}).get("content", {}).items():
            schema = content["schema"]
            assert "$ref" in schema or schema.get("properties"), f"{name}: placeholder {media} request body"
        for status, response in operation["responses"].items():
            for media, content in response.get("content", {}).items():
                assert content.get("schema"), f"{name} {status}: empty {media} response schema"


def test_every_v1_operation_documents_errors_in_the_standard_format(spec):
    error_ref = "#/components/schemas/ErrorResponse"
    for name, operation in _operations(spec):
        responses = operation["responses"]
        assert responses["default"]["content"]["application/json"]["schema"] == {"$ref": error_ref}, name
        assert any(s.startswith("2") for s in responses), f"{name}: no success status"
        for status, response in responses.items():
            if status.startswith(("4", "5")):
                assert response["content"]["application/json"]["schema"] == {"$ref": error_ref}, (name, status)
            if status == "204":
                assert "content" not in response, f"{name}: 204 with a body"
            assert "X-Request-ID" in response["headers"], (name, status)


def test_fastapi_validation_error_is_gone(spec):
    schemas = spec["components"]["schemas"]
    assert "HTTPValidationError" not in schemas
    assert "ValidationError" not in schemas
    assert "HTTPValidationError" not in str(spec["paths"])


def test_component_names_are_clean_type_names(spec):
    names = list(spec["components"]["schemas"])
    for name in names:
        assert re.fullmatch(r"[A-Z][A-Za-z0-9]*", name), name
        assert not name.endswith(("Input", "Output")), name
    for expected in ("ErrorResponse", "TokenPair", "Activity", "ActivityPage", "MyProfile", "LoggedSubmission"):
        assert expected in names


def test_every_ref_resolves(spec):
    schemas = spec["components"]["schemas"]
    for ref in re.findall(r"#/components/schemas/([A-Za-z0-9_]+)", str(spec)):
        assert ref in schemas, ref


def test_retry_after_and_replay_headers_are_documented(spec):
    log = spec["paths"]["/v1/activities/log"]["post"]["responses"]
    assert "Retry-After" in log["429"]["headers"]
    assert "Idempotent-Replayed" in log["201"]["headers"]
    assert "idempotency_key_reused" in log["409"]["description"]
    assert "invalid_idempotency_key" in log["400"]["description"]
    start = spec["paths"]["/v1/circles"]["post"]
    assert "Idempotency-Key" in [p["name"] for p in start["parameters"]]
    assert "Idempotent-Replayed" in start["responses"]["200"]["headers"]
    assert "idempotency_key_reused" in start["responses"]["409"]["description"]
    assert "Retry-After" in spec["paths"]["/v1/auth/verify-email/resend"]["post"]["responses"]["429"]["headers"]
    avatar = spec["paths"]["/v1/users/me/avatar"]["put"]["responses"]["503"]
    assert "avatars_busy" in avatar["description"] and "avatars_unavailable" in avatar["description"]
    assert "Content-Disposition" in spec["paths"]["/v1/me/export"]["get"]["responses"]["200"]["headers"]


def test_request_bodies_mirror_downstream_constraints(spec):
    schemas = spec["components"]["schemas"]
    register = schemas["RegisterRequest"]
    assert register["required"] == ["email", "password"]
    # Length is the password policy's (auth settings), never a schema constant: 400 weak_password.
    assert "minLength" not in register["properties"]["password"]
    assert "maxLength" not in register["properties"]["password"]
    # Unknown keys are a 422 downstream (extra="forbid"), so the spec says so too.
    assert schemas["UserSettingsPatch"]["additionalProperties"] is False
    # Optional bodies: web sessions send the token in a cookie.
    assert spec["paths"]["/v1/auth/refresh"]["post"]["requestBody"]["required"] is False
    assert spec["paths"]["/v1/auth/login"]["post"]["requestBody"]["required"] is True


def test_when_a_log_was_done_is_documented_as_optional(spec):
    schemas = spec["components"]["schemas"]
    assert schemas["LogRequest"]["required"] == ["activity_id"]
    ago = schemas["LogRequest"]["properties"]["done_seconds_ago"]
    assert {"type": "integer", "minimum": 0, "maximum": 3024000} in ago["anyOf"]
    # Added after /v1 was published: optional, so clients built against the old spec still fit.
    assert "done_at" not in schemas["MySubmission"]["required"]
    # The admin list doesn't have it (org_admin sees everyone there).
    admin = _response_schema(spec, "/v1/activities/submissions", "get", 200)
    assert admin == {"$ref": "#/components/schemas/SubmissionPage"}
    assert "done_at" not in schemas["Submission"]["properties"]


def test_query_parameters_are_documented_not_validated(spec):
    params = {p["name"]: p for p in spec["paths"]["/v1/community/activities"]["get"]["parameters"]}
    assert params["period"]["schema"]["enum"] == ["today", "week", "month", "all"]
    assert params["limit"]["schema"] == {"type": "integer", "minimum": 1, "maximum": 200, "default": 50}
    assert not params["limit"]["required"]


@pytest.mark.asyncio
@respx.mock
async def test_out_of_range_query_still_goes_downstream(client):
    """Documented, not enforced: the service answers (and owns the 422)."""
    route = respx.get(f"{LEADERBOARD}/leaderboard/global").mock(
        return_value=Response(422, json={"error": {"code": "validation_error", "message": "Request is invalid"}})
    )
    response = await client.get("/v1/leaderboard/global", params={"limit": 9999})
    assert route.called
    assert response.status_code == 422


@pytest.mark.asyncio
@respx.mock
async def test_bodies_are_still_forwarded_unvalidated(client):
    """Documented, not enforced: a body the schema rejects still reaches auth-service as it came."""
    route = respx.post(f"{AUTH}/auth/register").mock(
        return_value=Response(422, json={"error": {"code": "validation_error", "message": "Request is invalid"}})
    )
    raw = b'{"nope": 1}'
    response = await client.post("/v1/auth/register", content=raw, headers={"Content-Type": "application/json"})
    assert route.called
    assert route.calls.last.request.content == raw
    assert response.status_code == 422


# --- real-shaped bodies validate against the documented schemas ---

USER_ID = str(uuid.uuid4())
ACTIVITY_ID = str(uuid.uuid4())
USER = {
    "id": USER_ID,
    "email": "user@example.com",
    "display_name": None,
    "visibility": "anonymous",
    "email_verified": True,
    "roles": ["user"],
    "avatar_url": None,
    "is_active": True,
    "created_at": NOW,
    "updated_at": NOW,
}
SETTINGS = {
    "units": "metric",
    "time_zone": "UTC",
    "language": "en",
    "notifications": {"cheers": True, "milestones": True, "weekly_story": True, "product_email": False},
}
SUBMISSION = {
    "id": str(uuid.uuid4()),
    "user_id": USER_ID,
    "activity_id": ACTIVITY_ID,
    "earned_points": 5,
    "impact": {"co2_kg": 2.52},
    "proof_url": None,
    "notes": None,
    "created_at": NOW,
    "done_at": NOW,
    "attributes": {"km": 12},
}
TOGETHER = {
    "period": "today",
    "since": "2026-12-22",
    "people": 214,
    "logs": 230,
    "impact": {"co2_kg": 512.4},
    "cheers": 3,
    "activity_id": ACTIVITY_ID,
    "others": 213,
    "cheered": False,
    "others_logs": 229,
    "others_impact": {"co2_kg": 510.3},
    "amounts_shown": True,
}
STATS = {"total_points": 42, "total_logs": 7, "impact": {"co2_kg": 10.0}}
RANK = {"user_id": USER_ID, "rank_global": 10, "rank_monthly": None, "total_points": 42, "monthly_points": 0}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("together", [
    TOGETHER, {**TOGETHER, "amounts_shown": False, "impact": {}, "others_logs": None, "others_impact": None}, None,
])
async def test_logged_submission_matches_its_schema(client, spec, together):
    logged = {**SUBMISSION, "today": {"day": "2026-12-22", "logs": 1, "impact": {"co2_kg": 2.52}}}
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json=logged))
    community = respx.get(f"{LEADERBOARD}/community/activities/{ACTIVITY_ID}")
    community.mock(return_value=Response(200, json=together) if together else Response(500, json={}))

    response = await client.post("/v1/activities/log", json={"activity_id": ACTIVITY_ID}, headers=BEARER)

    assert response.status_code == 201
    _assert_valid(spec, _response_schema(spec, "/v1/activities/log", "post", 201), response.json())
    if together:
        assert response.json()["together"]["includes_this_log"] is True


@pytest.mark.asyncio
@respx.mock
async def test_summary_matches_its_schema(client, spec):
    respx.get(f"{AUTH}/auth/verify").mock(return_value=Response(200, json=USER))
    respx.get(f"{ACTIVITY}/activities/my/stats").mock(return_value=Response(200, json=STATS))
    respx.get(f"{LEADERBOARD}/leaderboard/me").mock(return_value=Response(503, json={}))

    response = await client.get("/v1/me/summary", headers=BEARER)

    assert response.json()["unavailable"] == ["leaderboard"]
    _assert_valid(spec, _response_schema(spec, "/v1/me/summary", "get", 200), response.json())


@pytest.mark.asyncio
@respx.mock
async def test_me_and_page_bodies_match_their_schemas(client, spec):
    respx.get(f"{AUTH}/users/me").mock(return_value=Response(200, json={**USER, "settings": SETTINGS}))
    page = {"items": [SUBMISSION], "total": 1, "limit": 50, "offset": 0}
    respx.get(f"{ACTIVITY}/activities/my").mock(return_value=Response(200, json=page))

    me = await client.get("/v1/users/me", headers=BEARER)
    mine = await client.get("/v1/activities/my", headers=BEARER)

    _assert_valid(spec, _response_schema(spec, "/v1/users/me", "get", 200), me.json())
    _assert_valid(spec, _response_schema(spec, "/v1/activities/my", "get", 200), mine.json())


@pytest.mark.parametrize("noun, valid", [
    ({"one": "bike ride", "many": "bike rides"}, True), (None, True), ({"one": "bike ride"}, False),
])
def test_the_catalogue_describes_an_activitys_noun(spec, noun, valid):
    activity = {
        "id": str(uuid.uuid4()), "title": "Bike to work", "description": None, "category": "OTHER", "points": 5,
        "image_url": None, "metadata_schema": None, "scoring_rule": None, "impact": None, "noun": noun,
        "daily_limit": None, "cooldown_seconds": None, "is_active": True, "created_at": NOW, "updated_at": NOW,
    }
    schema = _response_schema(spec, "/v1/activities/{activity_id}", "get", 200)
    assert _validator(spec, schema).is_valid(activity) is valid
    assert all("noun" in spec["components"]["schemas"][body]["properties"] for body in ("ActivityCreate", "ActivityUpdate"))


@pytest.mark.asyncio
@respx.mock
async def test_gateway_errors_match_the_error_schema(client, spec):
    missing_token = await client.get("/v1/users/me")
    respx.get(f"{AUTH}/users/me").mock(return_value=Response(500, text="Traceback"))
    upstream = await client.get("/v1/users/me", headers=BEARER)

    error = {"$ref": "#/components/schemas/ErrorResponse"}
    assert missing_token.status_code == 401 and upstream.status_code == 502
    _assert_valid(spec, error, missing_token.json())
    _assert_valid(spec, error, upstream.json())


@pytest.mark.asyncio
@respx.mock
async def test_readiness_matches_its_schema_when_degraded(client, spec):
    respx.get(f"{AUTH}/health/ready").mock(return_value=Response(200))
    respx.get(f"{ACTIVITY}/health").mock(return_value=Response(200))
    respx.get(f"{LEADERBOARD}/health").mock(return_value=Response(500))

    response = await client.get("/health/ready")

    assert response.status_code == 503
    _assert_valid(spec, _response_schema(spec, "/health/ready", "get", 503), response.json())


def test_a_wrong_body_fails_validation(spec):
    """The check above isn't vacuous."""
    schema = _response_schema(spec, "/v1/activities/log", "post", 201)
    assert list(_validator(spec, schema).iter_errors({**SUBMISSION, "earned_points": "five", "together": None}))
    assert list(_validator(spec, schema).iter_errors({k: v for k, v in SUBMISSION.items() if k != "id"}))


def test_activate_documents_is_active(spec):
    params = {p["name"]: p for p in spec["paths"]["/v1/activities/{activity_id}/activate"]["patch"]["parameters"]}
    assert params["is_active"]["schema"] == {"type": "boolean"}
    assert params["is_active"]["required"] is False  # contract reasons: see docs/known-issues.md #21
    assert "422" in params["is_active"]["description"]


def test_session_token_is_optional_for_cookie_mode(spec):
    """Cookie mode (X-Session-Mode: cookie) sends `{}`: the token can't be marked required."""
    schemas = spec["components"]["schemas"]
    for name in ("RefreshRequest", "LogoutRequest"):
        assert "required" not in schemas[name], name
        assert "cookie mode" in schemas[name]["properties"]["refresh_token"]["description"]
    assert schemas["LogoutRequest"]["properties"]["refresh_token"]["anyOf"][0]["maxLength"] == 8192


def test_public_enums_match_the_shared_ones_with_user_facing_descriptions(spec):
    from eco_common import enums  # pylint: disable=import-outside-toplevel

    schemas = spec["components"]["schemas"]
    assert schemas["Visibility"]["enum"] == [v.value for v in enums.Visibility]
    assert schemas["UserRole"]["enum"] == [r.value for r in enums.UserRole]
    for name in ("Visibility", "UserRole", "ProfileExport", "ActivitiesExport", "CommunityExport", "Export"):
        text = schemas[name]["description"]
        for internal in ("service", "Phase", "ADR", "docs/", "eco_common"):
            assert internal not in text, (name, internal)
    assert "null when anonymous" in schemas["LeaderboardEntry"]["properties"]["display_name"]["description"]


def test_building_the_spec_leaves_shared_header_constants_alone(app):
    from app.api.schemas._openapi import RETRY_AFTER, build_openapi  # pylint: disable=import-outside-toplevel

    before = json.dumps(RETRY_AFTER, sort_keys=True)
    build_openapi(app)
    build_openapi(app)
    assert json.dumps(RETRY_AFTER, sort_keys=True) == before
    assert "X-Request-ID" not in RETRY_AFTER


def test_a_new_and_a_seen_challenge_describe_their_noun(spec):
    for name in ("NewCircleChallenge", "CircleChallenge"):
        noun = spec["components"]["schemas"][name]["properties"]["activity_noun"]
        assert noun["anyOf"] == [{"$ref": "#/components/schemas/ActivityNoun"}, {"type": "null"}]
