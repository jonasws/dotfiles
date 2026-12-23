# Herdr app

The Herdr desktop app (`brew install --cask herdr-app`), tried beside tuios.
Linked file by file into `~/.config/herdr-app` (the `herdr-app` dotfile group);
the app writes the rest of that folder itself. Plan: [docs/herdr-app-part1.md](../docs/herdr-app-part1.md).

- `layouts/Rail.json`: Herdr's `main` layout as of 0.1.18 with the sidebar on
  the right, as the tuios rail is, and Catppuccin Mocha / Latte following the system.
  Herdr does not update a personal layout: compare it with the shipped `main.json`
  after an app update.
- `themes/`: Catppuccin Mocha and Latte, the same palette as Ghostty, with
  rosewater selection.
- `keys.json`: the macOS defaults of 0.1.18 with the tuios Cmd keys on top.
  Herdr stops updating a keys file once it is edited, so new default keys come
  in by hand.

| Key | Does | Herdr default |
| --- | ---- | ------------- |
| Cmd+R / Cmd+D | Split right / down | Cmd+D split right |
| Cmd+W / Cmd+Shift+W | Close the pane / the tab | the other way round |
| Cmd+P | Command palette | the picker |
| Cmd+K, Cmd+, | Picker: spaces, tabs, agents | Cmd+, settings |
| Cmd+Shift+, | Settings | |

- `settings.json`: the Ghostty font.
- `mods/leader`: the tuios prefix layer on Ctrl+B, a key list that runs the next
  key (`bindings.js`). It also opens the popups (`popup.js`): lazygit, yazi, the tv
  repo and worktree pickers, AWS profiles, the tsk board and scrollback in nvim,
  each in a dialog around a terminal started in the focused pane's folder. A copy
  floats invisibly in Rail to take keys sent straight to it (Cmd+O).
- `mods/worktree-beside`: Herdr's worktree dialog with the checkout beside the
  repo, in `<repo parent>/.worktrees/<repo>/<branch>`, and the mise step of
  `tuios/scripts/new-worktree.sh` (Ctrl+B U).
- `mods/review`: opens Lumiere beside a sandboxed agent that asks for it. The agent
  runs `scripts/review open [REF]`, which writes an OSC 7501 record (`app=review`)
  to its own terminal, since it can reach neither `hc` nor the app. The mod reads
  the record from `terminals()`, starts `scripts/review-viewer` in the agent's tab
  without moving the keyboard, and answers in `~/.local/state/herdr-review`. Lumiere
  sends your comments with `hc send` to that agent only. `scripts/review comment`
  starts threads the other way. A copy floats invisibly in Rail (`review-host`).
  Tests: `mise run herdr-app:review-check`.
- `scripts/`: those, and what the popups run that has no home elsewhere.

Mods are copied, not linked: Herdr resolves a mod's imports from where its files
really are, so a linked `main.js` cannot import `./popup.js`. After an edit, run
`mise dot apply --yes ~/.config/herdr-app/mods/<name>` and
`herdr-app check ~/.config/herdr-app/mods/<name>`.

Ctrl+hjkl: the app leaves the keys to the program. fish binds them to
`herdr-app do pane.go` (`fish/conf.d/46-herdr-app-nav.fish`) and Neovim moves to the
pane at its edge (`lazyvim/lua/util/herdr-app-splits.lua`). Other programs use
Cmd+Option+arrows.

What hasn't been tried in a live window: [docs/herdr-app-verify.md](../docs/herdr-app-verify.md).
