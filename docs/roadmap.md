# Roadmap

The plan to turn the backend into a web and mobile app that shows people they're not alone.
The reasons behind it are in [product.md](product.md). Phases are in order: each builds on the
ones before. Update this file as work lands.

## Phase 0: Groundwork

A backend that loses nothing, before anyone depends on it.

- [x] No lost activities: leaderboard consumer retries its first RabbitMQ connection; an outbox
      in activity-service keeps unsent awards until delivered
- [x] Small known bugs: deleting an activity with submissions (now `409`), negative points
- [x] Versioned public API (`/v1/...` on the gateway); its OpenAPI spec is the contract with the
      apps, and CI fails on breaking changes. The spec describes every body too (Phase 2).
- [x] One error format (code, message, field errors); pagination on every list
- [x] Monitoring: error tracking and basic metrics (`monitoring/`, `docs/operations.md`), with
      alerts on dead-lettered and stuck awards
- [ ] Staging on Kubernetes: CI pushes images to a registry, deploys `develop`, runs the
      black-box suites against it

## Phase 1: Shared impact (backend)

- [x] Impact per activity: kg CO₂, litres of water, kg of waste, trees (points stay as personal
      progress) ([ADR 0005](adr/0005-shared-impact-counters.md))
- [x] Shared counters: today / this week / this month / all time, per activity and for everyone
      (`/v1/community/...`); later per place and group
- [x] "Others like you": how many people did the same activity today, returned right after logging
      (`together` in the log response)
- [x] Cheers: one-tap reactions (no comments yet, so little to moderate). For now, a cheer goes to
  everyone who did an activity today; cheering one person's log needs a feed (Phase 4)
- [x] Privacy settings: anonymous (counted only, the default) and public ([ADR 0006](adr/0006-privacy-visibility.md));
  "visible to groups" comes with groups in Phase 4
- [x] Light limits: daily cap and cooldown per activity; idempotency keys on submissions

community-service (formerly leaderboard-service) is the home for these: it already receives every
award as an event, so counters, "others today" and cheers belong there.

## Phase 2: Backend features the apps need

