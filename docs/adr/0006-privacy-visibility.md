# 0006. Keep each person's visibility in auth-service; ask for it when showing rankings

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Phase 1 adds privacy settings (`docs/product.md`: private by default). A person is either
**anonymous** (counted in every shared number, never named) or **public** (may be shown by
display name). "Visible to my groups" waits for groups (Phase 4).

The only place people are listed today is the leaderboards, which used to show every user's id.
Leaderboard-service has the scores; auth-service has the people (display names, the setting).

Options: copy each person's setting into leaderboard-service with an event (needs an outbox in
auth-service, and a missed event could leave someone visible after they went anonymous), or have
leaderboard-service ask auth-service, per page, who on it is public.

## Decision
- `users.visibility` in auth-service (`eco_common.enums.Visibility`), default `anonymous` for
  everyone, existing users included. People change it with `PATCH /users/me`.
- auth-service serves `GET /internal/users/profiles?ids=...` (`X-Internal-Secret`, at most 200
  ids): the display names of only those who are public and active.
- leaderboard-service asks for the people on each board page after its own cache
  (`app/services/profiles.py`), caching answers in-process for `PROFILE_CACHE_SECONDS` (30 s).
  Public people get `user_id` and `display_name`; everyone else `user_id: null`,
  `anonymous: true`. Ranks and totals don't change: anonymous people are still counted.
- Failure is private: if auth-service is down, slow (`PROFILE_LOOKUP_TIMEOUT_SECONDS`, 1 s) or
  not configured, everyone on the page is shown anonymously, and that answer isn't cached.

## Consequences
- Going anonymous takes effect within 30 s, with no event to lose.
- Board responses change shape: `user_id` may be null, and `anonymous` and `display_name` are
  new. The boards are read-only and the apps don't exist yet, so this ships as `/v1`.
- auth-service now needs `INTERNAL_SECRET` (the same value as the other services) and
  leaderboard-service `AUTH_SERVICE_URL`.
- A page view makes one extra internal call when the cache is cold. Fine at this size; if it
  isn't, the setting can be copied into leaderboard-service with an outbox later.
- Groups (Phase 4) add a third value; the internal endpoint will then need to know the viewer.
  **Amendment proposed by [ADR 0013](0013-circles-and-shared-challenges.md):** no third value.
  Being named in a circle is consent given per circle on joining; `visibility` stays anonymous or
  public and governs everything outside circles.
