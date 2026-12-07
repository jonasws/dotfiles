#!/usr/bin/env bash
# The screen and scrollback of the pane the key was pressed in, in nvim.
set -euo pipefail

t=${HERDR_APP_TERMINAL:?no terminal had focus}
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
hc read "$t" --lines 100000 >"$dir/scrollback.txt"
nvim + "$dir/scrollback.txt"
