-- Spec for lua/andrew/vault/picker_speed.lua and fzf_look.info_command(), the
-- speed line on the info line of the vault's fzf-lua pickers.
--
-- WHAT THIS IS GUARDING
--   1. The info command, run by a real POSIX shell with fzf's variables set,
--      prints `matched/total`, the summary and the duration on one line, also
--      when the summary holds quotes, `$`, backslashes and ANSI colour.
--   2. A picker's other fzf options survive, and the caller's table is not
--      modified.
--   3. A live picker's info line shows the LATEST record, and only the counts
--      before the first one.
--   4. Durations read as whole milliseconds below a second, seconds above.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_speed_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq = _H.test, _H.assert_eq

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path

local speed = require("andrew.vault.picker_speed")
local rows = require("andrew.vault.picker_rows")

print("\n=== Vault picker speed ===\n")

--- What fzf would show for `command` with 3 of 10 rows matching, colour stripped.
---@param command string
---@return string
local function run_info(command)
  local result = vim.system({ "sh", "-c", command }, { env = { FZF_MATCH_COUNT = "3", FZF_TOTAL_COUNT = "10" } }):wait()
  assert_eq(result.code, 0, "info command failed: " .. tostring(result.stderr))
  return rows.strip(result.stdout or "")
end

test("the info command prints counts, summary and duration on one line", function()
  vim.api.nvim_set_hl(0, "Comment", { fg = "#808080" })
  vim.api.nvim_set_hl(0, "DiagnosticWarn", { fg = "#ffaa00" })
  local summary = rows.paint("warn", [[it's "$HOME" `x` \n 50%]])
  local options = speed.fzf_opts(14.4, summary)
  assert_eq(run_info(options["--info-command"] --[[@as string]]), [[3/10  ·  it's "$HOME" `x` \n 50%  ·  14ms]])
  assert_eq(run_info(speed.fzf_opts(0.2)["--info-command"] --[[@as string]]), "3/10  ·  0ms")
  assert_eq(run_info(require("andrew.utils.fzf_look").info_command()), "3/10\n", "the global look keeps bare counts")
end)

test("other fzf options survive and the caller's table is untouched", function()
  local mine = { ["--no-sort"] = "", ["--header"] = "hint" }
  local options = speed.fzf_opts(5, nil, mine)
  assert_eq(options["--no-sort"], "")
  assert_eq(options["--header"], "hint")
  assert_eq(mine["--info-command"], nil, "the caller's table must not be modified")
end)

test("a live picker's info line shows the latest record", function()
  local live = speed.live()
  local command = live:fzf_opts({ ["--disabled"] = true })["--info-command"] --[[@as string]]
  assert_eq(run_info(command), "3/10", "before the first record: counts only")
  live:record(12, "first")
  live:record(1500, "second")
  assert_eq(run_info(command), "3/10  ·  second  ·  1.5s")
end)

test("durations: whole milliseconds below a second, seconds above", function()
  assert_eq(speed.format_duration(0.4), "0ms")
  assert_eq(speed.format_duration(999.4), "999ms")
  assert_eq(speed.format_duration(1000), "1.0s")
  assert_eq(speed.format_duration(12345), "12.3s")
end)

_H.finish()
