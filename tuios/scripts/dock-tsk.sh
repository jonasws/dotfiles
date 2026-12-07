#!/usr/bin/env bash
# The tsk cell of the dock: the board of the focused pane's repo in one line,
# "tsk ▲2 ●1 ○5" for needs you (blocked or in review), started, and open or
# ready. Prints nothing and fails when the board is empty, which hides the cell.
# A click, or prefix+t, opens the whole board as a popup.
set -u
cd "${TUIOS_ACTIVE_PANE_CWD:-$HOME}" 2>/dev/null || cd "$HOME" || exit 1
line=$(tsk list --json 2>/dev/null | jq -r '
  def n(s): [.[] | select(.status as $x | s | index($x))] | length;
  [n(["blocked", "review"]), n(["started"]), n(["open", "ready"])] as [$need, $doing, $todo]
  | if $need + $doing + $todo == 0 then empty
    else "tsk" + (if $need > 0 then " ▲\($need)" else "" end)
               + (if $doing > 0 then " ●\($doing)" else "" end)
               + (if $todo > 0 then " ○\($todo)" else "" end)
    end' 2>/dev/null)
[[ -n $line ]] || exit 1
printf '%s\n' "$line"
