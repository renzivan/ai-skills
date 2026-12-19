# e2e-test-report

Tests a task, PR, branch or URL end to end in a real browser, for any web app, and proves it with one self-contained HTML report.
Each check becomes a numbered step marked PASS or FAIL, with screenshots, a numbered box on what was clicked, and the proof behind the verdict.

## Use

Say "e2e test this", "test this PR end to end", "verify this on staging" or "smoke test production", with the task, PR, branch or URL.

## How it works

1. **What to test**: reads the task or PR and its comments, then writes the checks as a numbered list before touching the browser.
2. **Environment**: uses the one you name, or the ones listed in the project's `CLAUDE.md` / `AGENTS.md` / `README`, and asks when more than one fits.
   Production is look-only: no purchases, sign-ups, settings or data-changing forms.
3. **Local runs**: a detached git worktree at the commit under test (a PR is merged onto a fresh copy of its base branch, so it tests what will ship), its own dev server, never your checkout.
4. **Browser**: whatever automation the harness has, or a small Playwright script.
   Every action gets a screenshot, the clicked element's position, the URL and its proof; anything visible is checked at 390 px and 1280 px wide; console errors and failed requests are collected throughout.
5. **Report**: `scripts/build_report.py` turns a JSON manifest into one HTML file that opens from disk: a green or red outcome banner with counts, one card per step, before and after side by side, phone beside desktop, boxes drawn as an overlay that stays aligned at any size, light and dark mode.
6. **Finish**: nothing is posted, commented or pushed without asking; the browser, dev server and worktree are cleaned up; it ends with one line: PASS or FAIL, the environment, the report path.

## Requirements

- Claude Code with a browser tool (Playwright MCP, Chrome DevTools MCP or Claude in Chrome), or Node.js to run Playwright directly.
- Python 3 for the report builder (standard library only).
- git, for testing branches and PRs locally.

## Files

- `SKILL.md`: the workflow, the rules and the manifest format.
- `scripts/build_report.py`: builds the HTML report from `manifest.json` and its screenshots.
- `scripts/test_build_report.py`: a self-check for the builder (`python3 scripts/test_build_report.py`).
