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

# auth.json is pi's own file (/login writes to it), so it is created once and
# never linked. It holds a command, not the key.
if [ ! -e "$agent/auth.json" ]; then
  umask 077
  printf '{\n  "anthropic": { "type": "api_key", "key": "!%s" }\n}\n' \
    "$agent/anthropic-key" >"$agent/auth.json"
  echo "wrote $agent/auth.json"
else
  echo "kept $agent/auth.json; its anthropic key should be \"!$agent/anthropic-key\""
fi
