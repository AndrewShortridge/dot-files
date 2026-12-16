-- Spec for lua/andrew/vault/picker_rows.lua, the row grammar of the vault's
-- fzf-lua pickers.
--
-- WHAT THIS IS GUARDING
--   1. Every glyph is a Plane-15 codepoint (a BMP private-use glyph is stripped
--      when some tools write a file, leaving an empty column) and is present in
--      the installed Nerd Font.
--   2. A file_row() opens the right file at the right line through fzf-lua's
--      OWN parser (path.entry_to_file), with glyphs, badges and colour in it:
--      the file actions and the builtin previewer both read rows that way.
--   3. A keyed() row gives its key back after colour and display text, and
--      keyed_fzf_opts() hides the key field.
--   4. Alignment is by display width: glyphs and ANSI colour do not skew
--      columns(), pad() or truncate().
--   5. paint() follows the colour scheme: after a ColorScheme event a row is
--      painted with the new colour, not the cached one.
--
-- Run with: nvim --headless -u NONE -l tests/vault_picker_rows_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

local config_dir = vim.fn.fnamemodify(debug.getinfo(1, "S").source:gsub("^@", ""), ":p:h:h")
package.path = config_dir .. "/lua/?.lua;" .. config_dir .. "/lua/?/init.lua;" .. package.path
vim.opt.runtimepath:prepend(vim.fn.expand("~/.local/share/nvim/lazy/fzf-lua"))

local rows = require("andrew.vault.picker_rows")
local font_path = vim.fn.expand("~/.local/share/fonts/JetBrainsMonoNerdFont-Regular.ttf")

print("\n=== Vault picker rows ===\n")

---@return table<string, string>  "TABLE.key" -> glyph, for every glyph table
local function all_glyphs()
  local glyphs = {} ---@type table<string, string>
  for name, glyph in pairs(rows.ICONS) do
    glyphs["ICONS." .. name] = glyph
  end
  for level, glyph in ipairs(rows.HEADING_ICONS) do
    glyphs["HEADING_ICONS." .. level] = glyph
  end
  for mark, glyph in pairs(rows.TASK_ICONS) do
    glyphs["TASK_ICONS[" .. mark .. "]"] = glyph
  end
  for category, glyph in pairs(rows.CATEGORY_ICONS) do
    glyphs["CATEGORY_ICONS." .. category] = glyph
  end
  return glyphs
end

