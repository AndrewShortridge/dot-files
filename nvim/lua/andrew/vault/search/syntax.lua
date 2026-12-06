--- The advanced search query syntax, as data: the one source of every syntax
--- hint the vault shows.
---
---   * help.lua's full reference (`reference_lines()`),
---   * the note on the advanced search pickers' key header and the hint under
---     the advanced search prompt (`short_examples()` / `short_hint()`).
---
--- An entry marked `short` is one of the one-line hints; every entry is in the
--- full reference.

local M = {}

---@class VaultSearchSyntaxEntry
---@field example string what to type
---@field description string what it finds
---@field short? boolean also one of the one-line hints

---@class VaultSearchSyntaxSection
---@field title string
---@field entries VaultSearchSyntaxEntry[]

--- Display width the reference pads every example to (an example as wide or
--- wider gets one space).
local EXAMPLE_COLUMN_WIDTH = 25

--- Separator between the examples of a one-line hint.
local HINT_SEPARATOR = "  "

---@type VaultSearchSyntaxSection[]
M.SECTIONS = {
  {
    title = "Text Search (ripgrep)",
    entries = {
      { example = "deploy", description = 'Files containing "deploy"' },
      { example = '"exact phrase"', description = "Quoted exact match" },
      { example = "/^## Results/", description = "Regex pattern" },
      { example = "/pattern/i", description = "Case-insensitive regex" },
      { example = "/pattern/m", description = "Multiline regex" },
      { example = "/pattern/s", description = "Dotall (. matches newline)" },
    },
  },
  {
    title = "Field Filters (field:value)",
    entries = {
      { example = "field:value", description = "Any frontmatter field", short = true },
      { example = "type:meeting", description = "Frontmatter type" },
      { example = "tag:project", description = "Has tag, or a child (project/active)", short = true },
      { example = "tag:project,-archived", description = "Exclude archived subtree" },
      { example = "tag:project,-a,-b", description = "Multiple exclusions" },
      { example = "path:Projects/", description = "File path prefix" },
      { example = "file:Dashboard", description = "Basename substring" },
      { example = "folder:Projects/Alpha", description = "Folder prefix" },
      { example = "status:active", description = "Status field" },
      { example = "priority:>3", description = "Numeric comparison" },
      { example = "priority:1..3", description = "Numeric range" },
    },
  },
  {
    title = "Link Filters",
    entries = {
      { example = "links-to:Note", description = "Notes linking to Note", short = true },
      { example = "links-to:Note#Heading", description = "Notes linking to specific heading" },
      { example = 'links-to:"Project Alpha"', description = "Quote names with spaces" },
      { example = "linked-from:Note", description = "Notes that Note links to" },
      { example = "linked-from:Note#Heading", description = "Notes linked from a section" },
      { example = "alias:CFD", description = "Notes with specific alias" },
    },
  },
  {
    title = "Existence Checks",
    entries = {
      { example = "has:tags", description = "Files with tags", short = true },
      { example = "has:aliases", description = "Files with aliases" },
      { example = "has:outlinks", description = "Files with links" },
      { example = "has:inlinks", description = "Files linked to" },
      { example = "has:frontmatter", description = "Files with frontmatter" },
    },
  },
  {
    title = "Date Filters",
    entries = {
      { example = "modified:<7d", description = "Less than 7 days ago" },
      { example = "modified:>30d", description = "More than 30 days ago" },
      { example = "modified:last-7d", description = "Within last 7 days" },
      { example = "modified:today", description = "Modified today" },
      { example = "modified:this-week", description = "Since Monday" },
      { example = "modified:this-month", description = "Since 1st of month" },
      { example = "created:>7d", description = "Created more than 7 days ago", short = true },
      { example = "created:2026-01-15", description = "Exact date" },
      { example = "created:2026-01..2026-02", description = "Date range" },
    },
  },
  {
    title = "Task Filters",
    entries = {
      { example = 'task:""', description = "Any task" },
      { example = 'task-todo:""', description = "Open tasks" },
      { example = 'task-done:""', description = "Completed tasks" },
      { example = "task-due:<today", description = "Overdue tasks" },
      { example = "task-due:this-week", description = "Tasks due this week" },
      { example = "task-due:<7d", description = "Due within 7 days", short = true },
      { example = "task-priority:1", description = "Priority 1 tasks" },
      { example = "task-priority:<=2", description = "High priority (1-2)" },
      { example = "task-priority:1..3", description = "Priority range" },
      { example = "task-tag:urgent", description = "Tasks tagged #urgent" },
      { example = "task-state:in-progress", description = "In-progress tasks" },
      { example = 'task-repeat:""', description = "Recurring tasks" },
      { example = "task-completion:<7d", description = "Recently completed" },
      { example = "has:tasks", description = "Files with tasks" },
    },
  },
  {
    title = "Graph Traversal",
    entries = {
      { example = "graph:depth=2", description = "Notes within 2 hops of current", short = true },
      { example = "graph:depth=3,dir=forward", description = "3 hops, outlinks only" },
      { example = "graph:depth=2,dir=backward", description = "2 hops, inlinks only" },
      { example = "graph:neighbors", description = "Shorthand for depth=1" },
      { example = "graph:extended", description = "Shorthand for depth=2" },
      { example = "graph:depth=2 tag:active", description = "Combine with other filters" },
    },
  },
  {
    title = "Result Grouping",
    entries = {
      { example = "group:folder", description = "Group by parent folder", short = true },
      { example = "group:type", description = "Group by frontmatter type" },
      { example = "group:tag", description = "Group by top-level tag" },
      { example = "group:date", description = "Group by modification date" },
      { example = "group:month", description = "Group by modification month" },
      { example = "group:created", description = "Group by creation date" },
      { example = "group:status", description = "Group by status field" },
    },
  },
  {
    title = "Boolean Operators",
    entries = {
      { example = "AND OR NOT", description = "Explicit operators", short = true },
      { example = "-tag:archived", description = "Shorthand for NOT (exclude)", short = true },
      { example = "(a OR b) AND c", description = "Grouping with parens", short = true },
      { example = "type:meeting tag:urgent", description = "Implicit AND: = type:meeting AND tag:urgent" },
      { example = "NOT > AND > OR", description = "Precedence, tightest first" },
    },
  },
}

