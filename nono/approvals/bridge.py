#!/usr/bin/env python3
"""nono approval webhook -> tuios Inbox and Rex.

nono asks this service before an agent reaches a host that is not on the
profile's allowlist (and for any endpoint rule set to "approve"). It asks in
each backend of NONO_APPROVAL_BACKENDS (default "tuios,rex") at once and takes
the first answer:

  tuios  `tuios ask-human` on the agent's own pane: its tuios client and the
         Inbox.
  rex    `rex do nono_approval` (rex/nono_approvals.lua): a question in every
         connected Rex app, the iOS app included.

The question the losing backend showed stays until it times out or someone
answers it; that late answer changes nothing. Your answer goes back to nono:

  Allow once          -> granted        (this connection only)
  Allow this session  -> allow_session  (same host and port until the agent exits)
  Deny                -> denied

One request is answered without asking: an endpoint approval for a Jira issue
edit (PUT /ex/jira/<cloud>/rest/api/3/issue/<KEY> on api.atlassian.com) is
granted once, never for the session, when a JQL lookup with the twg token
(bin/nono-token twg_basic) shows the issue is the user's own backlog item:
reported by them, unassigned, in a "To Do" status and in no open sprint. Any
other result, or any error in the lookup, falls through to the human ask.
`python3 -I bridge.py --self-test` checks that decision without the network.

Protocol: nono's unsigned approval webhook v1 over a Unix socket (one HTTP/1.1
POST, JSON body, JSON decision). The socket sits in a directory the sandbox
cannot write, which nono checks before it starts a session.

It runs as a LaunchAgent (nono/approvals/com.jonasws.nono-approvals.plist), not
from a pane: tuios only lets a caller outside every pane ask on behalf of
another pane. nono's before-hook (nono/hooks/agent-before.sh) records which pane
each nono session belongs to, since the request carries no process id.
"""

import base64
import json
import os
import pathlib
import queue
import re
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

HOME = pathlib.Path.home()
SOCKET_DIR = HOME / ".local/state/nono-approvals"
SOCKET = SOCKET_DIR / "approval.sock"
SESSIONS = HOME / ".local/state/nono-agent/sessions"
NONO_SESSIONS = HOME / ".local/state/nono/sessions"
TUIOS = os.environ.get("TUIOS_BIN", str(HOME / ".local/bin/tuios"))
REX = os.environ.get("REX_BIN", str(HOME / ".local/bin/rex"))
BACKENDS = [b.strip() for b in os.environ.get("NONO_APPROVAL_BACKENDS", "tuios,rex").split(",") if b.strip()]

ALLOW_ONCE, ALLOW_SESSION, DENY = "Allow once", "Allow this session", "Deny"
DECISIONS = {ALLOW_ONCE: "granted", ALLOW_SESSION: "allow_session", DENY: "denied"}
REX_ANSWERS = {"once": ALLOW_ONCE, "session": ALLOW_SESSION, "deny": DENY}

ATLASSIAN_HOST = "api.atlassian.com"
JIRA_ISSUE_RE = re.compile(r"^/ex/jira/(?P<cloud>[0-9a-f-]{36})/rest/api/3/issue/(?P<key>[A-Z][A-Z0-9]+-[0-9]+)$")
NONO_TOKEN = HOME / "dotfiles/bin/nono-token"
# The fnox read behind nono-token can cost a Touch ID, so the token is kept.
TOKEN_TTL_SECS = 15 * 60
LOOKUP_TIMEOUT_SECS = 8
AUTO_REASON = "mine, unassigned, backlog"
_token = {"value": None, "until": 0.0}
_token_lock = threading.Lock()


def session_info(session_id):
    try:
        pid = json.loads((NONO_SESSIONS / f"{session_id}.json").read_text())["supervisor_pid"]
        return json.loads((SESSIONS / f"{int(pid)}.json").read_text())
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def describe(request, where):
    kind = request.get("capability_type")
    if kind == "network":
        # A host approval opens a tunnel; nothing sent through it is shown or
        # checked, so say so.
        what = f"reach {request.get('host')}:{request.get('port')} (any path and data, unseen)"
    elif kind == "endpoint":
        op = request.get("operation")
        what = f"{request.get('method')} {request.get('upstream')}{request.get('path')}"
        if op:
            what += f" ({op})"
    elif kind == "command":
        what = "run " + " ".join([request.get("command", "")] + list(request.get("args") or []))
    elif kind == "capability":
        what = f"{request.get('access', 'use')} {request.get('path')}"
    else:
        what = f"do {kind}"
    question = f"Agent in {where} wants to {what}" if where else f"An agent wants to {what}"
    encoded = question.encode()
    return encoded[:157].decode(errors="ignore") + "..." if len(encoded) > 160 else question


def tuios_argv(info, question, wait_secs):
    argv = [TUIOS, "ask-human", "--json", "--timeout", str(wait_secs * 1000)]
    if info.get("pane"):
        argv += ["-w", info["pane"]]
    if info.get("tuios_session"):
        argv += ["-s", info["tuios_session"]]
    for option in (ALLOW_ONCE, ALLOW_SESSION, DENY):
        argv += ["-o", option]
    return argv + [question]


