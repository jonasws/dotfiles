#!/usr/bin/env python3
"""PreToolUse hook for Bash: auto-allow plain help and version queries.

Allows `tuios --help`, `git commit --help`, `rg --version` and chains of
them (`tuios --help; mise --help`), and the reference form
`tuios --skill tml` that prints a CLI's own usage guide. A bare `skill` word is
not one: in `rm skill` or `git commit skill` it is an argument. The rules are in
help_only.py. On a
match it prints an allow decision, otherwise nothing, so the normal
permission flow decides. Deny and ask rules, and other hooks returning ask or
deny (pane-control-guard), still win over this allow.

Commands in ASK_COMMANDS get an ask decision whenever no rule here allows
them. They stand in for a settings ask rule such as `Bash(twg:*)`, which
would also catch `twg --help` and outrank the allows here.

twg is split by form. Only its help reaches it without a prompt: the forms
twg's own docs give agents for command and skill discovery (twg_reference).
They are `twg help [<terms>...]`, `twg help describe <target>...` (commands,
namespaces and bundled skills such as `"skill:twg-jira"`), `twg help
discover-skills <intent>... [--skill <skill>]` and `twg help-map
[<namespace>...] [--all]`, each a single call with plain arguments and only
help's own options; `--help` and `-h` on any command path go through
help_only.py. Every other command line that runs twg gets ask, reads
included: they reach Atlassian data with the person's token.
These forms may start with the opt-in that twg's own docs tell agents to
add, `TWG_AGENT_DEFAULTS=1 twg ...` or `export TWG_AGENT_DEFAULTS=1; twg ...`
(the REPL's `.env()` form), or carry `--mode agent` right after `twg`; only that
variable with the value 1, and only that mode, are stripped.

atuin is split by form (atuin_decision): plain reads such as `atuin search
<query>` are allowed, and every other atuin call, `search --delete` among
them, gets ask. A settings rule cannot do this, since `Bash(atuin search *)`
also matches `atuin search --delete`.
A read may end in one `>` or `>>` to an absolute path that resolves inside
REDIRECT_ROOTS (the agents' scratchpads); any other redirect gets ask.

In bypassPermissions mode (the input's permission_mode) an ask is not
reliable: that mode may approve a hook's ask without showing it, while a hook's
deny is documented to hold. So there every ask turns into deny (in_bypass),
twg's included. Help, twg's help forms and atuin reads stay allowed.

It fails open for the allow: with no decision the call just goes through the
usual prompt. A command naming an ASK_COMMANDS entry or running atuin still
gets ask when the input cannot be parsed.

`python3 -I help-allow.py --self-test` checks the tables here and in
help_only.py.
"""

import importlib.util
import json
import os
import re
import shlex
import sys
import tempfile

ASK_COMMANDS = {"twg": "twg call beyond its help; it reads or changes Atlassian data with your token"}
# A word on its own, not part of a path (~/.config/twg/...) or a longer name.
ASK_RE = re.compile(r"(?<![\w./-])(" + "|".join(map(re.escape, ASK_COMMANDS)) + r")(?![\w./-])")


