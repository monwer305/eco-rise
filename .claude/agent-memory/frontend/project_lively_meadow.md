---
name: lively-meadow
description: Traps met while building the lively meadow, seed drop and impact tiles (2026-12-25)
metadata:
  type: project
---

- A component that appears only once data is there must get the query as a prop, not call the query hook: with
  `staleTime` 0 the new observer fetches a second time on every load.
- The client's jest setup turns reduce motion on; a test of motion mocks `isReduceMotionEnabled` to false and must not
  call `jest.restoreAllMocks()` (it undoes the setup for the tests after it).
- Motion that plays once on arrival is decided by a component mounted earlier (the form), because the setting is null
  at first. One `Animated.Value` as the clock, everything interpolated from it: cut short means set it to 1.
- `className` margins off the spacing scale (`mr-40`) are dropped silently: use `style`.

**Why:** each of these cost a failed run or a hidden bug. **How to apply:** check them when adding motion or splitting a
panel. See [[app-stack-gotchas]], [[fast-local-runs]].
