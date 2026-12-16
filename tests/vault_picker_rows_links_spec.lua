-- Spec for the link-family vault pickers built on picker_rows (unlinked
-- mentions, outline, footnotes, buffer link check, graph filter presets and
-- sub-filters).
--
-- WHAT THIS IS GUARDING
--   Each picker hands fzf rows with glyphs and colour in them, and its actions
--   get those rows back. An action must still land on the item the row shows:
--   1. Unlinked mentions (vault): ctrl-w wraps EVERY selected mention, in the
--      right file and line, and <CR> opens the row's file at its line:col.
--   2. Unlinked mentions (buffer): ctrl-w wraps every selected match.
--   3. Outline: <CR> jumps to the heading's line, and fzf-lua's own parser (the
--      builtin previewer) reads the row as this buffer at that line -- also
--      for a heading whose text looks like `x:10:` or holds `[2]`.
--   4. Footnotes and the buffer link check: <CR> jumps to the row's line, and
--      ctrl-v shows this buffer in a vertical split at that line.
--   5. Graph filter presets: <CR> loads and ctrl-x deletes the preset the row
--      shows; sub-filter rows return the items they show.
--   6. The buffer auto-link picker's header lists exactly the keys it binds.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_rows_links_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_deep_eq, assert_true = _H.test, _H.assert_eq, _H.assert_deep_eq, _H.assert_true

-- lazydev loads fzf-lua's annotations into lua_ls from this line.
---@module "fzf-lua"

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
-- fzf-lua's row parser (fzf-lua.path) and its actions (picker_header labels
-- them) are real; the picker entry points are stubbed below so the rows and
-- actions are observable.
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))

local tmp_vault = vim.fn.resolve(vim.fn.tempname() .. "-vault")
vim.fn.mkdir(tmp_vault, "p")
vim.g.vault_path = tmp_vault

---@class VaultPickerRowsLinksCaptured  what the fzf_exec stub saw last
---@field items? string[]  the picker rows
---@field opts? table  the picker's fzf-lua options

local captured = {} ---@type VaultPickerRowsLinksCaptured
package.loaded["fzf-lua"] = {
  ---@param items fzf-lua.content
  ---@param opts? fzf-lua.config.Base|{ }
  fzf_exec = function(items, opts)
    captured.items = items --[[@as string[] ]]
    captured.opts = opts
  end,
  actions = require("fzf-lua.actions"),
}

local rows = require("andrew.vault.picker_rows")
local fzf_path = require("fzf-lua.path")

print("\n=== Vault picker rows: links ===\n")

--- The rows the last picker was opened with.
---@return string[]
local function captured_rows()
  local items = captured.items
  assert_true(items ~= nil, "a picker was opened")
  ---@cast items -nil
  return items
end

