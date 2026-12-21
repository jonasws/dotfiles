# rex-gate

A Rex gate for each sandboxed agent that runs in a Rex terminal. `nono/agent-sandbox`
starts one per agent session on the host when `REX_BLOCK` is set, and puts
`shim/rex` first on the agent's PATH. The agent's `rex` reaches Rex only
through it.

## Why

Rex checks nothing per client. Whoever reaches its socket can:

- run Lua on the host (`rex do`);
- start programs outside nono;
- type into and read every terminal, in every session.

The Rex team treats the socket as the Unix user's: blocking it is the sandbox's
job, not Rex's. Rex's wire format is not published either, so this gate does
not proxy the socket. The shim sends the command line to the gate. The gate
builds its own command line for the real `rex` on the host, or refuses. Every
community tool for Rex found so far wraps the CLI the same way.

## How it works

- **Who is calling.**
  - `agent-sandbox` passes the gate `REX_BLOCK` as Rex set it, read on the host
    before nono, and its own pid, which nono keeps as the block's foreground
    process.
  - The agent's own `REX_BLOCK` is never read.
  - Each connection's peer pid (`LOCAL_PEERPID` on macOS) must descend from that
    pid, so another agent that finds the socket cannot use it.
- **Where.**
  - Every command names the agent's session with `-s <its block>`.
  - Every block argument is first resolved against that session's
    `rex block ls` to one full ID: full ID, then a label (ignoring case), then an
    ID suffix of four or more characters, as Rex matches them. An ambiguous
    match is refused.
- **Sandboxed blocks.**
  - Each gate writes its block and agent-sandbox pid to
    `~/.local/state/nono-rex-gate-registry`, which liflig-base denies.
  - A block counts as sandboxed while that pid is alive and the block's
    foreground process (the terminal's `process` method) is it or descends from
    it.
  - An agent started from a shell stops counting when it exits and the shell is
    in front again.
- **Spawns.**
  - Spawns run `/usr/bin/env -u NONO_CAP_FILE <agent-sandbox> [CMD...]` with
    `--shell=none`.
  - The gate sets the host PATH that `agent-sandbox` started with, and the
    agent's `AGENT_HARNESS`.
  - The folder must be inside the agent's folder or a root in `sandboxed-roots`.
- **Refusals.**
  - A refused command exits 126 with the reason on stderr, and is logged in the
    session's `gate.log`.
  - Combined short options, unknown options, a second spelling of an option and
    global options are all refused. So `-sother`, `--session=x`, `-S host` and
    `--timeout` never reach Rex.

## What an agent may run

| Command | Reaches | Sent as |
| - | - | - |
| `ls`, `session inspect` | its session | `session inspect <block>` |
| `block ls [--json] [-q] [--short=false]` | its session | `block ls -s` |
| `block inspect [BLOCK]` | blocks in its session | `block inspect -s` |
| `capture [-b B] [--trim] [--unwrap] [--format]` | sandboxed blocks | `capture -s -b` |
| `send [-b B] [--submit] [TEXT]` | sandboxed blocks | `send -s -b`, the text on stdin |
| `send-key [-b B] [--action] KEY...` | sandboxed blocks | `send-key -s -b -- KEY...` |
| `split [--split] [--ratio] [-c] [--label] [--focus] [--json] [-- CMD...]` | beside its own block | `split -s -b <own> --shell=none -- <agent-sandbox> CMD` |
| `run [-c] [--label] [--focus] [--json] [-- CMD...]` | a new window in its session | `run -s --shell=none -- <agent-sandbox> CMD` |
| `wait BLOCK [--for] [--json]` | blocks in its session | `wait -s` |
| `ask -b B [TEXT] [--json] [--lines] [--ready-timeout] [--stall-timeout] [--timeout]` | other sandboxed blocks | composed by the gate, below |
| `block close BLOCK...`, `block rename [BLOCK] LABEL` | blocks this gate started | `block close -s`, `block rename -s --` |
| `api list`, `api describe METHOD`, `help` | documentation only | as given |

Everything else is refused:

- `do`, so no Lua;
- `api call` and `block call`, so no raw methods;
- `kill`, `session …`, `window …` and `block new`;
- `forward`, `cp`, `open`, `app`, `events` and `server` (`ask` streams events
  inside the gate);
- layout commands;
- `--host`, `--server`, `--keep-open`, `--interactive`, `--env` and `--wait`.

Wait for a child with `rex wait`.

## Asking another agent

Rex has no ask verb, and an agent behind the gate may not stream events, so
`rex ask` is the one command the gate composes itself, after tuios's
`ask-agent`. Rex's program status (OSC 7501, or its own detection for coding
agents) tells it where the other agent is:

1. **Take a turn.** One ask of a block at a time, across every agent's gate,
   through a lock file beside the block's registry entry.
2. **Listen first.** It starts `rex events -s <session> --json` before typing,
   so a short turn is not missed.
3. **Wait until ready.** The root status record is `idle`, `done`, `error` or
   absent. `blocked` refuses with `agent_blocked` and types nothing, since the
   text would answer the agent's prompt.
4. **Type.** `send -s -b --submit`, the text on stdin.
5. **Check it took it.** Within the stall timeout the status must turn
   `working`, `blocked`, `done` or `error`; otherwise `prompt_stalled`.
6. **Wait for the turn.** Until the status is at rest again (answer), turns
   `blocked` (`agent_blocked`, with the screen), the agent exits (`exited`) or
   the timeout passes (`timeout`, with the screen).
7. **Answer.** The last `--lines` lines of `capture --trim`, or JSON with
   `--json`.

Limits: the reply is the screen, not the agent's transcript, so a long answer
may have scrolled away. Agents that move work to a background shell report
`idle` early. Who asked is not on the text: the other agent sees typed input,
as from its user (Rex has no sender tag yet).

## Checks

- `python3 -I -m unittest discover -s nono/rex-gate -p 'test_*.py'` runs the
  tests against a fake `rex`.
- `mise run nono:rex-gate-check`, from a Rex terminal on the Mac, after each
  Rex update. It confirms that `rex help` lists each flag the gate sends and
  that `rex block ls --json`, the `process` method and the `program_status`
  method have the fields the gate reads. It also lists the Unix sockets Rex listens on, which liflig-base must
  not grant.
