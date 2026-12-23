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

## Review (Lumiere)

- [ ] `herdr-app check ~/.config/herdr-app/mods/review` passes.
- [ ] The `review-host` copy draws no empty framed blob, like `leader-host`.
- [ ] `mise run nono:probe` from a herdr pane: every K9 line passes.
- [ ] A sandboxed agent under `~/dev` runs `~/dotfiles/herdr-app/scripts/review open main...-`:
  Lumiere opens in its tab, the keyboard stays where it was, the command says so.
- [ ] Running it again reports the open one; another ref is refused until you quit Lumiere.
- [ ] A comment sent in Lumiere arrives in that agent's prompt. This needs Lumiere to
  accept the pane behind nono: `hc get --json <agent>` should show the harness as
  `foreground.argv[0]`.
- [ ] Its `lumiere thread reply` shows in the viewer without a reload.
- [ ] `review comment --ref main...- FILE:LINE "text"` shows as an unread agent thread.
- [ ] From an agent in a folder outside `nono/sandboxed-roots` the request is refused.
- [ ] Quitting Lumiere closes the pane.

## Waiting on a live window

- Argus: `install.sh` builds its layout from `~/.config/herdr-app/layouts/main.json`,
  which the app writes on its first real start. Install it then, and rebuild Rail on
  top of the Argus layout (sidebar on the right, the leader host copy).
- Space groups by folder (CX, CNOPS, CN-TERMINAL, LIFLIG, personal): through Argus
  `argus-space-groups`, filled by hand first.
