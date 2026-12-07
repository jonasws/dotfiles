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

Protocol: nono's unsigned approval webhook v1 over a Unix socket (one HTTP/1.1
POST, JSON body, JSON decision). The socket sits in a directory the sandbox
cannot write, which nono checks before it starts a session.

It runs as a LaunchAgent (nono/approvals/com.jonasws.nono-approvals.plist), not
from a pane: tuios only lets a caller outside every pane ask on behalf of
another pane. nono's before-hook (nono/hooks/agent-before.sh) records which pane
each nono session belongs to, since the request carries no process id.
"""

import json
import os
import pathlib
import queue
import socketserver
import subprocess
import sys
import threading
import time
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


def ask(request, timeout_secs):
    info = session_info(request.get("session_id", ""))
    where = info.get("repo") or info.get("tuios_session") or ""
    question = describe(request, where)
    # nono stops waiting at X-Nono-Timeout-Secs: the askers get a few seconds
    # less, and the race ends before nono does.
    wait_secs = max(5, timeout_secs - 8)
    askers = []
    if "tuios" in BACKENDS:
        askers.append(("tuios", tuios_argv(info, question, wait_secs), tuios_answer))
    if "rex" in BACKENDS:
        askers.append(("rex", rex_argv(question, wait_secs), rex_answer))
    if not askers:
        return {"decision": "denied", "reason": "no approval backend configured"}
    name, answer = race(askers, max(6, timeout_secs - 3))
    if answer in DECISIONS:
        decision = {"decision": DECISIONS[answer]}
        if answer == DENY:
            decision["reason"] = f"denied in {name}"
    else:
        decision = {"decision": "timeout"}
    return decision, name, question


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
            reply, record["backend"], record["question"] = ask(request, timeout)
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


def main():
    SOCKET_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SOCKET_DIR, 0o700)
    if SOCKET.exists():
        SOCKET.unlink()
    with Server(str(SOCKET), Handler) as server:
        os.chmod(SOCKET, 0o600)
        server.serve_forever()


if __name__ == "__main__":
    main()
