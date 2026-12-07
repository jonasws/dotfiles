#!/usr/bin/env bash
# Query Context7 through its ctx7 CLI, behind a disk cache shared by every
# agent on the machine.
#
# Usage: context7.sh search|libs|context|upgrade <name>=<value>...
#
#   context7.sh search 'query=How do I write a server filter in http4k?' library=http4k language=Kotlin
#   context7.sh libs libraryName=http4k 'query=server filters'
#   context7.sh context libraryId=/http4k/api 'query=How do I write a server filter?' version=6.0.0.0
#   context7.sh upgrade libraryId=/vercel/next.js from=14 to=15
#
# Parameters: search takes query, library (up to four), version, language;
# libs takes libraryName and query; context takes libraryId, query, version,
# language; upgrade takes libraryId, from, to and page. search and context also
# take type=json for the raw answer. Context7 serves the version asked for or
# the closest one and reports which; that is printed above the snippets.
#
# search and context print markdown (library, source URL, description, code)
# rendered from ctx7's JSON. `libs` prints the top five candidates as TSV: id,
# title, totalSnippets, trustScore, benchmarkScore, up to five indexed
# versions, lastUpdateDate, state.
#
# ctx7 reads CONTEXT7_API_KEY itself; without one it runs keyless, at a lower
# rate limit. ctx7 comes from mise (CTX7 overrides the path).
#
# Answers are cached on disk, keyed by subcommand and parameters in any order.
# The lifetime comes from the answer, not the request, and is stored in
# <key>.meta next to the entry:
#   90 days  pinned: ctx7 reported a served version, or every source URL
#            points at a tag or commit rather than a moving branch
#   30 days  context and upgrade, otherwise
#    7 days  search and libs, otherwise
# CONTEXT7_CACHE_HOURS=0 skips the cache read and stores the fresh answer; any
# other value replaces the stored lifetime. Errors and empty answers are never
# cached. When Context7 is unreachable or rate-limited, an expired answer is
# served instead, with a note on stderr.
#
# Each `context` answer is also written as markdown under docs/<libraryId>/,
# with the library, query, served version, lifetime and fetch time in
# frontmatter, for the `forge:docs-index` task to index with qmd.
set -euo pipefail

usage='usage: context7.sh search|libs|context|upgrade <name>=<value>...'
kind=${1:-}
case $kind in
  search|libs|context|upgrade) ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
shift

ctx7=${CTX7:-$(command -v ctx7 || true)}
[[ -n $ctx7 ]] || ctx7=$HOME/.local/share/mise/shims/ctx7
[[ -x $ctx7 ]] || { echo "context7: no ctx7 at $ctx7; run 'mise install' for ctx7" >&2; exit 1; }

declare -A p=()
libraries=()
for arg in "$@"; do
  [[ $arg == *=* ]] || { echo "context7: '$arg' is not <name>=<value>; $usage" >&2; exit 2; }
  name=${arg%%=*}
  value=${arg#*=}
  case "$kind:$name" in
    search:query|search:version|search:language|search:type) p[$name]=$value ;;
    search:library) libraries+=("$value") ;;
    libs:libraryName|libs:query) p[$name]=$value ;;
    context:libraryId|context:query|context:version|context:language|context:type) p[$name]=$value ;;
    upgrade:libraryId|upgrade:from|upgrade:to|upgrade:page) p[$name]=$value ;;
    *) echo "context7: '$name' is not a parameter of $kind; $usage" >&2; exit 2 ;;
  esac
done
(( ${#libraries[@]} <= 4 )) || { echo "context7: search takes at most four library= hints" >&2; exit 2; }

require() {
  local n
  for n in "$@"; do
    [[ -n ${p[$n]:-} ]] || { echo "context7: $kind needs $n=...; $usage" >&2; exit 2; }
  done
}
case $kind in
  search) require query; call=(search "${p[query]}") ;;
  libs) require libraryName; call=(library "${p[libraryName]}"); [[ -z ${p[query]:-} ]] || call+=("${p[query]}") ;;
  context) require libraryId query; call=(docs "${p[libraryId]}" "${p[query]}") ;;
  upgrade) require libraryId from; call=(get-upgrade-guide "${p[libraryId]}" "${p[from]}"); [[ -z ${p[to]:-} ]] || call+=("${p[to]}") ;;
