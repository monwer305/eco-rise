# 0013. Circles and shared challenges are a module of the community service

- **Status:** Accepted (by the manager under the owner's delegation; open owner decisions at the end)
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
| `circle_members` | `id` (the public member reference), `circle_id`, `user_id`, `role`, `joined_at`, `consent_version`, `consented_at`, `show_pair_totals`, `idempotency_key` (of the request that started the circle); unique (circle, user) and (user, key); one `owner` per circle (partial unique index); index on `user_id` |
| `circle_removals` | `id`, `circle_id`, `circle_name` (as it was then), `user_id`, `name_then`, `removed_at`, `lifted_at`: can't rejoin until the owner lifts it |
| `user_blocks` | `id`, `blocker_user_id`, `blocked_user_id`, `name_then`, `created_at` |
| `circle_challenges` | `id`, `circle_id`, `activity_id`, `activity_title` and `activity_noun` (`{one, many}` or null; both copied at creation), `target`, `starts_at`, `ends_at` |
| `circle_week_totals` | PK (`circle_id`, `week_start`, `added_on`); `logs` only |
| `circle_challenge_totals` | PK (`challenge_id`, `added_on`); `logs` and one column per impact metric |
| `circle_reports` | `id`, `circle_id` (no FK), `circle_name`, `target_ref` (the membership's or circle's id), `reporter_user_id`, `reported_user_id`, `reason` (enum), `created_at`, `handled_at` |

Everything but reports and blocks cascades when a circle closes. No table says who contributed
what to a circle. `added_on` is the circle-local day a log was *counted*; the API never returns it.

### How a log reaches a circle
- The app sends `done_seconds_ago` with every log: 0 when live, sent time minus `queuedAt` from the
  queue. A strict integer (no string, float or boolean) from 0 to 3,024,000 (35 days: the longest
  challenge plus 48 h); anything else is a 422, so the app **omits** it when the age is over the
  limit or negative (the phone's clock was moved). It is optional and not part of the idempotency
  fingerprint. activity-service computes `done_at` (its own now minus that) once, on acceptance, and
  stores it with the log (nullable column, no default or backfill, in the export), so outbox retries
  don't move it and an idempotent replay keeps the first value. It is sent as `data.done_at`, a new
  optional timezone-aware field of `activity.logged` v1 (additive, ADR 0010). **Absent never means
  now:** there is then no `done_at`. `occurred_at` keeps its meaning, and the global counters keep
  using it.
- For a *new* score event, in the same transaction (so a redelivery never gets
  here), a log counts in each circle where all hold:
  1. the person is a member **when it is processed**, and `joined_at <= done_at`;
  2. the circle is counting, and `counting_since <= done_at`;
  3. for a week or challenge: `done_at` falls inside it and `occurred_at` (arrival at our API, so
     consumer lag doesn't matter) is before its end + 48 h. The challenge's activity must match.
- **Nothing before joining** follows from (1), even if sent after. **Leaving** deletes the
  membership at once: a log still in the queue is not added to the circle (it still counts
  everywhere else), and shown totals, being running sums, don't go down.
- **An event without `done_at`** (older app or producer, legacy body, frozen HTTP fallback) never
  counts in a circle: we can't show it was done after joining. One later than now, from a clock ahead
  of ours, is read as now. So circles need
  RabbitMQ, and the producer ships first.

### Small circles and differencing
Hiding numbers below 3 members is not enough. If A and B log while hidden and C then joins, showing
the accumulated total gives A exactly what B did; so does turning consent off and on. Therefore:
- **While numbers are hidden, nothing is added to them, ever.** When the circle reaches 3 members, or
  has 2 who both agreed, `counting_since` is set to the **next** circle midnight, only if it
  is null (a counting pair that gains a third member keeps its start); it is cleared when neither
  holds. Any change in the number of members resets both `show_pair_totals`.
- **When counting stops, today's rows are deleted** in the same transaction (they were never shown).
  With the midnight start, stopping and starting can't cut a window shorter than a whole day. In a
  circle that stays at three or more, counting goes on: someone who leaves or is removed at noon
  leaves their morning's logs in that day's total.
- **Shown totals move once a day**, at the circle's midnight: reads sum only rows with `added_on`
  before the circle's today. A live total could be polled to see *when* someone was active. A day
  settles for 5 minutes first, as a log gets its day just before it is committed and servers' clocks
  differ: until 00:05 yesterday isn't shown, and goes too when counting stops.
- **Weekly totals are a number of logs only.** A day's change in kg of CO₂ or trees would tell which
  activity it was; impact is shown only on the challenge, whose activity is known.
- **A member sees only rows with `added_on` after the day they joined.** So someone who joined during
  a challenge sees a partial total, marked with its first day. They get `reached: null` until the
  challenge is final (end + 48 h, at the next midnight): "reached" turning true on a given day would
  give them the total from before they joined; afterwards it says only whether that
  total was at least the target minus what they saw (`false`: less). One bit per challenge, with a
  target fixed beforehand: accepted.
- When hidden, the API returns a reason and no totals, for past weeks and the challenge too.
- **What it returns:** `GET /circles/{id}` (not the list) has `numbers`: `state`, `first_shown_on`,
  `updated_on` and only two weeks, `this_week` and `last_week`, each `{starts_on, ends_on,
  counted_from, logs}`. `state` is `too_few_members`, `pair_not_agreed`, `starting` or `shown`; unless
  `shown`, both weeks are null. For each viewer the first day is the later of the day counting starts
  and the day after they joined; `first_shown_on` is the day after that.
- `counted_from` is only about the viewer: the day after they joined, when that falls in the week. It
  doesn't say when counting began or paused, when others joined, or that a log came late. A week that
  was over by then is null: it could only hold late logs.
- Someone in a pair who has agreed can tell from `state` whether the other has: numbers that show, or
  don't, say so. The answer to `PUT .../pair-totals` doesn't.
- Agreeing names the other person (`other_member_id`: 422 without it, checked under the circle's lock;
  else 409 `pair_changed`), so that an outdated page can't agree with someone who joined since.

What this does **not** protect against, and the consent text must say: in a circle of **any** size,
extra accounts of one person, or members comparing notes, can work out your logs, and daily changes
can be noted down. An account whose deletion is in progress counts as a member until it's done.
**Two circles with nearly the same people:** someone in both can subtract one total from the other and
get the daily number of logs of a person who is only in one. With a challenge for the same activity
in both, they also get which activity it was, and its impact. They can even
create the second circle themselves, on purpose. It takes no extra accounts, and that person may not
know the other circle exists. The consent text must say this too (known issue 54).

### Joining, leaving and limits under concurrency
- Lock order: the person's advisory lock (`lock_user`, tombstone checked), then circle rows by id.
  Join, leave, remove, handover, close and agreement take the circle row `FOR UPDATE`; counting takes
  its circles `FOR SHARE` in id order, then re-reads memberships and the date. No network call under
  a lock.
- Join finds the circle by invite hash, then re-checks hash and expiry under the circle lock.
- Limits: join checks 10 memberships (person's lock) and 50 members (circle lock), create checks 3
  owned circles and the same 10 memberships (person's lock). Joining twice is a no-op.
- Creating accepts an `Idempotency-Key`, looked up under the person's lock before the limits. It lives on
  the creator's membership, so once they leave or the circle closes it is forgotten, and a very late
  retry would start a new circle: accepted.
- An owner leaving names a successor (a member reference) or closes the circle. The 3-circle limit
  applies to creating, not to receiving a circle, so a handover never needs a second person's lock.
- **Account deletion** extends `delete_user_data()`: for each of their circles in id order, lock,
  remove the membership, make the longest-standing member (`joined_at`, then `id`) owner, or close an
  empty circle. If the successor is being deleted too, their deletion waits for the lock, finds
  itself owner, and passes it on. The circle's name stays, even one with its creator's name in it
  ("Ann Smith's family"): it is shared group content, and the new owner can change it.
- **Removals, blocks and reports of a member** are written under the lock of a circle the person is in at that moment.
  Deletion also locks the circles they were removed from, clears the removals under each lock, and
  clears blocks, and the ids on reports, after the last one, so none can outlive the account. An account that is
  already deleted has no membership left, so nobody can remove or block it.
- **Leaving first avoids a removal:** someone who leaves before the owner removes them has no removal,
  so the same code lets them back in. The owner replaces the invite to stop that.
- Handover and succession clear the invite and the names in the removals list (dates stay).
- Every member, challenge and removal id is looked up **together with** the circle in the path; an id
  from another circle is a 404.

### Invites
- 16 random Crockford base32 characters (80 bits), usable as link or typed code. Only the SHA-256 is
  stored, so it is shown once; "show again" means replace. The columns sit on `circles`, so there is
  one active invite by construction; replacing or revoking overwrites them.
- Entropy, not a limiter, stops guessing: with 100,000 live invites and 1,000 guesses a second, a hit
  takes about 10^8 years on average. Redis isn't required (#8 is auth-service's). A per-person
  limit (10 a minute) uses Redis when set, else a bounded in-process window; it only limits load.
- The code travels in request bodies and in the link's fragment (`#`), never in a path or query, so
  it isn't in access logs. Wrong, expired, revoked, removed and blocked all get the same 404.
- "Blocked" here means a block, either way, between the person and the circle's **owner**. A block with
  another member only hides the two names from each other: refusing would tell the person that
  someone in there blocked them. Existing members are never affected.

### Names and member references
- New `POST /internal/users/names` on auth-service (`X-Internal-Secret`): `{id, name}` pairs of
  active people whatever their visibility. Unknown, inactive and unnamed ids are left out alike;
  more than 200 ids is a 422; ids and names aren't logged; the gateway never routes it. It is
  separate from `/profiles`, with its own client and cache (30 s, in-process), so a leaderboard
  can't use it by mistake. The circles module asks only for the caller and people they share a
  circle with now.
- **A display name is required** to create or join (409 without one, 503 if auth-service doesn't
  answer), looked up before any lock.
- The removals and blocks lists show a date and `name_then`, the name as the viewer saw it at that
  moment, never a live lookup: that would follow someone who left. These are the only names copied
  here; if the lookup fails, the removal or block still happens, without one.
- No answer, a name cleared later, or a block in either direction: `name: null`, shown as "A member".
  The member list survives auth-service being down; the invite preview is a 503, as nobody should
  consent without seeing whose circle it is.
- Members are identified by `circle_members.id`, random per membership, so it links to nothing in
  another circle, on a leaderboard or after rejoining. `user_id` never appears in a circle response,
  except the operator's reports.

### Time
Weeks (Monday to Sunday) and challenge days are in the circle's time zone, taken from the creator's
device at creation and never changed. Boundaries are computed in Python (`zoneinfo` with the
`tzdata` package); challenge ones are stored as `timestamptz`. Circle totals are separate from the
UTC counters and won't add up to them. A person's own time zone isn't needed.

### Challenges
- Created by the owner: catalogue activity, target (1 to 100,000 logs), length. It starts at the
  circle's next midnight, so days are whole. One unfinished challenge per circle, checked under the
  circle lock.
- "Unfinished" means before its end. So the next one can be created while late logs
  still count in the last: their days never overlap. Only an unfinished one can be cancelled.
- The week and the challenge each apply rule 3 on their own: a log can arrive too late for its week and
  still count in a challenge that goes on.
- `GET /circles/{id}` returns the last two: `challenge` and `previous_challenge`, each with a `state`: `upcoming`, `running`, `closing` (late logs still count)
  and `finished`, from the midnight (and its 5 minutes) after end + 48 h: three days after the end.
- As for a week, someone who joined on its last day or later sees no numbers of it, nor `reached`.
- A log that reached our API in time but is processed after `finished` (a long RabbitMQ outage) still
  counts, so `reached` can still turn true, telling a joiner roughly the whole total. A known limit.
- Cancelling deletes the challenge and its totals: nobody would see them again, and marked rows could
  pile up without end. Creating is limited to 10 a minute per person, like joining, counted apart.
- At creation, before taking locks, the community service asks activity-service for the activity:
  retired or unknown is a 422, no answer a 503. This is the only call to activity-service.
- **Retired mid-challenge:** activity-service refuses new logs of it, including queued ones. The
  challenge keeps its total and copied title and runs out; the app, which has the catalogue, says the
  activity is no longer listed and offers the owner to cancel. It is never cancelled silently.

### API (gateway `/v1`, additive; same paths without `/v1` on the service; gateway only forwards)
- `POST, GET /circles`; `GET, PATCH, DELETE /circles/{id}` (`PATCH`: the owner renames); `GET /circles/{id}/members`
- `PUT, DELETE /circles/{id}/invite`; `POST /circles/invites/preview`; `POST /circles/join`
- `POST /circles/{id}/leave`; `DELETE /circles/{id}/members/{member_id}`;
  `GET /circles/{id}/removals`, `DELETE .../removals/{id}`; `PUT /circles/{id}/pair-totals`
- `POST /circles/{id}/challenges`, `DELETE .../challenges/{id}`
- `POST /circles/{id}/reports`; `POST /circles/{id}/members/{member_id}/block`; `GET /blocks`,
  `DELETE /blocks/{id}`
- `super_admin`: `GET /admin/circles/reports`, `POST .../{id}/handled`, `DELETE /admin/circles/{id}`

Lists are `Page`. A non-member gets 404, never 403. `GET /circles` and the invite preview say which
`consent_version` is current; create and join carry it, and one that
isn't current is a 409. What members see can't widen without a new version and new consent.
All of it, counting included, is behind `CIRCLES_ENABLED` (default off), except the
`super_admin` routes and the open-reports metric: switching circles off must not hide reports already
made. Export and account deletion don't depend on it either.

### Export, deletion and reports
- The registry entry (step `leaderboard`, ADR 0012) stays. The export's `community` part gains my
  circles (name, role, join date, consent, my own `show_pair_totals`), blocks I made (date only), removals of me (the
  circle's name then, and the date; without `name_then`, whose absence would tell me that the owner had
  blocked me) and open reports I made (circle name, reason, date): no one else's data, and not that someone blocked me.
- Deletion removes memberships, removals and blocks in both directions, names included, and clears
  both ids on reports. Every person column goes in `PERSONAL_DATA_TABLES`.
- One open report per reporter and `target_ref` (partial unique index where `handled_at` is null and
  the reporter isn't; `target_ref` is no user id, so clearing ids can't collide), rate limited like
  joining, with its own counter. Reports raise `ecorise_circle_reports_open` and an alert. Marking one handled clears both
  person ids, so there is no retention job.
- At most 20 open reports per reporter (409), so nobody floods the queue by making circles to report.
- **Reporting around leaving.** Someone can report while they leave (`report` in the body of `leave`):
  written under the same locks, and all or nothing, so a refused report means they haven't left yet.
  Someone the owner removed can report the circle for 30 days, lifted or not: with the
  circle's name from then, and never a member, as the answer would tell them who is still in. That
  needs only their own lock, not the circle's: their account deletion takes it too, and the report
  has no foreign key. The owner can't tell that either happened. `GET /circles/reportable` lists those
  circles, by the same condition: their name then and until when, never whether the removal was lifted.
- **Lifting a removal** marks it (`lifted_at`) and clears `name_then`; deleting it would let an owner end
  someone's right to report seconds after removing them. It stops blocking the invite and leaves the
  owner's list. The person's export still has it, without saying it was lifted. Removing them again
  renews it. Closing the circle does end that right, as an accepted limit: the circle and everything
  in it are gone.
- **Known limit:** someone who left without reporting can't afterwards. We'd have to keep a record of
  who left, which we don't.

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
docs. Kept: database and user, queue, metric and alert names, Redis keys, the `leaderboard` step,
HTTP paths and `LEADERBOARD_SERVICE_URL`. It is cheapest now, while nothing is deployed; if a
long-lived environment exists first, keep the old Kubernetes Service name as an alias for one
release. Developers must copy their git-ignored `keys/public.pem` to the new directory.

**Amendment to ADR 0011:** it also wanted the service *split into modules* before Phase 4. Instead,
new features start as modules (`app/circles/`) and existing files move when next changed. Tradeoff:
two layouts for a while, against a large move-only diff that delays circles and gives them nothing.

## Alternatives considered
- **A groups-service:** no ADR 0011 trigger has happened; it would need its own copy of every event.
- **Totals computed on read from `score_events` and memberships:** needs membership history, and
  leaving or deletion would change totals.
- **Keep hidden contributions and add them later:** exactly the leak described above.
- **Hourly totals:** livelier, but they show roughly when people are active.
- **Count a leaver's logs still on their way:** adds to a circle after someone withdrew.

## Consequences
- A circle's numbers start the midnight after it has 3 members (or 2 who agreed), and first show a
  day later. The day counting stops is lost to the circle.
- A log made just before leaving may miss the circle; during a RabbitMQ outage that window grows.
- Each new log costs one membership lookup and, at most, 10 circles' upserts in its transaction.
- Dead-lettered events (known issue #44) hold no circle data, but still outlive a deletion.

Accepted risks:
- The 48 h for late logs lets someone add about two extra days of an activity's daily limit.
- A block is noticeable: the pair becomes "A member" to each other in every circle they share.
- Someone who left before being reported can't be reported as a person; the circle still can.
- An error in the circle code dead-letters the whole event, scores included. Atomic on purpose: an
  alert fires and the event can be replayed, instead of circles silently missing logs.

## Open decisions (the owner's, before `CIRCLES_ENABLED` is on for real users)
Minimum age (proposed: 16, self-declared, no birth date stored); who receives reports; staging and
hosting; the final consent text.
