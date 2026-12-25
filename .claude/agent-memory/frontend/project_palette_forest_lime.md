---
name: palette-forest-lime
description: Owner chose colour direction A "Forest & Lime" (2026-12-24); PR 1 palette only, PR 2 adds hero numeral + leaf shapes
metadata:
  type: project
---

On 2026-12-24 the owner chose direction A, "Forest & Lime": a deep forest band (#163300) with a lime number (#9FE870), a flat lime-washed page (#E0EDC8), white cards, and a night forest in dark mode. It replaced the mint-to-sky canvas. PR 1 is the palette only, on feature/palette-forest-lime. PR 2 adds the `hero` type step (60/64, phones 52/56) and the static leaf shapes in the band.

**Why:** the owner wanted a livelier, more confident look ([[app-look-lively]]).

**How to apply:**
- Page background decided 2026-12-25: option 1, warm off-white #F6F7F2 (replaces #E0EDC8). White cards are only 1.08:1 on it, so the border and shadow set them apart (`layerPairs` in tokens.ts).
- The band's switch track is a light pill, so `onBand` on `bandTrack` is no longer a contrast pair. Only `text` on `bandTrack` is checked.
- The side nav is `bg-surface-elevated` (white) and its sprout mark `leaf=primary`, `stem=accent`, as in the approved A-*.png images; see [[approved-screenshots-are-the-spec]].
- Screenshots run in an isolated Playwright container. The app is served on that container's own :8081, which is the origin the gateway allows. A script forwards :8080 to the host. The scripts are in the scratchpad `tools/` folder (after-shots.mjs).