def load_help_only():
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "help_only.py")
    spec = importlib.util.spec_from_file_location("help_only", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# atuin forms that only read history, threads or the store.
ATUIN_READ = {
    ("search",), ("stats",), ("info",), ("history", "list"), ("history", "last"),
    ("output", "search"), ("threads", "list"), ("threads", "show"), ("threads", "search"),
    ("store", "status"), ("store", "verify"), ("kv", "get"), ("kv", "list"),
    ("scripts", "list"), ("scripts", "get"),
}
ATUIN_GROUPS = {"history", "output", "threads", "store", "kv", "scripts"}
# Programs an atuin or twg read may pipe into: none of them writes a file or runs one.
READ_SINKS = {"head", "tail", "wc", "jq"}
ATUIN_CMD_RE = re.compile(r"(^|[;&|(\n]\s*)(\S*/)?atuin\s")
DEVNULL_RE = re.compile(r"\s2>/dev/null(?=\s|\||$)")
OPERATOR_RE = re.compile(r"^[;&|<>()]+$")
ATUIN_ASK = "atuin call that may change or send history"
# A redirect may end an atuin read only into these: agents' scratch space, which
# nothing runs or loads. Matched after realpath, so `..` and symlinks cannot leave.
REDIRECT_ROOTS = ("~/.cache/agents/tmp", f"/private/tmp/claude-{os.getuid()}")
FD_REDIRECT_RE = re.compile(r"\d>")


def redirect_target_ok(path, roots=REDIRECT_ROOTS):
    """True when path is absolute and resolves inside one of roots."""
    if not path.startswith("/"):
        return False
    target = os.path.realpath(path)
    for root in roots:
        root = os.path.realpath(os.path.expanduser(root))
        if target.startswith(root + os.sep):
            return True
    return False


def _expands(command):
    """True when the shell would expand $ or a backtick outside single quotes."""
    quote = None
    for ch in command:
        if quote == "'":
            if ch == "'":
                quote = None
        elif ch in "$`":
            return True
        elif ch == quote:
            quote = None
        elif quote is None and ch in "'\"":
            quote = ch
    return False


def _tokens(command):
    lexer = shlex.shlex(DEVNULL_RE.sub("", command), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


TWG_TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 :_-]*$")
TWG_OPT_IN_RE = re.compile(
    r"^(?:export\s+TWG_AGENT_DEFAULTS=(?:1|'1'|\"1\")\s*;|TWG_AGENT_DEFAULTS=(?:1|'1'|\"1\"))\s+(?=twg(?:\s|$))")
TWG_MODE_RE = re.compile(r"^twg\s+--mode(?:\s+|=)agent(?=\s)")


# twg's help options, each with whether it takes a value, from `twg help describe
# "help describe" "help discover-skills" help-map`.
TWG_HELP_OPTS = {"--limit": True, "--namespace": True, "--refresh-cache": False, "--brief": False,
                 "--depth": True, "--include-globals": False, "--detail": True, "--skill": True,
                 "--all": False}


def twg_reference(command):
    """True for one call of twg's help forms (help, help describe, help discover-skills,
    help-map) with plain arguments and only help's own options."""
    if "\n" in command or _expands(command):
        return False
    try:
        tokens = _tokens(command)
    except ValueError:
        return False
    if tokens[:2] == ["twg", "help"]:
        args = tokens[2:]
    elif tokens[:2] == ["twg", "help-map"]:
        args = tokens[2:]
    else:
        return False
    expect_value = False
    for tok in args:
        if expect_value:
            expect_value = False
            if not TWG_TARGET_RE.match(tok):
                return False
        elif tok.startswith("-"):
            name, eq, value = tok.partition("=")
            if name not in TWG_HELP_OPTS or (eq and not (TWG_HELP_OPTS[name] and TWG_TARGET_RE.match(value))):
                return False
            expect_value = TWG_HELP_OPTS[name] and not eq
        elif not TWG_TARGET_RE.match(tok):
            return False
    return not expect_value


def _segments(tokens):
    """[(words, operator after them)] split at shell operators."""
    segments, current = [], []
    for tok in tokens:
        if OPERATOR_RE.match(tok):
            segments.append((current, tok))
            current = []
        else:
            current.append(tok)
    segments.append((current, None))
    return segments


def _read_pipeline(command, segments):
    """The first stage's words when the command is one call piped only into
    READ_SINKS, with at most a final redirect into REDIRECT_ROOTS; else None."""
    if "\n" in command or _expands(command):
        return None
    if len(segments) > 1 and segments[-2][1] in (">", ">>"):
        target = segments[-1][0]
        if len(target) != 1 or FD_REDIRECT_RE.search(DEVNULL_RE.sub("", command)) \
                or not redirect_target_ok(target[0]):
            return None
        segments = segments[:-2] + [(segments[-2][0], None)]
    if any(op not in (None, "|") for _, op in segments):
        return None
    if any(not seg or seg[0] not in READ_SINKS for seg, _ in segments[1:]):
        return None
    return segments[0][0]


def atuin_decision(command):
    """allow for a read-only atuin call, ask for any other atuin call, None otherwise."""
    try:
        tokens = _tokens(command)
    except ValueError:
        return "ask" if ATUIN_CMD_RE.search(command) else None
    segments = _segments(tokens)
    words = [seg[0] if seg else "" for seg, _ in segments]
    if not any(w == "atuin" or w.endswith("/atuin") for w in words):
        return None
    first = _read_pipeline(command, segments)
    if not first or first[0] != "atuin" or len(first) < 2:
        return "ask"
    if any(t.startswith("--del") for t in first):
        return "ask"
    form = tuple(first[1:3]) if first[1] in ATUIN_GROUPS else (first[1],)
    if form not in ATUIN_READ:
        return "ask"
    if form == ("search",) and any(t in ("-i", "--interactive") for t in first):
        return None
    return "allow"


BYPASS = "bypassPermissions"
BYPASS_RE = re.compile(r'"permission_mode"\s*:\s*"' + BYPASS + '"')


def in_bypass(decision, reason):
    """deny what would ask when the session bypasses permissions."""
    if decision == "ask":
        return "deny", f"{reason}: not available in bypass mode, which would approve it without asking"
    return decision, reason


def decide(help_only, command):
    bare = TWG_MODE_RE.sub("twg", TWG_OPT_IN_RE.sub("", command, count=1), count=1)
    if help_only.is_help_only(bare):
        return "allow", "help/version query only"
    if help_only.is_reference_query(bare):
        return "allow", "help or skill reference query only"
    if twg_reference(bare):
        return "allow", "twg help or command reference only"
    atuin = atuin_decision(command)
    if atuin == "allow":
        return "allow", "read-only atuin query"
    if atuin == "ask":
        return "ask", ATUIN_ASK
    match = ASK_RE.search(command)
    if match:
        return "ask", ASK_COMMANDS[match.group(1)]
    return None, None


def emit(decision, reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}))


