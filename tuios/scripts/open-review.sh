#!/usr/bin/env bash
# Offers the user a Lumiere review of this repo, for agents in the nono sandbox.
#
#   open-review.sh [REF]     # REF as `lumiere diff` takes it
#
# The viewer has to run on the host: it finds agents and types the user's
# comments through tuios's herdr socket, which the sandbox denies. So this only
# shows a TML popup with a button. Pressing it makes the user's own tuios
# client ask y/n, with the command and folder spelled out, and open the pane.
set -euo pipefail

ref="${1:-}"
case $ref in -*) echo "open-review: REF only, no options: $ref" >&2; exit 2 ;; esac
root="$(git rev-parse --show-toplevel)"

# < and & as JSON escapes, since the state sits inside markup.
state="$(jq -cn --arg cwd "$root" --arg ref "$ref" \
  '{nw: {command: (["lumiere", "diff"] + (if $ref == "" then [] else [$ref] end)), cwd: $cwd, name: "review"}}' |
  sed 's/&/\\u0026/g; s/</\\u003c/g')"

doc="$(mktemp "${TMPDIR:-/tmp}/open-review.XXXXXX")"
trap 'rm -f "$doc"' EXIT
cat >"$doc" <<TML
<tml version="1" title="Review">
  <state>$state</state>
  <col pad="1">
    <text>Review {state.nw.cwd} in Lumiere? esc closes this.</text>
    <button key="o" on-press="pane('new-window', state.nw)">Open review</button>
  </col>
</tml>
TML
tuios tml show "$doc" --width 80 --height 12
