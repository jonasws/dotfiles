#!/usr/bin/env bash
# Index atuin's agent threads with funes, for semantic recall over past
# sessions. Local only: nothing here binds or pushes to the Hugging Face Hub.
#
# Usage: funes-index.sh [--multilingual] [atuin-funes.py options]
#
# --multilingual picks the embedding model when the index is first made, and
# only then. The other options (--limit N, --since YYYY-MM-DD,
# --no-tool-output, ...) go to atuin-funes.py.
#
# funes downloads its models from Hugging Face on first use, into
# ~/.cache/huggingface. The first index of a long history can take hours.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
turns="$HOME/.local/share/atuin-funes/turns"

funes_args=()
export_args=()
for arg in "$@"; do
  case $arg in
    --multilingual) funes_args+=("$arg") ;;
    --out | --out=*) echo 'funes-index: --out is fixed here; run atuin-funes.py itself to export elsewhere' >&2; exit 2 ;;
    -h | --help | --self-test) exec python3 -I "$here/atuin-funes.py" "$arg" ;;
    *) export_args+=("$arg") ;;
  esac
done

for tool in atuin funes; do
  if ! command -v "$tool" >/dev/null; then
    echo "funes-index: $tool is not installed (funes: https://github.com/huggingface/funes/blob/main/docs/installation.md)" >&2
    exit 1
  fi
done

# Exit 1 means some threads failed: index the rest, then report it.
# The ${x[@]+...} form is for macOS's bash 3.2, where an empty array is unset.
failed=0
python3 -I "$here/atuin-funes.py" ${export_args[@]+"${export_args[@]}"} || failed=$?
((failed <= 1)) || exit "$failed"

if [[ -z $(find "$turns" -name '*.funes.jsonl' -print -quit) ]]; then
  echo 'funes-index: no threads to index yet'
  exit "$failed"
fi

# DO_NOT_TRACK keeps the install id and OS out of funes's Hugging Face requests.
DO_NOT_TRACK=1 funes index ${funes_args[@]+"${funes_args[@]}"} "$turns"
exit "$failed"
