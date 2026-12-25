# Black-box API tests

End-to-end checks of a running EcoRise system, from the outside: every request goes to one
base URL (the gateway, or nginx's `/api`), exactly as a client would send it. No access to
code, databases or internal ports. Point it at the local Docker stack, minikube, staging or,
with the read-only tags, production.

Test cases are YAML files in `suites/`, much like a Postman collection: each step is a
request (method, path, headers, body) and what the response must look like.

## Running

```bash
make stack-up                       # or any other running environment
make blackbox                       # all suites against http://localhost:8080, dev super admin
make blackbox ARGS="-k auth -v"     # one suite, showing every request/response
make blackbox ARGS="--tags smoke"   # quick, read-only checks
```

Against another environment (credentials from the environment, never on the command line):

```bash
export BBT_BASE_URL=https://staging.example.org/api
export BBT_ADMIN_EMAIL=admin@example.org
read -rs BBT_ADMIN_PASSWORD && export BBT_ADMIN_PASSWORD
make blackbox ARGS="--junit report.xml"
# where there is more than one super admin (anything but a fresh stack or cluster):
make blackbox ARGS="--junit report.xml --skip-tags single-super-admin"
```

The `single-super-admin` step checks that the admin is the environment's only super admin
before trying to demote or delete them (both must be refused). With several super admins that
check fails red, safely (nothing is tried), so skip the tag there. The local stack, minikube
(`make k8s-blackbox`) and CI start with only the bootstrapped super admin and run it.

Or directly: `cd tests/blackbox && poetry run python -m bbt --help`.

| Option | Env | |
| --- | --- | --- |
| `--base-url` | `BBT_BASE_URL` | gateway URL (default `http://localhost:8080`) |
| `--admin-email`, `--admin-password` | `BBT_ADMIN_EMAIL`, `BBT_ADMIN_PASSWORD` | a `super_admin` account |
| `--email-domain` | `BBT_EMAIL_DOMAIN` | domain of the test users a run registers (default `example.com`) |
| `-k TEXT` | | only suites whose file name contains TEXT |
| `--tags`, `--skip-tags` | `BBT_TAGS`, `BBT_SKIP_TAGS` | select suites/steps by tag |
| `--require-tags` | `BBT_REQUIRE_TAGS` | suites with these tags must run: where `skip_suite_on` would skip them, they fail (CI: `circles`) |
| `--var NAME=VALUE` | | extra variables for the suites |
| `--junit FILE` | `BBT_JUNIT` | JUnit XML report (CI uploads it) |
| `--timeout`, `--insecure`, `-v`, `--list` | | per-request timeout, skip TLS checks, verbose, list steps |
| `--openapi FILE` | `BBT_OPENAPI` | the spec for the contract check (default: `services/api-gateway/openapi.json` of this checkout) |
| `--no-contract` | `BBT_NO_CONTRACT=1` | skip the contract check (e.g. an environment running an older gateway) |

Exit code: 0 when nothing failed, 1 when a test failed, 2 for an invalid suite or an unreadable spec.

### Contract check

The gateway's `openapi.json` is written by hand from the services' code
(`services/api-gateway/app/api/schemas`), so it can drift from what they really return. Every
step's response is checked against it (`bbt/contract.py`), on top of the step's own `expect`:

- the request is matched to its operation by method and path template (fixed paths before
  `{id}` ones; a `--base-url` path prefix such as `/api` is stripped). Paths not in the spec
  (`/openapi.json`, `/v1/internal/...`) and other hosts (picture URLs) are skipped;
- the status must be documented for the operation, or the operation has a `default`;
- a JSON body must validate against that status's schema (JSON Schema 2020-12, formats such as
  `uuid` and `date` checked), with objects **closed**: where the spec doesn't say
  `additionalProperties`, an undocumented field fails the step. (The spec itself stays open, so
  clients tolerate new fields.) A status documented without a body (204) must have none;
- for a 2xx answer to a step that sent `json`, the request body must validate against the
  documented request schema (objects open). Steps that send a raw `body`, usually garbage on
  purpose, only get the response check.

