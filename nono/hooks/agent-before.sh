#!/bin/sh
# nono before-hook for the liflig-base profile. Runs on the host, outside the
# sandbox, before the agent starts.
#
# Writes the Docker client config the agent uses. Docker sends registry
# credentials from the client to the daemon (X-Registry-Auth), so a pull-only
# token has to be readable in the sandbox; nono's proxy cannot carry it. The
# token is the classic PAT with read:packages only, kept in the host-secrets
# keychain under service nono, account github_packages. It can pull from GHCR
# and nothing else.
#
# The agent gets its own DOCKER_CONFIG so ~/.docker (contexts pointing at
# colima, the osxkeychain credential store) never applies inside, while
# cliPluginsExtraDirs keeps `docker compose` and `docker buildx` working.

set -eu

if [ ! -s "$HOME/.local/share/nono-agent/java-truststore.p12" ]; then
  echo "agent-before: Maven will not trust nono's CA: run 'mise -C ~/dotfiles run nono:java-truststore'" >&2
fi

# Warm fnox's daemon cache with the tokens nono's proxy injects: one Touch ID
# when it is cold, so the per-token reads nono makes later in the session
# (bin/nono-token) are cache hits rather than a prompt each.
"$HOME/dotfiles/bin/nono-token" warm \
  || echo "agent-before: could not read the brokered tokens from fnox; nono will ask again at first use" >&2

# Unlock the host-secrets keychain for the GHCR pull token below, with a Touch
# ID when it is locked.
keychain="$HOME/Library/Keychains/host-secrets.keychain-db"
"$HOME/dotfiles/bin/host-secrets-keychain" unlock \
  || echo "agent-before: the host-secrets keychain is locked; brokered credentials will fail" >&2

dir="$HOME/.local/state/nono-agent/docker"
mkdir -p "$dir"
chmod 700 "$dir"

token="$(security find-generic-password -s nono -a github_packages -w "$keychain" 2>/dev/null || true)"
auths='{}'
if [ -n "$token" ]; then
  auth="$(printf 'x-access-token:%s' "$token" | base64 | tr -d '\n')"
  auths="{\"ghcr.io\":{\"auth\":\"$auth\"}}"
else
  echo "agent-before: no host-secrets keychain item nono/github_packages; GHCR pulls will be anonymous" >&2
fi

umask 077
cat >"$dir/config.json" <<EOF
{
  "auths": $auths,
  "cliPluginsExtraDirs": ["$HOME/.docker/cli-plugins", "/opt/homebrew/lib/docker/cli-plugins"]
}
EOF

{
  echo "DOCKER_CONFIG=$dir"
  echo "DOCKER_AUTH_CONFIG={\"auths\":$auths}"
} >>"$NONO_ENV_FILE"

# Maven's settings for this session: nono/maven/proxy-settings.xml with the
# proxy port filled in. MAVEN_ARGS is set here rather than in the profile
# because it names that per-session file.
maven="$HOME/.local/state/nono-agent/maven"
mkdir -p "$maven"
if [ -n "${NONO_AGENT_PROXY_PORT:-}" ]; then
  settings="$maven/settings-$PPID.xml"
  sed "s/@NONO_AGENT_PROXY_PORT@/$NONO_AGENT_PROXY_PORT/" \
    "$HOME/dotfiles/nono/maven/proxy-settings.xml" >"$settings"
  args="-ntp -Dkotlin.compiler.daemon=false"
  args="$args -Daether.remoteRepositoryFilter.prefixes.resolvePrefixFiles.github=false"
  args="$args -Daether.remoteRepositoryFilter.prefixes.resolvePrefixFiles.flyway-community-db-support=false"
  args="$args -Dmaven.repo.local=$HOME/.m2/repository-agents -Dmaven.repo.local.tail=$HOME/.m2/repository"
  echo "MAVEN_ARGS=$args --global-settings $settings" >>"$NONO_ENV_FILE"