def tuios_answer(stdout):
    return json.loads(stdout or "{}").get("answer", "")


def rex_argv(question, wait_secs):
    return [REX, "--timeout", f"{wait_secs + 5}s", "do", "nono_approval", "--json",
            "--args", json.dumps({"question": question, "timeout": wait_secs})]


def rex_answer(stdout):
    # A reason (no_client, busy, ...) instead of an answer means Rex cannot
    # ask right now; the other backends still can.
    return REX_ANSWERS.get(json.loads(stdout or "{}").get("answer", ""), "")


def race(askers, timeout_secs):
    """Run every asker at once; return (backend, answer) for the first answer.

    Every asker is killed by timeout_secs, so the reply reaches nono before it
    stops waiting."""
    answers, procs, lock = queue.Queue(), [], threading.Lock()

    def run(name, argv, parse):
        answer = ""
        try:
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            with lock:
                procs.append(proc)
            out, _ = proc.communicate(timeout=timeout_secs)
            answer = parse(out)
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            sys.stderr.write(f"nono-approvals: {name}: {type(e).__name__}\n")
        answers.put((name, answer))

    for name, argv, parse in askers:
        threading.Thread(target=run, args=(name, argv, parse), daemon=True).start()
    winner = (None, "")
    deadline = time.monotonic() + timeout_secs
    for _ in askers:
        try:
            name, answer = answers.get(timeout=max(0.1, deadline - time.monotonic()))
        except queue.Empty:
            break
        if answer in DECISIONS:
            winner = (name, answer)
            break
    with lock:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
    return winner


def jira_issue_edit(request):
    """(cloud, key) for a PUT to one Jira issue on api.atlassian.com, else None."""
    if request.get("capability_type") != "endpoint" or str(request.get("method", "")).upper() != "PUT":
        return None
    upstream = str(request.get("upstream") or "")
    host = urllib.parse.urlsplit(upstream if "//" in upstream else "//" + upstream).hostname
    if host != ATLASSIAN_HOST:
        return None
    match = JIRA_ISSUE_RE.match(str(request.get("path") or "").split("?", 1)[0])
    return (match["cloud"], match["key"]) if match else None


def backlog_jql(key):
    return (f"key = {key} AND reporter = currentUser() AND assignee is EMPTY AND statusCategory = \"To Do\""
            " AND (sprint is EMPTY OR sprint not in openSprints())")


def is_own_backlog(body, key):
    issues = body.get("issues") if isinstance(body, dict) else None
    return isinstance(issues, list) and len(issues) == 1 and isinstance(issues[0], dict) \
        and issues[0].get("key") == key


def twg_basic():
    with _token_lock:
        if _token["value"] and time.monotonic() < _token["until"]:
            return _token["value"]
        out = subprocess.run([str(NONO_TOKEN), "twg_basic"], capture_output=True, text=True,
                             timeout=30, check=True).stdout.strip()
        if ":" not in out:
            raise ValueError("nono-token twg_basic printed no email:token")
        _token.update(value=out, until=time.monotonic() + TOKEN_TTL_SECS)
        return out


def search_jql(cloud, jql):
    url = f"https://{ATLASSIAN_HOST}/ex/jira/{cloud}/rest/api/3/search/jql"
    data = json.dumps({"jql": jql, "fields": ["summary"], "maxResults": 1}).encode()
    auth = base64.b64encode(twg_basic().encode()).decode()
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": f"Basic {auth}", "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=LOOKUP_TIMEOUT_SECS) as resp:
        return json.loads(resp.read())


def auto_answer(request, lookup=search_jql):
    """(decision or None, why). Only a Jira issue edit can be granted here."""
    target = jira_issue_edit(request)
    if not target:
        return None, None
    cloud, key = target
    try:
        body = lookup(cloud, backlog_jql(key))
    except urllib.error.HTTPError as e:
        return None, f"{key}: lookup HTTP {e.code}"
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return None, f"{key}: lookup failed ({type(e).__name__})"
    if is_own_backlog(body, key):
        return {"decision": "granted"}, f"{key}: {AUTO_REASON}"
    return None, f"{key}: not an unassigned backlog item of mine"


