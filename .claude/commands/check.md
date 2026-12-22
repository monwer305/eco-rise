---
description: Lint and test one service (or every service changed on this branch)
argument-hint: "[service-name]"
---

Verify the code before calling a change done.

1. Service to check: `$ARGUMENTS`. If it's empty, work out which services changed with
   `git diff --name-only develop...HEAD` plus `git status --short`, and check each one under `services/`.
   If `services/common/` changed, check all four services.
2. For each service, from `services/<name>/`, run:
   - `poetry run ruff check app`
   - `poetry run pylint app --errors-only`
   - `poetry run pytest -q`
3. Report a short table: service, lint result, test result (passed/failed counts).
   For failures, show the relevant output lines and say whether this branch caused them.
   Don't fix anything unless asked.
