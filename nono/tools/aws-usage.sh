#!/usr/bin/env bash
# Reports which AWS operations sandboxed agents ran through nono's proxy, from
# nono's local audit logs, against the agents' scope-down policy
# (aws/policies/readonly.json): what was called and how it went, what nono or
# IAM refused, and which allowed services went unused, with the characters each
# would free in the policy. Run by an agent from time to time to decide what
# the 2,048-character policy should hold.
#
#   nono/tools/aws-usage.sh [DAYS]     # default 30
#
# Outcomes: ok (2xx/3xx); an HTTP 4xx or 5xx from AWS, as it is (IAM's
# AccessDenied is 403 on Query and REST APIs but 400 on JSON ones, alike a
# validation error, so a 4xx on an allowed operation needs a look); proxy-denied
# (nono's endpoint_policy refused it). REST services without an operation name
# show as METHOD and path.
set -euo pipefail

days="${1:-30}"
case "$days" in ''|*[!0-9]*) echo "usage: $0 [DAYS]" >&2; exit 2 ;; esac
here="$(cd "$(dirname "$0")" && pwd)"
policy="$here/../../aws/policies/readonly.json"
since_ms=$(( ($(date +%s) - days * 86400) * 1000 ))

dirs=()
for d in "${XDG_STATE_HOME:-$HOME/.local/state}/nono/audit" "$HOME/.nono/audit"; do
  [ -d "$d" ] && dirs+=("$d")
done
[ "${#dirs[@]}" -gt 0 ] || { echo "no nono audit directory found" >&2; exit 1; }

# One record per AWS request. nono logs the endpoint-policy decision (with the
# operation name) and the upstream response (with the status) as separate
# events, and concurrent requests interleave, so operations queue per route and
# each response takes the oldest one waiting on its route.
records() {
  fd -t f -0 -g audit-events.ndjson --changed-within "${days}d" "${dirs[@]}" \
    | xargs -0 jq -nc --argjson since "$since_ms" '
      foreach (inputs | select(.event.type == "network") | .event.event
               | select((.route_id // "") | startswith("aws_"))
               | select((.timestamp_unix_ms // 0) >= $since)) as $n
        ({q: {}, emit: null};
         $n.route_id as $r
         | if $n.endpoint_operation then
           if $n.endpoint_policy_action == "deny" then
             .emit = {route: $r, op: $n.endpoint_operation, outcome: "proxy-denied"}
           else
             .q[$r] = ((.q[$r] // []) + [$n.endpoint_operation]) | .emit = null
           end
         elif $n.status then
           ((.q[$r] // [])[0]) as $op
           | .q[$r] = ((.q[$r] // [])[1:])
           | .emit = {route: $r,
                      op: ($op // "\($n.method) \(($n.path // "") | split("/")[0:3] | join("/"))"),
                      outcome: (if $n.status < 400 then "ok" else ($n.status | tostring) end)}
         elif $n.decision == "deny" then
           .emit = {route: $n.route_id, op: ($n.method // "?"), outcome: "proxy-denied"}
         else .emit = null end;
         .emit // empty)'
}

records | jq -rs --slurpfile policy "$policy" --arg days "$days" '
  def iam_prefix: sub("^aws_"; "")
    | {"monitoring": "cloudwatch", "api_ecr": "ecr", "tagging": "tag"}[.] // gsub("_"; "-");
  def table($rows): "| Service | Operation | Outcome | Calls |", "|---|---|---|---|",
    ($rows[] | "| \(.svc) | \(.op) | \(.outcome) | \(.n) |");

  (map(. + {svc: (.route | iam_prefix)})
   | group_by([.svc, .op, .outcome])
   | map(.[0] + {n: length})
   | sort_by(.svc, -.n)) as $rows
  | ([$policy[0].Statement[] | select(.Effect == "Allow") | .Action[]]) as $allow
  | ($allow | map(split(":")[0]) | unique) as $allowed
  | ($rows | map(.svc) | unique) as $used
  | "# AWS calls from nono sandboxes, last \($days) days",
    "",
    "\($rows | map(.n) | add // 0) requests, \($rows | map(select(.outcome == "ok") | .n) | add // 0) ok.",
    "",
    "## Failed or refused",
    "",
    (($rows | map(select(.outcome != "ok"))) as $bad
     | if ($bad | length) == 0 then "None." else table($bad) end),
    "",
    "## Allowed and used",
    "",
    table($rows | map(select(.outcome == "ok"))),
    "",
    "## Allowed by the policy, never called",
    "",
    "| Service | Policy entries | Characters freed |",
    "|---|---|---|",
    (($allowed - $used)[] as $s
     | ($allow | map(select(startswith($s + ":")))) as $acts
     | "| \($s) | \($acts | join(", ")) | \($acts | map(length + 3) | add) |"),
    "",
    "Policy size: \($policy[0] | tojson | length) of 2048 characters."'
