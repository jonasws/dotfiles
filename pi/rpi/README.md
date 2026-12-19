# pi on the Raspberry Pi

A minimal [pi](https://github.com/earendil-works/pi) setup for the headless Pi
that `user-data` provisions: Anthropic only, Catppuccin Mocha, a one-row footer.
No sandbox.

```
rpi/
├── settings.json          # Mocha, Claude Opus 5.5 only, quiet startup (copied, not linked)
├── extensions/footer.ts   # dir, branch | model · thinking · context % · cost
├── anthropic-key          # prints the key: fnox → 1Password service account, daemon-cached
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
   mise and, at each sign-in, runs the helper in the background to warm
   [fnox's daemon](https://fnox.jdx.dev/guide/daemon): it reads the key from
   1Password once and keeps it in memory for 12 hours (`max_cache_ttl`), or
   until 12 idle hours pass, so pi gets it in milliseconds. pi waits only
   10 seconds for the helper, and a first read through 1Password can take
   longer on the Pi. A read that pi cuts off still finishes in the daemon, so
   the next pi start finds the key. After rotating the key in 1Password:
   `~/.pi/agent/anthropic-key --refresh >/dev/null`, or
   `fnox -c ~/.pi/agent/fnox.toml daemon stop`.
4. The key, below.
5. Optional: `export PI_SKIP_VERSION_CHECK=1` in the shell rc, since mise updates pi.

## The Anthropic key

pi reads it through `auth.json`'s `"key": "!~/.pi/agent/anthropic-key"`: it
runs the script when the key is first needed and holds the output in memory
for that process
([providers.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/providers.md#load-an-api-key-from-a-command)).
`install.sh` sets that entry on every run, keeping other providers' entries
(a replaced file is saved as `auth.json.bak`, which may hold an old key:
delete it). auth.json can't call fnox directly: pi runs the command with
`sh -c`, without mise on PATH or the service account token, which the script
supplies. The script calls `fnox -c ~/.pi/agent/fnox.toml get ANTHROPIC_API_KEY`, and
fnox runs `op read` with the service account
([fnox: 1Password](https://fnox.jdx.dev/providers/1password)). The key is
never written to the Pi's disk.

1. **Anthropic Console:** a workspace of its own for the Pi, with a monthly
   spend limit, and a key in it used nowhere else. Archiving the workspace
   kills the key
   ([Workspaces](https://platform.claude.com/docs/en/build-with-claude/workspaces)).
2. **1Password:** the key is the item `Anthropic API key` in the vault
   `Homelab`, field `password` (`op://Homelab/Anthropic API key/password`).
   A service account with read access to that vault
   alone fetches it ([Service accounts](https://developer.1password.com/docs/service-accounts/)).
   The token reads everything in `Homelab`, and the Pi's user (pi included)
   can decrypt the token. Another item: change `value` in `fnox.toml`.
3. **The token on the Pi**, encrypted and bound to this host and user:

   ```sh
   mkdir -p ~/.config/pi-anthropic
   read -rs t && printf %s "$t" | systemd-creds encrypt --user --name=op-token - ~/.config/pi-anthropic/op-token.cred; unset t
   ```

   The helper decrypts it for each call and passes it to fnox alone, as
   `FNOX_OP_SERVICE_ACCOUNT_TOKEN`; it is never in a shell's environment or in
   `fnox.toml`. fnox keys its cache on the token, so a new token starts empty.
   The Pi has no TPM, so this protects a copy of the file (a backup, `scp`),
   not a stolen SD card. Where `systemd-creds --user` is unavailable (systemd
   < 256), store the token in `~/.config/pi-anthropic/op-token`, mode 0400.

4. Check: `pi/rpi/anthropic-auth-check` asks the API itself (`GET /v1/models/…`,
   no tokens spent) and prints the status and the API's error. `pi/rpi/verify`
   runs every check (signature, scope, key, fnox, pi, API). pi discards the helper's
   errors; the last one is in `~/.cache/pi-anthropic/last-error`, and
   `~/.cache/pi-anthropic/last-run` shows whether pi ran the script at all. By hand:
   `~/.pi/agent/anthropic-key | wc -c` prints the key's length, and
   `/login` in pi lists Anthropic as configured.

## Context7 and Exa

`pi` in your shell is a function (`bashrc`) that runs `launch`:
`fnox proxy run -- pi`, configured by `fnox.toml`'s `[proxy]`
([credential proxy](https://fnox.jdx.dev/guide/proxy)). pi and every command
it runs get placeholders in `CONTEXT7_API_KEY` and `EXA_API_KEY`, plus
`HTTPS_PROXY` and a CA pointing at fnox. fnox puts the real key into the
request header only for `context7.com` and `api.exa.ai`, and lets other hosts
through untouched (`egress = "permissive"`). The keys come through the fnox
daemon (1Password once, then memory) and are never in pi's environment, the
agent's shell or a tool's process.

- `ctx7` is Context7's CLI (`npm:ctx7` in mise). Exa publishes no CLI, so the
  skill has pi call Exa's API with curl.
- Before starting the proxy, `launch` checks that both keys can be read: a
  proxy that cannot read a key refuses to start. If one is missing, pi starts
  without the proxy and says why.
- `launch` removes the service account token from pi's environment.
  `anthropic-key` decrypts its own copy.

1. In 1Password, vault `Homelab`: items `Context7 API key` and `Exa API key`,
   field `password`. The service account already reads that vault. Other
   names: change `value` in `fnox.toml`.
2. `install.sh` links `launch` and the skill into `~/.pi/agent`.
3. `verify` runs a command behind the same proxy. It checks that the command
   sees a placeholder and no token, then runs `ctx7 library react` and Exa's
   `/contents` for example.com (about $0.001).

Limits: without a sandbox, the agent runs as your user and could decrypt the
service account token and run `fnox get` itself, as for the Anthropic key. The
proxy keeps keys out of environments, transcripts and logs, and confines each
key to its host; it is not a wall. `fnox proxy run --sandbox` would make it
one. `command pi` runs pi without the proxy. `FNOX_PROXY_LOG=info pi` shows
the proxy's per-request lines, drawn over pi's screen.

Rotate the Anthropic key in 1Password, then `anthropic-key --refresh`: pi
picks up the new one at its next start. Lost Pi: revoke the service account token and archive the workspace.
