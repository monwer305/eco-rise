"""Tests for release_gate.py (stdlib unittest, run by the api-contract CI job)."""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import release_gate  # noqa: E402

SHA = "a" * 40


def run(**changes: Any) -> dict[str, Any]:
    return {"id": 7, "event": "push", "head_branch": "develop", "head_sha": SHA,
            "status": "completed", "conclusion": "success", **changes}


def job(**changes: Any) -> dict[str, Any]:
    return {"name": release_gate.BLACKBOX_JOB, "status": "completed", "conclusion": "success",
            **changes}


class ReleaseGateTest(unittest.TestCase):
    def gate(self, runs: list[Any], jobs: list[Any], *, ref: str = "refs/heads/develop",
             total: int | None = None) -> tuple[int, str]:
        self.calls: list[str] = []

        def gh_api(path: str) -> dict[str, Any]:
            self.calls.append(path)
            if "/jobs?" in path:
                return {"total_count": len(jobs) if total is None else total, "jobs": jobs}
            return {"workflow_runs": runs}

        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_REF": ref, "GITHUB_SHA": SHA}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(release_gate, "gh_api", gh_api), \
                contextlib.redirect_stdout(out):
            return release_gate.main(), out.getvalue()

    def test_allows_a_green_push_run_with_a_green_blackbox_job(self) -> None:
        for branch in ("develop", "main"):
            code, out = self.gate([run(head_branch=branch)], [job(), job(name="other")],
                                  ref=f"refs/heads/{branch}")
            self.assertEqual(code, 0, out)

    def test_refuses_other_refs_without_asking_github(self) -> None:
        for ref in ("refs/heads/feature/x", "refs/tags/develop", "refs/pull/1/merge", "develop"):
            self.assertEqual(self.gate([run()], [job()], ref=ref)[0], 1, ref)
            self.assertEqual(self.calls, [])

    def test_refuses_without_a_successful_push_run_for_the_commit(self) -> None:
        cases = {
            "none": [],
            "pull request": [run(event="pull_request")],
            "other commit": [run(head_sha="b" * 40)],
            "other branch": [run(head_branch="main")],
            "running": [run(status="in_progress", conclusion=None)],
            "newest failed": [run(id=8, conclusion="failure"), run()],
            **{c: [run(conclusion=c)] for c in ("failure", "cancelled", "skipped", "neutral")},
        }
        for name, runs in cases.items():
            self.assertEqual(self.gate(runs, [job()])[0], 1, name)

    def test_refuses_unless_the_blackbox_job_itself_succeeded(self) -> None:
        cases = {
            "missing or renamed": [job(name="Black-box")],
            "twice": [job(), job()],
            "running": [job(status="in_progress", conclusion=None)],
            **{c: [job(conclusion=c)] for c in ("skipped", "failure", "cancelled")},
        }
        for name, jobs in cases.items():
            self.assertEqual(self.gate([run()], jobs)[0], 1, name)
        self.assertEqual(self.gate([run()], [job()], total=101)[0], 1, "truncated job list")

    def test_a_failing_gh_is_an_error(self) -> None:
        with mock.patch.object(subprocess, "run",
                               side_effect=subprocess.CalledProcessError(1, "gh")):
            with self.assertRaises(subprocess.CalledProcessError):
                release_gate.gh_api("x")

    def test_ci_yml_still_has_the_blackbox_job_by_that_name(self) -> None:
        ci = Path(__file__).parents[1] / "workflows" / release_gate.WORKFLOW
        self.assertIn(f"    name: {release_gate.BLACKBOX_JOB}\n", ci.read_text())


if __name__ == "__main__":
    unittest.main()
