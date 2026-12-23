---
name: task
description: Hand a task to the EcoRise agent team. The manager plans it, runs coder/infra, reviewer, security and qa, and opens and merges the PR on green CI.
argument-hint: "<what you want done>"
disable-model-invocation: true
context: fork
agent: manager
background: true
---

The owner of EcoRise asked for this task:

$ARGUMENTS

Run it end to end as described in `docs/agent-workflow.md` and your agent definition: plan,
check the plan with `product` if it's a feature, build with `coder` (and `infra` where it fits),
check with `reviewer`, `security` and `qa` in parallel, loop the fixes until no BLOCKER or MAJOR
finding is left, then push, open the PR into `develop` and merge it only when every CI check is
green.

You start without the conversation that led here: read the repo, `docs/roadmap.md` and
`docs/known-issues.md` for context. If something only the owner can decide blocks the work, stop
and make your final message that one question, with your recommended answer; you'll be resumed
with the reply.

Finish with the report described in your definition, written for the owner in plain language.
