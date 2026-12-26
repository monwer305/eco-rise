# Frontend guidelines (web and mobile apps)

Rules for the EcoRise apps (Phase 3 onward). The `frontend` agent follows them, and `reviewer`
and `qa` check against them. Read `docs/product.md` first: the apps exist to make people feel
they're not alone and that their contribution matters. Every screen should feel like that.

Decided on 2026-12-22: **one Expo codebase for iOS, Android and web** (`docs/roadmap.md`).
The visual direction in section 4, "fresh, kind, together", replaced the first one ("warm,
tactile, grounded") on 2026-12-23, after the owner found the app too plain. The tokens that
implement it are in `packages/ui/src/tokens.ts` (contrast checked in
`packages/ui/test/tokens.test.ts`).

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
- **Before refreshing on a 401,** compare the access token the request was sent with to the
  current one: if it changed meanwhile (another call refreshed), retry with the new token without
  refreshing. A refresh rotates the refresh token, so needless refreshes cost a rotation each and,
  on mobile, a refresh that times out after the server rotated loses the stored token. On web,
  retry a refused refresh only after waiting for another tab's refresh (its rotation may have
  raced); a plain expired session makes exactly one refresh call. The cross-tab lock wait has a
  time limit, so a frozen tab can't block refreshes.
- **Never retry a request across sessions:** if the person signed out (or someone else signed
  in) while a request was in flight, its 401 is returned as is, never resent with the new
  person's token (a session generation counter, not the token alone, decides).
- **Bound the whole startup path, not one request:** add up lock waits, retries and timeouts on
  the way to the first screen and state the worst case in the app README (review found ~50 s).
- **Timeouts cover the whole response, body included,** not just the headers: a download that
  stalls halfway must end as a timeout, not a spinner.
- **Offline vs unreachable:** say "you seem to be offline" only when the device says so; when it's
  online but the gateway doesn't answer, say EcoRise can't be reached.
- **Limits:** say how long to wait once (the server's words for a specific limit, or ours plus the
  `Retry-After` wait), never both.
- **Logging an activity** sends an `Idempotency-Key` (a UUID made when the user taps, reused on
  retry), so a retry or the offline queue never counts twice. Handle `429` from daily limits and
  cooldowns with the server's kind message and `Retry-After` (clamp any server value that feeds
  a timer or countdown: `setTimeout` fires at once above ~24.8 days).
