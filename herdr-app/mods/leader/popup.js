// Programs that open over the window in a dialog around a terminal, started
// in the folder of the pane the key was pressed in. The dialog closes itself
// when the program exits. A program that picks something (a repo, a worktree,
// files for the pane) writes it to $HERDR_APP_PICK as "<kind>\t<value>" lines,
// which act on once its terminal is gone.

import { hc, exec, focused, agents, spaces, terminals, home, openOverlay, readTextFile, run, notify } from "herdr";

const SCRIPTS = "~/.config/herdr-app/scripts";

export const POPUPS = {
  lazygit: { cmd: "~/.config/herdr/scripts/lazygit-popup.sh status" },
  "lazygit-log": { cmd: "~/.config/herdr/scripts/lazygit-popup.sh log" },
  yazi: { cmd: "~/.config/herdr/scripts/yazi-popup.sh" },
  "yazi-pick": { cmd: `${SCRIPTS}/yazi-pick.sh` },
  repos: { cmd: "tv git-repos", width: 0.9 },
  worktrees: { cmd: "tv git-worktrees", width: 0.9 },
  aws: { cmd: "tv aws-profiles" },
  sessions: { cmd: "~/.config/television/scripts/agent-sessions/popup.sh", width: 0.9 },
  tsk: { cmd: "tsk", width: 0.9, height: 0.85 },
  scrollback: { cmd: `${SCRIPTS}/scrollback.sh`, width: 0.9, height: 0.9 },
};

// mise activates only in interactive fish, so the core's PATH may lack the
// tools; its shims go first. tuios/shims goes ahead of them, as mise's `_.path`
// puts it in a shell: a popup that starts an agent (Cmd+O resumes one) reaches
// launch-agent and the sandbox, not the harness's bare binary.
let basePath = null;
async function pathEnv() {
  if (basePath === null) {
    const r = await exec("printenv", ["PATH"]).catch(() => null);
    basePath = r?.stdout?.trim() || "/usr/bin:/bin";
  }
  const h = home();
  return [`${h}/dotfiles/tuios/shims`, `${h}/.local/share/mise/shims`, `${h}/.local/bin`, "/opt/homebrew/bin", basePath].join(":");
}

const expand = (s) => s.replace(/(^|\s)~\//g, `$1${home()}/`);

export async function openPopup(name, cx) {
  const spec = POPUPS[name];
  if (!spec) return notify({ title: `No popup named ${name}`, level: "error" });
  const f = focused();
  const cwd = f?.cwd || home();
  const terminal = f?.terminal || "";
  const agent = terminal && agents().some((a) => a.address === terminal) ? "1" : "";
  const dir = `${home()}/.cache/herdr-app`;
  const pick = `${dir}/pick-${Date.now()}`;
  await exec("mkdir", ["-p", dir]);
  const argv = [
    "env",
    `PATH=${await pathEnv()}`,
    `HERDR_ACTIVE_PANE_CWD=${cwd}`,
    `HERDR_APP_TERMINAL=${terminal}`,
    `HERDR_APP_AGENT=${agent}`,
    `HERDR_APP_PICK=${pick}`,
    "bash", "-c", expand(spec.cmd),
  ];
  const r = await hc(["run", "--bg", "--json", "--no-parent", "--rm", "--cwd", cwd, "--", ...argv]);
  let address = null;
  try { address = JSON.parse(r.stdout).address; } catch {}
  if (r.code !== 0 || !address) {
    return notify({ title: `${name} did not start`, body: (r.stderr || r.stdout || "").slice(0, 300), level: "error" });
  }
  openOverlay({
    kind: "dialog",
    width: spec.width ?? 0.8,
    height: spec.height ?? 0.8,
    layout: { type: "block", content: { terminal: address } },
  });
  const watch = cx.timer.every(300, (cx) => {
    if (terminals().some((t) => t.address === address)) return;
    watch.cancel();
    cx.spawn(async () => actOnPick(pick, terminal));
  });
}

async function actOnPick(pick, terminal) {
  const text = await readTextFile(pick).catch(() => null);
  if (!text) return;
  await exec("rm", ["-f", pick]);
  for (const line of text.split("\n")) {
    const [kind, ...rest] = line.split("\t");
    const value = rest.join("\t");
    if (kind === "space" && value) openSpace(value);
    if (kind === "paste" && value && terminal) {
      await exec("bash", ["-c", 'printf %s "$1" | pbcopy', "_", value]);
      run("terminal.paste", { terminal });
    }
  }
}

// The space already in that folder, else a new one there.
function openSpace(folder) {
  const here = spaces().filter((s) => !s.machine);
  const fold = (p) => (p ?? "").replace(/\/+$/, "").toLowerCase();
  const want = fold(folder);
  const hit = here.find((s) => fold(s.folder) === want) ?? here.find((s) => fold(s.folder).startsWith(want + "/"));
  if (hit) run("space.select", { id: hit.id });
  else run("space.new", { folder });
}
