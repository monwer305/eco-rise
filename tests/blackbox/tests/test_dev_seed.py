"""The dev seed refuses anything but the local stack, and its data is stable across runs."""

from __future__ import annotations

import httpx
import pytest

import dev_seed


@pytest.mark.parametrize("url", ["http://localhost:8080", "http://127.0.0.1:8080/"])
def test_local_urls_are_allowed(url):
    dev_seed.check_local(url)


@pytest.mark.parametrize("url", ["https://api.ecorise.app", "http://localhost.evil.com", "http://10.0.0.5:8080", "http://[::1]:8080"])
def test_anything_else_is_refused(url):
    with pytest.raises(SystemExit):
        dev_seed.check_local(url)


def test_passwords_are_stable_strong_and_per_person():
    a = dev_seed.person_password("dev-admin", "seed.1@example.com")
    assert a == dev_seed.person_password("dev-admin", "seed.1@example.com")
    assert a != dev_seed.person_password("dev-admin", "seed.2@example.com")
    assert len(a) >= 12 and any(c.isupper() for c in a) and any(c.isdigit() for c in a) and "!" in a


def test_catalogue_is_consistent():
    titles = [a["title"] for a in dev_seed.CATALOGUE]
    assert len(titles) == len(set(titles)) == 14
    for activity in dev_seed.CATALOGUE:
        for impact in activity["impact"].values():
            if isinstance(impact, dict):  # per attribute: the schema asks for that number
                assert impact["per"] in activity["metadata_schema"]["required"]
        assert not activity["title"].startswith(dev_seed.TEST_DATA_PREFIXES)


@pytest.mark.parametrize("code, calls", [("daily_limit_reached", 1), ("cooldown_active", 1), ("rate_limited", 6)])
def test_only_limits_that_pass_soon_are_waited_for(monkeypatch, code, calls):
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(429, json={"error": {"code": code, "message": "?"}}, headers={"Retry-After": "40000"})

    api = dev_seed.Api("http://localhost:8080")
    api.client = httpx.Client(base_url="http://localhost:8080", transport=httpx.MockTransport(answer))
    monkeypatch.setattr(dev_seed.time, "sleep", lambda _seconds: None)
    assert api.call("POST", "/v1/activities/log").status_code == 429
    assert len(seen) == calls


class FakeResponse:
    def __init__(self, status_code: int, body: object = None) -> None:
        self.status_code = status_code
        self._body = body
        self.text = ""
        self.headers: dict[str, str] = {}

    def json(self) -> object:
        return self._body


class FakeApi:
    """The gateway's activity endpoints, in memory: `active` is what GET /v1/activities/ lists."""

    def __init__(self, active: list[dict]) -> None:
        self.active = {a["id"]: dict(a) for a in active}
        self.retired: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.next_id = 1000

    def call(self, method: str, path: str, token: str | None = None, **kwargs) -> FakeResponse:
        self.calls.append((method, path))
        if method == "GET" and path == "/v1/activities/":
            items = list(self.active.values())
            return FakeResponse(200, {"items": items[kwargs["params"]["offset"]:], "total": len(items)})
        if method == "POST" and path == "/v1/activities/":
            titles = {a["title"].lower() for a in [*self.active.values(), *self.retired.values()]}
            if kwargs["json"]["title"].lower() in titles:
                return FakeResponse(409, {"error": {"code": "conflict", "message": "title already exists"}})
            self.next_id += 1
            activity = {**kwargs["json"], "id": f"new-{self.next_id}"}
            self.active[activity["id"]] = activity
            return FakeResponse(201, activity)
        activity_id = path.split("/")[3]
        if method == "PUT":
            self.active[activity_id].update(kwargs["json"])
            return FakeResponse(200, self.active[activity_id])
        if method == "PATCH" and path.endswith("/activate"):
            if kwargs["params"]["is_active"] == "false" and activity_id in self.active:
                self.retired[activity_id] = self.active.pop(activity_id)
                return FakeResponse(200, self.retired[activity_id])
            if kwargs["params"]["is_active"] == "true" and activity_id in self.retired:
                self.active[activity_id] = self.retired.pop(activity_id)
                return FakeResponse(200, self.active[activity_id])
            return FakeResponse(404)
        raise AssertionError(f"unexpected call {method} {path}")

    def touched(self, activity_id: str) -> list[tuple[str, str]]:
        return [call for call in self.calls if f"/{activity_id}" in call[1]]


