#!/usr/bin/env python3
"""Release gate (release.yml): may this commit be released?

Yes only if CI's run for the push of exactly this commit to this branch succeeded, and its
black-box job really ran and succeeded. Pull request runs don't count: they may skip that job.
Fails closed: anything missing, unfinished, skipped, renamed or unexpected is a no.

Needs GITHUB_REPOSITORY, GITHUB_REF, GITHUB_SHA, and `gh` with GH_TOKEN (actions: read).
Standard library only; tested by test_release_gate.py.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

BRANCHES = {"refs/heads/develop": "develop", "refs/heads/main": "main"}
WORKFLOW = "ci.yml"
BLACKBOX_JOB = "Black-box API tests (full Docker stack)"  # the job's `name` in ci.yml

Json = dict[str, Any]


def run_problem(runs: Json, branch: str, sha: str) -> tuple[str | None, int]:
    """Why CI's push run for this commit doesn't allow a release (or None), and the run's id."""
    # The query asked for these already; check the answer too.
    matching = [
        run for run in runs["workflow_runs"]
        if run["event"] == "push" and run["head_sha"] == sha and run["head_branch"] == branch
    ]
    if not matching:
        return f"no CI run for a push of {sha} to {branch}", 0
    # A branch can be pushed back to an old commit: the newest run counts.
    run = max(matching, key=lambda item: item["id"])
    if run["status"] != "completed" or run["conclusion"] != "success":
        state = run["conclusion"] or run["status"]
        return f"CI run {run['id']} is '{state}', not 'success'", run["id"]
    return None, run["id"]


def blackbox_problem(jobs: Json) -> str | None:
    """Why the run's black-box job doesn't allow a release, or None."""
    if len(jobs["jobs"]) != jobs["total_count"]:
        return "GitHub didn't return all of the run's jobs"
    matching = [job for job in jobs["jobs"] if job["name"] == BLACKBOX_JOB]
    if len(matching) != 1:
        return f"expected one job named '{BLACKBOX_JOB}', found {len(matching)}"
    job = matching[0]
    if job["status"] != "completed" or job["conclusion"] != "success":
        return f"the black-box job is '{job['conclusion'] or job['status']}', not 'success'"
    return None


def gh_api(path: str) -> Json:
    result = subprocess.run(["gh", "api", path], check=True, stdout=subprocess.PIPE, timeout=60)
    return json.loads(result.stdout)


def main() -> int:
    repo, ref, sha = (os.environ[f"GITHUB_{key}"] for key in ("REPOSITORY", "REF", "SHA"))
    branch = BRANCHES.get(ref)
    if branch is None:
        print(f"::error::Release refused: run it from develop or main, not {ref}")
        return 1
    actions = f"repos/{repo}/actions"
    problem, run_id = run_problem(
        gh_api(f"{actions}/workflows/{WORKFLOW}/runs"
               f"?event=push&branch={branch}&head_sha={sha}&per_page=100"),
        branch, sha,
    )
    if problem is None:
        problem = blackbox_problem(gh_api(f"{actions}/runs/{run_id}/jobs?per_page=100"))
    if problem is not None:
        print(f"::error::Release refused: {problem}")
        return 1
    print(f"Release allowed: CI run {run_id} and its black-box job succeeded for {sha} on {branch}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
