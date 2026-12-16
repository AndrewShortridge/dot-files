-- PATH inside Neovim, highest priority first: mason's bin dir, then conda's.
--
-- Mason's entry is added HERE, not by mason.nvim (whose own PATH handling is
-- switched off in plugins/lsp/mason.lua). mason.nvim only loads on :Mason, but
-- ty, ruff, prettier and eslint_d are resolved from $PATH the moment a
-- buffer opens.
vim.env.PATH = table.concat({
  vim.fn.stdpath("data") .. "/mason/bin",
  vim.fn.expand("$HOME/miniconda3/bin"),
  vim.env.PATH,
}, ":")

require("andrew.core")
require("andrew.lazy")
require("andrew.custom.plugins.terminal")
require("andrew.vault")
require("andrew.themes.toggle").setup()
require("andrew.utils.tabline").setup()
require("andrew.utils.markdown_renderer").setup()

vim.opt.termguicolors = true

-- kitty's Repo status save hook (in the kitty config): each file written tells
-- the kitty Sidebar to re-read that file's repository. Skipped where the kitty
-- config is not checked out or has no hook yet.
local repo_status_hook = vim.fn.expand("~/.config/kitty/scripts/repo-status-nvim-hook.lua")
if vim.uv.fs_stat(repo_status_hook) then
  dofile(repo_status_hook)
end
