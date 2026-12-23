# Frontend guidelines (web and mobile apps)

Rules for the EcoRise apps (Phase 3 onward). The `frontend` agent follows them, and `reviewer`
and `qa` check against them. Read `docs/product.md` first: the apps exist to make people feel
they're not alone and that their contribution matters. Every screen should feel like that.

Decided on 2026-12-22: **one Expo codebase for iOS, Android and web** (`docs/roadmap.md`), and
the visual direction in section 4, "warm, tactile, grounded". The tokens that implement it are in
`packages/ui/src/tokens.ts` (contrast checked in `packages/ui/test/tokens.test.ts`).

## 1. Stack and structure

- **One Expo codebase** (React Native + Expo Router) for iOS, Android and web, in a pnpm
  workspace: `apps/client`, `packages/api-client` (generated from the gateway's
  `openapi.json`), `packages/ui` (design tokens and shared components).
- **Styling:** NativeWind (Tailwind for React Native) driven by the tokens in `packages/ui`;
  no inline magic numbers or colours.
- **Data:** TanStack Query for server state (caching, retries, optimistic updates); local UI
  state in components; no global store unless a feature truly needs one.
- **TypeScript strict**, no `any`, no `@ts-ignore` without a comment saying why. API types come
  only from the generated client; never hand-write response shapes.
- **Separation:** screens compose components; data fetching and mutations live in hooks
  (`useTogetherToday`, `useLogActivity`) that wrap the API client; components stay declarative.
- **No unfinished code:** no `// TODO` placeholders in merged code. Anything deferred goes to
  `docs/known-issues.md` or the roadmap.

## 2. Talking to the API

- Base URL from config, all calls under `/v1`. Errors arrive as
  `{"error": {"code", "message"}}`: branch on `code`, show a human message, never the raw text
  of a 5xx.
- Lists are `Page` objects (`items`, `total`, `limit`, `offset`): paginate or virtualise.
- **Sessions:** web uses the refresh cookie (`X-Session-Mode: cookie` on login, refresh, logout;
  `credentials: "include"`); refresh is single-flight across tabs (Web Locks or
  BroadcastChannel) and retried once on 401 (ADR 0008). Mobile keeps the refresh token in
  `expo-secure-store` (Keychain/Keystore). Access tokens live in memory only: never in
  `localStorage`, `AsyncStorage`, URLs or logs.
- **Logging an activity** sends an `Idempotency-Key` (a UUID made when the user taps, reused on
  retry), so a retry or the offline queue never counts twice. Handle `429` from daily limits and
  cooldowns with the server's kind message and `Retry-After` (clamp any server value that feeds
  a timer or countdown: `setTimeout` fires at once above ~24.8 days).
- **Offline (mobile):** queue logs with their idempotency keys, show them as "waiting to send",
  replay in order when back online.
- Honour the user's settings: `units` (metric/imperial), `time_zone`, `language`.

## 3. Privacy in the UI

- Anonymous people are never named or pictured: an entry with `anonymous: true` shows a neutral
  placeholder, never initials (initials identify people).
- Show `avatar_url` only when the API returns it (public people). Fallback for public people
  without a picture: deterministic initials on a colour from the palette, derived from the
  display name.
- Never put personal data in URLs, analytics events or crash reports.
- Account deletion and export are easy to find in settings, with a clear confirmation step.

## 4. Visual identity

Avoid the generic: no default Material/Bootstrap look, no purple-blue gradients, no unstyled
library defaults.

**Direction (decided 2026-12-22): warm, tactile, grounded.** Think of a
well-made field notebook: paper-warm surfaces, ink-dark text, one living green accent, soft
organic shapes, numbers that feel like a shared tally rather than a scoreboard. Celebration is
communal ("you and 214 others"), never "you beat X".

- **Typography:** one expressive display face for headings and big shared numbers (Fraunces,
  a humanist serif), one highly legible UI face (Inter), and
  `tabular-nums` for every metric and counter. A strict type scale (e.g. 12/14/16/20/24/32/48),
  slightly tight tracking on large headings.
