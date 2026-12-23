---
name: app-stack-gotchas
description: Non-obvious traps in the EcoRise Expo SDK 58 / RN-web / NativeWind / RNTL 14 setup (apps/client, packages/ui), found while building PR 1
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

**How to apply:** check these before debugging a similar failure in apps/ or packages/ui.
Related: [[api-client-tooling]]
