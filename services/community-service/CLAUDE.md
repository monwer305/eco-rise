# community-service — agent notes

Point aggregation and rankings. Read the root `CLAUDE.md` first. Design rationale: `DESIGN.md`.

- Entry point: `app/main.py`; routers are assembled in `app/api/__init__.py`:
  `/health`, `/leaderboard/*` (public + `/me`), `/community/*` (public shared counters),
  `/internal/*` (service-to-service), `/admin/*`.
- Token verification is local: `app/core/security.py` checks RS256 tokens against
  `AUTH_PUBLIC_KEY_PATH` (`keys/public.pem`, a copy of auth-service's public key).
- Shared "together" counters: `app/services/community.py` (ADR 0005), updated by
  `record_score_event()` for new events only. Cheers (`activity_daily_cheers`, one per person
  per activity per UTC day) live there too and appear as `cheers` in every together view.
- Community goal: `app/services/goals.py` (`/community/goal`, `/admin/community/goals`); progress
  comes from `community.metric_total()` on read, never stored; periods never overlap (EXCLUDE).
- Circles (ADR 0013): `app/circles/`, the only code that touches `circles` and `circle_members`;
  other modules call its functions (`user_data.py`: `export_person`, `remove_person`). Its member routes are only
  added in `app/main.py` when `CIRCLES_ENABLED` is on; the `/admin/circles` routes and the open-reports count are
  always on. Export and deletion must never check the flag.
- Score logic: `app/services/leaderboard.py`. Redis cache: `app/cache.py` (optional, `REDIS_URL`).
- RabbitMQ consumer for `activity.logged` v1 and the legacy flat `activity.completed`
  (ADR 0010 step 1; queue bound to both keys, arguments unchanged: known issue #6): `app/workers/rabbitmq.py`, started at app startup
  when `RABBITMQ_URL` is set. `_run_consumer()` retries every failure (the first connection
  included) with a growing delay; `/health` reports its state (`consumer`), without failing.
- Async SQLAlchemy; models in `app/models.py`, schemas in `app/schemas.py`. Migrations: `db/migrations/` (Flyway).

## Rules specific to this service
- Bearer tokens must be `type: access` (`app/core/security.py`); refresh, reset and verification
  tokens are signed with the same key and must keep being refused.
- `/internal/leaderboard/update` and `/internal/users/{id}` must keep checking `X-Internal-Secret`
  against `INTERNAL_SECRET`.
- Account deletion and export (ADR 0007, `app/services/user_data.py`): every table holding a
  person's id must be covered by `GET /leaderboard/me/export` and `DELETE /internal/users/{id}`.
  A new table or column with a person's id must be declared in `PERSONAL_DATA_TABLES`
  (`app/personal_data.py`), with a seed in `tests/test_personal_data_tables.py` (ADR 0012).
  `score_events`, `activity_daily_people` and snapshot entries are unlinked (one random stand-in
  id per deleted account), never deleted, so "N people did this" doesn't change and event ids
  still dedupe; totals are never touched; scores and cheers are deleted. The tombstone
  (`deleted_users`) must keep being checked, under `lock_user()`, by every write for a person
  (`record_score_event`, cheers): a deleted person must never come back.
- Names in circles come from `app/circles/names.py`, never `profiles.py` (or the reverse): it knows
  people who aren't public. Look names up before taking a lock; never log ids or names.
- Circle changes lock the person (`lock_user`), then the circle rows by id (`lock_circle`), and
  re-read the membership under that lock. Anything that changes who is in a circle calls
  `member_count_changed()`. `user_id` never appears in a circle response: `circle_members.id` does.
- Score updates must be safe to replay and safe under concurrency. Every update goes through
  `record_score_event()`: it inserts into `score_events` (`event_id` PK, `ON CONFLICT DO NOTHING`)
  and upserts `user_scores` in one statement. Never read-modify-write totals in Python.
- Leaderboard entries name and picture only public people (`app/services/profiles.py`, ADR 0006/0009):
  add names and `avatar_url` after the board cache, and on any lookup failure show everyone
  anonymously, never the other way round.
- Community endpoints expose people only as counts: never list who did something or who cheered.
- Community amounts need `COMMUNITY_MIN_PEOPLE` people behind them (ADR 0016, `app/services/small_groups.py`), and
  must not follow from others shown: a new route or field with logs or impact applies it, sort order included.
- `monthly_points` only counts for `monthly_period`; anything reading the monthly board must
  filter on the current period (see `_query_leaderboard`).
- The consumer retries a message once, then dead-letters it. Don't requeue forever.
- Redis is a cache only: every read path must work with `REDIS_URL` unset.
- Tests use `tests/test_config.yml`, `tests/test_public.pem`, the Postgres test database, and set
  `INTERNAL_SECRET` in `tests/conftest.py`. Run `make test SERVICE=community-service` from the repo root.
