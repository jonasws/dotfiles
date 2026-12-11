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

## Code Mode

Sessions run with `CLAUDE_CODE_EXPERIMENTAL_CODE_MODE`: the tools are `REPL` and
`Poll`, and everything else is called from a script. That changes how the rest of
these files apply:

- **Shell first, MCP by name.** `$` reaches every CLI these files name. An MCP
  tool is found only through `searchTools`, so call one only where these files or
  its server's instructions name it. Before its first call in a session, read its
  input with `searchTools` or `describeTool`: schema defaults are not shown, and a
  guessed argument name is refused.
- **Process inside the script.** Bulk work (many files, many queries) runs in one
  script and returns only what the next decision needs, not one call per item.
- **Look before concluding.** A summary computed in a script can hide failed
  inputs. Check that intermediate results hold real data before building on them,
  and treat `exitCode: null` as no result yet (the command moved to the
  background), never as an empty one.
- **No waiting in a script.** For CI runs, deploys and other long waits, start the
  command in the background or use `Monitor`, then end the turn; don't `sleep` in
  a loop inside a script.
- **No stdin in `$`.** A `$` call has nothing on stdin: `git commit -F -`,
  `< /dev/stdin` or a tool's `--stdin` hangs until the user interrupts it. Write the
  input to a scratchpad file and pass its path (`git commit -F <path>`), or use the
  tool's one-item form instead of its stdin batch form.
- **Only `$` is sandboxed.** The script's own file, web and MCP calls run outside
  nono, under the permission rules and hooks alone.

## Spor

For questions about Spor (Vy's design system, `@vygruppen/spor-react`), load the
`find-docs` skill before calling the `spor` MCP tools: it says which tool answers
what, where the tools fall short, and how to check the version the repo builds
against.
