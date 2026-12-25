---
name: feedback-form-focus
description: Moving focus to a wrong field must happen once per try, not whenever the error state changes; plus two small web pitfalls found with it
metadata:
  type: feedback
---

Move focus to the field to fix once per submit (a fresh `toFix` object), never in an effect that
watches the error state.

**Why:** in the challenge form, typing one digit cleared the first field's error, the effect ran
again and jumped to the second field mid-word. Component tests using `changeText` missed it; the
keyboard e2e caught it.

**How to apply:** any form with two or more fields; in e2e use `page.keyboard.type` after an error,
not `fill`. Also: no regex lookbehind (older Safari can't parse the bundle), and secondary buttons
are nearly invisible on `Card tone="field"`: use `quiet` there. Related: [[fast-local-runs]].
