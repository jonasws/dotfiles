#!/usr/bin/env python3
"""Harvest the public docs that agents and the user looked up into a manifest.

Sources: atuin shell history and Claude Code transcripts. Nothing is fetched.
Output: JSONL, one record per (kind, key), each marked kept or dropped.
"""
import argparse
import fnmatch
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path.home()
HOSTS_FILE = Path(__file__).resolve().parent / "docs-hosts.txt"
DEFAULT_OUT = HOME / ".local/share/docs-library/manifest.jsonl"
TRANSCRIPTS = HOME / ".claude/projects"
ATUIN_TERMS = ["read-page.sh", "exa.sh", "context7.sh", "github.sh"]
SEP = "\x1f"

URL_RE = re.compile(r"https?://[^\s\"'<>\\|^`]+")
TRAIL = ")]}.,;:'\"`!?*>"
SCRIPT_RE = re.compile(r"read-page\.sh|exa\.sh|context7\.sh|github\.sh")
CLONE_RE = re.compile(
    r"github\.sh['\"]?\s+clone\s+-o\s+(?:'[^']*'|\"[^\"]*\"|\S+)\s+"
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:\s+([A-Za-z0-9_.][A-Za-z0-9_./-]*))?(?=[\s;|&)\"']|$)")
C7_NAMES = "libraryId|libraryName|library|query"
C7_ARG_RE = re.compile(
    rf"'({C7_NAMES})=([^']*)'|\"({C7_NAMES})=([^\"]*)\"|(?<![\w-])({C7_NAMES})=([^\s'\"]+)")

PRIVATE_HOST_RE = re.compile(
    r"cargonet|vydev|atlassian|capraconsulting|capragroup|localhost|"
    r"(^|\.)local$|(^|\.)internal$|(^|\.)invalid$|^\d{1,3}(\.\d{1,3}){3}$|"
    r"schemas\.xmlsoap\.org", re.I)
XML_NS_HOSTS = re.compile(r"^(www\.w3\.org|schemas\.\w+\.\w+|ns\.adobe\.com|purl\.org|xmlns\.\w+\.\w+)$", re.I)
PRIVATE_ORGS = {"nsbno", "capralifecycle", "jonasws"}
GITHUB_HOSTS = {"github.com", "raw.githubusercontent.com", "api.github.com", "gist.github.com"}
SECRET_QUERY_RE = re.compile(r"(^|&)(\w*token\w*|\w*key\w*|sig|signature|x-amz[\w-]*|code|state|password\w*)=", re.I)


def load_allowlist():
    rules = []
    if HOSTS_FILE.exists():
        for line in HOSTS_FILE.read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                host, _, prefix = line.partition("/")
                rules.append((host.lower(), "/" + prefix if prefix else ""))
    return rules


def clean_url(u):
    u = u.split("#", 1)[0]
    u = u.rstrip(TRAIL)
    return re.split(r"['\"]", u, maxsplit=1)[0].rstrip(TRAIL)


def valid_url(u):
    # Placeholders, and regex patterns an agent grepped for, are not pages.
    if re.search(r"[$\{\}\[\]*()|^<>]", u) or "\\" in u:
        return None
    try:
        p = urlsplit(u)
        host = p.hostname
    except ValueError:
        return None
    if not host or "." not in host:
        return None
    return u


def urls_in(text):
    for m in URL_RE.findall(text):
        u = valid_url(clean_url(m))
        if u:
            yield u


class Agg:
    def __init__(self):
        self.d = {}

    def add(self, kind, key, host, ts, session, cwd, source):
        r = self.d.get((kind, key))
        if r is None:
            r = self.d[(kind, key)] = {
                "kind": kind, "key": key, "host": host, "uses": 0,
                "sessions": set(), "first_seen": None, "last_seen": None,
                "sources": set(), "sample_cwds": [],
            }
        r["uses"] += 1
        if session:
            r["sessions"].add(session)
        if ts:
            if not r["first_seen"] or ts < r["first_seen"]:
                r["first_seen"] = ts
            if not r["last_seen"] or ts > r["last_seen"]:
                r["last_seen"] = ts
        r["sources"].add(source)
        if cwd and cwd not in r["sample_cwds"] and len(r["sample_cwds"]) < 3:
            r["sample_cwds"].append(cwd)


def extract_from_text(text, emit, tool):
    """emit(kind, key, host, source)"""
    for u in urls_in(text):
        emit("url", u, urlsplit(u).hostname.lower(), tool)
    if "github.sh" in text:
        for m in CLONE_RE.finditer(text):
            repo, ref = m.group(1), m.group(2)
            if "$" in repo:
                continue
            emit("repo", repo + ("@" + ref if ref and "$" not in ref else ""), "github.com", tool)
    if "context7.sh" in text:
        # One key per call, so a library and its query stay together.
        for call in text.split("context7.sh")[1:]:
            call = re.split(r"\n|;|&&|\|\|", call, maxsplit=1)[0]
            args = []
            for m in C7_ARG_RE.finditer(call):
                g = [x for x in m.groups() if x is not None]
                val = g[1].split("`")[0].rstrip(TRAIL) if len(g) == 2 else ""
                if val and "$" not in val:
                    args.append(g[0] + "=" + val)
            if args:
                emit("context7", " ".join(sorted(args)), "context7", tool)


