# Rex

Configuration for [Rex](https://www.superlogical.com/rex/docs), linked to
`~/.config/rex` by the `rex` dotfile group in `mise.toml`. Reload after
changes with `rex config reload`; `rex config check` validates without
applying.

| File | Does |
| ---- | ---- |
| `init.lua` | Pane chords, Ctrl+hjkl across Rex panes and Neovim, the `ctrl+b` prefix mode, scrollback in `$EDITOR` |
| `popups.lua` | lazygit, yazi, tsk and the tv pickers in the prefix mode, opened in the folder of the pane |
| `tuios.lua` | Not tracked: written into `~/.config/rex` by `tuios integration install rex` (`--force` to update), which also adds the `require("tuios")` line at the end of `init.lua`. It puts tuios's actions in Rex's palette and runs backend mode |

`bin/rex` puts the CLI from inside the app on PATH everywhere; Rex adds it only
in shells it starts itself, not in tuios panes.

## tuios as the backend

`BACKEND = true` at the top of `init.lua`: each split or tab opened with
Cmd+R/D/T is a pane of the tuios session `rex`, drawn by Rex through
`tuios pane-view`. Panes outlive Rex quitting or crashing. Set Settings →
Terminal → Shell → Startup command to `tuios pane-view --new` for the blocks
Rex opens itself, such as a new window's first one. `BACKEND = false` gives
plain Rex shells again.

Rex sees only `tuios pane-view` in a backend block, so `init.lua` asks tuios
(`list-windows --foreground`) what runs in the pane before it routes
Ctrl+hjkl and Ctrl+B. Neovim there has no `REX_SESSION`, so smart-splits
cannot cross into a Rex pane at its edge: Ctrl+B and an arrow does.

## Keys

Rex hosts the panes, and tuios when it runs in one. A pane's foreground
process decides who gets a key:

| Key | Plain pane | tuios in front |
| --- | ---------- | -------------- |
| Cmd+R / Cmd+D | Split right / down, a new tuios pane | tuios `split_vertical` / `split_horizontal` |
| Cmd+T / Cmd+W | New tab with a tuios pane / close | tuios new workspace / close pane |
| Cmd+K | Every tuios agent and pane (`tuios_rail`) | tuios `choose_tree` |
| Cmd+Shift+K | Switch or attach a tuios session | the same |
| Ctrl+Cmd+T, then a letter | tuios key mode: a agents, j oldest waiting, r answer, g go-to, s session, m mail, n start agent | the same |
| Ctrl+hjkl, Ctrl+Shift+hjkl | Move / resize Rex panes | passed to tuios |
| Ctrl+B | Rex's `prefix` mode for one key | passed to tuios as its prefix |

"tuios in front" means a tuios client; a backend block is a plain pane, and
Ctrl+hjkl and Ctrl+B look at what runs inside its tuios pane. Rex's own Go to
Anything stays on Cmd+P.

Rex never sends Cmd to a program, so the tuios side runs the action with
`tuios run-command` in the client the pane shows. Neovim, herdr, tv and fzf
also get Ctrl+hjkl when they are in front. Ctrl+B twice sends one Ctrl+B to a
plain pane. The full table is `television/hotkeys/rex.tsv`.

## App settings

Rex keeps fonts, themes and appearance in the app's user defaults
(`com.superlogical.rex`), not in `init.lua`, so they are not tracked here.
`rex.set` covers only resume rules so far; Rex's docs say a later version will
use it for every setting. Until then, redo these by hand.

**Font**, matching `ghostty/config.ghostty`: JetBrainsMono Nerd Font Mono,
16 pt (Settings → Terminal → Typography). Ghostty's `font-feature` (slashed
zero, `cv03`) and `adjust-font-baseline` have no Rex setting.

**Themes**: Ghostty's bundled Catppuccin Mocha (dark) and Latte (light),
imported in Settings → Themes → Import Theme from
`/Applications/Ghostty.app/Contents/Resources/ghostty/themes/`, the same
palette Ghostty and tuios (`mocha-ghostty`) use.

**Appearance.** Chosen in October to keep Mocha from brightening when the
window gains focus (Rex Beta 0.1.0 build 1617). The current column is Rex
1.0.0 (build 2259); two values have drifted since:

| Setting | Chosen | Current | Key |
| ------- | ------ | ------- | --- |
| Interface style (Interface → Appearance) | Classic | Use theme | `Workspace.interfaceStyle` = `system` |
| Use glass for panes | off | off | `Workspace.usesPaneGlass` |
| Fade inactive panes | none | none | `Workspace.inactivePaneFadeMode` |
| Fade panes for inactive windows (Panes → Customize pane behavior) | off | off | `Workspace.usesStandardInactiveWindowPaneStyles` |
| Improve text contrast (Terminal) | off | off | `Workspace.terminalImproveTextContrast` |
| Display P3 colour space | off | on | `Workspace.terminalUsesDisplayP3` |
| Fill padding with program colors (Interface → Padding) | — | `extend` | `Workspace.terminalPaddingColor` |

- Glass greys the window when it is unfocused, and no fade option controls
  it. Classic with the fades off stays steady, though a few users report a
  slight residual grey.
- `defaults write com.superlogical.rex <key> -bool false` works, but quit Rex
  first or it can write the old value back.
- The monitor (Samsung C34J79x) runs picture mode Custom with factory colour
  settings and the macOS `sRGB IEC61966-2.1` profile.
