-- Rex configuration, linked to ~/.config/rex/init.lua. Reload with
-- `rex config reload`; `rex config check` validates without applying.
--
-- Rex hosts the panes, and tuios when it runs in one: the pane chords are
-- direct Cmd shortcuts, handed to tuios when it is in front. Splits keep WezTerm's meaning (see
-- wezterm/dot-wezterm.lua). Font and theme live in the app's Settings, not in
-- this file: Rex has no Lua option for them yet.
--
-- tuios is also the backend (the setup line at the end): a split or tab opened
-- with Cmd+R/D/T is a pane of the tuios session `rex`, which Rex draws through
-- `tuios pane-view`. The pane outlives Rex. BACKEND = false gives plain Rex
-- shells again.
local BACKEND = true
local BACKEND_SESSION = 'rex'

local tuios = require('tuios')
local TERMINAL = 'com.superlogical.terminal'

-- A backend block shows tuios as its foreground process, as a tuios client
-- does. The resume record pane-view leaves tells them apart, and names the
-- pane.
local function backend_pane(ctx)
  local ok, records = pcall(rex.block.call, TERMINAL, 'program_resume_records', { block_id = ctx.block_id })
  if not ok then
    return nil
  end
  return tuios.owned_pane(records)
end

-- What runs in front in a tuios pane, which Rex cannot see past pane-view.
local function pane_foreground(session, window)
  local r = rex.exec({ tuios.program(), 'list-windows', '-s', session, '--foreground', '--json' }, { timeout = 5 })
  local list = r and r.ok and rex.json.decode(r.stdout)
  for _, w in ipairs(type(list) == 'table' and list.windows or {}) do
    if w.window_id == window then
      return w.foreground_processes and w.foreground_processes[1]
    end
  end
  return nil
end

-- Ctrl+hjkl moves (unzooming a zoomed pane, wrapping at the edge) and
-- Ctrl+Shift+hjkl resizes across Rex panes and Neovim
-- windows as one grid. Neovim side: lazyvim/lua/plugins/smart-splits.lua, whose
-- Rex backend calls back into the `rex` CLI at a Neovim edge. While Neovim runs
-- in a pane the keys belong to it, found by the block's foreground process.
local function foreground_is(ctx, names)
  local fg
  local session, window = backend_pane(ctx)
  if session then
    fg = pane_foreground(session, window)
  else
    local res = rex.call('block.method', {
      session_id = ctx.session_id,
      block_id = ctx.block_id,
      method = 'process',
    })
    local info = res and res.result or res
    fg = info and info.foreground
  end
  if not fg then
    return false
  end
  -- name is not always the executable's own name, so argv0 counts too.
  local argv0 = (fg.argv0 or ''):match '[^/]*$'
  return names[fg.name] == true or names[argv0] == true
end

local VIM = { nvim = true, vim = true, vi = true }

-- A multiplexer in a pane owns the pane keys: Ctrl+hjkl, Ctrl+B and the Cmd
-- chords go to it instead of Rex.
local TUIOS = { tuios = true }
local MUX = { tuios = true, herdr = true }

local function nvim_owns_keys(ctx)
  return foreground_is(ctx, VIM)
end

-- Pickers use Ctrl+hjkl themselves (tv: help, layout, and walking its list), so
-- while one runs in the foreground it gets the moves. They don't use
-- Ctrl+Shift+hjkl, so resizing ignores this. Same list as wezterm/dot-wezterm.lua.
local PICKERS = { tv = true, fzf = true }

-- Ctrl+hjkl moves between the tiled panes, which a floating layer (a picker,
-- the scrollback editor) sits on top of, so the layer gets the keys. A tv or
-- fzf started by hand in a tiled pane is found by its foreground process; the
-- layers' own commands run without job control, which hides the program behind
-- `login`, so the process name can't be used there.
local function in_floating_layer(ctx, view)
  for _, window in ipairs(view and view.windows or {}) do
    for _, layer in ipairs(window.layers or {}) do
      if layer.kind == 'floating' then
        for _, block in ipairs(layer.blocks or {}) do
          if block.block_id == ctx.block_id then
            return true
          end
        end
      end
    end
  end
  return false
end

local function picker_wants_keys(ctx, view)
  if in_floating_layer(ctx, view) then
    return true
  end
  return foreground_is(ctx, PICKERS)
end

