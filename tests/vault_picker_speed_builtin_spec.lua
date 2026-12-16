-- Spec for lua/andrew/vault/picker_speed_builtin.lua: the speed on the info
-- line of fzf-lua's built-in grep pickers, timed by fzf-lua's own
-- fn_preprocess / fn_postprocess hooks in its headless child.
--
-- WHAT THIS IS GUARDING
--   1. The command fzf-lua hands fzf for `grep` and `live_grep`, run for real
--      (headless child, rg, row transform; fzf itself is not started), prints
--      exactly what it prints without timed(): query escaping, `rg_glob` and
--      `file_ignore_patterns` behave as before.
--   2. Running that command writes the duration the picker's info line reads:
--      `matched/total` alone before the run, `matched/total  ·  Nms` after.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_speed_builtin_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_match = _H.test, _H.assert_eq, _H.assert_match

-- lazydev loads fzf-lua's annotations into lua_ls from this line.
---@module "fzf-lua"

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))

local fzf = require("fzf-lua")
local fzf_core = require("fzf-lua.core")
local fzf_config = require("fzf-lua.config")
local rows = require("andrew.vault.picker_rows")
local timed = require("andrew.vault.picker_speed_builtin").timed

print("\n=== Vault picker speed: built-in pickers ===\n")

local vault = vim.fn.tempname() .. "-vault"
vim.fn.mkdir(vault .. "/notes", "p")
vim.fn.writefile({ "alpha (one)", "beta" }, vault .. "/a.md")
vim.fn.writefile({ "alpha two" }, vault .. "/b.md")
vim.fn.writefile({ "alpha three" }, vault .. "/notes/c.md")
vim.fn.writefile({ "alpha four" }, vault .. "/d.txt")

---@class VaultSpeedBuiltinPicker  what fzf-lua would have started fzf with
---@field command string  the shell command producing fzf's rows (`{q}` for a live query)
---@field opts table      the resolved options, `fzf_opts` included

-- fzf-lua returns before starting fzf when `_start = false` (core.lua
-- fzf_wrap, used by its "combine" picker); this wrapper records what it got.
local last_picker = nil ---@type VaultSpeedBuiltinPicker|nil
local fzf_wrap = fzf_core.fzf_wrap
---@param cmd string
---@param opts? fzf-lua.config.Resolved|{}
---@param convert_actions boolean?
---@return thread?, string, table
---@diagnostic disable-next-line: duplicate-set-field
fzf_core.fzf_wrap = function(cmd, opts, convert_actions)
  last_picker = { command = cmd, opts = opts or {} }
  return fzf_wrap(cmd, opts, convert_actions)
end

--- Options of a vault grep: rg's own flags, an ignore pattern (so the child
--- transforms rows) and no icons (nvim-web-devicons is not loaded here).
---@param extra table
---@return table
local function grep_opts(extra)
  return vim.tbl_extend("force", {
    cwd = vault,
    rg_opts = "--column --line-number --no-heading --color=never --smart-case --glob '*.md' -e",
    file_icons = false,
    git_icons = false,
    file_ignore_patterns = { "^b%.md" },
    silent = true,
    _start = false,
  }, extra)
end

--- What a picker would have started fzf with.
---@param picker fun(opts: table)  fzf.grep or fzf.live_grep
---@param opts table
---@return VaultSpeedBuiltinPicker
local function prepare(picker, opts)
  last_picker = nil
  picker(opts)
  local prepared = last_picker
  assert(prepared, "fzf-lua did not reach fzf_wrap")
  -- fzf.fzf() stores the picker's options for resume before starting fzf; the
  -- live child reads them back from there over RPC (make_entry.lua opts2).
  local resume_data = { opts = prepared.opts } ---@type { opts: table }
  fzf_config.__resume_data = resume_data
  return prepared
end

--- stdout of `command`, run by sh with this Neovim's event loop running (the
--- headless child calls back into it over RPC).
---@param command string
---@return string
local function run(command)
  local result = nil ---@type vim.SystemCompleted|nil
  ---@param completed vim.SystemCompleted
  vim.system({ "sh", "-c", command }, { text = true }, function(completed) result = completed end)
  vim.wait(10000, function() return result ~= nil end, 10)
  assert(result, "command did not finish: " .. command)
  assert_eq(result.stderr, "", "command wrote to stderr")
  return result.stdout or ""
end

--- The picker's info line with 3 of 10 rows matching, colour stripped.
---@param picker VaultSpeedBuiltinPicker
---@return string
local function info_line(picker)
  local command = picker.opts.fzf_opts["--info-command"] --[[@as string]]
  local result = vim.system({ "sh", "-c", command }, { env = { FZF_MATCH_COUNT = "3", FZF_TOTAL_COUNT = "10" } }):wait()
  return rows.strip(result.stdout or "")
end

test("grep: rows unchanged, run time on the info line", function()
  local search = { search = "alpha (one)" } -- escaped by fzf-lua: no_esc is unset
  local plain = prepare(fzf.grep, grep_opts(search))
  local timed_picker = prepare(fzf.grep, timed(grep_opts(search)))
  assert_eq(info_line(timed_picker), "3/10", "no record before the run")

  local expected = run(plain.command)
  assert_eq(expected, "a.md:1:1:alpha (one)\n")
  assert_eq(run(timed_picker.command), expected)
  assert_match(info_line(timed_picker), "^3/10  ·  %d+ms$")
end)

test("live_grep: rows unchanged per query, run time on the info line", function()
  -- A regex, as typed, with an `rg_glob` filter after the separator.
  local query = vim.fn.shellescape("alpha t[hw] -- notes/**")
  local plain = prepare(fzf.live_grep, grep_opts({}))
  local expected = run((plain.command:gsub("{q}$", query)))
  assert_eq(expected, "notes/c.md:1:1:alpha three\n")

  local timed_picker = prepare(fzf.live_grep, timed(grep_opts({})))
  assert_eq(info_line(timed_picker), "3/10", "no record before the first query")
  assert_eq(run((timed_picker.command:gsub("{q}$", query))), expected)
  assert_match(info_line(timed_picker), "^3/10  ·  %d+ms$")
end)

vim.fn.delete(vault, "rf")

_H.finish()
