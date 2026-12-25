# 0013. Circles and shared challenges are a module of the community service

- **Status:** Proposed
- **Date:** 2026-12-24

## Context
Phase 4 starts with circles (small private groups) and one shared challenge per circle. Members
see each other's names, unlike anywhere else (ADR 0006), and totals of what the circle did. In a
group this small a total can reveal one person, so the privacy rules shape the data model.

Facts that constrain the design:
- `occurred_at` on `activity.logged` is `user_activities.created_at`: when activity-service
  **accepted** the log. A log from the app's offline queue carries no time; the queue's `queuedAt`
  never leaves the phone. So `occurred_at` can't say when something was done, only when it arrived.
- The shared counters are per UTC day, for everyone (ADR 0005, known issue #7).
- `/internal/users/profiles` names only public people; most circle members are anonymous outside.

## Decision

### Ownership
Circles are a module (`app/circles/`: routes, models, functions) of the community service
(leaderboard-service, renamed first: see Prerequisites). `record_score_event()` calls one circles
function in its transaction; no other module touches circle tables. auth-service owns names,
activity-service the catalogue and the time an activity was done.

### Tables (community database)
| Table | Columns that matter |
| --- | --- |
| `circles` | `id`, `name` (40), `time_zone` (IANA, fixed), `counting_since` (null = numbers hidden), `invite_hash` (unique), `invite_expires_at` |
| `circle_members` | `id` (the public member reference), `circle_id`, `user_id`, `role`, `joined_at`, `consent_version`, `consented_at`, `show_pair_totals`; unique (circle, user); one `owner` per circle (partial unique index); index on `user_id` |
| `circle_removals` | `id`, `circle_id`, `user_id`, `removed_at`: can't rejoin until the owner lifts it |
| `user_blocks` | `id`, `blocker_user_id`, `blocked_user_id`, `created_at` |
| `circle_challenges` | `id`, `circle_id`, `activity_id`, `activity_title` (copied at creation), `target`, `starts_at`, `ends_at`, `cancelled_at` |
| `circle_week_totals` | PK (`circle_id`, `week_start`, `added_on`); `logs` and one column per impact metric |
| `circle_challenge_totals` | PK (`challenge_id`, `added_on`); the same numbers |
| `circle_reports` | `id`, `circle_id` (no FK), `circle_name`, `reporter_user_id`, `reported_user_id`, `reason` (enum), `created_at`, `handled_at` |

Everything but reports and blocks cascades when a circle closes. No table says who contributed
what to a circle. `added_on` is the circle-local day a log was *counted*; the API never returns it.

### How a log reaches a circle
- The app sends `done_seconds_ago` with a queued log (sent time minus `queuedAt`, so a wrong phone
  clock doesn't matter; bounded, optional, not part of the idempotency fingerprint).
  activity-service stores `done_at` (its own now minus that; now when absent) and sends it as a new
  optional field of `activity.logged` v1 (additive, ADR 0010). `occurred_at` keeps its meaning,
  and the global counters keep using it.
- For a *new* score event, in the same transaction, a log counts in each circle where all hold:
  1. the person is a member **when it is processed**, and `joined_at <= done_at`;
  2. the circle is counting, and `counting_since <= done_at`;
  3. for a week or challenge: `done_at` falls inside it and `occurred_at` (arrival at our API, so
     consumer lag doesn't matter) is before its end + 48 h. The challenge's activity must match.
- **Nothing before joining** follows from (1), even if sent after. **Leaving** deletes the
  membership at once: a log still in the queue is not added to the circle (it still counts
  everywhere else), and totals, being running sums, don't go down.
- **Redelivery** is stopped by the `score_events` primary key, before circles are reached.
- **An event without `done_at`** (legacy body, frozen HTTP fallback, older producer) never counts in
  a circle: we can't show it was done after joining. So circles need RabbitMQ, and the producer
  ships first. An error in the circle code fails the whole event, which is retried and
  dead-lettered with an alert, never half applied.

### Small circles and differencing
Hiding numbers below 3 members is not enough. If A and B log while hidden and C then joins, showing
the accumulated total gives A exactly what B did; so does turning consent off and on. Therefore:
- **While numbers are hidden, nothing is added to them, ever.** `counting_since` is set when the
  circle reaches 3 members, or has 2 who both agreed, and cleared when neither holds. What was
  done while hidden is not stored for the circle and can't surface later. Any change in the
  number of members resets both `show_pair_totals`.
- **Shown totals move once a day**, at the circle's midnight: reads sum only rows with `added_on`
  before the circle's today. A live total could be polled to see *when* someone was active.
- Joining or leaving doesn't change a total by itself, so before/after comparison shows nothing.
- When hidden, the API returns `totals: null` with a reason, for past weeks and the challenge too.
  "Reached" is computed from the shown total, never pushed early.

What this does **not** protect against, and the consent text must not promise otherwise: day-to-day
changes can be noted down by anyone looking daily; in a circle of 3, two people comparing notes
know the third's share; an owner can fill a circle with their own accounts; an account whose
deletion is still in progress counts as a member until it's done.

### Joining, leaving and limits under concurrency
- Lock order: the person's advisory lock (`lock_user`, tombstone checked), then circle rows by id.
  Join, leave, remove, handover, close and agreement take the circle row `FOR UPDATE`; counting takes
  its circles `FOR SHARE` in id order and re-reads memberships after. No network call under a lock.
- Join checks 10 memberships (person's lock) and 50 members (circle lock), create checks 3 owned
  circles (person's lock), so parallel requests can't pass a limit. Joining twice is a no-op.
- An owner leaving names a successor (a member reference) or closes the circle. The 3-circle limit
  applies to creating, not to receiving a circle, so a handover never needs a second person's lock.
- **Account deletion** extends `delete_user_data()`: for each of their circles in id order, lock,
  remove the membership, make the longest-standing member (`joined_at`, then `id`) owner, or close an
  empty circle. If the successor is being deleted too, their deletion waits for the lock, finds
  itself owner, and passes it on.

### Invites
- 16 random Crockford base32 characters (80 bits), usable as link or typed code. Only the SHA-256 is
  stored, so it is shown once; "show again" means replace. The columns sit on `circles`, so there is
  one active invite by construction; replacing or revoking overwrites them.
- Entropy, not a limiter, stops guessing: with 100,000 live invites and 1,000 guesses a second, a hit
  takes about 10^8 years on average. Redis isn't required (#8 is auth-service's). A per-person
  limit (10 a minute) uses Redis when set, else a bounded in-process window; it only limits load.
- The code travels in request bodies and in the link's fragment (`#`), never in a path or query, so
  it isn't in access logs. Wrong, expired, revoked, removed and blocked all get the same 404.

### Names and member references
- New `POST /internal/users/names` on auth-service (`X-Internal-Secret`, at most 200 ids): display
  names of active people whatever their visibility. It is separate from `/profiles`, with its own
  client and cache (30 s, in-process), so a leaderboard can't use it by mistake. The circles module
  asks only for people the caller shares a circle with, has blocked or has removed. Names aren't
  copied into the community database.
- No answer, no display name, or a block in either direction: `name: null`, shown as "A member".
  The member list survives auth-service being down; the invite preview answers 503 instead, because
  nobody should consent without seeing whose circle it is.
- Members are identified by `circle_members.id`, random per membership, so it links to nothing in
  another circle, on a leaderboard or after rejoining. `user_id` never appears in a circle response,
  except the operator's reports.

### Time
Weeks (Monday to Sunday) and challenge days are in the circle's time zone, taken from the creator's
device at creation and never changed. Boundaries are computed in Python (`zoneinfo` with the
`tzdata` package) and challenge ones stored as `timestamptz`, so daylight saving is handled once.
Circle totals are separate from the UTC counters and won't add up to them. A person's own time zone
isn't needed.

### Challenges
- Created by the owner: catalogue activity, target (1 to 100,000 logs), length. It starts at the
  circle's next midnight, so days are whole and nobody wonders whether this morning counted. One
  unfinished challenge per circle, checked under the circle lock.
- At creation, before taking locks, the community service asks activity-service for the activity:
  retired or unknown is a 422, no answer a 503. This is the only call to activity-service.
- **Retired mid-challenge:** activity-service refuses new logs of it, including queued ones. The
  challenge keeps its total and copied title and runs out; the app, which has the catalogue, says the
  activity is no longer listed and offers the owner to cancel. It is never cancelled silently.

### API (gateway `/v1`, additive; same paths without `/v1` on the service; gateway only forwards)
- `POST, GET /circles`; `GET, DELETE /circles/{id}`; `GET /circles/{id}/members`
- `PUT, DELETE /circles/{id}/invite`; `POST /circles/invites/preview`; `POST /circles/join`
- `POST /circles/{id}/leave`; `DELETE /circles/{id}/members/{member_id}`;
  `GET /circles/{id}/removals`, `DELETE .../removals/{id}`; `PUT /circles/{id}/pair-totals`
- `POST /circles/{id}/challenges`, `DELETE .../challenges/{id}`
- `POST /circles/{id}/reports`; `POST /circles/{id}/members/{member_id}/block`; `GET /blocks`,
  `DELETE /blocks/{id}`
- `super_admin`: `GET /admin/circles/reports`, `POST .../{id}/handled`, `DELETE /admin/circles/{id}`

Lists are `Page`. A non-member gets 404, never 403. Create and join carry `consent_version`; one that
isn't current is a 409, and what members see can't widen without a new version and new consent.
All of it, counting included, is behind `CIRCLES_ENABLED` (default off).

### Export, deletion and reports
- The registry entry (step `leaderboard`, ADR 0012) stays. The export's `community` part gains my
  circles (name, role, join date, consent), blocks I made (date only), removals of me and reports I
  made: no one else's data, and not that someone blocked me.
- Deletion removes memberships, removals and blocks in both directions and clears both ids on
  reports. Every person column goes in `PERSONAL_DATA_TABLES`.
- A report raises `ecorise_circle_reports_open` and an alert. Marking it handled clears both person
  ids, so there is no retention job.

## Prerequisites from the architecture review ("Before Phase 4")
| Item | Blocks circles? | Why |
| --- | --- | --- |
| 10 rename to community-service | **yes, small version** | below |
| 14 time on the event | **only `done_at`** | joining and offline logs need it; per-person zones wait for streaks |
| 8 staging | not the code; **yes for real users** | needs the owner; until then circles stay off outside local stacks |
| 9 shared outbox | no | circles publish no events; needed with notifications |
| 11 template, 13 JWKS | no | no new service |
| 12 per-caller secrets | no | the same secret already deletes accounts; do it before notification-service |
| 15 scheduled jobs | no | nothing here is scheduled |
| 16 coarse place | no | local view only |

**Rename, smallest safe version:** directory, package, image, Compose and Kubernetes names, CI and
docs. Kept: database and user, queue, metric and alert names, Redis keys, the `leaderboard` step, HTTP
paths and the `LEADERBOARD_SERVICE_URL` setting. It is cheapest now, while nothing is deployed; if a
long-lived environment exists first, keep a `leaderboard-service` Kubernetes Service alias for one
release. Developers must copy their git-ignored `keys/public.pem` to the new directory.

**Proposed amendment to ADR 0011:** it also wants the service *split into modules* before Phase 4.
Instead, new features start as modules (`app/circles/`) and existing files move when next changed.
Tradeoff: two layouts for a while, against a large move-only diff that delays circles and gives them
nothing. Accepting this ADR accepts the amendment.

## Alternatives considered
- **A groups-service:** no ADR 0011 trigger has happened, and it would need its own copy of every event.
- **Compute totals from `score_events` and memberships on read:** needs membership history kept, and
  leaving or deletion would change totals.
- **Keep hidden contributions and add them later:** exactly the leak described above.
- **Hourly instead of daily totals:** livelier, same mechanism, but shows roughly when people are active.
- **Copy names into the community database:** more personal data to correct and delete, and stale names.
- **Membership at the time of the activity, for leavers too:** would keep ended memberships and add to
  a circle after someone withdrew.

## Consequences
- A circle's numbers start when it has 3 members (or 2 who agreed), not with its first log.
- A log made just before leaving may miss the circle; during a RabbitMQ outage that window grows.
- Each new log costs one membership lookup and, at most, 10 circles' upserts in its transaction.
- Dead-lettered events (known issue #44) hold no circle data, but still outlive a deletion.