ASK = [
    "cd x && twg jira space list", "twg --help; twg jira space list",
    "mise exec -- twg confluence page get 1", "twg jira space --help > out",
    "twg skill install x", "twg skill install", "twg --skill > out", "twg --skill; twg jira space list",
    "twg help describe jira > out", "twg help describe jira; twg jira space list",
    "twg help describe \"$(id)\"", "twg help describe x | sh", "cd x && twg help describe jira",
    "export TWG_AGENT_DEFAULTS=1; twg help describe jira; rm x", "TWG_AGENT_DEFAULTS=2 twg help describe jira",
    "PATH=/tmp TWG_AGENT_DEFAULTS=1 twg help describe jira", "export PATH=/tmp; twg help describe jira",
    "export TWG_AGENT_DEFAULTS=1; export PATH=/tmp; twg --help", "TWG_AGENT_DEFAULTS=\"$(id)\" twg --help",
    "twg --mode agent help describe jira; rm x",
    "twg artifacts file create x", "twg auth profile list", "twg login", "twg logout", "twg skills install",
    "twg jira workitem get X; rm y", "twg jira workitem get $(id)", "twg --profile x auth login",
    "twg -o json config set x", "twg jira workitem get X | sh", "twg jira workitem get X > out",
    "twg jira workitem get X &", "env twg jira workitem get X", "twg jira workitem get X | tee f",
    "TWG_AGENT_DEFAULTS=1 twg auth login",
    "twg jira workitem get CDS-1 -o json", "twg jira space list", "twg jira workitem create --summary x",
    "TWG_AGENT_DEFAULTS=1 twg confluence content get 123 --format md -o json | jq .title",
    "TWG_AGENT_DEFAULTS=1 twg jira space list", "export TWG_AGENT_DEFAULTS='1'; twg jira space list",
    "twg --mode agent jira space list", "twg jira workitem search --jql 'project = CDS' | head -5",
    "twg confluence search query 'text ~ x'", "twg capabilities --check-enabled memory.search.code",
    "twg help describe jira --format x", "twg help-map --profile x", "twg help discover-skills x --limit", "twg help describe 'jira; rm x'",
    "twg --mode user help describe jira",
    "twg helpx", "twg help-map; twg login",
]
ALLOW = ["twg --help", "twg -h", "twg jira space --help", "twg jira workitem create -h",
         "tuios --skill tml",
         "twg help describe bitbucket", "twg help describe \"jira workitem get\"",
         "twg help describe 'skill:twg-status-rollups'", "twg help describe jira workitem get",
         "export TWG_AGENT_DEFAULTS='1'; twg help describe \"jira workitem search\"",
         "export TWG_AGENT_DEFAULTS=1; twg help describe jira", "TWG_AGENT_DEFAULTS=1 twg help describe 'jira workitem get'",
         "TWG_AGENT_DEFAULTS=1 twg --help", "export TWG_AGENT_DEFAULTS=\"1\"; twg jira space --help",
         "twg --mode agent help describe \"jira workitem search\"",
         "twg --mode=agent --help", "TWG_AGENT_DEFAULTS=1 twg --mode agent help describe jira",
         
         
          
         "twg help describe --refresh-cache jira", 
         
         
         "twg help", "twg help confluence content get", "twg help jira workitem --limit 5 --brief",
         "twg help discover-skills \"snapshot token editing\"",
         "twg help discover-skills \"JQL sprint prioritization\" --skill twg-jira",
         "twg help-map", "twg help-map admin", "twg help-map --all", "TWG_AGENT_DEFAULTS=1 twg help-map",
         "twg help describe --detail full \"jira workitem get\"", "twg help describe --depth=3 jira"]
