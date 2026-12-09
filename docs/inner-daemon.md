# Inner tuios daemon: one sandbox per daemon

Status: planned, not built. Findings from experiments on 2026-12-09.

## Why

Sandboxed agents run one nono session each, with tuios grants cut to
`read,write,mail,task` because the outer tuios daemon starts programs outside
the sandbox. That never isolated agents from each other (one profile, every
work folder, the same brokered tokens); it only kept them from the host. It
costs: no splits, renames, fan-out or delegate for sandboxed agents, the
`pane-control-guard` hook, Inbox detours, and leading from `~/dotfiles`,
which runs unsandboxed and drew 96% of permission prompts (20 Nov to 5 Dec).

A second tuios daemon running inside one long-lived nono session flips that:
everything it starts inherits the sandbox, so every pane in it can be admin.

## Target picture

| Where | What |
|---|---|
| Inner daemon (`tuios --server sbx`), one nono session | Cockpit and task rooms, workers in every repo, mail between all of them. Every pane admin. Your tuios client attaches here day to day. |
| Host, outside | Your client process, host services (token reads, registry gate, approvals bridge), short `dotfiles` sessions for host config only (not auto mode). |
| Between them | Config needs as tsk tasks (`~/.tsk` is writable in the sandbox). The host can always reach the inner socket; the inner side never reaches the outer one. |

Cockpit: a lead per task, not a permanent room. `~/cockpit` keeps
`bin/brief` and `/morning`; `bin/open T<n>` opens a task room (brief.md,
status.md, questions.md) on the inner daemon. Workers report in a fixed format.

## What the experiments showed

- The daemon starts inside nono. The tuios daemon app and service are not
  installed, so nothing starts it outside the sandbox.
- Sandboxed clients cannot reach an ungranted socket (`Permission denied`), so
  the inner profile needs its own socket folder granted
  (`unix_socket_dir: /private/tmp/tuios-$UID/servers/sbx`). `nono why`
  misreports sockets on macOS; test with a real connect.
- **Escape found and closed:** with the outer sockets granted (inherited from
  liflig-base), an inner pane got admin on the outer daemon, placed in the pane
  hosting the inner daemon. `filesystem.deny` on `tuios.sock`, `.herdr`,
  `.link` and `.link-human` closes it.
- The daemon refuses to start while `TUIOS_SOCKET` names the unreachable outer
  socket: start it with `env -u TUIOS_SOCKET -u TUIOS_PANE_ID -u
  TUIOS_PANE_TOKEN -u TUIOS_WINDOW_ID -u TUIOS_SESSION`, plus
  `TUIOS_NO_SERVICE=1 TUIOS_NO_DAEMON_APP=1`.
- A daemon started inside an agent's own nono session outlives it, adopted
  by launchd, still sandboxed but without proxy, approvals or audit. Hence
  its own long-lived session.
- Inner panes: shell runs in nono, admin on the inner daemon, repo writable,
  `~/dotfiles` not. fish cannot load its config or write history there: use a
  plain shell. Claude Code starts (one Touch ID for the brokered tokens).
- `tuios --server sbx pane-view -w <pane>` in an outer pane shows an inner
  agent with its state in the outer rail. Daemon links need ssh with sshd
  (Remote Login is off), so they are not used.
- Startup of the daemon's nono session took about 70 s once; not yet explained.

## Decisions

- Renewal on demand, nothing on a timer:
  - brokered tokens by their TTL (already so);
  - the twg cloud ID stored once without expiry;
  - one shared temp folder;
  - whatever opens the inner daemon (`prefix+alt+c`, an attach wrapper)
    restarts it when it does not answer, clearing a stranded daemon first.
- tuios updates: `update:tuios-nightly` also runs
  `tuios --server sbx daemon upgrade --binary <new>` when `sbx` runs, and
  only warns when that fails. Needs the live-upgrade folder grant below.
- nono profile changes need a restart from the host (Seatbelt cannot be
  widened in place): a "Restart sandbox" key or palette action, run by the
  tuios client on the host: save and stop the daemon, start a new session,
  `resurrect`, resume agents. Batch them; "Allow this session" covers new
  hosts until then.
- Mail stays inside the inner daemon; no relay.
- Rollback: the outer daemon is untouched; stop using `sbx`.

## Tests before building

1. Live upgrade inside the sandbox with `~/Library/Application Support/tuios-servers` granted.
2. A client-side key command runs on the host, and inner agents cannot trigger it (`tuios actions run`).
3. `resume-agent` brings Claude conversations back after a restart.
4. Claude Code's tuios hooks and status line report to the inner daemon.
5. twg accepts a stored cloud ID that never expires.

## Still to design

- Approvals bridge: target the inner daemon; with one session for all agents
  it cannot tell which agent asked, so route to the Inbox or the cockpit.
- Point Collie, the Rex keys and other host tools at `sbx`.
- Cockpit move: `~/cockpit` back on `nono/sandboxed-roots`; decide on an
  Obsidian vault grant; `bin/open` as task rooms.
- Docs: AGENTS.md sandboxed-pane caveats, `nono/CLAUDE.md`, vault notes.
- Rollout order; start fresh rather than moving today's outer sessions.

## Prior art

Researched 2026-12-09 (self-reports, not measurements): a lead per task beats a
permanent central room; state lives in files; 3 to 8 live agents, answered in
batches; fixed report formats; the human gate (push, merge) stays outside the
sandbox. Sources: Leggett, Holloran, pkarnal, Jones, Willison, Hashimoto,
Ronacher, Steinberger, the T3 Code multi-project discussion, bdxn.
