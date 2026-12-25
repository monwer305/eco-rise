"""Dev seed: FAKE DATA for the local stack, so it and screenshots look like the real product.

    make seed          # catalogue + ~40 fake people logging and cheering today
    make seed-clean    # delete the fake people (account deletion), retire the seed's activities
    make seed ARGS=--purge-test-data         # first retire E2E/QA/black-box leftovers
    make seed-clean ARGS=--purge-test-data   # clean, and retire those leftovers too

Talks only to the gateway's public API (never the database), like a real client would. Refuses
any base URL that isn't localhost/127.0.0.1. Re-running is safe: the ids of the activities the
seed created are remembered in `.dev-seed.json` (gitignored), and only those are ever updated,
brought back or retired. An activity with a seed title that the seed didn't create (a real one)
is left alone, with a warning, and never touched by seed-clean;
people have stable fake emails (seed.N@example.com, a reserved domain; `.invalid` is refused by the API) and a password derived from the dev
admin password, and every log carries a stable Idempotency-Key, so a second run the same day
adds nothing. The API can't back-date logs, so everything is logged today (UTC).

Impact figures are ESTIMATES, NOT AUTHORITATIVE, chosen to look plausible:
- Car, per km: 0.17 kg CO2 (UK DESNZ greenhouse gas conversion factors, average car); cycling
  and walking a trip instead save about that much.
- Bus or train instead of a car, per km: 0.07 kg CO2 (estimate: car minus average public transport).
- Working from home, per day: 2 kg CO2 (estimate: a commute avoided).
- Shower, per minute shorter: 7.5 L (15 L per 2 minutes); tap off while brushing: 6 L a day;
  full loads: 40 L a load; line-drying: 2 kg CO2 a load; standby off: 0.3 kg CO2 a day (estimates).
- Meat-free meal: 2 kg CO2 (estimate after Poore & Nemecek 2018, Science 360:987).
- Trees, recycling, litter and compost count what was done: 1 tree, 1 kg of waste per kg.

Environment: BBT_BASE_URL (default http://localhost:8080), BBT_ADMIN_EMAIL, BBT_ADMIN_PASSWORD
(the Makefile reads the dev ones from services/auth-service/config.yml).
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import random
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

PEOPLE = 40
EMAIL = "seed.{n}@example.com"
STATE_FILE = Path(__file__).resolve().parent / ".dev-seed.json"
SEED_NAMESPACE = uuid.UUID("6b1d3f5e-3c55-4c8e-9a43-5eedda7a0001")
# Titles left behind by e2e, QA and black-box runs (prefixes), retired by --purge-test-data
TEST_DATA_PREFIXES = ("E2E ", "QA ", "BBT ", "Supercalifragilistic", "Unroutable check")
# A few people choose to be shown by name; everyone else is counted, never named (the default)
PUBLIC_NAMES = {3: "Amara Okafor", 7: "Jonas Weber", 12: "Priya Nair", 18: "Lucía Fernández", 25: "Tom Becker", 33: "Mei Chen"}


def _per(attribute: str, amount: float, metric: str) -> dict[str, Any]:
    return {metric: {"per": attribute, "amount": amount}}


def _number(attribute: str, title: str, maximum: float, minimum: float = 0) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {attribute: {"type": "number", "minimum": minimum, "maximum": maximum, "title": title}},
        "required": [attribute],
    }


# (title, description, category, points, metadata_schema, impact, daily_limit, cooldown_seconds,
#  a typical attribute value for the seed's logs, and a noun that counts logs where one reads
#  naturally)
CATALOGUE: list[dict[str, Any]] = [
    {"title": "Cycle instead of driving", "description": "Leave the car at home and ride.", "category": "TRANSPORT",
     "noun": {"one": "bike ride", "many": "bike rides"},
     "points": 5, "metadata_schema": _number("distance_km", "Distance (km)", 100, 0.1),
     "impact": _per("distance_km", 0.17, "co2_kg"), "daily_limit": 6, "sample": ("distance_km", (2, 15))},
    {"title": "Take the bus or train", "description": "Public transport instead of a car trip.", "category": "TRANSPORT",
     "noun": {"one": "bus or train trip", "many": "bus or train trips"},
     "points": 3, "metadata_schema": _number("distance_km", "Distance (km)", 300, 0.1),
     "impact": _per("distance_km", 0.07, "co2_kg"), "daily_limit": 6, "sample": ("distance_km", (3, 30))},
    {"title": "Walk a short trip", "description": "On foot instead of driving.", "category": "TRANSPORT",
     "noun": {"one": "walk", "many": "walks"},
     "points": 3, "metadata_schema": _number("distance_km", "Distance (km)", 30, 0.1),
     "impact": _per("distance_km", 0.17, "co2_kg"), "daily_limit": 8, "sample": ("distance_km", (1, 4))},
    {"title": "Work from home", "description": "A commute you didn't make.", "category": "TRANSPORT",
     "noun": {"one": "day working from home", "many": "days working from home"},
     "points": 4, "impact": {"co2_kg": 2}, "daily_limit": 1},
    {"title": "Take a shorter shower", "description": "A few minutes less under the shower.", "category": "WATER",
     "noun": {"one": "shorter shower", "many": "shorter showers"},
     "points": 2, "metadata_schema": _number("minutes_shorter", "Minutes shorter", 20, 1),
     "impact": _per("minutes_shorter", 7.5, "water_l"), "daily_limit": 2, "sample": ("minutes_shorter", (2, 5))},
    {"title": "Tap off while brushing", "description": "Turn the tap off while you brush your teeth.", "category": "WATER",
     "points": 1, "impact": {"water_l": 6}, "daily_limit": 1},
    {"title": "Wash a full load", "description": "Run the washing machine or dishwasher only when full.", "category": "WATER",
     "noun": {"one": "full load", "many": "full loads"},
     "points": 2, "impact": {"water_l": 40}, "daily_limit": 3},
    {"title": "Line-dry the laundry", "description": "Skip the tumble dryer.", "category": "ENERGY",
     "noun": {"one": "line-dried load", "many": "line-dried loads"},
     "points": 3, "impact": {"co2_kg": 2}, "daily_limit": 3},
    {"title": "Switch off standby", "description": "Turn devices off at the wall overnight.", "category": "ENERGY",
     "points": 1, "impact": {"co2_kg": 0.3}, "daily_limit": 1},
    # One log is one tree: the API takes no trees counted per attribute. The null clears the field
    # an older seed asked for.
    {"title": "Plant a tree", "description": "In your garden, a park or a planting day. One log is one tree.", "category": "NATURE",
     "noun": {"one": "tree", "many": "trees"},
     "points": 20, "metadata_schema": None, "impact": {"trees": 1}, "daily_limit": 5},
    {"title": "Recycle", "description": "Sort paper, glass, plastic or metal for recycling.", "category": "WASTE",
     "points": 2, "metadata_schema": _number("weight_kg", "Weight (kg)", 50, 0.1),
     "impact": _per("weight_kg", 1, "waste_kg"), "daily_limit": 5, "sample": ("weight_kg", (0.5, 3))},
    {"title": "Pick up litter", "description": "On a walk, at the beach or in the park.", "category": "WASTE",
     "noun": {"one": "litter pick", "many": "litter picks"},
     "points": 4, "metadata_schema": _number("weight_kg", "Weight (kg)", 50, 0.1),
     "impact": _per("weight_kg", 1, "waste_kg"), "daily_limit": 5, "sample": ("weight_kg", (0.2, 2))},
    {"title": "Compost food scraps", "description": "Kitchen scraps into the compost, not the bin.", "category": "WASTE",
     "points": 2, "metadata_schema": _number("weight_kg", "Weight (kg)", 20, 0.1),
     "impact": _per("weight_kg", 1, "waste_kg"), "daily_limit": 3, "sample": ("weight_kg", (0.3, 1.5))},
    {"title": "Eat a meat-free meal", "description": "A vegetarian or vegan meal instead of meat.", "category": "FOOD",
     "noun": {"one": "meat-free meal", "many": "meat-free meals"},
     "points": 3, "impact": {"co2_kg": 2}, "daily_limit": 3, "cooldown_seconds": 1800},
]
SEED_TITLES = {a["title"] for a in CATALOGUE}
# How popular each activity is (same order as CATALOGUE): a few most people do, a long tail
WEIGHTS = [6, 3, 5, 2, 3, 4, 2, 2, 3, 1, 4, 2, 2, 4]


def say(message: str) -> None:
    print(message, flush=True)


def check_local(base_url: str) -> None:
    host = urlparse(base_url).hostname
    if host not in ("localhost", "127.0.0.1"):
        sys.exit(f"dev_seed: refusing to run against {host!r}: fake data is for the local stack only")


def _done_for_today(response: httpx.Response) -> bool:
    """An activity's own limit (once a day, or not again so soon): waiting a little doesn't help."""
    if response.status_code != 429:
        return False
    try:
        return response.json()["error"]["code"] in ("daily_limit_reached", "cooldown_active")
    except (ValueError, KeyError, TypeError):
        return False


class Api:
    """The gateway, with a timeout on every call and a capped wait on 429/5xx."""

    def __init__(self, base_url: str) -> None:
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=15)

    def call(self, method: str, path: str, token: str | None = None, **kwargs: Any) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}) or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        delay = 0.5
        for attempt in range(6):
            response = self.client.request(method, path, headers=headers, **kwargs)
            if response.status_code not in (429, 502, 503) or attempt == 5 or _done_for_today(response):
                return response
            wait = min(float(response.headers.get("Retry-After") or delay), 30.0)
            time.sleep(wait)
            delay = min(delay * 2, 8.0)
        return response

    def login(self, email: str, password: str) -> str | None:
        response = self.call("POST", "/v1/auth/login", json={"email": email, "password": password})
        return response.json()["access_token"] if response.status_code == 200 else None


def person_password(admin_password: str, email: str) -> str:
    """Stable per person, never committed: derived from the dev admin password."""
    digest = hmac.new(admin_password.encode(), email.encode(), hashlib.sha256).hexdigest()[:24]
    return f"Seed-{digest}-Aa1!"


def load_state() -> dict[str, str]:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state: dict[str, str]) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def listed(api: Api) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    while True:
        page = api.call("GET", "/v1/activities/", params={"limit": 200, "offset": len(items)}).json()
        items += page["items"]
        if not page["items"] or len(items) >= page["total"]:
            return items


def is_test_data(title: str) -> bool:
    """A title left by an e2e, QA or black-box run (by prefix: "QA " with its space, not "Quality")."""
    return title.startswith(TEST_DATA_PREFIXES)


def seed_catalogue(api: Api, admin: str) -> dict[str, dict[str, Any]]:
    """Create, update or bring back the seed's activities: only the ones it created (by id)."""
    state = load_state()
    active = listed(api)
    by_id = {a["id"]: a for a in active}
    by_title = {a["title"].lower(): a for a in active}
    activities: dict[str, dict[str, Any]] = {}
    for spec in CATALOGUE:
        body = {k: v for k, v in spec.items() if k != "sample"}
        title = spec["title"]
        ours = state.get(title)
        existing = by_id.get(ours) if ours else None
        if ours and existing is None:  # retired by seed-clean: bring it back
            back = api.call("PATCH", f"/v1/activities/{ours}/activate", admin, params={"is_active": "true"})
            if back.status_code == 200:
                existing = back.json()
        if existing is None:
            other = by_title.get(title.lower())
            if other is not None and other["id"] != ours:
                say(f"  ! {title!r} exists but the seed didn't create it (id {other['id']}): left alone, skipped")
                continue
            created = api.call("POST", "/v1/activities/", admin, json=body)
            if created.status_code == 409:  # a retired one with this title: never reactivated by title
                sys.exit(
                    f"dev_seed: {title!r} already exists but isn't listed, so it's retired, and {STATE_FILE.name} "
                    "doesn't have its id (the file is missing or was reset). The seed only touches activities it "
                    "knows by id, so it won't bring this one back by its title. Either reactivate it in the admin, "
                    f"or restore {STATE_FILE.name} and run `make seed-clean`, then `make seed`."
                )
            if created.status_code != 201:
                sys.exit(f"dev_seed: creating {title!r} failed: {created.status_code} {created.text[:200]}")
            existing = created.json()
            say(f"  + {title}")
        else:
            updated = api.call("PUT", f"/v1/activities/{existing['id']}", admin, json=body)  # keep it in sync
            if updated.status_code != 200:
                sys.exit(f"dev_seed: updating {title!r} failed: {updated.status_code} {updated.text[:200]}")
            existing = updated.json()
        state[title] = existing["id"]
        activities[title] = {**spec, "id": existing["id"]}
    save_state(state)
    return activities