--- The examples marked `short`, in reference order.
---@return string[]
function M.short_examples()
  local examples = {} ---@type string[]
  for _, section in ipairs(M.SECTIONS) do
    for _, entry in ipairs(section.entries) do
      if entry.short then
        examples[#examples + 1] = entry.example
      end
    end
  end
  return examples
end

--- The short examples as one line of plain text.
---@return string
function M.short_hint()
  return table.concat(M.short_examples(), HINT_SEPARATOR)
end

--- The short examples as lines no wider than `width` display cells (an
--- example wider than `width` gets a line of its own).
---@param width integer
---@return string[]
function M.short_hint_lines(width)
  local lines = {} ---@type string[]
  local line = ""
  for _, example in ipairs(M.short_examples()) do
    local candidate = line == "" and example or line .. HINT_SEPARATOR .. example
    if line ~= "" and vim.fn.strdisplaywidth(candidate) > width then
      lines[#lines + 1] = line
      line = example
    else
      line = candidate
    end
  end
  if line ~= "" then
    lines[#lines + 1] = line
  end
  return lines
end

--- The full reference as plain lines (title, then one block per section).
---@return string[]
function M.reference_lines()
  local title = "Advanced Search Syntax"
  local lines = { title, string.rep("=", #title) }
  for _, section in ipairs(M.SECTIONS) do
    lines[#lines + 1] = ""
    lines[#lines + 1] = section.title .. ":"
    for _, entry in ipairs(section.entries) do
      local padding = math.max(1, EXAMPLE_COLUMN_WIDTH - vim.fn.strdisplaywidth(entry.example))
      lines[#lines + 1] = "  " .. entry.example .. string.rep(" ", padding) .. entry.description
    end
  end
  return lines
end

return M
