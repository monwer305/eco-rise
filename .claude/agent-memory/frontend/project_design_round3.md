---
name: design-round3
description: Fix round 3 on feature/app-visual-design (2026-12-23): font switch to Figtree, selected-state contrast token, band sizing, dev seed id matching
metadata:
  type: project
---

Decisions from the round-3 fix (manager + designer + reviewer + owner screenshot notes, 2026-12-23):

- Font is **Figtree** (@expo-google-fonts/figtree 0.4.1). Measured with fontTools in Docker
  (python:3.13-slim, `pip install fonttools`, run as root; `python -I` ignores --user installs):
  Figtree space 0.247/0.241/0.238/0.234 em (400/600/700/800) vs Plus Jakarta 0.170-0.180 em.
  The web-only `word-spacing` patch is gone; the e2e keeps a "words have room" check (>= 0.2 em).
- Segment selected fill is its own token `selected` (light #1A7340 + white text, dark #7EDB9F +
  #04250F), not `primary`: primary on the track was 2.1:1 (WCAG 1.4.11 needs 3:1). New
  `bandTrack` (light #E3F6E9, dark #0F3520) for the switch on the band. Owner/manager want the
  flat look with no border, so the fill itself must carry 3:1.
- Segmented control: full-width, equal flex-1 segments, short visible labels (Week) with the
  full name as accessibilityLabel (must contain the visible word, WCAG 2.5.3). Settings units
  became "Metric"/"Imperial" visibly for the same reason (would clip at 320 px).
- Phone e2e viewport is 320x640: the band at that size can't be under 60% with all the required
  content; the e2e asserts the meadow and first metric card sit above the tab bar instead.
- dev_seed: only activities whose ids are in .dev-seed.json are updated/retired; a same-title
  activity the seed didn't create is warned about and skipped. docs/development.md still said
  "matched by title" (not in frontend's scope: flagged to manager).

**Why:** reviewer MAJOR on contrast, owner found the band too tall and words run together.
**How to apply:** new state fills go in contrastPairs against every background; measure a new
font's space before adopting. Related: [[app-stack-gotchas]], [[review-round1-rules]]
