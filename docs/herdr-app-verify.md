# Herdr app: checks to run once herdr-core is installed

Everything under `herdr-app/` passes `herdr-app check`, which loads a mod once
and renders its first state. It does not lay out, press keys, open popups or
start terminals. Nothing below has run in a live window. Run
`herdr-app status` after each step: it lists file and mod errors.

## Install and files

- [ ] Herdr asks for herdr-core and installs it; `hc --version` works in a shell.
- [ ] Switch to the **Rail** layout (Settings → Look, or `herdr-app do layout.switch --name Rail`).
  `herdr-app status` shows no `layout` error.
- [ ] Rail: the macOS window buttons don't cover the first tab, now that the
  sidebar is on the right (`herdr-app shot`). If they do, move the tabs block's
  left padding or `traffic_lights`.
- [ ] Mocha in dark mode and Latte in light mode; selection is rosewater.
- [ ] The terminal font is JetBrainsMono Nerd Font Mono 16 (`settings.json`).
- [ ] Symlinked `keys.json`, `settings.json`, `layouts/Rail.json` and `themes/*.json`
  load. Then change the theme from the theme menu and check that
  `ls -la ~/.config/herdr-app/layouts/Rail.json` is still a link (the app writes
  the theme into the layout). Do the same for `settings.json` after a change in
  Settings. If either became a plain file, copy its change back to dotfiles and
  give it `mode = "copy"` like the mods.

## Keys

- [ ] Cmd+R / Cmd+D split right / down, Cmd+W closes the pane, Cmd+Shift+W the tab.
- [ ] Cmd+P opens the palette; Cmd+K and Cmd+, open the picker; Cmd+Shift+, settings.
- [ ] macOS menus show these keys.

## Leader (Ctrl+B)

- [ ] Ctrl+B opens the key list at the top, and it has the keyboard at once.
- [ ] Shifted keys arrive as `T`, `L`, `Y`, `U`… and `ctrl-n` / `ctrl-p` as chords
  (`keyName` in `mods/leader/bindings.js` reads `key_char` and `keystroke`).
- [ ] Esc closes it. A click on a row runs it.
- [ ] `T`, `W`, `ctrl-r` (rename) ask for the name when run without one.
- [ ] The floating host copy (`leader-host` in Rail) draws nothing visible:
  no empty framed blob in the bottom right. If it shows, move it to a 0 px block.
- [ ] Cmd+O reaches the host copy (`leader.sessions`) and opens tv agent-sessions.

## Popups

- [ ] `hc run --bg --json` prints `address` (`mods/leader/popup.js` reads it), and
  a popup opens as a dialog around the terminal.
- [ ] The programs find their tools: the popup puts mise shims, `~/.local/bin` and
  Homebrew ahead of the core's PATH.
- [ ] Each one starts in the folder of the pane the key was pressed in:
  `l`, `L` lazygit, `y` yazi, `O` AWS profiles, `t` tsk, `e` scrollback.
