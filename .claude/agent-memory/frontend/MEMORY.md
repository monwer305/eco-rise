# Frontend memory

- The apps don't exist yet (Phase 3). The roadmap plans one Expo codebase (`apps/client`,
  `packages/api-client`, `packages/ui`); Expo-for-web vs a separate web app is still an open
  owner decision, and so is the final visual direction (recommendation in
  docs/frontend-guidelines.md).
- `openapi.json` lists paths and parameters but not full request/response schemas yet (Phase 2
  item): the generated client needs that first.
- Anonymous leaderboard entries have `user_id`, `display_name` and `avatar_url` all null: show a
  neutral placeholder, never initials.
