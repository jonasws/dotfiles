// Keys after Ctrl+B, as in tuios (tuios/README.md, "Prefix keys").

const pop = (key, popup, label, group = "Tools") => ({ key, popup, label, group });
const cmd = (key, c, label, group, args) => ({ key, cmd: c, args, label, group });

export const BINDINGS = [
  cmd("v", "pane.split", "Split right", "Panes", { direction: "right" }),
  cmd("s", "pane.split", "Split down", "Panes", { direction: "down" }),
  cmd("x", "pane.close", "Close pane", "Panes"),
  cmd("z", "pane.zoom", "Zoom pane", "Panes"),
  cmd("ctrl-r", "pane.rename", "Rename pane", "Panes"),
  cmd("c", "tab.new", "New tab", "Tabs"),
  cmd("n", "tab.next", "Next tab", "Tabs"),
  cmd("p", "tab.prev", "Previous tab", "Tabs"),
  cmd("T", "tab.rename", "Rename tab", "Tabs"),
  cmd("X", "tab.close", "Close tab", "Tabs"),
  ...[1, 2, 3, 4, 5, 6, 7, 8, 9].map((i) => cmd(String(i), "tab.select", `Tab ${i}`, "Tabs", { index: i })),
  cmd("w", "mod.open", "Go to", "Spaces", { name: "picker" }),
  cmd("g", "mod.open", "Go to", "Spaces", { name: "picker" }),
  cmd("ctrl-n", "space.next", "Next space", "Spaces"),
  cmd("ctrl-p", "space.prev", "Previous space", "Spaces"),
  cmd("N", "space.new", "New space", "Spaces"),
  cmd("W", "space.rename", "Rename space", "Spaces"),
  cmd("D", "space.close", "Close space", "Spaces"),
  cmd("a", "agent.next", "Next agent", "Spaces"),
  cmd("A", "agent.prev", "Previous agent", "Spaces"),
  pop("r", "repos", "Repos"),
  pop("R", "worktrees", "Worktrees"),
  { key: "U", worktree: true, label: "New worktree", group: "Tools" },
  pop("l", "lazygit", "lazygit"),
  pop("L", "lazygit-log", "lazygit log"),
  pop("y", "yazi", "yazi"),
  pop("Y", "yazi-pick", "yazi: pick into pane"),
  pop("O", "aws", "AWS profiles"),
  pop("t", "tsk", "tsk board"),
  pop("e", "scrollback", "Scrollback in nvim"),
];

// The typed character when the key types one ("L", "/"), else the chord as
// keys.json spells it ("ctrl-n", "escape").
export function keyName(e) {
  const m = e.modifiers ?? {};
  if (!m.control && !m.alt && !m.platform && e.key_char?.length === 1) return e.key_char;
  return e.keystroke ?? e.key ?? "";
}
