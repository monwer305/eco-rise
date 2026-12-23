---
name: feedback-token-budget
description: Owner's usage is limited; keep agent token use low (risk-scaled checks, narrow briefs, reuse agents, cheaper checker models)
metadata:
  type: feedback
---

Keep the team's token use low: the owner said a full-team task burns their usage in ~30 minutes
(2026-12-22) and asked to optimize.

**Why:** every agent starts cold and re-reads the repo; four parallel checkers plus long coder
runs cost hundreds of thousands of tokens per task.

**How to apply:** scale checkers to risk (docs/tooling: reviewer only; behaviour: reviewer + qa;
auth/data/infra: all three); brief with exact files and questions; send fixes to the same agent
via SendMessage; re-check cheap fixes myself; qa re-checks only fixed items. Models set in agent
frontmatter: reviewer/security/qa/product sonnet, merger haiku. See docs/agent-workflow.md
"Token budget".
