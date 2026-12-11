#!/usr/bin/env python3
"""Generate the AWS half of the nono agent profile from aws/config.

Writes two committed files and one local one:

- nono/aws/config: the AWS config the sandbox sees (AWS_CONFIG_FILE). One
  profile per `-readonly` profile in aws/config, same name and region, with a
  placeholder access key and `nono_scope = readonly`. The placeholder keys are
  not credentials: nono's proxy reads the key ID from each request's signature
  and re-signs with the host profile it maps to.
- nono/profiles/liflig-aws.json: the `aws_auth` routes. One route per AWS
  service, region wildcard, each mapping every placeholder key to its host
  profile, with an endpoint policy that allows read operations only.
- ~/.local/share/nono-agent/aws-context.md, not tracked: what the agent can
  and cannot read, from the policy in aws/policies and the routes above.
  launch-agent's SessionStart hook hands it to sandboxed Claude sessions, which
  can read that folder (liflig-base.json).

Agents get read-only AWS: the host profiles are scoped by an STS scope-down policy,
and nono refuses any operation that is not a read before it is signed. Writes
are left to you, outside the sandbox.

Run after changing aws/config or aws/policies:  mise run nono:gen-aws
(uv run --with botocore python -I nono/tools/gen-aws.py; a newer botocore knows newer services.)
"""

import configparser
import fnmatch
import hashlib
import json
import pathlib
import re
import shlex
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
AWS_CONFIG = ROOT / "aws" / "config"
OUT_CONFIG = ROOT / "nono" / "aws" / "config"
OUT_PROFILE = ROOT / "nono" / "profiles" / "liflig-aws.json"
OUT_CONTEXT = pathlib.Path.home() / ".local" / "share" / "nono-agent" / "aws-context.md"
POLICY_DIR = ROOT / "aws" / "policies"
SCHEMA = "https://raw.githubusercontent.com/nolabs-ai/nono/refs/heads/main/crates/nono-cli/data/nono-profile.schema.json"

READ_OPERATIONS = ["Describe*", "List*", "Get*", "BatchGet*", "Search*", "Lookup*"]
POST_READ_OPERATIONS = ("Get", "List", "BatchGet")

# Everything else about a service (endpoint prefix, signing name, protocol, which
# operations read over POST, whether it has one global endpoint) comes from
# botocore's service models, for every service the policy allows.

# IAM service prefixes whose botocore service name differs.
BOTOCORE_NAMES = {"elasticloadbalancing": "elbv2", "states": "stepfunctions", "tag": "resourcegroupstaggingapi"}
# Protocols whose operation name nono reads from the request; for the REST
# protocols only GET and HEAD pass, and POST only to the read operations' paths.
OPERATION_PROTOCOLS = {"json", "query", "ec2", "smithy-rpc-v2-cbor"}
# Operations named like reads that are not: SDKs report X-Ray sampling
# statistics with GetSamplingTargets.
NOT_READS = {"GetSamplingTargets"}
# Unauthenticated GETs a service serves beside its API: Cognito's OIDC discovery
# and JWKS, which OAuth clients (MCP logins among them) read before a login. They
# carry no SigV4 header, so the proxy forwards them unsigned.
PUBLIC_GET_PATHS = {
    "cognito-idp": [
        "/*/.well-known/openid-configuration",
        "/*/.well-known/jwks.json",
        "/.well-known/openid-configuration/*",
        "/.well-known/oauth-authorization-server/*",
    ],
}

# Global endpoints the endpoint rules no longer return but tools still call.
EXTRA_GLOBAL_HOSTS = {"s3": "s3.amazonaws.com"}
GLOBAL_SIGNING_REGION = "us-east-1"

