---
name: fast-local-runs
description: How to build, test and screenshot the app in about a minute without the stack - copy to /tmp, Node and Playwright containers, API served in the page
metadata:
  type: project
---

Since 2026-12-25 (circles work): rsync `apps/`, `packages/`, the workspace files, `services/api-gateway/openapi.json` and `services/activity-service/app/` (logForm.test.ts reads impact.py) to the scratchpad (ext4) and run pnpm there. Install takes 11 s, web export under 1 min, the full app jest run about 1 min, against many minutes on /mnt/c.

**Why:** the owner's stack is off limits for some tasks, and /mnt/c is the slow part of every run.

**How to apply:**
- `apps/client/e2e/fakeApi.ts` serves the API inside the page (`serveApi(page, routes)`), so signed-in e2e tests and screenshots need no stack; Playwright runs with `--network none`.
- Set `ECORISE_LOCAL_API=1 EXPO_PUBLIC_API_URL=http://localhost:8080` with `export`, or only the first build gets it.
- Tailwind's spacing scale is replaced by our tokens: a class off the scale (`h-14`, `gap-0.5`) is dropped silently. Grep for them when a size looks wrong.
- Expo Router's nested stack in a tab keeps the tab bar; pressing the tab again pops to its first screen.
- Related: [[app-stack-gotchas]]

Learned 2026-12-25 (circles join/invite):
- Web modals portal to `body`, outside the ThemeProvider's CSS variables: axe passes while every colour is missing. Set `variableStyles[scheme]` on the modal root (Sheet does) and look at a picture of each modal.
- RN-web Pressable with role checkbox ignores Space; `Checkbox` handles it itself.
- For "sends once" tests hold the answer with a promise you resolve; a timed delay is flaky on this machine.
