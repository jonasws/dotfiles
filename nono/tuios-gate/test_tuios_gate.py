"""Tests for tuios-gate against a fake daemon socket.

    python3 -I -m unittest discover -s nono/tuios-gate -p 'test_*.py'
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
_loader = importlib.machinery.SourceFileLoader("tuios_gate", str(HERE / "tuios-gate"))
_spec = importlib.util.spec_from_loader("tuios_gate", _loader)
tg = importlib.util.module_from_spec(_spec)
_loader.exec_module(tg)

SANDBOX = "/opt/dotfiles/nono/agent-sandbox"
PREFIX = ["/usr/bin/env", "-u", "NONO_CAP_FILE", SANDBOX]
HOST_PATH = "/host/bin:/usr/bin"
HOST_ENV = {"PATH": HOST_PATH, "AGENT_HARNESS": "claude"}
WINDOWS = [{"window_id": "aaaa1111-0000-0000-0000-000000000000", "name": "agent", "index": 1}]


class FakeDaemon:
    def __init__(self):
        self.requests = []
        self.connections = 0

    async def handle(self, reader, writer):
        self.connections += 1
        while line := await reader.readline():
            req = json.loads(line)
            self.requests.append(req)
            rid = req.get("id")
            if req["verb"] == "subscribe":
                for n in range(3):
                    writer.write(json.dumps({"id": rid, "event": n}).encode() + b"\n")
            elif req["verb"] == "list-windows":
                writer.write(json.dumps({"id": rid, "result": {"type": "window_list", "windows": WINDOWS}}).encode() + b"\n")
            else:
                writer.write(json.dumps({"id": rid, "result": {"type": "ok"}}).encode() + b"\n")
            await writer.drain()
        writer.close()


class GateTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.mkdtemp(prefix="tg", dir="/tmp")
        up = os.path.join(self.dir, "up.sock")
        self.listen = os.path.join(self.dir, "gate.sock")
        self.daemon = FakeDaemon()
        self.up_server = await asyncio.start_unix_server(self.daemon.handle, path=up)
        self.gate = tg.Gate(up, tg.load_policy(HERE / "policy.toml"), SANDBOX, "work", "claude", HOST_PATH)
        self.gate_server = await asyncio.start_unix_server(self.gate.handle, path=self.listen)

    async def asyncTearDown(self):
        self.gate_server.close()
        self.up_server.close()
        shutil.rmtree(self.dir)

    async def call(self, req, lines=1):
        reader, writer = await asyncio.open_unix_connection(self.listen)
        writer.write(json.dumps(req).encode() + b"\n")
        await writer.drain()
        out = [json.loads(await asyncio.wait_for(reader.readline(), 2)) for _ in range(lines)]
        writer.close()
        return out if lines > 1 else out[0]

    def sent(self, verb):
        return [r for r in self.daemon.requests if r["verb"] == verb]

    async def assertForbidden(self, req):
        reply = await self.call(req)
        self.assertEqual(reply["error"]["code"], "forbidden", reply)
        self.assertEqual(reply.get("id"), req.get("id"))
        self.assertEqual(self.sent(req["verb"]), [])
        return reply

    async def test_allow_forwards_unchanged(self):
        req = {"id": 7, "verb": "ask-human", "params": {"question": "ok?", "options": ["yes", "no"]}}
        reply = await self.call(req)
        self.assertEqual(reply, {"id": 7, "result": {"type": "ok"}})
        self.assertEqual(self.sent("ask-human"), [req])

    async def test_deny_answers_without_upstream_traffic(self):
        reply = await self.assertForbidden({"id": "k", "verb": "send-keys", "params": {"keys": ["Enter"]}})
        self.assertIn("send-keys is not allowed", reply["error"]["message"])
        self.assertEqual(self.daemon.requests, [])

    async def test_unclassified_verb_is_denied(self):
        await self.assertForbidden({"id": 1, "verb": "made-up-verb"})

    async def test_binary_first_byte_closes(self):
        reader, writer = await asyncio.open_unix_connection(self.listen)
        writer.write(b"\x00\x00\x00\x05hello")
        await writer.drain()
        self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")
        writer.close()
        self.assertEqual(self.daemon.connections, 0)

    async def test_invalid_json_keeps_connection(self):
        reader, writer = await asyncio.open_unix_connection(self.listen)
        writer.write(b"{not json\n" + json.dumps({"id": 2, "verb": "hello"}).encode() + b"\n")
        await writer.drain()
        first = json.loads(await asyncio.wait_for(reader.readline(), 2))
        second = json.loads(await asyncio.wait_for(reader.readline(), 2))
        writer.close()
        self.assertEqual(first["error"]["code"], "invalid_request")
        self.assertEqual(second, {"id": 2, "result": {"type": "ok"}})

    async def test_multi_line_replies_relay(self):
        out = await self.call({"id": 3, "verb": "subscribe", "params": {}}, lines=3)
        self.assertEqual([o["event"] for o in out], [0, 1, 2])

    async def test_spawn_argv(self):
        await self.call({"id": 1, "verb": "split-window", "params": {"command": ["echo", "hi"]}})
        self.assertEqual(self.sent("split-window")[0]["params"]["command"], PREFIX + ["echo", "hi"])

    async def test_spawn_default_shell(self):
        await self.call({"id": 1, "verb": "new-window", "params": {"name": "x"}})
        await self.call({"id": 2, "verb": "new-session", "params": {"name": "s"}})
        self.assertEqual(self.sent("new-window")[0]["params"]["command"], PREFIX)
        self.assertEqual(self.sent("new-session")[0]["params"]["command"], PREFIX)

    async def test_spawn_shell_string(self):
        await self.call({"id": 1, "verb": "new-window", "params": {"command": "echo hi | wc"}})
        self.assertEqual(self.sent("new-window")[0]["params"]["command"], PREFIX + ["sh", "-c", "echo hi | wc"])

    async def test_spawn_agent_string(self):
        await self.call({"id": 1, "verb": "start-agent", "params": {"agent": "codex --model o5", "args": ["-x"]}})
        await self.call({"id": 2, "verb": "delegate", "params": {"agent": "claude", "prompt": "p"}})
        want = "/usr/bin/env -u NONO_CAP_FILE " + SANDBOX
        self.assertEqual(self.sent("start-agent")[0]["params"]["agent"], want + " codex --model o5")
        self.assertEqual(self.sent("start-agent")[0]["params"]["args"], ["-x"])
        self.assertEqual(self.sent("delegate")[0]["params"]["agent"], want + " claude")

    async def test_spawn_host_env_is_the_gates(self):
        # agent-sandbox runs on the host before nono: a PATH, HOME or MISE_*
        # from the agent would pick what it runs there.
        await self.call({"id": 1, "verb": "split-window", "params": {"command": ["sh"]}})
        await self.call({"id": 2, "verb": "start-agent", "params": {"agent": "claude", "env": {"PATH": "/agent/bin"}}})
        for verb in ("split-window", "start-agent"):
            self.assertEqual(self.sent(verb)[0]["params"]["env"], HOST_ENV)
        self.assertEqual(self.sent("split-window")[0]["params"]["command"], PREFIX + ["sh"])
        self.assertEqual(self.sent("start-agent")[0]["params"]["agent"], "/usr/bin/env -u NONO_CAP_FILE " + SANDBOX + " claude")

    async def test_spawn_env_is_set_inside_the_sandbox(self):
        env = {"HOME": "/agent/home", "MISE_GLOBAL_CONFIG_FILE": "/agent/m.toml", "FOO": "a b"}
        await self.call({"id": 1, "verb": "split-window", "params": {"command": ["sh"], "env": env}})
        await self.call({"id": 2, "verb": "new-window", "params": {"env": {"FOO": "1"}}})
        await self.call({"id": 3, "verb": "new-window", "params": {"command": "echo $FOO", "env": {"FOO": "1"}}})
        await self.call({"id": 4, "verb": "start-agent", "params": {"agent": "codex --x", "env": {"FOO": "a b"}}})
        inner = ["/usr/bin/env", "HOME=/agent/home", "MISE_GLOBAL_CONFIG_FILE=/agent/m.toml", "FOO=a b"]
        self.assertEqual(self.sent("split-window")[0]["params"], {"command": PREFIX + inner + ["sh"], "env": HOST_ENV})
        windows = self.sent("new-window")
        self.assertEqual(windows[0]["params"]["command"], PREFIX + ["/usr/bin/env", "FOO=1", SANDBOX])
        self.assertEqual(windows[1]["params"]["command"], PREFIX + ["/usr/bin/env", "FOO=1", "sh", "-c", "echo $FOO"])
        self.assertEqual(self.sent("start-agent")[0]["params"]["agent"],
                         "/usr/bin/env -u NONO_CAP_FILE " + SANDBOX + " /usr/bin/env 'FOO=a b' codex --x")
        self.assertEqual(self.sent("start-agent")[0]["params"]["env"], HOST_ENV)

    async def test_spawn_env_refusals(self):
        n = 0
        for env in ({"NONO_CAP_FILE": "/x"}, {"TUIOS_SOCKET": "/x"}, {"HC_SOCKET": "/x"}, {"XDG_RUNTIME_DIR": "/x"},
                    {"TMUX": "x"}, {"OSC7577_TOKEN": "x"}, {"A=B": "x"}, {"FOO": 1}, {"FOO": "a\0b"}):
            n += 1
            await self.assertForbidden({"id": n, "verb": "split-window", "params": {"command": ["sh"], "env": env}})
        await self.assertForbidden({"id": 99, "verb": "start-agent", "params": {"agent": "claude", "env": ["FOO=1"]}})

    async def test_spawn_refusals(self):
        await self.assertForbidden({"id": 1, "verb": "new-window", "params": {"host": "laptop"}})
        await self.assertForbidden({"id": 2, "verb": "start-agent", "params": {"agent": "claude", "preset": "p"}})
        await self.assertForbidden({"id": 3, "verb": "start-agent", "params": {}})
        await self.assertForbidden({"id": 4, "verb": "delegate", "params": {"agent": "claude", "isolation": "worktree"}})
        await self.assertForbidden({"id": 5, "verb": "split-window", "params": {"command": [1]}})
        await self.assertForbidden({"id": 6, "verb": "popup", "params": {"command": ["sh"]}})

    async def test_own_session_fills_in_session(self):
        await self.call({"id": 1, "verb": "capture-pane", "params": {}})
        self.assertEqual(self.sent("capture-pane")[0]["params"], {"session": "work"})
        await self.call({"id": 2, "verb": "search-panes", "params": {"query": "x"}})
        self.assertEqual(self.sent("search-panes")[0]["params"]["sessions"], ["work"])

    async def test_own_session_refuses_others(self):
        await self.assertForbidden({"id": 1, "verb": "capture-pane", "params": {"session": "infra"}})
        await self.assertForbidden({"id": 2, "verb": "search-panes", "params": {"query": "x", "sessions": ["infra"]}})
        await self.assertForbidden({"id": 3, "verb": "capture-pane", "params": {"window": "bbbb2222"}})
        await self.assertForbidden({"id": 4, "verb": "wait-for", "params": {"pattern": "x", "any_session": True}})

    async def test_own_session_window_in_session(self):
        for n, window in enumerate(["agent", "1", "aaaa1111", WINDOWS[0]["window_id"]]):
            await self.call({"id": n, "verb": "pane-history", "params": {"window": window}})
        self.assertEqual(len(self.sent("pane-history")), 4)

    async def test_close_in_own_session_passes(self):
        await self.call({"id": 1, "verb": "close-window", "params": {"window": "agent"}})
        await self.call({"id": 2, "verb": "close-workspace", "params": {}})
        await self.call({"id": 3, "verb": "move-window", "params": {"window": "agent", "to_session": "work"}})
        self.assertEqual(self.sent("close-window")[0]["params"], {"window": "agent", "session": "work"})
        self.assertEqual(self.sent("close-workspace")[0]["params"], {"session": "work"})
        self.assertEqual(len(self.sent("move-window")), 1)

    async def test_destroy_and_move_refuse_other_sessions(self):
        await self.assertForbidden({"id": 1, "verb": "close-window", "params": {"session": "infra", "window": "x"}})
        await self.assertForbidden({"id": 2, "verb": "close-window", "params": {"window": "bbbb2222"}})
        await self.assertForbidden({"id": 3, "verb": "close-workspace", "params": {"session": "infra"}})
        await self.assertForbidden({"id": 4, "verb": "move-window", "params": {"window": "agent", "to_session": "infra"}})
        await self.assertForbidden({"id": 5, "verb": "move-window", "params": {"window": "bbbb2222", "workspace": 2}})
        await self.assertForbidden({"id": 6, "verb": "move-window", "params": {"beside": "bbbb2222"}})
        await self.assertForbidden({"id": 7, "verb": "swap-window", "params": {"window": "agent", "with": "bbbb2222"}})
        await self.assertForbidden({"id": 8, "verb": "arrange", "params": {"op": "swap", "target": "bbbb2222"}})
        await self.assertForbidden({"id": 9, "verb": "kill-session", "params": {"session": "work"}})

    async def test_wait_for_state_passes(self):
        req = {"id": 1, "verb": "wait-for", "params": {"condition": "agent-state", "select": "parent:x"}}
        await self.call(req)
        self.assertEqual(self.sent("wait-for"), [req])

    async def test_stash_and_attachments(self):
        await self.assertForbidden({"id": 1, "verb": "stash-put", "params": {"path": "/Users/me/.ssh/id_ed25519"}})
        await self.call({"id": 2, "verb": "stash-put", "params": {"path": "here:/x", "content": "aGk="}})
        self.assertEqual(len(self.sent("stash-put")), 1)
        await self.assertForbidden({"id": 3, "verb": "send-agent-message",
                                    "params": {"text": "t", "attachments": ["/Users/me/.config/fnox/x"]}})
        ok = os.path.join(self.dir, "stash", "work", "f.txt")
        await self.call({"id": 4, "verb": "send-agent-message", "params": {"text": "t", "attachments": [ok]}})
        self.assertEqual(len(self.sent("send-agent-message")), 1)


class PolicyTest(unittest.TestCase):
    def test_policy_loads_and_groups_are_disjoint(self):
        policy = tg.load_policy(HERE / "policy.toml")
        self.assertEqual(policy["send-keys"], "deny")
        self.assertEqual(policy["ask-human"], "allow")
        self.assertEqual(policy["split-window"], "spawn")


if __name__ == "__main__":
    unittest.main()
