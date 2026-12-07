#!/usr/bin/env bash
# Claude Code SessionStart hook: hand the session the agent vault's index.
# Prints the Topics section of ~/agent-vault/index.md and the current repo's
# Projects section, so lessons learned in one repo reach agents in every repo.
# Prints nothing and exits 0 when the vault or jq is missing.
set -u
vault="${AGENT_VAULT:-$HOME/agent-vault}"
index="$vault/index.md"
[ -r "$index" ] && command -v jq >/dev/null 2>&1 || exit 0
input=$(cat)
cwd=$(jq -r '.cwd // empty' <<<"$input")
repo=$(basename "$(git -C "${cwd:-.}" rev-parse --show-toplevel 2>/dev/null || printf '%s' "${cwd:-.}")")

topics=$(awk '/^## Topics/{on=1; next} /^## /{on=0} on' "$index")
project=$(awk -v r="### $repo" '$0==r{on=1; next} /^##/{on=0} on' "$index")

ctx="Agent vault ($vault, conventions in README.md): lessons shared across repos and harnesses. Read a note before acting on its topic; paths are relative to the vault.
$topics"
[ -n "$project" ] && ctx="$ctx

Notes for this repo ($repo):
$project"
jq -n --arg c "$ctx" '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: $c}}'