- [x] Email verification (optional at login: `REQUIRE_VERIFIED_EMAIL`)
- [ ] Sign in with Google and Apple (Apple's rules require it once another social login exists)
- [x] Tokens per platform: httpOnly refresh cookie on the web (CORS for the app's domain),
      secure storage on mobile; logout and logout everywhere
      ([ADR 0008](adr/0008-web-session-cookie.md))
- [x] Account deletion and data export, in the app (Apple requires deletion; GDPR requires both):
      `DELETE /v1/users/me`, `GET /v1/me/export` ([ADR 0007](adr/0007-account-deletion.md))
- [x] Profile picture and settings (notifications, units, time zone, language):
      `GET/PATCH /v1/users/me/settings`, `PUT/DELETE /v1/users/me/avatar`, re-encoded WebP in
      SeaweedFS/S3 ([ADR 0009](adr/0009-profile-pictures.md)); settings are preferences only until
      notifications are sent
- [x] Request and response schemas for every gateway route in `openapi.json` (checked against
      real responses by the black-box suites), and a TypeScript API client generated from it:
      `packages/api-client` (openapi-typescript + openapi-fetch, `make api-client`)

## Phase 3: Web and mobile apps (first version)

One Expo (React Native + Expo Router) codebase builds iOS, Android and web. Monorepo:
`apps/client`, `packages/api-client`, `packages/ui`.

- [x] Sign up, log in, onboarding
- [x] Home is "Together": shared counters, recent activity ("4 people planted a tree in the last hour"), the
      current community goal
- [x] Log in seconds: forms generated from each activity's schema, favourites one tap away
- [x] The moment after logging: "You and 214 others biked today. Together that's 3,100 km."
- [x] My impact in real units, and my share of the whole
- [x] Cheers received, profile, privacy settings, account deletion
- [x] Offline queue on mobile (safe with idempotency keys; opening the app offline is
      known issue #39)
- [ ] Releases: TestFlight / Play internal testing via EAS Build; web deployed from CI;
      black-box suites as a release gate. Ready: EAS profiles, the gate and a release web build
      ([Releasing](development.md#releasing)). Waiting for the owner: Expo, Apple Developer and
      Google Play accounts, a domain and web hosting (then deploying from CI)
- [ ] Sign in with Google and Apple in the apps (needs owner credentials)

## Phase 4: Belonging

Order: circles with one shared challenge each ([ADR 0013](adr/0013-circles-and-shared-challenges.md)),
milestones (no streaks), weekly story, push notifications, local view.

**Paused 2026-12-26 by the owner.** The livelier look (the living meadow, impact tiles and the Log
picture grid) is finished. The rest waits until the owner says to go on; next would be the milestones
and weekly story screens (their APIs are ready), then push notifications and the local view. Before
circles open to people, the owner decides the minimum age, who receives reports and the final consent
text, and known issue 54 is settled.

- [ ] Circles: friends, family, a neighbourhood or club
- [ ] Shared challenges: one progress bar the whole circle fills ("100 bike rides in May")
- [ ] Local view, opt-in and coarse: "37 people near you recycled this week"
- [ ] Milestones: what you reached, the weeks you took part in (a total that only grows; there is no
      streak, so nothing to break) and what everyone reached together
      ([ADR 0014](adr/0014-milestones-derived-on-read.md))
      - [x] API (`GET /v1/me/milestones`)
      - [ ] App
- [ ] Push notifications (a small notification worker: the one new service worth adding, it
      only consumes events)
- [ ] A weekly story: "Last week you and 3,200 others…" ([ADR 0015](adr/0015-weekly-story.md))
      - [x] API (`GET /v1/me/story`)
      - [ ] App

## Phase 5: Organisations

Companies, schools and cities get their own circles, challenges and an impact report
("our school saved 2 tonnes of CO₂ this term"). `org_admin` manages only its own organisation.
This is the part people would pay for.

A vision, not scheduled: nothing here is built before the first beta, and only after a school or a
company says they'd use it.

An organisation has groups, and the same foundation serves every kind:

| | School | Company |
| --- | --- | --- |
| Group | A class | A team or office |
| Who logs | Students, on a shared class screen, without accounts | Employees, with their own accounts |
| Who runs it | A teacher or school admin | An office or sustainability lead |

Choices to start from (an ADR settles them when the work starts):

- **One shared system,** each organisation's data marked and kept apart; not a copy per customer.
- **People join an organisation, they don't belong to it.** An account stays the person's own: they can
  also be in a family circle, and keep it when they leave the school or job.
- **Admin rights are per organisation.** Today `org_admin` is a global role that can still manage the
  activity catalogue everyone shares: give it to nobody until it is scoped.
- **Admins see group totals, never what one person did,** and totals of very small groups are left out.

The class screen (an idea to show teachers first):

- The teacher sets up the class once, picks a goal and gets a class code or QR code. The students do the
  logging, so the teacher has almost nothing to do.
- Students tap what they did on a shared tablet or screen, and the class meadow grows in front of
  everyone. No child accounts, names or emails: only class totals.
- A short pause between taps, a daily limit per class and an undo for the teacher keep totals believable.
  They stay out of the public counters.
- Classes fill one school goal together. If a school wants a competition, compare how many classes took
  part, never points per child. Logged amounts are not for grading.
- Before any pilot: check the children's privacy rules for the place and age, and what the school must
  approve.

## Phase 6: AI (later)

- [ ] Logging assistant: type, say or photograph what you did; the AI fills in the activity
      (its fields come from the activity's schema), and the user confirms before it's submitted
- [ ] Personal encouragement: "two rides from your best month", a next activity that fits
      their habits. Warm, never pushy
- [ ] Impact explained: "520 kg of CO₂ is about a flight from London to Rome"
- [ ] Moderation of shared photos and text
- [ ] Unusual-pattern checks, only to keep shared totals believable, never to judge people

Choose models when we get there, by measuring candidates on real examples. Plan for privacy:
consent for photos, how long they're kept, sending only what's needed.

## Open decisions

- ~~First audience: individuals or organisations?~~ Decided 2026-12-23: individuals first, so
  Phase 4 (Belonging) comes before Phase 5 (Organisations).
- ~~Expo for all three platforms (recommended) or a separate web app.~~ Decided 2026-12-22: one
  Expo codebase for iOS, Android and web (`apps/client`).
- ~~Visual direction.~~ Decided 2026-12-22 ("warm, tactile, grounded"), replaced 2026-12-23 by
  "fresh, kind, together" (`docs/frontend-guidelines.md` section 4).
