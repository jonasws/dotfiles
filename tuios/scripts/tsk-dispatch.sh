#!/usr/bin/env bash
# Hand the tsk task under the board cursor to a new Claude Code agent.
#
# Usage: tsk-dispatch.sh here|worktree   (a tuios command key, pressed on the
#                                          tsk board popup)
#
# tsk stays the backlog: title, notes, steps and the review/done rules in
# agents/AGENTS.md. The run gets a tuios task card titled "T<n>: <title>",
# which the agents view's board (prefix+i, b) moves through plan, verify,
# review and shipped as the agent's plan, checks and pull request change.
#
#   here      `tuios start-agent` in the repo's folder; the card is claimed for
#             the new pane. The agent moves the tsk task itself.
#   worktree  `tuios fan 1` on a branch tsk/t<n>-<slug>. A worktree is a tsk
#             project of its own, so this script starts the task on the main
#             checkout's board and the prompt carries the notes.
#
# start-agent and fan wait until the agent is at its prompt, so the work runs
# in the background; a failure opens a small popup that says why.
#
# The agent's window, and through claude/hooks/tuios-workspace-topic.py its
# workspace, is labelled "T<n>: <title>": by --name here, and by
# TSK_TASK_TITLE in a worktree, where fan names only the branch.
#
# Workers get WORKER_GRANTS rather than the board pane's own: they read and
# type in their own session, work their card and mail agents in other
# sessions, but cannot start agents or type into other sessions.
set -euo pipefail

WORKER_GRANTS=read,write,mail,task

mode=${1:-here}
cwd=${TUIOS_ACTIVE_PANE_CWD:-$PWD}
session=${TUIOS_SESSION:-}

. "$(dirname "${BASH_SOURCE[0]}")/tsk-board.sh"

fail() {
  local msg
  msg=$(printf 'tsk-dispatch: %s' "$1")
  tuios popup --name tsk-dispatch --width 70 --height 8 -- \
    bash -c 'printf "%s\n\npress enter to close" "$1"; read -r _' _ "$msg" >/dev/null 2>&1 || true
  exit 1
}

# The card id (`t1`). An empty id still starts the agent, without a card.
add_card() {
  tuios task add ${session:+-s "$session"} --json -p - "$1" <<<"$2" 2>/dev/null |
    jq -r '.id // empty' 2>/dev/null || true
}

dispatch() {
  local task json title notes repo slug prompt card label

  # The keys are global, so they act only when pressed on a board: a board
  # open elsewhere in the session must not send its selection off unseen.
  task=$(tsk_focused_task) || fail "press it on the tsk board (prefix+t)"
  [[ -n $task ]] || fail "no task selected on the tsk board"

  repo=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) ||
    fail "$cwd is not in a git repository"
  json=$(cd "$repo" && tsk list "$task" --json) || fail "tsk list $task failed"
  title=$(jq -r '.[0].title // ""' <<<"$json")
  notes=$(jq -r '.[0].notes // ""' <<<"$json")
  [[ -n $title ]] || fail "tsk has no task $task in $repo"
  label="$task: $title"

  case $mode in
    here)
      prompt="Pick up tsk task $task: $title. Read it with \`tsk list $task\` and follow the task board rules: start it, tick its steps as they land, and move it to review with one line on what to look at."
      ;;
    worktree)
      prompt="Work on tsk task $task: $title.

This is a git worktree, which is a tsk project of its own, so the task is not on this board. Do not add or move tsk tasks from here; the task is already started on the main checkout. When the work is ready, commit it on this branch with git, do not push or open a pull request, and say what to look at: the user reviews the diff in tuios and merges it.${notes:+

Notes from the task:
$notes}"
      ;;
    *) fail "usage: tsk-dispatch.sh here|worktree" ;;
  esac

  card=$(add_card "$label" "$prompt")

  # The proof goes on the card, beside the run on the agents view's board.
  if [[ -n $card ]]; then
    prompt+="

When the work is committed, attach the test output to tuios task card $card: \`tuios task attach $card ${session:+-s $session }<file with the test output>\`. If tuios refuses, say so in your last message and go on."
  fi

  # The popup stays out of the way of the new agent.
  tuios close-window tsk-board >/dev/null 2>&1 || true

  if [[ $mode == here ]]; then
    tuios start-agent claude --name "$label" --cwd "$repo" --focus --grants "$WORKER_GRANTS" \
      ${session:+-s "$session"} ${card:+--task "$card"} --prompt "$prompt" >/dev/null 2>&1 ||
      fail "start-agent for $task did not get ready; look at its pane or the Inbox"
  else
    slug=$(tr '[:upper:]' '[:lower:]' <<<"$title" | tr -cs 'a-z0-9' '-' | cut -c1-32 | sed 's/^-*//; s/-*$//')
    # Inside tuios, tsk takes the herdr emulation for Herdr, so a plain start
    # of an assigned task would launch its agent there as well.
    (cd "$repo" && tsk status "$task" started --no-dispatch >/dev/null 2>&1) ||
      fail "tsk status $task started refused; run it in $repo to see why"
    tuios fan 1 --agent claude --repo "$repo" --grants "$WORKER_GRANTS" \
      --env "TSK_TASK_TITLE=$label" \
      --name "tsk/$(tr '[:upper:]' '[:lower:]' <<<"$task")${slug:+-$slug}" \
      ${card:+--task "$card"} "$prompt" >/dev/null 2>&1 ||
      fail "tuios fan for $task failed"
  fi
}

dispatch </dev/null >/dev/null 2>&1 &
disown
