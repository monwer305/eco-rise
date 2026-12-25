# Coder memory

- Measure memory in the real container (cgroup `memory.current`/`memory.peak`), from many threads
  at once. One-thread VmHWM missed glibc keeping one malloc arena per worker thread (+2.4 GiB
  retained at 40 parallel picture uploads). Fix pattern: dedicated small executor,
  `malloc_trim(0)`, `MALLOC_ARENA_MAX=2`.
- Pillow: `image.reduce()` and `convert()` on a full image make full-size copies; `draft()` before
  `load()` for JPEG; check pixel counts from the header before decoding.
- Upload/delete races: lock the user row (`SELECT ... FOR UPDATE`) around store → commit → sweep,
  and prove it with a concurrent test that fails without the lock.
- Pinned images must pull: `minio/minio` disappeared from Docker Hub (now SeaweedFS
  `chrislusf/seaweedfs`).
- `network_mode: service:<x>` in compose breaks when `<x>` restarts; use a separate container
  that resolves the upstream per request (`resolver 127.0.0.11` + a variable in `proxy_pass`).
- Starlette's multipart parser raises more than `MultiPartException` (e.g.
  `MultipartParseError`): catch parser errors broadly and return 422.
- Pydantic coerces "yes"/1 to bool: use `StrictBool` when the docs promise 422.
- `common/` has no ruff in its dev deps: lint `eco_common` from another service's env.
- oasdiff on openapi.json: placeholder body -> real schema flags `new-required-request-property`
  and `request-body-additional-properties-narrowed` (extra="forbid"); a required query param is
  `new-required-request-parameter`. Run it locally (and `.github/scripts/contract_filter.py`).
- FastAPI docs-only schemas: `responses={..., "default": ...}` stops the auto HTTPValidationError
  422; a route returning `dict` infers a response_model that merges badly: set `response_model=None`.
- Tampering a base64url digest in a test: change the FIRST char. The last char of 16 bytes
  encodes only 2 bits (A/Q/g/w), so `x[:-1] + "A"` equals x a quarter of the time (flaky test).
- Black-box: a dangerous step can be gated: put it in `verify` under a step whose `expect`
  checks the precondition (verify runs only if expect passed), plus a tag to skip it elsewhere.
- oasdiff also flags a new request `maxLength` (`request-property-max-length-set`: enforce in the
  service, document in the description) and swapping `together: A | None` to a subclass model
  (`response-property-any-of-added`: add optional fields to A instead).
- New gateway response fields: make them optional (`default=None`). Required ones break the TS
  object-literal fixtures in packages/api-client and apps/ (`make api-client-check` typecheck).
- Black-box `body:` nested dicts match exactly; use dotted keys (`together.people: 2`) to check
  a few fields of an object.
- Black-box templates have no date math: capture today's UTC day from `GET /v1/community/impact
  ?period=today` (`body.since`); suite `vars` render once per run, a `retry` re-renders the request.
- PR budget: count hand-written lines early (`git diff --numstat` minus openapi.json/schema.ts);
  an endpoint + cache + tests + black-box suite is already ~550. `make api-client-check` takes
  ~10 min here and packages/ui Jest can time out on a busy machine (unrelated flake).
- oasdiff without a local binary: `docker run --rm --name coder-oasdiff -v <dir>:/s <OASDIFF_IMAGE from
  .github/workflows> breaking /s/base.json /s/new.json` (base from `git show origin/develop:...`).
- A fresh worktree has no venv: `make install SERVICE=<svc>` before `make openapi`/`make test`.
- One statement for a parent plus several child lists: `func.jsonb_agg(Table.__table__.table_valued())`
  in correlated scalar subqueries (one row, no cross product), parsed with a pydantic `TypeAdapter`.
- `make api-client-check` reads openapi.json/schema.ts first and then tests for ~10 min: don't run
  `make openapi`/`make api-client` until its generate, typecheck and lint stages are over.
