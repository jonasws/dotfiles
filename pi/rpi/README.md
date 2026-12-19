# pi on the Raspberry Pi

A minimal [pi](https://github.com/earendil-works/pi) setup for the headless Pi
that `user-data` provisions: Anthropic only, Catppuccin Mocha, a one-row footer.
No sandbox.

```
rpi/
├── settings.json          # Mocha, Claude Opus 5.5 only, quiet startup (copied, not linked)
├── extensions/footer.ts   # dir, branch | model · thinking · context % · cost
├── anthropic-key          # prints the key: 1Password service account → op read
├── anthropic-auth-check   # asks the Anthropic API (curl) whether the key works
├── bashrc                 # sourced by ~/.bashrc: mise, and the key fetched at sign-in
├── install.sh             # links all of the above into ~/.pi/agent
└── verify                 # checks the key chain end to end
```

The themes are the shared ones in [`../themes`](../themes). These files are not
in `mise.toml`'s `[dotfiles]`: `mise dot apply` on the Pi would link the Mac set.

## Setup

On the Pi, with these dotfiles checked out:

1. `pi/rpi/install.sh` links `mise-global/config.toml` to
   `~/.config/mise/config.toml` and pi's files into `~/.pi/agent`.
2. `mise install`: 1Password CLI, neovim, pi, httpie (with uv), Claude Code,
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
   mise and, at each sign-in, fetches the key in the background into a RAM
   cache (`$XDG_RUNTIME_DIR/pi-anthropic/key`, removed at logout and reboot,
   kept 12 hours). pi waits only 10 seconds for the helper, and a fresh fetch
   through 1Password can take longer on the Pi; from the cache it is instant.
   `anthropic-key --forget` drops the cache.
4. The key, below.
5. Optional: `export PI_SKIP_VERSION_CHECK=1` in the shell rc, since mise updates pi.

## The Anthropic key

pi reads it through `auth.json`'s `"key": "!~/.pi/agent/anthropic-key"`: it
runs the script when the key is first needed and holds the output in memory
for that process
([providers.md](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/providers.md#load-an-api-key-from-a-command)).
The key is never written to the Pi's disk.

1. **Anthropic Console:** a workspace of its own for the Pi, with a monthly
   spend limit, and a key in it used nowhere else. Archiving the workspace
   kills the key
   ([Workspaces](https://platform.claude.com/docs/en/build-with-claude/workspaces)).
2. **1Password:** the key is the item `Anthropic API key` in the vault
   `Homelab`, field `password` (`op://Homelab/Anthropic API key/password`).
   A service account with read access to that vault
   alone fetches it ([Service accounts](https://developer.1password.com/docs/service-accounts/)).
   The token reads everything in `Homelab`, and the Pi's user (pi included)
   can decrypt the token. Another reference: set `PI_ANTHROPIC_KEY_REF`.
3. **The token on the Pi**, encrypted and bound to this host and user:

   ```sh
   mkdir -p ~/.config/pi-anthropic
   read -rs t && printf %s "$t" | systemd-creds encrypt --user --name=op-token - ~/.config/pi-anthropic/op-token.cred; unset t
   ```

   The Pi has no TPM, so this protects a copy of the file (a backup, `scp`),
   not a stolen SD card. Where `systemd-creds --user` is unavailable (systemd
   < 256), store the token in `~/.config/pi-anthropic/op-token`, mode 0400.

4. Check: `pi/rpi/anthropic-auth-check` asks the API itself (`GET /v1/models/…`,
   no tokens spent) and prints the status and the API's error. `pi/rpi/verify`
   runs every check (signature, scope, key, pi, API). pi discards the helper's
   errors; the last one is in `~/.cache/pi-anthropic/last-error`. By hand:
   `~/.pi/agent/anthropic-key | wc -c` prints the key's length, and
   `/login` in pi lists Anthropic as configured.

Rotate the Anthropic key in 1Password: pi picks up the new one at its next
start. Lost Pi: revoke the service account token and archive the workspace.
