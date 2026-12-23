# QA memory

- Rate limits are per user: use a separate throwaway user for each parallel request in load tests.
- Memory: sample cgroup `memory.current` every 50 ms during the run and read `memory.peak`;
  report peak and 20 s / 60 s after. Retention after load matters as much as the peak.
- Races: run 2-way and 4-way several times (6/6 failures found the upload race; 1 run would have
  been luck).
- Port probes: try every port `netstat -ltn` shows inside the container, not a fixed list (a
  fixed list missed 18333/8181/9101 once).
- Restart tests: stop/start, `restart`, `--force-recreate`, kill the process inside, and
  `docker kill` (Docker treats that as a manual stop; it needs `docker compose start`).
- Black-box `media` steps need host port 8333 reachable; skip with `--skip-tags media` elsewhere.
- Account deletion's outbox row is removed when done; poll storage/DB for the effect instead.
- [Contract testing](contract-testing.md) — develop-vs-branch diff, fake upstream for 502/504, request-schema-stricter-than-reality, TS defaultNonNullable trap
- Scratch files (ids, payloads, scripts) go only in the scratchpad, never under the repo: a stray `services/api-gateway/f_acts.json` blocked a merge (PR #22).
- [App web testing](app-web-testing.md) — Playwright-in-docker setup for apps/client, outage/lost-answer tricks, bug shapes found
