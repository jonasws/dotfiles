#!/usr/bin/env python3
"""Registry logins for agents in nono, handed out one pull at a time.

The Docker daemon in the agents' Lima VM pulls images itself, outside nono's
proxy, with the login the docker client sends it. So the client inside the
sandbox needs the real token, and only at the moment of a pull. The agent's
DOCKER_CONFIG (written by nono/hooks/agent-before.sh) names the credential
helper bin/docker-credential-nono for each registry below; the helper asks this
gate over a Unix socket, and the gate reads the token from the host-secrets
keychain, which the sandbox cannot open. A locked keychain costs one Touch ID,
at the first pull that needs it rather than at every session start.

  ghcr.io            keychain item nono/github_packages: a read:packages PAT
  Docker Hub         keychain item nono/docker_hub: "username:token"

`mise run nono:keychain` stores both. A registry without its item answers
"not found", and docker pulls anonymously.

Protocol: one line "get <server URL>", answered with one line of JSON, the
credential helper's own {"ServerURL", "Username", "Secret"}, or {"error"}.
It runs as a LaunchAgent (com.jonasws.nono-registry-gate.plist).
"""

import json
import os
import pathlib
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse

HOME = pathlib.Path.home()
SOCKET_DIR = pathlib.Path(os.environ.get("REGISTRY_GATE_DIR", str(HOME / ".local/state/nono-registry-gate")))
SOCKET = SOCKET_DIR / "gate.sock"
KEYCHAIN = os.environ.get("HOST_SECRETS_KEYCHAIN", str(HOME / "Library/Keychains/host-secrets.keychain-db"))
KEYCHAIN_HELPER = os.environ.get("HOST_SECRETS_KEYCHAIN_BIN", str(HOME / ".local/bin/host-secrets-keychain"))

REGISTRIES = {
    "ghcr.io": ("github_packages", "x-access-token"),
    "docker.io": ("docker_hub", None),
    "index.docker.io": ("docker_hub", None),
    "registry-1.docker.io": ("docker_hub", None),
}

_found = {}
# A missing item is remembered until the gate restarts (`mise run nono:keychain`
# restarts it), so a registry without a login does not cost a Touch ID at every
# pull just to find nothing.
_missing = set()
_lock = threading.Lock()


def log(msg):
    sys.stderr.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} registry-gate: {msg}\n")
    sys.stderr.flush()


def host_of(server_url):
    url = server_url.strip()
    if "://" not in url:
        url = "https://" + url
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def read_item(account):
    # Unlock first: security on a locked keychain shows a password dialog
    # instead of failing. host-secrets-keychain shares one Touch ID between
    # concurrent callers.
    try:
        subprocess.run([KEYCHAIN_HELPER, "unlock"], capture_output=True, timeout=150)
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"unlock failed: {e}")
    out = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "nono", "-a", account, "-w", KEYCHAIN],
                         capture_output=True, text=True)
    return out.stdout.strip() or None


def credential(server_url):
    host = host_of(server_url)
    if host not in REGISTRIES:
        return None
    account, username = REGISTRIES[host]
    with _lock:
        if account in _found:
            value = _found[account]
        elif account in _missing:
            return None
        else:
            value = read_item(account)
            if value is None:
                _missing.add(account)
                log(f"{host}: no keychain item nono/{account}; anonymous")
                return None
            _found[account] = value
    if username is None:
        username, _, value = value.partition(":")
    return {"ServerURL": server_url, "Username": username, "Secret": value}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(4096).decode(errors="replace").strip()
        verb, _, server_url = line.partition(" ")
        if verb != "get" or not server_url:
            reply = {"error": "only 'get <server URL>' is served"}
        else:
            cred = credential(server_url)
            reply = cred or {"error": "credentials not found in native keychain"}
            log(f"get {host_of(server_url)}: {'served' if cred else 'not found'}")
        self.wfile.write((json.dumps(reply) + "\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    SOCKET_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SOCKET_DIR, 0o700)
    SOCKET.unlink(missing_ok=True)
    os.umask(0o077)
    with Server(str(SOCKET), Handler) as server:
        log(f"listening on {SOCKET}")
        server.serve_forever()


if __name__ == "__main__":
    main()
