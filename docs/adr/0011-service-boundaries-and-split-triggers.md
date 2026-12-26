# 0011. At most seven services by Phase 6; split only on a named trigger

- **Status:** Accepted
- **Date:** 2026-12-23

## Context
EcoRise has three services and a gateway (ADR 0002). The roadmap adds circles, challenges, local
view, streaks, notifications and a weekly story (Phase 4), organisations (Phase 5) and AI
(Phase 6), and the owner wants environment data from outside sources. The team is small and works
through an agent team. Every deployable costs a database, CI time, alerts, a step in account
deletion and export (ADR 0007), and a seam where bugs hide.

Two risks pull in opposite directions. leaderboard-service is already the community service in
all but name (`app/services/community.py` is larger than `app/services/leaderboard.py`) and would
absorb most of Phase 4. Splitting early instead would give many services that must change
together. The gateway, meant to be thin, already composes (`/me/summary`, `/me/export`, the
"you and N others" sum in `app/services/together.py`, catalogue names in
`app/services/activity_names.py`) without written limits.

## Decision
- **Target, by the end of Phase 6:**

  | Service | Owns | When |
  | --- | --- | --- |
  | auth-service | accounts, credentials, tokens, roles, visibility, settings, audit, the deletion orchestrator | exists |
  | activity-service | catalogue, scoring and impact rules, logs, favourites, limits | exists |
  | community-service | rename of leaderboard-service: ledger, rankings, counters, cheers, circles, challenges, streaks, weekly-story data | rename before Phase 4 |
  | api-gateway | no data: routing, composition, web session, the `/v1` contract | exists |
  | notification-service | device tokens, notification log and throttling, templates | Phase 4 |
  | environment-service | external environment data and emission factors; no personal data | after the licence check below |
  | assistant-service | AI calls, prompts, consented photos and their retention | Phase 6 |

- **Inside a service, features are modules** with their own routes, models and service
  functions; a module calls another module's functions, never its tables. Circles, challenges,
  streaks, milestones, local view and the weekly story are modules of community-service: they
  read the same events and daily rows and must update in one transaction.
  **Amended by [ADR 0014](0014-milestones-derived-on-read.md):** personal milestones are read from
  the logs in activity-service, only the shared ones are here; there are no streaks.
- **A split happens only on its trigger,** and needs an ADR naming the trigger that happened:

  | Split | Trigger |
  | --- | --- |
  | groups-service out of community | organisations need their own admin, invitations, seats or billing; or a second service needs membership synchronously |
  | organisation billing | real paying customers; billing goes to a payment provider plus a thin service, never a core one |
  | media-service out of auth | a second kind of upload (Phase 6 photos), or image work (known issue #19) shows in login latency |
  | workers out of API processes (same image, own deployment) | background work visibly affects request latency, or needs a different replica count |
  | moderation out of assistant | human review tooling, or non-AI content at volume |
  | TimescaleDB or an analytics store | environment queries slow despite rollups, more than ~100 M rows, or heavy ad-hoc organisation reports |
  | OpenTelemetry tracing | more than five services, or latency that logs with request ids can't explain |

- **Environment data is its own bounded context:** its own service and database, no user ids,
  never on a user's write path (callers keep a cached copy and use the last known version).
  **No environment-service is built until the owner has checked the data sources' licences**
  (commercial use, redistribution, attribution, storage limits) in a register,
  `docs/data-sources.md` (to be created with that check, before any environment-service PR); an importer is enabled only for a source listed there.
- **The gateway composes, never coordinates:**
  1. it may combine reads from several services and add display-only data (names);
  2. it holds no state beyond caches that are safe to lose;
  3. it never writes to more than one service in one request;
  4. anything needing consistency is answered by the owning service, so the gateway only
     combines numbers it was given (today's `together` sum is the limit);
  5. filtering or sorting by an enriched field moves into the owning service (for example,
     hiding retired activities from the community feed, which the gateway can't do after the
     community side has paginated);
  6. fan-outs to "every service" (export) come from one list, not a hand-written set of calls.
- **Every new service starts from the service template** and, if it holds personal data, joins
  the export and deletion fan-out before it ships.

## Alternatives considered
- **Split now** into circles, challenges, streaks, stories and profile services: each needs the
  same events and per-person days, one transaction becomes several, too costly for this team.
- **Merge back into a modular monolith:** the current split is clean and paid for (separate
  databases, outboxes, deletion); the module rule gives monolith-style boundaries inside each.
- **Environment data inside activity- or community-service:** a different lifecycle (scheduled
  imports, large time series, licences) and a public anonymous API, next to people's data.

## Consequences
- leaderboard-service is renamed and split into modules before Phase 4 (its own ADR and change).
  **Amended by [ADR 0013](0013-circles-and-shared-challenges.md):** the rename comes first; new
  features start as modules, and existing files move when next changed.
- Phase 4 adds one deployable, Phase 6 one, environment data one; reviews check new features
  against the target table and the triggers, and this ADR is amended when they change.
- The gateway's `CLAUDE.md` gets the six rules above.
