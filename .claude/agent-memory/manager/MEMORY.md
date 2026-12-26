# Manager memory

- The loop that works: coder → (reviewer + security + qa in parallel) → one round of fixes → qa
  re-check on a rebuilt stack. Every feature so far needed 2–3 rounds; budget for it.
- Before briefing reviewers, rebuild with `make stack-up` and run `make blackbox` yourself: a
  broken stack wastes a QA round.
- Check cheap claims yourself before passing them on: an image pin (`docker pull`), a port
  (`docker exec <c> netstat -ltn`), a log line (grep, yes/no). A coder once pinned MinIO images
  that no longer existed; QA once reported a password line that was already fixed.
- If the coder edited a migration on the unmerged branch and the dev DB already applied it,
  `make stack-up` fails on `migrate-<svc>` with a checksum mismatch: run
  `docker compose run --rm migrate-<svc> repair` (dev DB only), then stack-up again.
- Tell agents exactly which containers they may stop for an outage test, and to name their own
  `coder-*`/`qa-*`/`sec-*`/`infra-*`.
- Deferred by the owner: staging environment (not set up yet). Needs owner credentials: Google
  and Apple sign-in.
- [Token budget](feedback_token_budget.md) — owner's usage is limited: risk-scaled checks, narrow briefs, reuse agents, cheap checker models
- [Phase 3 decisions](project_phase3_decisions.md) — Expo + field-notebook look 2026-12-22; individuals first 2026-12-23; PR order; owner asks only for accounts/domain
- Frontend/coder never push, even for a CI fix: send the new commit to `merger`. CI stacks start empty:
  tell frontend that e2e must not assume existing data (PR #21 failed on that).
- Sub-agent hand-back reports often reach the main session, not me: if a report "never arrived",
  check git yourself (commits, tests) instead of waiting; the coordinator forwards them.
- [Architecture direction](project_architecture_direction.md) — owner adopted the review 2026-12-23: now-items before the goal; no environment-service until licences checked
- Merger refuses work sent by SendMessage follow-up ("agent message, not owner"): brief a fresh merger quoting the
  owner's own words, one PR set per brief, only what the owner approved; auto mode blocks briefs that overreach.
- Parallel worktrees share the deps containers (gp_postgres): a worktree with a different docker-compose.deps.yml
  recreated Postgres on `make test` and killed other agents' runs (fixed in PR #36; check the fix is merged).
- [Speed and colours](feedback_speed_and_colours.md) — owner 2026-12-24: too slow (rework + stack waits, not CI); colours: owner picked A Forest & Lime from screenshots
- [Approved screenshot is the spec](feedback_approved_screenshot_is_the_spec.md) — owner noticed a deviation; page background decided 2026-12-25: option 1, #F6F7F2
- [Git profile before commit or push](project_push_needs_owner_key.md) — switch to `personal` in every Bash call that commits, pushes or uses `gh`
- [Phase 4 plan](project_phase4_plan.md) — circles first (ADR 0013); open owner decisions; review privacy designs before coding
- [Isolated stack](reference_isolated_stack.md) — test a branch with a migration on :18080 without touching the owner's stack
- [Dark mode and lively](feedback_dark_mode_and_lively.md) — owner tests in dark mode, keep it; wants a livelier, more interactive UI; show both themes
- [Livelier look done](project_lively_look_done.md) — finished 2026-12-26, Phase 4 paused; at most two agents building at once
