---
paths:
  - "claude/skills/**"
---
# Skills in this repo

`~/.claude/skills` also holds skills installed from elsewhere, so each skill
here is linked on its own. A new skill directory needs its own line under
`[dotfile_groups.claude.entries]` in `mise.toml`
(`"~/.claude/skills/<name>" = { mode = "symlink" }`), then `mise dot apply`.
