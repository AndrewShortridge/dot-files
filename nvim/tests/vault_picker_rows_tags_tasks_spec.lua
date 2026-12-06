-- Spec for the picker rows of the vault's tag and task pickers (tags.lua,
-- tag_tree.lua, tasks.lua, task_notify.lua), built with picker_rows.
--
-- WHAT THIS IS GUARDING
--   1. Task rows (:VaultTasks*, :VaultOverdue) open the task's own file at the
--      task's own line through fzf-lua's parser, with the status glyph and the
--      priority / due badges in front of the location and the paths given
--      vault-relative (the picker's cwd resolves them).
--   2. Tag rows (tags, tag tree, remove tag) hand their action the tag the row
--      stands for, not text re-parsed from the coloured display.
--   3. Add tag: the note rows of the fd listing resolve to the note the tag is
--      written into.
--   4. The task pickers' info-line summary counts the notes the tasks are in
--      and, for all tasks, each checkbox state in config.task_states order.
--   5. Tag tree folding: ctrl-e folds the tag under the cursor (its parent on
--      a leaf) and reloads the rows, hiding the descendants behind the
--      collapsed glyph and keeping the other folds; again unfolds it. Its
--      header lists exactly the keys the picker binds.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_rows_tags_tasks_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))

local tmp_vault = vim.fn.tempname() .. "-vault"
vim.fn.mkdir(tmp_vault .. "/Area One", "p")
vim.g.vault_path = tmp_vault

-- fzf-lua's own parser (the one its file actions and previewer use) and its
-- actions (the task pickers bind them; picker_header labels them) are loaded
-- before the stub below replaces the plugin's entry module.
local fzf_path = require("fzf-lua.path")
local fzf_actions = require("fzf-lua.actions")

---@alias VaultPickerRowsTagsTasksContents fun(fzf_cb: fun(entry?: string))

---@class VaultPickerRowsTagsTasksCaptured  what the fzf-lua stub saw last
---@field items? string[]  rows handed to fzf_exec (the rows a contents function gives, as last loaded)
---@field contents? VaultPickerRowsTagsTasksContents  contents function handed to fzf_exec (pickers that reload)
---@field opts? table  options handed to fzf_exec
---@field grep_search? string  `search` of the last fzf.grep call

local captured = {} ---@type VaultPickerRowsTagsTasksCaptured

