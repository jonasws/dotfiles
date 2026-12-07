#!/usr/bin/env bash
# Who the focused agent is calling: a live TML popup over the nono audit log
# of the sandbox it runs in (~/.local/state/nono/audit/<session>/).
#
# Usage: nono-calls.sh [PANE]
#
# PANE defaults to the pane the key was pressed in. Its nono session is the
# running one whose supervisor is a child of the pane's process (nono/launch-
# agent runs nono from the pane's shell). A pane with no sandbox gets the most
# recently started running session, and the surface says so. A second run
# closes the popup. Bound in config.toml's tools menu.
set -euo pipefail

name=calls
session=(${TUIOS_SESSION:+-s "$TUIOS_SESSION"})
here=$(dirname "$(readlink -f "$0")")
state_dir=${XDG_STATE_HOME:-$HOME/.local/state}/nono

open=$(tuios tml list "${session[@]}" | jq -r --arg n "$name" '.surfaces[] | select(.title == $n) | .window_id')
if [[ -n $open ]]; then
  for id in $open; do tuios close-window "${session[@]}" "$id" >/dev/null 2>&1 || true; done
  exit 0
fi

pane=${1:-${TUIOS_ACTIVE_PANE_ID:-}}
read -r pane_pid agent < <(tuios list-windows "${session[@]}" --json |
  jq -r --arg p "$pane" '[.windows[] | select($p != "" and (.window_id | startswith($p)))][0]
    | "\(.pid // 0) \(.display_name // "this pane")"') || true

nono_id="" note=""
running=$(jq -rs 'map(select(.status == "running")) | sort_by(-.started_epoch) | .[] | "\(.session_id) \(.supervisor_pid) \(.name) \(.started)"' \
  "$state_dir"/sessions/*.json 2>/dev/null)
while read -r id sup nname started; do
  [[ -n $id ]] || continue
  if [[ $(ps -o ppid= -p "$sup" 2>/dev/null | tr -d ' ') == "${pane_pid:-x}" ]]; then
    nono_id=$id nono_name=$nname nono_started=$started
    break
  fi
done <<<"$running"
if [[ -z $nono_id ]]; then
  read -r nono_id _ nono_name nono_started <<<"$(head -n1 <<<"$running")"
  note="${agent:-This pane} runs outside nono; showing the newest sandboxed agent instead."
  agent=$nono_name
fi
log=/dev/null
if [[ -n $nono_id ]]; then
  log=$state_dir/audit/$nono_id/audit-events.ndjson
else
  note="No agent is running inside nono."
  agent="no agent" nono_name="none" nono_started=""
fi
since=$(date -j -f %Y-%m-%dT%H:%M:%S "${nono_started:0:19}" +%H:%M 2>/dev/null || echo "${nono_started:11:5}")

state() {
  local summary
  summary=$(jq -sc --argjson now "$(date +%s000)" -f "$here/nono-calls.jq" "$log" 2>/dev/null) || summary='{}'
  jq -nc --argjson s "$summary" --arg agent "$agent" --arg session "$nono_name" \
    --arg since "$since" --arg at "$(date +%H:%M:%S)" --arg note "$note" '
    [$s | to_entries[] | {op: "replace", path: "/\(.key)", value: .value}]
    + [{op: "replace", path: "/agent", value: $agent},
       {op: "replace", path: "/session", value: $session},
       {op: "replace", path: "/since", value: $since},
       {op: "replace", path: "/updated", value: $at},
       {op: "replace", path: "/note", value: $note},
       {op: "replace", path: "/loading", value: false}]'
}

size() { stat -f %z "$log" 2>/dev/null || echo 0; }

coproc events { tuios tml show "$here/nono-calls.tml" --popup --name "$name" --width 110 --height 34 --events; }
read -r opened <&"${events[0]}"
surface=$(jq -r .surface <<<"$opened")
tuios focus-window "${session[@]}" "$(jq -r .window_id <<<"$opened")" >/dev/null 2>&1 || true
tuios tml patch "$surface" "$(state)" >/dev/null
seen=$(size)

# The log grows as the agent works: redraw when it does, and every 30 s for
# the timeline, until the popup closes.
quiet=0
while true; do
  if read -r -t 2 line <&"${events[0]}"; then
    [[ $(jq -r '.tml.name // empty' <<<"$line") == refresh ]] || break
  elif (( $? <= 128 )); then
    break
  else
    now=$(size)
    quiet=$((quiet + 2))
    [[ $now != "$seen" ]] || (( quiet >= 30 )) || continue
    seen=$now
  fi
  quiet=0
  tuios tml patch "$surface" "$(state)" >/dev/null 2>&1 || break
done
