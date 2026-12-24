# meepo

Turns one Claude Code session into your commander, the only session you talk to.
It answers your questions, hands every change to a background worker agent, checks the worker's proof and reports back in outcomes.
It never does the work itself, which keeps its own context small enough to run for days.

## Use

Open Claude Code in a workspace folder (not a repo) and type `/meepo`.
Then give it orders in plain words: "fix the footer bug in my-app", "why is checkout slow?", "status".

## How it works

- **Workspace**: the folder's `CLAUDE.md` is law. Only the projects it allows exist for Meepo, and its rules on delivery, memory and safety win over Meepo's defaults.
- **Workers**: each change gets its own worker in its own git worktree (`<workspace>/.worktrees/<project>-<task>`) on a `feat/`, `fix/` or `chore/` branch, so parallel tasks never collide.
  Questions go to scout workers that write a report.
- **Proof**: Meepo checks each finished change with one cheap `git`/`gh` command and sends it back if the evidence is missing.
- **Board**: tasks, decisions waiting on you and standing orders live on disk at `~/.claude/meepo/<workspace>/board.md`, so compaction and restarts lose nothing.

## The lock

A written rule gets forgotten in a long session, so hooks enforce it. While a session is in meepo mode, its main conversation is refused:

- edits anywhere but `~/.claude/meepo/`, the memory folder, the session's scratchpad and the workspace's own `CLAUDE.md` / `CLAUDE.local.md`;
- shell commands that change a repo or files, `gh` writes, and builds, tests, installs and servers;
- reading more than 200 lines of a file at once. Bash output over 6,000 characters is cut in the middle.

Workers and every other session are untouched. After a compaction or a resume, the hard rules are put back into context.
`/meepo` turns it on and `stop meepo` turns it off. A message that starts with `meepo do it yourself` lifts it for that turn.
It stops the ordinary ways, not a determined one: the top of `lock.py` lists what it does not catch.

Switch it on once, by adding these entries to `hooks` in `~/.claude/settings.json` (hooks in the skill's own header are lost on a resume):

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [{ "type": "command", "timeout": 5, "command": "/usr/bin/python3 -I -S ~/.claude/skills/meepo/lock.py || exit 1" }] }
    ],
    "PreToolUse": [
      { "matcher": "^(Bash|Monitor|PowerShell|Edit|Write|NotebookEdit|Read|CronCreate|ScheduleWakeup|mcp__.*(schedule|queue|thread_send).*)$",
        "hooks": [{ "type": "command", "timeout": 5, "command": "/usr/bin/python3 -I -S ~/.claude/skills/meepo/lock.py || exit 1" }] }
    ],
    "PostToolUse": [
      { "matcher": "Bash|Skill",
        "hooks": [{ "type": "command", "timeout": 5, "command": "/usr/bin/python3 -I -S ~/.claude/skills/meepo/lock.py || exit 1" }] }
    ],
    "SessionStart": [
      { "matcher": "compact|resume",
        "hooks": [{ "type": "command", "timeout": 5, "command": "/usr/bin/python3 -I -S ~/.claude/skills/meepo/lock.py || exit 1" }] }
    ]
  }
}
```

Keep the `|| exit 1`: without it, a missing script would block every call instead of letting it through.
To remove the lock, delete those entries. To check it after a change: `/usr/bin/python3 test_lock.py`.

## Safety defaults

- Workers only commit on their branch. Pushing and opening a PR happen only on your word, per task ("push it") or as a standing order for a project.
- Merging, deploying, force-pushing, pushing to a shared branch and deleting work always need your explicit word.
- Workers never talk to you directly; questions only you can answer come back as one decision with a recommendation.

## Say

| Say | What happens |
|---|---|
| `status` or `bearings` | The board in a few lines |
| `push it` | The finished task is pushed and a PR opened |
| `cleanup` | After a merge, the task's worktree and branch are removed (only if it really merged) |
| `stow` | Durable facts from the conversation are saved, and the board is tidied |
| `meepo do it yourself …` | Meepo does that one thing itself, this turn only |
| `stop meepo` | Back to a normal session, lock off |

## Requirements

- Claude Code, git, and the GitHub CLI (`gh`) signed in. Python 3 for the lock.
- A workspace folder with a `CLAUDE.md` listing the projects Meepo may touch.
- Opus recommended for Meepo itself (`/model opus`); it picks each worker's model per task.

## Tips

- Leave the session open, or exit and `claude --resume`, so running workers stay reachable.
  `/clear` then `/meepo` is a clean restart from the board; say `stow` first.
- Workers' permission prompts show in your terminal with the worker's name; approve or press Esc.
