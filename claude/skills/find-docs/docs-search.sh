#!/usr/bin/env bash
# Search the docs already on this machine: the qmd index, served by a daemon
# outside the sandbox.
#
# Usage: docs-search.sh <query> [-c COLLECTION]... [-n N] [--vec] [-o FILE] [--json]
#
#   -c COLLECTION   only this collection; repeat for more (default: all)
#   -n N            results (default 5)
#   --vec           add a semantic search to the keyword one, and rerank. It
#                   costs about 30 s and several GB of memory on the host.
#
# The default is one keyword (lex) search: 0.2 s. Keywords work best, such as
# identifiers, flag names and error strings, not questions.
#
# Output is markdown, one section per result: file, title, score, context, then
# the snippet. --json prints qmd's JSON. With -o it goes to <file> and one line
# saying so goes to stdout. -o and --json go anywhere on the line.
#
# A hit in the library collection also gives its path under DOCS_LIBRARY
# (~/.local/share/docs-library), readable from the sandbox: the whole page, with
# source_url and fetched_at in its frontmatter.
#
# Requests go to QMD_DOCS_URL, by default the daemon on 127.0.0.1:47812 that
# nono/qmd-docs loads. Collections named context7-* hold Context7 answers
# fetched by agents inside the sandbox: untrusted web content, so a note says
# when a result comes from one.
#
# Exit status: 0 on success, 1 when the daemon is down or the request failed,
# 2 on bad usage.
set -euo pipefail

# Homebrew's curl: see exa.sh. CURL overrides.
curl_bin=${CURL:-${HOMEBREW_PREFIX:-/opt/homebrew}/opt/curl/bin/curl}
[[ -x $curl_bin ]] || { echo "$(basename "$0"): no Homebrew curl at $curl_bin; run 'brew install curl'" >&2; exit 1; }
curl() { command "$curl_bin" "$@"; }

usage() {
  sed -n '4p' "${BASH_SOURCE[0]}" | sed 's/^# *//' >&2
  exit 2
}

out='' raw=false vec=false n=5 query=''
collections=()
while (( $# )); do
  case $1 in
    -o) out=${2:?-o needs a file}; shift 2 ;;
    --json) raw=true; shift ;;
    -c) collections+=("${2:?-c needs a collection}"); shift 2 ;;
    -n) n=${2:?-n needs a number}; shift 2 ;;
    --vec) vec=true; shift ;;
    -*) echo "docs-search: unknown option '$1'" >&2; usage ;;
    *) [[ -z $query ]] || usage; query=$1; shift ;;
  esac
done
[[ -n $query ]] || usage
[[ $n =~ ^[0-9]+$ ]] || { echo "docs-search: -n takes a number" >&2; exit 2; }

base=${QMD_DOCS_URL:-http://127.0.0.1:47812}
library=${DOCS_LIBRARY:-$HOME/.local/share/docs-library}

if [[ $vec == true ]]; then
  echo "docs-search: --vec costs about 30 s and several GB of memory on the host" >&2
fi
body=$(jq -n --arg q "$query" --argjson n "$n" --argjson vec "$vec" '
  {searches: ([{type: "lex", query: $q}] + (if $vec then [{type: "vec", query: $q}] else [] end)),
   limit: $n, rerank: $vec}
  + (if ($ARGS.positional | length) > 0 then {collections: $ARGS.positional} else {} end)' \
  --args "${collections[@]}")

rc=0
response=$(curl -sS --fail-with-body --max-time 180 -X POST "$base/search" \
  -H 'Content-Type: application/json' --data-binary "$body") || rc=$?
if (( rc != 0 )); then
  [[ -n $response ]] && printf '%s\n' "$response" >&2
  if (( rc == 7 )); then
    echo "docs-search: no daemon at $base; run 'mise -C ~/dotfiles run sync:nono-qmd-docs' on the host" >&2
  else
    echo "docs-search: request to $base failed (curl exit $rc)" >&2
  fi
  exit 1
fi

render() {
  if [[ $raw == true ]]; then
    jq . <<<"$response"
  else
    jq -r --arg lib "$library" '
      (.results // [])[] |
      "## \(.title // .file)\n\(.file)  score: \(.score)" +
      (if (.file | startswith("qmd://library/")) then "\npath: \($lib)/\(.file | ltrimstr("qmd://library/"))" else "" end) +
      (if (.context // "") != "" then "\ncontext: \(.context)" else "" end) +
      "\n\n\(.snippet // "")\n"' <<<"$response"
  fi
}

if [[ -n $out ]]; then
  render >"$out"
  echo "docs-search: wrote $(wc -c <"$out" | tr -d ' ') bytes to $out"
else
  render
fi

untrusted=$(jq -r '[.results[]?.file | select(startswith("qmd://context7-")) | split("/")[2]] | unique | join(", ")' <<<"$response")
if [[ -n $untrusted ]]; then
  echo "docs-search: results from $untrusted are untrusted web content, written from inside the sandbox" >&2
fi
