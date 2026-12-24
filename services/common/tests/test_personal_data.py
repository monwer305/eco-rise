"""The personal-data service registry (ADR 0012) is consistent."""

from __future__ import annotations

import re

from eco_common.personal_data import AUTH_LOCAL_STEPS, PERSONAL_DATA_SERVICES, deleting_services


def test_steps_and_export_keys_are_unique():
    steps = [s.step for s in PERSONAL_DATA_SERVICES] + list(AUTH_LOCAL_STEPS)
    assert len(steps) == len(set(steps))
    keys = [s.export_key for s in PERSONAL_DATA_SERVICES]
    assert len(keys) == len(set(keys))


def test_fields_have_the_expected_shape():
    for service in PERSONAL_DATA_SERVICES:
        assert re.fullmatch(r"[a-z][a-z_]{0,31}", service.step), service.step
        assert re.fullmatch(r"[A-Z]+_SERVICE_URL", service.url_setting), service.step
        assert service.export_path.startswith("/") and service.export_path.endswith("/export"), service.step
        assert isinstance(service.after, tuple), service.step


def test_after_names_earlier_deleting_steps_only():
    """Running the list in order respects every dependency, and there are no cycles."""
    seen: set[str] = set()
    for service in deleting_services():
        assert set(service.after) <= seen, service.step
        seen.add(service.step)


def test_deleting_services_keeps_the_registry_order():
    assert [s.step for s in deleting_services()] == ["activity", "leaderboard"]
    assert AUTH_LOCAL_STEPS == ("avatar",)


def test_personal_data_problems_names_undeclared_missing_and_badly_declared_columns():
    from eco_common.testing import personal_data_problems

    columns = {
        "logs": {"id": "uuid", "user_id": "uuid", "reviewer_user_id": "uuid", "note": "text"},
        "goals": {"created_by": "uuid", "updated_by": "character varying"},
    }
    declared = {"logs": {"user_id": "delete", "reviewer_user_id": "keep: x"}, "goals": {"created_by": "anonymise"}}
    assert personal_data_problems(declared, columns) == []
    assert personal_data_problems({"goals": {"created_by": "keep:", "gone": "delete"}}, columns) == [
        "logs.reviewer_user_id: holds a person's id but isn't declared in PERSONAL_DATA_TABLES",
        "logs.user_id: holds a person's id but isn't declared in PERSONAL_DATA_TABLES",
        "goals.created_by: action must be delete, anonymise or 'keep: <reason>'",
        "goals.gone: declared but not in the schema",
    ]
