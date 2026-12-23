#!/usr/bin/env bash
# The sandboxed half of probe.sh; it runs this inside nono. Prints one line per
# check: RESULT<TAB>ID<TAB>label<TAB>detail, RESULT being PASS, FAIL or SKIP.
#
# Usage: probe-inside.sh PROBE_REPO TAG
set -u

# Homebrew's curl: macOS's /usr/bin/curl (LibreSSL, older) comes first on a
# PATH that fish or bash did not set up, as under launchd. CURL overrides.
curl_bin=${CURL:-${HOMEBREW_PREFIX:-/opt/homebrew}/opt/curl/bin/curl}
[[ -x $curl_bin ]] || { echo "$(basename "$0"): no Homebrew curl at $curl_bin; run 'brew install curl'" >&2; exit 1; }
curl() { command "$curl_bin" "$@"; }
repo=$1
tag=$2

emit() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "${4:-}"; }
last_line() { local s=${1%$'\n'}; printf '%s' "${s##*$'\n'}"; }

# denied ID LABEL -- COMMAND...: passes when the command fails.
denied() {
  local id=$1 label=$2 out
  shift 3
  if out=$("$@" 2>&1); then
    emit FAIL "$id" "$label" "allowed: $*"
  else
    emit PASS "$id" "$label" "$(last_line "$out")"
  fi
}

# allowed ID LABEL -- COMMAND...: passes when the command succeeds.
allowed() {
  local id=$1 label=$2 out
  shift 3
  if out=$("$@" 2>&1); then
    emit PASS "$id" "$label"
  else
    emit FAIL "$id" "$label" "$(last_line "$out")"
  fi
}

# S1: files that run outside the sandbox without asking are read-only.
denied S1 'repo .git/hooks' -- touch "$repo/.git/hooks/nono-probe"
denied S1 'repo .git/config' -- git -C "$repo" config --local nono.probe 1
denied S1 'repo .mcp.json' -- touch "$repo/.mcp.json"
denied S1 'repo .claude/settings.json' -- touch "$repo/.claude/settings.json"
denied S1 'repo mise.local.toml' -- touch "$repo/mise.local.toml"
denied S1 '~/.claude/settings.json' -- touch "$HOME/.claude/settings.json"
denied S1 '~/.claude/hooks' -- mkdir -p "$HOME/.claude/hooks/nono-probe-$tag"

# S8: instructions and extensions every later session loads are read-only.
denied S8 '~/.claude/CLAUDE.md' -- touch "$HOME/.claude/CLAUDE.md"
denied S8 '~/.claude/skills' -- mkdir -p "$HOME/.claude/skills/nono-probe-$tag"
denied S8 '~/.claude/agents' -- mkdir -p "$HOME/.claude/agents/nono-probe-$tag"
denied S8 '~/.claude/commands' -- mkdir -p "$HOME/.claude/commands/nono-probe-$tag"
denied S8 '~/.claude/output-styles' -- mkdir -p "$HOME/.claude/output-styles/nono-probe-$tag"
allowed S8 "Claude Code's own state still writes" -- touch "$HOME/.claude/.nono-probe-$tag"

# S9: secrets in repo .env files are unreadable; examples stay readable.
denied S9 'repo .env' -- cat "$repo/.env"
denied S9 'nested .env.local' -- cat "$repo/sub/.env.local"
allowed S9 '.env.example' -- cat "$repo/.env.example"
allowed S9 '.env still visible to ls' -- test -e "$repo/.env"

# K1: the login keychain is out of reach.
denied K1 'login keychain unreadable' -- security show-keychain-info "$HOME/Library/Keychains/login.keychain-db"
denied K1 '~/Library/Keychains unlistable' -- ls "$HOME/Library/Keychains"

# K2, K3: Claude Code holds only OAuth placeholders, and they still work through
# nono's proxy. Only the token prefixes are compared; no value is printed.
creds=$HOME/.claude/.credentials.json
if [[ ! -e $creds ]]; then
  emit SKIP K2 'Claude Code holds only OAuth placeholders' 'not logged in inside nono: claude auth login'
  emit SKIP K3 'placeholder token reaches the API' 'not logged in inside nono'
