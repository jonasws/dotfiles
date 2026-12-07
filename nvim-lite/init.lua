-- Neovim for short edits: fish's Ctrl+O, Claude Code's prompt (Ctrl+G) and
-- tuios scrollback. Loaded with -u by ./nvim-lite, inside the liflig-editor
-- nono profile, so LazyVim, LSPs, completion and formatters never start. Plugins come from LazyVim's install
-- (read-only inside the agent sandbox), and their options from the LazyVim
-- specs, so both editors look and behave alike.
local lazy = vim.fn.stdpath("data") .. "/lazy/"
local specs = vim.fn.expand("~/dotfiles/lazyvim/lua/")

local function spec_opts(file, name)
  local ok, spec = pcall(dofile, specs .. "plugins/" .. file .. ".lua")
  if not ok then
    return {}
  end
  for _, s in ipairs(spec) do
    if type(s) == "table" and (s.name == name or (type(s[1]) == "string" and s[1]:find(name, 1, true))) then
      return s.opts or {}
    end
  end
  return {}
end

local function add(dir)
  if vim.uv.fs_stat(dir) then
    vim.opt.rtp:prepend(dir)
    return true
  end
end

vim.g.mapleader = " "
vim.g.maplocalleader = "\\"
vim.opt.rtp:prepend(specs:sub(1, -2))

-- LazyVim's defaults that matter for prose, then your own overrides.
vim.opt.number = true
vim.opt.relativenumber = true
vim.opt.signcolumn = "yes"
vim.opt.expandtab = true
vim.opt.shiftwidth = 2
vim.opt.ignorecase = true
vim.opt.smartcase = true
vim.opt.undofile = true
vim.opt.confirm = true
vim.opt.conceallevel = 2
vim.opt.splitright = true
vim.opt.splitbelow = true
dofile(specs .. "config/options.lua")

-- The text edited here can come from an agent or a pane's output.
vim.opt.modeline = false
vim.opt.exrc = false
-- The sandbox grants the edited file, not its folder, so write in place.
vim.opt.backupcopy = "yes"
vim.opt.writebackup = false
-- No pbcopy in the sandbox; the terminal (tuios, Ghostty) holds the clipboard.
vim.g.clipboard = "osc52"

if add(lazy .. "catppuccin") then
  require("catppuccin").setup(spec_opts("colorscheme", "catppuccin"))
  vim.cmd.colorscheme("catppuccin-nvim")
end

add(lazy .. "mini.icons")
if add(lazy .. "render-markdown.nvim") then
  local opts = vim.deepcopy(spec_opts("markdown", "render-markdown"))
  opts.completions = nil
  require("render-markdown").setup(opts)
end

vim.api.nvim_create_autocmd("FileType", {
  pattern = { "markdown", "gitcommit", "text" },
  callback = function(ev)
    vim.opt_local.wrap = true
    vim.opt_local.linebreak = true
    vim.opt_local.spell = true
    pcall(vim.treesitter.start, ev.buf)
  end,
})

-- Between Neovim's own windows only: crossing into tuios panes would need its
-- socket, which the sandbox does not grant.
vim.keymap.set("n", "<C-h>", "<C-w>h")
vim.keymap.set("n", "<C-j>", "<C-w>j")
vim.keymap.set("n", "<C-k>", "<C-w>k")
vim.keymap.set("n", "<C-l>", "<C-w>l")

-- A few of LazyVim's keys that fingers expect in any buffer.
local map = vim.keymap.set
map({ "n", "x" }, "j", "v:count == 0 ? 'gj' : 'j'", { expr = true, silent = true })
map({ "n", "x" }, "k", "v:count == 0 ? 'gk' : 'k'", { expr = true, silent = true })
map({ "i", "x", "n", "s" }, "<C-s>", "<cmd>w<cr><esc>", { desc = "Save" })
map({ "i", "n" }, "<esc>", "<cmd>noh<cr><esc>", { desc = "Clear hlsearch" })
map("x", "<", "<gv")
map("x", ">", ">gv")
map("n", "<A-j>", "<cmd>m .+1<cr>==")
map("n", "<A-k>", "<cmd>m .-2<cr>==")
map("x", "<A-j>", ":m '>+1<cr>gv=gv", { silent = true })
map("x", "<A-k>", ":m '<-2<cr>gv=gv", { silent = true })
map("n", "<leader>qq", "<cmd>qa<cr>", { desc = "Quit all" })
