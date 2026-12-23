# Frontend memory

- The apps don't exist yet (Phase 3). The roadmap plans one Expo codebase (`apps/client`,
  `packages/api-client`, `packages/ui`); Expo-for-web vs a separate web app is still an open
  owner decision, and so is the final visual direction (recommendation in
  docs/frontend-guidelines.md). Don't create apps/ or packages/ui until it's decided.
- `openapi.json` now has full request/response/error schemas, and `packages/api-client` is
  generated from it (`pnpm --filter @ecorise/api-client generate`; CI checks for drift).
- [API client tooling](project_api_client_tooling.md): TS pinned at 5.9 (peer limits), `defaultNonNullable: false`, Node via Docker
- Anonymous leaderboard entries have `user_id`, `display_name` and `avatar_url` all null: show a
  neutral placeholder, never initials.
