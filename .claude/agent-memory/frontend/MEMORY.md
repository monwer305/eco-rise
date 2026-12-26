# Frontend memory

- Decided 2026-12-22 (manager, under the owner's "use your judgment"): one Expo codebase for
  iOS, Android and web (`apps/client`, `packages/ui`, `packages/api-client`). Visual direction
  replaced 2026-12-23 after the owner found it "ugly, very basic, not lively": now "fresh, kind,
  together" (bright green fill + deeper green text, sky/sun/leaf tints, soft
  fields, own SVG icons, sprout avatar, no initials), PR feature/app-visual-design. Round 2 (designer spec, 2026-12-23): green hero band + meadow on Together/Me, white cards on #E6F0E4, flat segments, keyboard-only rings. Round 3 fixes: [design fix round 3](project_design_round3.md). PR 1 (getting in, Together read-only, Me) merged as #21; PR 2b
  (Log tab, the moment, my impact, favourites, password policy) on feature/app-logging
  (2026-12-23); PR 3 (cheers, settings screen, mobile offline queue) on
  feature/app-cheers-privacy-offline (2026-12-23).
- [Offline queue design](project_offline_queue.md): encrypted file + secure-store key, tied to user id, expired keeps it
- `openapi.json` now has full request/response/error schemas, and `packages/api-client` is
  generated from it (`pnpm --filter @ecorise/api-client generate`; CI checks for drift).
- [API client tooling](project_api_client_tooling.md): TS pinned at 5.9 (peer limits), `defaultNonNullable: false`, Node via Docker
- [App stack gotchas](project_app_stack_gotchas.md): SDK 58 versions, css-interop, RN-web aria-*, RNTL 14, api-client dist, offline mutations, cold jest
- [Review round 1 rules](feedback_review_round1.md): token stripping, 401 token compare, body timeouts, radio pattern, inert overlays
- Anonymous leaderboard entries have `user_id`, `display_name` and `avatar_url` all null: show a
  neutral placeholder, never initials.
- The web e2e needs the gateway with `GATEWAY_CORS_ALLOW_ORIGINS=http://localhost:8081`
  (empty by default in docker-compose).
- [Design round 3 rules](project_design_round3.md): Figtree (space 0.24 em) replaced Plus Jakarta (0.17), `selected` token 3:1 on tracks, seed matches by id
- [Canvas gradient](project_canvas_gradient.md): mint-to-sky page canvas in Screen, sunken #C6EBD3 not #C2E8D0, whole trees via hasImpact
- [Community goal UI](project_community_goal.md): goal card states, goalFill/goalTrack, "added to our goal" needs cached goal, e2e local-only + fixtures
- [Forest & Lime palette](project_palette_forest_lime.md): direction A chosen 2026-12-24, light band track, white side nav, shot recipe
- [Approved screenshots are the spec](feedback_approved_screenshots.md): compare side by side, take deviations back to the owner
- [Fast local runs](project_fast_local_runs.md): build in /tmp, fakeApi.ts for e2e without a stack, dropped off-scale classes
- [Lively meadow traps](project_lively_meadow.md): query as prop, reduce motion in jest setup, one clock for arrivals
- [Activity tile traps](project_activity_tiles.md): wrap rows need content-center, grid cells by padding, outline, lift by transform
- [Focus in forms](feedback_form_focus.md): once per try, not on error change; quiet buttons on green cards
- Numbers published once a day: 0 means "nothing counted yet", never "nobody did anything". Test the first day of
  every window (a "No bike rides yet" was false all day). When an error triggers a refetch, mock the server's state
  *after* the refusal, or the test misses a message that disappears.
