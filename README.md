# dotfiles

Config for a macOS (Apple silicon) work machine. The daily stack is
**Ghostty → tuios → fish → Neovim (LazyVim)**, with Claude Code agents running
in tuios panes. mise installs the tools and links this repo into `$HOME`, and
fnox keeps credentials out of the shell.

- [Daily stack](#daily-stack)
- [mise: tools, links and updates](#mise-tools-links-and-updates)
- [Credentials: fnox, 1Password and aws-vault](#credentials-fnox-1password-and-aws-vault)
- [Agent permission hooks](#agent-permission-hooks)
- [Kept, but not in daily use](#kept-but-not-in-daily-use)

## Daily stack

| | Config | Read more |
| - | ------ | --------- |
| Terminal | [`ghostty/`](ghostty/) | [ghostty/README.md](ghostty/README.md) |
| Multiplexer | [`tuios/`](tuios/) | [tuios/README.md](tuios/README.md) |
| Editor | [`lazyvim/`](lazyvim/) → `~/.config/nvim` | [lazyvim/README.md](lazyvim/README.md) |
| Shell | [`fish/`](fish/) | [fish/README.md](fish/README.md), plus the to-do list [fish-improvements.md](fish-improvements.md) |
| Agents | [`agents/`](agents/), [`claude/`](claude/) | [`AGENTS.md`](agents/AGENTS.md), the instructions every harness shares; Claude Code settings, hooks, status line and the [`CLAUDE.md`](claude/CLAUDE.md) that imports it |
| Git | [`git/`](git/) | [git/README.md](git/README.md): config, hooks and template |
| Pickers | [`television/`](television/) | tv channels behind most tuios popups; the agent session picker is described in [television/scripts/agent-sessions/README.md](television/scripts/agent-sessions/README.md) |

Smaller configs that get used: `atuin`, `bat`, `lazygit`, `yazi`, `starship`,
`nushell`, `tuicr`, `hunk`, `presenterm`, `aerospace`, `karabiner-ts`,
`keychron`, `zed`, `intellij` (`.ideavimrc`).

## mise: tools, links and updates

mise does three jobs here, configured in two files:

| File | Linked to | Holds |
| ---- | --------- | ----- |
| [`mise-global/config.toml`](mise-global/config.toml) | `~/.config/mise/config.toml` | Every CLI tool (around 100, mostly `latest`), the `herdrn` alias, global env, and the `sync-secrets` task. Locked in [`mise-global/mise.lock`](mise-global/mise.lock). |
| [`mise.toml`](mise.toml) | not linked | This repo's dotfile groups and maintenance tasks. They resolve only from here: `mise run …` inside the repo, or `mise -C ~/dotfiles run …` from anywhere. |

Homebrew ([`homebrew/Brewfile`](homebrew/Brewfile)) installs the GUI apps
(Ghostty, WezTerm and others) and the few formulae mise doesn't cover.

**Linking.** Each app has a `[dotfile_groups.<app>]` entry in `mise.toml` that
says where its folder goes:

```sh
mise -C ~/dotfiles dot apply
```

Groups link file by file by default. A group with `mode = "symlink"` links the
whole directory instead (ghostty, lazyvim, tuios, yazi and others), because the
app writes back into it: `lazy-lock.json`, tuios's keybind edits. Files that
belong directly in `$HOME` are named `dot-<name>` in the repo.

**Updates.**

| Task | Does |
| ---- | ---- |
| `mise run update` | Daily: brew, mise tools (with `mise lock --global`), agent skills, nvim plugins, yazi, herdr plugins, then `git status` so changed lockfiles show. |
| `mise run update:weekly` | Adds cask upgrades with `--greedy`, `brew cleanup` and `mise prune`. |
| `mise run update:tuios-nightly` | Builds tuios from main ([tuios/README.md](tuios/README.md#installing)). |
| `mise run update:tv-nightly` | Reinstalls television (a mise tool on `branch:main`) when main has moved. |
| `mise run update:herdr-nightly` | Installs the newest herdr preview build for `herdrn`. |

New releases wait 24 hours before mise installs them (mise's
`minimum_release_age`). That delay is the guard against a yanked or broken
`latest`. `minimum_release_age_excludes` lists the tools exempted from it:
agent tooling and small CLIs, where a same-day fix is the reason to upgrade.

**In the shell.** fish activates mise itself in `fish/conf.d/30-interactive.fish`
(`MISE_FISH_AUTO_ACTIVATE=0` keeps Homebrew's snippet from doing it late).
Non-interactive shells use the shims.

## Credentials: fnox, 1Password and aws-vault

No secret value lives in this repo or in the shell's environment. The full
account is in [fnox/README.md](fnox/README.md); in short:

- **1Password is the source.** [`fnox/secrets.toml`](fnox/secrets.toml) holds
  only `op://` references. `mise run sync-secrets` caches them, encrypted, in
  the untracked `~/.config/fnox/config.toml`, so reads don't go to 1Password
  each time. A rotated value stays stale until the task runs again.
- **Secrets reach one process at a time.** In your own shells, the mise shell
  aliases `mvn` and `lazyjira` run under `fnox exec`, which injects only the
  `env = "exec"` secrets (or a profile's); mise's `credential_command` calls
  `fnox get MISE_GITHUB_TOKEN`. `gh` holds your PAT itself: run
  `gh auth login --with-token` once with `GITHUB_PERSONAL_ACCESS_TOKEN`, and
  gh, its git credential helper and hunk use it from the keychain.
- **One Touch ID per cold start.** The fnox daemon caches resolved secrets in
  memory for 8 idle hours.
- **Agents never see these.** Agents run in nono (below), which keeps its own
  copies in the `host-secrets` keychain (below) and adds them to requests on
  the host.

**AWS** profiles, the agents' scope-down policy and the fnox AWS leases per
work tree live in `~/work-config`, a local repository that is not published
(see its README). What stays here is the machinery they call:

- `~/.aws/config`: the `capra-auth` profile keeps
  the IAM user keys in 1Password through **aws-vault**'s `op-desktop` backend
  (1Password's SDK integration; nono denies agents its Mach port). The sessions
  built on it are cached in the dedicated `host-secrets` keychain:
  [`bin/host-secrets-keychain`](bin/host-secrets-keychain) creates it
  (`~/Library/Keychains/host-secrets.keychain-db`). Its password is a random
  string in fnox, encrypted to the Secure Enclave, so the first use after the
  keychain locks (on sleep and after 8 hours) takes a Touch ID; callers that find
  it locked share one prompt (`host-secrets-keychain exec -- CMD` unlocks before
  running CMD). The same keychain holds nono's brokered tokens. nono denies the
  agent sandbox that file, which it cannot do for the login keychain Claude Code
  needs. The
  profile's `credential_process` hands out an MFA'd session for 24 hours, and the MFA
  code comes from 1Password (`mfa_process = op item get … --otp`).
  [`bin/aws-cached-credentials`](bin/aws-cached-credentials) caches that session
  in the keychain, so aws-vault, and with it a 1Password approval, runs only when
  it is about to expire. Every other
  profile assumes a role on top of it through
  [`bin/aws-role-credentials`](bin/aws-role-credentials), a
  `credential_process` that caches the role session in the same keychain
  instead of the CLI's plaintext `~/.aws/cli/cache`, so
  `AWS_PROFILE=<profile> aws …` works with no `aws-vault exec`. fish and nushell
  export `AWS_VAULT_BACKEND=op-desktop`, the `AWS_VAULT_OP_*` IDs and
  `AWS_VAULT_PARALLEL_SAFE=true`. Role
  profiles omit `mfa_serial` on purpose, and aws-vault doesn't inherit it from
  `source_profile`, so for a profile with a `role_arn` the fish `aws-vault` function
  ([`fish/functions/aws-vault.fish`](fish/functions/aws-vault.fish)) defaults
  `AWS_MFA_SERIAL` for direct `aws-vault exec|login` calls. `credential_process`
  and the AWS CLI don't go through it and don't need it.
- [`utils/aws-console`](utils/aws-console) (fish: `console <profile>`) opens the
  web console for a profile in a Firefox container. The `aws` CLI resolves the
  profile through `capra-auth`'s session, [Granted](https://docs.commonfate.io/granted/usage/console)
  (`granted console`) builds the sign-in URL, and its Firefox add-on opens the
  container. aws-vault is no longer involved, so there is no extra MFA prompt.
  The `color` key in `~/.aws/config` sets the container colour.
- The `-readonly` profiles narrow the matching `-developer` session with STS
  GetScopedCredentials, through
  [`bin/aws-scoped-credentials`](bin/aws-scoped-credentials) and the policies
  in `~/.aws/policies/`. The identity stays the developer
  session; CloudTrail logs the profile's purpose on the GetScopedCredentials
  call. They allow control-plane reads only, plus log events of the stacks
  and log groups `~/work-config/aws/agent-logs.toml` lists per profile, through
  a second layer per profile that [`nono/tools/gen-aws.py`](nono/tools/gen-aws.py)
  generates. The script caches the credentials
  in the host-secrets keychain and reuses them until 5 minutes before they expire with
  the developer session. nono runs the `credential_process` on every signed
  request, so that cache is what keeps the STS calls down. Agents reach AWS only through the CLI and boto3 with these
  profiles, so nono checks and audits every operation.
- **Agents in nono.** Plain `claude` and `pi` start inside nono: the
  stand-ins in [`tuios/shims/`](tuios/shims), first on `PATH`, run
  [`nono/launch-agent`](nono/launch-agent), which picks the `liflig-claude`
  or `liflig-pi` profile ([`nono/profiles/`](nono/profiles), both on
  `liflig-base`), drops the tuios pane to `read,write,mail,task` and sets
  `TUIOS_AGENT` and `HERDR_AGENT`, so tuios and herdr still recognise the
  harness behind nono. A shell,
  `tuios start-agent`, presets and `fan` all reach it by name; outside nono
  only on purpose, with `command (mise which claude)`. No credential of yours enters the sandbox:
  each tool finds its usual variable (`GH_TOKEN`, `LIFLIG_GITHUB_PAT`,
  `NEXUS_PASSWORD`, `CONTEXT7_API_KEY`, ...) set to a
  placeholder, and nono's proxy, on the host, swaps in the real value. git
  fetch (no push), Maven against
  GitHub Packages and Nexus (reads only), Context7, Exa and read-only AWS
  (several profiles; generated by `mise run nono:gen-aws`) work with no
  wrapper. Maven gets nono's proxy from
  [`nono/maven/proxy-settings.xml`](nono/maven/proxy-settings.xml) and trusts
  its CA through a truststore built once. Hosts not on the profile's list are
  asked in tuios: [`nono/approvals/bridge.py`](nono/approvals/bridge.py), a
  LaunchAgent, turns nono's approval request into `tuios ask-human` on the
  agent's own pane (allow once, allow for the session, deny). Agents in
  other repos' sessions are reached by mail, which tuios itself allows from a
  sandboxed pane. Exa goes through
  [`nono/exa-gate/gate.py`](nono/exa-gate/gate.py), a LaunchAgent that holds
  the key: search as asked, page contents from Exa's cache only, and a live
  fetch of an uncached URL only after a yes in the agent's pane, which shows
  the URL (`mise run sync:nono-exa-gate`). Agents never reach api.exa.ai
  themselves, and sessions outside nono use the same gate through find-docs'
  `exa.sh`. Files that run outside the sandbox without asking you first
  (`.git/config`, `.git/hooks`, project `.claude` settings, `.mcp.json`,
  `mise.local.toml`, `~/.claude/settings*.json`) are read-only to agents, and
  so are the instructions every later session loads (`~/.claude` `CLAUDE.md`,
  skills, agents, commands, output styles; pi's extensions, skills, prompts
  and `AGENTS.md`). Repository `.env` files are unreadable, apart from
  `.env.example` and its kin. Docker is a Lima
  VM of the agents' own ([`lima/agents.yaml`](lima/agents.yaml): rootless,
  read-only repo mounts, no route to the Mac). Agents get their own mise,
  Maven, npm, uv, Go and cargo caches, and read yours, so nothing they
  download runs in your shell later. `~/dotfiles` is read-only to them.
  `mise -C ~/dotfiles run forge:maven` in a repo prefetches its dependencies,
  plugins and dependency sources into `~/.m2/repository`
  ([`forge/maven-sources.sh`](forge/maven-sources.sh)), so find-docs reads a
  library's source at the version the build uses before going online.
  `mise -C ~/dotfiles run forge:docs-index` indexes the Context7 answers
  agents already fetched with qmd ([`forge/docs-index.sh`](forge/docs-index.sh)).
  Agents search that index through a daemon outside the sandbox
  (`mise -C ~/dotfiles run sync:nono-qmd-docs`, then `docs-search.sh` from
  find-docs), since the index itself is denied to them.
  `mise -C ~/dotfiles run forge:funes-index`, on trial, exports atuin's agent
  threads, already redacted by atuin, and indexes them with
  [funes](https://github.com/huggingface/funes) for `funes recall "<question>"`
  ([`forge/atuin-funes.py`](forge/atuin-funes.py)). funes is installed by hand,
  without `funes add` (it indexes the raw transcripts) or `funes bind` (it
  publishes). Sandboxed agents cannot read the index. funes only appends, so
  after deleting threads in atuin, rebuild: `rip ~/.funes/memory
  ~/.funes/state.json`, then run the task again.
  `mise -C ~/dotfiles run nono:probe` runs the sandbox checks that need no
  human; the manual ones are in an untracked `docs/unverified-probes.md`.
  nono reads the brokered tokens (service `nono`) from the `host-secrets`
  keychain with `credential_capture` commands in `liflig-base`, so the sandbox's
  login-keychain access reaches none of them. One-time setup: `mise run nono:keychain` (with `NONO_GITHUB_PACKAGES` set to
  a `read:packages` PAT), `mise run nono:java-truststore`,
  `mise run sync:nono-approvals` and `mise run lima:agents`. The design, with
  diagrams: [`docs/agent-fleet-sandbox.tml`](docs/agent-fleet-sandbox.tml)
  (`mise run claude:explain-sandbox`).
- Claude Code asks before every `aws` and `fnox exec` call
  (`claude/settings.json`), and tuios marks the destructive ones
  ([tuios/README.md](tuios/README.md#agents)).

## Agent permission hooks

[`claude/settings.json`](claude/settings.json) registers PreToolUse hooks from
[`claude/hooks/`](claude/hooks/), which `mise dot apply` links into
`~/.claude/hooks` one file at a time. Link a new hook before registering it: a
missing script blocks every Bash call. `mise run claude:explain-hooks` opens
[`overview.tml`](claude/hooks/overview.tml), a table of what each hook and rule
allows, asks about or denies. Its counts are kept by hand.

| Hook | Decides | What |
| ---- | ------- | ---- |
| `pane-control-guard.py` | ask | Pane control through tuios or herdr: reading, typing, launching, closing. It is the only gate for these: settings has no tuios or herdr ask rules. A `tuios split-window` or `new-window` that only opens a viewer after `--` passes. The viewers are pagers (`leaf`, `less`, `bat`, `cat`), log viewers (`lnav`, `gonzo`, `tspin`, `hl`), JSON viewers (`fx` with one file, `otree`) and `nvim -R`. Each passes only with its own allow-listed flags, so flags that run commands, send data out or write files still ask. |
| `help-allow.py` | allow, ask | Allows commands that are only `--help`, `-h`, `--version` or `help` (rules in `help_only.py`). It asks for every other `twg` command, in place of a `Bash(twg:*)` rule that would also catch `twg … --help`. It allows read-only `atuin` calls (`search`, `threads list`, `history list`, ...) and asks for any other, such as `atuin search --delete`, which a `Bash(atuin search *)` rule could not tell apart. |
| `inline-script-guard.py` | deny | No `python3 -c`, `node -e` or heredoc programs. |
| `repl-lint.sh` | deny, ask | Lints REPL scripts with ast-grep: an `error` rule denies, a `warning` rule asks. |
| `researcher-bash-guard.py` | deny | The `researcher` agent runs only find-docs commands. |

An ask from a settings rule outranks a hook's allow, so an ask rule cannot
exempt `--help`. That is why the twg, atuin and pane-control checks live in hooks.
Each guard has a self-test: `python3 -I claude/hooks/<hook>.py --self-test`.

## Kept, but not in daily use

- **WezTerm** (`wezterm/`): still installed. It was the tuios host until
  Ghostty took over on 2026-11-02.
- **herdr** (`herdr/`): installed by mise. tuios runs herdr's plugins and
  answers its socket API, so `herdr/` still supplies plugin config and scripts.
- **Rex** (`rex/`, [rex/README.md](rex/README.md)): the app is no longer
  installed. Its config and herdr bridge are still deployed.
- **tmux, zellij**: configs kept, not in use.
- **Old editors**: `nvim-kickstart`, `vim`, `doom`, `spacemacs`, `atom`, `vscode`.
- **Other machines and shells**: `i3`, `xbindkeys`,
  `remap_escape_and_prtscr.sh` and `kb-layouts` are from Linux; `hyper` and
  `iterm2` are older macOS terminals; `zsh` and `bash` are the non-fish shells.
