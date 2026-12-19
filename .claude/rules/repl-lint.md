---
paths:
  - "claude/repl-lint/**"
---
# REPL lint rules

Every rule in `rules/` has valid and invalid cases in `rule-tests/`. After an
edit, run `ast-grep test -c claude/repl-lint/sgconfig.yml`. An `error` rule
denies the REPL call and a `warning` rule asks (`claude/hooks/repl-lint.sh`).
