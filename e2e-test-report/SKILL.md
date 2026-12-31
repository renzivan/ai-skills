---
name: e2e-test-report
description: Tests a task, PR, branch or URL end to end in a real browser for any web app, or on an iOS simulator, Android emulator or plugged-in iPhone or Android phone for mobile apps, and proves it with a self-contained HTML report (PASS/FAIL per step, screenshots with numbered boxes on what was clicked, phone and desktop widths or the device tested, console, app log and network errors). Use when the user says "e2e test this", "test this PR/branch/ticket end to end", "verify this on staging", "smoke test production", "QA this", "test it on the simulator/emulator/my phone", or wants proof that a change works in the browser or the app.
---

# E2E test report

Test what was agreed, in a real browser, and prove it with a report a reviewer can open from disk.
One run = one environment = one report.
A failure with evidence beats a pass without it: report every failure, even ones unrelated to the change.

**Mobile apps:** when the user asks for iOS, Android, a simulator, an emulator, a phone or a device, or the change is in mobile app code, also read `MOBILE.md` in this folder and follow it where it differs; every other task is a web run as below.

## 0. Start

Before anything else run `python3 <skill-dir>/scripts/run.py start` and keep the two lines it prints: the run id (`e2e-run-…`), which times the run and lets the finish step find its token usage, and the `workdir`, a temp folder with `shots/` where `manifest.json` and every screenshot go.

## 1. What to test

1. Read the task, PR or request and all its comments, so you test what was agreed, not what the title suggests.
2. Write the checks as a numbered list before opening the browser: each one an action and the result that proves it.
3. Anything a user sees gets checked at phone (390 px) and desktop (1280 px) width.

## 2. Environment

- Use the URL or environment the user names.
  Otherwise look in the project's `CLAUDE.md`, `AGENTS.md` and `README` for listed environments (local, staging, production...) and ask the user to pick when more than one fits.
- Never guess, and never switch environment mid-run.
- **Production is look-only**: no purchases, no data-changing forms, no settings changes, no sign-ups.
  If proof needs a write on production, stop and say so.
- **Local runs** (a branch or PR) never happen in the user's own checkout:
  1. `git worktree add --detach <tmp-dir> <sha>`; for a PR, check out a fresh copy of its base branch there and merge the PR into it, so you test what will ship.
  2. Install dependencies, copy the gitignored env files the app needs (`.env*` and friends) from the main checkout.
  3. Start the dev server in the background on a free port, and confirm the app answers (and which backend or database it talks to, if any) before trusting any result.
- Record the commit under test: the worktree's `git rev-parse --short HEAD`; for a deployed site, the project's version endpoint if it has one, else `unknown`.
- Logins: test accounts only, never real customer data.
  Where a real login is needed, open the browser headed and let the user sign in themselves.
- Database checks are read-only, and the report says which database you connected to.

## 3. Driving the browser

Use whatever browser automation the harness has (Playwright MCP, Chrome DevTools MCP, Claude in Chrome); if none can save screenshots to disk, write a small Playwright script (`npm i playwright` in a scratch folder, `chromium.launch({ channel: 'chrome' })`).
Some MCP servers refuse to write files outside their own workspace roots: then use the script for capture.

Look before you click: snapshot or read the page, act, then verify.
For every action record, into the run's `workdir` (`shots/` beside the manifest):

- a **viewport** screenshot (not full page), taken **before** the action when the action replaces what is visible, and after it to show the result;
- the clicked element's `getBoundingClientRect()` and the viewport size (`innerWidth`, `innerHeight`), measured **just before** the screenshot;
- the URL, and whatever proves the claim: a network response status, a console message, page text, a computed style.

Hard-won rules:

- Scroll the target, and enough around it to show what it is, into view before measuring; a box outside the shot is rejected by the builder.
- Moving content (carousels, marquees, animations) shifts under you: pick the copy that is on screen (carousels clone their items), pause it the way a user would (hover or focus) and measure right before the shot.
- Client-side routers change the URL without a page load: wait for the URL, not a load event.
- Count only what users see: skip `type=hidden` inputs and `aria-hidden` spam-trap fields.
- Collect console errors and failed network requests (failed or status >= 400) for the whole run, at both widths.

## 4. The report

Write `manifest.json` in the `workdir`, build a draft and open it, and look at it before filing it: every box on what was clicked, both widths present, counts right.
Fix and rebuild until it is right, then file it:

```bash
python3 <skill-dir>/scripts/build_report.py <workdir>/manifest.json <workdir>/draft.html
python3 <skill-dir>/scripts/run.py finish <run-id> <workdir>/manifest.json
```

It adds the run's stats, builds the report as `~/e2e-reports/<project>/YYYY-MM-DD HHMM <feature> - <ENV> - <OUTCOME>.html`, appends the run to `~/e2e-reports/runs.jsonl`, rebuilds the index `~/e2e-reports/index.html` (every run, newest first) and deletes the `workdir`.
A folder the user names, or one a workspace or project `CLAUDE.md` names, wins: add `--out-dir <folder>`.
Never save reports inside the project or edit its `.gitignore` for them.

```json
{
  "title": "Checkout button", "project": "shop-web", "env": "staging", "base_url": "https://staging.example.com",
  "commit": "3f2c1ab", "summary": "Plain words: what the change does and why it matters.",
  "steps": [
    {"title": "Pay button submits the order", "status": "PASS",
     "caption": "Clicked Pay (1); the confirmation page opened.",
     "url": "https://staging.example.com/checkout",
     "shots": [
       {"src": "shots/02-before.png", "label": "Before", "viewport": {"w": 1280, "h": 800},
        "marks": [{"x": 912, "y": 604, "w": 180, "h": 48, "label": "1"}]},
       {"src": "shots/02-after.png", "label": "After", "viewport": {"w": 1280, "h": 800}}],
     "proof": "POST /api/orders -> 201"}
  ],
  "console_errors": [], "failed_requests": ["GET https://staging.example.com/api/x -> 500"]
}
```

- `project` is the repo's name; for a run against a URL only, leave it out and the site's host is used.
- `status` is `PASS`, `FAIL`, `NOTE` (informational, not counted) or `BLOCKED` (the run could not go on); the banner is FAIL if any step failed, else BLOCKED if any step was blocked.
- `marks` are CSS pixels of the shot's `viewport`, straight from `getBoundingClientRect()`; the builder draws them as an HTML overlay in percentages, so they stay on target at any size and at any device pixel ratio.
  `viewport` is required on a shot with marks; `label` defaults to the mark's number.
- `console_errors` and `failed_requests`: an empty list says you collected them and found none; leave one out if you did not collect it, and the report says "not collected".
- Shots of one step sit side by side, sized to a shared height: label them `Before` / `After` (before always renders left) or `Phone 390` / `Desktop 1280`.
- The builder embeds every image, needs no network, and fails with a clear message on a missing image, a bad status, a box outside the shot, or a screenshot whose shape does not match its viewport.
- `stats` is filled in by `finish`: start and end time and duration on any tool; tokens, model and tool calls, and an estimated API cost (`est.`) when the agent tool keeps a transcript `run.py` can read (Claude Code today), else the report says "tokens: not available on this tool".

## 5. Finish

- Nothing goes outward without asking: no ticket comments, chat messages, PR comments or pushes.
  Offer them once the report is open.
- Clean up: close the browser; for local runs stop the dev server and remove the worktree (`git worktree remove`), or say it is still running and where.
- End with one line: `PASS`, `FAIL` or `BLOCKED`, the environment, the report path, and the stats line `finish` printed.
