# tuios-gate

A tuios socket of its own for each sandboxed agent, in front of the real
daemon. `nono/agent-sandbox` starts one per agent session on the host when
`TUIOS_ENV=1`, and the agent's `tuios` (CLI, hooks, MCP server) reaches the
daemon only through it.

## Why

The daemon starts programs outside any sandbox: a pane that opens a window,
splits, or starts an agent gets a process on the host. Pane grants could only
take those verbs away (`read,write,mail,task`), so sandboxed agents had no
splits, renames, layouts or child agents. The gate keeps the pane's own grants
(the daemon default, `admin`) and decides per verb instead, so a split or a
started agent runs through `agent-sandbox` and stays in nono.

## How it works

- `agent-sandbox` makes `~/.local/state/nono-tuios-gate/<pid>-<random>/tuios/`
  (mode 700), starts `tuios-gate` there with `--parent-pid` set to its own pid
  (which nono keeps after the exec), and exports `XDG_RUNTIME_DIR` (the session
  folder) and `TUIOS_SOCKET` (the gate's socket). If the gate does not come up
  within 2 s it warns and exports nothing: the agent then has no tuios. It never
  falls back to the real socket.
- Each client connection gets its own connection to the daemon. The daemon
  places a caller by its pid, walked up to a pane, so it sees the gate as the
  agent's pane: per-pane state, mail and hooks work as before.
- Only the JSON verb protocol passes. A binary client is closed, and the verbs
  that turn a connection into bytes (`stream-pane`, the `open-*` verbs) are
  denied.
- `policy.toml` puts every verb in one group:
  - `allow`: forwarded unchanged. `stash-put` passes only by content and
    `send-agent-message` only with attachments from the stash, since the
    daemon reads a named path as you.
  - `own_session`: pane contents (`capture-pane`, `search-panes`,
    `pane-history` and the like), and the verbs that close, move, swap,
    resize or hide panes and workspaces (`close-window`, `close-workspace`,
    `move-window`, `swap-window`, `zoom-window`, `arrange`, the
    `set-layout*` verbs, `set-window`), only for the session the agent
    started in (`--session`). A missing session is filled in, another is
    refused (`move-window --to-session` too), and every pane the call names
    (`window`, `with`, `beside`, `pane`, `target`) is checked against
    that session's list. `kill-session` stays denied, own session included.
  - `spawn`: `new-window`, `split-window`, `new-session`, `start-agent`
    and `delegate`. The program becomes
    `/usr/bin/env -u NONO_CAP_FILE <abs path>/agent-sandbox <argv...>`, and a pane
    with no command gets `agent-sandbox` alone (a sandboxed fish).
    `agent-sandbox` runs on the host before nono, and the daemon starts it with
    `env` on top of its own environment, so `env` becomes the gate's own `PATH`
    (the host PATH `agent-sandbox` was started with) and the agent's
    `AGENT_HARNESS`, nothing else. The variables the call asked for are set
    inside the sandbox instead, by `/usr/bin/env K=V ...` after
    `agent-sandbox`; the `PATH` the tuios CLI sends is dropped. Refused there
    too: `NONO_*`, `TUIOS_*`, `HC_*`, `TMUX`, `TMUX_PANE`, `XDG_RUNTIME_DIR`
    and `OSC7577_TOKEN`, which would point the child at another session's gate
    or identity. Shapes that cannot be rewritten safely are
    refused per call: another host, a non-terminal window, a preset or the
    `protocol` mode on `start-agent`, a worktree `delegate`.
  - `deny`, and any verb the file does not name: answered with the daemon's
    own error shape, code `forbidden`, and never sent.
- It logs one line per refused or rewritten request to `gate.log` in the
  session folder, without parameters, and exits when the agent-sandbox process
  is gone, removing its socket. `agent-sandbox` sweeps session folders older
  than 3 days whose process is gone.

## Threat model

- The gate runs on the host and acts with the pane's `admin`. Everything rests
  on the agent not reaching the daemon any other way: `liflig-base` denies
  `/private/tmp/tuios-$UID` (the main socket, `.herdr`, `.link`,
  `.link-human`, named servers) and grants only
  `~/.local/state/nono-tuios-gate` for connecting. That deny must hold.
- A spawn's `env` never reaches the host side of the child. Before this, a
  `PATH`, `HOME` or `MISE_*` passed with `split-window` or `start-agent` chose
  what `agent-sandbox` ran on the host (`od`, `nc`, `mkdir`, `mise`) before
  nono started, and `AGENT_HARNESS` chose the child's profile.
- `ask-human` goes over the main socket as a verb, so the gate carries it; the
  `.link-human` socket is only for link streams a hub vouched for and is not
  needed inside the sandbox.
- What stays open on purpose: focusing, naming and colouring panes,
  workspaces and sessions anywhere, mail to every session, task cards, and
  TML. A TML action such as `pane('send-text', ...)` or
  `pane('new-window', ...)` runs when the person clicks it, from their client,
  outside the gate.
- Host-only, not through the gate: herdr compatibility (`tuios.sock.herdr`,
  used by Collie), `tsk dispatch`, the approvals bridge, the Rex backend, and
  anything that types into panes (`send-text`, `send-keys`, `ask-agent`,
  `queue-prompt`).

## Updating the policy

After a tuios update, run `mise run nono:tuios-gate-check`. It lists verbs the
policy does not name (denied until placed) and verbs tuios dropped. Read the
verb in `tuios list-verbs <verb>` before placing it, and deny when unsure: a
verb that starts a program, reads or writes a host path, types into a pane or
reaches another machine belongs in `deny` unless the gate can rewrite it.
Gates already running keep the policy they read at start.

Tests: `python3 -I -B -m unittest discover -s nono/tuios-gate -p 'test_*.py'`
(a fake daemon socket; nothing reaches tuios).
