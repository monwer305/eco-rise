"""The dev seed refuses anything but the local stack, and its data is stable across runs."""

from __future__ import annotations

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
