# agent-sessions

Every coding-agent session on this machine, across repositories and harnesses,
with the tuios pane each one runs in. `agent-sessions.nu` is the CLI behind the
`agent-sessions` television channel (`tv agent-sessions`, F6) and the Raycast
script command in `~/dotfiles/raycast/scripts/agent-session.sh`.

## Where the data comes from

- **atuin lists the sessions.** `adapters/atuin.nu` reads the threads atuin
  captured on this machine, for every harness, so a session shows up whether
  or not it is open anywhere. Sessions from before threads capture was turned
  on need `atuin threads import` once.
- **tuios marks the live ones.** `tuios list-agents --all-sessions` reports
  `harness_id` and `agent_session_id` for every agent pane. Together they make
  the session key, so a row knows its pane exactly. tuios keeps no history of
  closed conversations, so it can only overlay, never list.

## CLI

```
agent-sessions.nu list [all|live|here|<harness>] [--json]
agent-sessions.nu find [words...] [--json]       newest session matching every word
agent-sessions.nu info <key> [--json]
agent-sessions.nu get <key> <field>              id cwd title transcript resume pane key
agent-sessions.nu copy <key> <field>
agent-sessions.nu preview <key> [chat|reply|activity|pane]
agent-sessions.nu open <key> [--fork] [--dry-run]
```

A key is `<harness>:<session id>`, with tuios's harness ids (`claude-code`,
`pi`, `codex`, ...). `here` is the repository the command runs in and all its
worktrees. `--json` output is the adapter record plus `key` and `pane` (null
when no pane runs it), which is what a Raycast extension or another tool reads.

`open`:

1. A pane runs the session: focus it and switch the client to its tuios
   session.
2. A pane holds the session but its agent exited (a shell at its prompt, or a
   pane a daemon restart brought back): focus it and run `tuios resume-agent`
   there. tuios builds the command from the harness manifest and the flags
   the agent was started with (model, effort, permission mode), and types it
   into the pane's shell. `tuios list-agents --all` reports such panes with
   the conversation id and an empty harness, so one call finds them.
3. Otherwise, inside tuios (or with `AGENT_SESSIONS_TUIOS=1`): open the
   repository's tuios session with `../tuios-session.sh`, which finds or
   creates it and names a worktree's session as tuios does, then open a pane
   there with `tuios new-window ... -- fish -C '<resume command>'`. The pane
   outlives the agent and shows why a resume failed, the agent reports its
   own conversation id through its hooks (so the pane becomes case 2 once it
   exits), and new-window returns at once, so the picker's popup closes
   before the agent starts. `tuios start-agent` is for an agent starting a
   helper: it waits until the helper is ready and makes it the caller's
   child, neither of which a resumed conversation wants. `resume-agent`
   cannot serve here, since storing an id on another pane
   (`set-agent-session -w`) needs the respond grant.
4. Inside herdr (`HERDR_ENV=1` and not tuios, whose panes set it too): live
   panes come from `herdr agent list`, whose `agent_session.value` is the
   conversation id, and Enter focuses one through `../herdr-focus.sh`.
   Otherwise it opens a tab in the herdr workspace that has a pane in the
   checkout (or a new workspace) and types the resume command into its
   shell with `herdr pane run`, so the pane outlives the agent.
5. Outside both: `cd` to the directory and exec the resume command.

When the session's directory was removed, `open` first recreates it as a
worktree of the session's branch (`git worktree add`), from the nearest
ancestor that is a repository or the checkout a `.../worktrees/<repo>/...`
path names. It refuses when the branch is gone. `--dry-run` prints the plan.

## Writing an adapter

`atuin.nu` is the only adapter. The contract stays, so a harness atuin does
not capture, or one that needs more than atuin keeps (`transcript`, `size`),
can get a file of its own again; `atuin.nu` then leaves that harness out.

An adapter is an executable at `adapters/<harness id>.<ext>`; the file's stem
must be the harness id tuios uses, or live panes will not match. A key whose
harness has no adapter file goes to `atuin.nu`, the one adapter whose records
carry harness ids other than its stem. It answers three commands and writes
JSON to stdout, one object per line. Exit non-zero for an unknown id.

`list` and `info <id>` print session records:

| field          | type            |                                                        |
| -------------- | --------------- | ------------------------------------------------------ |
| `harness`      | string          | the harness id: the file stem, the thread's in atuin.nu |
| `id`           | string          | what the harness resumes by and tuios records          |
| `title`        | string          | one line                                               |
| `first_prompt` | string          | one line                                               |
| `cwd`          | string          | directory the session runs in; resume starts there     |
| `branch`       | string          | git branch, `""` when unknown                          |
| `created`      | int ms \| null  | epoch milliseconds                                     |
| `updated`      | int ms          | last activity; rows sort on it                         |
| `size`         | int \| null     | transcript bytes                                       |
| `transcript`   | string          | path of the file the session is read from              |
| `resume`       | string[]        | argv that resumes it in `cwd`                          |
| `fork`         | string[] \| null| argv that resumes it as a new session, null if none    |

`messages <id>` prints the conversation in order, harness noise left out:

```json
{"role": "user|assistant", "text": "...", "tools": [{"name": "Edit", "hint": "one line", "file": "/abs/path"}], "at": "ISO time"}
```

`file` is optional and feeds the files list of the `activity` preview; tool
names are compared case-insensitively (`edit`, `write`, `read`).

`list` runs on every picker open, so keep it under half a second. All adapters
run in parallel and one that fails is skipped.

## Adapters

- `atuin.nu`: atuin's thread index (`atuin threads list --this-host
  --exclude-subagents`), for every harness atuin captures (claude-code, codex,
  opencode, pi, copilot, grok, kiro, amp, ...) that has no adapter file here,
  so nothing is listed twice. Records keep the thread's harness id. atuin
  keeps the directory a thread was last in, so `cwd` is that directory's git
  top level (one git call per distinct directory), or the directory itself
  when it is gone or outside git. `resume`
  and `fork` are `atuin resume <atuin id> [--fork]`, which knows each
  harness's command and writes a deleted transcript back out from atuin's
  copy; it refuses when the transcript has moved past what atuin captured, and
  the pane shows why. `transcript` is empty and `size` null: atuin reports
  neither. Lists nothing when atuin or its daemon is missing. Never call
  `atuin resume --print` here: with `--fork` it still forks.
