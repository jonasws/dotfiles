#!/usr/bin/env python3
"""PreToolUse hook for Bash: keep tw ctl import and export inside the nono sandbox.

tabiew's remote control (tw ctl) has no authentication, and the target instance
does the work: import reads a file or URL, export writes a file, both with the
permissions of the tabiew process. The user's tabiew runs outside nono, so a
sandboxed agent could read a file nono denies it (import, then rows), write one
(export), or fetch a URL past nono's proxy, by asking that tabiew to.

Inside nono (NONO_CAP_FILE set), this hook denies:

  import  a URL, a relative path (tabiew resolves it against its own folder,
          not the caller's), or a path this sandbox cannot open for reading
  export  a path outside $TMPDIR/tabiew, or a target there that is a symlink, a
          hard link or not a regular file
  either  inside $(...), backticks, eval or a subshell, where the path cannot be
          read off the command; or run from a script file named on the command line

The read check runs here, inside the same sandbox, so it opens the path the way
the agent itself would. The other tw ctl commands (rows, schema, filter, sql,
...) stay allowed: polars SQL in tabiew 0.16 has no file-reading table functions.

Not covered: a time-of-check race (swapping a symlink in after this check), and
a program that speaks tabiew's iceoryx2 protocol itself. Outside nono the hook
does nothing: there the agent has the user's permissions anyway.

`python3 -I tabiew-ctl-guard.py --self-test` checks the cases below.
"""

import importlib.util
import json
import os
import re
import stat
import sys

# nono's TMPDIR (liflig-claude.json) is writable inside the sandbox and readable outside it.
EXPORT_DIR = os.path.join(os.environ.get("TMPDIR") or "/tmp", "tabiew")
VALUE_FLAGS = {"--pid", "--separator", "--quote-char", "--max-rows", "--sqlite-key", "--widths",
               "--separator-length"}
SCRIPT = re.compile(r"\.(sh|bash|fish|zsh|py|nu)$")
MENTION = re.compile(r"\bctl\b[\s\S]*\b(import|export)\b")


def load_cmdshape():
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "cmdshape.py")
    spec = importlib.util.spec_from_file_location("cmdshape", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def can_read(path):
    try:
        with open(path, "rb") as f:
            f.read(0)
        return True
    except OSError:
        return False


def positionals(args):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in VALUE_FLAGS:
            skip = True
        elif not a.startswith("-"):
            out.append(a)
    return out


def expand(path):
    """The hook shares the agent shell's environment, so $TMPDIR and ~ mean the same here."""
    return os.path.expanduser(re.sub(r"\$\{?TMPDIR\}?", lambda _: os.environ.get("TMPDIR") or "/tmp", path))


def check_import(path, reader):
    if "://" in path:
        return "tw ctl import of a URL: the target tabiew fetches it outside the sandbox's network proxy. Download it yourself and import the file."
    if not os.path.isabs(path):
        return "tw ctl import with a relative path: tabiew resolves it against its own folder. Pass an absolute path."
    if not reader(path):
        return f"tw ctl import of {path}: this sandbox cannot read it, and the target tabiew runs outside the sandbox. Import only files you can read yourself."
    return None


def check_export(path, cwd):
    full = path if os.path.isabs(path) else os.path.join(cwd or os.getcwd(), path)
    base = os.path.realpath(EXPORT_DIR)
    parent = os.path.realpath(os.path.dirname(full))
    if parent != base and not parent.startswith(base + os.sep):
        return f"tw ctl export writes with tabiew's permissions, outside the sandbox. Export into $TMPDIR/tabiew/ ({EXPORT_DIR}; mkdir -p it first), then copy the file where it is needed."
    if os.path.lexists(full):
        st = os.lstat(full)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            return f"tw ctl export to {full}: it exists and is a symlink, hard link or not a regular file. Pick a new file name."
    return None


def check(command, cwd, sandboxed, reader=can_read):
    """Return a deny reason, or None to let the command through."""
    if not sandboxed or not MENTION.search(command):
        return None
    cs = load_cmdshape()
    res = cs.command_segments(command)
    hit = False
    for seg in res["segments"]:
        argv = seg["argv"]
        if os.path.basename(argv[0]) != "tw":
            if any(SCRIPT.search(a) and os.path.isfile(os.path.join(cwd or "", a)) and
                   MENTION.search(open(os.path.join(cwd or "", a), errors="replace").read())
                   for a in argv[1:]):
                return "A script that runs tw ctl import or export: run those as plain commands so their paths can be checked."
            continue
        args = argv[1:]
        if args[:1] != ["ctl"] or len(args) < 2 or args[1] not in ("import", "export"):
            continue
        if "-h" in args or "--help" in args:
            continue
        hit = True
        pos = [expand(p) for p in positionals(args[3:])]
        if len(pos) != 1:
            return "tw ctl " + args[1] + ": could not tell which path it names. Write it as tw ctl " + args[1] + " <format> --pid <pid> <path>."
        why = check_import(pos[0], reader) if args[1] == "import" else check_export(pos[0], cwd)
        if why:
            return why
    if (res["odd"] or res["error"]) and (hit or MENTION.search(command)):
        return "tw ctl import/export inside $(...), backticks, eval or a subshell: write it as a plain command so its path can be checked."
    return None


def main():
    if "--self-test" in sys.argv:
        return self_test()
    data = json.load(sys.stdin)
    if data.get("tool_name") != "Bash":
        return 0
    command = (data.get("tool_input") or {}).get("command") or ""
    why = check(command, data.get("cwd"), bool(os.environ.get("NONO_CAP_FILE")))
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": why,
        }}))
    return 0


