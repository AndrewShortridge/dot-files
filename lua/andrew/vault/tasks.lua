local engine = require("andrew.vault.engine")
local config = require("andrew.vault.config")
local notify = require("andrew.vault.notify")
local log = require("andrew.vault.vault_log").scope("tasks")
local task_utils = require("andrew.vault.task_utils")
local pat = require("andrew.vault.patterns")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local header = require("andrew.vault.picker_header")

local M = {}

-- ============================================================================
-- Task Status Cycling
-- ============================================================================

--- Pattern matching a task checkbox line: prefix, mark character, suffix.
M.CHECKBOX_PATTERN = pat.TASK_CHECKBOX

--- Apply completion metadata transformation to a task line suffix.
--- Adds `[completion:: YYYY-MM-DD]` when transitioning to `x`, strips it otherwise.
---@param suffix string The part after the mark (e.g., "] task text [due:: ...]")
---@param old_mark string Current checkbox mark
---@param new_mark string Target checkbox mark
---@return string transformed suffix
function M.apply_completion_meta(suffix, old_mark, new_mark)
  if new_mark == "x" and old_mark ~= "x" then
    suffix = suffix:gsub("%s*%[completion::%s*[^%]]*%]", "")
    suffix = suffix .. " [completion:: " .. engine.today() .. "]"
  elseif new_mark ~= "x" and old_mark == "x" then
    suffix = suffix:gsub("%s*%[completion::%s*[^%]]*%]", "")
  end
  return suffix
end

local ns_flash = vim.api.nvim_create_namespace("vault_task_flash")

--- Cached label lookup: mark -> label (invalidated when task_states changes).
local _label_map = nil
local _label_map_states = nil

--- Get or build the mark -> label lookup table.
---@return table<string, string>
local function get_label_map()
  local states = config.task_states
  if _label_map and _label_map_states == states then
    return _label_map
  end
  local map = {}
  for _, s in ipairs(states) do
    map[s.mark] = s.label
  end
  _label_map = map
  _label_map_states = states
  return map
end


--- Build forward and reverse lookup tables from config.task_states.
--- Cached; invalidated when config.task_states reference changes.
local _cycle_fwd, _cycle_rev, _cycle_states

