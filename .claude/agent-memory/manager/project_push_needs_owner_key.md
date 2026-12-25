---
name: project-push-needs-owner-key
description: Tool shells start in the owner's work git profile; switch to the personal one in every Bash call that commits, merges, rebases, pushes or writes with gh
metadata:
  type: project
---

Start every Bash call that commits, merges, rebases, pushes or writes with `gh` with:
`eval "$(sed -n '/^_gh_use()/,/^}/p;/^gitprofile()/,/^}/p' ~/.bashrc)"; gitprofile personal`
**Why:** each tool call is a new shell in the owner's work profile, so pushes were denied and commits got the wrong author
(2026-12-24, eight branches had to be re-authored). No key loading, HTTPS or git config change is needed.
**How to apply:** put the line in every coder, frontend, infra and merger brief. Before a push, check that every commit in
`origin/develop..<branch>` has the personal author and committer email.
