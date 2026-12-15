#!/usr/bin/env python3
"""nono approval webhook -> tuios Inbox and Rex.

nono asks this service before an agent reaches a host that is not on the
profile's allowlist (and for any endpoint rule set to "approve"). It asks in
each backend of NONO_APPROVAL_BACKENDS (default "tuios,rex") at once and takes
the first answer:

  tuios  `tuios ask-human --no-wait` on the agent's own pane (its tuios client
         and the Inbox), then a wait on the question's request_id.
  rex    `rex do nono_approval` (rex/nono_approvals.lua): a question in every
         connected Rex app, the iOS app included.

Your answer goes back to nono:

  Allow once          -> granted        (this connection only)
  Allow this session  -> allow_session  (same host and port until the agent exits)
  Deny                -> denied
  Deny this session   -> deny_session   (same host and port until the agent exits)

An endpoint request asked by a credential route's own policy (credential_route
== route_id) offers only Allow once and Deny: nono treats a session answer
there as a once-only one.

One question per pane. tuios closes a pane's open question ("superseded") when
the pane asks another, so requests from one pane (or one nono session, when it
has no pane) wait in turn. A waiting request keeps its own deadline, from
X-Nono-Timeout-Secs, and answers "timeout" without asking when it runs out in
the queue. When the request ahead was answered for the session (allow_session
or deny_session), a waiting request with the same scope gets that answer
without asking: network (session, host, port); endpoint (session, route_id,
upstream, credential_route, rule_label, operation). A once-only answer is never
reused.

The losing question is closed. When Rex answers first, the race times out, or
the tuios leg ends any other way without an answer, the bridge dismisses its
own tuios question, so it leaves the Inbox and no late answer is mailed to the
agent's pane. Dismissing takes the person's nonce: the bridge holds one
connection to the tuios daemon socket with attach-presence, and uses that nonce
for dismiss-attention on items whose request_id it created itself, nothing
else. The connection is opened on first use and again after it drops. A
failed presence or dismiss is logged and never changes the decision. The Rex
question of a losing leg stays until it times out; a late answer there changes
nothing.

Each request logs one JSON record to stderr (bridge.log, prefixed
"nono-approvals: ") with nono's request_id, rule_label and reason, the
decision, queued_secs, reused, and legs: the outcome of each backend, an answer
or one of no_client, busy, cancelled, timeout, unsupported, failed (Rex's
reasons), superseded, dismissed, error.

One request is answered without asking: an endpoint approval for a Jira issue
edit (PUT /ex/jira/<cloud>/rest/api/3/issue/<KEY> on api.atlassian.com) is
granted once, never for the session, when a JQL lookup with the twg token
(bin/nono-token twg_basic) shows the issue is the user's own backlog item:
reported by them, unassigned, in a "To Do" status and in no open sprint. Any
other result, or any error in the lookup, falls through to the human ask.
`python3 -I bridge.py --self-test` checks that decision and the queueing,
reuse and race above with fake askers, without the network or tuios.

Protocol: nono's unsigned approval webhook v1 over a Unix socket (one HTTP/1.1
POST, JSON body, JSON decision). The socket sits in a directory the sandbox
cannot write, which nono checks before it starts a session.

It runs as a LaunchAgent (nono/approvals/com.jonasws.nono-approvals.plist), not
from a pane: tuios only lets a caller outside every pane ask on behalf of
another pane, or hold a presence. nono's before-hook (nono/hooks/agent-before.sh)
records which pane each nono session belongs to, since the request carries no
process id.
"""

import base64
import json
import os
import pathlib
import queue
import re
import socket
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

ALLOW_ONCE, ALLOW_SESSION, DENY, DENY_SESSION = "Allow once", "Allow this session", "Deny", "Deny this session"
DECISIONS = {ALLOW_ONCE: "granted", ALLOW_SESSION: "allow_session", DENY: "denied", DENY_SESSION: "deny_session"}
SESSION_DECISIONS = {"allow_session", "deny_session"}
REX_IDS = {ALLOW_ONCE: "once", ALLOW_SESSION: "session", DENY: "deny", DENY_SESSION: "deny_session"}
REX_ANSWERS = {rex_id: label for label, rex_id in REX_IDS.items()}
REX_REASONS = {"no_client", "busy", "cancelled", "timeout", "unsupported", "failed"}
TUIOS_ENDED = {"dismissed", "superseded"}

