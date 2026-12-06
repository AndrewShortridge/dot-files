--- task_filter.lua -- the filter of the kanban board and the task timeline.
---
--- A filter is a set of clauses, at most one of each kind: priority, due date,
--- scheduled date, task state, text, project tag, and a free query. Each
--- clause becomes one condition of the search language (`task-priority:<=2`,
--- `task-due:this-week`, ...). The conditions are joined with AND, parsed by
--- search_query, and matched task by task through search_filter/match_task,
--- so a condition means on the board what it means in a search.
---
--- Filters are values: set_clause returns a new filter and never changes the
--- one it is given, so a filter's `query` can key a cache. The keys that set
--- the clauses are in task_filter_keymaps.lua.

local config = require("andrew.vault.config")
local search_query = require("andrew.vault.search_query")
local match_task = require("andrew.vault.search_filter.match_task")

local M = {}

---@alias TaskFilterClauseName "priority"|"due"|"scheduled"|"state"|"text"|"project"|"query"

---@class TaskFilterClause
---@field name TaskFilterClauseName
---@field key string          the key pressed after the `f` prefix
---@field description string  what the clause filters by, for the keymap's desc
---@field prompt fun(): string the vim.ui.input prompt
---@field to_condition fun(value: string): string  the search-language condition for a typed value

---@class TaskFilter
---@field values table<TaskFilterClauseName, string>  the typed value of each clause that is set
---@field query string  the clauses' conditions joined with spaces; "" when none is set
---@field ast table|nil the parsed query; nil when no clause is set

--- Search-language node types a task filter can match against one task.
local SUPPORTED_NODE_TYPES = {
  ["and"] = true,
  ["or"] = true,
  ["not"] = true,
  task = true,
  text = true,
  match_all = true,
}

--- Remove every double quote, so a typed value cannot end a quoted term early.
---@param value string
---@return string
local function without_quotes(value)
  return (value:gsub('"', ""))
end

