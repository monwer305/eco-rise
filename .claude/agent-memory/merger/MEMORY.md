# Merger memory

- CI has 11 checks on a backend PR: lint+tests per service (4), eco_common, Flyway migrations
  per service (3), API contract (oasdiff), monitoring config, black-box on the full Docker stack.
  The black-box job is the slowest (several minutes); `gh pr checks --watch --interval 30`.
- A migration edited on an unmerged branch is fine for CI (fresh databases) but breaks local dev
  databases that applied the old version: mention it in the PR body.
- Merge style used so far: `gh pr merge <n> --merge` (merge commit), into `develop`.
