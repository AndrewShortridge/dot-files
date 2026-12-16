-- =============================================================================
-- Task Filter Spec
-- =============================================================================
-- Run: nvim --headless -u NONE -l tests/task_filter_spec.lua
--
-- The filter of the kanban board and the task timeline (task_filter.lua) and
-- its `f` key group (task_filter_keymaps.lua).
--
-- WHAT THIS IS GUARDING
--   1. Each clause filters by what its key says: fp priority, fd due, fs
--      scheduled, fS task state, ft text, fP project tag, ff a search-language
--      query. A filter with no clause keeps every task.
--   2. Clauses combine with AND, and clearing one (an empty value) or `fr`
--      brings the tasks it removed back.
--   3. Due and scheduled dates look forward: `<7d` is "before 7 days from
--      now", as it is in a search.
--   4. A value that does not parse, or names something a single task cannot
--      answer (`has:`, `graph:`, a note field, a regex, `group:`), is refused
--      with a reason, and the filter in use is not changed.
--   5. set_clause never changes the filter it is given, so a filter's query
--      can key the views' caches.
--   6. The keys: `fp` asks for a value and gives the view a filter with it;
--      a refused value leaves the view's filter as it was; `fr` clears all.
-- =============================================================================

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

local checkout = vim.fn.fnamemodify((debug.getinfo(1, "S").source:gsub("^@", "")), ":p:h:h")
package.path = checkout .. "/lua/?.lua;" .. checkout .. "/lua/?/init.lua;" .. package.path

local task_filter = require("andrew.vault.task_filter")
local task_filter_keymaps = require("andrew.vault.task_filter_keymaps")

--- A date `days` from today, as the index stores it.
---@param days integer
---@return string
local function days_from_today(days)
  return os.date("%Y-%m-%d", os.time() + days * 86400) --[[@as string]]
end

---@class TaskFilterSpecTask
---@field text string
---@field text_lower string
---@field status string
---@field completed boolean
---@field priority? integer
---@field due? string
---@field scheduled? string
---@field tags_lower table<string, true>
---@field repeat_rule? string
---@field repeat_rule_lower? string

--- A task as the vault index stores it, with only the fields given.
---@param text string
---@param fields? { status?: string, priority?: integer, due?: string, scheduled?: string, tags?: string[], repeat_rule?: string }
---@return TaskFilterSpecTask
local function make_task(text, fields)
  fields = fields or {}
  ---@type table<string, true>
  local tags_lower = {}
  for _, tag in ipairs(fields.tags or {}) do
    tags_lower[tag:lower()] = true
  end
  local status = fields.status or " "
  return {
    text = text,
    text_lower = text:lower(),
    status = status,
    completed = status == "x",
    priority = fields.priority,
    due = fields.due,
    scheduled = fields.scheduled,
    tags_lower = tags_lower,
    repeat_rule = fields.repeat_rule,
    repeat_rule_lower = fields.repeat_rule and fields.repeat_rule:lower() or nil,
  }
end

--- The board's tasks for every case: one of each kind a clause can pick out.
---@type TaskFilterSpecTask[]
local TASKS = {
  make_task("Call the bank", { priority = 1, due = days_from_today(2), tags = { "project/alpha" } }),
  make_task("Write the report", { priority = 3, due = days_from_today(30), tags = { "project/beta" } }),
  make_task("Water the plants", { scheduled = days_from_today(1), repeat_rule = "every week" }),
  -- Fixed dates years in the past: overdue, and far from the relative ones.
  make_task("Pay the rent", { status = "x", priority = 2, due = "2020-01-01" }),
  make_task("Plan the trip", { status = "/", due = "2020-01-15", tags = { "travel" } }),
}