test("every glyph is one Plane-15 codepoint present in the installed font", function()
  local bad = {} ---@type string[]
  local wanted = {} ---@type string[]
  for name, glyph in pairs(all_glyphs()) do
    local codepoint = vim.fn.char2nr(glyph)
    if vim.fn.strchars(glyph) ~= 1 or codepoint < 0xF0000 then
      bad[#bad + 1] = string.format("%s(U+%05X)", name, codepoint)
    end
    wanted[#wanted + 1] = tostring(codepoint)
  end
  table.sort(bad)
  assert_eq(table.concat(bad, ", "), "", "glyphs must be single Plane-15 codepoints")

  assert_true(vim.fn.filereadable(font_path) == 1, "font not found at " .. font_path)
  local script = table.concat({
    "import sys",
    "from fontTools.ttLib import TTFont",
    "f = TTFont(sys.argv[1], fontNumber=0, lazy=True)",
    "cmap = set()",
    "for t in f['cmap'].tables: cmap |= set(t.cmap.keys())",
    "missing = [c for c in (int(x) for x in sys.argv[2].split(',')) if c not in cmap]",
    "print(','.join('U+%05X' % c for c in sorted(set(missing))))",
  }, "\n")
  local out = vim.fn.system({ "python3", "-c", script, font_path, table.concat(wanted, ",") })
  assert_eq(vim.v.shell_error, 0, "cmap check failed to run: " .. tostring(out))
  assert_eq(vim.trim(out), "", "glyphs missing from the installed font")
end)

test("file rows open the right file and line through fzf-lua's own parser", function()
  vim.api.nvim_set_hl(0, "Special", { fg = "#ff0000", bold = true })
  vim.api.nvim_set_hl(0, "Comment", { fg = "#00ff00" })
  local entry_to_file = require("fzf-lua.path").entry_to_file
  local cwd = "/vault"

  ---@type { row: VaultPickerFileRow, path: string, line: integer?, col: integer? }[]
  local cases = {
    { row = { icon = rows.ICONS.note, path = "Projects/Alpha/Dashboard.md" }, path = "/vault/Projects/Alpha/Dashboard.md" },
    {
      row = {
        icon = rows.TASK_ICONS["x"],
        icon_role = "ok",
        badges = { rows.paint("warn", "[3d]"), rows.paint("muted", "P1 2026-01-02:") },
        path = "Log/2026-01-02.md",
        line = 42,
        col = 7,
        text = "- [x] ship it: done 12:30",
        text_role = "muted",
      },
      path = "/vault/Log/2026-01-02.md",
      line = 42,
      col = 7,
    },
    { row = { icon = rows.ICONS.mention, path = "a b/c.md", text = "plain text" }, path = "/vault/a b/c.md", line = 1, col = 1 },
    { row = { icon = rows.ICONS.pin, path = "/elsewhere/x.md" }, path = "/elsewhere/x.md" },
  }
  for index, case in ipairs(cases) do
    local parsed = entry_to_file(rows.file_row(case.row), { cwd = cwd })
    assert_eq(parsed.path, case.path, "case " .. index .. " path")
    assert_eq(parsed.line, case.line or 0, "case " .. index .. " line")
    assert_eq(parsed.col, case.col or 0, "case " .. index .. " col")
  end
end)

test("keyed rows give their key back and the fzf options hide it", function()
  vim.api.nvim_set_hl(0, "Special", { fg = "#ff0000" })
  local line = rows.keyed(17, rows.paint("accent", rows.ICONS.command) .. " Open\tthing: 3:4:")
  assert_eq(rows.key_of(line), "17")
  assert_eq(rows.key_of(nil), nil)
  local options = rows.keyed_fzf_opts({ ["--no-multi"] = true, ["--with-nth"] = "1.." })
  assert_eq(options["--delimiter"], "\t")
  assert_eq(options["--with-nth"], "2..")
  assert_eq(options["--no-multi"], true)
end)

test("alignment is by display width, blind to glyphs and colour", function()
  vim.api.nvim_set_hl(0, "Special", { fg = "#ff0000" })
  local lines = rows.columns({
    { { rows.ICONS.search .. " Search", "accent" }, "Find", { "<leader>vfs", "keymap" } },
    { { rows.ICONS.tag .. " Tags", "accent" }, "Browse every tag", { "<leader>vft", "keymap" } },
  })
  local first = rows.strip(lines[1])
  local second = rows.strip(lines[2])
  assert_eq(
    vim.fn.strdisplaywidth(first:match("^(.-)<leader>")),
    vim.fn.strdisplaywidth(second:match("^(.-)<leader>")),
    "the third column starts at the same display column"
  )
  assert_eq(rows.width(rows.pad(rows.paint("accent", rows.ICONS.tag .. " é"), 10)), 10)
  assert_eq(rows.width(rows.pad_left("7", 3)), 3)
  assert_eq(rows.truncate("abcdefghij", 5), "abcd…")
  assert_eq(rows.truncate("ééééé", 5), "ééééé")
  assert_eq(rows.width(rows.truncate("日本語のテキスト", 7)), 7)
end)

test("paint follows the colour scheme after a ColorScheme event", function()
  vim.api.nvim_set_hl(0, "DiagnosticError", { fg = "#112233" })
  assert_eq(rows.paint("error", "x"), "\27[38;2;17;34;51mx\27[0m")
  vim.api.nvim_set_hl(0, "DiagnosticError", { fg = "#445566", bold = true })
  vim.api.nvim_exec_autocmds("ColorScheme", {})
  assert_eq(rows.paint("error", "x"), "\27[1;38;2;68;85;102mx\27[0m")
  vim.api.nvim_set_hl(0, "VaultNoSuchGroupForTest", {})
  vim.api.nvim_exec_autocmds("ColorScheme", {})
  assert_eq(rows.paint("VaultNoSuchGroupForTest", "plain"), "plain", "a group without colour paints nothing")
end)

_H.finish()
