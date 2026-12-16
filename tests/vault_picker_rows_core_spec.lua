-- Spec for the picker_rows rows of the core vault pickers: command palette,
-- project picker, frecency files, pins, daily logs, weekly reviews and all
-- reviews.
--
-- WHAT THIS IS GUARDING
--   1. The command palette's default action runs the entry of the SELECTED row
--      (found through its hidden key), and its fzf options hide that key.
--   2. Every file row these pickers hand to fzf opens the right vault file
--      through fzf-lua's own parser (path.entry_to_file) with the picker's own
--      options (its cwd), and the picker opens it with fzf-lua's file actions:
--      edit, split, vsplit AND tab (weekly reviews used to lack ctrl-t).
--   3. All reviews opens a review row in a new tab on ctrl-t too, and its group
--      header rows do nothing on any key.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_rows_core_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
-- fzf-lua's path parser is used for real; only its picker entry points are stubbed.
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))

local tmp_vault = vim.fn.tempname() .. "-vault"
vim.fn.mkdir(tmp_vault, "p")
vim.g.vault_path = tmp_vault

---@class VaultPickerRowsCoreCaptured  what the fzf_exec stub saw last
---@field rows? string[]  the rows handed to fzf
---@field opts? table  the picker's fzf-lua options

local captured = {} ---@type VaultPickerRowsCoreCaptured

-- Stand-ins for fzf-lua's file actions: the spec compares them by identity.
-- picker_header reads its labels from `fzf-lua.actions`, so that module is
-- the same stand-ins.
---@param _ string[]
local function file_edit(_) end
---@param _ string[]
local function file_split(_) end
---@param _ string[]
local function file_vsplit(_) end
---@param _ string[]
local function file_tabedit(_) end

local stub_actions = { file_edit = file_edit, file_split = file_split, file_vsplit = file_vsplit, file_tabedit = file_tabedit }
package.loaded["fzf-lua.actions"] = stub_actions
package.loaded["fzf-lua"] = {
  ---@param items string[]
  ---@param opts? table
  fzf_exec = function(items, opts)
    captured.rows = items
    captured.opts = opts
  end,
  actions = stub_actions,
}

local engine = require("andrew.vault.engine")
local rows = require("andrew.vault.picker_rows")
local entry_to_file = require("fzf-lua.path").entry_to_file
local vault = engine.vault_path

---@param relative_path string
---@param lines string[]
local function write_vault_file(relative_path, lines)
  local path = vault .. "/" .. relative_path
  vim.fn.mkdir(vim.fn.fnamemodify(path, ":h"), "p")
  vim.fn.writefile(lines, path)
end

--- The absolute paths the captured rows open, in row order.
---@return string[]
local function captured_paths()
  local paths = {} ---@type string[]
  for index, row in ipairs(captured.rows or {}) do
    paths[index] = entry_to_file(row, captured.opts).path
  end
  return paths
end

---@param label string picker name for messages
local function assert_file_actions(label)
  local actions = (captured.opts or {}).actions or {}
  assert_true(actions["default"] == file_edit, label .. ": <CR> must be fzf-lua's file_edit")
  assert_true(actions["ctrl-s"] == file_split, label .. ": ctrl-s must be fzf-lua's file_split")
  assert_true(actions["ctrl-v"] == file_vsplit, label .. ": ctrl-v must be fzf-lua's file_vsplit")
  assert_true(actions["ctrl-t"] == file_tabedit, label .. ": ctrl-t must be fzf-lua's file_tabedit (a new tab)")
end

--- The function of an fzf-lua action (a bare function or a `{ fn = ... }` spec).
---@param action function|{ fn: function }
---@return function
local function action_function(action)
  if type(action) == "table" then
    return action.fn
  end
  return action
end

--- The captured picker's key header, colour stripped.
---@return string
local function captured_header()
  return rows.strip((captured.opts or {}).header or "")
end

write_vault_file("Projects/Alpha/Dashboard.md", { "# Alpha" })
write_vault_file("Projects/Beta Two/Dashboard.md", { "# Beta" })
write_vault_file("Projects/NoDashboard/notes.md", { "# none" })
write_vault_file("Notes/First.md", { "# First" })
write_vault_file("Log/2026-11-27.md", { "# day" })
write_vault_file("Log/2026-11-28.md", { "# day" })
write_vault_file("Log/2026-W48.md", { "---", "subtype: weekly-review", "week_of: 2026-11-23", "---", "# week" })

print("\n=== Vault picker rows: core pickers ===\n")

