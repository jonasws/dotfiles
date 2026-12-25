#!/usr/bin/env python3
"""Export atuin's agent threads as funes turns files, one per thread.

Reads atuin rather than the harnesses' own transcripts, so what funes indexes
has been through atuin's redaction. funes stores text as written.

Output, under --out: turns/<atuin id>.funes.jsonl and state.json. Only threads
that changed since the last run are exported again. The funes session id is the
atuin id, so `atuin threads show <id>` opens what a funes hit names.

Format: https://github.com/huggingface/funes/blob/main/docs/funes-jsonl.md
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_OUT = Path.home() / ".local/share/atuin-funes"
# funes's own integration calls Claude Code "claude"; its docs and --harness do too.
HARNESS = {"claude-code": "claude"}


def atuin(*args):
    p = subprocess.run(["atuin", "threads", *args, "--style", "ndjson"],
                       capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or f"atuin exited {p.returncode}")
    return [json.loads(line) for line in p.stdout.split("\n") if line.strip()]


def parse_ts(ts):
    # Python before 3.11 reads neither Z nor nanoseconds.
    ts = re.sub(r"(\.\d{1,6})\d*", lambda m: m[1].ljust(7, "0"), ts)
    return datetime.fromisoformat(re.sub(r"Z$", "+00:00", ts))


def utc(ts):
    return parse_ts(ts).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def to_blocks(content, tools, tool_output=True):
    """One funes block per atuin block. A chunk's id comes from its block's
    position, so what is left out stays as an empty block, which funes skips."""
    blocks = []
    for c in content:
        kind = c.get("type")
        block = {"block_type": "text", "text": ""}
        if kind in ("text", "summary", "error"):
            block["text"] = c["text"]
        elif kind == "tool_call":
            tools[c["id"]] = c["name"]
            block = {"block_type": "tool_use", "text": c["input"],
                     "tool_name": c["name"], "tool_use_id": c["id"]}
        elif kind == "tool_result" and tool_output and c["content"]:
            block = {"block_type": "tool_result", "text": c["content"],
                     "tool_use_id": c["tool_use_id"], "is_error": c["is_error"]}
            if tools.get(c["tool_use_id"]):
                block["tool_name"] = tools[c["tool_use_id"]]
        # Left empty: thinking (atuin keeps only a token count) and patch (the
        # edit is in its tool call already).
        blocks.append(block)
    return blocks


def to_turns(session, messages, seqs, tool_output=True):
    """The thread's turns. `seqs` maps message id to seq and is added to: a
    number once given is kept, also when an earlier message is deleted."""
    turns, tools = [], {}
    following = max(seqs.values(), default=-1) + 1
    harness = HARNESS.get(session["harness"], session["harness"])
    for m in messages:
        if not m["content"]:
            continue
        if m["id"] not in seqs:
            seqs[m["id"]] = following
            following += 1
        turn = {"session_id": session["atuin_id"], "turn_uuid": m["id"],
                "seq": seqs[m["id"]], "ts": utc(m["timestamp"]),
                "role": m["role"] or "unknown",
                "harness": re.sub(r"[^a-z0-9_-]", "-", harness.lower()),
                "blocks": to_blocks(m["content"], tools, tool_output)}
        cwd = m.get("cwd") or session.get("cwd")
        if cwd:
            turn["cwd"] = cwd
        if (m.get("model") or "").strip():
            turn["model"] = m["model"]
        turns.append(turn)
    return turns


def write_atomic(path, text):
    # funes rejects a directory holding a .jsonl it cannot read whole.
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def export(a):
    out = Path(a.out).expanduser()
    turns_dir = out / "turns"
    os.umask(0o077)
    turns_dir.mkdir(parents=True, exist_ok=True)
    state_file = out / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}

    threads = atuin("list")
    if not threads:
        raise RuntimeError("atuin lists no threads; nothing exported")
    threads.sort(key=lambda t: parse_ts(t["updated_at"]), reverse=True)
    settled = datetime.now(timezone.utc) - timedelta(minutes=a.settle)
    chosen = [t for t in threads if not a.since or t["updated_at"][:10] >= a.since]
    chosen = chosen[:a.limit]

    exported = unchanged = active = turns_total = removed = failed = 0
    for t in chosen:
        tid = t["atuin_id"]
        path = turns_dir / f"{tid}.funes.jsonl"
        old = state.get(tid, {})
        stamp = [t["updated_at"], t["message_count"], a.tool_output]
        if old.get("stamp") == stamp and path.exists():
            unchanged += 1
            continue
        # funes never re-reads a turn it holds, so a reply still being written
        # would stay cut off.
        if parse_ts(t["updated_at"]) > settled:
            active += 1
            continue
        try:
            messages = [e for e in atuin("show", tid) if e["kind"] == "message"]
            seqs = dict(old.get("seqs", {}))
            turns = to_turns(t, messages, seqs, a.tool_output)
        except (RuntimeError, KeyError, ValueError) as e:
            print(f"atuin-funes: {tid}: {type(e).__name__}: {e}", file=sys.stderr)
            failed += 1
            continue
        gone = set(old.get("live", [])) - {x["turn_uuid"] for x in turns}
        removed += len(gone)
        write_atomic(path, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in turns))
        state[tid] = {"stamp": stamp, "seqs": seqs, "live": [x["turn_uuid"] for x in turns]}
        write_atomic(state_file, json.dumps(state))
        exported += 1
        turns_total += len(turns)

    # Threads deleted in atuin: drop the copy, keep the numbering.
    listed = {t["atuin_id"] for t in threads}
    for path in turns_dir.glob("*.funes.jsonl"):
        tid = path.name.removesuffix(".funes.jsonl")
        if tid in state and tid not in listed:
            removed += len(state[tid]["live"])
            path.unlink()
            state[tid].update(stamp=None, live=[])
    write_atomic(state_file, json.dumps(state))

    print(f"atuin-funes: {exported} threads exported ({turns_total} turns), "
          f"{unchanged} unchanged, {active} still active, {failed} failed -> {turns_dir}")
    if removed:
        print(f"atuin-funes: {removed} exported turns are now deleted in atuin, but funes only "
              "appends: rebuild its index to drop them (README, funes)", file=sys.stderr)
    return 1 if failed else 0


def self_test():
    session = {"atuin_id": "t1", "harness": "claude-code", "cwd": "/repo"}

    def msg(i, role, *content):
        return {"id": i, "role": role, "timestamp": "2026-12-01T11:00:00.123456789+01:00",
                "content": list(content)}
    messages = [
        msg("m0", "attachment"),
        msg("m1", "user", {"type": "text", "text": "hei"}),
        msg("m2", "assistant", {"type": "thinking", "text": "Reasoned"},
            {"type": "tool_call", "id": "c1", "name": "Bash", "input": "{}"}),
        msg("m3", "tool", {"type": "tool_result", "tool_use_id": "c1", "content": "out",
                           "is_error": True}),
    ]
    seqs = {}
    turns = to_turns(session, messages, seqs)
    assert [(t["turn_uuid"], t["seq"]) for t in turns] == [("m1", 0), ("m2", 1), ("m3", 2)]
    assert turns[0]["ts"] == "2026-12-01T10:00:00.123456Z", turns[0]["ts"]
    assert turns[0]["harness"] == "claude" and turns[0]["cwd"] == "/repo"
    assert turns[1]["blocks"][0] == {"block_type": "text", "text": ""}
    assert turns[1]["blocks"][1]["block_type"] == "tool_use"
    assert turns[2]["blocks"][0]["tool_name"] == "Bash" and turns[2]["blocks"][0]["is_error"]
    # A deleted message leaves a gap; later ones keep their numbers.
    later = to_turns(session, [messages[1], messages[3], msg("m4", "user", {"type": "text", "text": "x"})], seqs)
    assert [t["seq"] for t in later] == [0, 2, 3]
    # Without tool output the block keeps its place.
    quiet = to_turns(session, messages, {}, tool_output=False)
    assert quiet[2]["blocks"] == [{"block_type": "text", "text": ""}]
    print("ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--limit", type=int, help="only the N most recently updated threads")
    ap.add_argument("--since", metavar="YYYY-MM-DD", help="only threads updated on or after this day")
    ap.add_argument("--settle", type=int, default=10, metavar="MIN",
                    help="skip threads updated in the last MIN minutes (default 10)")
    ap.add_argument("--no-tool-output", dest="tool_output", action="store_false",
                    help="leave out what tools returned; it can be added later, not taken back")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    try:
        return export(a)
    except (RuntimeError, OSError) as e:
        print(f"atuin-funes: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
