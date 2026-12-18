"""Tests for hc-gate against a fake herdr-core socket.

    python3 -I -m unittest discover -s nono/hc-gate -p 'test_*.py'
"""

import asyncio
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import shutil
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
_loader = importlib.machinery.SourceFileLoader("hc_gate", str(HERE / "hc-gate"))
_spec = importlib.util.spec_from_loader("hc_gate", _loader)
hg = importlib.util.module_from_spec(_spec)
_loader.exec_module(hg)

SANDBOX = "/opt/dotfiles/nono/agent-sandbox"
PREFIX = ["/usr/bin/env", "-u", "NONO_CAP_FILE", SANDBOX]
SHELL = ["/bin/zsh", "-l"]


def term(addr, argv, parent=None, state="live", keep=False, fg=None, labels=None, name=None):
    return {
        "address": addr, "argv": argv, "parent": parent, "state": state, "keep": keep, "name": name,
        "labels": labels or {}, "foreground": None if state == "finished" else {"pid": fg or 1, "name": "x", "argv": [], "cwd": "/"},
        "cwd": "/", "created_ms": 0, "screen": "exact", "cols": 80, "rows": 24,
    }


# t1 is the agent: a pane whose shell started it, so its parent t0 is a shell.
TERMINALS = [
    term("t0", SHELL),
    term("t1", SHELL, parent="t0", labels={"nono-sandboxed": "100"}, fg=100),
    # Its children: a sandboxed worker, a finished one, a kept one still running
    # what the gate labelled, a kept one the core recovered as a shell.
    term("t2", PREFIX + ["claude"], parent="t1", name="worker", fg=200),
    term("t6", PREFIX + ["claude"], parent="t1", state="finished"),
    term("t3", PREFIX + ["claude"], parent="t2", keep=True, labels={"nono-sandboxed": "300"}, fg=300),
    term("t4", PREFIX + ["claude"], parent="t1", keep=True, labels={"nono-sandboxed": "400"}, fg=401),
    # Someone else's.
    term("t5", SHELL, name="other"),
    term("m/t9", PREFIX, parent="t1"),
]


class FakeCore:
    def __init__(self):
        self.requests = []

    async def handle(self, reader, writer):
        while line := await reader.readline():
            req = json.loads(line)
            self.requests.append(req)
            rid = req.get("id")
            if req["method"] == "terminal.list":
                result = {"terminals": TERMINALS, "hidden_finished": 0, "machines": [{"name": "m"}]}
            elif req["method"] == "events.subscribe":
                result = {"seq": 1, "terminals": []}
            else:
                result = {"echo": req.get("params")}
            writer.write(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}).encode() + b"\n")
            if req["method"] == "events.subscribe":
                for n in range(2):
                    writer.write(json.dumps({"jsonrpc": "2.0", "method": "event", "params": {"seq": n + 2}}).encode() + b"\n")
            await writer.drain()
        writer.close()


class GateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.mkdtemp(prefix="hg", dir="/tmp")
        self.work = os.path.realpath(os.path.join(self.dir, "work"))
        self.root = os.path.realpath(os.path.join(self.dir, "dev"))
        os.makedirs(os.path.join(self.work, "sub"))
        os.makedirs(os.path.join(self.root, "repo"))
        os.symlink("/etc", os.path.join(self.root, "escape"))
        up = os.path.join(self.dir, "up.sock")
        self.listen = os.path.join(self.dir, "gate.sock")
        self.core = FakeCore()
        self.up_server = await asyncio.start_unix_server(self.core.handle, path=up)
        self.gate = hg.Gate(up, hg.load_policy(HERE / "policy.toml"), SANDBOX, "t1", self.work, [self.root], "claude", "/host/bin:/usr/bin")
        self.gate_server = await asyncio.start_unix_server(self.gate.handle, path=self.listen)

    async def asyncTearDown(self):
        self.gate_server.close()
        self.up_server.close()
        shutil.rmtree(self.dir)

    async def raw(self, data, lines=1):
        reader, writer = await asyncio.open_unix_connection(self.listen)
        writer.write(data)
        await writer.drain()
        out = [json.loads(await asyncio.wait_for(reader.readline(), 2)) for _ in range(lines)]
        writer.close()
        return out if lines > 1 else out[0]

    async def call(self, method, params=None, lines=1):
        req = {"jsonrpc": "2.0", "id": 7, "method": method}
        if params is not None:
            req["params"] = params
        return await self.raw(json.dumps(req).encode() + b"\n", lines)

    def sent(self, method):
        # The gate's own terminal.list lookups have id 1; the client's are 7.
        return [r for r in self.core.requests if r["method"] == method and r.get("id") == 7]

    async def assertDenied(self, method, params=None):
        before = len(self.sent(method))
        reply = await self.call(method, params)
        self.assertEqual(reply["error"]["data"]["kind"], "denied", reply)
        self.assertEqual(reply["id"], 7)
        self.assertEqual(len(self.sent(method)), before, f"{method} {params} reached the core")
        return reply["error"]["message"]

    async def passed(self, method, params=None):
        reply = await self.call(method, params)
        self.assertIn("result", reply, reply)
        return self.sent(method)[-1].get("params")

    # Protocol

    async def test_hello_plain_passes_framed_is_denied(self):
        self.assertEqual(await self.passed("hello", {"generation": 1}), {"generation": 1})
        await self.assertDenied("hello", {"generation": 1, "framed": True})
        await self.assertDenied("hello", {"core": {"id": "x"}})

    async def test_unplaced_and_denied_methods_are_not_sent(self):
        for method in ("machine.exec", "file.read", "doc.get", "terminal.keys", "terminal.attach", "terminal.keep", "server.stop", "no.such"):
            await self.assertDenied(method, {})

    async def test_allowed_method_passes(self):
        await self.passed("server.status")

    async def test_batch_and_bad_requests(self):
        reply = await self.raw(b'[{"jsonrpc":"2.0","id":1,"method":"server.status"}]\n')
        self.assertEqual(reply["error"]["code"], -32600)
        reply = await self.raw(b'{"id":1,"method":"server.status"}\n')
        self.assertEqual(reply["error"]["code"], -32600)
        reply = await self.raw(b'{"jsonrpc":"2.0","id":1,"method":"terminal.get","params":["t2"]}\n')
        self.assertEqual(reply["error"]["code"], -32600)
        self.assertEqual(self.core.requests, [])

    async def test_refused_notification_gets_no_reply(self):
        reader, writer = await asyncio.open_unix_connection(self.listen)
        writer.write(b'{"jsonrpc":"2.0","method":"machine.exec","params":{}}\n')
        writer.write(b'{"jsonrpc":"2.0","id":3,"method":"server.status"}\n')
        await writer.drain()
        reply = json.loads(await asyncio.wait_for(reader.readline(), 2))
        writer.close()
        self.assertEqual(reply["id"], 3)

    # terminal.run

    async def test_run_wraps_argv_and_pins_caller(self):
        p = await self.passed("terminal.run", {"argv": ["claude", "-p", "hi"], "caller": "t5", "labels": {"herdr.space": "s1", "herdr.tab": "a"}})
        self.assertEqual(p["argv"], PREFIX + ["claude", "-p", "hi"])
        self.assertEqual(p["caller"], "t1")
        self.assertIs(p["keep"], False)
        self.assertEqual(p["cwd"], self.work)
        self.assertEqual(p["env"], {"PATH": "/host/bin:/usr/bin", "AGENT_HARNESS": "claude"})

    async def test_run_line_and_bare(self):
        p = await self.passed("terminal.run", {"line": "make test | tee out"})
        self.assertEqual(p["argv"], PREFIX + ["sh", "-c", "make test | tee out"])
        self.assertNotIn("line", p)
        p = await self.passed("terminal.run", {})
        self.assertEqual(p["argv"], PREFIX)
        await self.assertDenied("terminal.run", {"argv": ["a"], "line": "b"})

    async def test_run_cwd_must_be_under_a_root(self):
        p = await self.passed("terminal.run", {"cwd": os.path.join(self.root, "repo")})
        self.assertEqual(p["cwd"], os.path.join(self.root, "repo"))
        p = await self.passed("terminal.run", {"cwd": os.path.join(self.work, "sub")})
        self.assertEqual(p["cwd"], os.path.join(self.work, "sub"))
        await self.assertDenied("terminal.run", {"cwd": os.path.join(self.root, "escape")})
        await self.assertDenied("terminal.run", {"cwd": self.dir})
        await self.assertDenied("terminal.run", {"cwd": "relative"})

    async def test_run_env_is_an_allowlist(self):
        p = await self.passed("terminal.run", {"env": {"TERM": "xterm-ghostty", "LC_ALL": "C", "HERDR_AGENT": "codex"}})
        self.assertEqual(p["env"]["TERM"], "xterm-ghostty")
        self.assertEqual(p["env"]["HERDR_AGENT"], "codex")
        self.assertEqual(p["env"]["PATH"], "/host/bin:/usr/bin")
        for env in ({"PATH": "/tmp/evil"}, {"DYLD_INSERT_LIBRARIES": "x"}, {"HC_TERMINAL_ID": "t5"},
                    {"OSC7577_TOKEN": "x"}, {"AGENT_HARNESS": "rovo"}, {"HERDR_AGENT": "a b"}, {"NONO_CAP_FILE": "x"}):
            await self.assertDenied("terminal.run", {"env": env})

    async def test_run_refuses_unsafe_shapes(self):
        for params in ({"on": "m"}, {"parent": "t5"}, {"no_parent": True}, {"outlive_parent": True}, {"keep": True},
                       {"labels": {"nono-sandboxed": "1"}}, {"labels": {"herdr.pinned": "1"}}, {"argv": "claude"},
                       {"brand_new": 1}):
            await self.assertDenied("terminal.run", params)

    # Family

    async def test_read_reaches_own_and_sandboxed_family_only(self):
        for ref, addr in (("t1", "t1"), ("t2", "t2"), ("worker", "t2"), ("t3", "t3"), ("t6", "t6")):
            p = await self.passed("terminal.read", {"terminal": ref, "lines": 10})
            self.assertEqual(p["terminal"], addr)
            self.assertEqual(p["caller"], "t1")
        # The parent shell, a recovered kept child, someone else's, another machine's.
        for ref in ("t0", "t4", "t5", "other", "m/t9", "nope"):
            await self.assertDenied("terminal.read", {"terminal": ref})

    async def test_send_only_into_live_sandboxed_programs(self):
        for ref in ("t2", "t3"):
            p = await self.passed("terminal.send", {"terminal": ref, "text": "hi"})
            self.assertEqual(p["caller"], "t1")
        # Its own pane runs a shell under the agent; finished; recovered; others.
        for ref in ("t1", "t6", "t4", "t0", "t5"):
            await self.assertDenied("terminal.send", {"terminal": ref, "text": "hi"})
        await self.assertDenied("terminal.send", {"terminal": "t2", "text": "y", "force": True})
        await self.assertDenied("terminal.interrupt", {"terminal": "t0"})
        await self.passed("terminal.interrupt", {"terminal": "t2"})

    async def test_kill_and_label_descendants_only(self):
        await self.passed("terminal.kill", {"terminal": "t3"})
        await self.passed("terminal.rm", {"terminal": "t6"})
        for ref in ("t1", "t0", "t5"):
            await self.assertDenied("terminal.kill", {"terminal": ref})
        await self.passed("terminal.label", {"terminal": "t2", "labels": {"herdr.tab": "b", "role": "test"}})
        await self.assertDenied("terminal.label", {"terminal": "t2", "labels": {"nono-sandboxed": "200"}})
        await self.assertDenied("terminal.label", {"terminal": "t1", "labels": {"role": "x"}})

    async def test_wait_defaults_to_self(self):
        p = await self.passed("terminal.wait", {})
        self.assertEqual(p["terminal"], "t1")
        p = await self.passed("terminal.wait", {"children": "any"})
        self.assertEqual(p["terminal"], "t1")
        await self.passed("terminal.wait", {"terminal": "t2", "children": "all"})
        await self.assertDenied("terminal.wait", {"terminal": "t0", "children": "all"})
        await self.assertDenied("terminal.wait", {"terminal": "t5"})

    async def test_list_is_filtered(self):
        reply = await self.call("terminal.list", {"all": True})
        addrs = {t["address"] for t in reply["result"]["terminals"]}
        self.assertEqual(addrs, {"t1", "t2", "t3", "t4", "t6"})
        self.assertEqual(reply["result"]["machines"], [])
        await self.assertDenied("terminal.list", {"on": "m"})

    async def test_subscribe_is_scoped(self):
        out = await self.call("events.subscribe", {}, lines=3)
        self.assertEqual(self.sent("events.subscribe")[-1]["params"], {"children_of": "t1"})
        self.assertEqual([m.get("method") for m in out[1:]], ["event", "event"])
        p = await self.passed("events.subscribe", {"terminal": "worker"})
        self.assertEqual(p, {"terminal": "t2"})
        p = await self.passed("events.subscribe", {"children_of": "t2", "labels": {"role": "test"}})
        self.assertEqual(p, {"children_of": "t2", "labels": {"role": "test"}})
        for params in ({"docs": ["herdr-app"]}, {"terminal": "t5"}, {"children_of": "t0"}):
            await self.assertDenied("events.subscribe", params)

    async def test_unknown_caller_refuses_family(self):
        self.gate.caller = "t42"
        await self.assertDenied("terminal.read", {"terminal": "t2"})

    async def test_label_self(self):
        await self.gate.label_self(100)
        req = self.core.requests[-1]
        self.assertEqual(req["method"], "terminal.label")
        self.assertEqual(req["params"], {"terminal": "t1", "labels": {"nono-sandboxed": "100"}})


class PolicyTest(unittest.TestCase):
    def test_every_rewritten_method_is_placed(self):
        policy = hg.load_policy(HERE / "policy.toml")
        for method in hg.PARAMS:
            self.assertIn(policy.get(method), ("allow", "family", "spawn"), method)

    def test_roots(self):
        with tempfile.NamedTemporaryFile("w", suffix=".roots") as f:
            f.write("# comment\n\n~/dev\n/abs/path trailing words\n")
            f.flush()
            roots = hg.load_roots(f.name)
        self.assertEqual(roots, [os.path.realpath(os.path.expanduser("~/dev")), "/abs/path"])


if __name__ == "__main__":
    unittest.main()
