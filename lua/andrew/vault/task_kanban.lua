local vault_index = require("andrew.vault.vault_index")
local config = require("andrew.vault.config")
local hl_util = require("andrew.vault.hl_util")
local engine = require("andrew.vault.engine")
local date_utils = require("andrew.vault.date_utils")
local task_filter = require("andrew.vault.task_filter")
local task_filter_keymaps = require("andrew.vault.task_filter_keymaps")
local ui = require("andrew.vault.ui")
local notify = require("andrew.vault.notify")
local log = require("andrew.vault.vault_log").scope("kanban")
local text_utils = require("andrew.vault.text_utils")
local task_utils = require("andrew.vault.task_utils")

local M = {}

local ns = vim.api.nvim_create_namespace("vault_kanban")

--- Column divider glyph. Module-level because both render_board (layout) and
--- column_at_cursor (cursor column -> board column) must agree on its byte width.
local divider_char = "\xe2\x94\x82" -- "│"
local truncate = date_utils.truncate

-- ---------------------------------------------------------------------------
-- Data collection (two-level gen_cache)
-- ---------------------------------------------------------------------------

--- Build a simple string key from columns for cache comparison.
---@param columns table
---@return string
local function columns_cache_key(columns)
  local marks = {}
  for _, col in ipairs(columns) do
    marks[#marks + 1] = col.mark
  end
  return table.concat(marks, ",")
end

-- Level 2: filtered+sorted buckets cached by (generation, filter, columns).
local _kanban_cache = task_utils.gen_cache(function(_, filter, columns)
  local all_items = task_utils.get_raw_tasks()
  if not all_items or #all_items == 0 then return {} end

  local kanban_cfg = config.kanban or {}
  local max_per_col = kanban_cfg.max_per_column or 50

  local allowed = {}
  for _, col in ipairs(columns) do allowed[col.mark] = true end

  local buckets = {}
  for _, col in ipairs(columns) do buckets[col.mark] = {} end

  for _, item in ipairs(all_items) do
    local task = item.task
    local mark = task.status or " "
    if allowed[mark] and task_filter.matches(filter, task) then
      local task_item = task_utils.build_task_item(task, item)
      -- Kanban-specific defensive defaults
      task_item.text = task_item.text or ""
      task_item.status = mark
      task_item.tags = task_item.tags or {}
      buckets[mark][#buckets[mark] + 1] = task_item
    end
  end

  for bmark, bucket in pairs(buckets) do
    table.sort(bucket, task_utils.compare_priority_due)
    if #bucket > max_per_col then
      local truncated = {}
      for i = 1, max_per_col do truncated[i] = bucket[i] end
      buckets[bmark] = truncated
    end
  end

  return buckets
end, {
  key_fn = function(filter, columns)
    return filter.query .. "|" .. columns_cache_key(columns)
  end,
})

---Collect tasks from the vault index grouped by status mark.
---@param filter TaskFilter
---@param columns table list of { mark, label }
---@return table<string, table[]> buckets keyed by mark
local function collect_tasks_by_status(filter, columns)
  return _kanban_cache.get(filter, columns) or {}
end

-- ---------------------------------------------------------------------------
-- Rendering
-- ---------------------------------------------------------------------------

local pad = text_utils.pad

---Render the kanban board into lines, highlights, and card positions.
---@param groups table<string, table[]>
---@param col_width integer
---@param columns table list of { mark, label }
---@return table { lines, highlights, card_positions }
local function render_board(groups, col_width, columns)
  local kanban_cfg = config.kanban or {}
  local show_priority = kanban_cfg.show_priority ~= false
  local show_due = kanban_cfg.show_due ~= false
  local today = engine.today()

  local lines = {}
  local highlights = {}
  local card_positions = {}
  local horiz_char = "\xe2\x94\x80"   -- "─"

  -- Header row: column labels with task counts
  local header_parts = {}
  for ci, col in ipairs(columns) do
    local bucket = groups[col.mark] or {}
    local label = col.label:upper() .. " (" .. #bucket .. ")"
    local cell = pad("  " .. label, col_width)
    if ci < #columns then
      cell = cell .. divider_char
    end
    header_parts[#header_parts + 1] = cell
  end
  local header_line = table.concat(header_parts)
  lines[#lines + 1] = header_line

  -- Header highlight
  highlights[#highlights + 1] = { group = "VaultKanbanHeader", row = 0, col_start = 0, col_end = -1 }

  -- Add divider highlights on header
  do
    local offset = 0
    for ci = 1, #columns do
      offset = offset + col_width
      if ci < #columns then
        highlights[#highlights + 1] = {
          group = "VaultKanbanDivider",
          row = 0,
          col_start = offset,
          col_end = offset + #divider_char,
        }
        offset = offset + #divider_char
      end
    end
  end

  -- Separator row
  local sep_width = col_width * #columns + (#columns - 1) * #divider_char
  lines[#lines + 1] = string.rep(horiz_char, sep_width)
  highlights[#highlights + 1] = { group = "VaultKanbanHeader", row = 1, col_start = 0, col_end = -1 }

  -- Find the max number of cards across all columns (each card = 3 lines)
  local max_cards = 0
  for _, col in ipairs(columns) do
    local n = #(groups[col.mark] or {})
    if n > max_cards then max_cards = n end
  end

  -- Card rows: each task = 3 lines (title, metadata, blank)
  for card_idx = 1, max_cards do
    local title_parts = {}
    local meta_parts = {}
    local blank_parts = {}
    local row_base = #lines -- 0-indexed line number for title row

    for ci, col in ipairs(columns) do
      local bucket = groups[col.mark] or {}
      local task = bucket[card_idx]
      local title_cell, meta_cell, blank_cell

      if task then
        -- Title line
        local title_text = "  " .. truncate(task.text, col_width - 3)
        title_cell = pad(title_text, col_width)

        -- Metadata line
        local meta_items = {}
        if show_priority and task.priority then
          meta_items[#meta_items + 1] = "P" .. task.priority
        end
        if show_due and task.due then
          meta_items[#meta_items + 1] = task.due
        end
        local meta_str = table.concat(meta_items, " \xe2\x94\x82 ")
        meta_cell = pad("  " .. truncate(meta_str, col_width - 3), col_width)

        -- Blank separator
        blank_cell = pad("", col_width)

        -- Track card position (row is 0-indexed buffer line of title)
        card_positions[#card_positions + 1] = {
          task = task,
          row = row_base,
          col_index = ci,
        }

        -- Card highlight on title line
        local col_byte_offset = (ci - 1) * (col_width + #divider_char)

        local hl_group = "VaultKanbanDefault"
        if task.due and task.due < today and (task.status == " " or task.status == "/") then
          hl_group = "VaultKanbanOverdue"
        elseif task.due and task.due == today then
          hl_group = "VaultKanbanDueToday"
        elseif task.priority == 1 then
          hl_group = "VaultKanbanP1"
        elseif task.priority == 2 then
          hl_group = "VaultKanbanP2"
        end

        highlights[#highlights + 1] = {
          group = hl_group,
          row = row_base,
          col_start = col_byte_offset,
          col_end = col_byte_offset + col_width,
        }
      else
        title_cell = pad("", col_width)
        meta_cell = pad("", col_width)
        blank_cell = pad("", col_width)
      end

      if ci < #columns then
        title_cell = title_cell .. divider_char
        meta_cell = meta_cell .. divider_char
        blank_cell = blank_cell .. divider_char

        -- Divider highlights for each of the 3 lines
        local div_offset = ci * col_width + (ci - 1) * #divider_char
        for line_off = 0, 2 do
          highlights[#highlights + 1] = {
            group = "VaultKanbanDivider",
            row = row_base + line_off,
            col_start = div_offset,
            col_end = div_offset + #divider_char,
          }
        end
      end

      title_parts[#title_parts + 1] = title_cell
      meta_parts[#meta_parts + 1] = meta_cell
      blank_parts[#blank_parts + 1] = blank_cell
    end

    lines[#lines + 1] = table.concat(title_parts)
    lines[#lines + 1] = table.concat(meta_parts)
    lines[#lines + 1] = table.concat(blank_parts)
  end

  -- If no cards, add an empty message row
  if max_cards == 0 then
    local empty_parts = {}
    for ci, _ in ipairs(columns) do
      local cell = pad("  (no tasks)", col_width)
      if ci < #columns then cell = cell .. divider_char end
      empty_parts[#empty_parts + 1] = cell
    end
    lines[#lines + 1] = table.concat(empty_parts)
  end

  return { lines = lines, highlights = highlights, card_positions = card_positions }
end

-- ---------------------------------------------------------------------------
-- Task status mutation
-- ---------------------------------------------------------------------------

---Update a task's checkbox status in its source file.
---@param task table
---@param new_status string single character mark
---@return boolean success
local function set_task_status(task, new_status)
  if not task or not task.abs_path or not task.line then return false end

  -- Ensure the file is loaded in a buffer
  local bufnr = vim.fn.bufadd(task.abs_path)
  vim.fn.bufload(bufnr)

  local line_idx = task.line
  local line_count = vim.api.nvim_buf_line_count(bufnr)
  if line_idx < 1 or line_idx > line_count then return false end

  local lines = vim.api.nvim_buf_get_lines(bufnr, line_idx - 1, line_idx, false)
  if not lines or #lines == 0 then return false end

  local line = lines[1]
  local tasks = require("andrew.vault.tasks")
  local prefix, old_mark, suffix = line:match(tasks.CHECKBOX_PATTERN)
  if not prefix then return false end

  local old_status = old_mark
  local new_suffix = tasks.apply_completion_meta(suffix, old_status, new_status)

  vim.api.nvim_buf_set_lines(bufnr, line_idx - 1, line_idx, false, {
    prefix .. new_status .. new_suffix,
  })

  -- Save the buffer to trigger BufWritePost and vault_index invalidation
  vim.api.nvim_buf_call(bufnr, function()
    vim.cmd("silent write")
  end)

  -- Handle recurrence for completing recurring tasks
  if new_status == "x" and task.repeat_rule and task.repeat_rule ~= "" then
    local recurrence = require("andrew.vault.recurrence")
    vim.api.nvim_buf_call(bufnr, function()
      recurrence.handle_recurrence(task.line)
    end)
  end

  -- Invalidate caches since task status changed
  task_utils.invalidate_raw_tasks()
  _kanban_cache.invalidate()

  -- Update task object in-place for display consistency
  task.status = new_status
  if new_status == "x" then
    task.completion = engine.today()
  elseif old_status == "x" then
    task.completion = nil
  end

  return true
end

-- ---------------------------------------------------------------------------
-- Spatial index for O(1) card navigation
-- ---------------------------------------------------------------------------

---Build spatial lookup indexes from card_positions.
---Returns row_index (row -> card) and col_index (col_idx -> sorted card list).
---@param card_positions table[]
---@return table row_index, table col_index
local function build_spatial_index(card_positions)
  local row_index = {}
  local col_index = {}

  for _, cp in ipairs(card_positions) do
    -- Map every row in the card's 3-line range. A kanban row holds one card per
    -- COLUMN, so row_index[r] is a per-column table (plus `any`, the leftmost
    -- card on that row) — a plain row -> card map let the rightmost column win
    -- and made every h/j/k/l/m/M/<CR> act on that card whatever the cursor
    -- column was.
    for r = cp.row, cp.row + 2 do
      local bucket = row_index[r]
      if not bucket then
        bucket = {}
        row_index[r] = bucket
      end
      bucket[cp.col_index] = cp
      if not bucket.any or cp.col_index < bucket.any.col_index then
        bucket.any = cp
      end
    end
    -- Column index
    if not col_index[cp.col_index] then col_index[cp.col_index] = {} end
    local list = col_index[cp.col_index]
    list[#list + 1] = cp
  end

  -- Col lists are already in insertion order (by card_idx), which is row-sorted
  return row_index, col_index
end

-- ---------------------------------------------------------------------------
-- Navigation helpers (spatial-index accelerated)
-- ---------------------------------------------------------------------------

---Map a 0-indexed cursor BYTE column to a 1-based board column index.
---Mirrors render_board's layout: column ci starts at (ci-1)*(col_width+#divider).
---@param cursor_col integer|nil 0-indexed byte column
---@param col_width integer|nil
---@param ncols integer|nil
---@return integer|nil
local function column_at_cursor(cursor_col, col_width, ncols)
  if not cursor_col or not col_width or col_width <= 0 then return nil end
  local stride = col_width + #divider_char
  local ci = math.floor(cursor_col / stride) + 1
  if ncols and ci > ncols then ci = ncols end
  if ci < 1 then ci = 1 end
  return ci
end

---Find the card at or nearest to the given cursor position.
---@param card_positions table[]
---@param cursor_row integer 0-indexed buffer line
---@param row_index table|nil spatial row index for O(1) lookup
---@param cursor_col integer|nil 0-indexed byte column (selects the board column)
---@param col_width integer|nil board column width (needed to map cursor_col)
---@param ncols integer|nil number of board columns
---@return table|nil card_position entry
local function find_card_at_cursor(card_positions, cursor_row, row_index, cursor_col, col_width, ncols)
  local want_col = column_at_cursor(cursor_col, col_width, ncols)

  -- O(1) path via spatial index
  if row_index then
    local bucket = row_index[cursor_row]
    if bucket then
      if want_col and bucket[want_col] then return bucket[want_col] end
      -- No card in the cursor's own column on this row: take the nearest one
      -- that does exist, so navigation still moves instead of dead-ending.
      if want_col then
        local best, best_d = nil, math.huge
        for ci, cp in pairs(bucket) do
          if type(ci) == "number" then
            local d = math.abs(ci - want_col)
            if d < best_d then best, best_d = cp, d end
          end
        end
        if best then return best end
      end
      return bucket.any
    end
    -- Cursor is outside any card range; fall through to nearest search
  end

  if #card_positions == 0 then return nil end
  local best, best_dist = nil, math.huge
  for _, cp in ipairs(card_positions) do
    local dist
    if cursor_row >= cp.row and cursor_row <= cp.row + 2 then
      dist = 0
    else
      dist = math.min(math.abs(cursor_row - cp.row), math.abs(cursor_row - (cp.row + 2)))
    end
    -- Prefer the cursor's own board column when the row ties (dist == 0 for
    -- every card on the row), otherwise h/l could never leave one column.
    if want_col then
      dist = dist * 8 + math.abs((cp.col_index or 1) - want_col)
    end
    if dist < best_dist then
      best = cp
      best_dist = dist
    end
  end
  return best
end

---Find the nearest card in a specific column, preferring one near the given row.
---@param card_positions table[]
---@param col_index_num integer 1-indexed column
---@param near_row integer 0-indexed buffer line
---@param col_index table|nil spatial column index for fast lookup
---@return table|nil card_position entry
local function find_card_in_column(card_positions, col_index_num, near_row, col_index)
  -- Use spatial index if available
  local candidates = col_index and col_index[col_index_num]
  if not candidates then
    -- Fallback: filter from full list
    candidates = {}
    for _, cp in ipairs(card_positions) do
      if cp.col_index == col_index_num then
        candidates[#candidates + 1] = cp
      end
    end
  end

  local best, best_dist = nil, math.huge
  for _, cp in ipairs(candidates) do
    local dist = math.abs(cp.row - near_row)
    if dist < best_dist then
      best = cp
      best_dist = dist
    end
  end
  return best
end

---Get all cards in a specific column, sorted by row.
---@param card_positions table[]
---@param col_index_num integer
---@param col_index table|nil spatial column index
---@return table[]
local function cards_in_column(card_positions, col_index_num, col_index)
  if col_index and col_index[col_index_num] then
    return col_index[col_index_num]
  end
  local result = {}
  for _, cp in ipairs(card_positions) do
    if cp.col_index == col_index_num then
      result[#result + 1] = cp
    end
  end
  table.sort(result, function(a, b) return a.row < b.row end)
  return result
end

-- ---------------------------------------------------------------------------
-- Redraw
-- ---------------------------------------------------------------------------

---@param state table kanban state
local function redraw(state)
  vim.api.nvim_win_set_config(state.win, { title = " " .. task_filter.title("Kanban", state.filter) .. " " })
  local groups = collect_tasks_by_status(state.filter, state.columns)

  -- Count total tasks
  local total = 0
  for _, bucket in pairs(groups) do
    total = total + #bucket
  end
  if total == 0 then
    notify.info("no tasks match current filters")
  end

  local board = render_board(groups, state.col_width, state.columns)
  state.card_positions = board.card_positions
  state.row_index, state.col_index = build_spatial_index(board.card_positions)

  vim.api.nvim_set_option_value("modifiable", true, { buf = state.buf })
  vim.api.nvim_buf_set_lines(state.buf, 0, -1, false, board.lines)
  vim.api.nvim_set_option_value("modifiable", false, { buf = state.buf })

  -- Clear and re-apply highlights
  vim.api.nvim_buf_clear_namespace(state.buf, ns, 0, -1)
  for _, hl in ipairs(board.highlights) do
    local ok, err = hl_util.add_safe(state.buf, ns, hl.group, hl.row, hl.col_start, hl.col_end)
    if not ok then log.debug("highlight failed at row %d: %s", hl.row, err) end
  end
end

-- ---------------------------------------------------------------------------
-- Main entry
-- ---------------------------------------------------------------------------

---Open the Kanban board.
---@param opts table|nil { filter?: TaskFilter }
function M.kanban(opts)
  opts = opts or {}

  local idx = vault_index.current()
  if not idx or not idx:is_ready() then
    notify.index_not_ready("kanban index not ready")
    return
  end

  local kanban_cfg = config.kanban or {}

  -- Determine columns
  local columns
  if kanban_cfg.columns then
    -- Map marks to task_states entries
    local state_map = {}
    for _, ts in ipairs(config.task_states or {}) do
      state_map[ts.mark] = ts
    end
    columns = {}
    for _, mark in ipairs(kanban_cfg.columns) do
      if state_map[mark] then
        columns[#columns + 1] = { mark = state_map[mark].mark, label = state_map[mark].label }
      end
    end
  else
    columns = {}
    for _, ts in ipairs(config.task_states or {}) do
      columns[#columns + 1] = { mark = ts.mark, label = ts.label }
    end
  end

  if #columns == 0 then
    notify.warn("no kanban columns configured")
    return
  end

  local filter = opts.filter or task_filter.new()
  local groups = collect_tasks_by_status(filter, columns)

  -- Count total tasks
  local total = 0
  for _, bucket in pairs(groups) do
    total = total + #bucket
  end
  if total == 0 then
    notify.info("no tasks found")
    return
  end

  -- Calculate dimensions
  local ui_width = vim.o.columns
  local ui_height = vim.o.lines
  local width = math.min(ui_width - 4, 160)
  local col_width = math.floor(width / #columns)
  local board = render_board(groups, col_width, columns)

  local height = math.min(#board.lines + ui.KEY_HINT_ROWS, ui_height - 6)

  local float = ui.create_float_display({
    title = task_filter.title("Kanban", filter),
    lines = board.lines,
    width = width,
    height = height,
    cursor_line = 3, -- first card title row (0-indexed: row 2, 1-indexed: row 3)
    close_keymaps = false, -- q / <Esc> are in the key table below
  })

  if not float or not float.buf then return end

  -- Apply highlights
  for _, hl in ipairs(board.highlights) do
    local ok, err = hl_util.add_safe(float.buf, ns, hl.group, hl.row, hl.col_start, hl.col_end)
    if not ok then log.debug("highlight failed at row %d: %s", hl.row, err) end
  end

  -- Build spatial indexes for O(1) navigation
  local ri, ci = build_spatial_index(board.card_positions)

  -- Store state
  local state = {
    buf = float.buf,
    win = float.win,
    close = float.close,
    card_positions = board.card_positions,
    row_index = ri,
    col_index = ci,
    columns = columns,
    filter = filter,
    col_width = col_width,
    ns = ns,
  }

  -- Helper: redraw if the kanban window is still valid (used by async callbacks)
  local function schedule_redraw(s)
    vim.schedule(function()
      if vim.api.nvim_win_is_valid(s.win) then
        redraw(s)
      end
    end)
  end

  ---@return table|nil card_position of the card under the cursor
  ---@return integer[] cursor
  local function card_under_cursor()
    local cursor = vim.api.nvim_win_get_cursor(state.win)
    local row = cursor[1] - 1 -- 0-indexed
    return find_card_at_cursor(state.card_positions, row, state.row_index, cursor[2], state.col_width, #state.columns), cursor
  end

  --- Move to the nearest card `offset` board columns away (wrapping).
  ---@param offset integer
  local function move_column(offset)
    local current = card_under_cursor()
    if not current then return end
    local target_col = (current.col_index - 1 + offset) % #state.columns + 1
    local target = find_card_in_column(state.card_positions, target_col, current.row, state.col_index)
    if target then
      vim.api.nvim_win_set_cursor(state.win, { target.row + 1, (target_col - 1) * (state.col_width + 3) + 2 })
    end
  end

  --- Move to the card `offset` cards away in the cursor's column.
  ---@param offset integer
  local function move_card(offset)
    local current, cursor = card_under_cursor()
    if not current then return end
    local col_cards = cards_in_column(state.card_positions, current.col_index, state.col_index)
    for i, cp in ipairs(col_cards) do
      local target = col_cards[i + offset]
      if cp.row == current.row and target then
        vim.api.nvim_win_set_cursor(state.win, { target.row + 1, cursor[2] })
        return
      end
    end
  end

  --- Give the task under the cursor the state `offset` columns away (wrapping).
  ---@param offset integer
  local function shift_state(offset)
    local cp = card_under_cursor()
    if not cp then return end
    local current_idx = nil
    for i, col in ipairs(state.columns) do
      if col.mark == cp.task.status then
        current_idx = i
        break
      end
    end
    if not current_idx then return end
    local new_mark = state.columns[(current_idx - 1 + offset) % #state.columns + 1].mark
    if set_task_status(cp.task, new_mark) then
      schedule_redraw(state)
    end
  end

  local function jump_to_task()
    local cp = card_under_cursor()
    if not cp then return end
    local task = cp.task
    state.close()
    vim.cmd("edit +" .. task.line .. " " .. vim.fn.fnameescape(task.abs_path))
  end

  -- One table binds the keys and draws the key hint.
  ---@type VaultFloatKey[]
  local keys = {
    { hint = "jump", bindings = {
      { key = "<CR>", run = jump_to_task, desc = "Vault: kanban jump to task" },
    } },
    { hint = "next/previous state", bindings = {
      { key = "m", run = function() shift_state(1) end, desc = "Vault: kanban move task to next status" },
      { key = "M", run = function() shift_state(-1) end, desc = "Vault: kanban move task to previous status" },
    } },
    { hint = "column", secondary = true, bindings = {
      { key = "h", run = function() move_column(-1) end, desc = "Vault: kanban move to previous column" },
      { key = "l", run = function() move_column(1) end, desc = "Vault: kanban move to next column" },
    } },
    { hint = "card", secondary = true, bindings = {
      { key = "j", run = function() move_card(1) end, desc = "Vault: kanban move to next card" },
      { key = "k", run = function() move_card(-1) end, desc = "Vault: kanban move to previous card" },
    } },
    { hint = "close", secondary = true, bindings = {
      { key = "q", run = function() state.close() end, desc = "Vault: kanban close" },
      { key = "<Esc>", run = function() state.close() end, desc = "Vault: kanban close" },
    } },
  }
  -- f: the filter key group (fp, fd, fs, fS, ft, fP, ff, fr)
  vim.list_extend(keys, task_filter_keymaps.keys({
    name = "kanban",
    get = function() return state.filter end,
    set = function(updated)
      state.filter = updated
      schedule_redraw(state)
    end,
  }))
  ui.float_keys(float, keys)
  task_filter_keymaps.name_group(state.buf)
end

-- ---------------------------------------------------------------------------
-- Setup
-- ---------------------------------------------------------------------------

--- Internals exposed for specs only (tests/audit_vaultc_tasks_spec.lua).
--- Not part of the module's public API; do not call from plugin code.
M._internal = {
  build_spatial_index = build_spatial_index,
  find_card_at_cursor = find_card_at_cursor,
  column_at_cursor = column_at_cursor,
  divider_char = divider_char,
}

function M.setup()
  -- Register with engine cache system
  engine.register_cache({
    name = "kanban",
    module = M,
    invalidate = function()
      task_utils.invalidate_raw_tasks()
      _kanban_cache.invalidate()
    end,
    stats = function()
      local items = task_utils.get_raw_tasks()
      return {
        type = "kanban",
        items_count = items and #items or 0,
      }
    end,
  })

  do
    local profiler = require("andrew.vault.memory_profiler")
    profiler.register_cache({
      name = "kanban",
      get_size = function()
        local items = task_utils.get_raw_tasks()
        return items and #items or 0
      end,
      get_capacity = function() return nil end,
      get_hits = function() return _kanban_cache.get_hits() end,
      get_misses = function() return _kanban_cache.get_misses() end,
      get_evictions = function() return 0 end,
    })
  end

  -- Commands, keymaps, and palette registrations are in init.lua lazy stubs
end

return M