NONE = ["cat ~/.config/twg/consent.json", "ls ~/Library/Caches/twg", "rg twg-jira x", "echo hi",
        "rm skill", "git commit skill"]

ATUIN_ALLOW = [
    "atuin search --exit 0 --cwd . 'deploy'",
    "atuin search --author '$all-agent' --limit 20 tuios",
    "atuin search --print0 --format '{time}\\t{command}' x 2>/dev/null | head -20",
    "atuin threads list --style ndjson | jq -r '.title'",
    "atuin history list --cmd-only | tail -5", "atuin stats", "atuin threads show latest",
    "atuin output search ENOSPC", "atuin kv get foo", "atuin info", "atuin --help",
    "atuin threads show x --style ndjson > /private/tmp/claude-%d/p/s/scratchpad/t.ndjson" % os.getuid(),
    "atuin threads show x > '/tmp/claude-%d/p/s/scratchpad/t.ndjson'" % os.getuid(),
    "atuin search x 2>/dev/null | jq . >> ~/.cache/agents/tmp/1/scratchpad/f".replace("~", os.path.expanduser("~")),
]
ATUIN_ASK_CASES = [
    "atuin search foo --delete", "atuin search --delete-it-all", "atuin search -- --delete",
    "atuin history prune", "atuin history dedup", "atuin history start -- ls", "atuin store purge",
    "atuin kv set a b", "atuin threads import", "atuin resume", "atuin ai", "atuin sync", "atuin key",
    "atuin search x | sh", "atuin search x > out.txt", "atuin search x; rm y",
    "atuin search \"$(id)\"", "atuin search --author \"$USER\" x", "atuin search x | jq . | tee f",
    "atuin search x && atuin history dedup", "cd x && atuin search y", "atuin", "atuin search 'x",
    "atuin search x &",
    "atuin threads show x > pom.xml", "atuin threads show x > ~/.cache/agents/tmp/f",
    "atuin threads show x > /private/tmp/claude-%d/../evil" % os.getuid(),
    "atuin threads show x > /private/tmp/claude-%d" % os.getuid(),
    "atuin threads show x > /private/tmp/claude-%d/f > /etc/x" % os.getuid(),
    "atuin threads show x > /private/tmp/claude-%d/f | jq ." % os.getuid(),
    "atuin threads show x > /private/tmp/claude-%d/f extra" % os.getuid(),
    "atuin threads show x &> /private/tmp/claude-%d/f" % os.getuid(),
    "atuin threads show x >| /private/tmp/claude-%d/f" % os.getuid(),
    "atuin threads show x 2> /private/tmp/claude-%d/f" % os.getuid(),
    "atuin history prune > /private/tmp/claude-%d/f" % os.getuid(),
]
ATUIN_NONE = [
    "rg atuin ~/dotfiles", "cat ~/.atuin/config.toml", "ls ~/.local/share/atuin",
    "echo atuin", "atuin search -i deploy",
]