def harvest_atuin(agg, since):
    for term in ATUIN_TERMS:
        cmd = ["atuin", "search", "--search-mode", "fulltext", "--include-duplicates",
               "--limit", "200000", "--print0", "--timezone", "UTC",
               "--format", "{time}" + SEP + "{directory}" + SEP + "{command}", term]
        if since:
            cmd += ["--after", since]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"atuin search {term} failed: {e}", file=sys.stderr)
            continue
        for row in out.split("\0"):
            parts = row.split(SEP, 2)
            if len(parts) != 3:
                continue
            ts, cwd, command = parts
            ts = ts.strip().replace(" ", "T")
            if not SCRIPT_RE.search(command):
                continue
            extract_from_text(
                command,
                lambda k, key, host, src, ts=ts, cwd=cwd: agg.add(k, key, host, ts, None, cwd, "atuin"),
                "atuin")


def harvest_transcripts(agg, since):
    for path in sorted(TRANSCRIPTS.rglob("*.jsonl")):
        session = path.stem
        try:
            fh = path.open("r", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"tool_use"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                msg = obj.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
                if not isinstance(content, list):
                    continue
                ts = obj.get("timestamp")
                if since and ts and ts[:10] < since:
                    continue
                cwd = obj.get("cwd")
                for item in content:
                    if not isinstance(item, dict) or item.get("type") != "tool_use":
                        continue
                    name = item.get("name", "")
                    inp = item.get("input") or {}
                    if not isinstance(inp, dict):
                        continue

                    def emit(kind, key, host, src, name=name):
                        agg.add(kind, key, host, ts, session, cwd, "transcript:" + name)

                    def emit_url(u, name=name):
                        u = valid_url(clean_url(u)) if isinstance(u, str) else None
                        if u:
                            emit("url", u, urlsplit(u).hostname.lower(), name)

                    if name == "WebFetch":
                        emit_url(inp.get("url"))
                    elif name == "mcp__exa__web_fetch_exa":
                        urls = inp.get("urls") or []
                        for u in (urls if isinstance(urls, list) else [urls]):
                            emit_url(u)
                    elif name == "mcp__aws-knowledge__aws___read_documentation":
                        emit_url(inp.get("url"))
                        for r in inp.get("requests") or []:
                            if isinstance(r, dict):
                                emit_url(r.get("url"))
                    elif name in ("Bash", "REPL"):
                        text = inp.get("command") if name == "Bash" else inp.get("code")
                        if isinstance(text, str) and SCRIPT_RE.search(text):
                            extract_from_text(text, emit, name)


def classify(rec, allow):
    kind, key, host = rec["kind"], rec["key"], rec["host"]
    if kind == "context7":
        return "kept", "context7"
    if kind == "repo":
        if key.split("/", 1)[0].lower() in PRIVATE_ORGS:
            return "dropped", "private-org"
        return "kept", "public-repo"
    p = urlsplit(key)
    path = p.path or "/"
    if PRIVATE_HOST_RE.search(host) or XML_NS_HOSTS.match(host):
        return "dropped", "private-host"
    if host in GITHUB_HOSTS:
        seg = path.strip("/").lower().split("/")
        if seg[0] in PRIVATE_ORGS or (host == "api.github.com" and len(seg) > 1
                                      and seg[0] == "repos" and seg[1] in PRIVATE_ORGS):
            return "dropped", "private-org"
    if p.query and SECRET_QUERY_RE.search(p.query):
        return "dropped", "secret-query"
    if "/scratchpad/" in path or path.startswith("/Users/"):
        return "dropped", "local-path"
    for h, prefix in allow:
        if fnmatch.fnmatch(host, h) and (not prefix or path.startswith(prefix)):
            return "kept", "allowlisted"
    return "dropped", "not-allowlisted"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--since", help="YYYY-MM-DD")
    ap.add_argument("--no-atuin", action="store_true")
    ap.add_argument("--no-transcripts", action="store_true")
    a = ap.parse_args()

    agg = Agg()
    if not a.no_atuin:
        harvest_atuin(agg, a.since)
    if not a.no_transcripts:
        harvest_transcripts(agg, a.since)

    allow = load_allowlist()
    records = []
    for r in agg.d.values():
        status, reason = classify(r, allow)
        records.append({
            "kind": r["kind"], "key": r["key"], "host": r["host"],
            "status": status, "reason": reason, "uses": r["uses"],
            "sessions": len(r["sessions"]),
            "first_seen": r["first_seen"], "last_seen": r["last_seen"],
            "sources": sorted(r["sources"]), "sample_cwds": r["sample_cwds"],
        })
    records.sort(key=lambda r: r["last_seen"] or "", reverse=True)
    records.sort(key=lambda r: r["uses"], reverse=True)

    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    summary(records, out, allow)


def summary(records, out, allow):
    print(f"manifest: {out}  ({len(records)} records, {len(allow)} allowlist rules)")
    by = Counter((r["kind"], r["status"]) for r in records)
    print("\nkind/status totals")
    for (k, s), n in sorted(by.items()):
        print(f"  {k:10} {s:8} {n}")

    def host_table(status, title, with_reason):
        cnt, uses, reasons = Counter(), Counter(), defaultdict(Counter)
        for r in records:
            if r["status"] == status and r["kind"] == "url":
                cnt[r["host"]] += 1
                uses[r["host"]] += r["uses"]
                reasons[r["host"]][r["reason"]] += 1
        print(f"\n{title}")
        for h, n in sorted(cnt.items(), key=lambda x: (-uses[x[0]], x[0]))[:25]:
            extra = "  " + ",".join(reasons[h]) if with_reason else ""
            print(f"  {h:45} urls={n:<5} uses={uses[h]}{extra}")

    host_table("kept", "top kept hosts", False)
    host_table("dropped", "top dropped hosts", True)

    print("\ntop kept URLs by uses")
    for r in [r for r in records if r["status"] == "kept" and r["kind"] == "url"][:20]:
        print(f"  {r['uses']:5}  {r['key']}")


if __name__ == "__main__":
    main()
