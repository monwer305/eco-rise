---
name: canvas-gradient
description: Page canvas gradient (2026-12-23, feature/app-canvas-gradient) replacing the flat sage page; whole-trees display rule; sunken token deviation from designer
metadata:
  type: project
---

- The owner found the sage page #E6F0E4 dull; designer option B: `canvasFrom`/`canvasTo` vertical
  gradient (light #CFF0DC to #D6ECF6, dark #0C2619 to #0A1C26), drawn by `Canvas` inside `Screen`
  (absolute layer behind the ScrollView, so fixed on web and native). Sidebar stays white with a hairline.
- Designer's light `surfaceSunken` #C2E8D0 failed existing pairs (accent 4.41, warning 4.44 on it):
  used #C6EBD3 (4.54 / 4.58). Designers' ratio lists may skip pairs already in contrastPairs:
  run every new surface value through the whole list, not just the new pairs.
- `contrastPairs.minimum` now also allows 1.2 (a layer apart from the page, cards on the canvas).
- Trees are whole: `shownAmount`/`hasImpact` in apps/client/src/format.ts floor trees and hide
  totals under one tree everywhere (lists, tiles, moment, shareLine). Goal amounts too (see [[community-goal-ui]]).

**Why:** owner feedback on liveliness; reviewer rule that every state/surface is in contrastPairs.
**How to apply:** new page backgrounds go through `Canvas`/tokens; new metric displays use hasImpact.
Related: [[design-round3]]
