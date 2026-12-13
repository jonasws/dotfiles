#!/usr/bin/env bash
# Show an image as a tiled TML pane, the fallback when new-window answers
# forbidden. TML reads no absolute path, so the image goes in as a data: URI, and a document
# from a pane may be at most 256 KiB: a bigger image is scaled down to a JPEG
# that fits. Prints the surface id; close it with `tuios tml close <id>`.
set -euo pipefail

src=${1:?usage: show-image-tml.sh <image> [name]}
[[ -f $src ]] || { echo "show-image-tml: no such file: $src" >&2; exit 2; }
name=${2:-$(basename "${src%.*}")}
max=250000

tmp=$(mktemp -d)
trap 'rip "$tmp" 2>/dev/null || true' EXIT

case ${src,,} in
*.png) mime=png ;; *.jpg | *.jpeg) mime=jpeg ;; *.gif) mime=gif ;; *.webp) mime=webp ;;
*) mime= ;;
esac

data=
if [[ -n $mime ]] && (($(base64 <"$src" | tr -d '\n' | wc -c) <= max)); then
  data=$(base64 <"$src" | tr -d '\n')
else
  mime=jpeg
  for px in 1600 1280 1024 800 640 480 320; do
    sips -s format jpeg -s formatOptions 80 -Z "$px" "$src" --out "$tmp/img.jpg" >/dev/null
    data=$(base64 <"$tmp/img.jpg" | tr -d '\n')
    ((${#data} <= max)) && break
    data=
  done
fi
[[ -n $data ]] || { echo "show-image-tml: $src does not fit in a TML document even at 320 px" >&2; exit 1; }

esc() { sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' -e 's/"/\&quot;/g'; }
title=$(esc <<<"$name")
printf '<tml version="1" title="%s"><image src="data:image/%s;base64,%s" alt="%s"/></tml>\n' \
  "$title" "$mime" "$data" "$title" >"$tmp/doc.tml"
tuios tml validate "$tmp/doc.tml" >/dev/null
read -r id _ < <(tuios tml show "$tmp/doc.tml" --pane --name "$name")
echo "$id"