# nono stops waiting at X-Nono-Timeout-Secs. The race ends RACE_MARGIN_SECS
# before that, the askers give up ASKER_MARGIN_SECS before the race, and a
# request still queued with less than MIN_ASK_SECS left is not asked at all.
RACE_MARGIN_SECS = 3.0
ASKER_MARGIN_SECS = 5.0
MIN_ASK_SECS = 5.0
# How long a losing leg gets to report how it ended before the reply goes out.
LEG_GRACE_SECS = 1.5
QUICK_SECS = 10
SESSION_ANSWERS_MAX = 1024

ATLASSIAN_HOST = "api.atlassian.com"
JIRA_ISSUE_RE = re.compile(r"^/ex/jira/(?P<cloud>[0-9a-f-]{36})/rest/api/3/issue/(?P<key>[A-Z][A-Z0-9]+-[0-9]+)$")
NONO_TOKEN = HOME / "dotfiles/bin/nono-token"
# The fnox read behind nono-token can cost a Touch ID, so the token is kept.
TOKEN_TTL_SECS = 15 * 60
LOOKUP_TIMEOUT_SECS = 8
AUTO_REASON = "mine, unassigned, backlog"
_token = {"value": None, "until": 0.0}
_token_lock = threading.Lock()


def warn(text):
    sys.stderr.write(f"nono-approvals: {text}\n")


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


def offered(request):
    """The answers this request may get, in the order they are shown."""
    if request.get("capability_type") == "endpoint" and request.get("credential_route") \
            and request.get("credential_route") == request.get("route_id"):
        return [ALLOW_ONCE, DENY]
    return [ALLOW_ONCE, ALLOW_SESSION, DENY, DENY_SESSION]


def answer_key(request):
    """The scope a session answer covers in nono, or None when there is none."""
    sid = request.get("session_id")
    kind = request.get("capability_type")
    if kind == "network":
        return ("network", sid, request.get("host"), request.get("port"))
    if kind == "endpoint" and offered(request)[-1] == DENY_SESSION:
        return ("endpoint", sid, request.get("route_id"), request.get("upstream"),
                request.get("credential_route"), request.get("rule_label"), request.get("operation"))
    return None


def pane_key(request, info):
    if info.get("pane"):
        return ("pane", info.get("tuios_session"), info["pane"])
    return ("session", request.get("session_id"))


class Stop:
    """Tells the legs of a race to end, and why: cancelled (another leg won) or timeout."""

    def __init__(self):
        self.event = threading.Event()
        self.reason = None

    def set(self, reason):
        if self.reason is None:
            self.reason = reason
        self.event.set()

    def is_set(self):
        return self.event.is_set()


def wait_or_stop(proc, stop, limit_secs):
    """proc's stdout, or None when stop was set or limit_secs passed (proc is killed)."""
    until = time.monotonic() + limit_secs
    while True:
        try:
            out, _ = proc.communicate(timeout=0.2)
            return out
        except subprocess.TimeoutExpired:
            if stop.is_set() or time.monotonic() >= until:
                proc.kill()
                proc.communicate()
                return None


class InboxError(Exception):
    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code


def tuios_socket():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return os.path.join(runtime, "tuios", "tuios.sock")
    run_user = f"/run/user/{os.getuid()}/tuios/tuios.sock"
    if sys.platform != "darwin" and os.path.exists(run_user):
        return run_user
    return f"/tmp/tuios-{os.getuid()}/tuios.sock"


