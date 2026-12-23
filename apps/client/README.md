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
| `/onboarding` | "You're counted, not named": anonymous (preselected) or shown by name; skippable | just signed up |
| `/together` (tab) | Shared counters with a period switch, what people did (counts only) | signed in |
| `/me` (tab) | Profile, privacy choice, email confirmation, data export, delete account, sign out (everywhere) | signed in |
| `/delete-account` | Deletion with the password | signed in |

Which screens exist depends on the session (`Stack.Protected` in `app/_layout.tsx`): a signed-out
person can't reach the tabs, a signed-in one is sent past the welcome screens.

## Running it

Node 22 and pnpm (Corepack) at the repo root, or the Make targets, which run in Docker when Node
isn't installed. The gateway must be running (`make stack-up`, :8080) and, for web, allow the
web origin:

```bash
GATEWAY_CORS_ALLOW_ORIGINS=http://localhost:8081 make stack-up   # once; or set it in your env
make app-web                     # web on http://localhost:8081, live reload
```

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
| `EXPO_PUBLIC_API_URL` | `http://localhost:8080` | The gateway's origin, without `/v1` (behind nginx: `https://host/api`). Inlined at build time: never put a secret in an `EXPO_PUBLIC_` variable. |

## Sessions (ADR 0008)

All in `src/session/`:

- **Access token: in memory only** (`Session`), never in storage, URLs or logs. Every call
  through `session.api` adds it; a 401 refreshes once and retries the call once; if the refresh
  is refused the person is signed out (`reason: "expired"`). Auth routes never trigger a refresh.
- **Web: the refresh cookie.** `X-Session-Mode: cookie` and `credentials: "include"` on login,
  refresh and logout (the API client does it). JavaScript never sees the refresh token, and
  nothing is kept in `localStorage` (`refreshStore.web.ts` is empty on purpose). Refresh is
  single-flight within the tab and across tabs (a Web Lock, `crossTab.web.ts`); a refresh that
  gets a 401 is tried once more, because another tab may just have rotated the cookie. Signing
  in or out is broadcast to other tabs (events only, never a token). A page load restores the
  session from the cookie.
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
src/format.ts        counts, impact in real units (metric/imperial), period phrases
test/                Jest + React Native Testing Library (no network: fetch is a mock)
e2e/                 Playwright smoke test against the local stack
```

Platform files: `x.ts` is iOS/Android, `x.web.ts` is web (Metro picks by platform).

## Checks

```bash
make app-check   # typecheck, lint, unit tests (packages/ui and this app)
make app-build   # web export (dist/) and the iOS/Android bundles (dist-native/)
make app-e2e     # Playwright smoke test on web against the stack: sign up -> onboarding ->
                 # Together -> Me -> delete account, with axe (WCAG 2 AA) on every screen
```

`make app-e2e` needs the stack with `GATEWAY_CORS_ALLOW_ORIGINS=http://localhost:8081`; it builds
the web export, serves it on :8081 and runs Playwright (in its Docker image when Node isn't
installed). `E2E_SCREENSHOTS=/some/dir make app-e2e` keeps a screenshot of every screen, on a
320 px phone (light) and a desktop (dark).

Not here yet (see `docs/roadmap.md`): logging activities and the together moment, cheers, the
offline queue, Google and Apple sign-in, EAS builds and store releases.
