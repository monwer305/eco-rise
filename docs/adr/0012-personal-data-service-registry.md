# 0012. One registry of services holding personal data, and one row per deletion step

- **Status:** Accepted
- **Date:** 2026-12-24

## Context
Account deletion ([ADR 0007](0007-account-deletion.md)) and export are fan-outs over every
service that holds a person's data. Today both are hand-written: auth-service's worker has a
fixed list of (service, URL setting, column) and one `*_done_at` column per step on
`account_deletions` (`activity_done_at`, `leaderboard_done_at`, `avatar_done_at`); the gateway's
`GET /v1/me/export` makes three hand-written calls. [ADR 0011](0011-service-boundaries-and-split-triggers.md)
adds services with personal data (notification in Phase 4, assistant in Phase 6) and renames
leaderboard to community, and its gateway rule 6 says a fan-out over "every service" comes from
one list. Each new service would otherwise mean a migration in auth, worker code, gateway code,
and a chance to forget one of them.

## Decision
- **The registry** is a constant in `eco_common/personal_data.py`, `PERSONAL_DATA_SERVICES`, a
  tuple of frozen dataclasses:

  | Field | Meaning | activity | leaderboard | auth |
  | --- | --- | --- | --- | --- |
  | `step` | stable id: step name, metric label, never renamed | `activity` | `leaderboard` | `auth` |
  | `url_setting` | the caller's setting with the base URL | `ACTIVITY_SERVICE_URL` | `LEADERBOARD_SERVICE_URL` | `AUTH_SERVICE_URL` |
  | `export_path` | `GET`, caller's bearer token, own data only | `/activities/my/export` | `/leaderboard/me/export` | `/users/me/export` |
  | `export_key` | key in the `/v1/me/export` document | `activities` | `community` | `profile` |
  | `deletes` | serves `DELETE /internal/users/{id}` | yes | yes | no (deletes in the request) |
  | `after` | steps that must be done first | none | `activity` | none |

  It is code, not configuration: which services hold personal data is a reviewed decision, the
  same in every environment, and a `config.yml` entry missing in one environment would silently
  skip a deletion. Only the URLs are configuration (both callers already name them
  `<SERVICE>_SERVICE_URL`). Adding a service with personal data = one entry plus its
  `GET .../me/export` and `DELETE /internal/users/{id}`, before it ships (ADR 0011).
  The profile-picture step stays auth-local (`AUTH_LOCAL_STEPS = ("avatar",)`): it is auth's own store.
- **Steps table** (auth-service), replacing the per-step columns:
  `account_deletion_steps (user_id uuid REFERENCES account_deletions ON DELETE CASCADE, step
  text, done_at timestamptz NULL, attempts int NOT NULL DEFAULT 0, last_error text NULL,
  last_attempt_at timestamptz NULL, PRIMARY KEY (user_id, step))`. The parent row keeps
  `requested_at`, `next_attempt_at` (backoff), `attempts` and `last_error` (latest failure) and
  stays the unit that is claimed (`FOR UPDATE SKIP LOCKED`, one at a time, as today).
  - `delete_account` inserts one step per registry entry with `deletes`, plus `avatar` (done at
    once when there is no picture and no storage, as today).
  - **Reconcile on claim:** the worker inserts any registered step missing for the claimed row
    (`ON CONFLICT DO NOTHING`). A row is finished when every *registered* step is done; it is
    then deleted and its steps cascade.
  - A step runs when it is not done and every step in its `after` is done; independent steps
    run even if another failed. Any failure moves the row's `next_attempt_at` (same capped
    backoff) and records `attempts`/`last_error` on the step. Only 2xx is done: 404 (endpoint
    missing) and 401/403 (wrong secret) are failures, never "nothing to delete".
