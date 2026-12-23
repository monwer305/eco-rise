---
name: project-redesign-round2
description: 2026-12-23 critique of feature/app-visual-design; decisions on hero band colours, surface contrast, meadow visual
metadata:
  type: project
---

Round-2 critique (2026-12-23) of the "fresh, kind, together" build. Decisions I specced:
- Saturated hero band (new tokens band/bandTo/onBand): light #2FB463 -> #45C777 with ink #04250F (>= 6.13:1); dark #174D2E -> #1C5E37 with #E9F5EC (>= 6.93:1). No muted grey text on the band.
- Light surface darkened to #E6F0E4 (sunken #DAE8D8) so white cards separate; all AA pairs still pass.
- 48-sprout grid replaced by a "meadow": sprouts placed at fixed seeded positions on a hill, max ~40 marks, unit stepped 1/2/5/10/20/50..., labelled unit, newest grows once.
- Selected segment = flat primary fill, no border; focus ring only on :focus-visible.

**Why:** owner said the first build was "ugly, basic, not lively"; coordinator said round 1 was still too pale.
**How to apply:** check later builds against these values; if the owner pushes back, update here. See [[visual-direction]].
