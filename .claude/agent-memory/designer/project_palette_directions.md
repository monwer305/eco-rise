---
name: project-palette-directions
description: 2026-12-24 three full colour directions (Forest & Lime, Marigold Morning, Lagoon & Sand) offered after the owner rejected the mint/sky palette a third time
metadata:
  type: project
---

On 2026-12-24 the owner still disliked the colours after the mint-to-sky canvas (PR #41): "I still didn't like the colors for the webapp". The coordinator asked for real alternatives, not another tweak. I specced three complete palettes (all contrastPairs computed; spec was in the session scratchpad palettes.md):
- A "Forest & Lime" (Wise-like): flat lime-wash page #E0EDC8, deep forest band #163300->#1F4A0C, lime number #9FE870, forest primary with lime label. My recommendation.
- B "Marigold Morning" (Headspace-like): peach page #FFE5CC->#FBE0D2, orange band #FF7A2F->#FF9A3D with ink #2A1000, green hill meadow #8FDBA0, deep green actions #0E7C5A.
- C "Lagoon & Sand" (Too Good To Go-like): sand page #F1E6D4, teal band #00514F->#00625E, coral number #FFCAB2, teal primary #00615F.
A dark band in light mode forces removing the `onBand on bandTrack` pair (Segment labels use `text`, never onBand). The 1.2:1 card-vs-canvas rule caps the canvas's luminance at about 0.825, so pale creams fail (light mode no longer has this rule, see below).

The owner chose A. Page background decided 2026-12-25: option 1, warm off-white #F6F7F2 instead of #E0EDC8; light cards are set apart by border and shadow.

**Why:** the owner has rejected pastel-green iterations three times.
**How to apply:** find out which direction the owner picked before critiquing later builds. Don't drift back to pale mint. See [[project-redesign-round2]].
