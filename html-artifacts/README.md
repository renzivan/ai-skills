# html-artifacts

Produces a single self-contained HTML file instead of Markdown whenever layout, comparison, interactivity or visual hierarchy carries the information.

## Use

Ask for an HTML report, an artifact, a side-by-side comparison, an interactive prototype, a design system page, a slide deck, an incident report, a PR write-up, or just "make it visual".
It suits code reviews, planning docs, status reports, diagrams, custom editors and research explainers.

## What it does

- Picks one of nine recipes for the kind of document.
- Writes one file with inline CSS, JS and SVG and no build step, so it opens straight from disk; external resources only when essential.
- Follows its built-in visual defaults and avoids the listed anti-patterns.

Used by [`agentic-flow`](../agentic-flow/) to render its plan doc (step 2).

## Credit

By [margibs](https://github.com/margibs), based on Thariq S., *The Unreasonable Effectiveness of HTML*.