else
  echo "agent-before: NONO_AGENT_PROXY_PORT is unset (not started by nono/launch-agent); Maven gets no proxy" >&2
fi

# twg turns a --site hostname into a cloud ID with a DNS lookup, which the
# sandbox blocks, so a call with --site times out. Seed twg's site cache
# (TWG_CONFIG_DIR in liflig-base, 24 h TTL) with the answer for every session.
twg_seed() {
  endpoint=https://api.atlassian.com/graphql
  site=vygruppen.atlassian.net
  cloud=4d0b7a5f-7504-4e76-9078-270d49da62aa
  sha() { printf '%s' "$1" | shasum -a 256 | cut -d' ' -f1; }
  dir="$HOME/.cache/agents/twg/config/tenant-contexts/$(sha "$endpoint")"
  mkdir -p "$dir"
  now="$(($(date +%s) * 1000))"
  for key in "$site" "prefix:atlassian.net:${site%%.*}"; do
    jq -n --arg e "$endpoint" --arg k "$key" --arg s "$site" --arg c "$cloud" --argjson t "$now" \
      '{version: 1, endpoint: $e, key: $k, site: $s, cloudId: $c, cloudIdFetchedAt: $t, fetchedAt: $t}' \
      >"$dir/$(sha "$key").json"
  done
}
twg_seed || echo "agent-before: could not seed twg's site cache; twg --site will time out" >&2

# Which tuios pane and repo this nono session belongs to, keyed by the
# supervisor's pid (this hook's parent). The hook's NONO_SESSION_ID is not the
# session id nono's approval requests carry; the approval bridge
# (nono/approvals/bridge.py) maps that id to the supervisor pid through nono's
# own session record, then asks in the agent's own pane from this one.
sessions="$HOME/.local/state/nono-agent/sessions"
mkdir -p "$sessions"
workdir="${NONO_WORKDIR:-$PWD}"
repo="$(basename "$(git -C "$workdir" rev-parse --show-toplevel 2>/dev/null || echo "$workdir")")"
printf '{"pane":"%s","tuios_session":"%s","repo":"%s"}\n' \
  "${TUIOS_PANE_ID:-}" "${TUIOS_SESSION:-}" "$repo" >"$sessions/$PPID.json"

# A temp dir per nono session for TMPDIR and Claude Code's scratchpad, named
# after the supervisor pid so a sweep can tell a live session from an ended
# one. Ended sessions keep theirs for 3 days, long enough to look back at
# yesterday's output, short enough that the AWS and Elasticsearch results that
# land there do not pile up; then it goes to the graveyard. The profile's
# TMPDIR (liflig-claude) stays as the fallback when this hook fails.
tmp_root="$HOME/.cache/agents/tmp"
mkdir -p -m 700 "$tmp_root"
sweep_tmp() {
  command -v fd >/dev/null && command -v rip >/dev/null || return 1
  for dir in "$tmp_root"/*; do
    [ -d "$dir" ] || continue
    pid="${dir##*/}"
    pid="${pid%%-*}"
    case "$(ps -o comm= -p "$pid" 2>/dev/null)" in
      *nono*) continue ;;
    esac
    if [ -n "$(fd --hidden --no-ignore --changed-within 3d --max-results 1 . "$dir")" ]; then
      continue
    fi
    rip --graveyard "$HOME/.local/share/graveyard" "$dir"
  done
}
sweep_tmp || echo "agent-before: could not sweep old temp dirs in $tmp_root" >&2
tmp="$tmp_root/$PPID-${NONO_SESSION_ID:-session}"
if mkdir -m 700 "$tmp"; then
  {
    echo "TMPDIR=$tmp"
    echo "CLAUDE_CODE_TMPDIR=$tmp"
  } >>"$NONO_ENV_FILE"
else
  echo "agent-before: could not create $tmp; the profile's shared TMPDIR applies" >&2
fi
