# Herdr app, part 2: what a sandboxed agent must not reach

Part 2 moves the agent fleet, the sandbox socket and cross-agent mail to Herdr
([part 1](herdr-app-part1.md)). In tuios, pane grants (`read,write,mail,task`,
set by `nono/launch-agent`) decide what a sandboxed agent may do over the
socket. herdr's socket has no caller identity: whoever can connect controls
every pane, including the login shells, which run outside any sandbox. Today
`liflig-base` denies the herdr and Rex sockets, so sandboxed agents can't drive
herdr at all. Part 2 has to grant something, and this list is what that grant
must not allow.

Source: closed PR #1 (pi + herdr, Oct 2026), verified against the **herdr
0.9.5 TUI** on Linux. herdr-core (`hc`) is a separate runtime. Recheck every
row against it before relying on it.

## Escapes to test

| Path | Why it escapes | What closed it in PR #1 |
|---|---|---|
| `pane run`, `send-text`, `send-keys` into a shell pane | The shell runs unsandboxed with the user's rights | Denied outright |
| `agent start --kind <safe> --kind claude` | herdr keeps only the **last** `--kind`; argv allowlists can't express "kind is X" | A broker writes `--kind` itself; caller args only after `--` |
| `agent start --kind claude` with permissive flags | Starts an agent with a wider sandbox or none | Only kinds whose launcher sandboxes them; bypass flags rejected |
| `pane split --env=VAR=…` (one token) | Slips past a check for `--env`; a shell hook that evals a variable in the new pane (then `fish/conf.d/50-herdr-exec.fish`, since removed) runs it unsandboxed | No layout commands at all; broker splits take no `--env` |
| `pane report-agent … -- <command>` | herdr runs `<command>` to resume the session after a restart | Any `--` denied |
| Prompting or sending keys to the user's own agent | Steers an agent outside the caller's sandbox | Target must be one the caller started; herdr refuses a prompt when the pane's live process isn't that agent |
| A self-written socket client (`nc -U`, python, `curl --unix-socket`) or a downloaded herdr binary | Talks to the socket without the CLI | Socket not granted to the sandbox; Seatbelt denies the connect |
| Running the real herdr binary by path | Skips a mediating shim | nono denies exec and read of a mediated command's binary |
| A plugin that opens panes with a launch script (`plugin pane open --env …_LAUNCH_SCRIPT=…`, as pi-herdr-subagents does) | herdr runs a script the agent wrote, unsandboxed | Plugins not reachable from the sandbox |
| OSC 7577 (`hc` and Rex): a program that holds `OSC7577_TOKEN` registers a resume command | The host runs it, unsandboxed, when it restores the lost pane; the app marks every pane `keep` | Not in PR #1. `liflig-base` strips the token (`deny_vars`); probe K9 |
| `integration install <agent>` | Writes an extension that holds the socket | Not installed; costs session resume after a herdr restart |
| `pane read` of any pane | Reads the user's shells and other agents | Accepted risk (same as tuios `read`) |

A child agent's `--cwd` also matters: its login shell runs mise activation
there, so limit it to the work roots.

## Two ways to grant herdr, neither built

1. **nono command mediation** (PR #1, tested on Linux only): the sandbox never
   holds the socket; a nono shim runs `herdr` outside it after an exact-token
   argv check. It holds only if the allowlist is reads plus one broker script
   that builds every changing command line itself. argv matching can't see
   last-`--kind`-wins, `--env=` as one token, or `--` payloads.
2. **A socket gate** (designed, never built): a small process outside the
   sandbox listens on its own socket and `HERDR_SOCKET_PATH` points at it, so
   the CLI and integrations work unchanged. It filters each request by method
   and parameters and denies anything unknown:
   - allowed: reads; state reports for the caller's own pane; `--no-focus`
     splits and tabs without `env` and with `cwd` in the work roots;
   - only for panes and tabs the caller created: close, focus, rename, prompt,
     send keys;
   - agent start: only kinds whose launcher sandboxes them, strict argument
     pattern, permission-bypass flags rejected;
   - denied: raw pane input (except named viewer commands such as hunk),
     plugins, integrations, layouts, server commands.

The gate is the sounder of the two: it filters parsed requests instead of
command lines, and works whichever sandbox grants its socket. Prefer upstream
caller authorization if herdr ships it ([discussion #514](https://github.com/herdrdev/herdr/discussions/514),
[issue #2109](https://github.com/herdrdev/herdr/issues/2109)); check their
state first.

## Before moving the fleet

- [ ] Check whether herdr-core has per-caller authorization or scoped tokens.
- [ ] Rerun every row above against `hc` from a sandboxed pane.
- [ ] Decide mediation, gate or upstream; then grant the socket in
  `liflig-base` (and only there).
- [ ] Cross-agent mail: herdr has no counterpart to tuios mail; Collie
  WalkyTalky works across machines but types into panes.