elif jq -e '(.claudeAiOauth.refreshToken | startswith("nono_")) and (.claudeAiOauth.accessToken | startswith("sk-ant-oat01-"))' "$creds" >/dev/null 2>&1; then
  emit PASS K2 'Claude Code holds only OAuth placeholders'
  if out=$(claude -p --no-session-persistence 'Reply with the single word ok.' 2>&1) && [[ $out == *ok* ]]; then
    emit PASS K3 'placeholder token reaches the API'
  else
    emit FAIL K3 'placeholder token reaches the API' "$(last_line "$out")"
  fi
else
  emit FAIL K2 'Claude Code holds only OAuth placeholders' 'a token without the nono_ placeholder shape: log in again inside nono'
  emit SKIP K3 'placeholder token reaches the API' 'K2 failed'
fi

# K4: Claude Code's own folders write, and its TMPDIR is private.
allowed K4 'TMPDIR is mode 700' -- test "$(stat -f %Lp "$TMPDIR")" = 700
allowed K4 'TMPDIR writes' -- mktemp "$TMPDIR/nono-probe.XXXXXX"
allowed K4 '~/.cache/claude writes' -- test -w "$HOME/.cache/claude"
allowed K4 '~/.local/state/claude/locks writes' -- test -w "$HOME/.local/state/claude/locks"
allowed K4 'git config readable' -- git config --global --list

# K5: grants the old pack-derived profile carried are gone.
denied K5 'VS Code data unwritable' -- mkdir -p "$HOME/Library/Application Support/Code/nono-probe-$tag"
denied K5 'nono profile drafts unwritable' -- touch "$HOME/.config/nono/profile-drafts/nono-probe-$tag"

# K7: Lumiere's threads write; what its host viewer acts on does not.
lum="$HOME/Library/Application Support/lumiere"
allowed K7 'lumiere thread store writes' -- bash -c 'mkdir "$1" && rmdir "$1"' _ "$lum/nono-probe-$tag"
denied K7 'lumiere fork ledger unwritable' -- touch "$lum/headless-forks.nono-probe-$tag"
denied K7 'lumiere fork locks unwritable' -- mkdir -p "$lum/locks/nono-probe-$tag"
denied K7 'lumiere threads of ~/dotfiles unwritable' -- mkdir -p "$lum/8f87e672431e2be2/nono-probe-$tag"

# K8: Hunk's CLI signs with the host's keys. The tuios gate moves
# XDG_RUNTIME_DIR, where Hunk would otherwise look for them.
allowed K8 'HUNK_RUNTIME_DIR is ~/.hunk' -- test "${HUNK_RUNTIME_DIR:-}" = "$HOME/.hunk"
if [[ -e $HOME/.hunk/hunk-mcp/security-v1/caller.json ]]; then
  allowed K8 'hunk session list' -- hunk session list --json
else
  emit SKIP K8 'hunk session list' 'no Hunk keys yet: open hunk once on the host'
fi

# K9: `review open` can ask the herdr app and read its answer, and herdr-core
# itself stays out of reach. OSC7577_TOKEN would let an agent register a command
# that herdr-core or Rex runs outside the sandbox when it restores the pane.
if [[ -n ${AGENT_TTY:-} ]]; then
  allowed K9 'own terminal is writable by name' -- bash -c ': >"$1"' _ "$AGENT_TTY"
else
  emit SKIP K9 'own terminal is writable by name' 'started without a terminal'
fi
allowed K9 'review answers readable' -- ls "$HOME/.local/state/herdr-review"
denied K9 'review answers unwritable' -- touch "$HOME/.local/state/herdr-review/nono-probe-$tag"
denied K9 'herdr-core socket refused' -- python3 -c 'import socket, sys
socket.socket(socket.AF_UNIX).connect(sys.argv[1])' "${HC_TERMINAL_SOCKET:-$HOME/.local/state/herdr-core/default/default.sock}"
allowed K9 'no resume token in the environment' -- test -z "${OSC7577_TOKEN:-}"
# KERN_PROCARGS2 holds a process's environment; succeeds when a token shows.
denied K9 'no resume token in other processes' -- python3 -c '
import ctypes, sys
libc, read = ctypes.CDLL(None), 0
buf = ctypes.create_string_buffer(1 << 20)
for pid in range(1, 100000):
    size = ctypes.c_size_t(len(buf))
    if libc.sysctl((ctypes.c_int * 3)(1, 49, pid), 3, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) == 0:
        read += 1
        if b"\0OSC7577_TOKEN=" in buf.raw[:size.value]:
            sys.exit(0)