class TuiosInbox:
    """One connection to the tuios daemon holding the person's presence nonce.

    The nonce is used for nothing but dismiss-attention on ask items whose
    request_id this bridge created (track)."""

    def __init__(self, path=None):
        self.path = path or tuios_socket()
        self._lock = threading.Lock()
        self._mine = set()
        self._file = None
        self._sock = None
        self._nonce = None
        self._seq = 0

    def track(self, request_id):
        with self._lock:
            self._mine.add(request_id)

    def forget(self, request_id):
        with self._lock:
            self._mine.discard(request_id)

    def _open(self):
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(QUICK_SECS)
        self._sock.connect(self.path)
        self._file = self._sock.makefile("rwb")
        self._nonce = self._send("attach-presence", {})["human_nonce"]

    def _close(self):
        for closable in (self._file, self._sock):
            try:
                if closable:
                    closable.close()
            except OSError:
                pass
        self._file = self._sock = self._nonce = None

    def _send(self, verb, params):
        self._seq += 1
        line = json.dumps({"id": self._seq, "verb": verb, "params": params}) + "\n"
        self._file.write(line.encode())
        self._file.flush()
        raw = self._file.readline()
        if not raw:
            raise ConnectionError("tuios closed the connection")
        reply = json.loads(raw)
        if "error" in reply:
            error = reply["error"] or {}
            raise InboxError(error.get("code", "error"), error.get("message", ""))
        return reply.get("result") or {}

    def _call(self, verb, params, nonce=False):
        for attempt in (1, 2):
            try:
                if self._file is None:
                    self._open()
                return self._send(verb, {**params, "human_nonce": self._nonce} if nonce else params)
            except InboxError as e:
                # A presence the daemon no longer knows (a daemon restart, say)
                # is refused as not_human: take a new one once.
                if e.code != "not_human" or attempt == 2:
                    raise
                self._close()
            except (OSError, ValueError, KeyError, TypeError):
                self._close()
                if attempt == 2:
                    raise
        raise ConnectionError("unreachable")

    def dismiss(self, request_id):
        """Close our own ask item for request_id. False when it was not ours or not open."""
        with self._lock:
            if request_id not in self._mine:
                return False
            items = self._call("list-attention", {"kinds": ["ask"], "host": "local"}).get("items") or []
            ids = [it.get("id") for it in items if it.get("request_id") == request_id and not it.get("host")]
            if not ids:
                return False
            self._call("dismiss-attention", {"id": ids[0]}, nonce=True)
            return True


_inbox = TuiosInbox()


def tuios_ask_argv(info, question, options):
    argv = [TUIOS, "ask-human", "--no-wait", "--json"]
    if info.get("pane"):
        argv += ["-w", info["pane"]]
    if info.get("tuios_session"):
        argv += ["-s", info["tuios_session"]]
    for option in options:
        argv += ["-o", option]
    return argv + [question]


def tuios_wait_argv(request_id, wait_secs):
    return [TUIOS, "ask-human", "--request-id", request_id, "--json", "--timeout", str(int(wait_secs * 1000))]


def tuios_outcome(stdout, options):
    """An answer label, or how the question ended without one."""
    reply = json.loads(stdout or "{}")
    status = reply.get("status")
    if status == "answered":
        return reply.get("answer") if reply.get("answer") in options else "error"
    if status == "pending":
        return "timeout"
    if status in TUIOS_ENDED:
        return status
    return "failed"


def tuios_leg(info, inbox=None):
    inbox = inbox or _inbox

    def leg(question, options, wait_secs, stop):
        started = subprocess.run(tuios_ask_argv(info, question, options), capture_output=True, text=True,
                                 timeout=QUICK_SECS)
        request_id = json.loads(started.stdout or "{}").get("request_id")
        if not request_id:
            warn(f"tuios: ask-human gave no request_id (exit {started.returncode})")
            return "error"
        inbox.track(request_id)
        outcome = "error"
        try:
            proc = subprocess.Popen(tuios_wait_argv(request_id, wait_secs), stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True)
            out = wait_or_stop(proc, stop, wait_secs + ASKER_MARGIN_SECS)
            outcome = stop.reason or "timeout" if out is None else tuios_outcome(out, options)
            return outcome
        finally:
            if outcome not in options and outcome not in TUIOS_ENDED:
                try:
                    inbox.dismiss(request_id)
                except (OSError, ValueError, KeyError, TypeError, InboxError) as e:
                    warn(f"tuios: dismiss {request_id}: {type(e).__name__}: {e}")
            inbox.forget(request_id)

    return leg


