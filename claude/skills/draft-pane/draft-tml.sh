#!/usr/bin/env bash
# Show a markdown draft as a tiled TML pane. Needs only the write grant: the
# fallback for a pane whose split-window answers forbidden. Run it again after
# each revision: it replaces the surface it opened instead of opening a second one.
set -euo pipefail

file=${1:?usage: draft-tml.sh <file.md>}
[[ -f $file ]] || { echo "draft-tml: no such file: $file" >&2; exit 2; }
base=$(basename "$file")
idfile="$file.surface"

esc() { sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' -e 's/"/\&quot;/g'; }

doc() {
  printf '<tml version="1" title="draft %s">\n<markdown>\n' "$(esc <<<"$base")"
  esc <"$file"
  printf '</markdown>\n</tml>\n'
}

if [[ -s $idfile ]] && id=$(<"$idfile") && tuios tml get "$id" >/dev/null 2>&1; then
  doc | tuios tml replace "$id" - >/dev/null
  echo "updated $id"
else
  read -r id _ < <(doc | tuios tml show - --pane --name "draft $base")
  printf '%s\n' "$id" >"$idfile"
  echo "opened $id"
fi