def self_test():
    readable = {"/ok/data.csv"}
    reader = lambda p: p in readable  # noqa: E731
    e = EXPORT_DIR
    cases = [
        ("tw ctl rows --pid 1", True),
        ("tw ctl sql --pid 1 'SELECT 1'", True),
        ("tw ctl import csv --help", True),
        ("tw ctl import csv --pid 1 /ok/data.csv --separator ';'", True),
        ("tw ctl import csv --pid 1 /secret/x.csv", False),
        ("tw ctl import csv --pid 1 data.csv", False),
        ("tw ctl import csv --pid 1 https://example.com/x.csv", False),
        ("cd /x && tw ctl import json --pid=1 /secret/x.json", False),
        ("bash -c 'tw ctl import csv --pid 1 /secret/x.csv'", False),
        ("env A=1 tw ctl import csv --pid 1 /secret/x.csv 2>/dev/null", False),
        (f"tw ctl export csv --pid 1 {e}/out.csv", True),
        ('tw ctl export csv --pid 1 "$TMPDIR/tabiew/out.csv"', True),
        ("tw ctl export csv --pid 1 ${TMPDIR}/tabiew/out.csv", True),
        ('tw ctl export csv --pid 1 "$TMPDIR/out.csv"', False),
        (f"tw ctl export csv --pid 1 {e}/../out.csv", False),
        ("tw ctl export parquet --pid 1 /Users/x/.zshrc", False),
        ("tw ctl export csv --pid 1 $(echo /x)", False),
        ("rg -n 'tw ctl import' README.md", True),
        ("git log --oneline", True),
    ]
    bad = 0
    for cmd, allowed in cases:
        got = check(cmd, "/tmp", True, reader) is None
        if got != allowed:
            bad += 1
            print(f"FAIL {'allow' if allowed else 'deny'} expected: {cmd}")
    if check("tw ctl import csv --pid 1 /secret/x.csv", "/tmp", False, reader) is not None:
        bad += 1
        print("FAIL outside nono should allow")
    print(f"{len(cases) + 1 - bad}/{len(cases) + 1} ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
