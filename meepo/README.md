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
| `stop meepo` | Back to a normal session |

## Requirements

- Claude Code, git, and the GitHub CLI (`gh`) signed in.
- A workspace folder with a `CLAUDE.md` listing the projects Meepo may touch.
- Opus recommended for Meepo itself (`/model opus`); it picks each worker's model per task.

## Tips

- Leave the session open, or exit and `claude --resume`, so running workers stay reachable.
  `/clear` then `/meepo` is a clean restart from the board; say `stow` first.
- Workers' permission prompts show in your terminal with the worker's name; approve or press Esc.