- **Colour tokens**, each with light and dark values, WCAG AA contrast checked:
  `surface`, `surface-elevated`, `border-subtle`, `text`, `text-muted`, `accent` (high contrast,
  the green), and semantic `success`, `warning`, `danger`, `info`. Nothing outside the tokens.
- **Spacing:** a 4 px base grid (4, 8, 12, 16, 24, 32, 48, 64). Layers separate with 1 px
  borders or tonal shifts, not heavy shadows.
- **Shape:** one radius scale (e.g. 6, 12, 20, full) used consistently.
- **Motion:** purposeful and short. Springs for sheets and modals, a slight scale on press,
  smooth layout transitions for lists, a gentle count-up for shared numbers. Respect
  "reduce motion" (system setting) by turning these off.
- Haptics on mobile for key moments: logging an activity, sending a cheer.

## 5. States every screen, list and form must handle

Before building a screen, write its **state matrix** (in the PR or the feature's doc):
rows are the states below, columns are what the user sees and can do.

1. **Loading:** skeletons matching the final layout, not spinners. Keep old data on screen while
   refetching.
2. **Empty:** never a blank screen. An icon or small illustration, one sentence, and the next
   step ("Log your first activity", or "Clear filters"). Empty community numbers say "Be the
   first today", not "0".
3. **Error:** timeouts, 4xx, 5xx and offline each get an inline message near what failed, with a
   one-tap Retry. A failure in one panel doesn't blank the screen (error boundaries per panel).
   `503 avatars_unavailable`/`avatars_busy` say "try again in a moment".
4. **Optimistic updates:** cheers, toggles and deletions update at once and roll back with a toast
   if the server refuses. Logging an activity shows the "together" moment as soon as the server
   confirms (it carries the real counts).
5. **Data extremes:** long names and activity titles wrap or truncate with the full text
   available (tooltip on web, long-press or detail on mobile); huge numbers formatted with the
   locale (1.2k, 3.4 t CO₂); missing pictures fall back as in section 3; long lists paginate or
   virtualise.
6. **Forms:** validate on blur and on submit with inline, human messages; the submit button is
   disabled while a request is in flight (no double submit); warn before leaving with unsaved
   changes; server validation errors map back onto their fields.

## 6. Platform rules

- **Web:** fluid from 320 px to ultrawide; nothing hover-only (every hover action has a tap
  equivalent); works with the keyboard alone.
- **Mobile:** respect safe areas (notch, home indicator), avoid the keyboard
  (`KeyboardAvoidingView` or equivalent), native back gestures and navigation, pull to refresh
  on lists.

## 7. Accessibility

- Full keyboard navigation on web: Tab order follows the layout, Escape closes modals, Enter
  submits; focus is trapped in modals and returned afterwards; visible focus rings.
- Screen readers: every interactive element has a role and an accessible label; counters
  announce changes politely; images have alt text (decorative ones are hidden).
- Touch targets at least 44 × 44 pt. Text scales with the system font size without breaking.
- Contrast AA in both themes, checked from the tokens, not by eye.

## 8. Security hygiene

- Render user text as text (no `dangerouslySetInnerHTML`, no HTML from the API); links from users
  are not followed automatically.
- No tokens, emails or personal data in storage other than `expo-secure-store` (mobile) and the
  httpOnly cookie (web), and never in URLs, logs or analytics.
- Uploads (profile pictures) go to `PUT /v1/users/me/avatar`; the server re-encodes them, but
  still check size and type before sending so the user gets a fast, friendly error.

## 9. Testing

- Unit and component tests (Jest + React Native Testing Library) for hooks and every state of
  the state matrix.
- End-to-end: Playwright for web, Maestro for mobile, against the local stack (gateway on :8080),
  covering sign-up, logging an activity, the together moment, cheers, privacy settings and
  account deletion.
- Accessibility checks in CI (axe for web) and a manual screen-reader pass per feature.
- Visual check in light and dark mode, at 320 px and on a small and a large phone.
