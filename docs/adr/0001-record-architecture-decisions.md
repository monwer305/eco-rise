# 0001. Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
EcoRise is split into several services with contracts between them (JWT claims, internal
endpoints, RabbitMQ events). Reasons for past choices weren't written down, so neither people
nor AI agents could tell which constraints are deliberate.

## Decision
Record significant decisions as numbered Markdown files in `docs/adr/`, using `0000-template.md`.
"Significant" means anything that changes a cross-service contract, adds infrastructure, or
changes a rule in `CLAUDE.md`. Decisions are never edited after acceptance; a new ADR supersedes them.

## Consequences
- Agents and reviewers can check `docs/adr/` before proposing a change to a contract.
- Writing an ADR adds a small cost to big changes, which is intended.