test("command palette <CR> runs the selected row's entry", function()
  local palette = require("andrew.vault.command_palette")
  local ran = {} ---@type string[]
  palette.register_command("SpecPaletteFirst", "Spec palette first", "Search", function()
    ran[#ran + 1] = "first"
  end, "<leader>zq")
  palette.register_command("SpecPaletteSecond", "Spec palette second", "Tags", function()
    ran[#ran + 1] = "second"
  end)

  captured = {}
  palette.open()
  local opts = captured.opts or {}
  assert_eq((opts.fzf_opts or {})["--with-nth"], "2..", "the key field must be hidden")

  local selected ---@type string?
  for _, row in ipairs(captured.rows or {}) do
    if rows.strip(row):find("Spec palette second", 1, true) then selected = row end
  end
  assert_true(selected ~= nil, "the palette must list the registered entry")
  ---@cast selected -nil
  action_function(opts.actions["default"])({ selected })
  vim.wait(200, function() return #ran > 0 end)
  assert_eq(table.concat(ran, ","), "second", "<CR> must run the selected entry only")
  assert_eq(captured_header(), "⏎ run", "the palette's only key is <CR>; no preview, no multi-select")
end)

test("project picker rows open each project's Dashboard", function()
  captured = {}
  require("andrew.vault.pickers").pick_project()
  assert_eq(table.concat(captured_paths(), "|"), table.concat({
    vault .. "/Projects/Alpha/Dashboard.md",
    vault .. "/Projects/Beta Two/Dashboard.md",
  }, "|"))
  assert_true(rows.strip((captured.rows or {})[2] or ""):find("Beta Two", 1, true) ~= nil, "the row shows the project name")
  assert_file_actions("projects")
end)

test("project select returns the bare name, also for the sticky project", function()
  local pickers = require("andrew.vault.pickers")
  local shown = {} ---@type string[]
  local pick = "Beta Two"
  -- The pickers take the engine as an argument: a fake one answers the select.
  local fake_engine = {
    vault_path = vault,
    ---@param items string[]
    ---@param opts { format_item?: fun(item: string): string }
    ---@return string
    select = function(items, opts)
      shown = {}
      for index, item in ipairs(items) do
        shown[index] = opts.format_item and opts.format_item(item) or item
      end
      return pick
    end,
  }

  local results = {} ---@type (string|false)[]
  results[1] = pickers.project(fake_engine) or false
  results[2] = pickers.project(fake_engine) or false
  pick = "None (General Meeting)"
  results[3] = pickers.project_or_none(fake_engine) or false

  assert_eq(results[1], "Beta Two")
  assert_eq(results[2], "Beta Two", "the sticky project comes back without its marker")
  assert_eq(results[3], false, "the None choice still maps to false")
  assert_true(shown[2] ~= "Beta Two" and shown[2]:find("Beta Two", 1, true) ~= nil,
    "the sticky project is displayed formatted, after None")
end)

test("pins, frecency and daily-log rows open the vault file", function()
  local first = vault .. "/Notes/First.md"
  vim.cmd("edit! " .. vim.fn.fnameescape(first))
  require("andrew.vault.pins").pin()
  captured = {}
  require("andrew.vault.pins").list()
  assert_eq(table.concat(captured_paths(), "|"), first, "pins")
  assert_file_actions("pins")

  local frecency = require("andrew.vault.frecency")
  frecency.record(first)
  captured = {}
  frecency.frequent()
  assert_eq(table.concat(captured_paths(), "|"), first, "frequent")
  assert_file_actions("frequent")

  captured = {}
  frecency.files()
  local paths = captured_paths()
  assert_eq(paths[1], first, "files: the tracked note ranks first")
  assert_true(vim.tbl_contains(paths, vault .. "/Projects/Alpha/Dashboard.md"), "files: untracked notes are listed too")
  assert_file_actions("files")

  captured = {}
  require("andrew.vault.navigate").daily_list()
  assert_eq(table.concat(captured_paths(), "|"), table.concat({
    vault .. "/Log/2026-11-28.md",
    vault .. "/Log/2026-11-27.md",
  }, "|"), "daily logs, newest first")
  assert_file_actions("daily logs")
end)

test("weekly review rows open the review file", function()
  if vim.fn.executable("rg") == 0 then
    print("  (skipped: ripgrep not installed)")
    return
  end
  captured = {}
  require("andrew.vault.navigate").weekly_list()
  vim.wait(3000, function() return captured.rows ~= nil end)
  assert_eq(table.concat(captured_paths(), "|"), vault .. "/Log/2026-W48.md")
  assert_true(rows.strip((captured.rows or {})[1] or ""):find("2026-11-23", 1, true) ~= nil, "the row shows week_of")
  assert_file_actions("weekly reviews")
  assert_eq(captured_header(), "⏎ open\n^s split  ^v vsplit  ^t tab  ^d/^u preview",
    "the header lists exactly the keys the weekly-review picker binds")
end)

test("all reviews: ctrl-t opens a review in a new tab, group headers do nothing", function()
  if vim.fn.executable("rg") == 0 then
    print("  (skipped: ripgrep not installed)")
    return
  end
  captured = {}
  require("andrew.vault.navigate").review_list()
  vim.wait(3000, function() return captured.rows ~= nil end)
  local review_rows = captured.rows or {}
  local actions = (captured.opts or {}).actions or {} ---@type table<string, function|{ fn: function }>
  assert_eq(#review_rows, 2, "one group header row and one review row")
  local group_row, review_row = review_rows[1], review_rows[2]
  assert_true(rows.strip(group_row):find("Weekly review", 1, true) ~= nil, "the first row is the group header")

  local buffer_before = vim.api.nvim_get_current_buf()
  local tab_count = #vim.api.nvim_list_tabpages()
  for key, action in pairs(actions) do
    action_function(action)({ group_row })
    assert_eq(#vim.api.nvim_list_tabpages(), tab_count, key .. " on a group header must not open a tab")
    assert_eq(vim.api.nvim_get_current_buf(), buffer_before, key .. " on a group header must not open a file")
  end

  assert_true(actions["ctrl-t"] ~= nil, "ctrl-t must be bound")
  action_function(actions["ctrl-t"])({ review_row })
  assert_eq(#vim.api.nvim_list_tabpages(), tab_count + 1, "ctrl-t opens a new tab")
  assert_eq(vim.fs.normalize(vim.api.nvim_buf_get_name(0)), vim.fs.normalize(vault .. "/Log/2026-W48.md"),
    "the new tab shows the review")
  vim.cmd("tabclose")
end)

vim.fn.delete(tmp_vault, "rf")

_H.finish()
