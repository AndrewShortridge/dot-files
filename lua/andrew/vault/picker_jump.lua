--- fzf-lua actions for a picker whose rows are places in one buffer (outline,
--- footnotes, the buffer link check, ...): Enter jumps there in the current
--- window; ctrl-s / ctrl-v / ctrl-t first show the buffer in a split / vsplit /
--- tab, then jump. picker_header labels Enter "jump" and the other keys by
--- their standard labels.

local header = require("andrew.vault.picker_header")

local M = {}

--- The place a selected row stands for: its 1-based line and 0-based column
--- (the column defaults to 0), or nil when the row stands for nothing.
---@alias VaultPickerLocate fun(selected: string[], picker_opts: table): line: integer?, column: integer?

---@class VaultPickerJumpOptions
---@field center? boolean `zz` after the jump

--- The window command each standard key runs before the jump.
---@type table<string, string>
local OPEN_COMMANDS = {
  ["ctrl-s"] = "split",
  ["ctrl-v"] = "vsplit",
  ["ctrl-t"] = "tab split",
}

--- Enter, ctrl-s, ctrl-v and ctrl-t actions jumping to the place `locate`
--- reads from the selected row, in buffer `bufnr`.
---@param bufnr integer
---@param locate VaultPickerLocate
---@param options? VaultPickerJumpOptions
---@return table<string, table|function>
function M.actions(bufnr, locate, options)
  local center = options ~= nil and options.center == true

  ---@param open_command string|nil window command run first, nil for the current window
  ---@return fun(selected: string[]|nil, picker_opts: table|nil)
  local function jump_with(open_command)
    return function(selected, picker_opts)
      local line, column = locate(selected or {}, picker_opts or {})
      if not line or line < 1 or not vim.api.nvim_buf_is_valid(bufnr) then
        return
      end
      if open_command then
        vim.cmd(open_command)
      end
      if vim.api.nvim_win_get_buf(0) ~= bufnr then
        vim.api.nvim_win_set_buf(0, bufnr)
      end
      line = math.min(line, vim.api.nvim_buf_line_count(bufnr))
      vim.api.nvim_win_set_cursor(0, { line, math.max(column or 0, 0) })
      if center then
        vim.cmd("normal! zz")
      end
    end
  end

  local actions = { ["default"] = header.action(jump_with(nil), "jump") } ---@type table<string, table|function>
  for key, open_command in pairs(OPEN_COMMANDS) do
    actions[key] = jump_with(open_command)
  end
  return actions
end

return M
