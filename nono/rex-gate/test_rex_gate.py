"""Tests for rex-gate against a fake rex CLI.

    python3 -I -m unittest discover -s nono/rex-gate -p 'test_*.py'
"""

import importlib.machinery
import importlib.util
import json
import os
import pathlib
import socket
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
_loader = importlib.machinery.SourceFileLoader("rex_gate", str(HERE / "rex-gate"))
_spec = importlib.util.spec_from_loader("rex_gate", _loader)
rg = importlib.util.module_from_spec(_spec)
_loader.exec_module(rg)

ME = "block:00000000-0000-0000-0000-00000000aaaa"
SHELL = "block:00000000-0000-0000-0000-00000000bbbb"   # the person's own shell
WORKER = "block:00000000-0000-0000-0000-00000000cccc"  # another sandboxed agent
STALE = "block:00000000-0000-0000-0000-00000000dddd"   # was an agent, now its shell
NEW = "block:00000000-0000-0000-0000-00000000eeee"
SANDBOX = "/opt/dotfiles/nono/agent-sandbox"

# A fake rex: logs its argv and stdin, answers from tables.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"argv": a, "stdin": sys.stdin.read()}) + "\n")
fg = json.loads(os.environ["FAKE_FG"])
if a[:2] == ["block", "ls"]:
    print(json.dumps({"blocks": [
        {"block_id": "%s", "label": "agent"},
        {"block_id": "%s", "label": "shell"},
        {"block_id": "%s", "label": "worker"},
        {"block_id": "%s", "label": "Worker2"},
        {"block_id": "%s", "label": "new"},
    ]}))
elif a[:2] == ["block", "call"]:
    print(json.dumps({"foreground": {"pid": fg[a[a.index("-b") + 1]], "name": "x"}}))
elif a[:1] in (["split"], ["run"]):
    print(json.dumps({"block_ids": ["%s"], "window_id": "window:1"}))
else:
    print("ok")