- [ ] Quitting the program closes the dialog (`--rm` plus the layout's own close).
- [ ] `r` repos and `R` worktrees: Enter closes the popup, then selects that repo's
  space, or makes one (`HERDR_APP_PICK` branches in `television/scripts/open-repo.sh`
  and `git-worktrees.sh`).
- [ ] `Y` yazi pick: the chosen files land in the pane, as `@path` for an agent.
  It goes through the clipboard and `terminal.paste`, so it replaces the clipboard.
- [ ] `e` scrollback: `hc read` is on PATH inside the popup.
- [ ] Agent sessions (Cmd+O): what Enter does in the Herdr app. Its resume action
  knows tuios, Rex and herdr, not the app.

## Ctrl+hjkl

- [ ] Herdr-core terminals set `HC_TERMINAL_ID`, and the app does not set
  `HERDR_ENV=1` (`fish/conf.d/46-herdr-app-nav.fish` and the lazyvim keymaps
  pick the backend from these).
- [ ] In fish, Ctrl+hjkl moves between panes (`herdr-app do pane.go:<dir>` from
  inside a terminal).
- [ ] In Neovim, Ctrl+hjkl moves between windows, then to the pane beside it at an
  edge; Ctrl+Shift+hjkl resizes the window, and the pane at an edge
  (`lazyvim/lua/util/herdr-app-splits.lua`).
- [ ] Inside tuios and Rex, Neovim still uses herdr-splits and smart-splits.

## Worktrees

- [ ] Ctrl+B `U` opens the copy of the worktree dialog (`mods/worktree-beside`); a
  new branch lands in `<repo parent>/.worktrees/<repo>/<branch>`, and its space
  nests under the repo in the sidebar.
- [ ] `tuios/scripts/new-worktree.sh` ran: `.mise.local.toml` linked, mise trusted
  when the main checkout is, tools installed.
- [ ] `~/CX/CLAUDE.md` is loaded by an agent started in that worktree.
- [ ] The shipped + menu's New worktree still uses `~/.herdr/worktrees`. Decide
  whether to set `worktrees.directory` for it.

## Agents

- [ ] Claude Code started from the + menu runs through the nono shim
  (`tuios/shims/claude`, first on PATH via mise `_.path`).
- [ ] The agents sidebar shows Claude Code as working / blocked / done.
- [ ] Tabs follow their agent's title, so `claude/hooks/tuios-workspace-topic.py`
  can stay tuios-only.

## Waiting on a live window

- Argus: `install.sh` builds its layout from `~/.config/herdr-app/layouts/main.json`,
  which the app writes on its first real start. Install it then, and rebuild Rail on
  top of the Argus layout (sidebar on the right, the leader host copy).
- Space groups by folder (CX, CNOPS, CN-TERMINAL, LIFLIG, personal): through Argus
  `argus-space-groups`, filled by hand first.

## Sandboxed agents

- [ ] `claude` typed in a pane runs under nono: `pgrep -fl 'nono run'` shows it,
  and the status line has the sandbox emoji.
- [ ] The + menu's Claude Code does the same (it should run through the fish login shell).
- [ ] Cmd+O, resume a session: the resumed agent runs under nono.
- [ ] The sandboxed agent shows in the agents sidebar as working / blocked / done
  (OSC 7501 through nono), and its tab is named after Claude, not `nono`. If it
  says `nono`, check `programs.json`.
- [ ] In a Herdr terminal: `agent-sandbox sh -c 'env | grep -c OSC7577_TOKEN'` prints 0, and
  `agent-sandbox sh -c 'nc -U -w 1 ~/.local/state/herdr-core/default/default.sock </dev/null'`
  fails.
- [ ] hc through the gate (`nono/hc-gate`), from a sandboxed agent in a Herdr pane:
  - `echo $HC_SOCKET` names `~/.local/state/nono-hc-gate/<pid>-<hex>/hc.sock`,
    and `hc ls` lists only this terminal and its children.
  - `hc ls` works at all: the CLI speaks plain JSON-RPC for it. If it says
    `denied` for `hello`, the CLI asks for framed mode, which the gate refuses;
    `gate.log` beside the socket names the refusal.
  - `hc run -- sh -c 'echo $NONO_CAP_FILE; sleep 30'` prints a path (the child is
    in nono), and `hc ls --json` on the host shows its argv starting with
    `/usr/bin/env -u NONO_CAP_FILE …/agent-sandbox`, its parent this terminal.
  - `hc send <child> hi` and `hc read <child>` work; `hc read` of another pane
    and `hc send` to this terminal's own address say `denied`.
  - On the host, `hc get $HC_TERMINAL_ID --json` shows `nono-sandboxed=<pid>`,
    and that pid is `foreground.pid`.
  - A child started with `--label herdr.space=<this pane's space>` and
    `herdr.tab=<new id>` appears as a pane; once the app adopts it (`keep`
    true), `hc send` to it still works while its agent runs.
  - `mise run nono:hc-gate-check` passes after each herdr-core update.
- [ ] The core's socket is where this assumes: `hc server status` on the host
  names `~/.local/state/herdr-core/default/default.sock`. If `XDG_RUNTIME_DIR`
  is set, it is under there instead, and that path needs the deny.
