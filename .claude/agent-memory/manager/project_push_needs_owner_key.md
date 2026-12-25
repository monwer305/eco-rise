---
name: project-push-needs-owner-key
description: A restarted session has an empty SSH agent, so pushes go out as the wrong GitHub account; the owner must load the key
metadata:
  type: project
---

After a session restart, `git push` can fail with "denied to devmonwer": the SSH agent is empty and git falls back to the default key.
**Why:** the owner's terminal had the right key loaded; a new session's agent starts without it (2026-12-24).
**How to apply:** run `ssh-add -l` at the start of a session. If it's empty, ask the owner to load their key straight away, and
keep branches ready locally. Don't pick a key from ~/.ssh, switch to HTTPS or change git config without their word.
