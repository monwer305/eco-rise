---
name: contract-testing
description: How to QA gateway openapi.json / contract changes: develop-vs-branch diff, 502/504 via fake upstream, TS client traps
metadata:
  type: feedback
---

Techniques that worked for the openapi-schemas round (2026-12-23):

- Behaviour diff: `git archive develop services | tar -x` into scratch, build the gateway image as
  `qa-gateway-develop` on `eco-rise_default` (same env as compose), send each request to both and
  compare status + normalized body (uuid/ts/jwt stripped) + headers.
- 502/504 without touching real services: a `qa-fake` container (gateway image, python http.server
  returning 500 on :8000, a listen-never-answer socket on :8001) plus a `qa-gateway-branch`
  pointing ACTIVITY/LEADERBOARD URLs at it. 504 takes REQUEST_TIMEOUT_SECONDS (10 s).
- Validate with `bbt.contract.Contract` (sys.path to tests/blackbox, run with its poetry env);
  pass `check_request=True` to catch request schemas stricter than reality.
- Shape to look for first: a request schema marking a field required that the service accepts
  without it in some mode (cookie-mode refresh/logout accept `{}`), and CI exemptions that justify
  themselves with "the service always required it".
- openapi-typescript 7 default `defaultNonNullable: true` makes `default: null` request fields
  required in TS; packages/api-client passes false. Always type-check a usage file with tsc.

**Why:** these found the only real findings of the round; suites alone passed 229/229.
**How to apply:** any task touching openapi.json, the contract checker or the API client.