# Content the agents' policy withholds, in words an agent can act on. Each entry
# is either a Deny pattern in the policy or an action no Allow pattern grants;
# the policy carries only the Deny patterns it needs, to stay under STS's
# 2,048-character limit. The run stops when a Deny pattern is missing here or an
# entry that is not denied matches an Allow pattern, so the agent context can
# never describe an older policy.
WITHHELD = {
    "dynamodb:*Item*": "DynamoDB items",
    "dynamodb:Query": "DynamoDB items",
    "dynamodb:Scan": "DynamoDB items",
    "dynamodb:*Statement": "DynamoDB items",
    "ec2:DescribeInstanceAttribute": "EC2 user data, launch template contents and console output",
    "ec2:DescribeLaunchTemplateVersions": "EC2 user data, launch template contents and console output",
    "ec2:GetPasswordData": "EC2 user data, launch template contents and console output",
    "ec2:GetConsoleOutput": "EC2 user data, launch template contents and console output",
    "ec2:GetConsoleScreenshot": "EC2 user data, launch template contents and console output",
    "ecr:GetAuthorizationToken": "ECR registry logins and image layers",
    "ecr:GetDownloadUrlForLayer": "ECR registry logins and image layers",
    "ecs:DescribeTaskDefinition": "ECS task definitions, which hold container environments",
    "lambda:GetFunction": "Lambda function code and configuration, which hold environments",
    "lambda:GetFunctionConfiguration": "Lambda function code and configuration, which hold environments",
    "logs:Get*": "CloudWatch log events and Logs Insights queries",
    "logs:FilterLogEvents": "CloudWatch log events and Logs Insights queries",
    "logs:StartQuery": "CloudWatch log events and Logs Insights queries",
    "logs:StartLiveTail": "CloudWatch log events and Logs Insights queries",
    "rds:DownloadDBLogFilePortion": "RDS log files",
    "s3:GetObject*": "S3 object contents",
    "sqs:ReceiveMessage": "SQS messages",
    "ssm:GetParameter*": "SSM parameter values and Run Command output",
    "ssm:GetCommandInvocation": "SSM parameter values and Run Command output",
    "cloudformation:GetResource": "Cloud Control reads, which call the target service on your behalf",
    "cloudformation:ListResources": "Cloud Control reads, which call the target service on your behalf",
}

class Service:
    """One IAM service prefix: how nono routes and filters it."""

    def __init__(self, prefix, endpoint_prefix, signing_name, kind, post_paths, global_host):
        self.prefix = prefix
        self.endpoint_prefix = endpoint_prefix
        self.signing_name = signing_name
        self.kind = kind  # "operation", "rest" or "sts"
        self.post_paths = post_paths
        self.global_host = global_host


def glob_path(request_uri):
    """nono path glob for a botocore requestUri: {Key+} spans segments, {Key} one."""
    path = request_uri.split("?", 1)[0]
    return re.sub(r"\{[^}]+\+\}", "**", re.sub(r"\{[^}+]+\}", "*", path))


def load_services(prefixes, region):
    import botocore.session

    session = botocore.session.get_session()
    available = set(session.get_available_services())
    services = {}
    for prefix in prefixes:
        name = BOTOCORE_NAMES.get(prefix, prefix)
        if name not in available:
            raise SystemExit(f"the policy allows {prefix}, but botocore has no service {name}: "
                             f"map it in BOTOCORE_NAMES in {pathlib.Path(__file__).name}")
        client = session.create_client(name, region_name=region,
                                       aws_access_key_id="placeholder", aws_secret_access_key="placeholder")
        model = client.meta.service_model
        host = urllib.parse.urlparse(client.meta.endpoint_url).hostname
        global_host = host if region not in host.split(".") else None
        post_paths = []
        if prefix == "sts":
            kind = "sts"
        elif model.resolved_protocol in OPERATION_PROTOCOLS:
            kind = "operation"
        else:
            kind = "rest"
            writes = set()
            for op in model.operation_names:
                http = model.operation_model(op).http
                if http.get("method") != "POST":
                    continue
                if op.startswith(POST_READ_OPERATIONS) and op not in NOT_READS:
                    post_paths.append(glob_path(http["requestUri"]))
                else:
                    writes.add(glob_path(http["requestUri"]))
            # A read that shares its POST path with a write is left to IAM: the
            # proxy cannot tell the two apart.
            post_paths = [p for p in post_paths if p not in writes]
        services[prefix] = Service(prefix, model.endpoint_prefix, model.signing_name or model.endpoint_prefix,
                                   kind, sorted(set(post_paths)), global_host)
    return services


def nono_forwards(action, services):
    """Whether nono's proxy forwards a request for this IAM action on the CLI path."""
    prefix, operation = action.split(":", 1)
    service = services.get(prefix)
    if service is None:
        return False
    if service.kind == "sts":
        return operation == "GetCallerIdentity"
    if service.kind == "rest":
        return operation not in NOT_READS
    return any(operation.startswith(p.rstrip("*")) for p in READ_OPERATIONS)