--- Run the last picker's action `key` on the rows at `indexes`, handing it the
--- lines as fzf does (whole line, colour stripped) and the picker's options.
---@param key string
---@param indexes integer[]
local function run_action(key, indexes)
  local items = captured_rows()
  local selected = {} ---@type string[]
  for _, index in ipairs(indexes) do
    selected[#selected + 1] = rows.strip(items[index])
  end
  local opts = captured.opts or {}
  -- A plain function, or fzf-lua's `{ fn = ..., header = ... }` form.
  local bound = (opts.actions or {})[key] --[[@as (fun(selected: string[], opts: table)|{ fn: fun(selected: string[], opts: table) })?]]
  assert_true(bound ~= nil, "picker has a " .. key .. " action")
  ---@cast bound -nil
  local action = type(bound) == "table" and bound.fn or bound --[[@as fun(selected: string[], opts: table)]]
  action(selected, opts)
end

--- Index of the captured row fzf-lua's parser reads as `path` at `line`.
---@param path string
---@param line integer
---@return integer
local function row_at(path, line)
  for index, row in ipairs(captured_rows()) do
    local entry = fzf_path.entry_to_file(row, captured.opts)
    if entry.path == path and entry.line == line then
      return index
    end
  end
  error("no row for " .. path .. ":" .. line .. " in " .. vim.inspect(captured.items))
end

--- A listed scratch buffer holding `lines`, named `name` when given, current.
---@param lines string[]
---@param name? string
---@return integer bufnr
local function open_buffer(lines, name)
  vim.cmd("enew!")
  local bufnr = vim.api.nvim_get_current_buf()
  if name then
    vim.api.nvim_buf_set_name(bufnr, name)
  end
  vim.api.nvim_buf_set_lines(bufnr, 0, -1, false, lines)
  return bufnr
end

test("unlinked vault rows: ctrl-w wraps every selected mention, <CR> opens its line", function()
  local ui = require("andrew.vault.unlinked.ui")
  local a_path, b_path = tmp_vault .. "/a.md", tmp_vault .. "/b.md"
  vim.fn.writefile({ "# A", "", "I met Alpha today." }, a_path)
  vim.fn.writefile({ "# B", "Alpha again", "and alpha" }, b_path)
  local results = {
    { file = b_path, line = 3, col = 5, text = "and alpha", match = "Alpha" },
    { file = a_path, line = 3, col = 7, text = "I met Alpha today.", match = "Alpha" },
    { file = b_path, line = 2, col = 1, text = "Alpha again", match = "Alpha" },
  }
  local entries, entry_map = ui.build_vault_entries(results)
  ui.open_vault_picker(entries, entry_map, { label = "Unlinked", started = vim.uv.hrtime(), multi = true })

  run_action("ctrl-w", { row_at(a_path, 3), row_at(b_path, 3) })
  assert_eq(vim.fn.readfile(a_path)[3], "I met [[Alpha]] today.", "a.md mention wrapped")
  assert_eq(vim.fn.readfile(b_path)[3], "and [[alpha]]", "b.md line 3 mention wrapped")
  assert_eq(vim.fn.readfile(b_path)[2], "Alpha again", "unselected mention untouched")

  run_action("default", { row_at(b_path, 3) })
  assert_eq(vim.api.nvim_buf_get_name(0), b_path, "<CR> opens the row's file")
  assert_deep_eq(vim.api.nvim_win_get_cursor(0), { 3, 4 }, "<CR> lands on the mention")
end)

test("unlinked buffer rows: ctrl-w wraps every selected match", function()
  local ui = require("andrew.vault.unlinked.ui")
  local bufnr = open_buffer({ "Alpha and Beta", "more Beta" })
  local matches = {
    { row = 0, start_col = 0, end_col = 5, text = "Alpha" },
    { row = 0, start_col = 10, end_col = 14, text = "Beta" },
    { row = 1, start_col = 5, end_col = 9, text = "Beta" },
  }
  ui.open_buffer_picker(bufnr, matches, vim.uv.hrtime())

  run_action("ctrl-w", { 1, 3 })
  assert_deep_eq(vim.api.nvim_buf_get_lines(bufnr, 0, -1, false), { "[[Alpha]] and Beta", "more [[Beta]]" },
    "exactly the selected matches are wrapped")
end)

test("unlinked buffer picker: the header lists exactly the keys it binds", function()
  local ui = require("andrew.vault.unlinked.ui")
  local bufnr = open_buffer({ "Alpha" })
  ui.open_buffer_picker(bufnr, { { row = 0, start_col = 0, end_col = 5, text = "Alpha" } }, vim.uv.hrtime())

  local opts = captured.opts or {}
  local keys = vim.tbl_keys(opts.actions or {}) ---@type string[]
  table.sort(keys)
  assert_deep_eq(keys, { "ctrl-a", "ctrl-s", "ctrl-t", "ctrl-v", "ctrl-w", "default" }, "bound keys")
  assert_eq(rows.strip(opts.header or ""),
    "⏎ jump  ^w link  ^a link all\n^s split  ^v vsplit  ^t tab  ⇥ select",
    "header: Enter, own keys, destructive last; then the standard keys and multi-select")
end)

test("outline rows jump to their heading and parse as this buffer at that line", function()
  local outline = require("andrew.vault.outline")
  local name = tmp_vault .. "/outline.md"
  open_buffer({ "# Top", "text", "## Meeting 10:30: notes [2]", "", "### Deep" }, name)
  vim.bo.filetype = "markdown"
  outline.outline()

  assert_eq(#captured_rows(), 3, "one row per heading")
  for index, line in ipairs({ 1, 3, 5 }) do
    local entry = fzf_path.entry_to_file(captured_rows()[index], captured.opts)
    assert_eq(entry.path, name, "row " .. index .. " previews this buffer")
    assert_eq(entry.line, line, "row " .. index .. " previews its heading's line")
  end

  vim.api.nvim_win_set_cursor(0, { 1, 0 })
  run_action("default", { 2 })
  assert_eq(vim.api.nvim_win_get_cursor(0)[1], 3, "<CR> jumps to the heading")
end)

test("footnote rows jump to the definition line", function()
  local footnotes = require("andrew.vault.footnotes")
  open_buffer({ "Text[^1] and[^note].", "", "[^1]: first", "[^note]: second" }, tmp_vault .. "/footnotes.md")
  vim.bo.filetype = "markdown"
  footnotes.list()

  run_action("default", { 2 })
  assert_eq(vim.api.nvim_win_get_cursor(0)[1], 4, "<CR> on [^note] jumps to its definition")
  run_action("default", { 1 })
  assert_eq(vim.api.nvim_win_get_cursor(0)[1], 3, "<CR> on [^1] jumps to its definition")
end)

test("footnote rows: ctrl-v shows this buffer in a vertical split at the row's line", function()
  local footnotes = require("andrew.vault.footnotes")
  vim.cmd("silent! only")
  local bufnr = open_buffer({ "Text[^1] and[^note].", "", "[^1]: first", "[^note]: second" },
    tmp_vault .. "/footnotes_split.md")
  vim.bo.filetype = "markdown"
  local original_window = vim.api.nvim_get_current_win()
  vim.api.nvim_win_set_cursor(0, { 1, 0 })
  footnotes.list()

  run_action("ctrl-v", { 2 })
  assert_eq(vim.fn.winlayout()[1], "row", "the windows sit side by side")
  assert_eq(#vim.api.nvim_tabpage_list_wins(0), 2, "one window was added")
  assert_true(vim.api.nvim_get_current_win() ~= original_window, "the cursor is in the new window")
  assert_eq(vim.api.nvim_get_current_buf(), bufnr, "the new window shows this buffer")
  assert_eq(vim.api.nvim_win_get_cursor(0)[1], 4, "at the definition of [^note]")
  assert_eq(vim.api.nvim_win_get_cursor(original_window)[1], 1, "the original window stays put")
  vim.cmd("silent! only")
end)

test("buffer link-check rows jump to the broken link's line", function()
  local linkcheck = require("andrew.vault.linkcheck")
  open_buffer({ "fine", "see [[nope]]", "", "and [[gone]]" }, tmp_vault .. "/links.md")
  linkcheck.check_buffer()

  assert_eq(#captured_rows(), 2, "one row per broken link")
  run_action("default", { 2 })
  assert_eq(vim.api.nvim_win_get_cursor(0)[1], 4, "<CR> on the second row jumps to line 4")
end)

test("preset rows load and delete the preset they show", function()
  local presets = require("andrew.vault.graph_filter.presets")
  local default_state = require("andrew.vault.graph_filter").default_state
  local alpha, beta = default_state(), default_state()
  alpha.depth, beta.depth = 1, 2
  presets.save_preset("alpha", alpha)
  presets.save_preset("beta", beta)
  local state_ref = {} ---@type { state?: GraphFilterState }
  local applied = 0
  presets.open_preset_picker(state_ref, default_state, function()
    applied = applied + 1
  end)

  run_action("default", { 2 })
  assert_eq(applied, 1, "on_apply ran")
  assert_eq(state_ref.state and state_ref.state.depth, 2, "row 2 loads preset beta")
  run_action("ctrl-x", { 1 })
  assert_deep_eq(presets.list_presets(), { "beta" }, "ctrl-x on row 1 deletes preset alpha")
end)

test("sub-filter rows return the items they show", function()
  local sub_filters = require("andrew.vault.graph_filter.sub_filters")
  local note_types = require("andrew.vault.config").note_types
  local state = require("andrew.vault.graph_filter").default_state()
  local done = false
  sub_filters.open_sub_filter(3, state, function() done = true end)

  run_action("default", { 1, 3 })
  assert_true(done, "on_done ran")
  assert_deep_eq(state.note_types, { note_types[1], note_types[3] }, "rows 1 and 3 select their note types")
end)

vim.fn.delete(tmp_vault, "rf")

_H.finish()
