// The parts of the review mod that need no window: what counts as a request,
// and what to do with one. Everything in a request was written by a sandboxed
// agent, so it is matched against a pattern before it is used, and
// scripts/review-viewer checks the folder again.
//
// A request is an OSC 7501 record in the agent's own terminal (written by
// scripts/review):
//   id     review/<epoch seconds>-<16 hex>
//   app    review
//   title  the ref to review, empty for the working tree
//   msg    the folder

const ID = /^review\/(\d{10})-([0-9a-f]{16})$/;
const REF = /^[A-Za-z0-9_@][A-Za-z0-9_@.\/{}^~+-]*$/;
const MAX_AGE_S = 20;

export const validRef = (ref) => ref === "" || (ref.length <= 190 && REF.test(ref));

// null for a record that is none of ours or too old: records outlive the
// script that wrote them, also across a restart of the app.
export function parse(id, record, nowMs) {
  const m = ID.exec(id);
  if (!m || record?.app !== "review") return null;
  const age = nowMs / 1000 - Number(m[1]);
  if (age > MAX_AGE_S || age < -5) return null;
  return { key: `${m[1]}-${m[2]}`, ref: record.title ?? "", folder: record.msg ?? "" };
}

// Every request in the terminals of this machine that `seen` does not hold.
export function pending(terminals, seen, nowMs) {
  const out = [];
  for (const t of terminals) {
    if (t.state !== "live" || t.address.includes("/")) continue;
    for (const [id, record] of Object.entries(t.records ?? {})) {
      const r = parse(id, record, nowMs);
      if (r && !seen.has(r.key)) out.push({ ...r, agent: t.address });
    }
  }
  return out;
}

const refused = (why) => `refused ${String(why).replace(/\s+/g, " ").trim().slice(0, 300)}`;

// Where an agent's terminal is shown, as the ids hc labels take.
export function placeOf(agent, panes, spaces) {
  const tab = panes.find((p) => p.terminal === agent)?.tab;
  const space = tab && spaces.find((s) => !s.machine && s.tabs.some((c) => c.id === tab));
  return space ? { tab, space: space.id } : null;
}

// Opens the viewer for one request and returns the answer for the agent.
//   exec(cmd, args), hc(args) -> { code, stdout, stderr }; viewer: its path;
//   place(agent) -> placeOf(...)
// One viewer per agent: asking again finds it, and a loop cannot fill the tab.
export async function serve(req, { exec, hc, viewer, place }) {
  if (!validRef(req.ref)) return refused("that is not a ref this accepts (no URLs, PRs or options)");
  if (!req.folder.startsWith("/")) return refused("the folder is not an absolute path");
  const check = await exec(viewer, ["--check", req.folder, req.ref]);
  if (check.code !== 0) return refused(check.stderr || "the folder or ref was not accepted");
  const root = check.stdout.replace(/\n$/, "");

  const list = await hc(["ls", "--json"]);
  if (list.code !== 0) return refused(list.stderr || "hc ls failed");
  const open = JSON.parse(list.stdout).terminals.find((t) => t.state === "live" && t.labels?.["review.agent"] === req.agent);
  if (open) {
    const [at, ref] = [open.labels["review.root"], open.labels["review.ref"] ?? ""];
    if (at === root && ref === req.ref) return `already ${open.address}`;
    return refused(`a review of ${at} (${ref || "working tree"}) is open beside you: ask the user to quit it first`);
  }

  // After the check: the tab may have closed meanwhile.
  const at = place(req.agent);
  if (!at) return refused("your terminal has no pane in the window");
  // The labels put it in the agent's tab, split off its last pane, without
  // taking the keyboard from whatever the user is typing in.
  const run = await hc([
    "run", "--bg", "--json", "--no-parent", "--rm", "--cwd", root,
    "--label", `herdr.space=${at.space}`, "--label", `herdr.tab=${at.tab}`,
    "--label", `review.agent=${req.agent}`, "--label", `review.root=${root}`, "--label", `review.ref=${req.ref}`,
    "--", viewer, root, req.ref, req.agent,
  ]);
  if (run.code !== 0) return refused(run.stderr || "hc run failed");
  return `open ${JSON.parse(run.stdout).address}`;
}
