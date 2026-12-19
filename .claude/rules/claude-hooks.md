---
paths:
  - "claude/hooks/**"
  - "claude/settings.json"
---
# Claude Code hooks and settings

- After editing a guard, run its self-test:
  `python3 -I claude/hooks/<hook>.py --self-test` (exit 0 means pass).
- `mise dot apply` links hooks into `~/.claude/hooks` one file at a time. Link a
  new hook before registering it in `settings.json`: a missing script blocks
  every Bash call.
- A security guard gets `"onFailure": "block"`, so a crash denies instead of
  letting the call through.
- An `ask` rule in settings outranks a hook's `allow`. Checks that must exempt
  `--help` or read-only subcommands live in a hook, not in an ask rule.
- When a hook or rule changes what is allowed, asked or denied, update the
  hand-kept counts in `claude/hooks/overview.tml` and the hook table in
  `README.md`.