def scoped_profile(parser, name):
    """(host profile, policy names) from a -readonly profile's credential_process."""
    argv = shlex.split(parser.get(f"profile {name}", "credential_process", fallback=""))
    if not argv or pathlib.Path(argv[0]).name != "aws-scoped-credentials":
        raise SystemExit(f"profile {name} does not use aws-scoped-credentials")
    pairs = list(zip(argv, argv[1:]))
    parent = next((v for k, v in pairs if k == "--profile"), None)
    policies = tuple(v for k, v in pairs if k == "--policy")
    if not parent or not policies:
        raise SystemExit(f"profile {name} names no --profile or --policy")
    return parent, policies


def grouped(actions):
    """'svc: a, b; svc2: c' for a list of svc:Op actions, services in first-seen order."""
    by_service = {}
    for action in actions:
        service, operation = action.split(":", 1)
        by_service.setdefault(service, []).append(operation)
    return "; ".join(f"{s} {', '.join(ops)}" for s, ops in by_service.items())


def profile_summary(profiles, parents):
    """One paragraph naming the profiles, or a list when they break the naming rule."""
    split = {}
    for name in profiles:
        base = name.removesuffix("-readonly")
        account, _, env = base.rpartition("-")
        if not account or parents[name] != f"{base}-developer":
            split = None
            break
        split[name] = (account, env)
    regions = sorted(set(profiles.values()))
    region = f"region {regions[0]}" if len(regions) == 1 else "regions vary per profile"
    if split is None:
        listed = ", ".join(f"{n} (outside: {parents[n]}, {profiles[n]})" for n in sorted(profiles))
        return f"Profiles: {listed}."
    order = ["build", "dev", "staging", "prod"]
    accounts = sorted({a for a, _ in split.values()})
    envs = sorted({e for _, e in split.values()}, key=lambda e: (order.index(e) if e in order else len(order), e))
    full = len(split) == len(accounts) * len(envs)
    shape = (f"`<account>-<env>-readonly`, account {' | '.join(accounts)}, env {' | '.join(envs)}" if full
             else ", ".join(f"`{n}`" for n in sorted(profiles)))
    return (f"Profiles: {shape}; {region}. Outside the sandbox the user has the same name "
            "ending in `-developer`.")


def could_overlap(a, b):
    """Whether two IAM action patterns can name the same action."""
    (sa, oa), (sb, ob) = a.split(":", 1), b.split(":", 1)
    if sa.lower() != sb.lower():
        return False
    return (fnmatch.fnmatchcase(oa.replace("*", "X"), ob)
            or fnmatch.fnmatchcase(ob.replace("*", "X"), oa))


