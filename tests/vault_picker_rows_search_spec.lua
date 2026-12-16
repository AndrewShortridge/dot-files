-- Spec for the search slice of the vault picker rows: advanced search results,
-- search history, saved searches and the advanced prompt's history select.
--
-- WHAT THIS IS GUARDING
--   1. advanced.display_rows() turns ripgrep lines (absolute paths) and
--      metadata matches (vault-relative paths) into rows that fzf-lua's own
--      parser (path.entry_to_file, used by the file actions and the builtin
--      previewer) resolves to the same file, line and column, with the vault
--      as cwd. Group headers stay recognisable, so filter_selected still keeps
--      them out of the file actions.
--   2. search_history.pick and saved_searches.list / pick_delete hand fzf
--      keyed rows whose key leads each action to the entry the row shows
--      (re-run, delete), with the key field hidden from display.
--   3. ctrl-d in search history deletes the entry and reloads the list: the
--      row is gone, the picker stays open and the other rows still lead to
--      their entries.
--   4. A selection holding a group header row opens only its file rows, for
--      Enter and ctrl-s / ctrl-v / ctrl-t alike, in all three advanced search
--      pickers (live, restricted to files, prompt query).
--   5. The advanced prompt's <C-r> history select shows a glyph but returns
--      the bare query, so the prompt buffer receives the query unchanged.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_rows_search_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

-- lazydev loads fzf-lua's annotations into lua_ls from this line.
---@module "fzf-lua"

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))

local tmp_vault = vim.fn.tempname() .. "-vault"
vim.fn.mkdir(tmp_vault, "p")
vim.g.vault_path = tmp_vault

---@alias VaultSearchRowsActionFunction fun(selected: string[], opts?: table)
---@alias VaultSearchRowsAction VaultSearchRowsActionFunction|{ fn: VaultSearchRowsActionFunction, reload?: boolean }
---@alias VaultSearchRowsContents fun(fzf_cb: fun(entry?: string))

---@class VaultSearchRowsCaptured  what the fzf_exec / fzf_live stub saw last
---@field items? string[]|VaultSearchRowsContents  the picker rows, or the function fzf reads them through
---@field opts? { actions?: table<string, VaultSearchRowsAction>, fzf_opts?: table<string, string|boolean>, header?: string }

---@class VaultSearchRowsOpened  one call of a stubbed fzf-lua file action
---@field action string  the fzf-lua action's name
---@field selected string[]

local captured = {} ---@type VaultSearchRowsCaptured
local opened = {} ---@type VaultSearchRowsOpened[]

