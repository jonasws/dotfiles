# tuios → Herdr desktop app, part 1

Part 1 covers the window, keys, popups, spaces, worktrees and tsk. It leaves out
the tuios Inbox, approvals, ask-human, mail and the agents cockpit; cross-agent
communication is part 2.

Sources: s3rgiosan's article and Argus (github.com/s3rgiosan/argus), and
herdrdev/herdr-app at 1e90824 (defaults/AGENTS.md, the mod guide).

## What changes underneath

- The desktop app (`herdr-app`) runs on **herdr-core** (`hc`). That is a separate
  runtime from the herdr 0.9.5 TUI in mise, and it does not read
  `herdr/config.toml`. Neither is installed yet (`brew install --cask herdr-app`
  installs both). tuios keeps running beside it, so the move can be gradual.
- Everything is files in `~/.config/herdr-app`: `layouts/*.json`, `keys.json`,
  `settings.json`, `themes/`, `mods/<name>/` (JavaScript over GPUI), and
  `AGENTS.local.md`. They hot-reload. A broken file keeps the last good version
  and writes `<name>.error`.
- Mods are trusted code: `exec` (your real env), file reads, watches, overlays,
  terminals inside blocks, and every app command through `run()`. This is the
  difference from Sheprd that sent the article's author back.
- Track it as `dotfiles/herdr-app/`. Link the files, and copy the mod folders:
  app 0.1.16 did not load a symlinked mod folder (recheck that on the current build).

## Mapping

| tuios today | In Herdr app | Work |
|---|---|---|
| One session per repo, `prefix+r` tv git-repos | A **space** per repo (an unnamed space follows its repo). The picker runs in a popup; Enter runs `herdr-app do space.new --folder` or `space.select` | tv action |
| Spaces CX / CNOPS / CN-TERMINAL / LIFLIG / personal | Argus `argus-space-groups` gives named groups, but you file them by hand. A small mod could file spaces by path, as `session-space.sh` does | mod |
| Worktrees in `../.worktrees/<repo>/<branch>`, plus the `after-new-worktree` hook (mise trust/install) | Shipped: one `worktrees.directory`, as `<dir>/<repo>/<branch>`. That breaks the `~/CX/CLAUDE.md` inheritance. Fix: clone the shipped `worktree` mod so it works out the folder per repo and runs the mise step | mod clone |
| Workspace / window | tab / pane. Mod panes split and zoom like terminals | none |
| Rail on the right, BSP, mocha theme | Personal layout cloned from `main`, sidebar swapped to the right, `themes/mocha.json` from the Ghostty colours, light/dark via `theme: {light, dark}` | layout |
| Cmd keys (T, N, 1..9, R, D, W, P, K) | `keys.json` binds these one to one; macOS menus show them | keys |
| `ctrl+b` prefix layer | **No chords in keys.json.** A `leader` mod: ctrl+b opens a small overlay that takes the next key and runs its command, and shows the hints (this also replaces the hotkey sheet) | mod |
| Popups: lazygit, yazi, tv, aws-profiles (`toggle-popup.sh`) | One `popup` mod: `hc run` in the focused pane's folder, shown with `openOverlay({kind: "window"})` around a terminal block | mod |
| herdr-splits (Ctrl+hjkl across panes and Neovim) | A `splits` mod: `send_key` when nvim has focus, else `pane.go`. The nvim side calls `herdr-app do pane.go` at an edge | mod + nvim fork |
| tsk board, quick capture, notes | Install `argus-tsk` as is (panel, task pane, review cards) | install |
| PRs, issues | `argus-pull-requests`, `argus-issues` (optional) | install |
| Agents list, attention order (`prefix+o`) | Native agents sidebar (working / blocked / done / idle), plus Argus `argus-agents` Overview | install |
| Agent naming hook (`tuios-workspace-topic.py`, OSC 1) | Tabs follow their agent natively. Check whether the hook can go | check |
| `claude` → nono shim | The + menu runs `claude` in your fish login shell, so the mise `_.path` shim still wraps it. The nono profile has to allow the herdr-core socket in place of the tuios one (part 2 needs it) | profile |
| Hosts pi / pixel (`hosts sync`) | Native SSH machines (Settings → Machines), each running its own core | settings |
| Dashboards: rail tsk, nittedal, nono-calls (TML), F1 | TML doesn't render in mods. Short term, run standalone `tml` in a pane; later, port the ones you use to mods | later |

## What you lose for now

- Prefix chords as such: the `leader` mod brings them back.
- Text hints (Ctrl+Shift+Space, `prefix+ctrl+u`).
- Copy mode. `terminal.select` / `adjust_selection` are there to build one.
- Pane scrollback in `$EDITOR` (`prefix+e`). `hc read` plus an nvim popup covers it.
- The jumplist (Cmd+[ / ]): a small mod over `focused()`.
- tsk card sync, start-agent / fan / delegate, ask-human, notes, mail, the
  pane-control guard, and Collie's tuios hooks: all part 2.

## Order

Steps 1–5 are written and pass `herdr-app check`; none has run in a live window
yet ([herdr-app-verify.md](herdr-app-verify.md)).

1. Done: the app is installed beside tuios; the Rail layout, theme and Cmd keys
   are tracked in `herdr-app/`.
2. Done: popups, inside the `leader` mod (one mod: popups need a shown copy to
   receive keys, and the leader overlay opens them too).
3. Done: the `leader` mod for the prefix layer.
4. Done without a mod: fish bindings and a Neovim backend. Herdr app 0.1.18 has
   no command that types into a terminal, so a mod can't hand Ctrl+hjkl back to
   Neovim; the app leaves the keys alone instead.
5. Done: worktree mod clone (`worktree-beside`). Filing spaces by path waits for
   Argus.
6. Waits for a live window: Argus tsk, agents, PRs, space groups.
7. Part 2: agent fleet, sandbox socket, cross-agent mail. The socket
   escapes to close first are in [herdr-app-part2.md](herdr-app-part2.md).
