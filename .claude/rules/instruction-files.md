---
paths:
  - "agents/AGENTS.md"
  - "claude/CLAUDE.md"
  - "claude/rules/**"
  - ".claude/rules/**"
  - "claude/agents/**"
  - "claude/skills/**/SKILL.md"
  - "nono/CLAUDE.md"
---
# Editing agent instructions

These files load into agent sessions, so every line costs attention on every
task it reaches.

- Write down only what an agent can't find by reading the repo, or would
  otherwise rediscover each session.
- Keep `CLAUDE.md` plus its import under 200 lines. An `@` import does not
  lower the cost: it loads in full.
- Pick the narrowest home: a `paths:`-scoped rule for one file type or folder,
  a skill for a procedure, a hook's deny reason for guidance that only matters
  when the hook fires.
- A rule with zero exceptions goes in a hook or a deny rule, not in prose.
  Don't add IMPORTANT, ALL CAPS or "always" to a line that gets missed:
  shorten the file or enforce the rule.
- Skills reference `AGENTS.md` sections by heading (`request-review`,
  `find-docs`, `cargonet-artifact`). Moving or renaming a section means
  updating those references: `rg -n 'AGENTS.md' claude/skills`.