BYPASS_ALLOW = ["twg --help", "twg help describe \"jira workitem get\"", "rg --version", "atuin stats",
                "atuin search --exit 0 --cwd . 'deploy'"]
BYPASS_DENY = ["twg jira space list", "twg confluence content get 123 --format md",
               "TWG_AGENT_DEFAULTS=1 twg --mode agent confluence search query x",
               "twg jira workitem create --summary x", "twg login", "twg jira workitem get X; rm y",
               "atuin search --delete x"]
BYPASS_NONE = ["echo hi", "cat ~/.config/twg/consent.json"]


def self_test(help_only):
    expected = [(c, "allow") for c in ALLOW + ATUIN_ALLOW] + [(c, "ask") for c in ASK + ATUIN_ASK_CASES]
    expected += [(c, None) for c in NONE + ATUIN_NONE]
    bad = [(c, want) for c, want in expected if decide(help_only, c)[0] != want]
    bypass = [(c, "allow") for c in BYPASS_ALLOW] + [(c, "deny") for c in BYPASS_DENY]
    bypass += [(c, None) for c in BYPASS_NONE]
    bad += [(f"{c} (bypass)", want) for c, want in bypass if in_bypass(*decide(help_only, c))[0] != want]
    with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
        os.symlink(outside, os.path.join(root, "link"))
        for path, want in [(os.path.join(root, "f"), True), (os.path.join(root, "link", "f"), False)]:
            if redirect_target_ok(path, (root,)) != want:
                bad.append((path, want))
                print(f"FAIL help-allow: redirect to {path!r} should be {'allowed' if want else 'refused'}")
    for c, want in bad:
        print(f"FAIL help-allow: {c!r} should be {want}")
    print(f"help-allow: {len(ALLOW) + len(ATUIN_ALLOW)} allow, {len(ASK) + len(ATUIN_ASK_CASES)} ask, "
          f"{len(NONE) + len(ATUIN_NONE)} none, {len(bypass)} bypass: {len(bad)} failed")
    return len(bad)


def main():
    help_only = load_help_only()
    if "--self-test" in sys.argv:
        return 1 if help_only.self_test() + self_test(help_only) else 0
    raw = ""
    try:
        raw = sys.stdin.read()
        data = json.loads(raw)
        command = (data.get("tool_input") or {}).get("command") or ""
        if data.get("tool_name") == "Bash":
            decision, reason = decide(help_only, command)
            if data.get("permission_mode") == BYPASS:
                decision, reason = in_bypass(decision, reason)
            if decision:
                emit(decision, reason)
    except Exception:
        fallback = "deny" if BYPASS_RE.search(raw) else "ask"
        match = ASK_RE.search(raw)
        if match:
            emit(fallback, ASK_COMMANDS[match.group(1)])
        elif ATUIN_CMD_RE.search(raw):
            emit(fallback, ATUIN_ASK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
