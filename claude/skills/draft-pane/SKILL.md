---
name: draft-pane
description: Show a draft rendered in a pane beside the conversation, reloaded on save and editable by the user. Use whenever you write text the user should review before it is sent, posted or committed (PR description, Jira, GitHub or Slack comment, release notes), or when they ask to preview, open or edit a draft or markdown file, or to edit it in nvim. Not for shareable documents (docs skill) or diffs (hunk-review, tuios review).
argument-hint: "<file>"
---

# Draft pane

Show a draft in a pane beside the conversation, rendered, and let the user edit
it in place. One pane covers both reading and editing, so there is no choice to
make between a preview and an editor.

- `leaf -w` renders the file and reloads it whenever it is saved, by you or by
  the user.
- `Ctrl+E` in leaf opens the file in Neovim (leaf's `editor` setting, at the
  line on screen) inside the same pane. Quitting Neovim returns to leaf, which
  reloads.

Printing a draft into the conversation loses the formatting and costs context;
the pane shows it properly and stays current across revisions.

## When to use

- You wrote or rewrote text the user should review before it is sent, posted
  or committed: open it without being asked.
- The user asks to preview, view, open or edit a draft or a markdown file.
- `/draft-pane <file>` is typed.

Skip it when the user wants the text in the conversation, for files nobody
will read, and for commits you make yourself unless the user asked to see the
message first. Files in the repo that the user edits as part of the work are theirs
to open.

## Procedure

1. **Write the draft to a file.** A draft that is sent somewhere else goes in
   this pane's drafts directory, with a `.md` extension:

   ```bash
   dir="${XDG_CACHE_HOME:-$HOME/.cache}/drafts/${TUIOS_PANE_ID:-none}"
   mkdir -p "$dir"   # then write "$dir/<name>.md"
   ```

   Use its absolute path from here on. leaf renders a commit message or plain
   text fine as markdown.

2. **Check you are in tuios:** `test "${TUIOS_ENV:-}" = 1`. Outside tuios,
   give the user `leaf -w <file>` to run and stop. Inside it, sandboxed or
   not, go on with step 3: a sandboxed agent's split runs through the tuios
   gate, which starts the new pane in the sandbox too.

3. **Reuse an open pane.** One pane per file, named `draft <basename>`:

   ```bash
   tuios list-windows --json | jq -r --arg n "draft $(basename "$file")" \
     '.windows[] | select(.display_name == $n) | .window_id'
   ```

   If it prints an id, the pane is already showing the file and reloads on
   save. Say so and stop.

4. **Open it,** with the literal name, directory and path written in:

   ```bash
   tuios split-window right --no-focus --name 'draft notes.md' \
     --cwd '/abs/dir' -- leaf -w '/abs/dir/notes.md'
   ```

   The `pane-control-guard` hook lets a pane that only runs `leaf -w` open
   without a prompt. A `$(...)` anywhere in the command makes it ask.

   - `--no-focus` leaves the user where they are. Drop it when they asked to
     edit now.
   - `down` instead of `right` suits a narrow window.
   - **Do not pass `--grants`.** The pane is the user's, not a helper's.
     Neovim's Ctrl+hjkl crosses into other panes through tuios, and moving
     focus needs the `admin` grant, which the pane gets when `--grants` is
     left out. A pane with `none`, `read` or `read,write` silently loses
     pane navigation.
   - leaf is the pane's only program, so quitting it (`q`) closes the pane.
   - If `split-window` answers `forbidden`, the pane runs an older setup
     that drops the `admin` grant: follow
     [Fallback: TML surface](#fallback-tml-surface) instead.

5. **Tell the user** in one line: the pane is open, it reloads on save,
   `Ctrl+E` edits it in Neovim and `q` closes it. Don't repeat the draft's
   text in the conversation; the pane shows it.

## Fallback: TML surface

Only for an older setup where `split-window` answered `forbidden`. A pane
opens a TML surface with only the `write` grant, so show the draft as
a rendered, read-only pane at once, and leave editing to a key the user
presses.

1. **Show it:** `~/.claude/skills/draft-pane/draft-tml.sh '/abs/dir/notes.md'`.
   It opens a tiled pane named `from <your pane> · draft notes.md` and keeps
   the surface id in `notes.md.surface` beside the draft.
2. **After every revision, run it again.** The surface does not watch the
   file: the script replaces the open surface (`updated tml-…`), or opens a
   new one when the user closed it (`opened tml-…`).
3. **Tell the user** the pane is read-only and updates when you revise, and
   that `prefix+alt+e` in this pane opens the draft in leaf, where `Ctrl+E`
   edits it in Neovim. That key opens the newest `.md` in this pane's drafts
   directory, so the draft must be there (step 1); a file elsewhere is not
   found. The leaf pane is the user's and reloads on save by itself.
4. **Once the user opens the leaf pane, stop running the script** and close
   the surface: `tuios tml close "$(<'/abs/dir/notes.md.surface')"`. The
   editing hand-off below applies as usual.

Do not retry `split-window`, `popup` or `tuios actions run` (that one needs
`respond`); the refusal is the user's setting. `close-window` on the leaf
pane is refused too: the user closes it with `q`. Remove the `.surface` file
along with the draft.

## Editing hand-off

The file has two writers, you and the user. Keep them apart:

- Once the user says they will edit, do not write the file until they say they
  are done. Neovim would warn about a changed file, and one side's edits
  would be lost.
- When they are done, read the file again and treat that as the current text.
  Do not rely on what you wrote earlier.
- Revisions you make are saved to the same file; leaf shows them. Do not open a
  second pane.

## Closing

- `tuios close-window "draft <basename>"`, for a pane you opened, once the
  draft has been used or the user asks. Leave a pane the user is still reading.
- Remove a draft with `rip` once it has been used, unless the user
  wants to keep it.

## Rules

- Never capture the pane to check the render. The user sees it.
- Do not open files with secrets in a pane; the scrollback persists.

## Known limit

Neovim started from leaf does not show as the pane's foreground program in
tuios (only `leaf` does), so herdr-splits treats the pane as a plain one:
Ctrl+hjkl always moves between tuios panes, never between Neovim splits, and
Ctrl+H in insert mode moves panes instead of deleting a character. For a
single-window draft this rarely matters.
