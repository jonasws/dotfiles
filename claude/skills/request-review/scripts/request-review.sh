#!/usr/bin/env bash
# Opens a PR and posts one review of line comments that steer its reviewers,
# or brings an open PR up to date after a force-push.
#
# Usage:
#   request-review.sh open   <dir> [--dry-run] [--draft] [--push] [--reviewer LOGIN]... [--repo O/R] [--base B] [--head H]
#   request-review.sh update <dir> [--dry-run] [--repo O/R] [--base B] [--head H]
#
# <dir> holds:
#   body.md        first line "# <PR title>", the rest is the PR description
#   comments.json  {"body": "<review summary>",
#                   "comments": [{"path": "...", "anchor": "<text on the line>",
#                                 "nth": 1, "body": "..."}]}
#                  "nth" is optional: which occurrence of the anchor, default 1.
#
# Comments are anchored by text at HEAD, not by line number, so the same
# comments.json survives edits and rebases. Every anchor must resolve to a line
# inside the diff against the base, or the script stops before touching GitHub.
#
# open    pushes (with --push), opens the PR or reuses the open one, then posts
#         the review unless one with this script's marker is already there.
# update  replaces title and description, resolves your own unresolved threads
#         that GitHub marks outdated, and reposts those whose text is still in
#         comments.json on their current lines.
# --dry-run resolves every anchor and prints what would be sent; it makes no
#         GitHub call, so it runs inside the agent sandbox.
# --head  owner:branch for a PR from a fork; defaults to the current branch.
# --reviewer  requests a review from a user or org/team, after the line
#         comments are posted so they are there when the request arrives.
#         Repeat it or separate logins with commas.
set -euo pipefail

MARKER='<!-- request-review -->'

die() { echo "request-review: $*" >&2; exit 1; }

mode="${1:-}" dir="${2:-}"
[[ "$mode" == open || "$mode" == update ]] || die "first argument is open or update"
[[ -d "$dir" ]] || die "no such directory: $dir"
shift 2

dry_run=false draft=() push=false repo="" base="" head="" reviewers=()
while (($#)); do
  case "$1" in
    --dry-run) dry_run=true ;;
    --draft) draft=(--draft) ;;
    --push) push=true ;;
    --repo) repo="$2"; shift ;;
    --base) base="$2"; shift ;;
    --head) head="$2"; shift ;;
    --reviewer) IFS=, read -ra more <<<"$2"; reviewers+=("${more[@]}"); shift ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

dir="$(cd "$dir" && pwd)"
body_file="$dir/body.md" spec="$dir/comments.json"
[[ -f "$body_file" ]] || die "missing $body_file"
[[ -f "$spec" ]] || die "missing $spec"
jq -e '.comments | type == "array"' "$spec" >/dev/null || die "$spec has no comments array"

cd "$(git rev-parse --show-toplevel)"
branch="$(git branch --show-current)"
[[ -n "$branch" ]] || die "detached HEAD: check out the feature branch"
[[ -z "$(git status --porcelain --untracked-files=no)" ]] ||
  die "uncommitted changes: comments are anchored to HEAD, commit or stash first"
head="${head:-$branch}"

if [[ -z "$base" ]]; then
  base="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null || true)"
  base="${base#origin/}"
  [[ -n "$base" ]] || die "origin/HEAD unset: pass --base or run git remote set-head origin --auto"
fi
[[ "$branch" != "$base" ]] || die "on $base itself: check out the feature branch"

base_ref="origin/$base"
git rev-parse --verify --quiet "$base_ref" >/dev/null || base_ref="$base"
merge_base="$(git merge-base "$base_ref" HEAD)"
sha="$(git rev-parse HEAD)"

title="$(head -n1 "$body_file" | sed -E 's/^#+[[:space:]]*//')"
[[ -n "$title" ]] || die "first line of body.md must be the title"
body="$(tail -n +2 "$body_file" | sed '/./,$!d')"

# Line number at HEAD of occurrence <nth> of <anchor> in <path>.
line_of() {
  git show "HEAD:$1" 2>/dev/null | grep -nF -- "$2" | sed -n "${3}p" | cut -d: -f1 || true
}

# Whether <line> of <path> at HEAD falls in a hunk of the PR diff: GitHub only
# accepts review comments on those lines.
in_diff() {
  local path="$1" line="$2" start len
  while read -r start len; do
    ((line >= start && line < start + len)) && return 0
  done < <(git diff --unified=3 "$merge_base" HEAD -- "$path" |
    sed -nE 's/^@@ -[0-9,]+ \+([0-9]+)(,([0-9]+))? @@.*/\1 \3/p' |
    awk '{ print $1, ($2 == "" ? 1 : $2) }')
  return 1
}

