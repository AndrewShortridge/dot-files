--- Speed information for the vault's fzf-lua pickers, shown on fzf's info line.
---
--- Every vault picker reports how long it took to build its rows, after fzf's
--- own `matched/total`, and may add a short summary before it:
---
---   12/340  ·  23 matches in 9 files  ·  14ms
---
--- It lives on the info line (`--info-command`, inline right of the prompt),
--- not in the list: a stats row inside the list could be selected, previewed
--- and handed to file actions as if it were a file.
---
--- The time runs from the picker being asked for (start(), first thing in the
--- picker function, before any index query or `rg` spawn) to its rows being
--- ready (since(), just before `fzf_exec`). fzf's own start-up is not in it.
---
--- Pickers built once: `fzf_opts = speed.fzf_opts(speed.since(started), summary, other_fzf_opts)`.
--- Live pickers, whose rows are rebuilt per keystroke: `local live = speed.live()`
--- once, `live:record(speed.since(started), summary)` in the provider before it
--- returns rows, and `fzf_opts = live:fzf_opts(other_fzf_opts)`. The info
--- line reads the latest record from a file on each refresh.

local rows = require("andrew.vault.picker_rows")

local M = {}

local SEPARATOR = "  ·  "

--- A start mark for since().
---@return integer
function M.start()
  return vim.uv.hrtime()
end

--- Milliseconds since a start() mark.
---@param started integer
---@return number
function M.since(started)
  return (vim.uv.hrtime() - started) / 1e6
end

--- `elapsed_ms` as shown: whole milliseconds below a second, else seconds.
---@param elapsed_ms number
---@return string
function M.format_duration(elapsed_ms)
  if elapsed_ms < 1000 then
    return string.format("%dms", math.floor(elapsed_ms + 0.5))
  end
  return string.format("%.1fs", elapsed_ms / 1000)
end

--- What follows `matched/total` on the info line: the summary (plain or
--- already painted) and the duration, each behind a muted separator.
---@param elapsed_ms number
---@param summary? string
---@return string
function M.suffix(elapsed_ms, summary)
  local separator = rows.paint("muted", SEPARATOR)
  local text = separator
  if summary and summary ~= "" then
    text = text .. summary .. separator
  end
  return text .. rows.paint("muted", M.format_duration(elapsed_ms))
end

--- `fzf_opts` (copied) with an `--info-command` showing the speed.
---@param elapsed_ms number
---@param summary? string
---@param fzf_opts? table<string, string|boolean>
---@return table<string, string|boolean>
function M.fzf_opts(elapsed_ms, summary, fzf_opts)
  local options = vim.deepcopy(fzf_opts or {})
  options["--info-command"] = require("andrew.utils.fzf_look").info_command(M.suffix(elapsed_ms, summary))
  return options
end

---@class VaultPickerSpeedLive
---@field path string file the info line reads the latest record from
local Live = {}
Live.__index = Live

--- Record the speed of the rows about to be returned.
---@param elapsed_ms number
---@param summary? string
function Live:record(elapsed_ms, summary)
  local file = io.open(self.path, "w")
  if file then
    file:write(M.suffix(elapsed_ms, summary))
    file:close()
  end
end

--- `fzf_opts` (copied) with an `--info-command` reading the latest record.
---@param fzf_opts? table<string, string|boolean>
---@return table<string, string|boolean>
function Live:fzf_opts(fzf_opts)
  local options = vim.deepcopy(fzf_opts or {})
  options["--info-command"] = require("andrew.utils.fzf_look").info_command(nil, self.path)
  return options
end

--- Speed of a live picker. Starts empty: until the first record the info line
--- shows `matched/total` alone.
---@return VaultPickerSpeedLive
function M.live()
  local live = setmetatable({ path = vim.fn.tempname() }, Live)
  local file = io.open(live.path, "w")
  if file then
    file:close()
  end
  return live
end

return M
