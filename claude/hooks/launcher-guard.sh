#!/usr/bin/env bash
# PreToolUse guard for every tool. Claude Code in a folder of
# nono/sandboxed-roots must run inside nono; started any other way than the
# tuios/shims claude (mise's own shim, the real binary, a launcher that missed
# PATH) it gets no tool at all. Inside nono, NONO_CAP_FILE is set. The folder
# test matches nono/launch-agent: a worktree counts where its main checkout is.
cat >/dev/null
[ -n "${NONO_CAP_FILE:-}" ] && exit 0
roots="$HOME/dotfiles/nono/sandboxed-roots"
[ -r "$roots" ] || exit 0
here="$(cd "${CLAUDE_PROJECT_DIR:-$PWD}" 2>/dev/null && pwd -P)" || exit 0
main="$(git -C "$here" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
hit=
while read -r root _; do
  case $root in '' | '#'*) continue ;; esac
  case $root in '~/'*) root="$HOME/${root#'~/'}" ;; esac
  for p in "$here/" ${main:+"$main/"}; do
    case $p in "$root"/*) hit=$root ;; esac
  done
done <"$roots"
[ -z "$hit" ] && exit 0
printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' \
  "This session runs in $hit without the nono sandbox: claude was started some other way than ~/dotfiles/tuios/shims/claude (nono/launch-agent), so every tool is refused. Stop and tell the user to quit and start claude again from a shell where command -v claude names that shim."
