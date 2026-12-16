-- Spec for andrew.utils.codediff_history: <CR> on a commit in `<leader>gT`'s
-- repository history (`:CodeDiff history`) opens the review tab on that
-- commit, and closing the review returns to the history.
--
-- WHAT THIS IS GUARDING
--
-- 1. <CR> on a commit row opens CodeDiff's explorer review of that commit
--    against its parent. Upstream's <CR> would only unfold the commit in the
--    list, which is what happens when CodeDiff's internals move and `attach`
--    can no longer find the history panel -- so this runs the real plugin.
-- 2. `q` in that review lands back on the history tab, even with another tab
--    to the right of the review, where `tabclose` would otherwise go.
--
-- Run with: nvim --headless -u NONE -l tests/codediff_history_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local codediff_root = vim.fn.stdpath("data") .. "/lazy/codediff.nvim"
if vim.fn.isdirectory(codediff_root) == 0 then
  print("  SKIP: codediff.nvim is not installed at " .. codediff_root)
  _H.finish()
  return
end
vim.opt.runtimepath:prepend(codediff_root)
vim.cmd.runtime("plugin/codediff.lua")
require("codediff").setup({})
require("andrew.utils.codediff_history").setup()

-- CodeDiff runs git itself; keep the user's git configuration out of it.
vim.env.GIT_CONFIG_GLOBAL = "/dev/null"
vim.env.GIT_CONFIG_SYSTEM = "/dev/null"

---@param directory string
---@param arguments string[]
---@return string output
local function git(directory, arguments)
  local command = { "git", "-C", directory, "-c", "user.name=Spec", "-c", "user.email=spec@example.invalid" }
  local result = vim.system(vim.list_extend(command, arguments), { text = true }):wait()
  assert(result.code == 0, "git " .. table.concat(arguments, " ") .. ": " .. (result.stderr or ""))
  return vim.trim(result.stdout or "")
end

---@param directory string
---@param file_name string
---@return string commit its full hash
local function commit_file(directory, file_name)
  vim.fn.writefile({ file_name }, directory .. "/" .. file_name)
  git(directory, { "add", file_name })
  git(directory, { "commit", "--quiet", "-m", "add " .. file_name })
  return git(directory, { "rev-parse", "HEAD" })
end

local repository = vim.fn.tempname()
vim.fn.mkdir(repository, "p")
git(repository, { "init", "--quiet" })
local first = commit_file(repository, "first.txt")
local second = commit_file(repository, "second.txt")

--- Tabpage and mode of every CodeDiffOpen, in order.
---@type { tabpage: integer, mode: string }[]
local opened = {}
vim.api.nvim_create_autocmd("User", {
  pattern = "CodeDiffOpen",
  callback = function(event)
    opened[#opened + 1] = { tabpage = event.data.tabpage, mode = event.data.mode }
  end,
})

---@param count integer
---@param what string
local function wait_for_open(count, what)
  assert(
    vim.wait(10000, function()
      return #opened >= count
    end, 20),
    "timed out waiting for " .. what
  )
  return opened[count]
end

test("<CR> on a commit opens its review; q returns to the history", function()
  vim.cmd({ cmd = "CodeDiff", args = { "--repo", repository, "history" } })
  local history = wait_for_open(1, "the history view")
  assert_eq(history.mode, "history", "first view:")

  -- A tab to the right of where the review will open, so a plain
  -- `tabclose` of the review would land here and not on the history.
  vim.cmd("$tabnew")
  vim.api.nvim_set_current_tabpage(history.tabpage)

  local panel = require("codediff.ui.lifecycle").get_panel_view(history.tabpage)
  vim.api.nvim_set_current_win(panel.winid)
  local short = second:sub(1, 7)
  local row
  for index, line in ipairs(vim.api.nvim_buf_get_lines(panel.bufnr, 0, -1, false)) do
    if line:find(short, 1, true) then
      row = index
      break
    end
  end
  assert_true(row ~= nil, "the second commit is listed")
  vim.api.nvim_win_set_cursor(panel.winid, { row, 0 })
  vim.api.nvim_feedkeys(vim.keycode("<CR>"), "x", false)

  local review = wait_for_open(2, "the review tab")
  assert_eq(review.mode, "explorer", "the view <CR> opened:")
  local context = require("codediff.ui.lifecycle").get_git_context(review.tabpage)
  assert_eq(context.original_revision, first, "compared from:")
  assert_eq(context.modified_revision, second, "compared to:")

  vim.api.nvim_set_current_tabpage(review.tabpage)
  vim.api.nvim_feedkeys("q", "x", false)
  assert_true(
    vim.wait(5000, function()
      return not vim.api.nvim_tabpage_is_valid(review.tabpage)
        and vim.api.nvim_get_current_tabpage() == history.tabpage
    end, 20),
    "q closed the review and returned to the history tab"
  )
end)

vim.fn.delete(repository, "rf")

_H.finish()
