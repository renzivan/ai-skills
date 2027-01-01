# e2e-test-report

Tests a task, PR, branch or URL end to end in a real browser for any web app, or on an iOS simulator, Android emulator or plugged-in phone for mobile apps, and proves it with one self-contained HTML report.
Each check becomes a numbered step marked PASS, FAIL or BLOCKED, with screenshots, a numbered box on what was clicked, and the proof behind the verdict.

## Use

Say "e2e test this", "test this PR end to end", "verify this on staging" or "smoke test production", with the task, PR, branch or URL.

## How it works

1. **Start**: `scripts/run.py start` prints a run id, which times the run and lets the finish step find its token usage, and a temp working folder for the screenshots.
2. **What to test**: reads the task or PR and its comments, then writes the checks as a numbered list before touching the browser.
3. **Environment**: uses the one you name, or the ones listed in the project's `CLAUDE.md` / `AGENTS.md` / `README`, and asks when more than one fits.
   Production is look-only: no purchases, sign-ups, settings or data-changing forms.
4. **Local runs**: a detached git worktree at the commit under test (a PR is merged onto a fresh copy of its base branch, so it tests what will ship), its own dev server, never your checkout.
5. **Browser**: whatever automation the harness has, or a small Playwright script.
   Every action gets a screenshot, the clicked element's position, the URL and its proof; anything visible is checked at 390 px and 1280 px wide; console errors and failed requests are collected throughout.
6. **Report**: `scripts/build_report.py` turns a JSON manifest into one HTML file that opens from disk: a green or red outcome banner with counts and the run's stats, one card per step, before and after side by side, phone beside desktop, boxes drawn as an overlay that stays aligned at any size, light and dark mode.
   `scripts/run.py finish` files it and deletes the working folder (see below).
7. **Finish**: nothing is posted, commented or pushed without asking; the browser, dev server and worktree are cleaned up; it ends with one line: PASS, FAIL or BLOCKED, the environment, the report path and the stats.

## Where reports go

Outside every repo, in `~/e2e-reports/<project>/`, where the project is the repo's name (for a URL-only run, the site's host), named `YYYY-MM-DD HHMM <feature> - <ENV> - <OUTCOME>.html`, for example `2026-12-21 1430 Checkout - STAGING - PASS.html`.
A folder you name, or one a workspace or project `CLAUDE.md` names, wins.
Each run also adds a line to `~/e2e-reports/runs.jsonl`, and `~/e2e-reports/index.html` lists every run, newest first, with its result and stats.

## Run stats

The report banner carries one line such as `⏱ 6m 12s (14:30–14:36) · 184k tokens (162k cached) · ~$0.41 est. · 38 tool calls`.

- **Time**: start, end and duration, on any agent tool.
- **Tokens** (Claude Code today): `run.py start` prints a unique marker, which lands in the session transcript under `~/.claude/projects/`; `finish` finds it and adds up the usage of every model call after it, including sub-agents started during the run, counting each API message once.
  Another tool gets its own small reader in `run.py`; on a tool without one the report says "tokens: not available on this tool".
- **Cost**: an estimate at the published API prices per model (input, cache writes, cache reads, output), not what a subscription is billed; a model without a known price gets no cost rather than a guess.
  The prices and their date are at the top of `run.py`.

## Mobile apps

Say "on my phone" and it builds the app, installs it on the plugged-in phone, tests it by itself and writes the same report, with pictures before and after every step.
Say "simulator" or "emulator" to use that instead; say neither and it asks once.
On your own phone it installs a separate test app beside yours, so your app, data and sign-in are left alone; anything that would wipe your data is asked first.
iOS is driven by the skill's own small test project, which needs nothing in the app's project, Android by `adb` and `uiautomator`.
Both work on native apps and on web-based ones (Capacitor, Quasar).
A failed step does not stop the rest; no device, a missing tool, or nobody to answer ends the run BLOCKED.
Not covered: TestFlight and Google Play builds (it tests a debug build it makes), and React Native, Expo and Flutter apps are not verified yet.
Details in `MOBILE.md`.

## Requirements

- Claude Code with a browser tool (Playwright MCP, Chrome DevTools MCP or Claude in Chrome), or Node.js to run Playwright directly.
- Python 3 for the report builder (standard library only).
- git, for testing branches and PRs locally.
- Mobile: Xcode for iOS; the Android SDK's `adb` for Android.

## Files

- `SKILL.md`: the workflow, the rules and the manifest format.
- `MOBILE.md`: what differs for iOS and Android runs, read only for mobile tasks.
- `scripts/build_report.py`: builds the HTML report from `manifest.json` and its screenshots.
- `scripts/run.py`: starts a run (marker and working folder) and finishes it (stats, report filed, `runs.jsonl`, `index.html`).
- `scripts/ios-runner/`: the iOS driver, a small test project that is copied to a temp folder for each run; `scripts/ios_steps.py` turns what it leaves into report steps.
- `scripts/android_steps.py`: the Android driver.
- `scripts/test_build_report.py`: a self-check for the Python scripts (`python3 scripts/test_build_report.py`).
