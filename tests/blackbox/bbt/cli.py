"""Command line: run suites against a base URL with the given credentials.

    python -m bbt --base-url http://localhost:8080 --admin-email ... --admin-password ...

Every option can also come from an environment variable (BBT_BASE_URL, BBT_ADMIN_EMAIL,
BBT_ADMIN_PASSWORD, ...), which keeps passwords out of shell history.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from pathlib import Path
from xml.etree import ElementTree as ET

from bbt.contract import DEFAULT_SPEC, Contract
from bbt.runner import Config, Runner, SuiteError, SuiteResult

SUITES_DIR = Path(__file__).resolve().parent.parent / "suites"
SYMBOLS = {
    "passed": "PASS", "failed": "FAIL", "error": "ERROR", "skipped": "SKIP",
    "xfailed": "XFAIL", "xpassed": "XPASS", "warning": "WARN",
}


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    env = os.environ.get
    p = argparse.ArgumentParser(prog="bbt", description="Black-box tests for the EcoRise API.")
    p.add_argument("--base-url", default=env("BBT_BASE_URL", "http://localhost:8080"),
                   help="Gateway URL (env BBT_BASE_URL; default %(default)s)")
    p.add_argument("--admin-email", default=env("BBT_ADMIN_EMAIL"), help="Super admin email (env BBT_ADMIN_EMAIL)")
    p.add_argument("--admin-password", default=env("BBT_ADMIN_PASSWORD"),
                   help="Super admin password (env BBT_ADMIN_PASSWORD; prefer the env var)")
    p.add_argument("--email-domain", default=env("BBT_EMAIL_DOMAIN", "example.com"),
                   help="Domain for the test users this run registers (default %(default)s)")
    p.add_argument("--var", action="append", default=[], metavar="NAME=VALUE",
                   help="Extra variable for the suites (repeatable)")
    p.add_argument("--suites", default=env("BBT_SUITES", str(SUITES_DIR)),
                   help="Suite file or directory (default: the bundled suites)")
    p.add_argument("-k", "--filter", default=None, help="Only suites whose file name or name contains this")
    p.add_argument("--tags", default=env("BBT_TAGS", ""), help="Only suites/steps with one of these tags (comma-separated)")
    p.add_argument("--skip-tags", default=env("BBT_SKIP_TAGS", ""), help="Leave out suites/steps with these tags")
    p.add_argument("--require-tags", default=env("BBT_REQUIRE_TAGS", ""),
                   help="Suites with these tags must run: fail instead of skipping when the feature is off")
    p.add_argument("--timeout", type=float, default=float(env("BBT_TIMEOUT", "15")), help="Per request, seconds")
    p.add_argument("--insecure", action="store_true", help="Don't verify TLS certificates")
    p.add_argument("--junit", default=env("BBT_JUNIT"), help="Write a JUnit XML report here")
    p.add_argument("-v", "--verbose", action="store_true", help="Show request/response of passing steps too")
    p.add_argument("--list", action="store_true", help="List the suites and their steps, run nothing")
    p.add_argument("--openapi", default=env("BBT_OPENAPI", str(DEFAULT_SPEC)),
                   help="openapi.json to check every response against (env BBT_OPENAPI; default: the gateway's)")
    p.add_argument("--no-contract", action="store_true", default=env("BBT_NO_CONTRACT", "") not in ("", "0"),
                   help="Don't check responses against openapi.json (e.g. an older deployed environment; "
                   "env BBT_NO_CONTRACT=1)")
    return p.parse_args(argv)


def suite_files(target: str, name_filter: str | None) -> list[Path]:
    path = Path(target)
    files = sorted(path.glob("*.y*ml")) if path.is_dir() else [path]
    if name_filter:
        files = [f for f in files if name_filter.lower() in f.name.lower()]
    return files


def build_variables(args: argparse.Namespace) -> dict[str, str]:
    run_id = time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4]
    variables = {
        "base_url": args.base_url.rstrip("/"),
        "run_id": run_id,
        "email_domain": args.email_domain,
        # Meets the default password policy: 12+ chars, upper, lower, digit, symbol.
        "user_password": f"Bbt-{uuid.uuid4().hex[:10]}!9A",
    }
    if args.admin_email:
        variables["admin_email"] = args.admin_email
    if args.admin_password:
        variables["admin_password"] = args.admin_password
    for item in args.var:
        name, sep, value = item.partition("=")
        if not sep:
            raise SystemExit(f"--var needs NAME=VALUE, got {item!r}")
        variables[name] = value
    return variables


def print_suite(result: SuiteResult, verbose: bool) -> None:
    print(f"\n== {result.name}  ({Path(result.path).name})")
    for step in result.steps:
        line = f"  {SYMBOLS[step.outcome]:<5} [{step.phase}] {step.name}"
        if step.duration:
            line += f"  ({step.duration * 1000:.0f} ms)"
        print(line)
        if step.message and step.outcome != "passed":
            print(f"        {step.message}")
        if step.details and (verbose or step.outcome in ("failed", "error", "warning")):
            print(step.details.rstrip())


def write_junit(results: list[SuiteResult], path: str) -> None:
    root = ET.Element("testsuites", name="ecorise-blackbox")
    for result in results:
        tests = [s for s in result.steps if s.phase in ("tests", "setup", "cleanup")]
        suite = ET.SubElement(
            root, "testsuite", name=result.name, tests=str(len(tests)),
            failures=str(sum(s.outcome in ("failed", "xpassed") for s in tests)),
            errors=str(sum(s.outcome == "error" for s in tests)),
            skipped=str(sum(s.outcome in ("skipped", "xfailed") for s in tests)),
        )
        for step in tests:
            case = ET.SubElement(suite, "testcase", classname=result.name, name=f"[{step.phase}] {step.name}",
                                 time=f"{step.duration:.3f}")
            if step.outcome in ("failed", "xpassed"):
                ET.SubElement(case, "failure", message=step.message).text = step.details
            elif step.outcome == "error":
                ET.SubElement(case, "error", message=step.message).text = step.details
            elif step.outcome in ("skipped", "xfailed"):
                ET.SubElement(case, "skipped", message=step.message)
            elif step.outcome == "warning":
                ET.SubElement(case, "system-out").text = f"WARNING: {step.message}\n{step.details}"
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    files = suite_files(args.suites, args.filter)
    if not files:
        print(f"No suites found in {args.suites}", file=sys.stderr)
        return 2

    if args.list:
        from bbt.runner import load_suite  # pylint: disable=import-outside-toplevel

        for f in files:
            suite = load_suite(f)
            print(f"{f.name}: {suite['name']}  tags={suite.get('tags') or []}")
            for phase in ("setup", "tests", "cleanup"):
                for step in suite.get(phase) or []:
                    print(f"    [{phase}] {step.get('name', '?')}")
        return 0

    variables = build_variables(args)
    contract = None
    if not args.no_contract:
        try:
            contract = Contract.load(args.openapi, args.base_url)
        except (OSError, ValueError) as exc:
            print(f"Can't load the OpenAPI spec {args.openapi}: {exc} (or run with --no-contract)", file=sys.stderr)
            return 2
    config = Config(
        base_url=args.base_url,
        variables=variables,
        timeout=args.timeout,
        verify_tls=not args.insecure,
        include_tags={t.strip() for t in args.tags.split(",") if t.strip()},
        exclude_tags={t.strip() for t in args.skip_tags.split(",") if t.strip()},
        require_tags={t.strip() for t in args.require_tags.split(",") if t.strip()},
        verbose=args.verbose,
        contract=contract,
    )
    print(f"EcoRise black-box tests against {config.base_url}  (run id {variables['run_id']})")
    if "admin_email" not in variables or "admin_password" not in variables:
        print("No admin credentials given: suites that need them will fail at setup.")

    runner = Runner(config)
    results: list[SuiteResult] = []
    started = time.monotonic()
    for f in files:
        try:
            result = runner.run_suite(f)
        except SuiteError as exc:
            print(f"\n== {f.name}\n  ERROR invalid suite: {exc}")
            return 2
        results.append(result)
        print_suite(result, args.verbose)

    counts: dict[str, int] = {}
    for result in results:
        for step in result.steps:
            counts[step.outcome] = counts.get(step.outcome, 0) + 1
    summary = ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
    failed = [r.name for r in results if r.failed]
    print(f"\n{summary} in {time.monotonic() - started:.1f}s")
    if contract is not None:
        print(f"Contract: {contract.checked} responses checked against {args.openapi} "
              f"({contract.skipped} not in the spec, skipped)")
    else:
        print("Contract: not checked (--no-contract)")
    if failed:
        print("Failed suites: " + ", ".join(failed))
    if args.junit:
        write_junit(results, args.junit)
        print(f"JUnit report: {args.junit}")
    return 1 if failed else 0