def seed_people(api: Api, admin_password: str, activities: dict[str, dict[str, Any]]) -> None:
    day = time.strftime("%Y-%m-%d", time.gmtime())
    rng = random.Random(f"ecorise-seed-{day}")  # the same choices on a re-run the same day
    if not activities:
        say("  no seed activities to log (all skipped): nobody added")
        return
    titles = list(activities)
    # Popular things are popular (only the activities seeded this run: some may have been skipped)
    weights = [weight for spec, weight in zip(CATALOGUE, WEIGHTS, strict=True) if spec["title"] in activities]
    tokens: dict[int, str] = {}
    did: dict[str, int] = {}
    replays = 0
    for n in range(1, PEOPLE + 1):
        email = EMAIL.format(n=n)
        password = person_password(admin_password, email)
        api.call("POST", "/v1/auth/register", json={"email": email, "password": password})  # 409 if there
        token = api.login(email, password)
        if token is None:
            say(f"  ! {email}: can't log in (deleted a moment ago?), skipped")
            continue
        tokens[n] = token
        if n in PUBLIC_NAMES:
            api.call("PATCH", "/v1/users/me", token, json={"display_name": PUBLIC_NAMES[n], "visibility": "public"})
        for i, title in enumerate(rng.sample(titles, k=rng.randint(1, 4), counts=weights)):
            spec = activities[title]
            body: dict[str, Any] = {"activity_id": spec["id"]}
            if "sample" in spec:
                attribute, (low, high) = spec["sample"]
                value = rng.uniform(low, high) if isinstance(low, float) or isinstance(high, float) else rng.randint(low, high)
                body["attributes"] = {attribute: round(value, 1)}
            key = str(uuid.uuid5(SEED_NAMESPACE, f"{email}:{day}:{title}:{i}"))
            logged = api.call("POST", "/v1/activities/log", token, json=body, headers={"Idempotency-Key": key})
            if logged.status_code == 201:
                did[title] = did.get(title, 0) + 1
                replays += logged.headers.get("Idempotent-Replayed") == "true"
            elif logged.status_code not in (409, 429):  # 409: same key, other body (a duplicate pick)
                say(f"  ! log {title!r} for seed.{n}: {logged.status_code}")
    say(f"  {len(tokens)} fake people, {sum(did.values())} logs today ({replays} already there from an earlier run)")

    cheered = 0
    for n in rng.sample(sorted(tokens), k=min(18, len(tokens))):
        for title in rng.sample(sorted(did), k=min(len(did), rng.randint(1, 3))):
            for _ in range(10):  # the counters receive a log a moment later: 404 until then
                response = api.call("POST", f"/v1/community/activities/{activities[title]['id']}/cheers", tokens[n])
                if response.status_code != 404:
                    break
                time.sleep(0.5)
            cheered += response.status_code == 200
    say(f"  {cheered} cheers")