resolved="[]" problems=0
count="$(jq '.comments | length' "$spec")"
for ((i = 0; i < count; i++)); do
  c="$(jq -c ".comments[$i]" "$spec")"
  path="$(jq -r .path <<<"$c")" anchor="$(jq -r .anchor <<<"$c")" nth="$(jq -r '.nth // 1' <<<"$c")"
  line="$(line_of "$path" "$anchor" "$nth")"
  if [[ -z "$line" ]]; then
    echo "anchor not found: $path: $anchor" >&2; problems=$((problems + 1)); continue
  fi
  if ! in_diff "$path" "$line"; then
    echo "outside the diff: $path:$line: $anchor" >&2; problems=$((problems + 1)); continue
  fi
  resolved="$(jq --argjson c "$c" --argjson line "$line" \
    '. + [{path: $c.path, line: $line, side: "RIGHT", body: $c.body}]' <<<"$resolved")"
done
((problems == 0)) || die "$problems comment(s) could not be placed; fix comments.json"

review="$(jq --arg sha "$sha" --arg marker "$MARKER" --argjson comments "$resolved" \
  '{commit_id: $sha, event: "COMMENT", body: ("\(.body // "")\n\n" + $marker), comments: $comments}' "$spec")"

echo "Mode:   $mode"
echo "Title:  $title"
echo "Head:   $head at ${sha:0:9}, base $base (merge base ${merge_base:0:9})"
echo "Review: $count comments"
jq -r '.comments[] | "  \(.path):\(.line)  \(.body | gsub("\n"; " ") | .[0:80])"' <<<"$review"
((${#reviewers[@]} == 0)) || echo "Reviewers: ${reviewers[*]}"

if $dry_run; then
  echo "Dry run: no push, no GitHub call."
  exit 0
fi

repo="${repo:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"

# The open PR from $head, matching the fork owner when $head is owner:branch.
pr_number() {
  local owner="" name="$head"
  [[ "$head" == *:* ]] && owner="${head%%:*}" name="${head#*:}"
  gh pr list -R "$repo" --head "$name" --state open --json number,headRepositoryOwner \
    -q "map(select(\"$owner\" == \"\" or .headRepositoryOwner.login == \"$owner\")) | .[0].number // empty"
}

if [[ "$mode" == open ]]; then
  if $push; then
    git push -u origin "$branch"
  fi
  remote_sha="$(git ls-remote origin "refs/heads/$branch" | cut -f1)"
  [[ "$remote_sha" == "$sha" ]] ||
    die "origin/$branch is at ${remote_sha:-nothing}, not HEAD ${sha:0:9}: push first (or pass --push)"

  number="$(pr_number)"
  if [[ -n "$number" ]]; then
    echo "Using open PR #$number"
  else
    url="$(gh pr create -R "$repo" --base "$base" --head "$head" --title "$title" --body "$body" "${draft[@]}")"
    number="${url##*/}"
    echo "Opened $url"
  fi

  if gh api "repos/$repo/pulls/$number/reviews" --paginate -q '.[].body' | grep -qF "$MARKER"; then
    echo "Review already posted on #$number; run update to refresh it."
  else
    gh api -X POST "repos/$repo/pulls/$number/reviews" --input - --jq .html_url <<<"$review"
  fi

  if ((${#reviewers[@]} > 0)); then
    gh pr edit "$number" -R "$repo" --add-reviewer "$(IFS=,; echo "${reviewers[*]}")" >/dev/null
    echo "Requested review from ${reviewers[*]}"
  fi
  exit 0
fi

number="$(pr_number)"
[[ -n "$number" ]] || die "no open PR for $head on $repo"
pr_sha="$(gh pr view "$number" -R "$repo" --json headRefOid -q .headRefOid)"
[[ "$pr_sha" == "$sha" ]] || die "PR #$number is at ${pr_sha:0:9}, HEAD is ${sha:0:9}: push first"

me="$(gh api user -q .login)"
# shellcheck disable=SC2016 # GraphQL variables, not shell
outdated="$(gh api graphql -F owner="${repo%/*}" -F name="${repo#*/}" -F number="$number" -f query='
  query($owner: String!, $name: String!, $number: Int!) {
    repository(owner: $owner, name: $name) {
      pullRequest(number: $number) {
        reviewThreads(first: 100) {
          nodes { id isResolved isOutdated comments(first: 1) { nodes { author { login } path body } } }
        }
      }
    }
  }' --jq "[.data.repository.pullRequest.reviewThreads.nodes[]
           | select((.isResolved | not) and .isOutdated)
           | .comments.nodes[0] as \$c | select(\$c.author.login == \"$me\")
           | {id, path: \$c.path, body: \$c.body}]")"

repost="$(jq --argjson outdated "$outdated" \
  '.comments |= map(select(.body as $b | $outdated | any(.body == $b)))' <<<"$review")"

echo "Outdated threads of yours: $(jq length <<<"$outdated"), reposted on current lines: $(jq '.comments | length' <<<"$repost")"
jq -r '.[] | "  \(.path): \(.body | gsub("\n"; " ") | .[0:70])"' <<<"$outdated"

gh pr edit "$number" -R "$repo" --title "$title" --body "$body"
for id in $(jq -r '.[].id' <<<"$outdated"); do
  # shellcheck disable=SC2016
  gh api graphql -f id="$id" -f query='
    mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }' >/dev/null
done
if (($(jq '.comments | length' <<<"$repost") > 0)); then
  gh api -X POST "repos/$repo/pulls/$number/reviews" --input - --jq .html_url <<<"$repost"
fi