--- A stand-in for an fzf-lua file action that records what it was given.
---@param name string
---@return VaultSearchRowsActionFunction
local function recorded_action(name)
  return function(selected)
    opened[#opened + 1] = { action = name, selected = selected }
  end
end

package.loaded["fzf-lua"] = {
  ---@param items fzf-lua.content
  ---@param opts? fzf-lua.config.Base|{ }
  fzf_exec = function(items, opts)
    captured.items = items --[[@as string[]|VaultSearchRowsContents]]
    captured.opts = opts --[[@as { actions?: table<string, VaultSearchRowsAction>, fzf_opts?: table<string, string|boolean>, header?: string } ]]
  end,
  ---@param contents fzf-lua.content
  ---@param opts? fzf-lua.config.Base|{ }
  fzf_live = function(contents, opts)
    captured.items = contents --[[@as VaultSearchRowsContents]]
    captured.opts = opts --[[@as { actions?: table<string, VaultSearchRowsAction>, fzf_opts?: table<string, string|boolean>, header?: string } ]]
  end,
  grep = function() end,
  live_grep = function() end,
  actions = {
    file_edit = recorded_action("file_edit"),
    file_split = recorded_action("file_split"),
    file_vsplit = recorded_action("file_vsplit"),
    file_tabedit = recorded_action("file_tabedit"),
  },
}

-- The history and saved-search actions re-run an advanced query through this.
local executed_queries = {} ---@type string[]
package.loaded["andrew.vault.search"] = {
  ---@param query string
  execute_advanced_query = function(query) executed_queries[#executed_queries + 1] = query end,
}

local rows = require("andrew.vault.picker_rows")
local engine = require("andrew.vault.engine")
local search_group = require("andrew.vault.search_group")
local advanced = require("andrew.vault.search.advanced")
local search_history = require("andrew.vault.search_history")
local saved_searches = require("andrew.vault.saved_searches")
local entry_to_file = require("fzf-lua.path").entry_to_file

print("\n=== Vault picker rows: search ===\n")

--- The rows the last picker handed fzf (read through its contents function
--- when it passed one, as fzf-lua does on start and on every reload).
---@return string[]
local function captured_rows()
  local items = captured.items
  if type(items) == "function" then
    local collected = {} ---@type string[]
    ---@param entry? string
    items(function(entry)
      if entry then
        collected[#collected + 1] = entry
      end
    end)
    return collected
  end
  return items or {}
end

--- The captured row whose plain display text contains `needle`.
---@param needle string
---@return string
local function captured_row(needle)
  local all_rows = captured_rows()
  for _, line in ipairs(all_rows) do
    if rows.strip(line):find(needle, 1, true) then
      return line
    end
  end
  error("no captured row contains " .. needle .. ": " .. vim.inspect(all_rows))
end

--- The captured action bound to `key`.
---@param key string fzf action key
---@return VaultSearchRowsAction
local function captured_action(key)
  local actions = captured.opts and captured.opts.actions or {}
  local action = actions[key]
  assert_true(action ~= nil, "picker has a " .. key .. " action")
  ---@cast action -nil
  return action
end

--- Run a captured action on a selection.
---@param key string fzf action key
---@param selected string[] the selected rows
local function run_action_on(key, selected)
  local action = captured_action(key)
  local fn = type(action) == "table" and action.fn or action
  ---@cast fn VaultSearchRowsActionFunction
  fn(selected, captured.opts)
end

--- Run a captured action on one row.
---@param key string fzf action key
---@param line string the selected row
local function run_action(key, line)
  run_action_on(key, { line })
end

test("advanced search rows resolve to the matched file, line and column", function()
  local vault = engine.vault_path
  local entries = {
    vault .. "/Projects/Alpha/Plan.md:12:5:  ship it: done 12:30",
    "Areas/Health.md",
    vault .. "/a b/c.md:3:1:",
  }
  local display = advanced.display_rows(entries)
  assert_eq(#display, 3)

  ---@type { path: string, line: integer, col: integer }[]
  local expected = {
    { path = vault .. "/Projects/Alpha/Plan.md", line = 12, col = 5 },
    { path = vault .. "/Areas/Health.md", line = 0, col = 0 },
    { path = vault .. "/a b/c.md", line = 3, col = 1 },
  }
  for index, want in ipairs(expected) do
    local parsed = entry_to_file(display[index], { cwd = vault })
    assert_eq(parsed.path, want.path, "row " .. index .. " path")
    assert_eq(parsed.line, want.line, "row " .. index .. " line")
    assert_eq(parsed.col, want.col, "row " .. index .. " col")
  end
  assert_true(rows.strip(display[1]):find("ship it: done 12:30", 1, true) ~= nil, "matched text is shown")
end)

test("group headers pass through display_rows and stay out of file actions", function()
  local header = search_group.header_row(rows.ICONS.folder, rows.paint("title", "Projects"))
  local display = advanced.display_rows({ header, "Projects/Note.md" })
  assert_eq(display[1], header)
  local kept = search_group.filter_selected(display)
  assert_eq(#kept, 1)
  assert_eq(entry_to_file(kept[1], { cwd = engine.vault_path }).path, engine.vault_path .. "/Projects/Note.md")
end)

test("search history rows re-run and delete the query they show", function()
  search_history.record("tag:alpha", "advanced")
  search_history.record("plain words", "grep")
  captured = {}
  search_history.pick()
  local fzf_opts = captured.opts and captured.opts.fzf_opts or {}
  assert_eq(fzf_opts["--with-nth"], "2..", "key field hidden")
  assert_eq(fzf_opts["--no-sort"], "", "frecency order kept")
  assert_eq(rows.strip(captured.opts and captured.opts.header or ""), "⏎ run  ^d delete", "header lists the bound keys")

  executed_queries = {}
  run_action("default", captured_row("tag:alpha"))
  vim.wait(200, function() return #executed_queries > 0 end)
  assert_eq(executed_queries[1], "tag:alpha")

  local original_delete = search_history.delete
  local deleted = {} ---@type string[]
  ---@param query string
  ---@diagnostic disable-next-line: duplicate-set-field
  search_history.delete = function(query) deleted[#deleted + 1] = query end
  run_action("ctrl-d", captured_row("plain words"))
  search_history.delete = original_delete
  assert_eq(deleted[1], "plain words")
end)

test("ctrl-d in search history removes the row and keeps the picker open", function()
  search_history.record("forget me", "grep")
  search_history.record("keep me", "advanced")
  captured = {}
  search_history.pick()

  local delete_action = captured_action("ctrl-d")
  assert_true(type(delete_action) == "table" and delete_action.reload == true,
    "ctrl-d reloads the list instead of closing the picker")
  run_action("ctrl-d", captured_row("forget me"))

  -- fzf re-reads the rows after the action: the deleted one must be gone.
  for _, line in ipairs(captured_rows()) do
    assert_true(not rows.strip(line):find("forget me", 1, true), "the deleted entry's row is still listed")
  end
  executed_queries = {}
  run_action("default", captured_row("keep me"))
  vim.wait(200, function() return #executed_queries > 0 end)
  assert_eq(executed_queries[1], "keep me", "after the reload a row still leads to its own entry")
end)

test("saved search rows run and delete the search they show", function()
  captured = {}
  saved_searches.list()
  assert_eq((captured.opts and captured.opts.fzf_opts or {})["--with-nth"], "2..", "key field hidden")
  executed_queries = {}
  run_action("default", captured_row("High priority open"))
  assert_eq(executed_queries[1], 'task-todo:"" task-priority:<=2')

  captured = {}
  saved_searches.pick_delete()
  local original_delete = saved_searches.delete
  local deleted = {} ---@type string[]
  ---@param name string
  ---@diagnostic disable-next-line: duplicate-set-field
  saved_searches.delete = function(name) deleted[#deleted + 1] = name end
  run_action("default", captured_row("Open tasks"))
  saved_searches.delete = original_delete
  assert_eq(deleted[1], "Open tasks")
end)

test("a group header row in the selection never reaches a file action", function()
  local note_path = "Projects/Note.md"
  local group_header = search_group.header_row(rows.ICONS.folder, rows.paint("title", "Projects"))
  local file_row = advanced.display_rows({ note_path })[1]

  -- A ready index for the pickers' readiness checks; the results come from
  -- the evaluate_advanced_ast stub below.
  local fake_index = {
    _generation = 0,
    ---@return boolean
    is_ready = function() return true end,
    ---@return table<string, table>
    snapshot_files = function() return {} end,
  }
  local original_vault_index = package.loaded["andrew.vault.vault_index"]
  package.loaded["andrew.vault.vault_index"] = {
    ---@return table
    current = function() return fake_index end,
  }
  local original_evaluate = advanced.evaluate_advanced_ast
  ---@param on_done? fun(result: table, group_mode: string|nil, metadata_matches: table|nil)
  ---@return table|nil, string|nil, table|nil
  ---@diagnostic disable-next-line: duplicate-set-field
  advanced.evaluate_advanced_ast = function(_, _, _, _, _, on_done)
    local result = { entries = { group_header, note_path }, needs_previewer = false }
    if on_done then
      on_done(result, "folder", nil)
      return nil
    end
    return result, "folder", nil
  end

  local live = require("andrew.vault.search.live")
  ---@type { name: string, open: fun() }[]
  local pickers = {
    { name = "live search", open = live.search_advanced_live },
    {
      name = "search in files",
      open = function() live.search_in_files({ engine.vault_path .. "/" .. note_path }) end,
    },
    {
      name = "advanced query",
      open = function() advanced.execute_advanced_query("tag:projects", { silent = true }) end,
    },
  }
  ---@type table<string, string>
  local file_action_of = {
    ["default"] = "file_edit",
    ["ctrl-s"] = "file_split",
    ["ctrl-v"] = "file_vsplit",
    ["ctrl-t"] = "file_tabedit",
  }

  for _, picker in ipairs(pickers) do
    captured = {}
    picker.open()
    for key, file_action in pairs(file_action_of) do
      opened = {}
      run_action_on(key, { group_header, file_row })
      local label = picker.name .. " " .. key
      assert_eq(#opened, 1, label .. ": opened once")
      assert_eq(opened[1].action, file_action, label .. ": the file action")
      assert_eq(#opened[1].selected, 1, label .. ": only the file row")
      assert_eq(opened[1].selected[1], file_row, label .. ": only the file row")

      opened = {}
      run_action_on(key, { group_header })
      assert_eq(#opened, 0, label .. ": a header alone opens nothing")
    end
  end

  advanced.evaluate_advanced_ast = original_evaluate
  package.loaded["andrew.vault.vault_index"] = original_vault_index
end)

test("the prompt's history select puts the bare query in the prompt", function()
  local prompt = require("andrew.vault.search.prompt")
  local original_select = vim.ui.select
  local shown ---@type string?
  ---@param items any[]
  ---@param opts vim.ui.select.Opts
  ---@param on_choice fun(item: any|nil, idx: integer|nil)
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.ui.select = function(items, opts, on_choice)
    local format_item = opts.format_item or tostring
    shown = format_item(items[1])
    on_choice(items[1], 1)
  end

  prompt.search_advanced()
  local prompt_buf = vim.api.nvim_get_current_buf()
  local mapping = vim.fn.maparg("<C-r>", "i", false, true) --[[@as { callback?: fun() }]]
  assert_true(mapping.callback ~= nil, "<C-r> is mapped on the prompt buffer")
  mapping.callback()
  vim.ui.select = original_select

  local first_query = search_history.ranked()[1].query
  assert_eq(vim.api.nvim_buf_get_lines(prompt_buf, 0, -1, false)[1], first_query)
  assert_true(shown ~= nil and shown ~= first_query and shown:find(first_query, 1, true) ~= nil,
    "the select shows the query behind a glyph")

  vim.cmd("stopinsert")
  for _, window in ipairs(vim.api.nvim_list_wins()) do
    if vim.api.nvim_win_get_config(window).relative ~= "" then pcall(vim.api.nvim_win_close, window, true) end
  end
end)

vim.fn.delete(tmp_vault, "rf")

_H.finish()
