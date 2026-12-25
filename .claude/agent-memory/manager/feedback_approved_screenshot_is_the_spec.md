---
name: feedback-approved-screenshot-is-the-spec
description: Owner 2026-12-24 - the live app didn't match the palette screenshot they had picked, and they dislike the green page background
metadata:
  type: feedback
---

When the owner picks a design from screenshots, those images are the spec. Compare the built screen with them side by
side before merging, and take any deviation back to the owner.
**Why:** PR #54 turned the approved white side navigation green; the owner noticed ("doesn't look like the screen shot").
They also said they dislike the live green background (`#E0EDC8`), although it was in the approved image.
**How to apply:** for any visual PR, put the approved image next to the result. Page background: decided 2026-12-25, option 1,
warm off-white `#F6F7F2` (bg1 in `/mnt/c/workspace/ecorise-palette-preview/background-options/`). Related: [[feedback-speed-and-colours]].
