#!/usr/bin/env bash
# Public GitHub repositories, read-only: the source, issues, PRs, releases and
# commits of open-source projects, through gh and git.
#
#   github.sh clone  -o <dir>  <owner>/<repo> [<ref>]   shallow, blobless clone; prints <dir>
#   github.sh api    -o <file> [--raw] <path>           GET https://api.github.com/<path>
#                                                       --raw: a file or README's own bytes
#   github.sh search -o <file> issues|code|commits|repositories <query>
#
# Output goes to a file or directory, never the conversation: grep it after.
# The API calls go through `gh api`, so they carry gh's token: inside the
# agent sandbox GH_TOKEN is a placeholder that nono swaps for a fine-grained,
# public-read token; elsewhere it is your own gh login.
set -euo pipefail

die() { echo "github.sh: $*" >&2; exit 2; }

command -v gh >/dev/null || die "gh is not on PATH"

api_get() { # <path> <file> [<media type>]
  local accept=${3:-application/vnd.github+json}
  # gh prints GitHub's JSON reason (a 422 names the bad query) on stdout and
  # exits non-zero; send it to stderr and leave the output file out.
  if ! gh api -X GET -H "Accept: $accept" -H 'X-GitHub-Api-Version: 2022-11-28' \
    "$1" >"$2.part"; then
    [[ -s $2.part ]] && cat "$2.part" >&2
    rm -f "$2.part"
    die "GET $1 failed"
  fi
  mv "$2.part" "$2"
}

cmd=${1:-}
[[ ${2:-} == -o && -n ${3:-} ]] || die "usage: github.sh clone|api|search -o <out> ..."
out=$3
shift 3

case $cmd in
clone)
  repo=${1:?owner/repo}
  ref=${2:-}
  [[ $repo =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "not owner/repo: $repo"
  if [[ -d $out/.git ]]; then
    git -C "$out" fetch -q --depth 1 --filter=blob:none origin "${ref:-HEAD}"
    git -C "$out" checkout -q FETCH_HEAD
  else
    git clone -q --depth 1 --filter=blob:none ${ref:+--branch "$ref"} \
      "https://github.com/$repo.git" "$out"
  fi
  echo "$out"
  ;;
api)
  accept=
  if [[ ${1:-} == --raw ]]; then
    accept=application/vnd.github.raw
    shift
  fi
  path=${1:?path}
  [[ $path != *://* ]] || die "give the path after api.github.com/, not a URL"
  api_get "${path#/}" "$out" ${accept:+"$accept"}
  ;;
search)
  kind=${1:?issues|code|commits|repositories}
  query=${2:?query}
  [[ $kind =~ ^(issues|code|commits|repositories)$ ]] || die "search kind: $kind"
  # GitHub answers 422 to an issues search that names neither kind.
  if [[ $kind == issues && ! $query =~ (^|[[:space:]])(is|type):(issue|pr|pull-request)($|[[:space:]]) ]]; then
    die "search issues needs is:issue or is:pr in the query"
  fi
  q=$(jq -rn --arg q "$query" '$q|@uri')
  api_get "search/$kind?q=$q&per_page=50" "$out"
  ;;
*) die "unknown command: $cmd" ;;
esac