def rex_argv(question, options, wait_secs):
    args = {"question": question, "timeout": max(1, int(wait_secs)), "options": [REX_IDS[o] for o in options]}
    return [REX, "--timeout", f"{int(wait_secs) + 5}s", "do", "nono_approval", "--json", "--args", json.dumps(args)]


def rex_outcome(stdout, options):
    # A reason (no_client, busy, ...) instead of an answer means Rex cannot
    # ask right now; the other backends still can.
    reply = json.loads(stdout or "{}")
    answer = REX_ANSWERS.get(reply.get("answer") or "")
    if answer in options:
        return answer
    reason = reply.get("reason")
    return reason if reason in REX_REASONS else "failed"


def rex_leg(question, options, wait_secs, stop):
    proc = subprocess.Popen(rex_argv(question, options, wait_secs), stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    out = wait_or_stop(proc, stop, wait_secs + ASKER_MARGIN_SECS)
    return stop.reason or "timeout" if out is None else rex_outcome(out, options)


def default_askers(info):
    askers = []
    if "tuios" in BACKENDS:
        askers.append(("tuios", tuios_leg(info)))
    if "rex" in BACKENDS:
        askers.append(("rex", rex_leg))
    return askers


def race(askers, question, options, wait_secs, timeout_secs):
    """Run every asker at once; return ((backend, answer), legs) for the first answer.

    An asker is fn(question, options, wait_secs, stop) and returns an answer
    from options or the reason it has none. The others are stopped when one
    answers or timeout_secs passes, and legs maps each backend to its outcome."""
    results, stop = queue.Queue(), Stop()

    def run(name, fn):
        try:
            outcome = fn(question, options, wait_secs, stop)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
            warn(f"{name}: {type(e).__name__}: {e}")
            outcome = "error"
        results.put((name, outcome or "error"))

    for name, fn in askers:
        threading.Thread(target=run, args=(name, fn), daemon=True).start()
    winner, legs = (None, ""), {}
    deadline = time.monotonic() + timeout_secs
    while len(legs) < len(askers):
        try:
            name, outcome = results.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            break
        legs[name] = DECISIONS.get(outcome, outcome) if outcome in options else outcome
        if outcome in options:
            winner = (name, outcome)
            break
    stop.set("cancelled" if winner[0] else "timeout")
    grace = time.monotonic() + LEG_GRACE_SECS
    while len(legs) < len(askers):
        try:
            name, outcome = results.get(timeout=max(0.0, grace - time.monotonic()))
        except queue.Empty:
            break
        legs[name] = outcome if outcome not in options else DECISIONS[outcome]
    for name, _ in askers:
        legs.setdefault(name, stop.reason)
    return winner, legs


class SessionAnswers:
    """Session answers given while other requests waited, for those to reuse."""

    def __init__(self):
        self._lock = threading.Lock()
        self._seq = 0
        self._entries = {}

    def mark(self):
        with self._lock:
            return self._seq

    def put(self, key, decision, backend):
        with self._lock:
            self._seq += 1
            self._entries.pop(key, None)
            self._entries[key] = (self._seq, dict(decision), backend)
            while len(self._entries) > SESSION_ANSWERS_MAX:
                self._entries.pop(next(iter(self._entries)))

    def since(self, key, mark):
        """(decision, backend) given for key after mark, else None."""
        with self._lock:
            entry = self._entries.get(key) if key else None
            return (dict(entry[1]), entry[2]) if entry and entry[0] > mark else None


_answers = SessionAnswers()
_panes, _panes_lock = {}, threading.Lock()


def pane_lock(key):
    with _panes_lock:
        return _panes.setdefault(key, threading.Lock())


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


def ask(request, timeout_secs, askers=None):
    """The reply for nono, and what the log record adds to it."""
    deadline = time.monotonic() + timeout_secs - RACE_MARGIN_SECS
    info = session_info(request.get("session_id", ""))
    where = info.get("repo") or info.get("tuios_session") or ""
    question = describe(request, where)
    result = {"backend": None, "question": question, "queued_secs": 0.0, "reused": False, "legs": {}}
    if request.get("capability_type") == "endpoint":
        # Endpoint approvals are new here: log the shape nono sends.
        warn("endpoint request " + json.dumps(request))
    decision, why = auto_answer(request)
    if why:
        result["auto"] = why
    if decision:
        return {**result, "reply": decision, "backend": "auto"}
    if askers is None:
        askers = default_askers(info)
    if not askers:
        return {**result, "reply": {"decision": "denied", "reason": "no approval backend configured"}}

    key, lock = answer_key(request), pane_lock(pane_key(request, info))
    mark = _answers.mark()
    queued = time.monotonic()
    got = lock.acquire(timeout=max(0.0, deadline - MIN_ASK_SECS - queued))
    result["queued_secs"] = round(time.monotonic() - queued, 1)
    if not got:
        return {**result, "reply": {"decision": "timeout"}}
    try:
        earlier = _answers.since(key, mark)
        if earlier:
            return {**result, "reply": earlier[0], "backend": earlier[1], "reused": True}
        remaining = deadline - time.monotonic()
        if remaining < MIN_ASK_SECS:
            return {**result, "reply": {"decision": "timeout"}}
        options = offered(request)
        (name, answer), result["legs"] = race(askers, question, options,
                                              max(1.0, remaining - ASKER_MARGIN_SECS), remaining)
        result["backend"] = name
        if answer not in options:
            return {**result, "reply": {"decision": "timeout"}}
        reply = {"decision": DECISIONS[answer]}
        if answer in (DENY, DENY_SESSION):
            reply["reason"] = f"denied in {name}"
        if reply["decision"] in SESSION_DECISIONS and key:
            _answers.put(key, reply, name)
        return {**result, "reply": reply}
    finally:
        lock.release()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def address_string(self):
        return "unix"

    def log_message(self, fmt, *args):
        warn(fmt % args)

    def do_POST(self):
        started = time.monotonic()
        record = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            request = body.get("request") or {}
            timeout = int(self.headers.get("X-Nono-Timeout-Secs", "60"))
            record.update(timeout=timeout, **request_fields(request))
            result = ask(request, timeout)
            reply = result.pop("reply")
            record.update(result)
        except (ValueError, TypeError, AttributeError) as e:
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
        warn(json.dumps(record))


def request_fields(request):
    fields = {"session": request.get("session_id"), "kind": request.get("capability_type")}
    for name in ("request_id", "rule_label", "reason"):
        if request.get(name):
            fields[name] = request[name]
    return fields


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


def fake(outcome, delay=0.0, calls=None):
    """A test asker: waits delay (or until stopped), then returns outcome."""
    def asker(question, options, wait_secs, stop):
        call = {"question": question, "options": list(options), "start": time.monotonic()}
        if calls is not None:
            calls.append(call)
        if stop.event.wait(delay):
            return stop.reason
        call["end"] = time.monotonic()
        return outcome
    return asker


def net(session, host="example.com", port=443):
    return {"capability_type": "network", "session_id": session, "host": host, "port": port}


def endpoint(session, route_id, credential_route, rule_label="endpoint_policy.approve[GET /a/**]"):
    return {"capability_type": "endpoint", "session_id": session, "route_id": route_id,
            "credential_route": credential_route, "upstream": "api.example.com", "method": "GET",
            "path": "/a/b", "rule_label": rule_label, "operation": None}


def in_turn(first, second, first_askers, second_askers, timeout=5.0, second_timeout=None):
    """Ask first, then second from the same pane while first is still asking."""
    out = {}
    one = threading.Thread(target=lambda: out.update(first=ask(first, timeout, first_askers)))
    two = threading.Thread(target=lambda: out.update(second=ask(second, second_timeout or timeout, second_askers)))
    one.start()
    time.sleep(0.05)
    two.start()
    one.join()
    two.join()
    return out["first"], out["second"]


class FakeInbox(TuiosInbox):
    def __init__(self, items):
        super().__init__(path="/nonexistent")
        self.items, self.sent = items, []

    def _open(self):
        self._file, self._nonce = True, "n0nce"

    def _send(self, verb, params):
        self.sent.append((verb, params))
        return {"items": self.items} if verb == "list-attention" else {"dismissed": True}


def queue_cases():
    """(name, check) pairs; check returns None when it passes, else what went wrong."""
    cases = []

    def case(fn):
        cases.append((fn.__name__, fn))
        return fn

    @case
    def one_ask_per_pane():
        calls = []
        first, second = in_turn(net("ser", "a.example"), net("ser", "b.example"),
                                [("t", fake(ALLOW_ONCE, 0.3, calls))], [("t", fake(ALLOW_ONCE, 0.0, calls))])
        if len(calls) != 2 or calls[1]["start"] < calls[0]["end"]:
            return f"second asked before the first ended: {calls}"
        if second["queued_secs"] < 0.2 or first["queued_secs"] > 0.1:
            return f"queued_secs {first['queued_secs']}, {second['queued_secs']}"

    @case
    def other_panes_do_not_wait():
        calls = []
        in_turn(net("pane-a"), net("pane-b"), [("t", fake(ALLOW_ONCE, 0.3, calls))],
                [("t", fake(ALLOW_ONCE, 0.0, calls))])
        if len(calls) != 2 or calls[1]["start"] >= calls[0]["end"]:
            return "a request from another pane waited"

    @case
    def session_answer_reused():
        calls = []
        _, second = in_turn(net("reuse"), net("reuse"), [("t", fake(ALLOW_SESSION, 0.3, calls))],
                            [("t", fake(DENY, 0.0, calls))])
        if len(calls) != 1 or not second["reused"] or second["reply"] != {"decision": "allow_session"} \
                or second["backend"] != "t":
            return f"{second}, {len(calls)} asks"

    @case
    def deny_session_reused_for_same_endpoint_rule():
        calls = []
        _, second = in_turn(endpoint("ep", "_ep_x", "gh"), endpoint("ep", "_ep_x", "gh"),
                            [("t", fake(DENY_SESSION, 0.3, calls))], [("t", fake(ALLOW_ONCE, 0.0, calls))])
        if len(calls) != 1 or second["reply"] != {"decision": "deny_session", "reason": "denied in t"}:
            return f"{second}, {len(calls)} asks"

    @case
    def session_answer_not_reused_for_other_port():
        calls = []
        _, second = in_turn(net("port"), net("port", port=80), [("t", fake(ALLOW_SESSION, 0.3, calls))],
                            [("t", fake(DENY, 0.0, calls))])
        if len(calls) != 2 or second["reused"] or second["reply"]["decision"] != "denied":
            return f"{second}, {len(calls)} asks"

    @case
    def session_answer_not_reused_for_other_rule():
        calls = []
        _, second = in_turn(endpoint("rule", "_ep_x", None), endpoint("rule", "_ep_x", None, "endpoint_policy.approve[PUT /a/**]"),
                            [("t", fake(ALLOW_SESSION, 0.3, calls))], [("t", fake(ALLOW_ONCE, 0.0, calls))])
        if len(calls) != 2 or second["reused"]:
            return f"{second}, {len(calls)} asks"

    @case
    def once_only_answers_not_reused():
        for answer in (ALLOW_ONCE, DENY):
            calls = []
            _, second = in_turn(net("once-" + answer), net("once-" + answer), [("t", fake(answer, 0.3, calls))],
                                [("t", fake(ALLOW_SESSION, 0.0, calls))])
            if len(calls) != 2 or second["reused"]:
                return f"{answer} reused: {second}"

    @case
    def queued_past_deadline_times_out_unasked():
        calls = []
        _, second = in_turn(net("late", "a.example"), net("late", "b.example"),
                            [("t", fake(ALLOW_ONCE, 1.5))], [("t", fake(ALLOW_ONCE, 0.0, calls))], second_timeout=1.0)
        if calls or second["reply"] != {"decision": "timeout"} or second["legs"]:
            return f"{second}, {len(calls)} asks"

    @case
    def deny_session_maps():
        result = ask(net("deny"), 5.0, [("t", fake(DENY_SESSION))])
        if result["reply"] != {"decision": "deny_session", "reason": "denied in t"}:
            return result
        if rex_outcome('{"answer": "deny_session"}', offered(net("x"))) != DENY_SESSION:
            return "rex deny_session"

    @case
    def credential_route_offers_once_and_deny():
        calls = []
        ask(endpoint("cred", "github", "github"), 5.0, [("t", fake(DENY, 0.0, calls))])
        ask(endpoint("cred", "_ep_api.github.com", "github"), 5.0, [("t", fake(DENY, 0.0, calls))])
        if [c["options"] for c in calls] != [[ALLOW_ONCE, DENY], [ALLOW_ONCE, ALLOW_SESSION, DENY, DENY_SESSION]]:
            return [c["options"] for c in calls]
        rex = json.loads(rex_argv("q", [ALLOW_ONCE, DENY], 10)[-1])["options"]
        argv = tuios_ask_argv({"pane": "p"}, "q", [ALLOW_ONCE, DENY])
        if rex != ["once", "deny"] or argv.count("-o") != 2 or "--no-wait" not in argv:
            return f"{rex} {argv}"
        if answer_key(endpoint("cred", "github", "github")) is not None:
            return "a credential route's own answer got a session scope"
        if rex_outcome('{"answer": "session"}', [ALLOW_ONCE, DENY]) != "failed":
            return "rex answer outside the offered options was taken"

    @case
    def legs_recorded_when_one_is_busy():
        result = ask(net("legs"), 5.0, [("rex", fake("busy")), ("tuios", fake(ALLOW_ONCE, 0.1)),
                                        ("slow", fake(ALLOW_ONCE, 5.0))])
        want = {"rex": "busy", "tuios": "granted", "slow": "cancelled"}
        if result["legs"] != want or result["backend"] != "tuios" or result["reply"] != {"decision": "granted"}:
            return result

    @case
    def legs_time_out():
        result = ask(net("slow"), 1.5, [("rex", fake(ALLOW_ONCE, 5.0)), ("tuios", fake("no_client"))])
        if result["legs"] != {"rex": "timeout", "tuios": "no_client"} or result["reply"] != {"decision": "timeout"}:
            return result

    @case
    def leg_outcomes_parse():
        opts = offered(net("x"))
        got = [tuios_outcome('{"status": "answered", "answer": "Deny this session"}', opts),
               tuios_outcome('{"status": "pending"}', opts), tuios_outcome('{"status": "superseded"}', opts),
               tuios_outcome('{"status": "window_closed"}', opts), rex_outcome('{"reason": "no_client"}', opts),
               rex_outcome('{"reason": "odd"}', opts)]
        if got != [DENY_SESSION, "timeout", "superseded", "failed", "no_client", "failed"]:
            return got

    @case
    def inbox_dismisses_only_its_own():
        inbox = FakeInbox([{"id": "7", "kind": "ask", "request_id": "mine"},
                           {"id": "8", "kind": "ask", "request_id": "theirs"}])
        if inbox.dismiss("theirs") or inbox.sent:
            return f"dismissed an item it did not create: {inbox.sent}"
        inbox.track("mine")
        if not inbox.dismiss("mine") or inbox.sent[-1] != ("dismiss-attention", {"id": "7", "human_nonce": "n0nce"}):
            return inbox.sent

    @case
    def record_is_one_json_line():
        result = ask(net("rec"), 5.0, [("rex", fake("busy")), ("tuios", fake(ALLOW_SESSION, 0.05))])
        reply = result.pop("reply")
        record = {"at": "2026-12-15T08:00:00+0100", "timeout": 5,
                  **request_fields({**net("rec"), "request_id": "6f1c", "reason": "not allowlisted"}),
                  **result, "decision": reply["decision"], "secs": 0.1}
        line = json.dumps(record)
        if "\n" in line or json.loads(line) != record:
            return line
        print("sample record: " + line)

    return cases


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

    global RACE_MARGIN_SECS, ASKER_MARGIN_SECS, MIN_ASK_SECS, LEG_GRACE_SECS
    RACE_MARGIN_SECS, ASKER_MARGIN_SECS, MIN_ASK_SECS, LEG_GRACE_SECS = 0.2, 0.1, 0.3, 0.5
    cases, failed = queue_cases(), 0
    for name, check in cases:
        problem = check()
        if problem is not None:
            failed += 1
            print(f"FAIL bridge: {name}: {problem}")
    print(f"bridge: {len(cases)} queue and race cases: {failed} failed")
    return bad + failed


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
