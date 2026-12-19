#!/bin/sh
# Links the Raspberry Pi pi setup into ~/.pi/agent. Run on the Pi from a
# checkout of these dotfiles; safe to rerun.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
agent=${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}
mkdir -p "$agent/extensions"

ln -sfn "$here/settings.json"         "$agent/settings.json"
ln -sfn "$(dirname "$here")/themes"   "$agent/themes"
ln -sfn "$here/extensions/footer.ts"  "$agent/extensions/footer.ts"
ln -sfn "$here/anthropic-key"         "$agent/anthropic-key"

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
