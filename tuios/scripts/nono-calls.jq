# Summarises a nono audit log (audit-events.ndjson, read with -s) for the
# Calls surface (nono-calls.tml). $now is the time in ms, for the timeline.
#
# A call is one CONNECT through nono's proxy, or one answered request on a
# route where nono injects the credential (connect_intercept logs the auth
# check and the policy match too; those are left out). Every refusal counts.

# Hosts by what they are to an agent. The first match wins.
def services: [
  ["^api\\.anthropic\\.com$", "Claude API"],
  ["^nexus\\.common-services\\.vydev\\.io$", "Maven (Nexus)"],
  ["^repo\\.maven\\.apache\\.org$", "Maven Central"],
  ["^maven\\.pkg\\.github\\.com$", "GitHub Packages"],
  ["^github\\.com$", "GitHub (git)"],
  ["^api\\.github\\.com$", "GitHub API"],
  ["githubusercontent\\.com$", "GitHub raw"],
  ["^aws-mcp\\..*\\.api\\.aws$", "AWS MCP"],
  ["^knowledge-mcp\\..*\\.api\\.aws$", "AWS docs (MCP)"],
  ["^sts\\..*amazonaws\\.com$", "AWS STS"],
  ["amazonaws\\.com$", "AWS API"],
  ["^ruteplan-mcp\\.", "ruteplan MCP"],
  ["^journey", "journey MCP"],
  ["^(api|teamwork-graph)\\.atlassian\\.com$", "Atlassian (twg)"],
  ["\\.atlassian\\.net$", "Jira / Confluence"],
  ["^as\\.atlassian\\.com$", "Atlassian analytics"],
  ["datadoghq\\.com$", "Datadog telemetry"],
  ["^(api\\.)?exa\\.ai$", "Exa"],
  ["^context7\\.com$", "Context7"],
  ["superlogical\\.com$", "Rex docs"],
  ["^(pypi\\.org|files\\.pythonhosted\\.org)$", "PyPI"],
  ["^proxy\\.golang\\.org$", "Go modules"],
  ["registry\\.npmjs\\.org$", "npm"],
  ["^mise\\.jdx\\.dev$", "mise"],
  ["huggingface\\.co$", "Hugging Face"],
  ["^design\\.vy\\.no$", "Vy design system"]
];
def service($h): first(services[] as [$re, $name] | select($h | test($re)) | $name) // $h;

# Dependency downloads: one summary line, left out of the services table,
# Recent and the timeline. A refused download stays a call of its own.
def packages: ["Maven (Nexus)", "Maven Central", "GitHub Packages", "PyPI", "Go modules", "npm", "mise"];
def folded: (.service as $s | packages | index($s)) != null and (.decision | test("deny|denied") | not);
def clock: . / 1000 | floor | strflocaltime("%H:%M:%S");
def refused: .decision | test("deny|denied");

[.[] | .event | select(.type == "network") | .event
 | select(refused or .mode == "connect" or .status != null)
 | . + {service: service(.target // "?")}
 | . + (if folded then {registry: .service, service: "Packages"} else {} end)] as $ev
| [$ev[] | select(.service != "Packages")] as $talk
| ($now / 60000 | floor) as $min
| {
    services: ($talk | group_by(.service) | map({
        service: .[0].service,
        host: (map(.target) | unique | join(" ")),
        calls: length,
        refused: (map(select(refused)) | length),
        last: (map(.timestamp_unix_ms) | max | clock),
        via: (map(.route_id // empty) | unique | join(" "))
      }) | sort_by(-.calls)),
    packages: ([$ev[] | select(.service == "Packages")]
      | {calls: length, registries: (map(.registry) | unique | join(", "))}),
    recent: ($talk | sort_by(-.timestamp_unix_ms) | .[:60] | map({
        time: (.timestamp_unix_ms | clock),
        service,
        what: (if (.method // "CONNECT") != "CONNECT" then "\(.method) \((.path // "") | .[0:70])" else "connect" end),
        result: (if .decision == "allow" then ((.status // "ok") | tostring)
                 elif .decision == "approve_granted" then "approved"
                 elif .decision == "approve_denied" then "refused by you"
                 else "denied: \(.reason // .denial_category // "")" end)
      })),
    refused: ($ev | map(select(refused)) | sort_by(-.timestamp_unix_ms) | map({
        time: (.timestamp_unix_ms | clock),
        service,
        host: .target,
        reason: (.reason // .denial_category // .decision)
      })),
    approved: ($ev | map(select(.decision == "approve_granted")) | length),
    calls: ($ev | length),
    timeline: ([range(29; -1; -1)] | map(($min - .) as $m
      | [$talk[] | select((.timestamp_unix_ms / 60000 | floor) == $m)] | length))
  }
| . + {service_count: (.services | length), refused_count: (.refused | length),
       timeline_total: (.timeline | add // 0)}
