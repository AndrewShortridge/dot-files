local config = require("andrew.vault.config")
local ui = require("andrew.vault.ui")
local header = require("andrew.vault.picker_header")
local syntax = require("andrew.vault.search.syntax")

local M = {}

--- Keys that close the help float; its footer hint is built from this list.
local CLOSE_KEYS = { "q", "<Esc>" }

--- Display a floating window with the advanced search syntax reference.
function M.search_help()
  local lines = syntax.reference_lines()

  local float = ui.create_float_display({
    title = "Search Help",
    lines = lines,
    width = config.search.help_width,
    height = #lines,
    filetype = "markdown",
    close_keymaps = false,
  })

  local hints = {} ---@type VaultPickerHint[]
  for _, key in ipairs(CLOSE_KEYS) do
    vim.keymap.set("n", key, float.close, { buffer = float.buf, nowait = true, silent = true, desc = "Close search help" })
    hints[#hints + 1] = { key = key, label = "close", secondary = true }
  end
  local _, close_hints = header.float_lines(hints)
  vim.api.nvim_win_set_config(float.win, { footer = close_hints, footer_pos = "center" })
end

return M