- **Registry changes while deletions are pending:**
  - *Added:* reconcile gives pending deletions the new step; the endpoint is idempotent and
    answers 204 when it has nothing. Finished deletions are not revisited: a new service can't
    hold data of an account deleted before it existed, unless data is copied into it from
    another service, and such a copy must skip ids already deleted there (leaderboard's
    `deleted_users`).
  - *Removed:* step rows whose name is no longer registered are ignored for completion. An entry
    may be removed only when its data is gone everywhere (database dropped); a rename or merge
    keeps the `step` id (leaderboard to community stays `leaderboard`), so a rolling deploy
    can't finish a deletion with a step skipped.
- **Migration, without editing merged migrations:** `V9` creates the table and backfills one
  row per existing deletion and step, `done_at` from the old column. Until the columns are
  dropped the code also writes the old column of the three existing steps and, on reconcile,
  takes `done_at` from it, so an old replica during a rolling deploy, or a rollback, loses
  nothing. A later migration re-runs the backfill (`ON CONFLICT DO NOTHING`), then drops
  `activity_done_at`, `leaderboard_done_at`, `avatar_done_at`.
  A new service with personal data may only be added to `PERSONAL_DATA_SERVICES` once every
  auth-service replica runs the registry version (after that migration, always): an older
  replica knows only the three columns and would finish a deletion without asking the new
  service.
- **Export:** the gateway loops over `PERSONAL_DATA_SERVICES`, maps `step` to its existing
  client, calls `export_path` with the caller's token, puts each answer under `export_key`.
  Still complete or nothing (503 `export_unavailable`), 401 passed through, same response
  shape, so `openapi.json` doesn't change. The gateway still owns no data: the list is shared
  policy, each part is served by the service that owns it.
- **Conformance tests** (each service, no network, no cross-service imports):
  - every registry entry's service, found by `step`, exposes `GET export_path` and, if
    `deletes`, `DELETE /internal/users/{user_id}` guarded by the internal secret;
  - each service declares its personal-data tables (`PERSONAL_DATA_TABLES`: table to `delete`,
    `anonymise`, or `keep: <reason>`); a test reads the Flyway-built schema and fails on any
    table with a uuid column named `user_id`, `*_user_id`, `principal_id`, `created_by` or
    `updated_by` that isn't declared; then seeds each declared table for one person, calls the
    internal delete, and checks no `delete`/`anonymise` table still holds the id;
  - auth: the steps `delete_account` writes equal the registry's deleting entries plus
    `AUTH_LOCAL_STEPS`; gateway: every `export_key` is a field of its `Export` schema.
- **Monitoring:** `AccountDeletionsStuck` stays as is; a gauge
  `ecorise_account_deletion_steps_pending{step}` (label values from the registry, bounded; no
  user ids) lets the alert's runbook name the step. `ATTEMPTS` keeps its `service` label,
  filled from `step`.
- **Privacy:** the steps hold the bare (unlinked) id, step names, times and an error of the form
  `<Type>: <service> answered <status>`, at most 500 characters, never a response body. They are
  deleted with the row when every step is done, so retention is "until the deletion finishes",
  watched by the alert. After that auth keeps only the audit events with id, email, IP and user
  agent cleared, indefinitely (ADR 0007). Logs carry `user_id` and `step` only.

## Alternatives considered
- **A list in each service's `config.yml`:** can differ per environment; a missing entry
  deletes less with no error.
- **The gateway asks auth for the list at runtime:** a runtime dependency for static policy.
- **Service discovery (each service announces itself):** a service that fails to announce is
  silently skipped, the opposite of what deletion needs.
- **Keep one column per step:** a migration in auth for every new service, and no per-step
  error or attempt count.

## Consequences
- A new service with personal data touches eco_common (one entry), its own endpoints and
  `PERSONAL_DATA_TABLES`, and the gateway's `Export` schema (an additive `openapi.json` change);
  no auth migration, no worker or gateway code.
- eco_common changes now affect deletion and export in two services: run both test suites.
- The activity tombstone for known issues #11 and #35 is separate; it doesn't change the registry.
