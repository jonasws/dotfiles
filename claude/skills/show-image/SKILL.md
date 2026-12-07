---
name: show-image
description: Show an image file (PNG, JPG, GIF, WebP) as a real picture in a new tuios pane, using `kitten icat` run through `mise exec`. Use whenever the user asks to show, open, view, display or preview an image file, screenshot or chart "in a pane", "in the terminal" or "here", including a PNG from a plotting script. Needs TUIOS_ENV=1; the terminal is Ghostty, which draws kitty graphics.
---

# Show an image in a tuios pane

tuios has no image viewer of its own. It passes kitty graphics (and sixel) from a
program in a pane through to Ghostty, so the pane needs a viewer that speaks the kitty
graphics protocol. `kitten icat` is the reference one, and kitty ships `kitten` as a
standalone binary, so it runs through mise with no kitty install and no Homebrew.

Ghostty has no `imgcat` of its own, and wezterm's `imgcat` is not an option here.

## The command

Before opening a pane, check that yours may: `tuios pane-grants --json | jq -r '.grants | join(",")'`.
Starting a pane needs `admin`; a sandboxed agent holds `read,write,mail,task`. With `admin`:

```bash
tuios new-window <name> --no-focus --keep-open -- \
  mise exec 'github:kovidgoyal/kitty[bin=kitten,matching=kitten-darwin-arm64]' -- \
  kitten icat <absolute-path>
```

Without `admin`, show it as a TML pane, which needs only `write`:

```bash
~/.claude/skills/show-image/show-image-tml.sh <absolute-path> [<name>]
```

It prints the surface id; `tuios tml close <id>` closes it. TML takes no absolute
path, so the script embeds the picture as a `data:` URI, and a document from a pane
may be at most 256 KiB: a bigger image is scaled down to a JPEG that fits, so fine
detail in a large screenshot can be lost. Say so when it matters. Do not try
`new-window` first: the refusal costs the user a permission prompt for nothing.

- `--keep-open`: icat draws and exits at once; without it the window closes and the
  picture goes with it. The pane then shows "[The program exited with status 0.]"
  under the image, which is expected.
- `--no-focus` leaves the user where they are; drop it when they asked to look now.
- Pass an absolute path. The new window starts in the caller's directory, but the
  scratchpad and other agents' files are elsewhere.
- Name the window after the image (`lkw-timeline`), so it can be closed or reused
  with `-w <name>` later.
- The first run downloads kitty's release (a few seconds); later runs use mise's
  cache.

## Check it worked

`tuios capture-pane -w <name>` (or the `tuios_capture_pane` MCP tool) returns text
only, so it cannot show the picture. Exit status 0 with no error text means icat drew
it. Ask the user to confirm they see it rather than claiming so.

If the pane shows an error instead:

- `mise` cannot find a matching asset: the release changed its asset names. Look at
  the latest `kovidgoyal/kitty` release and adjust `matching=`.
- icat says the terminal does not support graphics: no attached client answered
  tuios's kitty graphics query (for example a detached session, or a client in a
  terminal without graphics). Ask the user to attach from Ghostty and run it again.