rex.action {
  name = 'smart_splits_resize',
  title = 'Smart Splits: Resize Pane',
  args = { key = 'string', direction = 'string' },
  run = function(ctx, args)
    -- Functions bound with rex.bind can't queue client actions, so this is an
    -- action: it forwards the chord to Neovim or resizes the Rex pane itself.
    if nvim_owns_keys(ctx) or foreground_is(ctx, MUX) then
      rex.client.queue('pane.send_key', { key = args.key })
    else
      rex.client.queue('pane.resize', { direction = args.direction, amount = 3 })
    end
  end,
}

for key, direction in pairs { h = 'left', j = 'down', k = 'up', l = 'right' } do
  rex.bind('ctrl+' .. key, function(ctx)
    local view = rex.session.view { session_id = ctx.session_id }
    if nvim_owns_keys(ctx) or foreground_is(ctx, MUX) or picker_wants_keys(ctx, view) then
      return false
    end
    -- A zoomed block reports every direction as an edge, so unzoom first, then
    -- move, wrapping to the opposite side at an edge. Same as herdr-splits.
    for _, window in ipairs(view and view.windows or {}) do
      if window.zoomed_block_id and window.focused_block_id == ctx.block_id then
        rex.session.zoom_block { session_id = ctx.session_id, block_id = ctx.block_id, zoom = false }
      end
    end
    rex.session.focus_direction { direction = direction, wrap = true }
    return true
  end)
  rex.bind('ctrl+shift+' .. key, 'smart_splits_resize', {
    key = 'ctrl+shift+' .. key,
    direction = direction,
  })
end

-- Cmd+R/D split right/down (as in WezTerm), Cmd+T opens a tab, Cmd+W closes,
-- Cmd+K goes anywhere. With a tuios client in front they do tuios's own
-- version, as in Ghostty. Rex never sends Cmd to a program, so the tuios action
-- runs through `tuios run-command` in the client the pane shows (tuios.lua
-- finds it). A backend block counts as a plain pane: its splits are backend
-- splits too, and Cmd+K lists every tuios agent and pane in Rex's palette
-- (tuios_rail), focusing the block that shows the pick or opening it in a
-- split. Rex's own Go to Anything stays on Cmd+P.

local function tuios_action(ctx, name)
  local session, why = tuios.session_of(ctx)
  if session == nil then
    error(why, 0)
  end
  local r, err = rex.exec({ tuios.program(), 'run-command', '-s', session, 'Action', name }, { timeout = 20 })
  if r == nil then
    error(err, 0)
  end
  if not r.ok then
    error(r.stderr, 0)
  end
end

local SPLIT = BACKEND and 'tuios_split' or 'pane.split'
local TAB = BACKEND and 'tuios_new_tab' or 'client.tab.new'

for _, chord in ipairs {
  { 'cmd+r', SPLIT, { direction = 'right' }, 'split_vertical' },
  { 'cmd+d', SPLIT, { direction = 'down' }, 'split_horizontal' },
  { 'cmd+t', TAB, {}, 'user:ws-new-super-t' },
  { 'cmd+w', 'client.close', {}, 'user:close-pane-cmd-w' },
  { 'cmd+k', BACKEND and 'tuios_rail' or 'pane.go_to', {}, 'choose_tree' },
} do
  local key, action, args, tuios_name = chord[1], chord[2], chord[3], chord[4]
  local name = 'chord_' .. key:gsub('%+', '_')
  rex.action {
    name = name,
    title = 'Rex or tuios: ' .. key,
    run = function(ctx)
      if foreground_is(ctx, TUIOS) then
        return tuios_action(ctx, tuios_name)
      end
      if action:find('^tuios_') then
        local _, err = rex.invoke(action, args)
        if err then
          error(err, 0)
        end
      else
        rex.client.queue(action, args)
      end
    end,
  }
  rex.bind(key, name)
end

-- Option is the us-altgr-intl compose layer, so no chord here uses it.
rex.bind('cmd+ctrl+=', 'pane.balance')

-- tuios's Cmd+, (go-to picker) in Rex land: switch the tuios client in the
-- focused pane to another session, or attach one in a new Rex window.
rex.bind('cmd+shift+k', 'tuios_switch_session')

rex.bind('cmd+shift+enter', 'pane.zoom')

-- Bound explicitly: the default Cmd+Plus does not fire (Rex Beta feedback
-- "cmd+`+` not working"), and `=` is the unshifted key on this layout.
rex.bind('cmd+=', 'client.font.increase')
rex.bind('cmd+-', 'client.font.decrease')
rex.bind('cmd+0', 'client.font.reset')

