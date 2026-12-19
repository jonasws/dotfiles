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
# ~/.bashrc sources pi/rpi/bashrc: mise, fnox warmed at sign-in, and pi().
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
ln -sfn "$here/fnox.toml"             "$agent/fnox.toml"
# launch: pi behind fnox's credential proxy (bashrc's pi function runs it).
ln -sfn "$here/launch"                "$agent/launch"
mkdir -p "$agent/skills"
# Links from the earlier per-tool wrappers, now replaced by launch.
for old in bin fnox; do [ -L "$agent/$old" ] && rm -f "$agent/$old"; done
ln -sfn "$here/skills/web-research"   "$agent/skills/web-research"

# pi reads ANTHROPIC_API_KEY, a placeholder from fnox's proxy (launch), but a
# key in auth.json would win. So the anthropic entry an earlier version of this
# script wrote (a command) is removed; a literal key is reported, not touched.
# Other providers' entries are kept. https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/providers.md
auth=$agent/auth.json
[ -L "$agent/anthropic-key" ] && rm -f "$agent/anthropic-key"
if [ -s "$auth" ]; then
  jq=$(command -v jq || command -v jaq || true)
  if [ -z "$jq" ]; then
    echo "check $auth by hand: it must have no \"anthropic\" entry (no jq here)"
  else
    case $("$jq" -r '.anthropic.key // ""' "$auth") in
      "") ;;
      "!$agent/anthropic-key")
        (umask 077; "$jq" 'del(.anthropic)' "$auth" >"$auth.new") && mv "$auth.new" "$auth"
        echo "removed the anthropic entry from $auth (launch supplies the key)" ;;
      *) echo "WARN $auth has its own anthropic credential, which pi uses instead of"
         echo "     fnox's proxy: remove it with /logout in pi, or delete the entry" ;;
    esac
  fi
fi