--- The texts of the tasks `filter` keeps, in board order.
---@param filter TaskFilter
---@return string
local function kept(filter)
  ---@type string[]
  local texts = {}
  for _, task in ipairs(TASKS) do
    if task_filter.matches(filter, task) then texts[#texts + 1] = task.text end
  end
  return table.concat(texts, ", ")
end

--- A filter with one clause set, which the case expects to be accepted.
---@param name TaskFilterClauseName
---@param value string
---@param from? TaskFilter  the filter to change (default: an empty one)
---@return TaskFilter
local function with_clause(name, value, from)
  local filter, error_message = task_filter.set_clause(from or task_filter.new(), name, value)
  assert_true(filter ~= nil, "set_clause(" .. name .. ", " .. value .. ") refused: " .. tostring(error_message))
  ---@cast filter -nil
  return filter
end

print("\n=== Task Filter Tests ===\n")

test("a filter with no clause keeps every task", function()
  local filter = task_filter.new()
  assert_eq(filter.query, "")
  assert_eq(kept(filter), "Call the bank, Write the report, Water the plants, Pay the rent, Plan the trip")
end)

test("each clause keeps only the tasks its key names", function()
  assert_eq(kept(with_clause("priority", "2")), "Call the bank, Pay the rent", "fp 2 means at most 2")
  assert_eq(kept(with_clause("priority", ">=3")), "Write the report", "fp takes an operator")
  assert_eq(kept(with_clause("priority", "2..3")), "Write the report, Pay the rent", "fp takes a range")
  assert_eq(kept(with_clause("due", "2020-01-01")), "Pay the rent", "fd with a date is that day")
  assert_eq(kept(with_clause("due", "2020-01-01..2020-01-31")), "Pay the rent, Plan the trip", "fd takes a range")
  assert_eq(kept(with_clause("scheduled", days_from_today(1))), "Water the plants", "fs")
  assert_eq(kept(with_clause("state", "in-progress")), "Plan the trip", "fS by label")
  assert_eq(kept(with_clause("state", "done")), "Pay the rent", "fS done")
  assert_eq(kept(with_clause("text", "THE REPORT")), "Write the report", "ft ignores case")
  assert_eq(kept(with_clause("project", "#project")), "Call the bank, Write the report", "fP takes a parent tag")
  assert_eq(kept(with_clause("project", "project/beta")), "Write the report", "fP takes a full tag")
  assert_eq(kept(with_clause("query", "task-repeat:week")), "Water the plants", "ff takes any task-* condition")
  assert_eq(kept(with_clause("query", "trip OR rent")), "Pay the rent, Plan the trip", "ff takes OR")
  assert_eq(kept(with_clause("query", "-the")), "", "ff takes NOT")
end)

test("due and scheduled dates look forward from today", function()
  assert_eq(kept(with_clause("due", "<7d")), "Call the bank, Pay the rent, Plan the trip",
    "<7d is before 7 days from now, overdue included")
  assert_eq(kept(with_clause("scheduled", "<7d")), "Water the plants")
end)

test("clauses combine with AND, and clearing one brings its tasks back", function()
  local filter = with_clause("priority", "3")
  filter = with_clause("project", "project", filter)
  assert_eq(kept(filter), "Call the bank, Write the report")
  filter = with_clause("due", "<7d", filter)
  assert_eq(kept(filter), "Call the bank")
  assert_eq(filter.query, "task-priority:<=3 task-due:<7d task-tag:project", "conditions in clause order")

  local cleared, error_message = task_filter.set_clause(filter, "due", "  ")
  assert_true(cleared ~= nil, tostring(error_message))
  ---@cast cleared -nil
  assert_eq(kept(cleared), "Call the bank, Write the report", "a blank value clears the clause")
  assert_eq(cleared.values.due, nil)
end)

test("a refused value gives a reason and leaves the filter in use as it was", function()
  local in_use = with_clause("priority", "2")
  ---@type string[]
  local refused_queries = { "has:tasks", "graph:Home", "title:bank", "/bank/", "group:folder", "(bank" }
  for _, query in ipairs(refused_queries) do
    local filter, error_message = task_filter.set_clause(in_use, "query", query)
    assert_eq(filter, nil, query .. " is refused")
    assert_true(type(error_message) == "string" and error_message ~= "", query .. " gives a reason")
  end
  assert_eq(in_use.query, "task-priority:<=2", "the filter in use is unchanged")
  assert_eq(kept(in_use), "Call the bank, Pay the rent")
end)

test("a quote in the text clause cannot end the text early", function()
  assert_eq(kept(with_clause("text", 'the "bank')), "Call the bank")
end)

test("set_clause returns a new filter and never changes the one it is given", function()
  local before = with_clause("text", "the")
  local after = with_clause("priority", "1", before)
  assert_eq(before.query, '"the"')
  assert_eq(before.values.priority, nil)
  assert_eq(after.query, 'task-priority:<=1 "the"')
end)

test("the f keys set, refuse and reset the filter of the view they are bound in", function()
  local bufnr = vim.api.nvim_create_buf(false, true)
  local view_filter = task_filter.new()
  local set_count = 0
  ---@type TaskFilterView
  local view = {
    name = "kanban",
    get = function() return view_filter end,
    ---@param filter TaskFilter
    set = function(filter)
      view_filter = filter
      set_count = set_count + 1
    end,
  }
  require("andrew.vault.ui").bind_float_keys(bufnr, task_filter_keymaps.keys(view))

  ---@type table<string, function>
  local callback_of = {}
  for _, keymap in ipairs(vim.api.nvim_buf_get_keymap(bufnr, "n")) do
    callback_of[keymap.lhs] = keymap.callback
  end
  for _, lhs in ipairs({ "fp", "fd", "fs", "fS", "ft", "fP", "ff", "fr" }) do
    assert_true(callback_of[lhs] ~= nil, lhs .. " is bound")
  end

  local typed_answer = "2"
  local original_input = vim.ui.input
  local original_notify = vim.notify
  ---@type { message: string, level: integer|nil }[]
  local warnings = {}
  ---@param _ table
  ---@param on_confirm fun(input?: string)
  vim.ui.input = function(_, on_confirm) on_confirm(typed_answer) end
  ---@param message string
  ---@param level integer|nil
  ---@param _ table|nil
  ---@return nil
  vim.notify = function(message, level, _) warnings[#warnings + 1] = { message = message, level = level } end

  local ok, error_message = pcall(function()
    callback_of["fp"]()
    assert_eq(view_filter.query, "task-priority:<=2", "fp sets the priority clause")

    typed_answer = "has:tasks"
    callback_of["ff"]()
    assert_eq(view_filter.query, "task-priority:<=2", "a refused value leaves the view's filter")
    assert_eq(set_count, 1, "the view is not redrawn for a refused value")
    assert_eq(#warnings, 1, "the refusal is reported")
    assert_eq(warnings[1].level, vim.log.levels.WARN, "as a warning")

    callback_of["fr"]()
    assert_eq(view_filter.query, "", "fr clears every clause")
  end)
  vim.ui.input = original_input
  vim.notify = original_notify
  vim.api.nvim_buf_delete(bufnr, { force = true })
  assert_true(ok, tostring(error_message))
end)

_H.finish()
