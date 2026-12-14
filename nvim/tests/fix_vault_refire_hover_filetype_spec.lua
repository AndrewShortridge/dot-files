-- Regression spec: the first LSP hover float of a session keeps ft=markdown
-- and its tree-sitter highlighting, code fences included.
--
-- vault/init.lua's once-only markdown FileType autocmd re-fires FileType,
-- BufReadPost and BufEnter at the buffer that triggered it, and the first
-- markdown buffer of a session is often a hover float: unnamed,
-- buftype=nofile. BufReadPost runs the runtime's filetype detection too; with
-- no name to match it guesses from the contents, and a hover whose first line
-- is `# fortls` matched `setf FALLBACK conf`. The float turned conf, its
-- tree-sitter highlighter stopped, and the Fortran fence lost its colours --
-- on the first hover only, since the autocmd is once-only.
--
-- Discriminating power: with BufReadPost re-fired unconditionally, every test
-- here fails (filetype "conf", no highlighter, no injected tree).
--
-- Run with: nvim --headless -u NONE -l tests/fix_vault_refire_hover_filetype_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

local config = vim.fn.stdpath("config")
package.path = config .. "/lua/?.lua;" .. config .. "/lua/?/init.lua;" .. package.path
vim.opt.runtimepath:prepend(config)
vim.opt.runtimepath:append(config .. "/after")
-- The fortran parser for the fence's injection, and the
-- `set-lang-from-info-string!` directive queries/markdown/injections.scm runs,
-- registered as plugins/treesitter.lua does.
vim.opt.runtimepath:append(vim.fn.stdpath("data") .. "/lazy/nvim-treesitter")
require("andrew.utils.ts_directive_compat").apply()
vim.cmd("filetype plugin on")
vim.cmd("syntax on") -- open_floating_preview stylizes markdown only with syntax on

vim.g.mapleader = " "
local tmp_vault = vim.fn.tempname() .. "-vault"
vim.fn.mkdir(tmp_vault, "p")
vim.g.vault_path = tmp_vault

require("andrew.vault") -- installs the once-only markdown FileType autocmd

-- The first markdown buffer of the session: a hover float, exactly as K opens it.
local fbuf, fwin = vim.lsp.util.open_floating_preview(
  { "# fortls", "```fortran", "SUBROUTINE HEAT(T)", "```" },
  "markdown",
  { focus = false }
)

-- Let the scheduled Phase B (and its re-fire) run.
vim.wait(1000, function()
  return false
end, 50)

test("the first hover float stays markdown", function()
  assert_true(vim.api.nvim_win_is_valid(fwin), "the float is still open:")
  assert_eq(vim.bo[fbuf].filetype, "markdown", "filetype of the first hover float:")
end)

test("the first hover float keeps its tree-sitter highlighting and Fortran fence", function()
  local hl = assert(
    vim.treesitter.highlighter.active[fbuf],
    "the float's tree-sitter highlighter is still running"
  )
  hl.tree:parse(true)
  assert_true(hl.tree:children().fortran ~= nil, "the fence is highlighted as Fortran")
end)

_H.finish()