---@return table forward, table reverse
local function build_cycle_maps()
  local states = config.task_states
  if _cycle_fwd and _cycle_states == states then
    return _cycle_fwd, _cycle_rev
  end
  local marks = {}
  for _, s in ipairs(states) do
    marks[#marks + 1] = s.mark
  end
  local fwd = {}
  local rev = {}
  for i, v in ipairs(marks) do
    fwd[v] = marks[i % #marks + 1]
    rev[v] = marks[(i - 2) % #marks + 1]
  end
  _cycle_fwd, _cycle_rev, _cycle_states = fwd, rev, states
  return fwd, rev
end

--- Show a brief virtual text flash indicating the state transition.
---@param bufnr number
---@param line_nr number 1-indexed
---@param old_mark string
---@param new_mark string
local function flash_transition(bufnr, line_nr, old_mark, new_mark)
  local label_map = get_label_map()
  local msg = string.format("[%s] %s -> [%s] %s",
    old_mark, label_map[old_mark] or "?",
    new_mark, label_map[new_mark] or "?")

  -- Clear any previous flash extmarks
  vim.api.nvim_buf_clear_namespace(bufnr, ns_flash, 0, -1)

  local id = vim.api.nvim_buf_set_extmark(bufnr, ns_flash, line_nr - 1, 0, {
    virt_text = { { "  " .. msg, "DiagnosticHint" } },
    virt_text_pos = "eol",
  })
  vim.defer_fn(function()
    local ok, err = pcall(vim.api.nvim_buf_del_extmark, bufnr, ns_flash, id)
    if not ok then log.debug("failed to delete flash extmark %d: %s", id, err) end
  end, 1500)
end

--- Cycle the task checkbox state on the current cursor line.
--- Handles completion metadata, recurrence, and visual feedback.
---@param direction? "forward"|"backward"  Default: "forward"
---@return boolean true if a task was cycled, false otherwise
function M.cycle_task(direction)
  direction = direction or "forward"
  local fwd, rev = build_cycle_maps()
  local cycle_map = direction == "backward" and rev or fwd

  local bufnr = vim.api.nvim_get_current_buf()
  local line_nr = vim.api.nvim_win_get_cursor(0)[1]
  local line = vim.api.nvim_buf_get_lines(bufnr, line_nr - 1, line_nr, false)[1]
  if not line then
    return false
  end

  local prefix, mark, rest = line:match(M.CHECKBOX_PATTERN)
  if not prefix then
    notify.warn("no task checkbox on current line")
    return false
  end

  local new_mark = cycle_map[mark]
  if not new_mark then
    -- Unknown mark, fall back to first state
    new_mark = config.task_states[1] and config.task_states[1].mark or " "
  end

  -- Handle completion metadata
  rest = M.apply_completion_meta(rest, mark, new_mark)

  -- Apply the change
  vim.api.nvim_buf_set_lines(bufnr, line_nr - 1, line_nr, false, {
    prefix .. new_mark .. rest,
  })

  -- Handle recurrence when completing a task
  if new_mark == "x" then
    local recurrence = require("andrew.vault.recurrence")
    local created = recurrence.handle_recurrence(line_nr)
    if created then
      -- The new recurring task was inserted above, so our completed task
      -- is now at line_nr + 1. Adjust cursor to stay on the completed task.
      vim.api.nvim_win_set_cursor(0, { line_nr + 1, vim.api.nvim_win_get_cursor(0)[2] })
      line_nr = line_nr + 1
    end
  end

  -- Visual feedback
  flash_transition(bufnr, line_nr, mark, new_mark)

  return true
end

-- ============================================================================
-- Task picker rows
-- ============================================================================

--- Inline fields a task row shows as badges, so they are dropped from its text.
local BADGE_FIELDS = { due = true, priority = true }

--- Checkbox marks of finished tasks: their text and due date are dimmed.
local FINISHED_MARKS = { x = true, X = true, ["-"] = true }

--- Task text for a picker row: without the inline fields shown as badges.
---@param text string|nil raw task text (after "- [x] ")
---@return string
function M.row_text(text)
  ---@param whole string
  ---@param key string
  ---@return string
  local function drop_badge_field(whole, key)
    return BADGE_FIELDS[key:lower()] and "" or whole
  end
  local result = (text or ""):gsub("(%[%s*([%w_%-]+)%s*::[^%]]*%])", drop_badge_field)
  result = result:gsub("(%(%s*([%w_%-]+)%s*::[^%)]*%))", drop_badge_field)
  result = result:gsub("%s%s+", " ")
  return vim.trim(result)
end

--- Priority badge: flag glyph and level; level 1 in the error colour, 2 in the
--- warning colour, lower priorities muted. "" without a priority.
---@param priority number|nil
---@return string
function M.priority_badge(priority)
  if not priority then
    return ""
  end
  local role = priority <= 1 and "error" or priority == 2 and "warn" or "muted"
  return rows.paint(role, rows.ICONS.priority .. " " .. priority)
end

--- Due-date badge: overdue, due today or upcoming by glyph and colour; muted
--- for a finished task. "" without a due date.
---@param due string|nil YYYY-MM-DD
---@param status string|nil checkbox mark
---@param today string YYYY-MM-DD
---@return string
function M.due_badge(due, status, today)
  if not due or due == "" then
    return ""
  end
  local glyph, role = rows.ICONS.scheduled, "info"
  if FINISHED_MARKS[status or " "] then
    role = "muted"
  elseif due < today then
    glyph, role = rows.ICONS.overdue, "error"
  elseif due == today then
    glyph, role = rows.ICONS.due_today, "warn"
  end
  return rows.paint(role, glyph .. " " .. due)
end

---@class VaultTaskPickerRow
---@field status string|nil checkbox mark
---@field text string task text, plain
---@field path string vault-relative path of the note
---@field line integer line of the task
---@field badges string[] painted badge per column, "" where this task has none

--- File rows for tasks: status glyph, badge columns padded to their widest
--- cell so the paths line up (a column no task fills is left out), then
--- `path:line:col: text`.
---@param task_rows VaultTaskPickerRow[]
---@return string[]
function M.file_rows(task_rows)
  local column_widths = {} ---@type integer[]
  for _, task_row in ipairs(task_rows) do
    for column, badge in ipairs(task_row.badges) do
      column_widths[column] = math.max(column_widths[column] or 0, rows.width(badge))
    end
  end
  local lines = {} ---@type string[]
  for _, task_row in ipairs(task_rows) do
    local badges = {} ---@type string[]
    for column, badge in ipairs(task_row.badges) do
      if column_widths[column] > 0 then
        badges[#badges + 1] = rows.pad(badge, column_widths[column])
      end
    end
    local icon, icon_role = rows.task_icon(task_row.status)
    lines[#lines + 1] = rows.file_row({
      icon = icon,
      icon_role = icon_role,
      badges = badges,
      path = task_row.path,
      line = task_row.line,
      text = task_row.text,
      text_role = FINISHED_MARKS[task_row.status or " "] and "muted" or nil,
    })
  end
  return lines
end

--- Sort order of raw task items: checkbox state (config.task_states order),
--- then due date, then priority (both missing last), then path and line.
---@param items table[] entries of task_utils.get_raw_tasks()
local function sort_task_items(items)
  local state_rank = {} ---@type table<string, integer>
  for rank, state in ipairs(config.task_states) do
    state_rank[state.mark] = rank
  end
  local last = math.huge
  table.sort(items, function(a, b)
    local task_a, task_b = a.task, b.task
    local rank_a, rank_b = state_rank[task_a.status] or last, state_rank[task_b.status] or last
    if rank_a ~= rank_b then
      return rank_a < rank_b
    end
    local due_a, due_b = task_a.due or "9999-99-99", task_b.due or "9999-99-99"
    if due_a ~= due_b then
      return due_a < due_b
    end
    local priority_a, priority_b = task_a.priority or last, task_b.priority or last
    if priority_a ~= priority_b then
      return priority_a < priority_b
    end
    if a.rel_path ~= b.rel_path then
      return a.rel_path < b.rel_path
    end
    return task_a.line < task_b.line
  end)
end

--- Info-line summary of a task picker: the number of notes the tasks are in
--- and, with `by_state`, a count per checkbox state (status glyph, count) in
--- config.task_states order when the tasks are in more than one state.
---@param task_rows VaultTaskPickerRow[]
---@param by_state boolean
---@return string
function M.speed_summary(task_rows, by_state)
  local notes = {} ---@type table<string, boolean>
  local note_count = 0
  local state_counts = {} ---@type table<string, integer>
  for _, task_row in ipairs(task_rows) do
    if not notes[task_row.path] then
      notes[task_row.path] = true
      note_count = note_count + 1
    end
    local mark = task_row.status or " "
    state_counts[mark] = (state_counts[mark] or 0) + 1
  end
  local summary = "in " .. note_count .. (note_count == 1 and " note" or " notes")
  if not by_state then
    return summary
  end
  local marks = {} ---@type string[]
  for _, state in ipairs(config.task_states) do
    if state_counts[state.mark] then
      marks[#marks + 1] = state.mark
    end
  end
  if #marks < 2 then
    return summary
  end
  local parts = {} ---@type string[]
  for _, mark in ipairs(marks) do
    local icon, icon_role = rows.task_icon(mark)
    parts[#parts + 1] = rows.paint(icon_role, icon) .. " " .. state_counts[mark]
  end
  return summary .. "  " .. table.concat(parts, "  ")
end

--- Collect tasks from the vault index matching an optional filter predicate.
---@param prompt string picker title
---@param filter? fun(task: table): boolean predicate (default: accept all)
local function index_tasks(prompt, filter)
  local started = speed.start()
  local fzf = require("fzf-lua")
  local all = task_utils.get_raw_tasks()

  if not all then
    notify.warn("vault index not available")
    return
  end

  local matching = {} ---@type table[]
  for _, item in ipairs(all) do
    if not filter or filter(item.task) then
      matching[#matching + 1] = item
    end
  end

  if #matching == 0 then
    notify.info("no matching tasks found")
    return
  end

  sort_task_items(matching)
  local today = engine.today()
  local task_rows = {} ---@type VaultTaskPickerRow[]
  for index, item in ipairs(matching) do
    local task = item.task
    task_rows[index] = {
      status = task.status,
      text = M.row_text(task.text),
      path = item.rel_path,
      line = task.line,
      badges = { M.priority_badge(task.priority), M.due_badge(task.due, task.status, today) },
    }
  end

  local lines = M.file_rows(task_rows)
  fzf.fzf_exec(lines, header.apply(engine.vault_fzf_opts(prompt, {
    previewer = "builtin",
    -- Without a filter the picker holds every state: break the count down.
    fzf_opts = speed.fzf_opts(speed.since(started), M.speed_summary(task_rows, filter == nil)),
    actions = engine.vault_fzf_actions(),
  })))
end

--- Collect all open tasks (- [ ]) across the vault and show in fzf-lua.
function M.tasks()
  M.tasks_by_state(" ")
end

--- Collect tasks matching a specific checkbox state.
---@param mark string single char: " ", "/", "x", "-", ">"
function M.tasks_by_state(mark)
  mark = mark or " "
  index_tasks("Vault tasks [" .. mark .. "]", function(task)
    return task.status == mark
  end)
end

--- Show all tasks regardless of state.
function M.tasks_all()
  index_tasks("Vault tasks (all)")
end

engine.register_cache({
  name = "tasks",
  module = "andrew.vault.tasks",
  invalidate = function()
    task_utils.invalidate_raw_tasks()
  end,
})

do
  local profiler = require("andrew.vault.memory_profiler")
  profiler.register_cache({
    name = "tasks",
    get_size = function()
      local tasks = task_utils.get_raw_tasks()
      return tasks and #tasks or 0
    end,
    get_capacity = function() return nil end,
    get_hits = function() return task_utils.get_cache_hits() end,
    get_misses = function() return task_utils.get_cache_misses() end,
    get_evictions = function() return 0 end, -- gen_cache; no eviction
  })
end

return M