def clean(api: Api, admin: str, admin_password: str, purge: bool) -> None:
    deleted = 0
    for n in range(1, PEOPLE + 1):
        email = EMAIL.format(n=n)
        password = person_password(admin_password, email)
        token = api.login(email, password)
        if token is None:
            continue  # never seeded, or already deleted
        response = api.call("DELETE", "/v1/users/me", token, json={"password": password})
        if response.status_code in (200, 202, 204):
            deleted += 1
        else:
            say(f"  ! deleting {email}: {response.status_code}")
    say(f"  {deleted} fake people deleted (their logs and cheers go with them, ADR 0007)")

    retire(api, admin, seed=True, test_data=purge)


def retire(api: Api, admin: str, *, seed: bool, test_data: bool) -> None:
    """Deactivate (never delete: logs keep pointing at them) the seed's and/or test activities.

    The seed's are matched by the ids it remembered, never by title, so a real activity that
    happens to share a seed title is never retired.
    """
    seed_ids = set(load_state().values()) if seed else set()
    retired = 0
    for activity in listed(api):
        title = activity["title"]
        if activity["id"] in seed_ids or (test_data and is_test_data(title)):
            response = api.call("PATCH", f"/v1/activities/{activity['id']}/activate", admin, params={"is_active": "false"})
            if response.status_code == 200:
                retired += 1
                say(f"  - {title}")
        elif seed and title in SEED_TITLES:
            say(f"  ! {title!r} (id {activity['id']}) wasn't created by the seed: left alone")
    say(f"  {retired} activities retired")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Fake data for the local stack (dev only).")
    parser.add_argument("command", choices=["seed", "clean"])
    parser.add_argument("--purge-test-data", action="store_true",
                        help="also retire activities left by e2e/QA/black-box runs (titles starting " + ", ".join(TEST_DATA_PREFIXES) + ")")
    args = parser.parse_args(argv)
    base_url = os.environ.get("BBT_BASE_URL", "http://localhost:8080")
    check_local(base_url)
    admin_email = os.environ.get("BBT_ADMIN_EMAIL", "superadmin@example.com")
    admin_password = os.environ.get("BBT_ADMIN_PASSWORD", "")
    if not admin_password:
        sys.exit("dev_seed: BBT_ADMIN_PASSWORD is not set (run it through `make seed`)")

    say(f"dev_seed: FAKE DATA for the local stack at {base_url} (not real people, not real impact)")
    api = Api(base_url)
    admin = api.login(admin_email, admin_password)
    if admin is None:
        sys.exit("dev_seed: the dev admin can't log in (is the stack up? `make stack-up`)")
    if args.command == "seed":
        if args.purge_test_data:
            say("test data:")
            retire(api, admin, seed=False, test_data=True)
        say("catalogue:")
        activities = seed_catalogue(api, admin)
        say("community:")
        seed_people(api, admin_password, activities)
    else:
        clean(api, admin, admin_password, args.purge_test_data)
    say("done (fake data)")


if __name__ == "__main__":
    main()
