"""Black-box API test runner.

A suite is a YAML file with four phases, each a list of steps:

    setup    run first; if a step fails, the suite's tests are skipped (cleanup still runs)
    tests    the checks; a failing step is reported and the next one runs
    cleanup  always runs, even after failures; problems are reported as warnings

A step sends one HTTP request, checks the response (``expect``), may save values from it
(``capture``), may poll until it passes (``retry``), and may run follow-up requests
(``verify``) that check the effect of the step. See tests/blackbox/README.md for the format.
"""

from __future__ import annotations

import json
import random
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import yaml

from bbt.contract import Contract

# Variables whose values never appear in output.
SECRET_NAME = re.compile(r"(password|token|secret)", re.IGNORECASE)
PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)(\(\))?\s*\}\}")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
MISSING = object()
JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]+")


class SuiteError(Exception):
    """The suite file itself is invalid."""


class StepFailure(AssertionError):
    pass


class SuiteNotApplicable(Exception):
    """A setup step's ``skip_suite_on`` status: this environment doesn't have the feature."""


class ContractFailure(AssertionError):
    """The answer doesn't match openapi.json. Separate from StepFailure: it fails the step even
    when the step is ``xfail`` (an expected bug in the behaviour doesn't excuse a drifted spec)."""


# --------------------------------------------------------------------------- variables


class Variables:
    """Suite variables plus built-ins. ``{{name}}`` substitutes a value; ``{{uuid()}}``,
    ``{{now()}}`` and ``{{past_day()}}`` produce a fresh value each time."""

    def __init__(self, initial: dict[str, Any]) -> None:
        self._values: dict[str, Any] = dict(initial)

    def set(self, name: str, value: Any) -> None:
        self._values[name] = value

    def get(self, name: str) -> Any:
        return self._values.get(name, MISSING)

    def secrets(self) -> list[str]:
        return [
            str(v)
            for k, v in self._values.items()
            if SECRET_NAME.search(k) and isinstance(v, (str, int)) and len(str(v)) >= 4
        ]

    def _lookup(self, name: str, call: bool) -> Any:
        if call:
            if name == "uuid":
                return str(uuid.uuid4())
            if name == "now":
                return datetime.now().astimezone().isoformat()
            if name == "past_day":  # a random day in 1000-1999, e.g. to park something dated
                return (date(1000, 1, 1) + timedelta(days=random.randrange(365_000))).isoformat()
            raise SuiteError(f"Unknown function {{{{{name}()}}}}")
        value = self._values.get(name, MISSING)
        if value is MISSING:
            raise SuiteError(f"Undefined variable {{{{{name}}}}} (capture or define it first)")
        return value

    def render(self, value: Any) -> Any:
        """Substitute placeholders in strings, recursively. A string that is exactly one
        placeholder keeps the variable's type (``"{{count}}"`` -> 3, not "3")."""

        if isinstance(value, str):
            whole = PLACEHOLDER.fullmatch(value.strip())
            if whole:
                return self._lookup(whole.group(1), bool(whole.group(2)))
            return PLACEHOLDER.sub(lambda m: str(self._lookup(m.group(1), bool(m.group(2)))), value)
        if isinstance(value, list):
            return [self.render(v) for v in value]
        if isinstance(value, dict):
            return {self.render(k): self.render(v) for k, v in value.items()}
        return value


