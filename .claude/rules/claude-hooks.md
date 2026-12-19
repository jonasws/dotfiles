---
paths:
  - "claude/hooks/**"
---
# Claude Code hooks

- A guard that enforces a boundary gets `"onFailure": "block"` in
  `claude/settings.json`, so a crash denies instead of letting the call through.
- When a hook changes what is allowed, asked or denied, update the hand-kept
  counts in `claude/hooks/overview.tml` and the hook table in `README.md`.
