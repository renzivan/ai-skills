# Skills

Personal collection of agent skills.

| Skill | What it does |
| --- | --- |
| [`agentic-flow`](agentic-flow/) | End-to-end build pipeline: brainstorm and grill the idea, write a plan with zero assumptions, implement with TDD, then hand to a separate reviewer agent to verify and audit. |
| [`brand-canvas`](brand-canvas/) | Builds a brand identity and website visual design in approved stages: marks, colour and type system, home page mockups, wordmark typefaces, applied back to the mockups. |
| [`e2e-test-report`](e2e-test-report/) | Tests a task, PR, branch or URL end to end in a real browser for any web app, or on an iOS simulator, Android emulator or plugged-in phone, and proves it with a self-contained HTML report: PASS/FAIL per step, screenshots with boxes on what was clicked, phone and desktop widths or the device tested, filed outside the repo in a run index with time, token and estimated cost stats. |
| [`grill-with-docs`](grill-with-docs/) | Stress-tests a plan against the existing domain model, sharpens terminology, and updates `CONTEXT.md` and ADRs as decisions land. |
| [`html-artifacts`](html-artifacts/) | Produces a self-contained HTML file instead of Markdown when layout, comparison or interactivity carries the information: reviews, plans, reports, prototypes, decks. |
| [`meepo`](meepo/) | Turns one Claude Code session into your commander: you talk only to it, it hands every change to background worker agents in their own git worktrees, checks their proof, keeps a board on disk and reports back in outcomes. Optional hooks enforce the hand-over and keep its context small. Run it from a workspace folder whose `CLAUDE.md` lists the allowed projects. |
| [`refactor-with-docs`](refactor-with-docs/) | Finds deepening and refactoring opportunities guided by `CONTEXT.md` and `docs/adr/`, backfills those docs from shipped work, and emits a refactor checklist (`CONVENTIONS.md`) agents follow. |

Each folder has its own README with requirements and details.
Install a skill by copying or symlinking its folder into `~/.claude/skills/`.

## Good to have

- [claude-mem](https://github.com/thedotmack/claude-mem) — gives Claude a long-term memory. Normally Claude forgets everything when a session ends; claude-mem automatically records what you worked on and lets future sessions look it up, so you can ask things like "what did I change in auth last month" without re-explaining anything. Technically: lifecycle hooks capture session work into SQLite + vector search. Alternative to built-in memory when automatic recall across sessions/projects is needed. _Note: burns a lot of tokens — not recommended for Pro users._
- [ccstatusline](https://github.com/sirmalloc/ccstatusline) — customizable status line for the bottom of the Claude Code terminal. Shows model, thinking level, context used, session usage, reset timer, account, memory, git branch, and more at a glance. Highly configurable widgets, colors, and layout.

## Attribution

- `grill-with-docs/` — from [mattpocock/skills](https://github.com/mattpocock/skills/tree/main/skills/engineering/grill-with-docs)
- `refactor-with-docs/` — based on [mattpocock/skills](https://github.com/mattpocock/skills/tree/main/skills/engineering/improve-codebase-architecture)
- `html-artifacts/` — by [margibs](https://github.com/margibs)
