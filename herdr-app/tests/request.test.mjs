// node --test. request.js is an ES module without a package.json to say so.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../mods/review/request.js", import.meta.url), "utf8");
const { parse, pending, placeOf, serve, validRef } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

const NOW = 1_800_000_000_000;
const id = (age = 0, hex = "0123456789abcdef") => `review/${NOW / 1000 - age}-${hex}`;
const rec = (title = "main...-", msg = "/w/repo") => ({ state: "idle", app: "review", title, msg });

test("only a fresh, well-formed record counts", () => {
  assert.equal(parse(id(), rec(), NOW).ref, "main...-");
  assert.equal(parse(id(), { state: "idle", app: "review", msg: "/w" }, NOW).ref, "", "hc leaves out an empty title");
  assert.equal(parse(id(21), rec(), NOW), null);
  assert.equal(parse(id(-6), rec(), NOW), null);
  assert.equal(parse(id(), { ...rec(), app: "x" }, NOW), null);
  for (const bad of ["review/1-2", `${id()}/x`, "review/../../x", ""]) assert.equal(parse(bad, rec(), NOW), null);
});

test("pending skips handled, finished and remote terminals", () => {
  const t = (address, state = "live") => ({ address, state, records: { [id()]: rec() } });
  assert.deepEqual(pending([t("t1"), t("mac/t2"), t("t3", "finished"), { address: "t4", state: "live" }], new Set(), NOW).map((r) => r.agent), ["t1"]);
  assert.equal(pending([t("t1")], new Set([id().slice(7)]), NOW).length, 0);
});

test("refs: revisions pass, options, URLs and PRs do not", () => {
  for (const ok of ["", "main...-", "HEAD~3..HEAD", "@{u}...-", "origin/main", "v1.2^"]) assert.ok(validRef(ok), ok);
  for (const no of ["-x", "--pr=1", "https://github.com/a/b/pull/1", "a/b#1", "a b", "$(x)", "HEAD:f", "a\nb", "x".repeat(191)]) assert.ok(!validRef(no), no);
});

test("placeOf finds the tab and local space of a terminal", () => {
  const panes = [{ terminal: "t1", tab: "b" }, { terminal: "t2", tab: "r" }];
  const spaces = [{ id: "s", machine: null, tabs: [{ id: "a" }, { id: "b" }] }, { id: "m/s", machine: "m", tabs: [{ id: "r" }] }];
  assert.deepEqual(placeOf("t1", panes, spaces), { tab: "b", space: "s" });
  assert.equal(placeOf("t2", panes, spaces), null);
  assert.equal(placeOf("t9", panes, spaces), null);
});

const ok = (stdout) => ({ code: 0, stdout, stderr: "" });
function world({ terminals = [], check = ok("/w/repo\n"), at = { tab: "b", space: "s" } } = {}) {
  const calls = [];
  return {
    calls,
    viewer: "/v",
    place: () => at,
    exec: async (...a) => (calls.push(a), check),
    hc: async (a) => (calls.push(a), ok(JSON.stringify(a[0] === "ls" ? { terminals } : { address: "t9" }))),
  };
}
const req = { key: "k", agent: "t1", ref: "main...-", folder: "/w/repo/sub" };

test("opens the checked root, and names the agent it answers to", async () => {
  const w = world();
  assert.equal(await serve(req, w), "open t9");
  assert.deepEqual(w.calls[0], ["/v", ["--check", "/w/repo/sub", "main...-"]]);
  const run = w.calls.at(-1);
  assert.deepEqual(run.slice(run.indexOf("--")), ["--", "/v", "/w/repo", "main...-", "t1"]);
  assert.ok(run.includes("herdr.tab=b") && run.includes("herdr.space=s"));
});

test("one viewer per agent", async () => {
  const open = (labels) => world({ terminals: [{ address: "t5", state: "live", labels: { "review.agent": "t1", "review.root": "/w/repo", ...labels } }] });
  assert.equal(await serve(req, open({ "review.ref": "main...-" })), "already t5");
  assert.match(await serve(req, open({ "review.ref": "" })), /^refused .*working tree/);
  assert.equal(await serve(req, world({ terminals: [{ address: "t5", state: "live", labels: { "review.agent": "t2" } }] })), "open t9");
});

test("refusals start nothing, and stay one line", async () => {
  for (const [r, w] of [
    [{ ...req, ref: "--pr=1" }, world()],
    [{ ...req, folder: "rel" }, world()],
    [req, world({ at: null })],
    [req, world({ check: { code: 3, stdout: "", stderr: "no\nsuch folder" } })],
  ]) {
    const answer = await serve(r, w);
    assert.match(answer, /^refused [^\n]+$/);
    assert.ok(!w.calls.some((c) => c[0] === "run"));
  }
});
