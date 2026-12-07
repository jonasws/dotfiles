#!/usr/bin/env bash
# The tsk section of the right rail: the focused pane's repo board, what needs
# you first. One row a task: ▲ blocked or in review, ● started, ○ ready. Open
# tasks stay on the board (prefix+t), so the rail keeps to what is moving.
set -u
cd "${TUIOS_ACTIVE_PANE_CWD:-$HOME}" 2>/dev/null || cd "$HOME" || exit 1
tsk list --json 2>/dev/null | jq -r '
  def mark: {blocked: "▲", review: "▲", started: "●", ready: "○"}[.status];
  def rank: {blocked: 0, review: 0, started: 1, ready: 2}[.status];
  [.[] | select(mark != null)] | sort_by(rank)
  | if length == 0 then "nothing moving" else .[] | "\(mark) T\(.number) \(.title)" end'
