# grill-with-docs

Interviews you relentlessly about a plan until you share one understanding of it, one question at a time, each with a recommended answer.
It challenges the plan against the project's domain language and recorded decisions, and updates those docs as decisions land.

## Use

Ask it to stress-test or grill a plan against the project's language and documented decisions.

## What it does

- Checks your terms against the glossary in `CONTEXT.md` and sharpens fuzzy ones.
- Walks concrete scenarios and cross-checks claims against the code; anything the codebase can answer, it looks up instead of asking.
- Adds or corrects terms in `CONTEXT.md` inline, creating it if missing.
- Offers an ADR in `docs/adr/` only when a decision's reason would stop someone re-proposing the same thing later.

## Files

- `SKILL.md`: the interview rules.
- `CONTEXT-FORMAT.md`: the `CONTEXT.md` glossary format.
- `ADR-FORMAT.md`: the ADR format.

Used by [`agentic-flow`](../agentic-flow/) (step 1) and [`refactor-with-docs`](../refactor-with-docs/) (its grilling loop and doc formats).

## Credit

From [mattpocock/skills](https://github.com/mattpocock/skills/tree/main/skills/engineering/grill-with-docs).
