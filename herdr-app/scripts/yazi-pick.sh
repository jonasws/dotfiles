#!/usr/bin/env bash
# Yazi in a Herdr app popup: the files chosen with Enter go back to the pane
# the key was pressed in, as @path for an agent and shell-quoted otherwise,
# never submitted. The leader mod pastes what this writes to $HERDR_APP_PICK.
set -euo pipefail

cwd=${HERDR_ACTIVE_PANE_CWD:-$PWD}
cd "$cwd"
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
yazi --chooser-file="$dir/chosen"
[[ -s $dir/chosen && -n ${HERDR_APP_PICK:-} ]] || exit 0

text=
while IFS= read -r path || [[ -n $path ]]; do
  [[ -n $path ]] || continue
  path=${path#"$cwd"/}
  if [[ -n ${HERDR_APP_AGENT:-} ]]; then
    text+="@$path "
  else
    text+="$(printf '%q' "$path") "
  fi
done <"$dir/chosen"

[[ -z $text ]] || printf 'paste\t%s\n' "$text" >"$HERDR_APP_PICK"
