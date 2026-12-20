# pi extensions on the Pi

Ours: `footer.ts`, `write-guard.ts`.

Copied unchanged from pi's examples
(https://github.com/earendil-works/pi/tree/main/packages/coding-agent/examples/extensions,
MIT, commit 25340f2, 2026-12-20). They import only what pi bundles, so they
load in the standalone binary. Refresh them by copying again.

| Extension | Gives |
|---|---|
| `subagent/` | `subagent` tool: agents in `~/.pi/agent/agents` (`../agents`) |
| `plan-mode/` | `/plan`: read-only tools, then numbered steps |
| `todo.ts` | `todo` tool and `/todos` |
| `git-checkpoint.ts` | a `git stash create` per turn; `/fork` offers it back |