esac
for lib in "${libraries[@]}"; do call+=(--library "$lib"); done
case $kind in
  search) [[ -z ${p[version]:-} ]] || call+=(--library-version "${p[version]}") ;;
  context) [[ -z ${p[version]:-} ]] || call+=(--tag "${p[version]}") ;;
  upgrade) [[ -z ${p[page]:-} ]] || call+=(--page "${p[page]}") ;;
esac
[[ -z ${p[language]:-} ]] || call+=(--language "${p[language]}")
call+=(--json)

override_hours=${CONTEXT7_CACHE_HOURS:-}
[[ -z $override_hours || $override_hours =~ ^[0-9]+$ ]] || { echo "context7: CONTEXT7_CACHE_HOURS must be whole hours" >&2; exit 2; }
cache_dir=${XDG_CACHE_HOME:-$HOME/.cache}/context7

digest() {
  if command -v sha256sum >/dev/null; then sha256sum; else shasum -a 256; fi | cut -c1-32
}
# type= only changes the rendering, so it stays out of the key; the prefix
# keeps entries apart from ones the REST-based script wrote.
key=$({ echo "ctx7 $kind"; for a in "$@"; do [[ $a == type=* ]] || printf '%s\n' "$a"; done | LC_ALL=C sort; } | digest)
cached=$cache_dir/$key.json
meta=$cache_dir/$key.meta

# Snippets as markdown: the served version first, then each snippet with its
# source URL.
# shellcheck disable=SC2016
render_jq='
def served: (.version // empty) | if .libraries then .libraries[] else . end;
def code: (.codeSnippets // [])[]
  | "### \(.codeTitle)\n"
    + (if .libraryId then "\nLibrary: \(.libraryId)" else "" end)
    + "\nSource: \(.codeId)\n\n\(.codeDescription // "")\n\n"
    + ([.codeList[]? | "```\(.language)\n\(.code)\n```"] | join("\n\n"));
def info: (.infoSnippets // [])[]
  | "### \(if (.breadcrumb // "") == "" then .pageId else .breadcrumb end)\n"
    + (if .libraryId then "\nLibrary: \(.libraryId)" else "" end)
    + "\nSource: \(.pageId)\n\n\(.content)";
([served | "Version: requested \(.requested // "latest"), served \(.served // "unknown") (\(.status // "unknown")) for \(.libraryId // "")"] | join("\n"))
  as $head
| (if $head == "" then "" else $head + "\n\n" end)
  + ([code, info] | join("\n\n--------------------------------\n\n"))
'

emit() {
  case $kind in
    libs)
      jq -r '.[:5][] | [.id, .title, .totalSnippets, .trustScore, .benchmarkScore, ((.versions // [])[:5] | join(",")), .lastUpdateDate, .state] | @tsv' "$1" ;;
    upgrade)
      jq -r '.guide // .content // .markdown // . | if type == "string" then . else tojson end' "$1" ;;
    *)
      if [[ ${p[type]:-} == json ]]; then cat "$1"; else jq -r "$render_jq" "$1"; fi ;;
  esac
}

