#!/bin/sh
# Links the Raspberry Pi setup into place: mise's global config, then pi's
# files in ~/.pi/agent. Run on the Pi from a checkout of these dotfiles; safe
# to rerun.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
agent=${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}

# mise: the minimal tool set (mise-global/config.toml).
mise_cfg=${XDG_CONFIG_HOME:-$HOME/.config}/mise/config.toml
mise_src=$(dirname "$(dirname "$here")")/mise-global/config.toml
if [ -e "$mise_cfg" ] && [ ! -L "$mise_cfg" ]; then
  echo "kept $mise_cfg (not a link); its tools: $mise_src"
else
  mkdir -p "$(dirname "$mise_cfg")"
  ln -sfn "$mise_src" "$mise_cfg"
fi
# ~/.bashrc sources pi/rpi/bashrc: mise activation, and fnox warmed at sign-in.
line=". \"$here/bashrc\""
if ! grep -qF "$here/bashrc" "$HOME/.bashrc" 2>/dev/null; then
  printf '\n# pi on the Raspberry Pi (dotfiles)\n%s\n' "$line" >>"$HOME/.bashrc"
  echo "added to ~/.bashrc: $line"
fi

mkdir -p "$agent/extensions"

# A copy, not a link: pi writes to settings.json (lastChangelogVersion, /settings)
# and would dirty the checkout. Rerun this script after a pull to take updates.
rm -f "$agent/settings.json"
cp "$here/settings.json" "$agent/settings.json"
ln -sfn "$(dirname "$here")/themes"   "$agent/themes"
ln -sfn "$here/extensions/footer.ts"  "$agent/extensions/footer.ts"
ln -sfn "$here/anthropic-key"         "$agent/anthropic-key"
ln -sfn "$here/fnox.toml"             "$agent/fnox.toml"
# launch: pi behind fnox's credential proxy (bashrc's pi function runs it).
ln -sfn "$here/launch"                "$agent/launch"
mkdir -p "$agent/skills"
# Links from the earlier per-tool wrappers, now replaced by launch.
for old in bin fnox; do [ -L "$agent/$old" ] && rm -f "$agent/$old"; done
ln -sfn "$here/skills/web-research"   "$agent/skills/web-research"

# auth.json is pi's own file (/login writes to it), so it is never linked, and
# entries for other providers are kept. Its anthropic entry is always set to
# run anthropic-key, which prints the key with `fnox get ANTHROPIC_API_KEY`.
# It holds a command, not the key. A replaced file is kept as auth.json.bak.
auth=$agent/auth.json
cmd="!$agent/anthropic-key"
umask 077
if [ ! -s "$auth" ]; then
  printf '{\n  "anthropic": { "type": "api_key", "key": "%s" }\n}\n' "$cmd" >"$auth"
  echo "wrote $auth"
else
  jq=$(command -v jq || command -v jaq || true)
  if [ -n "$jq" ] && [ "$("$jq" -r '.anthropic.key // ""' "$auth")" = "$cmd" ]; then
    echo "kept $auth (anthropic runs $agent/anthropic-key)"
  elif [ -n "$jq" ] && "$jq" --arg k "$cmd" '.anthropic = {type: "api_key", key: $k}' "$auth" >"$auth.new"; then
    cp -p "$auth" "$auth.bak"
    mv "$auth.new" "$auth"
    echo "set $auth's anthropic entry to run $agent/anthropic-key (old file: $auth.bak)"
  else
    rm -f "$auth.new"
    cp -p "$auth" "$auth.bak"
    printf '{\n  "anthropic": { "type": "api_key", "key": "%s" }\n}\n' "$cmd" >"$auth"
    echo "replaced $auth (no jq to merge; old file: $auth.bak)"
  fi
fi
chmod 600 "$auth"
