local config = require("andrew.vault.config")
local cleanup = require("andrew.vault.resource_cleanup")
local notify = require("andrew.vault.notify")
local header = require("andrew.vault.picker_header")
local rows = require("andrew.vault.picker_rows")
local syntax = require("andrew.vault.search.syntax")
local track = require("andrew.vault.search.track").track

local M = {}

local HINT_NAMESPACE = vim.api.nvim_create_namespace("vault_search_prompt_hint")

---@class VaultSearchPromptKey
---@field key string Vim key notation
---@field modes string[]
---@field label string footer hint
---@field secondary? boolean navigation / closing key (after the others)
---@field run fun()

--- Advanced search: prompt mode with inline help.
--- A floating input; its footer lists the keys bound below (from the same
--- table) and the lines under the input show the short syntax examples.
function M.search_advanced()
  local advanced = require("andrew.vault.search.advanced")
  local help = require("andrew.vault.search.help")
  local completion = require("andrew.vault.search.completion")

  local buf = vim.api.nvim_create_buf(false, true)
  vim.bo[buf].bufhidden = "wipe"
  -- This prompt has its own <Tab> completion (field names / values) and binds
  -- <CR> to submit.  blink.cmp also binds <CR> to "accept" while its menu is
  -- open, which swallowed the first <CR> and forced the user to press Enter
  -- twice to run the search.  Opt this buffer out of blink.cmp entirely.
  vim.b[buf].completion = false

  local width = config.search.prompt_width
  local ui_dims = require("andrew.vault.ui").get_screen_dims()
  local row = math.floor((ui_dims.height - 3) / 2)
  local col = math.floor((ui_dims.width - width) / 2)

  local win ---@type integer
  local closed = false

  local function close_win()
    if closed then return end
    closed = true
    vim.cmd("stopinsert")
    cleanup.close_win(win)
  end

  local function submit()
    local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
    local query = vim.trim(table.concat(lines, " "))
    close_win()
    if query ~= "" then
      track(query, "all", "advanced", true)
      vim.schedule(function()
        advanced.execute_advanced_query(query)
      end)
    end
  end

  -- Open search history and paste the selected query into the prompt.
  local function pick_history_query()
    local history = require("andrew.vault.search_history")
    local ranked = history.ranked()
    if #ranked == 0 then
      notify.no_search_history()
      return
    end
    local items = {} ---@type string[]
    local type_of_query = {} ---@type table<string, string|nil>
    for _, item in ipairs(ranked) do
      items[#items + 1] = item.query
      type_of_query[item.query] = item.type
    end
    vim.ui.select(items, {
      prompt = "Search history:",
      ---@param query string
      ---@return string
      format_item = function(query)
        return history.type_icon(type_of_query[query]) .. " " .. query
      end,
    }, function(choice)
      if choice and vim.api.nvim_buf_is_valid(buf) then
        vim.api.nvim_buf_set_lines(buf, 0, -1, false, { choice })
        -- Move cursor to end of line
        vim.schedule(function()
          if vim.api.nvim_win_is_valid(win) then
            vim.api.nvim_win_set_cursor(win, { 1, #choice })
            vim.cmd("startinsert!")
          end
        end)
      end
    end)
  end

  -- Complete field names, operators and values.
  local function complete()
    local line = vim.api.nvim_get_current_line()
    local cursor_col = vim.fn.col(".")
    local before = line:sub(1, cursor_col - 1)
    local lead = before:match("[%w_%-:%.#,]*$") or ""
    local candidates = completion._complete_advanced(lead)
    if #candidates > 0 then
      vim.fn.complete(cursor_col - #lead, candidates)
    end
  end

  ---@type VaultSearchPromptKey[]
  local keys = {
    { key = "<CR>", modes = { "n", "i" }, label = "search", run = submit },
    { key = "<C-/>", modes = { "n", "i" }, label = "syntax help", run = help.search_help },
    { key = "<C-r>", modes = { "n", "i" }, label = "history", run = pick_history_query },
    { key = "<Tab>", modes = { "i" }, label = "complete", run = complete },
    { key = "<Esc>", modes = { "n", "i" }, label = "close", secondary = true, run = close_win },
    { key = "q", modes = { "n" }, label = "close", secondary = true, run = close_win },
  }

  local hints = {} ---@type VaultPickerHint[]
  for _, binding in ipairs(keys) do
    hints[#hints + 1] = { key = binding.key, label = binding.label, secondary = binding.secondary }
  end
  local key_hints, closing_hints = header.float_lines(hints)
  local footer = { { " ", "FloatBorder" } } ---@type VaultPickerChunk[]
  vim.list_extend(footer, key_hints)
  footer[#footer + 1] = { "  ", "FloatBorder" }
  vim.list_extend(footer, closing_hints)
  footer[#footer + 1] = { " ", "FloatBorder" }

  -- The short syntax examples, under the input line.
  local syntax_lines = syntax.short_hint_lines(width - 2)
  local virtual_lines = {} ---@type VaultPickerChunk[][]
  for _, text in ipairs(syntax_lines) do
    virtual_lines[#virtual_lines + 1] = { { " " .. text, rows.group_for("muted") } }
  end

  -- NOTE: Direct nvim_open_win — not using ui.create_float_input() because this
  -- needs footer chunks, Tab completion, Ctrl-r history, and BufEnter re-insert.
  win = vim.api.nvim_open_win(buf, true, {
    relative = "editor",
    width = width,
    height = 1 + #virtual_lines,
    row = row,
    col = col,
    style = "minimal",
    border = "rounded",
    title = " Advanced Search ",
    title_pos = "center",
    footer = footer,
    footer_pos = "center",
  })
  vim.api.nvim_buf_set_extmark(buf, HINT_NAMESPACE, 0, 0, { virt_lines = virtual_lines })

  vim.cmd("startinsert")

  for _, binding in ipairs(keys) do
    vim.keymap.set(binding.modes, binding.key, binding.run, {
      buffer = buf,
      silent = true,
      desc = "Advanced search: " .. binding.label,
    })
  end

  -- Re-enter insert mode when returning from help float
  vim.api.nvim_create_autocmd("BufEnter", {
    buffer = buf,
    callback = function()
      if not closed then
        vim.schedule(function()
          if vim.api.nvim_win_is_valid(win) then
            vim.cmd("startinsert!")
          end
        end)
      end
    end,
  })
end

return M