---@return string
local function state_labels()
  local labels = {}
  for _, state in ipairs(config.task_states or {}) do
    labels[#labels + 1] = state.label
  end
  return table.concat(labels, ", ")
end

--- The clauses, in the order their conditions appear in a filter's query.
---@type TaskFilterClause[]
M.CLAUSES = {
  {
    name = "priority",
    key = "p",
    description = "priority",
    prompt = function() return "Priority (2 means at most 2; or >=2, 1..3): " end,
    to_condition = function(value)
      if value:match("^%d+$") then value = "<=" .. value end
      return "task-priority:" .. value
    end,
  },
  {
    name = "due",
    key = "d",
    description = "due date",
    prompt = function() return "Due (2026-12-01, <7d, this-week, 2026-12-01..2026-12-31): " end,
    to_condition = function(value) return "task-due:" .. value end,
  },
  {
    name = "scheduled",
    key = "s",
    description = "scheduled date",
    prompt = function() return "Scheduled (2026-12-01, <7d, this-week, 2026-12-01..2026-12-31): " end,
    to_condition = function(value) return "task-scheduled:" .. value end,
  },
  {
    name = "state",
    key = "S",
    description = "task state",
    prompt = function() return "Task state (" .. state_labels() .. "): " end,
    to_condition = function(value) return "task-state:" .. value end,
  },
  {
    name = "text",
    key = "t",
    description = "text",
    prompt = function() return "Text in the task: " end,
    to_condition = function(value) return '"' .. without_quotes(value) .. '"' end,
  },
  {
    name = "project",
    key = "P",
    description = "project tag",
    prompt = function() return "Project tag (with or without #): " end,
    to_condition = function(value)
      return "task-tag:" .. (value:gsub("^#", ""):gsub("%s+", ""))
    end,
  },
  {
    name = "query",
    key = "f",
    description = "search-language task filter",
    prompt = function() return "Task filter (e.g. task-due:<7d task-priority:<=2 -waiting): " end,
    to_condition = function(value) return "(" .. value .. ")" end,
  },
}

--- How a node the filter cannot match is named in an error message.
---@param node table search-language AST node
---@return string
local function describe_unsupported(node)
  if node.type == "field" then return (node.name or "field") .. ":" end
  if node.type == "has" then return "has:" end
  if node.type == "graph" then return "graph:" end
  if node.type == "regex" then return "/" .. (node.pattern or "") .. "/" end
  return node.type
end

--- Check that every node can be matched against one task, and lower each text
--- term once so matching does not lower it per task.
---@param node table search-language AST node
---@return string|nil error_message
local function prepare(node)
  if not SUPPORTED_NODE_TYPES[node.type] then
    return "a task filter takes task-* conditions and words, not " .. describe_unsupported(node)
  end
  if node.type == "text" then
    node.value_lower = node.value:lower()
  elseif node.type == "not" then
    return prepare(node.operand)
  elseif node.type == "and" or node.type == "or" then
    return prepare(node.left) or prepare(node.right)
  end
  return nil
end

--- Build a filter from clause values.
---@param values table<TaskFilterClauseName, string>
---@return TaskFilter|nil filter
---@return string|nil error_message
local function build(values)
  local conditions = {}
  for _, clause in ipairs(M.CLAUSES) do
    local value = values[clause.name]
    if value then conditions[#conditions + 1] = clause.to_condition(value) end
  end
  local query = table.concat(conditions, " ")
  if query == "" then
    return { values = values, query = "", ast = nil }
  end

  local ast, parse_error, group_mode = search_query.parse_query(query)
  if not ast then return nil, parse_error end
  if group_mode then return nil, "group: has no meaning in a task filter" end
  local unsupported = prepare(ast)
  if unsupported then return nil, unsupported end
  return { values = values, query = query, ast = ast }
end

--- A filter with no clause set; it matches every task.
---@return TaskFilter
function M.new()
  return { values = {}, query = "", ast = nil }
end

--- A copy of `filter` with one clause set to `value`, or cleared when `value`
--- is nil or blank. `filter` itself is not changed.
---@param filter TaskFilter
---@param name TaskFilterClauseName
---@param value string|nil
---@return TaskFilter|nil filter
---@return string|nil error_message  why the value was refused (the query does not parse, or names something other than tasks)
function M.set_clause(filter, name, value)
  local values = {}
  for clause_name, clause_value in pairs(filter.values) do
    values[clause_name] = clause_value
  end
  local trimmed = value and vim.trim(value) or ""
  values[name] = trimmed ~= "" and trimmed or nil
  return build(values)
end

---@param node table prepared search-language AST node
---@param task table VaultTask from the vault index
---@return boolean
local function matches_node(node, task)
  local node_type = node.type
  if node_type == "and" then
    return matches_node(node.left, task) and matches_node(node.right, task)
  elseif node_type == "or" then
    return matches_node(node.left, task) or matches_node(node.right, task)
  elseif node_type == "not" then
    return not matches_node(node.operand, task)
  elseif node_type == "task" then
    return match_task.match_single_task(node, task)
  elseif node_type == "text" then
    local text_lower = task.text_lower
    return text_lower ~= nil and text_lower:find(node.value_lower, 1, true) ~= nil
  end
  return true -- match_all
end

--- True when `task` passes every clause of `filter`.
---@param filter TaskFilter
---@param task table VaultTask from the vault index
---@return boolean
function M.matches(filter, task)
  if not filter.ast then return true end
  return matches_node(filter.ast, task)
end

--- A float title naming the view and, when a clause is set, the filter's
--- query. Unpadded: ui.create_float_display pads it, nvim_win_set_config does not.
---@param view_name string
---@param filter TaskFilter
---@return string
function M.title(view_name, filter)
  if filter.query == "" then return view_name end
  return view_name .. " · " .. filter.query
end

return M