-- Ctrl+B is herdr's prefix, as a one-shot `prefix` mode (popup keys are in
-- popups.lua). With tuios or herdr in front, Ctrl+B goes to them, since they
-- use the same prefix. Elsewhere Ctrl+B twice sends one through.
rex.action {
  name = 'prefix',
  title = 'Prefix: Rex Keys, or Ctrl+B for tuios',
  run = function(ctx)
    if foreground_is(ctx, MUX) then
      rex.client.queue('pane.send_key', { key = 'ctrl+b' })
    else
      rex.client.queue('client.mode.enter', { name = 'prefix', once = true })
    end
  end,
}
rex.bind('ctrl+b', 'prefix')
rex.bind('prefix/ctrl+b', 'pane.send_key', { key = 'ctrl+b' })

-- herdr's default prefix keys for tabs, panes and workspaces (sessions here).
-- Left out: prefix+h/j/k/l, which Ctrl+hjkl cover (and l is lazygit), and detach.
for key, action in pairs {
  ['c'] = 'client.tab.new',
  ['shift+x'] = 'client.tab.close',
  ['shift+t'] = 'client.tab.rename',
  ['n'] = 'client.tab.next',
  ['p'] = 'client.tab.previous',
  ['x'] = 'pane.close',
  ['z'] = 'pane.zoom',
  ['v'] = 'pane.split.right',
  ['-'] = 'pane.split.down',
  ['shift+n'] = 'session.new',
  ['shift+d'] = 'session.close',
  ['shift+w'] = 'session.rename',
  ['ctrl+n'] = 'session.next',
  ['ctrl+p'] = 'session.previous',
} do
  rex.bind('prefix/' .. key, action)
end

-- prefix+1..9 jumps to that tab; Rex counts tabs from 1.
for i = 1, 9 do
  rex.bind('prefix/' .. i, 'client.tab.goto', { index = i })
end

-- Ctrl+B [ is Rex's copy mode, as in tmux. Ctrl+B e is herdr's edit_scrollback:
-- it snapshots the pane's screen and scrollback into a floating $EDITOR (Neovim
-- by default) with the cursor on the last line. buftype=nofile keeps the buffer
-- editable but refuses :w and never counts as modified, so you can reshape text
-- before yanking it and :q closes without a warning. A full-screen program has
-- no scrollback, so inside one the snapshot is just its screen.
rex.action {
  name = 'edit_scrollback',
  title = 'Edit Scrollback in $EDITOR',
  run = function()
    local shot = rex.block.call('com.superlogical.terminal', 'format', {
      format = 'text',
      trim = true,
      unwrap = true,
    })
    if not shot or not shot.content then
      return
    end
    local path = os.tmpname()
    local file = io.open(path, 'w')
    if not file then
      return
    end
    file:write(shot.content)
    file:close()
    rex.session.new_layer {
      bounds = { 0.04, 0.04, 0.92, 0.92 },
      focus = true,
      layout = {
        block = {
          flavor = 'com.superlogical.terminal.shell',
          label = 'scrollback',
          options = {
            command = {
              'sh',
              '-c',
              'f=$1; "${EDITOR:-nvim}" -n -c "setlocal buftype=nofile" + "$f"; rm -f "$f"',
              'sh',
              path,
            },
          },
        },
      },
    }
  end,
}

rex.bind('prefix/[', 'pane.copy_mode.enter')

-- Neovim in a backend pane runs where tuios started it, with no REX_SESSION,
-- so smart-splits cannot hand an edge back to Rex. Ctrl+B and an arrow moves
-- between Rex panes from anywhere.
for _, direction in ipairs { 'left', 'down', 'up', 'right' } do
  rex.action {
    name = 'focus_' .. direction,
    title = 'Focus the Rex Pane ' .. direction:gsub('^%l', string.upper),
    run = function()
      rex.session.focus_direction { direction = direction, wrap = true }
    end,
  }
  rex.bind('prefix/' .. direction, 'focus_' .. direction)
end
rex.bind('prefix/e', 'edit_scrollback')

-- Popups and pickers in the prefix mode (popups.lua). The table is
-- television/hotkeys/rex.tsv.
require('popups').bind()

require('nono_approvals')
require("tuios").setup{
  keys = "suggested",
  -- keys = false: Cmd+R/D/T above already open backend splits and tabs, with
  -- WezTerm's directions (tuios's own keys put Cmd+D to the right).
  backend = BACKEND and { session = BACKEND_SESSION, keys = false } or nil,
} -- added by tuios integration
