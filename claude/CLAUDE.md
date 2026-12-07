@~/dotfiles/agents/AGENTS.md

# Claude Code only

The file imported above holds the instructions every harness shares. What
follows applies to Claude Code alone.

## Response style

The Concise output style sets the voice; the "Response style" rules above add
what it leaves open.

## Worktrees and subagents

"tuios runs the work" rules out Claude Code's `EnterWorktree`, `--worktree` and
`isolation: worktree`. Subagents inside this conversation (`implementer`,
`researcher`) stay on the Agent tool, without isolation.

## Subagents and models

The main session runs Opus and does the deciding: design, debugging, and reviewing
diffs. Hand the mechanical part to the `implementer` (also Opus) once the approach
is settled and the change spans more than a few edits: the edit-and-test loop then
runs in its context instead of growing this one, which is what keeps usage down.
Brief it with the files, the decisions taken, the acceptance criteria and the
commands to run, then read its diff and rerun the tests before calling the work done.
The reading-heavy `Explore` and `researcher` run on Sonnet for speed.

For a change to a CDK app (the `*-infra` repos), run `cdk-reviewer` before committing.

## Spor

For questions about Spor (Vy's design system, `@vygruppen/spor-react`), load the
`find-docs` skill before calling the `spor` MCP tools: it says which tool answers
what, where the tools fall short, and how to check the version the repo builds
against.
