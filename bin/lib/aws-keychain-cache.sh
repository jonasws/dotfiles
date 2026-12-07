# Shared by aws-cached-credentials, aws-role-credentials and
# aws-scoped-credentials: a credential cache
# in the dedicated host-secrets keychain (bin/host-secrets-keychain), one generic
# password per service and cache key, plus the lockf single-flight wrapper.
# Source it from a script that has set -euo pipefail. Bash 3.2 compatible.
#
# The keychain file is one the agent sandbox cannot open (nono filesystem.deny),
# unlike the login keychain.
# shellcheck shell=bash

PATH="$PATH:/usr/bin:/bin"
AKC_KEYCHAIN="${HOST_SECRETS_KEYCHAIN:-$HOME/Library/Keychains/host-secrets.keychain-db}"
AKC_MIN_REMAINING=300
AKC_HELPER="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/host-secrets-keychain"

# Seconds until the Expiration of credential_process JSON on stdin.
akc_seconds_left() {
  jq -er '(.Expiration | sub("(\\.[0-9]+)?(Z|[+-]00:?00)$"; "Z") | fromdateiso8601) - now | floor'
}

akc_unlock() {
  "$AKC_HELPER" unlock >/dev/null 2>&1
}

# Prints the cached credentials for service $1 and key $2 when they have more
# than AKC_MIN_REMAINING seconds left. The keychain is unlocked first (a Touch ID
# when it is locked): reading a locked keychain with security shows the macOS
# password dialog instead of failing. security prints an item as hex when it
# holds non-printable bytes.
akc_cached() {
  local svc="$1" key="$2" raw left
  [ -e "$AKC_KEYCHAIN" ] || return 1
  akc_unlock || return 1
  raw="$(security find-generic-password -s "$svc" -a "$key" -w "$AKC_KEYCHAIN" 2>/dev/null)" || return 1
  case "$raw" in
    "{"*) ;;
    *) raw="$(printf '%s' "$raw" | xxd -r -p)" || return 1 ;;
  esac
  left="$(printf '%s' "$raw" | akc_seconds_left 2>/dev/null)" || return 1
  [ "$left" -gt "$AKC_MIN_REMAINING" ] || return 1
  printf '%s' "$raw" | jq -ce 'select(.Version == 1)'
}

# Stores the credential_process JSON $3 under service $1 and key $2. Through
# security's stdin, hex-encoded, so the secret never shows in argv.
akc_store() {
  local svc="$1" key="$2" creds="$3"
  [ -e "$AKC_KEYCHAIN" ] || return 1
  akc_unlock || true
  printf 'add-generic-password -U -s %s -a %s -X %s "%s"\n' "$svc" "$key" \
    "$(printf '%s' "$creds" | xxd -p | tr -d '\n')" "$AKC_KEYCHAIN" | security -i >/dev/null 2>&1 || true
  akc_cached "$svc" "$key" >/dev/null
}

# Re-runs the calling script ($3 and on) under a per-key lockf lock, so
# concurrent callers make one refresh between them. Returns in the re-run
# (flagged through AKC_LOCKED) and when lockf is missing. Exit 75 from lockf
# means another caller held the lock for 120 s, which only happens while it
# waits on an MFA or sign-in prompt.
akc_reexec_locked() {
  local name="$1" key="$2" lockdir
  shift 2
  if [ -n "${AKC_LOCKED:-}" ]; then unset AKC_LOCKED; return 0; fi
  [ -x /usr/bin/lockf ] || return 0
  lockdir="${XDG_CACHE_HOME:-$HOME/.cache}/$name"
  mkdir -p "$lockdir"
  AKC_LOCKED=1 exec /usr/bin/lockf -k -t 120 "$lockdir/$key.lock" "$@"
}
