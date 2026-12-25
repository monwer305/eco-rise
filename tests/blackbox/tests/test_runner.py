"""Tests for the runner itself (no live API: respx mocks every request)."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
import respx

from bbt.cli import main, write_junit
from bbt.runner import MISSING, Config, Runner, SuiteError, Variables, check, redact, resolve

BASE = "http://api.test"


def make_suite(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "suite.yaml"
    path.write_text(textwrap.dedent(body))
    return path


def run(tmp_path: Path, body: str, **variables) -> list[tuple[str, str, str]]:
    runner = Runner(Config(base_url=BASE, variables={"run_id": "r1", **variables}))
    result = runner.run_suite(make_suite(tmp_path, body))
    return [(s.phase, s.name, s.outcome) for s in result.steps]


# --- variables and matching -------------------------------------------------------------


def test_render_keeps_type_of_single_placeholder_and_interpolates_strings():
    v = Variables({"n": 3, "name": "ana"})
    assert v.render("{{n}}") == 3
    assert v.render("user-{{name}}-{{n}}") == "user-ana-3"
    assert v.render({"a": ["{{name}}"]}) == {"a": ["ana"]}
    assert len(v.render("{{uuid()}}")) == 36
    assert re.fullmatch(r"1[0-9]{3}-[0-9]{2}-[0-9]{2}", v.render("{{past_day()}}"))
    with pytest.raises(SuiteError, match="Undefined variable"):
        v.render("{{missing}}")


def test_resolve_paths():
    data = {"results": [{"rank": 1}, {"rank": 2}], "total": 2}
    assert resolve(data, "results.1.rank") == 2
    assert resolve(data, "results.-1.rank") == 2
    assert resolve(data, "$") is data
    assert resolve(data, "results.5") is MISSING
    assert resolve(data, "nope.x") is MISSING
    assert resolve(data, "results.rank=2.rank") == 2
    assert resolve(data, "results.rank=9.rank") is MISSING


@pytest.mark.parametrize(
    "matcher, value, ok",
    [
        ({"type": "uuid"}, "0b1f8a6e-3c1e-4a8e-9b1a-1d2e3f4a5b6c", True),
        ({"type": "int"}, True, False),  # bool is not an int
        ({"any_item": {"id": 2}}, [{"id": 1}, {"id": 2, "x": 1}], True),
        ({"no_item": {"id": 2}}, [{"id": 1}], True),
        # nested matchers inside any_item / no_item are evaluated, not compared literally
        ({"any_item": {"id": {"gt": 1}}}, [{"id": 1}, {"id": 2}], True),
        ({"no_item": {"a": True, "id": {"type": "uuid"}}}, [{"a": True, "id": None}], True),
        ({"no_item": {"a": True, "id": {"type": "uuid"}}},
         [{"a": True, "id": "0b1f8a6e-3c1e-4a8e-9b1a-1d2e3f4a5b6c"}], False),
        ({"contains": "user"}, ["user", "admin"], True),
        ({"gte": 5, "lt": 10}, 7, True),
        ({"gte": 5, "lt": 10}, 10, False),
        ({"regex": "^[0-9]+$"}, "42", True),
        ({"max_len": 2}, [1, 2, 3], False),
        ({"absent": True}, MISSING, True),
        ({"absent": True}, "x", False),
        ({"one_of": [1, 2]}, 3, False),
        ("literal", "literal", True),
        ({"plain": "dict"}, {"plain": "dict"}, True),  # not operators: compared for equality
    ],
)
def test_matchers(matcher, value, ok):
    assert (check(matcher, value, "x") == []) is ok


def test_redact_hides_secrets_tokens_and_password_fields():
    text = 'pw=Secret-123 Authorization: Bearer abc.def.ghi {"password": "x", "access_token": "t"}'
    out = redact(text, ["Secret-123"])
    assert "Secret-123" not in out and "abc.def" not in out
    assert '"password": "***"' in out and '"access_token": "***"' in out


# --- phases --------------------------------------------------------------------------------


@respx.mock
def test_capture_flows_between_steps_and_verify_runs(tmp_path):
    respx.post(f"{BASE}/items").mock(return_value=httpx.Response(201, json={"id": "abc"}))
    get = respx.get(f"{BASE}/items/abc").mock(return_value=httpx.Response(200, json={"id": "abc"}))
    steps = run(
        tmp_path,
        """
        name: s
        tests:
          - name: create
            request: {method: POST, path: /items, json: {run: "{{run_id}}"}}
            expect: {status: 201}
            capture: {item: body.id}
            verify:
              - request: {method: GET, path: "/items/{{item}}"}
                expect: {status: 200, body: {id: "{{item}}"}}
        """,
    )
    assert steps == [("tests", "create", "passed")]
    assert get.called


@respx.mock
def test_setup_failure_skips_tests_but_cleanup_runs(tmp_path):
    respx.post(f"{BASE}/login").mock(return_value=httpx.Response(401))
    cleanup = respx.delete(f"{BASE}/things").mock(return_value=httpx.Response(204))
    steps = run(
        tmp_path,
        """
        name: s
        setup:
          - name: login
            request: {method: POST, path: /login}
            expect: {status: 200}
        tests:
          - name: t1
            request: {path: /x}
        cleanup:
          - name: tidy
            request: {method: DELETE, path: /things}
            expect: {status: 204}
        """,
    )
    assert steps == [("setup", "login", "failed"), ("tests", "t1", "skipped"), ("cleanup", "tidy", "passed")]
    assert cleanup.called


@respx.mock
def test_failing_test_does_not_stop_the_next_and_cleanup_failure_is_a_warning(tmp_path):
    respx.get(f"{BASE}/a").mock(return_value=httpx.Response(500))
    respx.get(f"{BASE}/b").mock(return_value=httpx.Response(200))
    steps = run(
        tmp_path,
        """
        name: s
        tests:
          - {name: a, request: {path: /a}, expect: {status: 200}}
          - {name: b, request: {path: /b}, expect: {status: 200}}
        cleanup:
          - {name: c, request: {path: /a}, expect: {status: 200}}
        """,
    )
    assert steps == [("tests", "a", "failed"), ("tests", "b", "passed"), ("cleanup", "c", "warning")]


@respx.mock
def test_xfail_and_xpass(tmp_path):
    respx.get(f"{BASE}/bug").mock(return_value=httpx.Response(500))
    respx.get(f"{BASE}/fixed").mock(return_value=httpx.Response(200))
    steps = run(
        tmp_path,
        """
        name: s
        tests:
          - {name: still broken, xfail: known, request: {path: /bug}, expect: {status: 200}}
          - {name: now fixed, xfail: known, request: {path: /fixed}, expect: {status: 200}}
        """,
    )
    # An xfail that passes is reported, so the marker gets removed once the bug is fixed.
    assert steps == [("tests", "still broken", "xfailed"), ("tests", "now fixed", "xpassed")]


@respx.mock
def test_retry_polls_until_the_expectation_holds(tmp_path):
    route = respx.get(f"{BASE}/score").mock(
        side_effect=[httpx.Response(200, json={"p": 0}), httpx.Response(200, json={"p": 0}), httpx.Response(200, json={"p": 5})]
    )
    steps = run(
        tmp_path,
        """
        name: s
        tests:
          - name: eventually
            request: {path: /score}
            expect: {body: {p: 5}}
            retry: {timeout: 5, interval: 0.01}
        """,
    )
    assert steps == [("tests", "eventually", "passed")] and route.call_count == 3


@respx.mock
def test_optional_capture_and_cleanup_of_never_created_things(tmp_path):
    respx.post(f"{BASE}/items").mock(return_value=httpx.Response(409, json={"detail": "exists"}))
    steps = run(
        tmp_path,
        """
        name: s
        tests:
          - name: rejected
            request: {method: POST, path: /items}
            expect: {status: 409}
            capture: {item: "?body.id"}
        cleanup:
          - name: delete it if it exists
            request: {method: DELETE, path: "/items/{{item}}"}
        """,
    )
    assert steps == [("tests", "rejected", "passed"), ("cleanup", "delete it if it exists", "skipped")]


@respx.mock
def test_auth_shortcut_and_query(tmp_path):
    route = respx.get(f"{BASE}/me").mock(return_value=httpx.Response(200))
    run(tmp_path, """
        name: s
        tests:
          - {name: me, request: {path: /me, auth: "{{admin_token}}", query: {limit: 2}}, expect: {status: 200}}
        """, admin_token="tok")
    sent = route.calls.last.request
    assert sent.headers["authorization"] == "Bearer tok" and sent.url.params["limit"] == "2"


def test_invalid_suites_are_reported(tmp_path):
    runner = Runner(Config(base_url=BASE, variables={}))
    with pytest.raises(SuiteError, match="unknown keys"):
        runner.run_suite(make_suite(tmp_path, "name: s\ntests:\n  - {request: {path: /}, expct: {}}\n"))
    with pytest.raises(SuiteError, match="needs a 'request'"):
        runner.run_suite(make_suite(tmp_path, "name: s\ntests:\n  - {name: x}\n"))


@respx.mock
def test_tags_select_suites_and_steps(tmp_path):
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(200))
    body = """
        name: s
        tags: [readonly]
        tests:
          - {name: a, request: {path: /x}}
          - {name: b, tags: [slow], request: {path: /x}}
        """
    path = make_suite(tmp_path, body)
    only_write = Runner(Config(base_url=BASE, variables={}, include_tags={"writes"})).run_suite(path)
    assert [s.outcome for s in only_write.steps] == ["skipped"]
    no_slow = Runner(Config(base_url=BASE, variables={}, exclude_tags={"slow"})).run_suite(path)
    assert [(s.name, s.outcome) for s in no_slow.steps] == [("a", "passed"), ("b", "skipped")]


@respx.mock
def test_a_suite_is_skipped_when_the_feature_is_off_unless_required(tmp_path):
    path = make_suite(tmp_path, """
        name: s
        tags: [extra]
        setup:
          - {name: probe, skip_suite_on: 404, request: {path: /extra}, expect: {status: 200}}
          - {name: more, request: {path: /extra}}
        tests:
          - {name: a, request: {path: /extra}}
        cleanup:
          - {name: tidy, request: {path: /extra}}
        """)

    def outcomes(status: int, **config) -> tuple[list[tuple[str, str]], bool]:
        respx.get(f"{BASE}/extra").mock(return_value=httpx.Response(status))
        result = Runner(Config(base_url=BASE, variables={}, **config)).run_suite(path)
        return [(s.name, s.outcome) for s in result.steps], result.failed

    assert outcomes(404) == ([("probe", "skipped"), ("a", "skipped"), ("tidy", "passed")], False)
    assert outcomes(500)[1]  # only the named status skips
    assert outcomes(404, require_tags={"extra"})[1]
    assert outcomes(200, require_tags={"extra"}) == (
        [("probe", "passed"), ("more", "passed"), ("a", "passed"), ("tidy", "passed")], False)
    with pytest.raises(SuiteError, match="setup steps only"):
        run(tmp_path, "name: s\ntests:\n  - {request: {path: /}, skip_suite_on: 404}\n")


@respx.mock
def test_capture_paths_can_pick_an_item_by_a_variable(tmp_path):
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(200, json={"items": [{"k": "a", "id": 1}, {"k": "b", "id": 2}]}))
    steps = run(tmp_path, """
        name: s
        tests:
          - {name: pick, request: {path: /x}, capture: {id: "body.items.k={{wanted}}.id"}}
          - {name: use, request: {path: /x, query: {id: "{{id}}"}}, expect: {body: {items.1.id: "{{id}}"}}}
        """, wanted="b")
    assert [s[2] for s in steps] == ["passed", "passed"]


# --- CLI --------------------------------------------------------------------------------------


@respx.mock
def test_cli_exit_code_junit_and_no_secret_in_output(tmp_path, capsys):
    respx.post(f"{BASE}/auth/login").mock(return_value=httpx.Response(401, json={"detail": "nope"}))
    suite = make_suite(tmp_path, """
        name: login
        tests:
          - name: admin login
            request: {method: POST, path: /auth/login, json: {email: "{{admin_email}}", password: "{{admin_password}}"}}
            expect: {status: 200}
        """)
    junit = tmp_path / "report.xml"
    code = main(["--base-url", BASE, "--suites", str(suite), "--admin-email", "a@x.io",
                 "--admin-password", "Very-Secret-99", "--junit", str(junit)])
    out = capsys.readouterr().out
    assert code == 1
    assert "Very-Secret-99" not in out and "FAIL" in out
    failures = ET.parse(junit).getroot().findall(".//failure")
    assert len(failures) == 1 and "Very-Secret-99" not in (failures[0].text or "")


def test_write_junit_handles_empty(tmp_path):
    write_junit([], str(tmp_path / "r.xml"))
    assert ET.parse(tmp_path / "r.xml").getroot().tag == "testsuites"


# --- cookies ----------------------------------------------------------------------------


@respx.mock
def test_cookies_are_captured_checked_and_sent_explicitly(tmp_path):
    respx.post(f"{BASE}/login").mock(
        return_value=httpx.Response(
            200,
            headers=[
                ("Set-Cookie", "other=x; Path=/"),
                ("Set-Cookie", "sid=abc.def; HttpOnly; Max-Age=60; Path=/auth; SameSite=strict; Secure"),
            ],
        )
    )
    refresh = respx.post(f"{BASE}/auth/refresh").mock(
        return_value=httpx.Response(204, headers={"Set-Cookie": 'sid=""; Max-Age=0; Path=/auth'})
    )
    steps = run(tmp_path, """
        name: s
        tests:
          - name: login
            request: {method: POST, path: /login}
            expect:
              cookies: {sid: {type: str, min_len: 1}, missing: {absent: true}}
              headers: {set-cookie: {regex: "HttpOnly"}}
            capture: {session: cookies.sid}
          - name: send it back
            request: {method: POST, path: /auth/refresh, cookies: {sid: "{{session}}"}}
            expect: {status: 204, cookies: {sid: ""}}
        """)
    assert steps == [("tests", "login", "passed"), ("tests", "send it back", "passed")]
    assert refresh.calls.last.request.headers["cookie"] == "sid=abc.def"


@respx.mock
def test_no_cookie_jar_between_steps(tmp_path):
    respx.post(f"{BASE}/login").mock(return_value=httpx.Response(200, headers={"Set-Cookie": "sid=abc; Path=/"}))
    after = respx.get(f"{BASE}/me").mock(return_value=httpx.Response(200))
    run(tmp_path, """
        name: s
        tests:
          - {name: login, request: {method: POST, path: /login}, expect: {status: 200}}
          - {name: me, request: {path: /me}, expect: {status: 200}}
        """)
    assert "cookie" not in after.calls.last.request.headers


# --- file uploads ------------------------------------------------------------------------


@respx.mock
def test_files_are_sent_as_multipart_relative_to_the_suite(tmp_path):
    (tmp_path / "fixtures").mkdir()
    picture = bytes(range(256))  # binary, not text
    (tmp_path / "fixtures" / "pic.png").write_bytes(picture)
    route = respx.put(f"{BASE}/avatar").mock(return_value=httpx.Response(200, json={"ok": True}))
    suite_dir = tmp_path / "suites"
    suite_dir.mkdir()
    path = suite_dir / "s.yaml"
    path.write_text(textwrap.dedent("""
        name: s
        tests:
          - name: upload
            request:
              method: PUT
              path: /avatar
              form: {note: hi}
              files: {file: {path: ../fixtures/pic.png, content_type: image/png}}
            expect: {status: 200}
        """))
    result = Runner(Config(base_url=BASE, variables={})).run_suite(path)
    assert [s.outcome for s in result.steps] == ["passed"]
    sent = route.calls.last.request
    assert sent.headers["content-type"].startswith("multipart/form-data; boundary=")
    body = sent.read()
    assert b'name="file"; filename="pic.png"' in body
    assert b"Content-Type: image/png" in body
    assert picture in body
    assert b'name="note"' in body


@respx.mock
def test_a_missing_file_is_a_suite_error_and_binary_bodies_are_not_dumped(tmp_path):
    respx.put(f"{BASE}/avatar").mock(return_value=httpx.Response(400, content=b"\x89PNG", headers={"content-type": "image/png"}))
    (tmp_path / "x.bin").write_bytes(b"\x00\xff" * 10)
    suite = """
        name: s
        tests:
          - {name: missing, request: {method: PUT, path: /avatar, files: {file: {path: nope.png}}}}
          - {name: wrong status, request: {method: PUT, path: /avatar, files: {file: {path: x.bin}}}, expect: {status: 200}}
        """
    runner = Runner(Config(base_url=BASE, variables={}, verbose=True))
    result = runner.run_suite(make_suite(tmp_path, suite))
    assert [s.outcome for s in result.steps] == ["error", "failed"]
    assert "not found" in result.steps[0].message
    assert "<multipart body, " in result.steps[1].details and "<image/png, 4 bytes>" in result.steps[1].details


def test_files_must_be_well_formed(tmp_path):
    runner = Runner(Config(base_url=BASE, variables={}))
    with pytest.raises(SuiteError, match="files must map"):
        runner.run_suite(make_suite(tmp_path, "name: s\ntests:\n  - {request: {path: /, files: {file: x.png}}}\n"))
    with pytest.raises(SuiteError, match="unknown keys"):
        runner.run_suite(make_suite(tmp_path, "name: s\ntests:\n  - {request: {path: /, files: {file: {path: a, mime: b}}}}\n"))


def test_redact_hides_jwts_and_python_repr_secrets():
    jwt = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2ln-bmF0_dXJl"
    text = redact(f"got {jwt} and {{'password': 'hunter22', 'refresh_token': 'abc', 'name': 'ana'}}", [])
    assert jwt not in text and "hunter22" not in text and "'abc'" not in text
    assert "'name': 'ana'" in text
