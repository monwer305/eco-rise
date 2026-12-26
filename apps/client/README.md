# EcoRise app (`@ecorise/client`)

One Expo codebase for **iOS, Android and web**: Expo SDK 58, Expo Router, React Native 0.88,
react-native-web, TypeScript strict, NativeWind (Tailwind) driven by the tokens in
[`packages/ui`](../../packages/ui), TanStack Query for server state, and the generated
[`@ecorise/api-client`](../../packages/api-client) for every call to the gateway's `/v1` API.

Read [`docs/frontend-guidelines.md`](../../docs/frontend-guidelines.md) (the rules) and
[`docs/product.md`](../../docs/product.md) (why) before changing a screen.

## What's here

| Route | Screen | Who |
| --- | --- | --- |
| `/` | Welcome: purpose, the live shared number (`/v1/community/impact`, today, else all time), sign up / log in | signed out |
| `/sign-up`, `/log-in`, `/forgot-password` | Getting in | signed out |
| `/reset-password?token=` | New password from the emailed link (one use) | anyone |
| `/verify-email?token=` | Confirms the email from the link; nothing waits for it | anyone |
| `/onboarding` | Two skippable steps: "You're counted, not named" (anonymous preselected, or shown by name), then a few favourite activities from the catalogue | just signed up |
| `/together` (tab) | Shared counters with a period switch, what people did (counts only); today, a cheer for everyone who did each one | signed in |
| `/circles` (tab) | My circles (ADR 0013), and below them the ones you're no longer in but can still report. The tab exists only once `GET /v1/circles` has answered; while circles are switched off (a 404) nothing in the app mentions them, and this address says they aren't available yet | signed in |
| `/circles/new` | "Start a circle": its name, what everyone in one agrees to, a display name if there's none, then the invite. One `Idempotency-Key` until it has started, so a retry never makes a second. The circle's day follows this device's time zone | signed in |
| `/circles/join` | "I have a code": whose circle it is, what joining means, join. The code is typed, never in an address, a log or the query cache | signed in |
| `/circles/:id` | One circle: what we did together, in a band with the circle's own meadow (or why there are no numbers yet), its challenge with one bar and "Log it", the weeks, and who is here; its owner makes, shares and turns off the invite code (shown once) and sets the next challenge; two people each agree to show its numbers | signed in |
| `/circles/:id/challenge` | New challenge, for the circle's owner: one activity, a goal for everyone together, for how many days | signed in |
| `/circles/:id/people` | Who is in the circle, by name; report the circle or someone in it to EcoRise, block someone, leave (an owner hands the circle over or closes it); the owner also cancels the challenge, renames it, removes people and lets them rejoin | signed in |
| `/log` (tab) | Logs waiting to send (mobile, made offline), favourites, then the whole catalogue (search and categories once it's long) | signed in |
| `/log/<id>` | The form generated from the activity's schema, then the moment: "You and 213 others did this today. Together that's ..." | signed in |
| `/favourites` | Change your favourites (up to 12) | signed in |
| `/me` (tab) | Profile, your part (impact in your units, your share of everyone's, latest logs), cheers for you (counts, never who), email confirmation, the way to privacy and settings, sign out (everywhere) | signed in |
| `/settings` | Privacy and settings: named or counted (the onboarding words), name, units, time zone (this device's or a searchable list), language (English only, said so), notification choices (none are sent yet, said so), product email (off by default), people I blocked (only while circles are on), download data, delete account | signed in |
| `/delete-account` | Deletion with the password | signed in |

Which screens exist depends on the session (`Stack.Protected` in `app/_layout.tsx`): a signed-out
person can't reach the tabs, a signed-in one is sent past the welcome screens.

## Running it

Node 22 and pnpm (Corepack) at the repo root, or the Make targets, which run in Docker when Node
isn't installed. The gateway must be running (`make stack-up`, :8080); the stack's gateway
allows the web origin `http://localhost:8081` by default (`GATEWAY_CORS_ALLOW_ORIGINS` changes it):

```bash
make stack-up                    # once
make app-web                     # web on http://localhost:8081, live reload
make app-preview                 # web export in nginx on :8081, fast; stop: make app-preview-down
make seed                        # FAKE DATA: a catalogue and ~40 fake people, so screens aren't empty
make seed-clean                  # delete the fake people, retire the seed's activities
```

`make seed` fills the local stack with fake people logging and cheering today, so Together, the
meadow and the feed look like a used app (`docs/development.md`, "Fake data for the local
stack"); `make seed-clean` removes them again. Add `ARGS=--purge-test-data` to either to also
retire activities left by e2e, QA and black-box runs (titles starting "QA ", "E2E" and the like).

`app-preview` has fast page loads but no live code changes (rerun it to rebuild: the old version
is served until the new build is ready, and stays if the build fails); `app-web` reloads
live but is slow on the /mnt/c mount. Moving the repo into the WSL filesystem speeds up both. Both use :8081, so run one at a time.

Without Make, from the repo root:

```bash
pnpm install --frozen-lockfile
pnpm --filter @ecorise/client web       # web, http://localhost:8081
pnpm --filter @ecorise/client ios       # iOS simulator (macOS + Xcode) or Expo Go
pnpm --filter @ecorise/client android   # Android emulator or a device with Expo Go
```

**iOS and Android** run in Expo Go or a development build. `localhost` on a phone or the Android
emulator is the device itself, so point the app at your computer: copy `.env.example` to `.env`
and set `EXPO_PUBLIC_API_URL` (Android emulator: `http://10.0.2.2:8080`; a phone on your Wi-Fi:
`http://<your computer's IP>:8080`). Mobile apps don't need CORS.

### Configuration

| Variable | Default | What |
| --- | --- | --- |
| `EXPO_PUBLIC_API_URL` | `http://localhost:8080` (dev) | The gateway's origin, without `/v1` (behind nginx: `https://host/api`). Inlined at build time: never put a secret in an `EXPO_PUBLIC_` variable. A production export (`pnpm build`, `build:native`) fails unless it's https (`api-url.js`). |
| `ECORISE_LOCAL_API` | unset | `1` lets a production export use `http://localhost` / `http://127.0.0.1`: local test builds only (`make app-build`, `make app-e2e` and CI set it). |

The web HTML is `public/index.html` (it sets `<meta name="referrer" content="no-referrer">`); the
headers the web host must send are in `docs/frontend-guidelines.md` section 8.

## Sessions (ADR 0008)

All in `src/session/`:

- **Access token: in memory only** (`Session`), never in storage, URLs or logs. Every call
  through `session.api` adds it. A 401 is retried once: with the current token if it changed
  while the call was in flight, otherwise after one refresh. If the refresh is refused the
  person is signed out (`reason: "expired"`). Auth routes never trigger a refresh. Timeouts
  (15 s) cover the body too.
- **Web: the refresh cookie.** `X-Session-Mode: cookie` and `credentials: "include"` on login,
  refresh and logout (the API client does it). JavaScript never sees the refresh token, and
  nothing is kept in `localStorage` (`refreshStore.web.ts` is empty on purpose). Refresh is
  single-flight within the tab and across tabs (a Web Lock, `crossTab.web.ts`, waited on for at
  most 20 s so a frozen tab can't block it). A refresh that had to wait for another tab's and
  then gets a 401 is tried once more (the cookie may have just rotated); otherwise one call.
- **Opening time is bounded.** At launch the restore waits for another tab's refresh at most
  5 s and makes one attempt (15 s timeout, body included), so the opening screen lasts at most
  about **20 s on web and 15 s on iOS/Android** before the app shows signed out or "We can't
  reach EcoRise right now" with Try again.
- **No request crosses sessions.** Every sign-in, sign-out and restore starts a new session
  generation; a request that started in an earlier one is never given the new token or retried,
  so nothing sent while one person was signed in is resent as someone else. Signing
  in or out is broadcast to other tabs (events only, never a token). A page load restores the
  session from the cookie. If a refresh comes back for another account (someone else logged in
  in a tab this one didn't hear from), this tab signs out, which clears what it kept.
- **iOS / Android: the refresh token in `expo-secure-store`** (Keychain / Keystore,
  `refreshStore.ts`), rotated on every refresh. Launch restores the session from it; if the
  server can't be reached the token is kept and the app offers a retry.

## Structure

```
app/                 routes (Expo Router): screens compose components, no fetching here
src/api/             errors (AppError: branch on `kind`/`code`, kind messages, never a 5xx's text),
                     fetch with timeout, TanStack Query client and hooks
src/session/         Session (tokens, refresh, retry), secure store / cross-tab per platform
src/features/        screen parts (panels, forms, Me sections), validation, export saving
src/components/      app-level helpers (panel error boundary, back button, offline notice)
src/offline/         the offline queue (mobile): rules (logQueue.ts), encrypted storage, the connector
src/format.ts        counts, impact in real units (metric/imperial), period phrases
test/                Jest + React Native Testing Library (no network: fetch is a mock)
e2e/                 Playwright smoke test against the local stack
```

Platform files: `x.ts` is iOS/Android, `x.web.ts` is web (Metro picks by platform).

## Look and layout

The visual direction is "fresh, kind, together" (`docs/frontend-guidelines.md` section 4; tokens
and components in `packages/ui`). Fonts: Figtree (SIL OFL, `@expo-google-fonts/figtree`,
loaded in `app/_layout.tsx`; the system font until it's in). Icons and illustrations are our own
SVGs (react-native-svg), plus Ionicons for navigation.

- **Navigation** (`src/components/AppTabBar.tsx`, `SideNav.tsx`): phones get a bottom bar with Log as a raised
  green button; from 900 px wide, a side navigation (EcoRise mark, Together, Circles while
  they're switched on, "Log something good", Me). Together is where the app opens. Tabs are `tab` roles with their
  selected state (iOS: buttons, as React Navigation does). The log form and the moment after it are
  outside the tabs: on wide screens they have the same side navigation, as links that close the
  screen (`AppSideNav`); on phones, the back arrow only.
- **Wide screens:** Together, Log and Me become pages up to 1080 px with two columns (numbers
  beside the list, favourites beside the catalogue, you beside your settings); the welcome puts
  its morning scene beside the way in. Forms stay a 640 px reading column.
- **Together:** a green hero band first (title, the period switch, the people count counting up
  once, and the meadow along its foot: one sprout per fixed number of people, that only grows),
  then a tile per metric in a fixed order (never ranked, its icon and name in a tinted strip),
  then one comparison: CO₂ as "about N km not driven by car" at 0.17 kg CO₂e/km, with "How we
  work this out" (a sheet citing UK DESNZ/Defra). Rows show their category's icon and label.
- **Me:** the band again, with your picture (the sprout unless you're public with a photo), name
  and how others see you.
- **The moment after logging:** "Counted. Thank you." in a band strip, "You and 213 others"
  large, the shared total, your part small, and a sprout that grows and settles once along the
  card's foot (still with reduce motion).
- **App icon and favicon:** `assets/*.png`, drawn from `assets/mark.svg` and the tokens by
  `make app-icons` (`scripts/icons.mjs`); never edit the PNGs. `app.json` can't import tokens, so
  `test/appConfig.test.ts` fails if its colours drift. There's no branded splash yet: SDK 58
  configures it only through the `expo-splash-screen` plugin, which isn't installed.
- **Font:** Figtree, whose space is 0.23-0.25 em (Plus Jakarta Sans's 0.17 em ran words
  together on every platform); the e2e checks words still have room between them.

## Logging

- Forms come from each activity's `metadata_schema` (`src/features/logForm.ts`): numbers and
  whole numbers (decimal comma accepted, `minimum`/`maximum`), text, choices (`enum`), yes/no,
  nested objects. They're checked as activity-service checks them; an activity whose required
  field the app can't fill in (an array) says so instead of failing at the server.
- Every log carries an `Idempotency-Key` made when "Log it" is tapped and sent again on a retry
  of the same content (`src/features/logAttempt.ts`), so a retry after a timeout never counts
  twice; changing a value makes a new key. The attempts live above the screens (one per
  activity, cleared on sign-out) and are settled by the mutation itself, so leaving while a log
  is on its way and sending it again still reuses the key. A double tap sends one request.
- Fields follow the schema's rules as the server applies them: a required field inside an
  optional object is required only once that object is filled in; an optional choice can be
  cleared. Required first, then the rest (JSONB loses key order; an `x-order` list wins). A
  failed submit moves focus to the first problem, a logged one to the moment's heading.
- Limits (`daily_limit_reached`, `cooldown_active`) show the server's words and the wait from
  `Retry-After`. On web, offline or without an answer, the log fails at once and everything
  entered stays on screen; on iOS and Android it goes into the offline queue (below).
- After a log: a success haptic on iOS/Android, and the moment: people = you + `others`, the
  shared impact from `together.impact` only when `includes_this_log` is true (else
  `others_impact` plus your own day, or no total), "your part" from `today`; no points, no ranks.
  Without counters (they timed out), a warm thank you.
- Password rules come from `GET /v1/auth/password-policy` (cached an hour; the usual rules if it
  can't load), and a refused password shows the server's `weak_password` message.

## Cheers, settings

- A cheer goes to everyone who did an activity today, never to one person: "Cheer the 12 people"
  (or "the 11 other people" when you did it too; no button when only you did). It's a toggle
  (`aria-pressed` on web, selected on mobile), optimistic, taken back with a second tap
  (`DELETE`), with a light haptic on mobile; a refused one goes back and says so. Only on Today,
  and not on unlisted activities. The feed's `others` and `cheered` (signed in) give the number
  and keep a cheer shown after a reload; if they're ever missing, it says "Cheer everyone".
- Cheers for you (`GET /v1/me/cheers`, last 30 days): "In the last 30 days, 31 cheers from 18
  people", then "12 people cheered your "Bike ride" on Monday", paged. Nobody cheered yet: a
  warm line and a way to Together.
- Settings save as they change: each control has its own mutation, optimistic; saves run one
  after another, and a refused one puts back only the fields it touched, to the last value the
  server confirmed, with the error next to that control. A double tap sends one save. Time
  zones come from `Intl.supportedValuesOf`, or the bundled list (`src/features/timeZones.ts`,
  `node scripts/time-zones.mjs`) on engines without it.
- Once you've cheered, the toggle stays (as "Take back your cheer") even if nobody else is
  left to cheer.

## Offline queue (iOS and Android)

- A log made offline, or that can't reach EcoRise (no answer, timeout), is saved with its
  content and its `Idempotency-Key`; the moment says "Saved, it'll be counted when you're back
  online." It shows under "Waiting to send" in Log, where it can be cancelled (after a
  confirmation) until it's on its way.
- Sent one at a time, in the order made, with the same key, when the device is online and the
  app in front (NetInfo and AppState through TanStack's online and focus managers), or with
  "Send now". A log the server already counted (its answer lost) is never counted twice.
- Every log says how long ago it was done (`done_seconds_ago`, ADR 0013): 0 when live, from the
  queue the age at that send (`src/offline/doneAgo.ts`), left out if it's negative or over 35 days.
- On replay: 422 or a retired activity marks that log "Not counted" with the reason (cancel
  it); 429 marks it "Not sent yet" with the wait and stops the round until the person sends it
  again; no connection, a timeout, a 5xx or a 401 stop the round and keep everything (it says
  it'll try again when the connection changes or the app comes back, and offers Send now).
  Nothing retries by itself in a loop. A log waiting for the person is skipped, so logs made
  after it can be counted before it. Logs added during a round go in the same round.
- The queueing happens in the log mutation itself (`useLogActivity`), so a log whose screen
  closed before the answer still lands in the queue with its key. If the phone can't write it
  (full, or the write failed), the form says so and keeps what was entered. Stored logs are
  checked one by one when loaded: a malformed one is dropped, the others kept.
- Tied to the person's id: cleared on sign-out and account deletion (Me warns first when logs
  are waiting); kept when the session merely expired, for the same person; another person
  signing in removes it unread. At most 50 logs (and 256 KB); a full queue says so.
- Storage: one file in the app's documents folder, encrypted with AES-256-GCM (expo-crypto); the
  key is random, per device, in the Keychain / Keystore (expo-secure-store,
  `AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY`). Not in secure-store itself: values there should stay
  around 2 KB, and a queue with notes (500 characters each) is bigger. Not AsyncStorage: it's
  plain text. Written to a temporary file and moved over, so a cut-short write can't damage it;
  a file that can't be read back is removed with its key. Clearing deletes the key first
  (crypto-shredding), then the file.
- Web has no queue: a browser tab is shared and short-lived. Opening the app offline isn't
  possible yet (known issue #39).

## Checks

```bash
make app-check   # typecheck, lint, unit tests (packages/ui and this app)
make app-build   # local test export against the stack: web (dist/), iOS/Android (dist-native/)
make app-e2e     # Playwright smoke test on web against the stack: sign up -> onboarding (and a
                 # favourite) -> Together -> log it -> the moment -> my impact in Me -> delete
                 # account; a cheer seen in another person's cheers; a setting kept after a
                 # reload; axe (WCAG 2 AA) on every screen
```

`make app-e2e` needs the stack (`make stack-up`; it allows `http://localhost:8081`); it builds
the web export, serves it on :8081 and runs Playwright (in its Docker image when Node isn't
installed). It adds its own activity with the admin login (`BBT_ADMIN_EMAIL` /
`BBT_ADMIN_PASSWORD`; the Makefile defaults to the local stack's dev super admin) and retires it
afterwards, so it passes on an empty catalogue and a full one. `E2E_SCREENSHOTS=/some/dir make app-e2e` keeps a screenshot of every screen, on a
320 px phone (light) and a desktop (dark).

Not here yet (see `docs/roadmap.md`): the community goal on Together, a password change in Me,
opening the app offline (known issue #39), Google and Apple sign-in, store releases (set up, but
waiting for the owner's accounts: [Releasing](../../docs/development.md#releasing)).
Notification choices are saved, but nothing is sent until push arrives (Phase 4).
