#!/usr/bin/env bash
# Nittedal departures as a TML popup, kept fresh while it is open.
#
# Usage: nittedal.sh [COUNT] [HH:MM]
#
# COUNT is how many departures (default 5), as in the nushell overlay.
# Run from the command palette (super+p, "Nittedal departures"). A second run
# closes the popup, as the other popups toggle.
# The script owns the surface: it answers the refresh button and refetches
# every minute until the popup closes.
set -euo pipefail

name=nittedal
session=(${TUIOS_SESSION:+-s "$TUIOS_SESSION"})

# tuios puts the owner pane in front of the window name, so find the popup by
# its surface title instead.
open=$(tuios tml list "${session[@]}" | jq -r --arg n "$name" '.surfaces[] | select(.title == $n) | .window_id')
if [[ -n $open ]]; then
  for id in $open; do tuios close-window "${session[@]}" "$id" >/dev/null 2>&1 || true; done
  exit 0
fi

here=$(dirname "$(readlink -f "$0")")
module=$(readlink -f "$here/../../nushell/functions/nittedal.nu")
args=("$@")

# One patch for the whole state; the JSON keys are the state's.
state() {
  local rows err=""
  if rows=$(nu -n "$module" "${args[@]}" --json 2>&1); then
    rows=$(jq -c 'map(. + {status: (if .cancelled then "innstilt"
                                   elif .delay > 0 then "+\(.delay) min"
                                   else "" end)})' <<<"$rows")
  else
    err="Entur svarte ikke: $(tail -n1 <<<"$rows")"
    rows='[]'
  fi
  jq -nc --argjson rows "$rows" --arg err "$err" --arg at "$(date +%H:%M)" \
    '[{op: "replace", path: "/rows", value: $rows},
      {op: "replace", path: "/error", value: $err},
      {op: "replace", path: "/updated", value: $at},
      {op: "replace", path: "/loading", value: false}]'
}

coproc events { tuios tml show "$here/nittedal.tml" --popup --name "$name" --width 90 --height 17 --events; }
read -r opened <&"${events[0]}"
surface=$(jq -r .surface <<<"$opened")
tuios focus-window "${session[@]}" "$(jq -r .window_id <<<"$opened")" >/dev/null 2>&1 || true
tuios tml patch "$surface" "$(state)" >/dev/null

while true; do
  if read -r -t 60 line <&"${events[0]}"; then
    [[ $(jq -r '.tml.name // empty' <<<"$line") == refresh ]] || break
    tuios tml patch "$surface" '[{"op":"replace","path":"/loading","value":true}]' >/dev/null || break
  elif (( $? <= 128 )); then
    break
  fi
  tuios tml patch "$surface" "$(state)" >/dev/null 2>&1 || break
done