def agent_context(profiles, parents, policy_name, policy, services):
    statements = policy["Statement"]
    allowed = [a for s in statements if s["Effect"] == "Allow" for a in s["Action"]]
    denied = [a for s in statements if s["Effect"] == "Deny" for a in s["Action"]]
    name = pathlib.Path(__file__).name
    missing = [a for a in denied if a not in WITHHELD]
    if missing:
        raise SystemExit(f"add WITHHELD entries in {name} for: {', '.join(missing)}")
    granted = [a for a in WITHHELD if a not in denied and any(could_overlap(a, p) for p in allowed)]
    if granted:
        raise SystemExit(f"the policy's Allow patterns grant WITHHELD entries in {name}; deny them: {', '.join(granted)}")
    withheld = {}
    for action in WITHHELD:
        withheld.setdefault(WITHHELD[action], []).append(action)
    cli_refused = [a for a in allowed if not nono_forwards(a, services)]
    example = "cnops-dev-readonly" if "cnops-dev-readonly" in profiles else sorted(profiles)[0]

    lines = [
        "# AWS in this sandbox",
        "",
        f"(Generated by nono/tools/gen-aws.py from aws/config and aws/policies/{policy_name}.json.)",
        "",
        "Read-only control-plane metadata: which resources exist, their configuration, status,",
        "tags and metrics. Content stored in or passing through them (see Withheld) and every",
        "write are out of reach.",
        "",
        profile_summary(profiles, parents)
        + " No default, AWS_PROFILE unset: pass `--profile` every time. Account follows the repo"
        " folder (~/CNOPS cnops, ~/CX cn-cx, ~/CN-TERMINAL cn-terminal); with no environment in"
        " the prompt, use dev and say so.",
        "",
        "Allowed by the IAM scope-down policy, all else denied: " + grouped(allowed) + ".",
        "",
        "Withheld, by an explicit Deny or because no allow pattern covers them:",
    ]
    lines += [f"- {meaning}: {grouped(actions)}" for meaning, actions in withheld.items()]
    proxy = (
        "The CLI and SDKs also pass nono's proxy, which forwards only operations named "
        + "/".join(p.rstrip("*") for p in READ_OPERATIONS) + "*, GET/HEAD for "
        + ", ".join(sorted(s.prefix for s in services.values() if s.kind == "rest" and not s.post_paths))
        + ", GET/HEAD and POST to the read operations' paths for "
        + ", ".join(sorted(s.prefix for s in services.values() if s.kind == "rest" and s.post_paths))
        + ", and sts GetCallerIdentity; anything else gets HTTP 403."
    )
    if cli_refused:
        proxy += " Allowed by the policy but refused there: " + ", ".join(cli_refused) + "."
    lines += [
        "",
        proxy,
        "",
        "More than a few calls, or a sweep to filter before answering: write a boto3 script to"
        " your scratchpad and run it with `uv run --with boto3 python <path>`, using"
        " `boto3.Session(profile_name=...)` and paginators. It passes the same proxy, so every"
        " call is checked and audited one operation at a time.",
        "",
        "Need content? Don't try a denied call (AccessDenied, a wasted round trip). Answer from"
        " metadata, then give the user the command to run in another pane outside the sandbox,"
        f" for example `aws logs tail <log-group> --since 1h --profile {parents[example]}`.",
        "",
        "`sts get-caller-identity` on a `-readonly` profile answers with the parent role"
        f" (`assumed-role/...`, the session of `{parents[example]}`): scoped credentials keep their"
        " parent's identity, so that ARN says nothing about whether the scope applies. If a"
        " withheld read seems to have worked, check that your own call produced the result,"
        " then make one denied call and quote its error: `AccessDenied` naming the session"
        " policy is IAM refusing it, a bare HTTP 403 is nono's proxy.",
        "",
    ]
    return "\n".join(lines)

def placeholder_key(profile):
    digest = hashlib.sha256(profile.encode()).hexdigest().upper()
    return "NONOPLACEHOLDER" + "".join(c for c in digest if c.isalnum())[:16]


def operation_policy(operations):
    rules = [{"method": m, "path": "/**", "operations": operations} for m in ("POST", "GET")]
    return {"default": {"decision": "deny"}, "allow": rules}


def rest_policy(post_paths=()):
    rules = [{"method": m, "path": "/**"} for m in ("GET", "HEAD")]
    rules += [{"method": "POST", "path": p} for p in post_paths]
    return {"default": {"decision": "deny"}, "allow": rules}