@pytest.fixture
def state_file(tmp_path, monkeypatch):
    path = tmp_path / ".dev-seed.json"
    monkeypatch.setattr(dev_seed, "STATE_FILE", path)
    return path


def test_retire_matches_the_seeds_ids_never_a_real_activity_with_the_same_title(state_file):
    dev_seed.save_state({"Recycle": "seed-recycle"})
    api = FakeApi([
        {"id": "seed-recycle", "title": "Recycle"},
        {"id": "real-recycle", "title": "Recycle"},  # an organiser's own, same title
        {"id": "real-plant", "title": "Plant a tree"},  # a seed title the seed never created
    ])
    dev_seed.retire(api, "admin", seed=True, test_data=False)
    assert set(api.retired) == {"seed-recycle"}
    assert api.touched("real-recycle") == [] and api.touched("real-plant") == []


@pytest.mark.parametrize(
    ("title", "purged"),
    [
        ("QA cycle 1766", True),
        ("E2E walk 42", True),
        ("BBT activity", True),
        ("Quality time outdoors", False),  # "QA" without its space is a real word's start
        ("QAnon", False),
        ("Recycle", False),
    ],
)
def test_purge_test_data_matches_the_prefixes_with_their_space(state_file, title, purged):
    api = FakeApi([{"id": "a1", "title": title}])
    dev_seed.retire(api, "admin", seed=False, test_data=True)
    assert ("a1" in api.retired) is purged


def test_purge_test_data_alone_leaves_the_seeds_activities(state_file):
    dev_seed.save_state({"Recycle": "seed-recycle"})
    api = FakeApi([{"id": "seed-recycle", "title": "Recycle"}])
    dev_seed.retire(api, "admin", seed=False, test_data=True)
    assert api.retired == {}


def test_seed_skips_a_real_activity_with_a_seed_title_and_creates_the_rest(state_file):
    api = FakeApi([{"id": "real-recycle", "title": "recycle"}])
    activities = dev_seed.seed_catalogue(api, "admin")
    assert "Recycle" not in activities
    assert len(activities) == len(dev_seed.CATALOGUE) - 1
    assert api.touched("real-recycle") == []
    assert "Recycle" not in dev_seed.load_state()


def test_seed_updates_and_brings_back_only_its_own_activities(state_file):
    dev_seed.save_state({"Recycle": "seed-recycle", "Plant a tree": "seed-plant"})
    api = FakeApi([{"id": "seed-recycle", "title": "Recycle"}])
    api.retired["seed-plant"] = {"id": "seed-plant", "title": "Plant a tree"}
    activities = dev_seed.seed_catalogue(api, "admin")
    assert activities["Recycle"]["id"] == "seed-recycle"
    assert ("PUT", "/v1/activities/seed-recycle") in api.calls
    assert activities["Plant a tree"]["id"] == "seed-plant"  # brought back, not created again
    assert "seed-plant" in api.active


def test_seed_then_clean_round_trip_leaves_a_real_twin_alone(state_file):
    api = FakeApi([{"id": "real-walk", "title": "Walk a short trip"}])
    dev_seed.seed_catalogue(api, "admin")
    dev_seed.retire(api, "admin", seed=True, test_data=True)
    assert set(api.active) == {"real-walk"}
    assert len(api.retired) == len(dev_seed.CATALOGUE) - 1


def test_a_lost_state_file_and_a_retired_seed_activity_stop_with_a_clear_message(state_file, capsys):
    api = FakeApi([])
    api.retired["seed-recycle"] = {"id": "seed-recycle", "title": "Recycle"}  # no state file
    with pytest.raises(SystemExit) as stopped:
        dev_seed.seed_catalogue(api, "admin")
    message = str(stopped.value)
    assert "'Recycle'" in message and "retired" in message and ".dev-seed.json" in message
    assert "reactivate it in the admin" in message and "make seed-clean" in message
    assert api.touched("seed-recycle") == []  # never reactivated by its title
