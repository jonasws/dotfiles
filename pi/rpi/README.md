# pi on the Raspberry Pi

A minimal [pi](https://github.com/earendil-works/pi) setup for the headless Pi
that `user-data` provisions: Anthropic only, Catppuccin Mocha, a one-row footer,
keys behind fnox's credential proxy, and pi in fnox's OS sandbox.

```
rpi/
├── settings.json          # Mocha, Claude Opus 5.5 only, codemode, quiet startup (copied, not linked)
├── extensions/footer.ts   # dir, branch | model · thinking · context % · cost
├── extensions/write-guard.ts # blocks write/edit outside the project
├── AGENTS.md              # instructions for every pi session here (~/.pi/agent/AGENTS.md)
├── agents/                # subagents: implementer, researcher, cdk-reviewer
├── extensions/subagent/ … # pi's examples: subagents, /plan, todos, git checkpoints
├── fnox.toml              # fnox: Homelab vault, keys, daemon, proxy rules, sandbox (not linked)
├── launch                 # `pi` (bashrc): pi behind fnox's proxy, in its sandbox (not linked)
├── lib/op-token.sh        # mise on PATH, service account token for fnox alone
├── mcp.json               # MCP servers: Context7, Exa, AWS Knowledge (hosted), atuin (stdio)
├── anthropic-auth-check   # asks the Anthropic API (curl) whether the key works
├── starship.toml          # starship's Pure preset: plain text, ❯ on its own line
├── bashrc                 # sourced by ~/.bashrc: mise, atuin, starship, fnox warmed at sign-in, pi()
├── install.sh             # links pi's files into ~/.pi/agent, the mise, atuin and starship configs
├── phone-setup            # herdr service, Collie, Tailscale operator and linger
├── herdr.toml             # herdr on the Pi: Mocha, no onboarding
├── collie.toml            # Collie: mirror herdr, no telemetry
├── launchers.toml         # Collie's + Launch rows: pi, pi --continue, pi --resume
└── verify                 # checks the key chain, then the PWA on the MagicDNS name
```

The themes are the shared ones in [`../themes`](../themes). These files are not
in `mise.toml`'s `[dotfiles]`: `mise dot apply` on the Pi would link the Mac set.

## Setup

On the Pi, with these dotfiles checked out:

1. `pi/rpi/install.sh` links `mise-global/config.toml` to
   `~/.config/mise/config.toml`, `atuin/config.toml` to `~/.atuin/config.toml`,
   `starship.toml` to `~/.config/starship.toml` and pi's files into
   `~/.pi/agent`.
2. `sudo apt install bubblewrap jq` for fnox's sandbox and the scripts, then `mise install`:
   1Password CLI, fnox, neovim, pi, httpie (with uv), Claude Code, ast-grep,
   atuin, fd, fx, jaq, nushell, ripgrep and starship. No Node, no lockfile.
   Then `pi/rpi/install.sh` again: it needs atuin installed to write pi's
   atuin extension.
   - pi is the standalone `pi-linux-arm64` binary from GitHub releases (aqua
     backend, sha256 checked), so the Pi needs no Node; extensions such as
     `footer.ts` still load. Upgrade with `mise upgrade pi`, not `pi update`.
   - mise does not check the 1Password CLI's signature (`mise tool 1password`
     shows `Security: [none]`), so check it once:
     `curl -fsSL https://downloads.1password.com/linux/keys/1password.asc | gpg --import`,
     then `gpg --verify "$(dirname "$(mise which op)")/op.sig" "$(mise which op)"`
     must say `Good signature` from key `3FEF 9748 469A DBE1 5DA7 CA80 AC2D 6274 2012 EA22`
     ([Verify 1Password CLI](https://developer.1password.com/docs/cli/verify/)).
   - mise holds back releases younger than 24 hours, so `latest` can be a day behind.
3. `install.sh` also makes `~/.bashrc` source `pi/rpi/bashrc`, which activates
   mise, sets up atuin and the starship prompt (the Pure preset), defines
   `pi` as `launch`, and at each sign-in runs `launch --warm` in
   the background: [fnox's daemon](https://fnox.jdx.dev/guide/daemon) reads the
   keys from 1Password once and keeps them in memory for 12 hours
   (`max_cache_ttl`), so pi starts at once.
4. The keys, below. Then a new shell, and `pi/rpi/verify`.
5. Optional: `export PI_SKIP_VERSION_CHECK=1` in the shell rc, since mise updates pi.
6. The phone, below: `pi/rpi/phone-setup`, then `pi/rpi/verify` again.

## The keys: fnox's credential proxy

`pi` runs `launch`, which runs `fnox proxy run -- pi`
([credential proxy](https://fnox.jdx.dev/guide/proxy)), configured by
`fnox.toml`. pi and every command it runs get placeholders in
`ANTHROPIC_API_KEY`, `EXA_API_KEY` and `CONTEXT7_API_KEY`, plus `HTTPS_PROXY`
and a CA pointing at fnox. fnox puts each real key into one header, only on
requests to its host:

| Key | Host | Header |
|---|---|---|
| Anthropic | `api.anthropic.com` | `x-api-key` |
| Exa | `mcp.exa.ai` | `x-api-key` |
| Context7 | `mcp.context7.com` | `authorization` |

Two narrow extra rules let `verify` call the REST APIs: Exa `POST /contents`
on `api.exa.ai`, Context7 `GET /api/v2/libs/search` on `context7.com`.

Other hosts pass through untouched (`egress = "permissive"`). No process but
fnox holds a real key: not pi, not the agent's shell, not curl or an MCP server,
and nothing is written to disk. pi reads `ANTHROPIC_API_KEY` from its environment
([providers.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/providers.md)),
so `auth.json` must have no anthropic entry: `install.sh` removes the one
earlier versions wrote.

- `launch` reads the three keys through fnox before it starts the proxy,
  because a proxy that cannot read a key refuses to start, and names the one
  that fails.
- `launch` removes the service account token from pi's environment.
- `command pi` runs pi without the proxy, and so without keys.
  `FNOX_PROXY_LOG=info pi` shows the proxy's per-request lines, drawn over
  pi's screen. `launch --exec CMD` runs any command behind the same proxy,
  in the same sandbox.

Setting it up:

1. **Anthropic Console:** a workspace of its own for the Pi, with a monthly
   spend limit, and a key in it used nowhere else. Archiving the workspace
   kills the key
   ([Workspaces](https://platform.claude.com/docs/en/build-with-claude/workspaces)).
2. **1Password**, vault `Homelab`, field `password` in each item:
   `Anthropic API key`, `Exa API key`, `Context7 API key`. Other names:
   change `value` in `fnox.toml`. A service account with read access to that
   vault alone reads them
   ([Service accounts](https://developer.1password.com/docs/service-accounts/),
   [fnox: 1Password](https://fnox.jdx.dev/providers/1password)). The token
   reads everything in `Homelab`.
3. **The token on the Pi**, encrypted and bound to this host and user:

   ```sh
   mkdir -p ~/.config/pi-anthropic
   read -rs t && printf %s "$t" | systemd-creds encrypt --user --name=op-token - ~/.config/pi-anthropic/op-token.cred; unset t
   ```

   `launch` decrypts it and passes it to fnox alone, as
   `FNOX_OP_SERVICE_ACCOUNT_TOKEN`; it is never in pi's environment or in
   `fnox.toml`. fnox keys its cache on the token, so a new token starts empty.
   The Pi has no TPM, so this protects a copy of the file (a backup, `scp`),
   not a stolen SD card. Where `systemd-creds --user` is unavailable (systemd
   < 256), store the token in `~/.config/pi-anthropic/op-token`, mode 0400.
4. **Check:** `pi/rpi/verify` checks the signature, the service account's
   scope, the three items, then behind the proxy: placeholders and no token,
   `pi auth check`, the Anthropic API (`anthropic-auth-check`, `GET
   /v1/models/…`, no tokens spent), Context7's library search, Exa's
   `/contents` for example.com (about $0.001), `pi mcp list`, then codemode
   and atuin (daemon, threads, pi extension), bubblewrap and the sandbox
   (home read-only, token and `fnox.toml` hidden, no direct network).

## MCP and codemode

pi's built-in MCP client ([mcp.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/mcp.md))
reads `mcp.json`:

| Server | Transport | Tools called directly |
|---|---|---|
| Context7 | HTTP, `mcp.context7.com` | `resolve-library-id`, `query-docs` |
| Exa | HTTP, `mcp.exa.ai` | `web_search_exa`, `web_fetch_exa` |
| AWS Knowledge | HTTP, `knowledge-mcp.global.api.aws` | `aws___search_documentation`, `aws___read_documentation` |
| atuin | stdio, `atuin mcp` | none (codemode only) |

The headers carry `${CONTEXT7_API_KEY}` and `${EXA_API_KEY}`, which inside
`launch` are fnox's placeholders: pi's `fetch` goes through `HTTPS_PROXY`, and
fnox swaps in the real key. Stdio servers inherit pi's environment, so they
sit behind the same proxy.
AWS Knowledge needs no key: its requests pass through the proxy untouched
(`egress = "permissive"`), subject to AWS's rate limits
([AWS Knowledge MCP Server](https://awslabs.github.io/mcp/servers/aws-knowledge-mcp-server)).

`"defaultTools": ["+codemode"]` gives pi one tool that runs a script in a
QuickJS sandbox calling the other tools, for chained calls without each
result passing through the context. On a 2 GB Pi, `PI_CODEMODE_MAX_WORKERS=1`
caps it at one 256 MB VM.

## Atuin

`bashrc` starts atuin's daemon (outside the proxy) and runs `atuin init bash`.
`[threads]` in `atuin/config.toml` and `install.sh`'s
`atuin setup --agent-history --agents pi` add `~/.pi/agent/extensions/atuin.ts`,
which records pi's bash tool calls in atuin with author `pi`. Ctrl-T resumes
a past thread ([Atuin docs](https://docs.atuin.sh/)).

## The sandbox

pi has no permission system of its own: it runs every tool call with your
user's rights ([security.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/security.md)).
`sandbox = true` in `fnox.toml` runs pi, and everything it starts (bash, stdio
MCP servers), in fnox's OS sandbox, bubblewrap on Linux
([fnox: Sandbox](https://fnox.jdx.dev/guide/proxy#sandbox)):

| | Inside the sandbox |
|---|---|
| Writable | The git root pi started in, temporary files, `~/.pi/agent`, `~/.local/share/atuin`, `~/.cache` |
| Hidden | `fnox.toml`, the service account token, Collie's bridge registry and secrets, `~/.ssh`, `~/.config/op`, `~/.gnupg` and similar |
| Read-only | The rest of your home folder and the system; the repo's `.git/hooks` and `.git/config` |
| Network | The proxy only, even for clients that ignore `HTTPS_PROXY` |

- `launch` starts fnox in the git root (or the current directory outside a
  repository), because the sandbox makes fnox's working directory writable,
  and refuses `$HOME` or `/`. `pi --no-sandbox` runs one pi without it.
- `launch` and `fnox.toml` stay in the checkout, not in `~/.pi/agent`, which pi
  can write: nothing that runs outside the sandbox lives there. Started inside
  this checkout, pi could edit `launch`; run it in other projects.
- fnox's daemon keys its cache on the working directory, so the first pi in a
  repository reads 1Password (a few seconds); later ones start at once.
- Ctrl-C reaches fnox, which stops pi. Esc still interrupts a turn.
- `extensions/write-guard.ts` blocks pi's `write` and `edit` tools outside the
  git root and the temporary directory, so pi gets a clear reason instead of a
  failed write. It cannot judge bash commands; the sandbox can.
- No bubblewrap or user namespaces: fnox refuses to start pi, never running it
  unsandboxed. `sandbox_backend = "landlock"` (Linux 6.12+) needs neither.

Rotate a key in 1Password, then
`fnox -c ~/dotfiles/pi/rpi/fnox.toml daemon clear` (or `daemon stop`): the next pi
start reads the new one. Lost Pi: revoke the service account token and
archive the workspace.

## The phone: Collie and herdr

[Collie](https://github.com/AltanS/collie) is a PWA that mirrors terminal
sessions. Its bridge listens on `127.0.0.1:8787`; `collie start` publishes it
on the tailnet with `tailscale serve`, so the phone opens
`https://<pi>.<tailnet>.ts.net` over Tailscale, with a real certificate.
herdr runs the sessions; SSH from Termius or Ghostty attaches to the same ones
with `herdr`.

Once, in the [Tailscale admin console](https://login.tailscale.com/admin/dns):
MagicDNS and **Enable HTTPS** on. Then `pi/rpi/phone-setup`, which:

- sets `tailscale set --operator=$USER`, so Collie may run `tailscale serve`
  ([install.md](https://github.com/AltanS/collie/blob/main/docs/install.md#before-you-start));
- turns on linger, so user services run with nobody signed in;
- installs herdr if missing, links `herdr.toml`, and runs `herdr server` as
  `herdr.service`, so sessions exist before anyone attaches;
- installs Collie (`colliepwa.dev/install.sh`, arm64 binary), links
  `collie.toml` and `launchers.toml`, runs `COLLIE_MUX=herdr collie start`
  (the `collie.service` user unit plus `tailscale serve`) and writes Web Push
  keys. No `COLLIE_TRUSTED_USER`: `tailscale serve` sends no login for a
  tagged device, and the phone is `tag:developer-phone`, so Collie would
  refuse it. Pairing gates every route; the tailnet policy decides who
  reaches the Pi's port 443.

On the phone: Tailscale on, open the URL, run `collie pair` on the Pi, install
to the home screen. `verify` checks the units, linger, MagicDNS, the
certificate, the operator, `tailscale serve`, and fetches
`https://<pi>.<tailnet>.ts.net/api/health` (the one unpaired route) and `/` by
the MagicDNS name, the path the phone takes. It runs on the Pi, so it does not
prove a tailnet ACL lets the phone in.

**herdr, not herdr-core.** Collie's [herdr page](https://github.com/AltanS/collie/blob/main/docs/herdr.md#herdr-core-notes):

| | herdr (TUI server) | herdr-core (`hc`) |
|---|---|---|
| Spaces and tabs | From herdr | Need herdr-app (a desktop window) |
| Mirror | Colour | Plain text |
| pi's dialogs | Tappable | Escape only (by colour) |
| Two pi in one folder | Works | Needs Collie's pi extension |

What Collie does for pi, with no setup here:

| Feature | How |
|---|---|
| Chat and History | Reads `~/.pi/agent/sessions` by the pane's folder; no hook |
| Harness buttons | Model, Compact, Tree, Resume |
| Send keys | Enter steers a turn; Alt+Enter queues |
| + Launch | `launchers.toml`: types `pi` into a fresh shell, so launch applies |

Skipped for now:

- `pi-extension/collie-session-label.ts`: only for herdr-core.
- WalkyTalky (`collie skill install pi`) and Collie's MCP server: pi would
  call `collie` from inside fnox's sandbox, which blocks loopback HTTP;
  whether its local socket gets through is untested.
- A fresh pi pane shows an empty Chat until pi's first reply: pi writes its
  log then.
- From the New page, pick a project folder: `launch` refuses `~` as the
  sandbox root.


## Instructions, subagents and skills

- `AGENTS.md` is this machine's version of `agents/AGENTS.md`: the sandbox,
  the proxy, the tools here, CDK snapshots. Sections that hold everywhere
  (claims, attribution, commit messages, response style, Norwegian, comments)
  are copied word for word; recopy them when the shared file changes. pi also
  reads each repo's own `AGENTS.md` or `CLAUDE.md`
  ([configuration.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/configuration.md)).
- `extensions/README.md` lists pi's example extensions copied here. The
  `subagent` tool runs `agents/*.md` as separate pi processes, inside the
  same sandbox and proxy; `cdk-reviewer` gets read-only tools (MCP tools stay).
- Skills: `systematic-debugging`, `test-driven-development` and
  `request-review` from `claude/skills`, linked into `~/.pi/agent/skills`.
  pi does not read `~/.claude/skills`
  ([skills.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/skills.md)).
- Node 24 (mise) for CDK. `launch` moves npm's and CDK's caches under
  `~/.cache`, which the sandbox lets pi write; `~/.npm` and `~/.cdk` stay
  read-only.
