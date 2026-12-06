-- =============================================================================
-- JSONL viewing: what a JSONL buffer gets when it is opened
-- =============================================================================
-- The entry module of the JSONL feature, called by ftplugin/jsonl.lua. It
-- attaches to a JSONL buffer: it binds the buffer's two keys, `<leader>jr`,
-- which toggles the record preview, and `<leader>jR`, which toggles the
-- record under the cursor between its full form and its trimmed form, and
-- builds the record source of a raw JSONL buffer; a change of the buffer's
-- filetype unbinds both keys. It also binds both keys in the preview's own
-- buffer, for the preview, through the same two functions, so each key has
-- one description wherever it is bound.
--
-- The record preview is required inside each key's callback, so attaching
-- loads nothing more than this module.
-- Pinned by tests/jsonl_record_preview_perf_spec.lua.

local M = {}

--- The key that toggles the record preview, bound in Normal mode by
--- `bind_record_preview_key`. `detach` unbinds it in a JSONL buffer; in the
--- preview's buffer it goes with the buffer.
local RECORD_PREVIEW_KEY = "<leader>jr"

--- The key that toggles the record under the cursor between its full form
--- and its trimmed form in the record preview, and opens the preview in full
--- form when it is closed, bound in Normal mode by `bind_full_record_key`.
--- `detach` unbinds it in a JSONL buffer; in the preview's buffer it goes
--- with the buffer.
local FULL_RECORD_KEY = "<leader>jR"

--- The record source of a raw JSONL buffer: a record's number is its line
--- number and its text is that buffer line.
---@param buffer integer
---@return JsonlRecordSource
local function raw_record_source(buffer)
  ---@type JsonlRecordSource
  return {
    buffer = buffer,
    -- The keys that open the preview and the preview's autocommands are
    -- local to `buffer`, so the current window shows `buffer`.
    record_number_at_cursor = function()
      return vim.api.nvim_win_get_cursor(0)[1]
    end,
    ---@param record_number integer
    record = function(record_number)
      return {
        text = vim.api.nvim_buf_get_lines(buffer, record_number - 1, record_number, true)[1],
        number = record_number,
        count = vim.api.nvim_buf_line_count(buffer),
      }
    end,
  }
end

--- Binds `RECORD_PREVIEW_KEY`, the key that toggles the record preview, in
--- Normal mode to `on_press`, local to `buffer`: in a JSONL buffer by
--- `attach`, and in the record preview's own buffer by the preview, so the
--- key has one description in both.
---@param buffer integer
---@param on_press fun()
function M.bind_record_preview_key(buffer, on_press)
  vim.keymap.set("n", RECORD_PREVIEW_KEY, on_press, {
    buffer = buffer,
    silent = true,
    desc = "JSONL: toggle the record preview of the record under the cursor",
  })
end

--- Binds the full form's key, `FULL_RECORD_KEY`, in Normal mode to
--- `on_press`, local to `buffer`: in a JSONL buffer by `attach`, and in the
--- record preview's own buffer by the preview, so the key has one
--- description in both.
---@param buffer integer
---@param on_press fun()
function M.bind_full_record_key(buffer, on_press)
  vim.keymap.set("n", FULL_RECORD_KEY, on_press, {
    buffer = buffer,
    silent = true,
    desc = "JSONL: toggle showing the record under the cursor in full in the record preview",
  })
end

--- Binds the two keys of a JSONL buffer, local to it: `<leader>jr` to the
--- record preview's `toggle`, and `<leader>jR` to its `toggle_full`, each
--- handed a record source of the buffer built the same way; and has both
--- unbound when the buffer's filetype changes.
---@param buffer integer
function M.attach(buffer)
  M.bind_record_preview_key(buffer, function()
    require("andrew.jsonl.record_preview").toggle(raw_record_source(buffer))
  end)
  M.bind_full_record_key(buffer, function()
    require("andrew.jsonl.record_preview").toggle_full(raw_record_source(buffer))
  end)

  -- `:help undo_ftplugin`: $VIMRUNTIME/ftplugin.vim runs `b:undo_ftplugin`
  -- on the buffer's next FileType event, before the new filetype's plugins,
  -- and then unlets it, so it is set again on every attach. Buffer-local
  -- mappings outlive a filetype change otherwise (`:help :map-local`).
  vim.b[buffer].undo_ftplugin = (
    vim.b[buffer].undo_ftplugin and vim.b[buffer].undo_ftplugin .. " | " or ""
  )
    .. "call v:lua.require'andrew.jsonl'.detach("
    .. buffer
    .. ")"
end

--- Unbinds both keys `attach` bound in `buffer`, `<leader>jr` and
--- `<leader>jR`, once its filetype changes.
---@param buffer integer
function M.detach(buffer)
  -- A key may already have been unmapped by hand: E31 would then be raised
  -- from the FileType event.
  pcall(vim.keymap.del, "n", RECORD_PREVIEW_KEY, { buffer = buffer })
  pcall(vim.keymap.del, "n", FULL_RECORD_KEY, { buffer = buffer })
end

return M
