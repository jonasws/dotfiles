#!/usr/bin/env bash
# Fetch the most-used public doc URLs from the docs-harvest manifest into the
# docs library, as markdown with provenance frontmatter, for qmd to index
# (forge:docs-index library=~/.local/share/docs-library).
#
# Usage: docs-fetch.sh [-n N] [--max-age DAYS] [--manifest FILE]
#
#   -n N          how many URLs, most used first (default 200)
#   --max-age D   refetch a page only when its copy is older than D days (default 7)
#
# Runs on the host, outside the sandbox: the library is a folder agents cannot
# write, so it is the one collection that is not untrusted. Pages go through
# find-docs' read-page.sh; four at a time. Exit status: 0 when every page came
# back, 3 when some did not (listed in failed.txt beside the manifest).
set -euo pipefail

lib=${DOCS_LIBRARY:-$HOME/.local/share/docs-library}
manifest=$lib/manifest.jsonl n=200 max_age=7
while (( $# )); do
  case $1 in
    -n) n=${2:?}; shift 2 ;;
    --max-age) max_age=${2:?}; shift 2 ;;
    --manifest) manifest=${2:?}; shift 2 ;;
    *) echo "docs-fetch: unknown argument '$1'" >&2; exit 2 ;;
  esac
done
[[ -r $manifest ]] || { echo "docs-fetch: no manifest at $manifest; run forge:docs-harvest first" >&2; exit 1; }
read_page=$(dirname "$(realpath "${BASH_SOURCE[0]}")")/../claude/skills/find-docs/read-page.sh

# A URL's file in the library: host/path.md, with a short hash for a query string.
target() {
  local url=$1 rest host path query
  rest=${url#*://}
  host=${rest%%/*}
  path=${rest#"$host"}; path=${path%%\?*}; path=${path#/}; path=${path%/}
  query=; [[ $url == *\?* ]] && query=__$(printf '%s' "${url#*\?}" | shasum | cut -c1-8)
  [[ -n $path ]] || path=index
  path=${path//[^A-Za-z0-9._\/-]/_}
  path=${path%.md}
  printf '%s/%s/%s%s.md' "$lib" "$host" "$path" "$query"
}

fetch_one() {
  local url=$1 uses=$2 last=$3 file tmp
  file=$(target "$url")
  if [[ -s $file ]] && [[ -z $(find "$file" -mtime +"$max_age" 2>/dev/null) ]]; then
    echo "fresh  $url"; return 0
  fi
  mkdir -p "$(dirname "$file")"
  tmp=$(mktemp "${TMPDIR:-/tmp}/docs-fetch.XXXXXX")
  if "$read_page" -o "$tmp" "$url" >/dev/null 2>"$tmp.err"; then
    {
      printf -- '---\nsource_url: "%s"\nfetched_at: "%s"\nuses: %s\nlast_used: "%s"\n---\n\n' \
        "$url" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$uses" "$last"
      cat "$tmp"
    } >"$file"
    echo "ok     $url"
  else
    echo "FAILED $url: $(tail -1 "$tmp.err")"
    printf '%s\t%s\n' "$url" "$(tail -1 "$tmp.err")" >>"$lib/failed.txt"
  fi
  rm -f "$tmp" "$tmp.err"
}

: >"$lib/failed.txt"
running=0
while IFS=$'\t' read -r url uses last; do
  fetch_one "$url" "$uses" "$last" &
  if (( ++running >= 4 )); then wait -n || true; (( running-- )); fi
done < <(jq -r 'select(.status=="kept" and .kind=="url") | [.key, .uses, .last_seen] | @tsv' "$manifest" | head -n "$n")
wait

failed=$(wc -l <"$lib/failed.txt" | tr -d ' ')
echo "docs-fetch: $(fd -e md . "$lib" | wc -l | tr -d ' ') pages in $lib, $failed failed this run"
(( failed == 0 )) || exit 3
