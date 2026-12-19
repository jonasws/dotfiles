# pi on the Raspberry Pi

A minimal [pi](https://github.com/earendil-works/pi) setup for the headless Pi
that `user-data` provisions: Anthropic only, Catppuccin Mocha, a one-row footer.
No sandbox.

```
rpi/
├── settings.json          # Mocha, Claude Opus 5.5 only, quiet startup (copied, not linked)
├── extensions/footer.ts   # dir, branch | model · thinking · context % · cost
├── fnox.toml              # fnox: Homelab vault, the three keys, daemon, proxy rules
├── launch                 # `pi` (bashrc): pi behind fnox's credential proxy
├── lib/op-token.sh        # mise on PATH, service account token for fnox alone
├── skills/web-research/   # tells pi how to use ctx7 and Exa (curl)
├── anthropic-auth-check   # asks the Anthropic API (curl) whether the key works
├── bashrc                 # sourced by ~/.bashrc: mise, fnox warmed at sign-in, pi()
├── install.sh             # links all of the above into ~/.pi/agent
└── verify                 # checks the key chain end to end
```

The themes are the shared ones in [`../themes`](../themes). These files are not
in `mise.toml`'s `[dotfiles]`: `mise dot apply` on the Pi would link the Mac set.

## Setup

On the Pi, with these dotfiles checked out:

1. `pi/rpi/install.sh` links `mise-global/config.toml` to
   `~/.config/mise/config.toml` and pi's files into `~/.pi/agent`.
2. `mise install`: 1Password CLI, fnox, Node and ctx7, neovim, pi, httpie (with uv), Claude Code,
   ast-grep, atuin, fx, jaq, nushell and ripgrep. No lockfile.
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
   mise, defines `pi` as `launch`, and at each sign-in runs `launch --warm` in
   the background: [fnox's daemon](https://fnox.jdx.dev/guide/daemon) reads the
   keys from 1Password once and keeps them in memory for 12 hours
   (`max_cache_ttl`), so pi starts at once.
4. The keys, below. Then a new shell, and `pi/rpi/verify`.
5. Optional: `export PI_SKIP_VERSION_CHECK=1` in the shell rc, since mise updates pi.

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
| Exa | `api.exa.ai` | `x-api-key` |
| Context7 | `context7.com` | `authorization` |

Other hosts pass through untouched (`egress = "permissive"`). No process but
fnox holds a real key: not pi, not the agent's shell, not ctx7 or curl, and
nothing is written to disk. pi reads `ANTHROPIC_API_KEY` from its environment
([providers.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/providers.md)),
so `auth.json` must have no anthropic entry: `install.sh` removes the one
earlier versions wrote.

- `launch` reads the three keys through fnox before it starts the proxy,
  because a proxy that cannot read a key refuses to start, and names the one
  that fails.
- `launch` removes the service account token from pi's environment.
- `ctx7` is Context7's CLI (`npm:ctx7` in mise). Exa publishes no CLI, so the
  skill has pi call Exa's API with curl.
- `command pi` runs pi without the proxy, and so without keys.
  `FNOX_PROXY_LOG=info pi` shows the proxy's per-request lines, drawn over
  pi's screen. `launch --exec CMD` runs any command behind the same proxy.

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
   /v1/models/…`, no tokens spent), `ctx7 library react` and Exa's
   `/contents` for example.com (about $0.001).

Limits: without a sandbox, the agent runs as your user and could decrypt the
service account token and run `fnox get` itself. The proxy keeps keys out of
environments, transcripts and logs, and confines each key to its host; it is
not a wall. `fnox proxy run --sandbox` would make it one.

Rotate a key in 1Password, then
`fnox -c ~/.pi/agent/fnox.toml daemon clear` (or `daemon stop`): the next pi
start reads the new one. Lost Pi: revoke the service account token and
archive the workspace.