''' % (ME, SHELL, WORKER, STALE, NEW, NEW)


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.log = t / "log"
        rex = t / "rex"
        rex.write_text(FAKE)
        rex.chmod(0o755)
        (t / "registry").mkdir()
        self.root = t / "work"
        (self.root / "repo").mkdir(parents=True)
        os.environ["FAKE_LOG"] = str(self.log)
        os.environ["FAKE_FG"] = json.dumps({ME: 1000, SHELL: 900, WORKER: 501, STALE: 700})
        self.registry = rg.Registry(str(t / "registry"))
        # Both registered with a live pid (this one). WORKER's foreground 501
        # descends from it; STALE's foreground 700 does not: its agent exited
        # and its shell is in front again.
        pid = os.getpid()
        self.registry.register(WORKER, pid)
        self.registry.register(STALE, pid)
        self.tree = {501: pid, 700: 1, 1000: 1, 900: 1}
        self.gate = rg.Gate(rg.Rex(str(rex)), ME, 1000, self.registry, SANDBOX, str(self.root / "repo"),
                            [str(self.root)], "claude", "/usr/bin:/bin", parent=lambda p: self.tree.get(p, 1))

    def tearDown(self):
        self.tmp.cleanup()

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def last(self):
        return self.calls()[-1]

    def refused(self, *argv, stdin=None):
        with self.assertRaises(rg.Refused):
            self.gate.handle(list(argv), stdin)

    def test_unknown_commands_are_refused(self):
        for argv in (["do", "-e", "x"], ["api", "call", "session.view"], ["kill", ME], ["block", "call", "write"],
                     ["-S", "studio", "ls"], ["--timeout", "1s", "ls"], ["forward", "ls"], ["cp", "a", "b"],
                     ["session", "new"], ["block", "new", "x"], ["events"], ["open", "x"]):
            self.refused(*argv)
        self.assertEqual(self.calls(), [])

    def test_target_options_are_refused_in_every_spelling(self):
        for opt in (["-s", "other"], ["--session=other"], ["-sother"], ["-w", "2"], ["-S", "x"], ["--host=x"], ["-H", "x"]):
            self.refused("capture", *opt)
            self.refused("split", *opt)

    def test_capture_own_block_is_pinned_to_the_session(self):
        self.gate.handle(["capture", "--trim"], None)
        self.assertEqual(self.last()["argv"], ["capture", "-s", ME, "-b", ME, "--format=text", "--trim"])

    def test_capture_and_send_reach_only_live_sandboxed_blocks(self):
        self.gate.handle(["capture", "-b", "worker"], None)
        self.assertEqual(self.last()["argv"][:5], ["capture", "-s", ME, "-b", WORKER])
        for ref in ("shell", SHELL, "bbbb"):
            self.refused("capture", "-b", ref)
            self.refused("send", "-b", ref, "hi")
        self.refused("send", "-b", "worker2", "hi")  # registered, but its agent is gone

    def test_send_puts_the_text_on_stdin(self):
        self.gate.handle(["send", "-b", "cccc", "--submit"], "make test")
        self.assertEqual(self.last(), {"argv": ["send", "-s", ME, "-b", WORKER, "--submit"], "stdin": "make test"})
        self.refused("send", "-b", "cccc")  # nothing to send

    def test_resolution_is_unique(self):
        self.refused("capture", "-b", "ccc")  # a suffix needs four characters
        self.refused("capture", "-b", "nope")
        self.gate.handle(["capture", "-b", "WORKER"], None)  # labels ignore case
        self.assertEqual(self.last()["argv"][4], WORKER)

    def test_split_runs_through_agent_sandbox_and_records_the_block(self):
        code, out, _ = self.gate.handle(["split", "--split=below", "-c", "sub", "--label", "w1", "--", "launch-agent", "claude"], None)
        self.assertEqual(code, 0)
        self.assertEqual(out.decode(), NEW + "\n")
        argv = self.last()["argv"]
        self.assertEqual(argv[:6], ["split", "-s", ME, "-b", ME, "--split=below"])
        self.assertIn("--shell=none", argv)
        self.assertIn(f"--cwd={self.root / 'repo' / 'sub'}", argv)
        self.assertIn("--env=AGENT_HARNESS=claude", argv)
        self.assertEqual(argv[argv.index("--"):], ["--", "/usr/bin/env", "-u", "NONO_CAP_FILE", SANDBOX, "launch-agent", "claude"])
        self.assertIn(NEW, self.gate.spawned)

    def test_spawn_refusals(self):
        for argv in (["split", "-c", "/etc"], ["split", "-c", "../../.."], ["split", "--keep-open"], ["split", "--shell", "zsh"],
                     ["split", "--env", "X=1"], ["split", "--interactive"], ["split", "--split", "diagonal"],
                     ["split", "--ratio", "0"], ["run", "--split=below"], ["split", "--wait"]):
            self.refused(*argv)

    def test_close_and_rename_only_what_it_started(self):
        self.refused("block", "close", "worker")
        self.refused("block", "rename", "shell", "x")
        self.refused("block", "close", "eeee")  # not started by this gate yet
        self.gate.handle(["split"], None)
        self.gate.handle(["block", "close", "eeee"], None)
        self.assertEqual(self.last()["argv"], ["block", "close", "-s", ME, NEW])
        self.refused("block", "close", "agent")

    def test_reads_stay_in_the_session(self):
        self.gate.handle(["ls"], None)
        self.assertEqual(self.last()["argv"], ["session", "inspect", ME])
        self.gate.handle(["block", "inspect", "shell", "--json"], None)
        self.assertEqual(self.last()["argv"], ["block", "inspect", "-s", ME, SHELL, "--json"])
        self.refused("block", "ls", "-A")
        self.gate.handle(["wait", "worker", "--for=10m"], None)
        self.assertEqual(self.last()["argv"], ["wait", "-s", ME, WORKER, "--for=10m"])

    def test_descends(self):
        tree = {5: 4, 4: 3, 3: 1}
        self.assertTrue(rg.descends(5, 3, tree.get))
        self.assertTrue(rg.descends(3, 3, tree.get))
        self.assertFalse(rg.descends(3, 5, lambda p: tree.get(p, 1)))


class SocketTest(unittest.TestCase):
    """The peer check, end to end through a socket."""

    def serve(self, parent_pid):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "s")

        class Stub:
            def handle(self, argv, stdin):
                return 0, json.dumps(argv).encode(), b""

        server = rg.Server(path, rg.make_handler(Stub(), parent_pid))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return path

    def ask(self, path):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(path)
            s.sendall(b'{"argv": ["ls"]}\n')
            return json.loads(s.makefile().readline())

    @unittest.skipUnless(sys.platform in ("linux", "darwin"), "peer pid")
    def test_peer_must_descend_from_the_agent(self):
        self.assertEqual(self.ask(self.serve(os.getpid()))["code"], 0)
        self.assertEqual(self.ask(self.serve(2 ** 22 - 7))["code"], 126)


if __name__ == "__main__":
    unittest.main()
