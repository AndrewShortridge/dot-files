-- Spec for lua/andrew/vault/picker_header.lua, the two-line key header of the
-- vault's pickers.
--
-- WHAT THIS IS GUARDING
--   1. The header lists exactly the keys the actions table binds: Enter first
--      with what it does, the picker's own keys, destructive ones last; the
--      standard keys, preview paging and multi-select on line 2.
--   2. An action nobody labelled raises instead of showing a key with no
--      meaning, and `header = false` hides a key.
--   3. For fzf-lua's built-in grep the header shows fzf-lua's own default keys
--      (the ones that really work there), not just the call's.
--   4. apply() replaces fzf-lua's own header, refuses a stray `--header`, and
--      leaves the caller's table alone.
--   5. Float hint lines carry the same notation, and their highlight ranges
--      cover the text exactly.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_header_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))
require("fzf-lua").setup({})

local header = require("andrew.vault.picker_header")
local rows = require("andrew.vault.picker_rows")
local fzf_actions = require("fzf-lua.actions")

print("\n=== Vault picker header ===\n")

---@param opts table
---@param spec? VaultPickerHeaderSpec
---@return string[]
local function header_lines(opts, spec)
  return vim.split(rows.strip(header.text(opts, spec)), "\n", { plain = true })
end

local function wrap_selection() end
local function wrap_everything() end
local function delete_preset() end

test("the header lists the bound keys in two lines", function()
  local lines = header_lines({
    previewer = "builtin",
    fzf_opts = { ["--multi"] = true },
    actions = {
      ["ctrl-a"] = header.action(wrap_everything, "link all", { destructive = true }),
      ["default"] = fzf_actions.file_edit,
      ["ctrl-v"] = fzf_actions.file_vsplit,
      ["ctrl-w"] = header.action(wrap_selection, "link"),
      ["ctrl-s"] = fzf_actions.file_split,
      ["ctrl-t"] = fzf_actions.file_tabedit,
    },
  }, { note = "3 hits" })
  assert_eq(lines[1], "⏎ open  ^w link  ^a link all  ·  3 hits")
  assert_eq(lines[2], "^s split  ^v vsplit  ^t tab  ^d/^u preview  ⇥ select")
  assert_eq(#lines, 2)
end)

test("a non-file picker without preview has one line; --no-multi wins", function()
  local lines = header_lines({
    winopts = { preview = { hidden = "hidden" } },
    previewer = "builtin",
    fzf_opts = { ["--multi"] = true, ["--no-multi"] = true },
    actions = { ["default"] = header.action(wrap_selection, "run") },
  })
  assert_eq(lines[1], "⏎ run")
  assert_eq(#lines, 1)
end)

test("an unlabelled action raises; header = false hides a key", function()
  local ok, err = pcall(header.text, { actions = { ["ctrl-x"] = delete_preset } })
  assert_true(not ok and tostring(err):find("ctrl%-x") ~= nil, "unlabelled action must raise naming its key")
  local lines = header_lines({
    actions = { ["default"] = fzf_actions.file_edit, ["ctrl-x"] = { fn = delete_preset, header = false } },
  })
  assert_eq(lines[1], "⏎ open")
end)

test("built-in grep shows fzf-lua's own default keys", function()
  local lines = header_lines({ actions = {} }, { builtin = "grep" })
  assert_eq(lines[1], "⏎ open  ^g fuzzy/regex")
  assert_eq(lines[2], "^s split  ^v vsplit  ^t tab  M-q quickfix  M-Q loclist  ^d/^u preview  ⇥ select")
end)

test("apply sets fzf-lua's header, refuses a stray --header, copies", function()
  local opts = { actions = { ["default"] = fzf_actions.file_edit }, fzf_opts = { ["--no-sort"] = "" } }
  local applied = header.apply(opts)
  assert_eq(rows.strip(applied.header), "⏎ open")
  assert_eq(opts.header, nil, "the caller's table must not be modified")
  assert_eq(applied.fzf_opts["--no-sort"], "")
  local ok = pcall(header.apply, { actions = {}, fzf_opts = { ["--header"] = "old" } })
  assert_true(not ok, "a --header left in fzf_opts must raise")
end)

test("float hint lines: same notation, ranges cover the text", function()
  local first, second = header.float_lines({
    { key = "q", label = "close", secondary = true },
    { key = "<CR>", label = "jump" },
    { key = "m", label = "next state" },
    { key = "<C-x>", label = "drop", destructive = true },
  }, "3 overdue")
  local text, highlights = header.chunks_to_line(first)
  assert_eq(text, "⏎ jump  m next state  ^x drop  ·  3 overdue")
  local covered = ""
  for _, range in ipairs(highlights) do
    covered = covered .. text:sub(range[1] + 1, range[2])
  end
  assert_eq(covered, text, "highlight ranges must tile the line")
  assert_eq((header.chunks_to_line(second)), "q close")
  assert_eq(header.key_notation("ctrl-/"), "^/")
  assert_eq(header.key_notation("<M-j>"), "M-j")
  assert_eq(header.key_notation("alt-Q"), "M-Q")
end)

_H.finish()