A failure names the operation, status and field: `contract POST /v1/auth/register 201 response:
at $: undocumented field(s) ['nickname']`. Fix the schema in
`app/api/schemas` (or, if the service is wrong, `docs/known-issues.md`), then `make openapi`.
The run ends with `Contract: N responses checked`. Only the final answer of a `retry` step is
checked; `verify` sub-steps are checked too. A contract failure fails the step even when it is
`xfail` (a known bug in the behaviour doesn't excuse a drifted spec). Messages name the field and
the rule, never the value (bodies carry tokens and passwords); formats include `date-time` and
`uri` (`jsonschema[format-nongpl]`).

### What runs where

| Tag | Suites | Writes data? |
| --- | --- | --- |
| `smoke`, `readonly` | health and gateway boundaries, public leaderboards | no: safe anywhere |
| `auth` | registration, login, refresh rotation, profile, password change/reset | registers 1 user |
| `security` | anonymous / user / admin access to every protected route, role changes, the last super admin (409) | registers 1 user, changes its role and back |
| `single-super-admin` | the only super admin can't be demoted or deleted: tried only after checking the admin is the only one (else the step fails before trying); skip it where there are several | no (both refused) |
| `activities` | catalogue create/read/update/deactivate/delete, invalid activities | creates and deletes activities |
| `favourites` | favourite activities: order, limits, unknown/paused activities, export | 1 user, 3 activities (deactivated afterwards) |
| `scoring`, `leaderboard` | every scoring rule, submission validation, points reaching stats, leaderboards and `/me/summary` | 1 user, 4 activities (deactivated afterwards), submissions, points |
| `rate-limit` | forgot-password limit and `Retry-After` | uses one throwaway email |
| `goal` | community goal: set for today by the super admin, shown to everyone, a log's `goal_contribution`, overlap 409, a user's 403; then moved to a random day in 1000-1999 (goals can't be deleted) | 1 user, 1 activity (deactivated), 1 goal (parked in the past); needs no goal covering today |
| `circles` | circles: create, invite, preview, join, remove, block, report, start and cancel a challenge, hand over, close; skipped where they are switched off (`CIRCLES_ENABLED`) | 3 users, 1 activity (retired), 2 circles (closed afterwards), 1 report (handled) |
| `account`, `privacy` | data export, account deletion with password re-confirm, the person's data gone from every service while shared counts stay | 1 user (deletes itself), 1 activity (deactivated) |

A password reset link arrives only by email, which the suites can't read, so "a link works
once" is covered by auth-service's tests, not here.

Each run uses a unique `run_id`, so runs never collide. Most suites' users, submissions and points stay
(only `80_account` deletes its user); test users are named `bbt.*.<run_id>@<email-domain>`.
Don't run the writing suites against production.

## Writing suites

```yaml
name: Activity lifecycle            # required
description: what and why
tags: [activities]                  # for --tags / --skip-tags
vars:                               # suite variables, can use other variables
  title: "BBT {{run_id}} Plant trees"

setup:     # runs first; a failing step stops the suite (cleanup still runs)
  - name: admin logs in
    request: {method: POST, path: /auth/login, json: {email: "{{admin_email}}", password: "{{admin_password}}"}}
    expect: {status: 200}
    capture: {admin_token: body.access_token}

tests:     # a failing step is reported, the next one still runs
  - name: create
    request:
      method: POST
      path: /activities/
      auth: "{{admin_token}}"          # shortcut for Authorization: Bearer ...
      headers: {X-Request-ID: "bbt-{{run_id}}"}
      query: {limit: 10}
      json: {title: "{{title}}", category: OTHER, points: 10}
    expect:
      status: 201                      # or a list: [200, 201]
      headers: {X-Request-ID: {exists: true}}
      cookies: {session: {absent: true}}  # by name, the value of the response's Set-Cookie
      body:                            # path -> value or matcher
        id: {type: uuid}
        title: "{{title}}"
      max_ms: 2000                     # response time limit
    capture: {activity_id: body.id}    # later steps use {{activity_id}}
    verify:                            # follow-up requests that check the effect
      - name: readable
        request: {method: GET, path: "/activities/{{activity_id}}"}
        expect: {status: 200}

  - name: points arrive asynchronously
    request: {method: GET, path: /leaderboard/me, auth: "{{user_token}}"}
    retry: {timeout: 30, interval: 0.5}   # poll until expect passes
    expect: {body: {total_points: 60}}

  - name: known bug
    xfail: "link or reason"             # expected to fail; reported XPASS once it passes
    request: {method: POST, path: /activities/, json: {points: -5}}
    expect: {status: 422}

cleanup:   # always runs; failures are warnings, never fail the run
  - name: delete it
    request: {method: DELETE, path: "/activities/{{activity_id}}", auth: "{{admin_token}}"}
    expect: {status: [204, 404]}
```

**Request:** `method` (default GET), `path` (relative to the base URL) or `url` (absolute),
`headers`, `query`, `auth`, `cookies` (`{name: value}`, sent as a `Cookie` header), and one of
`json`, `body` (raw string), `form` and/or `files`; `timeout`. `files` sends a multipart upload:
`files: {file: {path: ../fixtures/avatar.png, content_type: image/png, filename: me.png}}` (path
relative to the suite file; `content_type` defaults to `application/octet-stream`, `filename` to the
file's name); it can be combined with `form` fields. Fixtures live in `fixtures/`. Binary request
and response bodies are summarised (type, size) in reports, never dumped. The runner keeps no cookie jar: a cookie a
response sets is only sent again if a later step captures and sends it explicitly.

**Variables:** `{{name}}` anywhere in a request or expectation. A value that is exactly one
placeholder keeps its type (`"{{points}}"` stays a number). Built-ins: `run_id`, `base_url`,
`admin_email`, `admin_password`, `user_password` (a fresh password meeting the policy),
`email_domain`, `{{uuid()}}`, `{{now()}}`, `{{past_day()}}` (a random day in 1000-1999: somewhere
to park dated test data, such as a community goal, where later runs won't meet it). Variables named like `*password*`, `*token*`,
`*secret*` are never printed, and Bearer tokens and password fields are masked in all output.

**Capture:** `body` / `body.<path>`, `headers.<name>`, `cookies.<name>` (the value a
`Set-Cookie` gives it, whatever its attributes, so it works on http too), `status`. Prefix the path with `?` to make
it optional (`"?body.id"`): useful to remember something a rejected request might still have
created, so cleanup can remove it. A cleanup step that uses a variable no step captured is
skipped.

**Optional features:** a setup step with `skip_suite_on: 404` skips the whole suite when its answer
has that status (cleanup still runs). `--require-tags` turns that into a failure.

**Paths:** dotted, with list indexes: `results.0.rank`, `results.-1`, or the first item with a
value: `items.circle_id={{circle_id}}.id`; `$` is the whole body
(`body: {$: {len: 2}}` for a list response).

**Matchers** (a dict whose keys are all matchers; anything else must be equal):

| Matcher | |
| --- | --- |
| `type` | `str`, `int`, `number`, `bool`, `list`, `dict`, `null`, `uuid`, `datetime` |
| `exists`, `absent` | the path is there / isn't |
| `eq`, `ne`, `one_of` | equality, inequality, one of a list |
| `gt`, `gte`, `lt`, `lte` | comparisons |
| `len`, `min_len`, `max_len` | length of a list or string |
| `contains`, `not_contains` | item in a list, substring in a string |
| `regex` | the string matches |
| `subset` | every key given has that value (nested) |
| `any_item`, `no_item` | some / no item of a list is a `subset` match |

Matchers combine: `{type: int, gte: 1}`.

## Layout

```
bbt/runner.py   suite loading, templating, HTTP, matchers, phases
bbt/cli.py      options, console report, JUnit XML
bbt/contract.py the contract check against openapi.json
suites/         the test cases, run in file-name order
fixtures/       files the suites upload (`files:`)
tests/          unit tests of the runner (make blackbox-test)
```

CI (`.github/workflows/ci.yml`, job `blackbox`) starts the full Docker stack, runs every suite
and uploads the JUnit report.
