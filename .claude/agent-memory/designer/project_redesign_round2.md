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

Round-2 build critique (2026-12-23, later): verdict merge-ready after fixes. Specced: segment = full-width track, 4 equal flex-1 segments, short labels Today/Week/Month/All time (a11y keeps long), no ScrollView; new token bandTrack (light #E3F6E9, dark #0F3520) because surfaceSunken goes near-black on the dark band. Phone band: title heading 22, label subheading 17, meadow <=140 px, caption "Each sprout is N people" only. Desktop band: no min-height; meadow 160 px, mt-6. Log tab selected = label only, no accent border. Font: switch to Figtree (OFL) only if its space >= 0.23 em, else keep Plus Jakarta Sans.

Round 3 (2026-12-23): merge-ready. Manager added tokens selected/onSelected (light #1A7340 + white, dark #7EDB9F + #04250F) for AA 1.4.11; font is now Figtree (space ~0.24 em). Accepted band ~63-69% of phone height. Open NICE: desktop segment track should cap width (self-start, ~max 440 px), not span the band.

Round 4 (2026-12-23): owner says the page background is dull. Cause: #E6F0E4 is near-grey (low chroma) and only 1.17:1 to white cards. Proposed (my pick) a fixed vertical gradient: light #CFF0DC (mint) -> #D3E9F8 (sky), sunken #C2E8D0, borderSubtle #C9E3D2; dark #0B2116 -> #0A1C26, surfaceElevated #1D3428 (1.27-1.3:1), sunken #07170F. Band unchanged. Alternatives: flat mint #D2F0DE / dark #0B2116; band-bleed top wash. Outcome pending.
Round-4 build critique: option B built (light sunken #C6EBD3, sidebar stays white). Verdict: light now fresh, no MUST FIX; dark still reads near-black (NICE: brighten canvasFrom slightly).

Community goal critique (2026-12-24, feature/app-community-goal): guidelines §4 now allow ONE bar (goal card on Together; goalFill/goalTrack light #1A7340/#C6EBD3, dark #9BE8B6/#07170F). My line: lead with what we did together, target second and muted ("X saved together / of our Y goal"), never "X of Y" as the headline; ended state leads with the amount, % muted; post-log goal line must not repeat "Your part"; cap bar width on desktop (~640 px). No MUST FIX given.
