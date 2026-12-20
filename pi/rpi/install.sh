#!/bin/sh
# Links the Raspberry Pi setup into place: mise's and atuin's config, then
# pi's files in ~/.pi/agent. Run on the Pi from a checkout of these dotfiles,
# and again after `mise install` (for atuin's pi extension); safe to rerun.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
repo=$(dirname "$(dirname "$here")")
agent=${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}
shims=${MISE_DATA_DIR:-$HOME/.local/share/mise}/shims

# Links $2 to $1, unless $2 is a real file of its own: that one is kept.
link() {
  if [ -e "$2" ] && [ ! -L "$2" ]; then
    echo "kept $2 (not a link); the repo's version: $1"
  else
    mkdir -p "$(dirname "$2")"
    ln -sfn "$1" "$2"
  fi
}

# mise: the minimal tool set.
link "$repo/mise-global/config.toml" "${XDG_CONFIG_HOME:-$HOME/.config}/mise/config.toml"
# atuin: the shared config (daemon, threads, redaction), read from ~/.atuin
# (mise.toml's atuin group). Its daemon socket goes in ~/.local/share/atuin.
link "$repo/atuin/config.toml" "$HOME/.atuin/config.toml"
mkdir -p "$HOME/.local/share/atuin"
# starship: the Pure preset.
link "$here/starship.toml" "${XDG_CONFIG_HOME:-$HOME/.config}/starship.toml"
# fnox's sandbox skips writable paths that don't exist when pi starts.
mkdir -p "$HOME/.cache" "$HOME/.pi/agent/sessions"
# ~/.bashrc sources pi/rpi/bashrc: mise, atuin, starship, fnox warmed at sign-in, pi().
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
# Blocks write/edit outside the project (the sandbox is the real boundary).
ln -sfn "$here/extensions/write-guard.ts" "$agent/extensions/write-guard.ts"
# MCP servers: Context7 and Exa (hosted, keys from the proxy) and atuin.
link "$here/mcp.json" "$agent/mcp.json"
# Instructions for every pi session on the Pi (the Mac's agents/AGENTS.md
# assumes tuios and nono).
link "$here/AGENTS.md" "$agent/AGENTS.md"
# pi's examples: subagents, /plan, todos, a git checkpoint per turn
# (extensions/README.md), and the subagents they run.
for ext in subagent plan-mode todo.ts git-checkpoint.ts; do
  ln -sfn "$here/extensions/$ext" "$agent/extensions/$ext"
done
mkdir -p "$agent/agents"
for a in "$here"/agents/*.md; do
  ln -sfn "$a" "$agent/agents/$(basename "$a")"
done
# Claude Code skills that hold on the Pi; the rest assume tuios, nono or the
# JVM. pi reads Agent Skills from here, not from ~/.claude/skills.
mkdir -p "$agent/skills"
for s in systematic-debugging test-driven-development request-review; do
  ln -sfn "$repo/claude/skills/$s" "$agent/skills/$s"
done
# Links left by earlier versions of this setup.
# launch and fnox.toml stay in the checkout: pi can write ~/.pi/agent.
for old in bin fnox skills/web-research launch fnox.toml; do
  [ -L "$agent/$old" ] && rm -f "$agent/$old"
done

# atuin's pi extension (~/.pi/agent/extensions/atuin.ts) records each command
# pi's bash tool runs in atuin's history, with author pi. atuin writes it with
# its own absolute path, so mise's shim goes first: a version path would break
# at the next `mise upgrade atuin`. https://docs.atuin.sh/latest/guide/agent-hooks/
if [ -x "$shims/atuin" ]; then
  PATH="$shims:$PATH" atuin setup --only --agent-history --agents pi --no-import \
    || echo "WARN atuin setup for pi failed; rerun: atuin setup --only --agent-history --agents pi"
else
  echo "atuin not installed yet: run mise install, then this script again"
fi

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
