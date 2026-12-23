"""scripts/review and scripts/review-viewer against real git repos and a pty.

HOME is a temporary folder, so the roots in nono/sandboxed-roots point into it.
hc, mise and lumiere are stand-ins; the herdr app is played by the test.
"""

import base64
import fcntl
import hashlib
import json
import os
import pty
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(os.path.realpath(tmp.name))
        self.env = {
            "HOME": str(self.home), "PATH": f"{self.home}/bin:{os.environ['PATH']}", "HC_TERMINAL_ID": "t7",
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "AGENT_HARNESS": "tester",
            "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@b", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@b",
        }
        self.repo = self.make_repo(self.home / "CX/app")

    def make_repo(self, path):
        path.mkdir(parents=True)
        self.git(path, "init", "-q", "-b", "main")
        (path / "f.txt").write_text("".join(f"line {i}\n" for i in range(1, 11)))
        self.git(path, "add", ".")
        self.git(path, "commit", "-qm", "one")
        return path

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def run_script(self, name, *args, cwd=None, **kw):
        return subprocess.run([SCRIPTS / name, *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, **kw)

    def check(self, folder, ref=""):
        return self.run_script("review-viewer", "--check", str(folder), ref)

    # --- review-viewer ---

    def test_check_prints_the_root(self):
        (self.repo / "sub").mkdir()
        for ref in ("", "HEAD", "main...-", "main..", "HEAD..main", "@", "HEAD^{commit}"):
            done = self.check(self.repo / "sub", ref)
            self.assertEqual((done.returncode, done.stdout), (0, f"{self.repo}\n"), (ref, done.stderr))

    def test_check_refuses_refs(self):
        for ref in ("-x", "--pr=1", "https://github.com/a/b/pull/1", "a b", "nope", "main..nope", "HEAD:f.txt", "$(id)"):
            self.assertEqual(self.check(self.repo, ref).returncode, 3, ref)

    def test_check_refuses_folders(self):
        outside = self.make_repo(self.home / "private")
        (self.repo / "link").symlink_to(outside)
        pointer = self.home / "CX/pointer"
        pointer.mkdir()
        (pointer / ".git").write_text(f"gitdir: {outside}/.git\n")
        plain = self.home / "CX/plain"
        plain.mkdir()
        moved = self.make_repo(self.home / "CX/moved")
        self.git(moved, "config", "core.worktree", str(outside))
        for folder in (outside, self.repo / "link", self.repo / "../../private", pointer, plain, moved, self.home / "CX", self.home / "gone"):
            done = self.check(folder)
            self.assertEqual((done.returncode, done.stdout), (3, ""), folder)

    def test_check_accepts_a_worktree(self):
        tree = self.home / "CX/.worktrees/app/x"
        self.git(self.repo, "worktree", "add", "-q", str(tree))
        self.assertEqual(self.check(tree).stdout, f"{tree}\n")

    def test_viewer_command(self):
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        fakes = {
            "hc": "exit 0",
            # A shim would read the repo's config: mise may only run from the home folder.
            "mise": f'[ "$PWD" = "$HOME" ] && [ "$*" = "which lumiere" ] && echo "{bin_dir}/lumiere"',
            "lumiere": 'printf "%s\\n" "$PWD" "$EDITOR" "$(command -v hc)" "$@"',
        }
        for name, body in fakes.items():
            (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
            (bin_dir / name).chmod(0o755)
        done = self.run_script("review-viewer", str(self.repo), "main...-", "t7", cwd=self.home)
        cwd, editor, hc, *argv = done.stdout.splitlines()
        self.assertEqual(cwd, str(self.repo), done.stderr)
        self.assertTrue(editor.endswith("nvim-lite/nvim-lite") and os.access(editor, os.X_OK))
        self.assertEqual(hc, f"{bin_dir}/hc")
        self.assertEqual(argv, "--vcs git diff --agent-host herdr-core --agent-target t7 main...-".split())
        argv = self.run_script("review-viewer", str(self.repo), "", "t7").stdout.splitlines()[3:]
        self.assertEqual(argv[-1], "t7", "no empty argument for the working tree")
        self.assertEqual(self.run_script("review-viewer", str(self.repo), "", "--x").returncode, 3)

    # --- review open ---

    def open_on_a_pty(self, answer, *args):
        """Runs `review open`, answering its record as mods/review would."""
        master, slave = pty.openpty()
        self.env["AGENT_TTY"] = os.ttyname(slave)
        seen, answers = [], self.home / ".local/state/herdr-review"
        answers.mkdir(parents=True)

        def app():
            data = b""
            while b"state=clear" not in data or not data.endswith(b"\x1b\\"):
                data += os.read(master, 4096)
                m = re.search(rb"\x1b\]7501;state=idle:id=review/([^:]+):app=review:title=([^:]*):msg=([^:]*)\x1b\\", data)
                if m and not seen:
                    seen.append((m[1].decode(), base64.b64decode(m[2]).decode(), base64.b64decode(m[3]).decode()))
                    (answers / m[1].decode()).write_text(answer)
            seen.append(data)

        reader = threading.Thread(target=app, daemon=True)
        reader.start()
        # A new session: an agent's tool shells have no controlling terminal.
        done = self.run_script("review", "open", *args, start_new_session=True)
        reader.join(5)
        os.close(slave)
        os.close(master)
        return done, seen

    def test_open(self):
        done, (request, data) = self.open_on_a_pty("open t9\n", "main...-")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(request[0], r"^\d{10}-[0-9a-f]{16}$")
        self.assertEqual(request[1:], ("main...-", str(self.repo)))
        self.assertIn("--ref main...-", done.stdout)
        self.assertTrue(data.endswith(f"\x1b]7501;state=clear:id=review/{request[0]}\x1b\\".encode()))

    def test_open_refused(self):
        done, _ = self.open_on_a_pty("refused no such commit: x\n")
        self.assertEqual((done.returncode, done.stderr), (1, "review: no such commit: x\n"))

    def test_open_outside_herdr(self):
        del self.env["HC_TERMINAL_ID"]
        done = self.run_script("review", "open")
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"cd {self.repo} && lumiere diff", done.stderr)

    # --- review comment ---

    def store(self, key):
        base = self.home / ("Library/Application Support" if sys.platform == "darwin" else ".local/state") / "lumiere"
        digest = lambda s: hashlib.sha256(s.encode()).hexdigest()[:16]
        return base / digest(f"{self.repo}/.git") / "reviews" / f"{digest(key)}.json"

    def test_comment_on_lines(self):
        text = (self.repo / "f.txt").read_text().replace("line 5\n", "five\nfive and a half\n")
        (self.repo / "f.txt").write_text(text)
        done = self.run_script("review", "comment", "f.txt:5-6", "Why two?")
        self.assertEqual(done.returncode, 0, done.stderr)
        review = json.loads(self.store("branch:main").read_text())
        self.assertEqual((review["version"], review["repository"]), (2, f"{self.repo}/.git"))
        self.assertEqual(review["target"], {"kind": "branch", "name": "main"})
        thread = review["threads"][0]
        self.assertEqual(thread["id"], done.stdout.strip())
        self.assertEqual(thread["target"], {"kind": "line_range", "side": "new", "start_line": 5, "end_line": 6})
        self.assertEqual(thread["anchor_text"], "five\nfive and a half")
        self.assertEqual((thread["context_before"], thread["context_after"]), ("line 3\nline 4", "line 6\nline 7"))
        comment = thread["comments"][0]
        self.assertEqual([comment[k] for k in ("author", "author_name", "body", "state", "unread")], ["agent", "tester", "Why two?", "sent", True])

        self.run_script("review", "comment", "--old", "f.txt:5", input="From stdin")
        self.run_script("review", "comment", "f.txt", "Whole file")
        old, whole = json.loads(self.store("branch:main").read_text())["threads"][1:]
        self.assertEqual((old["target"]["side"], old["anchor_text"], old["comments"][0]["body"]), ("old", "line 5", "From stdin"))
        self.assertEqual((whole["target"], whole["anchor_text"]), ({"kind": "file"}, None))

    def test_comment_follows_the_ref(self):
        self.git(self.repo, "switch", "-qc", "feature")
        (self.repo / "f.txt").write_text("changed\n")
        self.git(self.repo, "commit", "-qam", "two")
        self.git(self.repo, "switch", "-q", "main")
        sha = self.git(self.repo, "rev-parse", "feature")
        for ref, key in (("main..feature", "branch:feature"), (sha, f"commit:{sha}"), ("feature..-", "branch:main")):
            done = self.run_script("review", "comment", "--ref", ref, "f.txt:1", "x")
            self.assertEqual(done.returncode, 0, (ref, done.stderr))
            self.assertTrue(self.store(key).exists(), ref)

    def test_comment_refusals(self):
        self.assertIn("no change", self.run_script("review", "comment", "f.txt:1", "x").stderr)
        (self.repo / "f.txt").write_text("one\n")
        self.assertIn("has 1 lines", self.run_script("review", "comment", "f.txt:2", "x").stderr)
        self.assertIn("outside", self.run_script("review", "comment", "../g:1", "x").stderr)
        self.assertEqual(self.run_script("review", "comment", "f.txt:1", " ").returncode, 2)
        file = self.store("branch:main")
        file.parent.mkdir(parents=True)
        file.write_text('{"version": 3, "threads": []}')
        self.assertIn("version 3", self.run_script("review", "comment", "f.txt:1", "x").stderr)
        self.assertEqual(file.read_text(), '{"version": 3, "threads": []}')

    def test_comment_keeps_the_rest_and_waits_for_the_lock(self):
        (self.repo / "f.txt").write_text("one\n")
        file = self.store("branch:main")
        file.parent.mkdir(parents=True)
        before = {"version": 2, "repository": "r", "target": {"kind": "branch", "name": "main"}, "last_seen_head": "h",
                  "threads": [{"id": "a"}], "viewed": {"files": {"f": {"fingerprint": "p", "viewed": True}}}}
        file.write_text(json.dumps(before))
        with open(file.with_suffix(".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            child = subprocess.Popen([SCRIPTS / "review", "comment", "f.txt:1", "x"], cwd=self.repo, env=self.env, stdout=subprocess.DEVNULL)
            time.sleep(0.7)
            self.assertIsNone(child.poll())
        self.assertEqual(child.wait(10), 0)
        after = json.loads(file.read_text())
        self.assertEqual([t["id"] for t in after["threads"]][0], "a")
        self.assertEqual(len(after["threads"]), 2)
        self.assertEqual({k: after[k] for k in ("viewed", "last_seen_head")}, {k: before[k] for k in ("viewed", "last_seen_head")})


if __name__ == "__main__":
    unittest.main()