--- The rows a contents function gives, as fzf-lua would read them.
---@param contents VaultPickerRowsTagsTasksContents
---@return string[]
local function rows_of(contents)
  local loaded = {} ---@type string[]
  ---@param entry? string
  contents(function(entry)
    if entry ~= nil then
      loaded[#loaded + 1] = entry
    end
  end)
  return loaded
end

package.loaded["fzf-lua"] = {
  ---@param contents string[]|VaultPickerRowsTagsTasksContents
  ---@param opts table
  fzf_exec = function(contents, opts)
    captured.opts = opts
    if type(contents) == "function" then
      captured.contents = contents
      captured.items = rows_of(contents)
    else
      captured.contents = nil
      captured.items = contents
    end
  end,
  ---@param opts table
  grep = function(opts) captured.grep_search = opts.search end,
  actions = fzf_actions,
  utils = {
    ---@param text string
    ---@return string
    rg_escape = function(text) return text end,
  },
}

local rows = require("andrew.vault.picker_rows")
local parser = require("andrew.vault.vault_index_parser")
local vault_index = require("andrew.vault.vault_index")

-- ── A small vault, parsed by the real index parser ──────────────────────────

---@type table<string, string[]>  vault-relative path -> lines
local notes = {
  ["Area One/alpha.md"] = {
    "---",                                                     -- 1
    "tags: [project/alpha]",                                   -- 2
    "---",                                                     -- 3
    "",                                                        -- 4
    "- [ ] overdue thing [due:: 2020-01-02] [priority:: 1]",   -- 5
    "- [x] finished thing",                                    -- 6
    "- [ ] later thing [due:: 2999-01-01]",                    -- 7
  },
  ["beta.md"] = {
    "# Beta",                                                  -- 1
    "",                                                        -- 2
    "- [/] in progress: step 12: with colons",                 -- 3
  },
  ["gamma.md"] = {
    "---",
    "tags:",
    "  - doomed",
    "  - keep",
    "---",
    "",
    "body",
  },
}

local files = {} ---@type table<string, table>
for relative_path, lines in pairs(notes) do
  local absolute_path = tmp_vault .. "/" .. relative_path
  vim.fn.writefile(lines, absolute_path)
  local entry = parser.parse_content(table.concat(lines, "\n"), relative_path, { mtime = { sec = 0 }, size = 0 })
  entry.abs_path = absolute_path
  files[relative_path] = entry
end

---@type table<string, integer>
local tag_counts = { ["project/alpha"] = 1, ["status/active"] = 2, doomed = 1, keep = 1 }

local fake_index = {
  _generation = 1,
  files = files,
  ---@return boolean
  is_ready = function() return true end,
  ---@param self { files: table<string, table> }
  ---@return table<string, table>
  snapshot_files = function(self) return self.files end,
  ---@param self { files: table<string, table> }
  ---@param relative_path string
  ---@return table|nil
  get_entry = function(self, relative_path) return self.files[relative_path] end,
  ---@return string[]
  all_tags = function()
    local tags = vim.tbl_keys(tag_counts)
    table.sort(tags)
    return tags
  end,
  ---@return table<string, integer>
  tags_with_counts = function() return tag_counts end,
}

---@return VaultIndex?
---@diagnostic disable-next-line: duplicate-set-field
vault_index.current = function() return fake_index --[[@as VaultIndex]] end

print("\n=== Vault picker rows: tags and tasks ===\n")

--- Wait for collect_tags()'s scheduled callback to reach fzf_exec.
local function wait_for_picker()
  vim.wait(1000, function() return captured.items ~= nil end, 10)
end

--- The captured row whose visible text contains `needle`.
---@param needle string
---@return string
local function row_containing(needle)
  for _, row in ipairs(captured.items or {}) do
    if rows.strip(row):find(needle, 1, true) then
      return row
    end
  end
  error("no row contains " .. needle .. " in " .. vim.inspect(captured.items))
end

--- The captured row whose hidden key (picker_rows.keyed) is `key`.
---@param key string
---@return string
local function row_with_key(key)
  for _, row in ipairs(captured.items or {}) do
    if rows.key_of(row) == key then
      return row
    end
  end
  error("no row has the key " .. key .. " in " .. vim.inspect(captured.items))
end

--- Run the captured picker's action on `key` for one row, as fzf-lua would:
--- then, for an action that reloads, load the rows again.
---@param key string fzf key the action is bound to
---@param row string
local function press(key, row)
  local opts = captured.opts
  assert_true(opts ~= nil, "the picker was opened")
  ---@cast opts -nil
  ---@type function|{ fn: function, reload?: boolean }|nil
  local action = opts.actions[key]
  assert_true(action ~= nil, "the picker binds " .. key)
  ---@cast action -nil
  local action_function ---@type function
  if type(action) == "table" then
    action_function = action.fn
  else
    action_function = action
  end
  action_function({ row }, opts)
  if type(action) == "table" and action.reload then
    local contents = captured.contents
    assert_true(contents ~= nil, "a picker that reloads hands fzf-lua a contents function")
    ---@cast contents -nil
    captured.items = rows_of(contents)
  end
end

--- Run the captured picker's default action on one row.
---@param row string
local function choose(row)
  press("default", row)
end

-- ── 1. Task rows ────────────────────────────────────────────────────────────

test("every task row opens its own task's file and line", function()
  captured = {}
  require("andrew.vault.tasks").tasks_all()
  local task_rows = captured.items or {}
  assert_eq(#task_rows, 4, "one row per task")
  for _, row in ipairs(task_rows) do
    local entry = fzf_path.entry_to_file(row, captured.opts)
    local relative_path = rows.relative(entry.path, tmp_vault)
    local lines = notes[relative_path]
    assert_true(lines ~= nil, "row resolves to a vault note: " .. tostring(entry.path))
    local task_line = lines[entry.line] or ""
    assert_true(task_line:match("^%- %[.%]") ~= nil, "row lands on a checkbox line: " .. task_line)
    local row_text = rows.strip(row):match(":%d+:%d+: (.*)$") or ""
    assert_true(row_text ~= "" and task_line:find(row_text, 1, true) ~= nil,
      "row text belongs to the line it opens: " .. row_text .. " vs " .. task_line)
  end
  local colon_row = row_containing("in progress: step 12: with colons")
  assert_eq(fzf_path.entry_to_file(colon_row, captured.opts).line, 3, "colons in task text do not move the line")
end)

test("the overdue picker opens the overdue task at its line", function()
  captured = {}
  require("andrew.vault.task_notify").list_overdue()
  assert_eq(#(captured.items or {}), 1, "only the open task past its due date is overdue")
  choose(row_containing("overdue thing"))
  assert_eq(vim.api.nvim_buf_get_name(0), tmp_vault .. "/Area One/alpha.md")
  assert_eq(vim.api.nvim_win_get_cursor(0)[1], 5)
end)

test("the task summary counts notes and, for all tasks, each state in config order", function()
  local tasks = require("andrew.vault.tasks")
  ---@type VaultTaskPickerRow[]
  local task_rows = {
    { status = "x", text = "a", path = "one.md", line = 1, badges = {} },
    { status = " ", text = "b", path = "one.md", line = 2, badges = {} },
    { status = " ", text = "c", path = "two.md", line = 1, badges = {} },
  }
  assert_eq(tasks.speed_summary(task_rows, false), "in 2 notes")
  local open_icon = rows.task_icon(" ")
  local done_icon = rows.task_icon("x")
  assert_eq(rows.strip(tasks.speed_summary(task_rows, true)),
    "in 2 notes  " .. open_icon .. " 2  " .. done_icon .. " 1", "open before done, as in config.task_states")
  assert_eq(tasks.speed_summary({ task_rows[2] }, true), "in 1 note", "one state: no breakdown")
end)

-- ── 2. Tag rows ─────────────────────────────────────────────────────────────

test("a tags row searches for the tag it shows", function()
  captured = {}
  require("andrew.vault.tags").tags()
  wait_for_picker()
  choose(row_containing("status/active"))
  assert_true((captured.grep_search or ""):find("status/active", 1, true) ~= nil,
    "search uses the chosen tag: " .. tostring(captured.grep_search))
end)

test("a tag tree row searches for its full tag", function()
  captured = {}
  require("andrew.vault.tags").tag_tree()
  choose(row_containing("alpha"))
  assert_true((captured.grep_search or ""):find("#project/alpha", 1, true) ~= nil,
    "the leaf searches for its full slash path: " .. tostring(captured.grep_search))
end)

test("ctrl-e folds and unfolds a tag tree node, keeping the other folds", function()
  captured = {}
  require("andrew.vault.tags").tag_tree()
  local opts = captured.opts or {}
  assert_eq(rows.strip(opts.header or ""),
    "⏎ search tag  ^e fold/unfold  ·  " .. rows.ICONS.expanded .. "/" .. rows.ICONS.collapsed
      .. " has children  (direct/total)",
    "the header lists the keys the tree binds, and its legend")
  assert_true(rows.strip(row_with_key("project")):find(rows.ICONS.expanded, 1, true) ~= nil,
    "unfolded parent shows the expanded glyph")
  row_with_key("project/alpha")

  press("ctrl-e", row_with_key("project"))
  assert_true(rows.strip(row_with_key("project")):find(rows.ICONS.collapsed, 1, true) ~= nil,
    "folded parent shows the collapsed glyph")
  assert_true(not pcall(row_with_key, "project/alpha"), "folded parent hides its child")
  row_with_key("status/active")

  press("ctrl-e", row_with_key("status/active"))
  assert_true(not pcall(row_with_key, "status/active"), "ctrl-e on a leaf folds its parent")
  assert_true(not pcall(row_with_key, "project/alpha"), "the first fold is kept")

  choose(row_with_key("status"))
  assert_true((captured.grep_search or ""):find("#status\\b", 1, true) ~= nil,
    "Enter after a fold searches the folded tag: " .. tostring(captured.grep_search))

  press("ctrl-e", row_with_key("project"))
  assert_true(rows.strip(row_with_key("project")):find(rows.ICONS.expanded, 1, true) ~= nil,
    "unfolded again: expanded glyph")
  row_with_key("project/alpha")
  assert_true(not pcall(row_with_key, "status/active"), "unfolding one node keeps the other fold")
end)

test("a remove-tag row removes the tag it shows and nothing else", function()
  captured = {}
  require("andrew.vault.tags").remove_tag()
  wait_for_picker()
  choose(row_containing("doomed"))
  local content = table.concat(vim.fn.readfile(tmp_vault .. "/gamma.md"), "\n")
  assert_true(not content:find("doomed", 1, true), "chosen tag removed: " .. content)
  assert_true(content:find("- keep", 1, true) ~= nil, "other tag kept: " .. content)
end)

-- ── 3. Add tag ──────────────────────────────────────────────────────────────

test("an add-tag note row writes the tag into that note", function()
  local original_input = vim.ui.input
  ---@param _ table
  ---@param on_confirm fun(input?: string)
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.ui.input = function(_, on_confirm) on_confirm("fresh") end
  captured = {}
  require("andrew.vault.tags").add_tag()
  vim.ui.input = original_input
  assert_eq(#(captured.items or {}), 3, "one row per note")
  choose(row_containing("beta.md"))
  local lines = vim.fn.readfile(tmp_vault .. "/beta.md")
  assert_eq(lines[1], "---")
  assert_eq(lines[3], "  - fresh")
  assert_eq(lines[5], "# Beta", "note body follows the new frontmatter")
end)

vim.fn.delete(tmp_vault, "rf")

_H.finish()