def main():
    parser = configparser.RawConfigParser(comment_prefixes=(";", "#"), strict=False)
    parser.read(AWS_CONFIG)
    profiles = {}
    parents = {}
    policy_sets = set()
    for section in parser.sections():
        if section.startswith("profile ") and section.endswith("-readonly"):
            name = section.removeprefix("profile ")
            profiles[name] = parser.get(section, "region", fallback="eu-west-1")
            parents[name], policies = scoped_profile(parser, name)
            policy_sets.add(policies)
    if not profiles:
        raise SystemExit(f"no -readonly profiles in {AWS_CONFIG}")
    if len(policy_sets) != 1 or len(next(iter(policy_sets))) != 1:
        raise SystemExit("the agent context describes one policy, but the -readonly profiles use "
                         + ", ".join("+".join(p) for p in sorted(policy_sets)))
    policy_name = next(iter(policy_sets))[0]
    if "/" in policy_name:
        raise SystemExit(f"the -readonly profiles name a policy by path ({policy_name}); name one in aws/policies")
    policy = json.loads((POLICY_DIR / f"{policy_name}.json").read_text())

    keys = {placeholder_key(name): name for name in sorted(profiles)}

    lines = [
        "; Generated by nono/tools/gen-aws.py from aws/config. Do not edit.",
        "; The AWS config agents see inside nono (AWS_CONFIG_FILE). The keys are",
        "; placeholders: nono's proxy maps each to the host profile of the same name",
        "; and re-signs the request, so no usable credential is in the sandbox.",
        "; S3 goes path-style: nono's host matcher takes one wildcard, so no route",
        "; can match a virtual-hosted bucket host (BUCKET.s3.REGION.amazonaws.com).",
        "",
    ]
    for key, name in keys.items():
        lines += [
            f"[profile {name}]",
            f"region = {profiles[name]}",
            f"aws_access_key_id = {key}",
            "aws_secret_access_key = nono-placeholder",
            "nono_scope = readonly",
            "s3 =",
            "    addressing_style = path",
            "",
        ]
    OUT_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    OUT_CONFIG.write_text("\n".join(lines))

    allowed = [a for s in policy["Statement"] if s["Effect"] == "Allow" for a in s["Action"]]
    prefixes = list(dict.fromkeys(a.split(":", 1)[0] for a in allowed))
    regions = sorted(set(profiles.values()))
    services = load_services(prefixes, regions[0])
    for prefix, service in services.items():
        if not any(nono_forwards(a, services) for a in allowed if a.split(":", 1)[0] == prefix):
            raise SystemExit(f"the policy allows {prefix}, but nono's proxy would refuse every one of its actions")

    aws_auth = {"profiles": keys}
    routes = {}
    for service in services.values():
        if service.kind == "sts":
            policy_rules = operation_policy(["GetCallerIdentity"])
        elif service.kind == "operation":
            policy_rules = operation_policy(READ_OPERATIONS)
        else:
            policy_rules = rest_policy(service.post_paths)
        public = [{"method": "GET", "path": p} for p in PUBLIC_GET_PATHS.get(service.prefix, [])]
        if public:
            policy_rules = {**policy_rules, "allow": policy_rules["allow"] + public}
        auth = {**aws_auth, "service": service.signing_name}
        name = "aws_" + re.sub(r"[.-]", "_", service.endpoint_prefix)
        if service.global_host:
            hosts = {name: (service.global_host, GLOBAL_SIGNING_REGION)}
        else:
            # The region wildcard works only on amazonaws.com; newer SDKs call
            # SERVICE.REGION.api.aws for some services, so each region gets its own.
            routes[name] = {
                "upstream": f"https://{service.endpoint_prefix}.*.amazonaws.com",
                "aws_auth": auth,
                "endpoint_policy": policy_rules,
            }
            hosts = {f"{name}_api_{region.replace('-', '_')}": (f"{service.endpoint_prefix}.{region}.api.aws", region)
                     for region in regions}
        if service.prefix in EXTRA_GLOBAL_HOSTS:
            hosts[f"{name}_global"] = (EXTRA_GLOBAL_HOSTS[service.prefix], GLOBAL_SIGNING_REGION)
        for route, (host, region) in hosts.items():
            routes[route] = {
                "upstream": f"https://{host}",
                "aws_auth": {**auth, "region": region},
                "endpoint_policy": policy_rules,
            }

    profile = {
        "$schema": SCHEMA,
        "meta": {
            "name": "liflig-aws",
            "description": "Generated by nono/tools/gen-aws.py: read-only AWS through nono's SigV4 re-signing",
        },
        "network": {
            "credentials": sorted(routes),
            "custom_credentials": routes,
        },
        "environment": {
            "deny_vars": [
                "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                "AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_VAULT*", "AWS_CONTAINER_*",
            ],
            "set_vars": {
                "AWS_CONFIG_FILE": "$HOME/.config/nono/aws/config",
                "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
                "AWS_REGION": "eu-west-1",
                "AWS_SDK_UA_APP_ID": "nono-agent",
            },
        },
    }
    OUT_PROFILE.write_text(json.dumps(profile, indent=2) + "\n")
    OUT_CONTEXT.parent.mkdir(parents=True, exist_ok=True)
    OUT_CONTEXT.write_text(agent_context(profiles, parents, policy_name, policy, services))
    print(f"{len(keys)} profiles, {len(routes)} routes -> {OUT_CONFIG.relative_to(ROOT)}, "
          f"{OUT_PROFILE.relative_to(ROOT)}, {OUT_CONTEXT}")


if __name__ == "__main__":
    main()
