---
name: activity-tiles
description: Traps met building Log's picture tiles (2026-12-26) - wrap alignment, grid widths, focus outline, scroll in e2e
metadata:
  type: project
---

- react-native-web sets `align-content: flex-start`: a `flex-wrap` row with a min height puts its one line at the top
  (headings sat 8 px high and jumped when a button appeared). Add `content-center`.
- Grid columns with gaps that work on native too: percent-wide cells with half the gap as side padding, negative margin
  on the row (`ActivityTiles`). Percent widths plus `gap` overflow.
- Our controls get the browser's black outline inside our focus ring; `ActivityTile` turns it off with
  `web:outline-none`, the older ones still have it.
- Measuring a lift in e2e: read the transform, not `getBoundingClientRect` (focus scrolls a phone page).
- `getByRole` over 200 tiles is slow and times out when other agents load the machine: use `getByLabelText`, and
  `jest --maxWorkers=4`.
- In e2e, something that moves to another parent at a breakpoint (impact tiles into the band at 1220 px) is off the page
  for a moment, and `boundingBox()` then gives null: first wait for it inside its new parent. It passed locally and
  failed in CI (PR #163).

**Why:** each cost a failed run or a look-again round. **How to apply:** new grids, headings with a side link, focus tests.
See [[fast-local-runs]], [[lively-meadow]].