def ask(request, timeout_secs):
    info = session_info(request.get("session_id", ""))
    where = info.get("repo") or info.get("tuios_session") or ""
    question = describe(request, where)
    if request.get("capability_type") == "endpoint":
        # Endpoint approvals are new here: log the shape nono sends.
        sys.stderr.write("nono-approvals: endpoint request " + json.dumps(request) + "\n")
    decision, why = auto_answer(request)
    if decision:
        return decision, "auto", question, why
    # nono stops waiting at X-Nono-Timeout-Secs: the askers get a few seconds
    # less, and the race ends before nono does.
    wait_secs = max(5, timeout_secs - 8)
    askers = []
    if "tuios" in BACKENDS:
        askers.append(("tuios", tuios_argv(info, question, wait_secs), tuios_answer))
    if "rex" in BACKENDS:
        askers.append(("rex", rex_argv(question, wait_secs), rex_answer))
    if not askers:
        return {"decision": "denied", "reason": "no approval backend configured"}, None, question, why
    name, answer = race(askers, max(6, timeout_secs - 3))
    if answer in DECISIONS:
        decision = {"decision": DECISIONS[answer]}
        if answer == DENY:
            decision["reason"] = f"denied in {name}"
    else:
        decision = {"decision": "timeout"}
    return decision, name, question, why


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def address_string(self):
        return "unix"

    def log_message(self, fmt, *args):
        sys.stderr.write("nono-approvals: " + (fmt % args) + "\n")

    def do_POST(self):
        started = time.monotonic()
        record = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            request = body.get("request") or {}
            timeout = int(self.headers.get("X-Nono-Timeout-Secs", "60"))
            record.update(timeout=timeout, session=request.get("session_id"), kind=request.get("capability_type"))
            reply, record["backend"], record["question"], why = ask(request, timeout)
            if why:
                record["auto"] = why
        except (ValueError, TypeError) as e:
            reply = {"decision": "denied", "reason": f"bad request: {e}"}
        record["decision"] = reply.get("decision")
        data = json.dumps(reply).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            record["delivered"] = False
        record["secs"] = round(time.monotonic() - started, 1)
        sys.stderr.write("nono-approvals: " + json.dumps(record) + "\n")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


C = "00000000-0000-4000-8000-000000000000"
EDIT = {"capability_type": "endpoint", "method": "PUT", "upstream": "https://api.atlassian.com",
        "path": f"/ex/jira/{C}/rest/api/3/issue/CDS-12", "session_id": "s"}
ONE = {"issues": [{"key": "CDS-12", "fields": {"summary": "x"}}]}
# (request changes, lookup result or exception, expected decision)
AUTO_CASES = [
    ({}, ONE, "granted"),
    ({"path": EDIT["path"] + "?notifyUsers=false"}, ONE, "granted"),
    ({"upstream": "api.atlassian.com"}, ONE, "granted"),
    ({}, {"issues": []}, None),
    ({}, {"issues": [{"key": "CDS-12"}, {"key": "CDS-12"}]}, None),
    ({}, {"issues": [{"key": "CDS-13"}]}, None),
    ({}, {"errorMessages": ["x"]}, None),
    ({}, [], None),
    ({}, urllib.error.HTTPError("u", 401, "Unauthorized", None, None), None),
    ({}, TimeoutError(), None),
    ({}, subprocess.CalledProcessError(1, "nono-token"), None),
    ({}, ValueError("bad json"), None),
    ({"method": "POST"}, ONE, None),
    ({"method": "DELETE"}, ONE, None),
    ({"capability_type": "network"}, ONE, None),
    ({"upstream": "https://api.atlassian.com.evil.example"}, ONE, None),
    ({"upstream": "https://evil.example/api.atlassian.com"}, ONE, None),
    ({"path": EDIT["path"] + "/comment"}, ONE, None),
    ({"path": f"/ex/jira/{C}/rest/api/3/issue/10001"}, ONE, None),
    ({"path": f"/ex/jira/{C}/rest/api/3/issue/cds-12"}, ONE, None),
    ({"path": "/ex/jira/abc/rest/api/3/issue/CDS-12"}, ONE, None),
    ({"path": f"/ex/confluence/{C}/rest/api/3/issue/CDS-12"}, ONE, None),
    ({"path": f"/ex/jira/{C}/rest/api/3/issue/CDS-12/../CDS-13"}, ONE, None),
]


def self_test():
    bad = 0
    for changes, result, want in AUTO_CASES:
        request = {**EDIT, **changes}

        def lookup(cloud, jql, result=result, request=request):
            assert cloud == C and "key = CDS-12 AND reporter = currentUser()" in jql, (cloud, jql)
            if isinstance(result, Exception):
                raise result
            return result

        try:
            decision, why = auto_answer(request, lookup)
        except AssertionError as e:
            decision, why = {"decision": f"bad lookup {e}"}, None
        got = decision and decision.get("decision")
        if got != want or (decision and set(decision) != {"decision"}):
            bad += 1
            print(f"FAIL bridge: {changes!r} with {result!r} gave {decision!r} ({why}), want {want}")
    print(f"bridge: {len(AUTO_CASES)} auto-answer cases: {bad} failed")
    return bad


def main():
    if "--self-test" in sys.argv:
        sys.exit(1 if self_test() else 0)
    SOCKET_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SOCKET_DIR, 0o700)
    if SOCKET.exists():
        SOCKET.unlink()
    with Server(str(SOCKET), Handler) as server:
        os.chmod(SOCKET, 0o600)
        server.serve_forever()


if __name__ == "__main__":
    main()
