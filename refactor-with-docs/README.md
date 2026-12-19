# refactor-with-docs

Finds refactoring and deepening opportunities in a codebase, guided by the domain language in `CONTEXT.md` and the decisions in `docs/adr/`.
It backfills those docs from work already decided, and emits a refactor checklist that agents actually follow.

## Use

Ask it to improve the architecture, find refactoring opportunities, consolidate tightly coupled modules, make a codebase more testable and AI-navigable, backfill `CONTEXT.md` and ADRs, or produce a conventions file or refactor checklist.

## How it works

1. **Explore** the codebase for shallow modules and tangled seams.
2. **Backfill** `CONTEXT.md` and ADRs from decisions already made in shipped work.
3. **Emit `CONVENTIONS.md`** at the repo root: standing conventions (binding, each citing its source), an open refactor checklist (proposals, cheapest first) and a shipped ledger.
   It wires the file in so agents load it: a pointer in `CLAUDE.md`/`AGENTS.md`, a PreToolUse hook that says to read it before editing source, and optional lint rules.
4. **Grilling loop** on the candidate you pick, updating `CONTEXT.md`, ADRs and the checklist as decisions land.

Running it again carries the shipped ledger forward and never re-proposes shipped or rejected items.

## Requirements

- [`grill-with-docs`](../grill-with-docs/) (this repo), for its `CONTEXT.md` and ADR formats.

## Files

- `SKILL.md`: the process.
- `LANGUAGE.md`: the architecture vocabulary.
- `DEEPENING.md`: how to spot and shape a deepening.
- `INTERFACE-DESIGN.md`: exploring alternative interfaces for a deepened module.
- `CHECKLIST-REPORT.md`: the `CONVENTIONS.md` scaffold and wiring snippets.

## Credit

Based on [mattpocock/skills](https://github.com/mattpocock/skills/tree/main/skills/engineering/improve-codebase-architecture).