# Prints the lifetime in days chosen from the answer in $1.
lifetime_days() {
  local pinned
  pinned=$(jq -r '
    def urls: if has("codeSnippets") or has("infoSnippets")
      then [(.codeSnippets // [])[].codeId, (.infoSnippets // [])[].pageId]
      else [.. | strings | select(test("^https://github\\.com/"))] end
      | map(select(type == "string"));
    def moving: ["main", "master", "HEAD", "develop", "trunk", "canary", "next"];
    def pinned_url: capture("^https://github\\.com/[^/]+/[^/]+/blob/(?<ref>[^/]+)/")
      | (.ref | IN(moving[]) | not);
    if type == "object" and (.version != null) and (.version | type == "object")
         and ((.version.served // (.version.libraries // [])[0].served) != null)
    then true
    elif type == "object" then (urls | length > 0 and all(.[]; try pinned_url catch false))
    else false end' "$1")
  if [[ $pinned == true ]]; then echo 90
  elif [[ $kind == search || $kind == libs ]]; then echo 7
  else echo 30; fi
}

is_empty() {
  jq -e '
    if type == "array" then length == 0
    elif type == "object" and (has("codeSnippets") or has("infoSnippets"))
      then ((.codeSnippets // []) | length) + ((.infoSnippets // []) | length) == 0
    else false end' "$1" >/dev/null
}

if [[ $override_hours != 0 && -s $cached ]]; then
  if [[ -n $override_hours ]]; then
    minutes=$((override_hours * 60))
  else
    days=$(jq -r '.ttl_days // empty' "$meta" 2>/dev/null || true)
    minutes=$(( ${days:-0} * 1440 ))
  fi
  if (( minutes > 0 )) && [[ -n $(find "$cached" -mmin "-$minutes") ]]; then
    emit "$cached"
    exit 0
  fi
fi

errfile=$(mktemp)
trap 'rm -f "$errfile"' EXIT
rc=0
out=$("$ctx7" "${call[@]}" 2>"$errfile") || rc=$?
err=$(<"$errfile")

body=$out
valid=0
if [[ -n $out ]] && jq -e . >/dev/null 2>&1 <<<"$out"; then valid=1; fi
# ctx7 reports some failures as JSON with an error field, with exit 1.
if (( rc == 0 && valid )) && jq -e 'type == "object" and has("error")' >/dev/null <<<"$out"; then rc=1; fi
if (( rc == 0 && ! valid )); then rc=1; fi

if (( rc == 0 )); then
  tmp=$(mktemp)
  printf '%s\n' "$body" >"$tmp"
  if is_empty "$tmp"; then
    [[ -z $err ]] || printf '%s\n' "$err" >&2
    echo "context7: empty answer; not cached" >&2
    emit "$tmp"
    rm -f "$tmp"
    exit 0
  fi
  days=$(lifetime_days "$tmp")
  mkdir -p "$cache_dir"
  mv "$tmp" "$cached.part"
  mv "$cached.part" "$cached"
  served=$(jq -r 'if type == "object" then [(.version // empty) | if .libraries then .libraries[] else . end | .served // empty][0] // empty else empty end' "$cached")
  jq -n --argjson ttl "$days" --arg served "$served" --arg fetched "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '{ttl_days: $ttl, served: $served, fetched: $fetched}' >"$meta.part"
  mv "$meta.part" "$meta"
  if [[ $kind == context ]]; then
    {
      echo '---'
      echo 'source: context7'
      printf 'library: %s\n' "$(jq -n --arg v "${p[libraryId]}" '$v')"
      printf 'query: %s\n' "$(jq -n --arg v "${p[query]}" '$v')"
      [[ -z $served ]] || printf 'version: %s\n' "$(jq -n --arg v "$served" '$v')"
      printf 'ttl_days: %s\n' "$days"
      printf 'fetched: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
      echo '---'
      echo
      printf '# %s\n\n' "${p[query]}"
      jq -r "$render_jq" "$cached"
    } >"$cache_dir/docs.part.$$" && {
      dir=$cache_dir/docs/$(printf '%s' "${p[libraryId]#/}" | tr -c 'A-Za-z0-9._/-' '_')
      mkdir -p "$dir"
      mv "$cache_dir/docs.part.$$" "$dir/$key.md"
    } || echo "context7: could not write the markdown copy for qmd" >&2
  fi
  [[ -z $err ]] || printf '%s\n' "$err" >&2
  emit "$cached"
  exit 0
fi

reason=$out
[[ -z $err ]] || reason=${reason:+$reason$'\n'}$err
if [[ -s $cached ]] && grep -Eqi '429|rate.?limit|quota|too many|5[0-9][0-9]|timed? ?out|fetch failed|ENOTFOUND|ECONN|EAI_AGAIN|network|unreachable' <<<"$reason"; then
  echo "context7: request failed; this answer is from an expired cache entry" >&2
  emit "$cached"
  exit 0
fi

printf '%s\n' "$reason"
if grep -Eqi '429|rate.?limit|quota' <<<"$reason"; then
  echo "context7: rate-limited" >&2
fi
exit 1