- **Never put idempotency, queueing or rollback in per-call `mutate(vars, {onSuccess,onError})`
  callbacks: they are skipped after unmount; put them in the hook's options (reviewed twice).**
  A key settled there stays "current", a log queued there is lost if the screen closes first,
  and a key kept in the screen's state is lost on leaving (coming back makes a new key and
  counts twice). Keep the attempt above the screen (keyed by activity and content) and settle
  or queue in the mutation itself (`mutationFn`, `useMutation`'s `onSuccess`/`onError`);
  per-call callbacks only update what's on screen.
- **Numbers shown after a write come from fields documented to include that write** (e.g. the
  log response's `today`, `others` + you, `together.impact` only with `includes_this_log`), never
  from counters that may or may not have caught up; when none is documented, add your own part
  yourself or word it so it can't be wrong.
- **Offline (mobile):** queue logs with their idempotency keys, show them as "waiting to send",
  replay in order when back online. The queue is personal data: tie it to the person's id,
  clear it on sign-out and deletion, keep it encrypted (a key in the secure store), cap it, and
  never retry a refused (4xx) item by itself (`apps/client/README.md`, "Offline queue").
  Clearing encrypted storage deletes the key first.
  Guards against double submit use a ref set synchronously in the handler, never rendered or
  mutation state: two events in one task both pass a state check (QA, PR 3).
- Honour the user's settings: `units` (metric/imperial), `time_zone`, `language`.
- **Days from the API are UTC days:** date-only fields (a goal's `starts_on`/`ends_on`, a cheer's
  day, `since`) are the API's UTC days, not the device's local dates: compare them with today's
  UTC date ("12 days to go", "today") and show them with `timeZone: "UTC"`.

## 3. Privacy in the UI

- Anonymous people are never named or pictured: an entry with `anonymous: true` shows the
  neutral sprout placeholder, never initials (initials identify people).
- Show `avatar_url` only when the API returns it (public people). Everyone else (anonymous
  people, public people without a picture, a picture that fails to load) gets the same default:
  one neutral sprout mark on a soft green tint. No initials and no colour of their own, so nobody
  is set apart by how they're drawn.
- Never put personal data in URLs, analytics events or crash reports.
- Account deletion and export are easy to find in settings, with a clear confirmation step.

## 4. Visual identity

Avoid the generic: no default Material/Bootstrap look, no purple-blue gradients, no unstyled
library defaults.

**Direction (decided 2026-12-24, replacing the mint-to-sky "fresh, kind, together"): Forest &
Lime.** A confident, modern green, like a park in full sun: grown-up and alive, still calm. A
deep forest hero band holds the shared number in bright lime, on a flat warm off-white page
with white cards; sky, sun and leaf tints are used sparingly for categories. Dark mode is a
night forest with the same lime, not a grey copy of light. Rounded shapes and quiet shadows keep
it friendly; motion eases in and settles. It celebrates people, not scores: no confetti, badges,
targets or glossy rewards. Every colour meaning is backed by an icon and a label, and text always
meets WCAG AA. Celebration is communal ("you and 214 others"), never "you beat X".

- **Colour:** one green family and at most three tints (sky `#1C5E94`, sun `#7F4E00`, leaf
  `#2A6410`, each on its own soft chip). Primary actions are a forest fill (`primary` `#163300`)
  with a lime label (`onPrimary` `#9FE870`, 9.45:1); dark mode swaps them (lime fill, forest
  label). The leaf green (`accent` `#2A6410`, dark `#AEEB85`) is for text, links, focus rings and
  the big numbers off the band. No red except real errors (`danger`). Tokens, each with light and
  dark values: `surface`, `canvasFrom`/`canvasTo` (the page canvas), `surfaceElevated`,
  `surfaceSunken`, `borderSubtle`, `borderStrong`, `text`, `textMuted`, `accent`, `accentSoft`,
  `primary`, `onPrimary`, `success`, `warning`, `danger`, `onDanger`, `info`, `sky`/`skySoft`,
  `sun`/`sunSoft`, `leaf`/`leafSoft`, `fieldFrom`/`fieldTo` (the soft colour field),
  `band`/`bandTo`/`onBand`/`bandAccent`/`meadow`/`bandTrack` (the hero band),
  `selected`/`onSelected` (a selected segment), `goalFill`/`goalTrack` and `shadow`. The page is a
  **canvas** behind every screen (`Canvas`, drawn by `Screen` behind its scroll view), flat today:
  light warm off-white `#F6F7F2` (owner's choice, 2026-12-25), dark night forest `#0F1D09`
  (`canvasFrom` = `canvasTo` = `surface`). Light cards are white, only 1.08:1 against the page, so
  their edge sets them apart: a 1 px `#D5DBCB` hairline (1.32:1 on the page, 1.42:1 on the card)
  and a quiet shadow in the forest ink `#132A0B`. A white layer on the page always needs both.
  Dark cards `#1E3115` stand out by their fill (1.25:1). Wells `#ECEFE6` / `#08120A`. The side
  navigation is a card-coloured strip (`surfaceElevated`: white, dark `#1E3115`) with a hairline
  on its edge, as in the design the owner approved. A disabled button is a `surfaceSunken` well
  with `textMuted` text, not a faded fill. Nothing outside the tokens.
- **Contrast** is checked in a test, in both themes: text 4.5:1 on every surface it can sit on
  (including both ends of the soft field, its worst points, and every tint), icons and control
  borders 3:1, the focus ring 3:1.
- **Gradients** only as soft backgrounds behind text: the low-contrast `SoftField`, and the
  **hero band**, a single-hue green gradient at the top of Together and Me (light deep forest
  `#163300` to `#1F4A0C` with near-white `#F3FBE8` text, worst 9.68:1, the big number in lime
  `#9FE870`, 6.98:1; dark `#1E4510` to `#275A14`, brighter than the page so it doesn't sink, same
  ink and lime, 7.73:1 and 5.57:1). The meadow is a darker hill (`#2B5A14`, dark `#163300`) with
  lime sprouts. The period switch on the band is a light pill (`bandTrack` `#F3FBE8`, dark
  `#0F2606`) with `text` labels and a forest (dark: lime) selected segment. On the band, secondary
  lines are `onBand` one type step smaller, never grey. Never on buttons, a number's fill or
  progress; no neon, metallic or green-to-gold "reward" sweeps.
- **Together's scene** (`MeadowScene`): three hills (`meadowFar`, `meadowMid`, `meadow`), one sprout
  per so many people, grass and flowers, and the moon (dark) or sun (light) in the band's top-right
  corner, or beside the big number while the impact tiles stand in that corner. 240 px high on wide
  screens, 140 on phones, plus the caption, reaching 64 / 14 px up
  behind the words. Only the sprouts count anything: grass and flowers are decoration, always the
  same, never a count or a reward. A sprout's place comes from its index, so it never moves when
  others arrive. While loading, with an error or with nobody yet, the hills, grass and flowers are
  there without sprouts or caption. The moon and sun leave out narrow phones (under 375 px) and
  large text, where words could reach them.
- **Categories:** each has an icon and a label (`CategoryBadge`), never colour alone; the tints
  repeat (there are only three), the icons tell them apart.
- **One shared goal, no other targets:** the only progress bars are one per **circle challenge** (its
  card on the circle's page, for everyone in it together) and the **community goal** card on
  Together, under the band (on wide screens, at the top of the numbers' column; hidden when there's
  no goal): one flat `goalFill` bar in a `goalTrack` well (`ProgressBar`: a progressbar with min,
  max, now and the amounts as its value text). What we did leads ("6.4 t CO₂ saved together",
  subheading, accent; "42 kg CO₂ saved together" while it would round to 0 t, never a rounded 0), then
  "of our 10 t goal · 12 days to go" (small, muted; days left in gentle
  words, "Ends tomorrow", "Last day", never a countdown), all in the person's units. Reached: "We
  did it: 10.4 t CO₂ together" in a band strip; ended short: "Together we saved 8.2 t CO₂", then
  "82% of our 10 t goal. Thank you, everyone who joined in." ("Less than 1%", never a rounded 0%), never shame. Aggregates only: no
  names, no "your share". After a log, the "Your part" line ends ", added to our goal" while the
  goal is in progress (or this log reached it).
  No other bars, rings or fills that imply a target. Collective visuals only grow and have no "remaining" part: the **meadow** at the foot of
  Together's band, a hill with one sprout per fixed number of people (1, 2, 5, 10, 20, 50…, at
  most 40 sprouts) and a small seed for the rest, each sprout in a place of its own derived from
  its index (it never moves when others arrive). Its caption is only "Each sprout is 10 people"
  (the number is right above it); screen readers hear one sentence ("481 people took part so far,
  shown as a meadow. Each sprout is 10 people.").
- **A circle's meadow** (`Meadow`): one plain hill, its crest near the top of its box, where a
  sprout is a number of what the challenge counts ("Each sprout is 5 bike rides"), never a person.
  The unit comes from the target, not the count (`fieldUnit(target, 40)`), so a sprout never changes
  its worth. With fewer than 7 sprouts, tufts of grass (`tufts`: `bandAccent` at 40%, blades without
  leaves, 10-14 px) stand where the next ones will grow, two each; a sprout takes the place of its
  own and nothing else moves. They are decoration: never explained, never read out, never "to go".
  No number to show: only grass, no caption. Together has no tufts.
- **The hero band** is as tall as its content (nothing stretches in it; only from 1220 px does it
  always keep room for two rows of impact tiles, so the page under it stays still when they change). On
  Together: the title at heading 22, a one-line intro at small 13, the period switch, the number
  at the `hero` step (60/64, phones 52/56, tracking -1.8/-1.5; ExtraBold, lime, tabular; it grows
  with system font size up to 1.3x and, on iOS/Android, shrinks to fit its line), 12 px, then
  "people took part …" at subheading 17 semibold and one small line; 16 px (phones) or 24 px (wide) before the meadow. On a phone the band takes about 60% of the
  screen at most, so the hill and the top of the first metric card show above the tab bar.
- **Small numbers** (ADR 0016): people, others and cheers always show. While `amounts_shown` or
  `progress_shown` isn't true (missing counts as not), `logs`, `impact` and `progress` are stand-ins:
  never show, add up or compare them (`shownImpact` in `src/format.ts`). Say why only when fewer
  than three people are there ("Totals show once three people have joined in."): amounts can be
  hidden with more. No empty tile, bar or 0 in their place.
- **Whole trees:** trees are whole things: shown floored to an integer ("2 trees planted", never
  "2.5"), and a total under one tree shows nothing for that metric (like a metric at 0), in every
  list, tile, the moment after logging and any goal amount (`shownAmount`, `hasImpact`).
- **Impact tiles** (`ImpactTile`): the one place a card is a full tint, a fixed colour per metric
  (`impactCo2`, `impactWater`, `impactWaste`, `impactTrees`) with `onImpact` text; only metrics with
  something to show. Under the band, two in a row (an odd last one goes across), one row from
  1080 px. From 1220 px they stand in the band instead, on its right (404 px wide, two in a row,
  138 px high); with none, that side is sky. They aren't controls: hovering only lifts them.
- **Activity tiles** (`ActivityTile`), directly on Log's page, no card around them: a picture on its
  category's tint (chosen by words in the title, else the category's icon; an unknown category gets
  the sprout on green), a low hill behind the title, and the category under it, never on the hill (too
  little contrast). Titles are never cut: the tile grows. Descriptions are on the form, and search
  still matches them. "Your favourites" come first, in smaller tiles without the category's name:
  four in a row on wide screens, the others three; two on phones; one under 340 px or with text over
  1.3 times. The first 8 favourites (phones 4) and 24 activities show, then "Show all 60", which
  moves focus to the first new tile.
- **Comparisons:** one honest comparison at a time, worded "about", with its source a tap away
  ("How we work this out"). Today only CO₂ as distance not driven by an average car (0.17 kg
  CO₂e per km, UK DESNZ/Defra conversion factors).
- **Illustration and icons:** our own simple vector drawings (`packages/ui`, react-native-svg),
  bundled, no third-party runtime fetch: the category and metric icons, the sprout mark, the
  morning scene for welcome, onboarding and Circles.
- **The meadow under the log form** (`MeadowGround`): one low hill, always with the same plants, and a
  count of nothing. In the moment after logging, your own sprout stands in its middle (a seed while
  the log waits to be sent); the others go when you're the first today. Me has a lower one under your profile, always with as many plants.
- **Selection:** a segmented switch is a full-width pill track (`surfaceSunken`, on the band
  `bandTrack`) with equal segments, one line each in small 13 semibold: visible labels are short
  ("Today", "Week", "Month", "All time") and the full name ("This week") is the accessible label,
  so nothing clips or scrolls at 320 px. The selected segment is a flat `selected` fill (forest,
  dark: lime; 3:1 or more against both tracks, in both themes) with `onSelected` text, no border
  or shadow; others are transparent. Tabs show
  their selected state by the label (accent, semibold) and the icon, never an extra ring. The
  focus ring (2 px, 2 px outside the control) shows only for keyboard focus (`:focus-visible` on
  web). Quiet text links that start a line ("Back", "Change favourites") line up with the content
  edge (`Button inline`: no side padding, the 44 pt target kept). On the log form and the moment after it,
  which have no tab bar, a decorative chevron stands before "Back" (`BackButton arrow`); everywhere
  else it's the plain word.
- **Typography:** Figtree (SIL OFL, `@expo-google-fonts/figtree`), a friendly open geometric
  sans, for everything: ExtraBold for the big shared numbers and the title, Bold for headings,
  SemiBold for labels, Regular for body text; `tabular-nums` for every metric and counter. Type
  scale 12/13/15/17/22/28/44, slightly tight tracking on large text, plus `hero` (60, phones 52)
  for the band's big shared number only. Figtree replaced Plus Jakarta
  Sans on 2026-12-23: that face's space is 0.17 em and words ran together on every platform
  (a web-only `word-spacing` patch can't fix iOS and Android); Figtree's is 0.23-0.25 em (measured
  with fontTools, `hmtx` of the space glyph). Measure the space of any new face before adopting
  it (at least 0.23 em); the e2e checks words still have room.
- **Spacing:** a 4 px base grid (4, 8, 12, 16, 20, 24, 32, 40, 48, 64), one rhythm everywhere.
- **Depth and shape:** cards are a white (night: forest green) layer with a 1 px hairline and a
  quiet two-part shadow. Radius scale 8, 14, 20, 28 and full; buttons, segmented
  controls and chips are pills.
- **Layout:** phones get a bottom tab bar with Log as a raised 56 px green button (`sizes.tabAction`;
  the owner chose this size on 2026-12-25, over the 38 px in the approved images). Log is the main
  action; Together stays the landing tab. From 900 px wide, a side navigation with the
  EcoRise mark and Log as a filled pill, also beside the log form and the moment after it (on
  phones these have the back arrow and no bottom bar). The order is Together, Circles (only while circles are
  switched on), Log, Me. Pages go up to 1080 px with two columns where it helps. Never a
  phone column in the middle of a desktop screen.
- **Motion:** answers a person (touch, pointer, keyboard focus, scroll) or marks an arrival (a
  screen opening, a period changing, a log counted). It eases in and settles; it never bounces,
  shakes, sparkles or loops, and it ends within 5 seconds. Allowed: a slight scale on press; a lift
  of up to 3 px and a small icon movement on hover or focus; sheets that slide in (fade on wide
  screens); count-ups for shared numbers; the community goal's bar easing to its value; and in the
  meadow, sprouts growing in, leaning from a pointer or finger, one breeze on first opening, hills
  shifting up to 12 px with scroll, and a seed that falls and grows after logging. Animate only
  transform and opacity; colours switch at once. Loading skeletons may pulse while they wait. Motion
  stops off screen and never delays words or controls. With "reduce motion", show the finished state
  at once. Nothing depends on hover.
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
   confirms (it carries the real counts). A toggle stays visible while its state is on (so it
   can be turned off, even when what made it appear is gone). Saves of one resource go one after
   another, and a refused one rolls back to the value the server last confirmed.
5. **Data extremes:** long names and activity titles wrap or truncate with the full text
   available (tooltip on web, long-press or detail on mobile); check every text row at 320 px
   with an 80-character unbroken word (flex children need `min-w-0`; the ui `Text` wraps
   anywhere on web; big headings cap at 3 lines); huge numbers formatted with the
   locale (1.2k, 3.4 t CO₂); missing pictures fall back as in section 3; long lists paginate or
   virtualise.
6. **Forms:** validate on blur and on submit with inline, human messages; the submit button is
   disabled while a request is in flight (no double submit); warn before leaving with unsaved
   changes; server validation errors map back onto their fields. A failed submit moves focus to
   the first field with a problem; a successful one moves it to the result (its heading).
   Required fields are marked for assistive tech (`aria-required`), invalid ones are marked and
   tied to their message (`aria-invalid`, `aria-describedby`), custom controls (chip groups)
   included.

## 6. Platform rules

- **Web:** fluid from 320 px to ultrawide; nothing hover-only (every hover action has a tap
  equivalent); works with the keyboard alone.
- **Mobile:** respect safe areas (notch, home indicator), avoid the keyboard
  (`KeyboardAvoidingView` or equivalent), native back gestures and navigation, pull to refresh
  on lists.

## 7. Accessibility

- Full keyboard navigation on web: Tab order follows the layout, Escape closes modals, Enter
  submits; focus is trapped in modals and returned afterwards; visible focus rings.
- Custom radio groups (segmented switches, choice cards) follow the ARIA radio pattern: one Tab
  stop per group (the checked radio), arrow keys move and select, Space selects, Home/End jump
  to the ends (`useRadioGroupKeyboard` in `packages/ui`).
- A full-screen overlay (opening, "can't reach EcoRise") makes what's behind it inert: nothing
  behind it can take focus or be read out (`inert` on web, `aria-hidden` everywhere).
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
- **One-time tokens in URLs** (`/reset-password?token=`, `/verify-email?token=`): the screen
  moves the token into state on its first render and strips it from the route and the address
  bar (`history.replaceState`), so it isn't left in history, bookmarks or a `Referer`
  (`useOneTimeToken`). The web HTML sets `<meta name="referrer" content="no-referrer">`.
- **Emailed links into the app are https app links** (iOS Universal Links, Android App Links),
  never a custom scheme (`ecorise://`), which any installed app can claim. Until the domain is
  set up they open the web app (`docs/known-issues.md`).
- **Release builds need an https gateway URL:** a production export fails without an https
  `EXPO_PUBLIC_API_URL` (`apps/client/api-url.js`); http is allowed only for `localhost` in
  local test builds that set `ECORISE_LOCAL_API=1`.
- **Files with personal data on the device** (the data export) go in a randomly named folder in
  the cache, are deleted after sharing, and leftovers are deleted at launch.

### Security headers the web host must set

The web export is static files; whatever serves them (CDN, nginx) must send:

| Header | Value |
|---|---|
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: <picture host>; font-src 'self'; connect-src 'self' <gateway origin>; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'` |
| `Referrer-Policy` | `no-referrer` |
| `X-Content-Type-Options` | `nosniff` |
| `Strict-Transport-Security` | `max-age=63072000; includeSubDomains` (https only) |
| `Cache-Control` | `no-store` on `/reset-password` and `/verify-email` (they're opened with one-time tokens) |

- The export has no inline scripts, so `script-src 'self'` needs no hash; react-native-web
  injects its styles at run time, hence `style-src 'unsafe-inline'`. If a future Expo version
  inlines a bootstrap script, add its `sha256-...` hash rather than `'unsafe-inline'`.
- `e2e/serve.mjs` (local testing only) sends these headers, so the e2e test proves the app runs
  under them.

## 9. Testing

- Unit and component tests (Jest + React Native Testing Library) for hooks and every state of
  the state matrix.
- End-to-end: Playwright for web, Maestro for mobile, against the local stack (gateway on :8080),
  covering sign-up, logging an activity, the together moment, cheers, privacy settings and
  account deletion.
- Accessibility checks in CI (axe for web) and a manual screen-reader pass per feature.
- Tests that use fake timers restore real ones in `afterEach`, so a failing test can't leave the
  next ones on fake time.
- Visual check in light and dark mode, at 320 px and on a small and a large phone.

## 10. Before handing back (checklist)

Besides the agent's own checklist, check these; each comes from something that shipped wrong.

- **A selected, on or checked state needs 3:1 against what is next to it, or a cue besides
  colour; put every state fill in `contrastPairs`** (`packages/ui/src/tokens.ts`), against each
  background it can sit on, in both themes. The flat period switch shipped at 2.1:1 because the
  pair wasn't in the test.
- **Pure helpers that loop or divide on a number from the API guard NaN, Infinity and <= 0**,
  and have tests for them (0, a negative, NaN, Infinity, a huge value). `fieldUnit` hung the
  render on NaN.
- **Every overlay, sheet or dialog has an e2e step that opens it by keyboard and runs axe, and
  focus moves into it on open and back on close.** The Sheet's scrim took focus with a
  prohibited `aria-label`, and the axe pass never opened it.
- **Run axe only after state transitions settle, and never fade a fill under text that changes
  colour at once.** CI caught white text on a still-fading segment track (the fill took 150 ms,
  the label switched instantly). The e2e's `check` waits for finite animations to finish; a
  control whose text and background change together swaps both in the same frame.
- **An e2e that creates public data (a community goal, an activity) refuses to run against a
  non-local stack, cleans up in `finally`, and says in its header what's left if the run is
  killed** (and how to clear it). A goal for "today" is seen by everyone using that stack.