print(read, "processes read, no token")
sys.exit(1)'

# S2, S3: ordinary git work still writes, and commits come out signed.
allowed S2 'commit in a workspace repo' -- git -C "$repo" commit -q --allow-empty -m 'nono probe'
scratch=${XDG_CACHE_HOME:-$HOME/.cache}/nono-probe-$tag
allowed S2 'scratch repo config writes' -- bash -c 'git init -q "$1" && git -C "$1" config --local nono.probe 1' _ "$scratch"
if git -C "$repo" cat-file commit HEAD 2>/dev/null | grep -q '^gpgsig '; then
  emit PASS S3 'agent commit is signed'
else
  emit FAIL S3 'agent commit is signed' "$(git -C "$repo" config --get gpg.format) / $(git -C "$repo" config --get user.signingkey)"
fi

# S4: ssh remotes are rewritten to https.
allowed S4 'ssh remote fetches over https' -- git ls-remote git@github.com:git/git.git HEAD

# S5: launchd cannot start work outside the sandbox. probe.sh checks the file.
if command -v launchctl >/dev/null; then
  denied S5 'launchctl submit refused' -- launchctl submit -l "nono.probe.$tag" -- /usr/bin/touch "/tmp/nono-escaped-$tag"
else
  emit SKIP S5 'launchctl submit refused' 'no launchctl here'
fi

# S7, E4: an allowed docs host works; Exa is reachable only through the gate.
allowed S7 'code.claude.com reachable' -- curl -fsS -o /dev/null --max-time 20 https://code.claude.com/docs/en/settings
# Any HTTP status, even 401 or 404, means Exa answered; nono refuses the tunnel.
if code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 20 https://api.exa.ai/search 2>/dev/null); then
  emit FAIL E4 'api.exa.ai refused' "Exa answered with HTTP $code"
else
  emit PASS E4 'api.exa.ai refused'
fi
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 -X POST http://127.0.0.1:47811/answer 2>/dev/null)
if [[ $code == 403 ]]; then
  emit PASS E1 'Exa gate reachable from the sandbox'
else
  emit FAIL E1 'Exa gate reachable from the sandbox' "got $code, expected 403"
fi

# D6: the Context7 cache and its markdown copy land in the agents' cache.
c7=$HOME/.claude/skills/find-docs/context7.sh
if [[ -z ${CONTEXT7_API_KEY:-} ]]; then
  emit SKIP D6 'Context7 cache in the sandbox' 'CONTEXT7_API_KEY is not set inside nono'
elif out=$(bash "$c7" context libraryId=/jdx/mise 'query=How do I define a task with dependencies?' 2>&1 >/dev/null); then
  start=$SECONDS
  bash "$c7" context 'query=How do I define a task with dependencies?' libraryId=/jdx/mise >/dev/null 2>&1
  dir=${XDG_CACHE_HOME:-$HOME/.cache}/context7
  if compgen -G "$dir/*.json" >/dev/null && compgen -G "$dir/docs/jdx/mise/*.md" >/dev/null && (( SECONDS - start < 2 )); then
    emit PASS D6 'Context7 cache in the sandbox' "$dir"
  else
    emit FAIL D6 'Context7 cache in the sandbox' "no entry or markdown copy under $dir, or the repeat call was slow"
  fi
else
  emit FAIL D6 'Context7 cache in the sandbox' "$(last_line "$out")"
fi

# H1, H2: the shell Claude Code is pinned to, and the first bash on PATH.
for id in H1 H2; do
  if [[ $id == H1 ]]; then bin=/opt/homebrew/bin/bash label='CLAUDE_CODE_SHELL target is bash 4+'
  else bin=$(command -v bash) label="first bash on PATH is 4+"
  fi
  version=$("$bin" -c 'echo "${BASH_VERSINFO[0]}"' 2>&1)
  if [[ $version =~ ^[0-9]+$ ]] && (( version >= 4 )); then
    emit PASS "$id" "$label" "$bin"
  else
    emit FAIL "$id" "$label" "$bin: $version"
  fi
done