def redact(text: str, secrets: list[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "***")
    text = re.sub(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1***", text)
    text = JWT.sub("***", text)
    text = re.sub(r'("(?:access_token|refresh_token|token|password|new_password)"\s*:\s*)"[^"]*"', r'\1"***"', text)
    # Python reprs too (e.g. a dict in an error message): 'password': '...'
    return re.sub(r"('(?:access_token|refresh_token|token|password|new_password)'\s*:\s*)'[^']*'", r"\1'***'", text)


# --------------------------------------------------------------------------- paths & matchers


def resolve(data: Any, path: str) -> Any:
    """``a.b.0.c`` into nested dicts/lists; ``items.key=value.c`` is the first item with that value.
    ``$`` is the whole value. Missing -> MISSING."""

    if path in ("$", ""):
        return data
    current = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and re.fullmatch(r"-?\d+", part) and -len(current) <= int(part) < len(current):
            current = current[int(part)]
        elif isinstance(current, list) and "=" in part:
            key, _, wanted = part.partition("=")
            current = next((i for i in current if isinstance(i, dict) and str(i.get(key)) == wanted), MISSING)
        else:
            return MISSING
    return current


TYPES = {
    "str": lambda v: isinstance(v, str),
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "bool": lambda v: isinstance(v, bool),
    "list": lambda v: isinstance(v, list),
    "dict": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
    "uuid": lambda v: isinstance(v, str) and bool(UUID_RE.match(v)),
    "datetime": lambda v: isinstance(v, str) and _is_datetime(v),
}


def _is_datetime(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _is_subset(expected: Any, actual: Any) -> bool:
    if isinstance(expected, dict) and expected and set(expected) <= OPERATORS:
        return not check(expected, actual, "")  # a nested matcher, e.g. {user_id: {type: uuid}}
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(k in actual and _is_subset(v, actual[k]) for k, v in expected.items())
    return expected == actual


OPERATORS = {
    "eq", "ne", "type", "exists", "absent", "contains", "not_contains", "gt", "gte", "lt", "lte",
    "len", "min_len", "max_len", "regex", "one_of", "any_item", "no_item", "subset",
}


def check(expected: Any, actual: Any, where: str) -> list[str]:
    """Compare one value. A dict whose keys are all operators is a matcher; any other value
    must be equal. Returns a list of problems (empty if it matches)."""

    if isinstance(expected, dict) and expected and set(expected) <= OPERATORS:
        problems: list[str] = []
        for op, arg in expected.items():
            problem = _apply(op, arg, actual)
            if problem:
                problems.append(f"{where}: {problem}")
        return problems
    if actual is MISSING:
        return [f"{where}: missing (expected {expected!r})"]
    if expected != actual:
        return [f"{where}: expected {expected!r}, got {actual!r}"]
    return []


def _apply(op: str, arg: Any, actual: Any) -> str | None:  # noqa: C901 - one branch per operator
    if op == "exists":
        return None if (actual is not MISSING) == bool(arg) else ("missing" if arg else f"should be absent, got {actual!r}")
    if op == "absent":
        return None if (actual is MISSING) == bool(arg) else f"should be absent, got {actual!r}"
    if actual is MISSING:
        return f"missing (expected {op} {arg!r})"
    try:
        if op == "eq":
            ok = actual == arg
        elif op == "ne":
            ok = actual != arg
        elif op == "type":
            if arg not in TYPES:
                raise SuiteError(f"Unknown type {arg!r}; use one of {sorted(TYPES)}")
            ok = TYPES[arg](actual)
        elif op == "contains":
            ok = arg in actual if isinstance(actual, (list, str)) else False
        elif op == "not_contains":
            ok = arg not in actual if isinstance(actual, (list, str)) else True
        elif op in ("gt", "gte", "lt", "lte"):
            ok = {"gt": actual > arg, "gte": actual >= arg, "lt": actual < arg, "lte": actual <= arg}[op]
        elif op == "len":
            ok = len(actual) == arg
        elif op == "min_len":
            ok = len(actual) >= arg
        elif op == "max_len":
            ok = len(actual) <= arg
        elif op == "regex":
            ok = isinstance(actual, str) and re.search(arg, actual) is not None
        elif op == "one_of":
            ok = actual in arg
        elif op == "subset":
            ok = _is_subset(arg, actual)
        elif op == "any_item":
            ok = isinstance(actual, list) and any(_is_subset(arg, item) for item in actual)
        elif op == "no_item":
            ok = isinstance(actual, list) and not any(_is_subset(arg, item) for item in actual)
        else:  # pragma: no cover - guarded by OPERATORS
            raise SuiteError(f"Unknown operator {op}")
    except TypeError:
        ok = False
    return None if ok else f"expected {op} {arg!r}, got {_short(actual)}"


def _short(value: Any, limit: int = 300) -> str:
    text = json.dumps(value, default=str) if not isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


# --------------------------------------------------------------------------- results


@dataclass
class StepResult:
    phase: str
    name: str
    outcome: str  # passed | failed | xfailed | xpassed | skipped | error | warning
    duration: float = 0.0
    message: str = ""
    details: str = ""


@dataclass
class SuiteResult:
    name: str
    path: str
    steps: list[StepResult] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return any(s.outcome in ("failed", "error", "xpassed") for s in self.steps)


# --------------------------------------------------------------------------- execution


@dataclass
class Config:
    base_url: str
    variables: dict[str, Any]
    timeout: float = 15.0
    verify_tls: bool = True
    include_tags: set[str] = field(default_factory=set)
    exclude_tags: set[str] = field(default_factory=set)
    # Suites with one of these tags must run: their ``skip_suite_on`` is ignored.
    require_tags: set[str] = field(default_factory=set)
    verbose: bool = False
    # openapi.json to check every response against (None: no contract check); see bbt/contract.py
    contract: Contract | None = None


STEP_KEYS = {"name", "request", "expect", "capture", "retry", "verify", "xfail", "tags", "skip", "skip_suite_on"}
REQUEST_KEYS = {
    "method", "path", "url", "headers", "query", "json", "body", "form", "files", "auth", "timeout", "cookies",
}
FILE_KEYS = {"path", "content_type", "filename"}


def load_suite(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        suite = yaml.safe_load(fh) or {}
    if not isinstance(suite, dict) or "name" not in suite:
        raise SuiteError(f"{path}: a suite needs at least a 'name'")
    unknown = set(suite) - {"name", "description", "tags", "vars", "setup", "tests", "cleanup"}
    if unknown:
        raise SuiteError(f"{path}: unknown top-level keys {sorted(unknown)}")
    for phase in ("setup", "tests", "cleanup"):
        for step in suite.get(phase) or []:
            _validate_step(step, f"{path}:{phase}")
            if "skip_suite_on" in step and phase != "setup":
                raise SuiteError(f"{path}:{phase}: skip_suite_on is for setup steps only")
    return suite


def _validate_step(step: Any, where: str) -> None:
    if not isinstance(step, dict) or "request" not in step:
        raise SuiteError(f"{where}: every step needs a 'request' ({step!r:.80})")
    unknown = set(step) - STEP_KEYS
    if unknown:
        raise SuiteError(f"{where}: step {step.get('name')!r} has unknown keys {sorted(unknown)}")
    unknown = set(step["request"]) - REQUEST_KEYS
    if unknown:
        raise SuiteError(f"{where}: step {step.get('name')!r} request has unknown keys {sorted(unknown)}")
    files = step["request"].get("files")
    if files is not None:
        if not isinstance(files, dict) or not all(isinstance(f, dict) and "path" in f for f in files.values()):
            raise SuiteError(f"{where}: step {step.get('name')!r} files must map field names to {{path: ...}}")
        for spec in files.values():
            if set(spec) - FILE_KEYS:
                raise SuiteError(f"{where}: step {step.get('name')!r} file has unknown keys {sorted(set(spec) - FILE_KEYS)}")
    for sub in step.get("verify") or []:
        _validate_step(sub, f"{where}:{step.get('name')}.verify")


def _response_cookie(response: httpx.Response, name: str) -> str | None:
    """The value a response's Set-Cookie gives ``name`` (attributes such as Secure are ignored,
    so it works against a local http stack too); None if it sets no such cookie."""
    for header in response.headers.get_list("set-cookie"):
        first = header.split(";", 1)[0]
        key, sep, value = first.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip('"')
    return None


def _sent_json(response: httpx.Response) -> Any:
    try:
        return json.loads(response.request.content) if response.request.content else None
    except (ValueError, httpx.RequestNotRead):
        return None


class Runner:
    def __init__(self, config: Config, client: httpx.Client | None = None) -> None:
        self.config = config
        self.client = client or httpx.Client(
            base_url=config.base_url.rstrip("/"), timeout=config.timeout, verify=config.verify_tls
        )
        # Where `files` paths are resolved from: the directory of the suite being run.
        self._suite_dir = Path.cwd()

    # -- public ----------------------------------------------------------------------

    def run_suite(self, path: Path) -> SuiteResult:
        suite = load_suite(path)
        self._suite_dir = path.resolve().parent
        result = SuiteResult(name=suite["name"], path=str(path))
        tags = set(suite.get("tags") or [])
        if not self._selected(tags):
            result.steps.append(StepResult("suite", suite["name"], "skipped", message="deselected by tags"))
            return result

        variables = Variables(self.config.variables)
        for name, value in (suite.get("vars") or {}).items():
            variables.set(name, variables.render(value))

        not_applicable = None
        setup_ok = False
        try:
            setup_ok = self._run_phase(
                "setup", suite.get("setup") or [], variables, result, stop_on_failure=True, suite_tags=tags
            )
        except SuiteNotApplicable as exc:
            not_applicable = str(exc)
        if setup_ok:
            self._run_phase("tests", suite.get("tests") or [], variables, result, suite_tags=tags)
        else:
            for step in suite.get("tests") or []:
                result.steps.append(StepResult("tests", step.get("name", "?"), "skipped", message=not_applicable or "setup failed"))
        self._run_phase("cleanup", suite.get("cleanup") or [], variables, result, cleanup=True)
        return result

    # -- phases and steps ------------------------------------------------------------

    def _selected(self, tags: set[str]) -> bool:
        if self.config.exclude_tags & tags:
            return False
        return not self.config.include_tags or bool(self.config.include_tags & tags)

    def _run_phase(
        self,
        phase: str,
        steps: list[dict[str, Any]],
        variables: Variables,
        result: SuiteResult,
        *,
        stop_on_failure: bool = False,
        cleanup: bool = False,
        suite_tags: set[str] | None = None,
    ) -> bool:
        all_ok = True
        for index, step in enumerate(steps):
            name = step.get("name") or f"{phase} #{index + 1}"
            if phase == "tests" and not self._selected((suite_tags or set()) | set(step.get("tags") or [])):
                result.steps.append(StepResult(phase, name, "skipped", message="deselected by tags"))
                continue
            if step.get("skip"):
                result.steps.append(StepResult(phase, name, "skipped", message=str(step["skip"])))
                continue
            started = time.monotonic()
            try:
                may_skip = not self.config.require_tags & (suite_tags or set())
                details = self._run_step(step, variables, may_skip=may_skip)
                outcome, message = "passed", ""
                if step.get("xfail"):
                    outcome, message = "xpassed", f"expected to fail ({step['xfail']}) but passed: remove xfail"
            except SuiteNotApplicable as exc:
                result.steps.append(StepResult(phase, name, "skipped", message=str(exc)))
                raise
            except ContractFailure as exc:
                details = getattr(exc, "details", "")
                outcome, message = ("warning" if cleanup else "failed"), str(exc)
            except StepFailure as exc:
                details = getattr(exc, "details", "")
                if step.get("xfail"):
                    outcome, message = "xfailed", str(step["xfail"])
                else:
                    outcome, message = ("warning" if cleanup else "failed"), str(exc)
            except SuiteError as exc:
                if cleanup and str(exc).startswith("Undefined variable"):
                    # Cleanup of something an earlier step never created: nothing to do.
                    outcome, message, details = "skipped", "nothing to clean up (" + str(exc) + ")", ""
                else:
                    outcome, message, details = ("warning" if cleanup else "error"), str(exc), ""
            except httpx.HTTPError as exc:
                outcome, message, details = ("warning" if cleanup else "failed"), f"request failed: {exc!r}", ""
            result.steps.append(
                StepResult(
                    phase,
                    name,
                    outcome,
                    duration=time.monotonic() - started,
                    message=redact(message, variables.secrets()),
                    details=redact(details, variables.secrets()),
                )
            )
            if outcome in ("failed", "error"):
                all_ok = False
                if stop_on_failure:
                    break
        return all_ok

    def _run_step(self, step: dict[str, Any], variables: Variables, *, may_skip: bool = False) -> str:
        retry = step.get("retry") or {}
        deadline = time.monotonic() + float(retry.get("timeout", 0))
        interval = float(retry.get("interval", 0.5))
        while True:
            response = self._send(step["request"], variables)
            if may_skip and response.status_code == step.get("skip_suite_on"):
                raise SuiteNotApplicable(f"not available here (status {response.status_code})")
            problems = self._check_response(step.get("expect") or {}, response, variables)
            if not problems or time.monotonic() >= deadline:
                break
            time.sleep(interval)
        contract: list[str] = []
        if self.config.contract is not None:
            # The final answer only (a retried step polls until it's what the step expects).
            # A step that sends `json` also has that body checked when it succeeds; one that
            # sends a raw `body` (often garbage on purpose) only gets the response check.
            contract = self.config.contract.check(
                response, request_json=_sent_json(response), check_request="json" in step["request"]
            )
        details = self._describe(response)
        if contract:
            for name, path in (step.get("capture") or {}).items():
                value = self._extract(response, variables.render(path.lstrip("?")))
                if value is not MISSING:
                    variables.set(name, value)
            failure = ContractFailure("; ".join(contract + (["and expect: " + "; ".join(problems)] if problems else [])))
            failure.details = details  # type: ignore[attr-defined]
            raise failure
        if problems:
            # Keep what can be captured anyway, so cleanup can remove something a failing
            # (e.g. xfail) step created.
            for name, path in (step.get("capture") or {}).items():
                value = self._extract(response, variables.render(path.lstrip("?")))
                if value is not MISSING:
                    variables.set(name, value)
            failure = StepFailure("; ".join(problems))
            failure.details = details  # type: ignore[attr-defined]
            raise failure

        for name, path in (step.get("capture") or {}).items():
            optional = path.startswith("?")
            value = self._extract(response, variables.render(path.lstrip("?")))
            if value is MISSING:
                if optional:
                    continue
                failure = StepFailure(f"capture {name}: nothing at {path!r} (prefix the path with '?' if optional)")
                failure.details = details  # type: ignore[attr-defined]
                raise failure
            variables.set(name, value)

        for sub in step.get("verify") or []:
            try:
                self._run_step(sub, variables)
            except (StepFailure, ContractFailure) as exc:
                wrapped = type(exc)(f"verify {sub.get('name', sub['request'].get('path'))!r}: {exc}")
                wrapped.details = getattr(exc, "details", "")  # type: ignore[attr-defined]
                raise wrapped from exc
        return details if self.config.verbose else ""

    # -- HTTP ------------------------------------------------------------------------

    def _send(self, request: dict[str, Any], variables: Variables) -> httpx.Response:
        req = variables.render(request)
        method = str(req.get("method", "GET")).upper()
        url = req.get("url") or req.get("path")
        if not url:
            raise SuiteError("request needs 'path' (relative to the base URL) or 'url'")
        headers = {str(k): str(v) for k, v in (req.get("headers") or {}).items()}
        if req.get("auth"):
            headers.setdefault("Authorization", f"Bearer {req['auth']}")
        if req.get("cookies"):
            # Explicit, per step: the client keeps no cookie jar (see below).
            headers.setdefault("Cookie", "; ".join(f"{k}={v}" for k, v in req["cookies"].items()))
        kwargs: dict[str, Any] = {"headers": headers, "params": req.get("query")}
        if "json" in req:
            kwargs["json"] = req["json"]
        elif "body" in req:
            kwargs["content"] = req["body"] if isinstance(req["body"], (str, bytes)) else json.dumps(req["body"])
        elif "form" in req or "files" in req:
            if "form" in req:
                kwargs["data"] = req["form"]
            if "files" in req:
                kwargs["files"] = self._files(req["files"])
        if "timeout" in req:
            kwargs["timeout"] = float(req["timeout"])
        try:
            return self.client.request(method, url, **kwargs)
        finally:
            # No cookie jar: a cookie one step received is never sent silently by a later one
            # (capture it with cookies.<name> and send it with request.cookies).
            self.client.cookies.clear()

    def _files(self, files: dict[str, dict[str, Any]]) -> dict[str, tuple[str, bytes, str]]:
        """``{field: {path, content_type?, filename?}}`` -> httpx multipart files. Paths are
        relative to the suite file's directory."""
        result: dict[str, tuple[str, bytes, str]] = {}
        for field_name, spec in files.items():
            file_path = (self._suite_dir / str(spec["path"])).resolve()
            if not file_path.is_file():
                raise SuiteError(f"file for {field_name!r} not found: {spec['path']}")
            result[str(field_name)] = (
                str(spec.get("filename") or file_path.name),
                file_path.read_bytes(),
                str(spec.get("content_type") or "application/octet-stream"),
            )
        return result

    @staticmethod
    def _body(response: httpx.Response) -> Any:
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return response.text

    def _extract(self, response: httpx.Response, path: str) -> Any:
        if path == "status":
            return response.status_code
        if path.startswith("headers."):
            value = response.headers.get(path[len("headers."):])
            return MISSING if value is None else value
        if path.startswith("cookies."):
            value = _response_cookie(response, path[len("cookies."):])
            return MISSING if value is None else value
        if path == "body" or path.startswith("body."):
            return resolve(self._body(response), path[len("body."):] if path != "body" else "$")
        raise SuiteError(f"capture path must start with 'body', 'headers.', 'cookies.' or be 'status': {path!r}")

    def _check_response(self, expect: dict[str, Any], response: httpx.Response, variables: Variables) -> list[str]:
        expect = variables.render(expect)
        problems: list[str] = []
        if "status" in expect:
            wanted = expect["status"]
            ok = response.status_code in wanted if isinstance(wanted, list) else response.status_code == wanted
            if not ok:
                problems.append(f"status: expected {wanted}, got {response.status_code}")
        for name, matcher in (expect.get("headers") or {}).items():
            value = response.headers.get(name)
            problems += check(matcher, MISSING if value is None else value, f"header {name}")
        for name, matcher in (expect.get("cookies") or {}).items():
            value = _response_cookie(response, name)
            problems += check(matcher, MISSING if value is None else value, f"cookie {name}")
        body = self._body(response)
        body_expect = expect.get("body")
        if isinstance(body_expect, dict) and not (body_expect and set(body_expect) <= OPERATORS):
            for path, matcher in body_expect.items():
                problems += check(matcher, resolve(body, str(path)), f"body.{path}")
        elif body_expect is not None:
            problems += check(body_expect, body, "body")
        if "max_ms" in expect:
            elapsed = response.elapsed.total_seconds() * 1000
            if elapsed > float(expect["max_ms"]):
                problems.append(f"took {elapsed:.0f} ms, limit {expect['max_ms']} ms")
        return problems

    @staticmethod
    def _describe(response: httpx.Response) -> str:
        request = response.request
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/"):
            # Streamed by httpx, so not readable here: its size from the header.
            req_body = f"<multipart body, {request.headers.get('content-length', '?')} bytes>"
        else:
            req_body = request.content.decode("utf-8", "replace")[:1000] if request.content else ""
        resp_type = response.headers.get("content-type", "")
        if resp_type.startswith(("image/", "application/octet-stream")):
            resp_body = f"<{resp_type}, {len(response.content)} bytes>"
        else:
            resp_body = response.text[:1500]
        return (
            f"  > {request.method} {request.url}\n"
            + (f"  > {req_body}\n" if req_body else "")
            + f"  < {response.status_code} ({response.elapsed.total_seconds() * 1000:.0f} ms)\n"
            + (f"  < {resp_body}\n" if resp_body else "")
        )
