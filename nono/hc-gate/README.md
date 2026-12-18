# hc-gate

A herdr-core socket of its own for each sandboxed agent, in front of the real
core. `nono/agent-sandbox` starts one per agent session on the host when it
runs in a herdr-core terminal (`HC_TERMINAL_ID` set, `HC_TERMINAL_SOCKET` a
socket), and the agent's `hc` reaches the core only through it.

## Why

herdr-core checks nothing per client. Any process on its socket can start a
program on the host (`terminal.run`, `machine.exec`), type into any terminal,
read any screen, and name any `caller` it likes: `caller` is what the client
says, normally `HC_TERMINAL_ID`. So `liflig-base` denies the core's socket
(`~/.local/state/herdr-core`), and without a gate a sandboxed agent has no `hc`
at all. The gate gives it the part that is safe: starting sandboxed children,
and talking to them.

## How it works

- `agent-sandbox` makes `~/.local/state/nono-hc-gate/<pid>-<random>/` (mode
  700), starts `hc-gate` there with `--parent-pid` and `--label-pid` set to its
  own pid (which nono keeps after the exec), and exports `HC_SOCKET` and
  `HC_TERMINAL_SOCKET` as the gate's socket. If the gate does not come up within
  2 s it warns and unsets both: the agent then has no `hc`. It never falls back
  to the real socket.
- Only plain JSON-RPC 2.0 passes: one request object with named params per
  line. Batches, positional params and framed mode (`hello {framed: true}`,
  which carries attach and put streams) are refused. A refusal is the core's
  own error shape, code -32000 with `data.kind` `denied`.
- Every call that has a `caller` parameter gets the gate's `--caller`, the
  agent's `HC_TERMINAL_ID`, whatever the client sent.
- `policy.toml` places every method of the core's schema in one group:
  - `allow`: `hello` (plain, and not another core dialing in), `server.status`,
    `rpc.discover`.
  - `spawn`: `terminal.run`. The program becomes
    `/usr/bin/env -u NONO_CAP_FILE <abs path>/agent-sandbox <argv...>`; a `line`
    becomes `sh -c <line>` after that prefix, and no program a sandboxed fish.
    So `argv[0]` is never a template name, whose command would run on the
    host. The new terminal's parent is the agent's (`caller`), `keep` is false,
    `cwd` must resolve under the folder the agent started in or a root in
    `sandboxed-roots` (default: the agent's folder), and `env` takes only
    `TERM`, `COLORTERM`, `LANG`, `LC_*`, `NO_COLOR`, `FORCE_COLOR` and the
    `TUIOS_AGENT` / `HERDR_AGENT` hints; the gate adds its own `PATH` (the host
    PATH `agent-sandbox` was started with, as the core's own is the app's) and
    the agent's `AGENT_HARNESS`. Refused per call: `on` (another machine),
    `parent`, `no_parent`, `outlive_parent`, `keep`, and a label `nono-sandboxed`
    or `herdr.*` other than `herdr.space` and `herdr.tab`.
  - `family`: the terminal methods, each pinned to one address (a name is
    resolved first, so it cannot change under the call) within the agent's
    family:

    | Method | Reaches |
    | - | - |
    | `terminal.list`, `terminal.get`, `events.subscribe` | own terminal, descendants, a sandboxed parent |
    | `terminal.read`, `terminal.wait` | own terminal, sandboxed descendants and parent |
    | `terminal.send`, `terminal.interrupt` | live sandboxed descendants, parent and own terminal; never `force` |
    | `terminal.label`, `terminal.kill`, `terminal.rm` | descendants |

    `terminal.list` replies keep only those terminals and no machines.
    `events.subscribe` takes no `docs` (the Herdr app's layout lives in one),
    and without a `terminal` or `children_of` filter gets `children_of` the
    agent's terminal.
  - `deny`, and any method the file does not name: `server.stop`/`restart`,
    `network.*`, `machine.*` (`machine.exec` runs on the host), `file.*` (as
    the core, unsandboxed), `doc.*`, the framed streams (`terminal.attach`,
    `terminal.keys`, `terminal.put*`, `stream.*`), `terminal.keep`,
    `templates.list`.
- For the methods it rewrites or scopes the gate knows every parameter
  (`PARAMS` in `hc-gate`) and refuses one it does not, so a parameter a newer
  core adds is not forwarded unchecked. `mise run nono:hc-gate-check` diffs
  `policy.toml` and `PARAMS` against `hc schema`.
- It logs one line per refused or rewritten request to `gate.log` in the session
  folder, without parameters, and exits when the agent-sandbox process is gone,
  removing its socket. `agent-sandbox` sweeps session folders older than 3 days
  whose process is gone.

## What runs sandboxed

The gate types into and reads only terminals it can tell run sandboxed:

- the terminal's own program (`argv`) is `agent-sandbox`, through the wrapper
  above or by its absolute path, so when it ends the terminal finishes rather
  than falling back to a shell; and
- if the core keeps the terminal (`keep`: the Herdr app turns it on when it
  adopts one as a pane), its foreground process is still the one its gate
  labelled at start (`nono-sandboxed=<pid>`, set on the real socket, never
  settable through a gate). A kept terminal that the core recovers after a
  crash runs a shell on the host in its place, with another pid.

A finished terminal counts only if it was never kept.

## Threat model

- The gate runs on the host and acts on the core as the user. Everything rests
  on the profile denying the core's own socket and folder
  (`~/.local/state/herdr-core`) and `OSC7577_TOKEN`, so the gate is the only
  way in and a sandboxed program cannot name a resume command.
- The agent cannot widen its family: it cannot pick its `caller` or a child's
  `parent`, set the `nono-sandboxed` label, or reach a terminal on another
  machine. A child's environment cannot carry `HC_TERMINAL_ID`, so the child's
  own gate is placed at the child.
- Typing into the agent's own pane is refused when the pane's program is a
  shell (an agent started by typing `claude`): the agent could otherwise queue
  text that lands in the shell once it exits.
- Not covered: what the core itself types into a parent about its children
  (`no_notify`), the facts (argv, cwd, title, labels) of the agent's own
  descendants after a recovery, and a send already in flight at the moment the
  core recovers a kept terminal.

## Limits

- A child cannot type into a parent that a person started in a pane: that
  parent's program is a shell. The parent waits on its children
  (`hc wait --children any`) and reads them instead. Two agents started with
  `hc run` (or started from a pane as `hc run -- agent-sandbox claude` on the
  host) can message each other both ways.
- No templates: `hc run <template>` starts the template's own command.
- A kept terminal's screen cannot be read once it has finished.
- An agent whose own fish runs a job with job control moves the foreground off
  the labelled pid: while that job runs, a kept terminal counts as not
  sandboxed.

## Tests

```sh
python3 -I -m unittest discover -s nono/hc-gate -p 'test_*.py'
mise run nono:hc-gate-check     # on the Mac, against the installed core
```
