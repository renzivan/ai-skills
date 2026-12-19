# agentic-flow

Takes a feature or task from intent to reviewed code across two clean contexts: you and the builder agent plan and build together, then a separate reviewer agent verifies and audits.
Its one rule: never assume, so every unknown becomes a question to you.

## Use

Say "agentic flow", `/agentic-flow`, "do this agentically" or "plan it then build it", followed by the task.

## The pipeline

1. **Brainstorm and grill**: answers what the codebase can answer with graphify, then grills you on intent only (problem, users, edge cases, constraints). No code.
2. **Plan doc**: a self-contained HTML plan at `docs/plans/<slug>.html` (also published as a claude.ai artifact where that is available and allowed) with a visually distinct Open Questions section; every open question is asked before building.
3. **Implement**: test first, one commit per completed plan task, and it stops to ask on any ambiguity.
4. **Review**: a fresh reviewer agent runs the app and tests and audits the diff, reporting findings without fixing them.
5. **Fix loop**: the builder fixes, and a new reviewer re-checks until clean.
6. **Finish**: updates the knowledge graph. No merge and no PR; that stays your call.
7. **Revisions**: routes later changes by size (direct edit, re-plan, or start over).

## Requirements

Beyond Claude Code built-ins (`code-review`, `verify`, `run`), these must be installed:

- [graphify](https://github.com/safishamsi/graphify): codebase knowledge graph (step 1 context, step 6 update).
- [`grill-with-docs`](../grill-with-docs/) (this repo): brainstorm and grill, `CONTEXT.md`/ADR updates (step 1).
- [`html-artifacts`](../html-artifacts/) (this repo): renders the plan as self-contained HTML (step 2).
- [superpowers](https://github.com/obra/superpowers) plugin: `writing-plans` (step 2), `test-driven-development` (step 3), `verification-before-completion` and `requesting-code-review` (step 4).
