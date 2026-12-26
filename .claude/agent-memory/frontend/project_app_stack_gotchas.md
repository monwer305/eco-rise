---
name: app-stack-gotchas
description: Non-obvious traps in the EcoRise Expo SDK 58 / RN-web / NativeWind / RNTL 14 setup (apps/client, packages/ui), found while building PRs 1-3
metadata:
  type: project
---

Built on branch feature/app-foundation (2026-12-22/23). Things that cost time and will again:

- Exact versions: take them from `expo/bundledNativeModules.json` of the pinned expo (SDK 58:
  RN 0.88.2, React 19.3.0, reanimated 4.7.1 + worklets 0.13.3), not npm `latest` (RN 0.89 is
  latest but SDK 58 wants 0.88).
- pnpm isolated node_modules: NativeWind's JSX transform imports
  `react-native-css-interop/jsx-runtime`, so the app (and packages/ui for jest) need
  `react-native-css-interop` as a direct dependency or Metro can't resolve it.
- react-native-web 0.21 ignores `accessibilityState` (checked/disabled/busy never reach the
  DOM). Use `aria-checked`, `aria-disabled`, `aria-busy` props; RNTL matchers read them too.
- A View with `accessibilityLabel` but no role is an axe `aria-prohibited-attr` on web: give it
  a role (`progressbar` for loading regions, `img` for the Tally on web).
- RNTL 14: `render`, `fireEvent`, `act` are async (await them); needs `test-renderer` 1.3 for
  React 19.3; `getByRole` only finds accessible elements (a non-accessible View with a role
  isn't found: assert the prop via testID).
- Expo Router 58: `Tabs` from `expo-router/js-tabs` (the root export is deprecated);
  `Stack.Protected guard=` drives signed-in/out routing.
- Jest/Expo and pnpm on /mnt/c are slow (a full app jest run ~5 min, web export ~3.5 min):
  run single test files while iterating, long jobs in the background.
- Old Stack screens stay in the DOM on web: Playwright locators must be scoped
  (`getByTestId(screen)`, `exact: true` labels).
- An effect that lists a whole context value (`onboarding`) in its deps re-runs whenever that
  value changes: the "signed out, reset onboarding" effect cancelled the onboarding that sign-up
  had just started. Destructure stable `useCallback` functions into the deps instead.
- The js-tabs default bar height clips the label at 12px (label line-height "normal" in a 48px
  bar): set the bar height from tokens (touch + caption line height) plus the bottom inset.
- RN-web Pressable presses on Space only for role="button": radios need their own Space handling
  (`useRadioGroupKeyboard`). Pressable forwards `tabIndex` and `onKeyDown` on web; RN 0.88 View
  refs are `ComponentRef<typeof View>`, not `View`.
- Expo web HTML template: `apps/client/public/index.html` (used by `expo export` for output
  "single"). The export has no inline scripts, so CSP `script-src 'self'` works.
- `expo export` runs metro.config.js with NODE_ENV=production: the https gateway-URL guard
  lives there; local builds need `ECORISE_LOCAL_API=1 EXPO_PUBLIC_API_URL=http://localhost:8080`.
- Jest "worker failed to exit": TanStack Query gc timers; use `gcTime: Infinity` in test clients.
  Attach `expect(p).rejects` before advancing fake timers, or the rejection is unhandled.
- `packages/api-client` is consumed from its `dist/`: after a new openapi.json, rebuild it
  (`pnpm --filter @ecorise/api-client build`) or the app's typecheck misses new schemas.
- A file `Foo.tsx` next to `foo.ts` breaks tsc (TS1149, case-only difference): name them apart.
- TanStack mutations pause while offline (default `networkMode: "online"`): the button spins
  forever. Use `networkMode: "always"` when offline must fail at once (log, favourites).
- Jest's cache is in the container's /tmp, so every Docker run is cold: the first render test
  of a file can take 20+ s (testTimeout is 60 s); a later test in the same file then looks
  broken because the timed-out one is still running.
- eslint `react-hooks/immutability` refuses writing into a ref passed as a prop
  (`props.ref.current[key] = x`): pass a register callback made with useCallback instead.
- Text-input focus isn't observable in jest-expo (TextInput is mocked): assert focus moves in
  the Playwright e2e (`toBeFocused`), and native screen-reader focus via
  `AccessibilityInfo.sendAccessibilityEvent`.
- RN-web ignores `accessibilityElementsHidden`: an ActivityIndicator inside a button needs
  `aria-hidden` or axe flags an unnamed progressbar.
- activity metadata_schema is JSONB: property order is lost (known issue #38).
- `jest.mock(path, factory)` is hoisted above the file's `const`s, and the app imports the
  mocked module first: a factory returning a `mockX` const gets `undefined`. Build the fake
  inside the factory and read it back with `jest.requireMock`. Parameter properties
  (`constructor(readonly x)`) inside a factory are refused as out-of-scope variables.
- expo-crypto 58 has AES-GCM (`aesEncryptAsync`, `AESEncryptionKey`; strings must be base64,
  pass Uint8Array). `generate()`/`import()` are typed as the native base class, so lint's
  `no-unsafe-class-instance-assignment` fires on the documented usage (scoped disable).
- `aria-pressed` isn't in RN's prop types (RN-web renders it): `Button` has `pressed` for
  toggles (aria-pressed on web, aria-selected on native).
- Optimistic updates that `await cancelQueries` first aren't visible right after
  `fireEvent.press`: assert them in `waitFor`.

- Local e2e once tested the wrong app: Playwright's `reuseExistingServer: true` reused a
  `make app-web` dev server someone left on :8081 (the reset-link address-bar test fails there).
  It's now `false`. If :8081 is someone else's, don't stop it: run Playwright in its own
  network namespace (container without `--network host`, serve.mjs on its own :8081, a tiny TCP
  forwarder from the container's 127.0.0.1:8080 to `host.docker.internal:8080`; the gateway
  still sees Origin http://localhost:8081).
- Playwright role names match as case-insensitive substrings: `name: "Me"` also hits "Log
  something good". Use `exact: true` (or an anchored regex), and escape titles in `RegExp`.
- On a used stack (`make seed` + many e2e runs), `/v1/community/activities` has hundreds of
  retired items (known issue #43): a new activity is pages down; the e2e pages with Show more.
- react-native-svg 15.16.0 is SDK 58's; RN 0.88 `boxShadow` style strings work on native and
  web; NativeWind `web:` variants compile to real CSS on web (transitions).
- RNTL `getByTestId`/`getByText` skip `accessibilityElementsHidden` elements: pass
  `{ includeHiddenElements: true }` for decorative ones.

**How to apply:** check these before debugging a similar failure in apps/ or packages/ui.
Related: [[api-client-tooling]]

- RN-web leaves Enter on `role="link"` to the browser: without an `href` the key does nothing (a
  click works, axe passes). Use expo-router's `<Link asChild>`, and press Enter in the e2e.
