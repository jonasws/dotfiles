-- Popups and pickers in init.lua's ctrl+b prefix mode, modelled on herdr's command
-- keys (herdr/config.toml). Each command runs through the login shell, for
-- mise's and Homebrew's PATH, in the folder of the pane the key was pressed in.
-- The herdr popup scripts read that folder from HERDR_ACTIVE_PANE_CWD.

local SHELL = "com.superlogical.terminal.shell"

local M = {}

local function cwd(ctx)
  local home = os.getenv("HOME")
  if not ctx.block_id then return home end
  local res = rex.call("block.method", { session_id = ctx.session_id, block_id = ctx.block_id, method = "process" })
  local info = res and res.result or res
  local fg = info and info.foreground
  return fg and fg.cwd or home
end

local function argv(ctx, command)
  return { "env", "HERDR_ACTIVE_PANE_CWD=" .. cwd(ctx), os.getenv("SHELL") or "/bin/zsh", "-l", "-c", command }
end

local function block(ctx, command)
  return rex.layout.block{ flavor = SHELL, options = { command = argv(ctx, command), shell = "none" } }
end

-- A zoomed split that closes when its command exits, as herdr's popups.
local function popup(ctx, command)
  local split, err = rex.session.new_split{
    direction = "horizontal", side = "after", focus = true, layout = block(ctx, command),
  }
  if err ~= nil then error(err, 0) end
  local id = split.block_ids and split.block_ids[1]
  if id then rex.session.zoom_block{ block_id = id, zoom = true } end
  return { block_id = id }
end

-- A centred floating layer, width and height as fractions of the window.
local function float(ctx, command, width, height)
  local _, err = rex.session.new_layer{
    bounds = { (1 - width) / 2, (1 - height) / 2, width, height },
    focus = true,
    layout = block(ctx, command),
  }
  if err ~= nil then error(err, 0) end
end

local keys = {
  { "l", "popup_lazygit_status", "lazygit Status", "~/.config/herdr/scripts/lazygit-popup.sh status" },
  { "shift+l", "popup_lazygit_log", "lazygit Log", "~/.config/herdr/scripts/lazygit-popup.sh log" },
  { "y", "popup_yazi", "yazi", "~/.config/herdr/scripts/yazi-popup.sh" },
  { "t", "popup_tsk", "tsk Board", "tsk" },
  { "ctrl+e", "popup_tsk_notes", "Edit tsk Notes", "~/.config/herdr/scripts/tsk-notes.sh" },
  { "r", "popup_repos", "Git Repo Picker", "tv git-repos", { 0.9, 0.8 } },
  { "shift+h", "popup_hotkeys", "Hotkeys", "tv hotkeys", { 0.9, 0.8 } },
  { "shift+o", "popup_aws", "AWS Profiles", "tv aws-profiles", { 0.8, 0.8 } },
}

for _, k in ipairs(keys) do
  local _, name, title, command, size = k[1], k[2], k[3], k[4], k[5]
  rex.action{
    name = name,
    title = title,
    category = "popups",
    run = function(ctx)
      if size then return float(ctx, command, size[1], size[2]) end
      return popup(ctx, command)
    end,
  }
end

function M.bind()
  for _, k in ipairs(keys) do
    rex.bind("prefix/" .. k[1], k[2])
  end
end

return M
