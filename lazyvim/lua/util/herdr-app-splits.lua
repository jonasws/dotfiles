-- Ctrl+hjkl across Neovim windows and Herdr app panes: a move that leaves
-- Neovim's window where it was goes to the pane beside it instead. The Herdr
-- app takes no Ctrl+hjkl itself, so the key reaches Neovim in the first place.
local M = {}

local function app(args)
  vim.system(vim.list_extend({ "herdr-app", "do" }, args))
end

local function move(wincmd, dir)
  return function()
    local before = vim.api.nvim_get_current_win()
    vim.cmd("wincmd " .. wincmd)
    if vim.api.nvim_get_current_win() == before then
      app({ "pane.go:" .. dir })
    end
  end
end

-- At the edge in that direction: resize the Herdr pane rather than the window.
local function resize(wincmd, dir, cmd)
  return function()
    local before = vim.api.nvim_get_current_win()
    vim.cmd("wincmd " .. wincmd)
    local alone = vim.api.nvim_get_current_win() == before
    vim.api.nvim_set_current_win(before)
    if alone then
      app({ "pane.resize", "--direction", dir })
    else
      vim.cmd(cmd)
    end
  end
end

M.move_cursor_left = move("h", "left")
M.move_cursor_down = move("j", "down")
M.move_cursor_up = move("k", "up")
M.move_cursor_right = move("l", "right")
M.resize_left = resize("h", "left", "vertical resize -3")
M.resize_right = resize("l", "right", "vertical resize +3")
M.resize_up = resize("k", "up", "resize -3")
M.resize_down = resize("j", "down", "resize +3")

return M
