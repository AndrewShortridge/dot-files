-- Behavioral unit tests for pure vault modules:
--   andrew.vault.inline_fields         (parse_line, classify_value, value_highlight)
--   andrew.vault.callout_utils         (parse_header, scan_blocks)
--   andrew.vault.block_patterns        (match_id, extract_*, id_set_*)
-- Run with: nvim --headless -u NONE -l tests/behavioral_upgrades_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_nil = _H.test, _H.assert_eq, _H.assert_nil

--- Deep structural equality for plain tables / scalars (spec-local variant).
---@param a any
---@param b any
---@return boolean
local function deep_equal(a, b)
  if type(a) ~= type(b) then return false end
  if type(a) ~= "table" then return a == b end
  for k, v in pairs(a) do
    if not deep_equal(v, b[k]) then return false end
  end
  for k, _ in pairs(b) do
    if a[k] == nil then return false end
  end
  return true
end

---@param got any
---@param expected any
---@param msg? string
local function assert_deep_eq(got, expected, msg)
  if not deep_equal(got, expected) then
    error((msg or "") .. " expected: " .. vim.inspect(expected) .. ", got: " .. vim.inspect(got))
  end
end

-- ============================================================================
-- Load modules under test
-- ============================================================================
package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path
local inf = require("andrew.vault.inline_fields")
local callout = require("andrew.vault.callout_utils")
local bp = require("andrew.vault.block_patterns")

print("\n=== Behavioral Upgrade Tests ===\n")

-- ============================================================================
-- 1. inline_fields.parse_line
-- ============================================================================
print("\n--- inline_fields.parse_line ---")

test("bracket field positions in '[key:: value]'", function()
  local fields = inf.parse_line("here is [key:: value] text", 0)
  assert_eq(#fields, 1)
  local f = fields[1]
  assert_eq(f.key, "key")
  assert_eq(f.value, "value")
  assert_eq(f.syntax, "bracket")
  assert_eq(f.row, 0)
  assert_eq(f.col_start, 8)
  assert_eq(f.col_end, 21)
  assert_eq(f.col_key_start, 9)
  assert_eq(f.col_key_end, 12)
  assert_eq(f.col_val_start, 15)
  assert_eq(f.col_val_end, 20)
end)

test("paren field positions in '(status:: done)'", function()
  local fields = inf.parse_line("paren (status:: done) here", 0)
  assert_eq(#fields, 1)
  local f = fields[1]
  assert_eq(f.key, "status")
  assert_eq(f.value, "done")
  assert_eq(f.syntax, "paren")
  assert_eq(f.col_start, 6)
  assert_eq(f.col_end, 21)
  assert_eq(f.col_key_start, 7)
  assert_eq(f.col_key_end, 13)
  assert_eq(f.col_val_start, 16)
  assert_eq(f.col_val_end, 20)
end)

test("standalone field on bare line", function()
  local fields = inf.parse_line("priority:: high", 0)
  assert_eq(#fields, 1)
  local f = fields[1]
  assert_eq(f.key, "priority")
  assert_eq(f.value, "high")
  assert_eq(f.syntax, "standalone")
  assert_eq(f.col_start, 0)
  assert_eq(f.col_end, 15)
  assert_eq(f.col_key_start, 0)
  assert_eq(f.col_key_end, 8)
  assert_eq(f.col_val_start, 11)
  assert_eq(f.col_val_end, 15)
end)

test("standalone field after list marker", function()
  local fields = inf.parse_line("- author:: Jane Doe", 0)
  assert_eq(#fields, 1)
  local f = fields[1]
  assert_eq(f.key, "author")
  assert_eq(f.value, "Jane Doe")
  assert_eq(f.syntax, "standalone")
  assert_eq(f.col_start, 2)
  assert_eq(f.col_key_start, 2)
  assert_eq(f.col_key_end, 8)
  assert_eq(f.col_val_start, 11)
  assert_eq(f.col_val_end, 19)
  assert_eq(f.col_end, 19)
end)

test("skips wikilinks but finds following bracket field", function()
  local fields = inf.parse_line("a [[wikilink]] and [k:: v]", 0)
  assert_eq(#fields, 1)
  assert_eq(fields[1].key, "k")
  assert_eq(fields[1].value, "v")
  assert_eq(fields[1].syntax, "bracket")
  assert_eq(fields[1].col_start, 19)
end)

test("two bracket fields on one line", function()
  local fields = inf.parse_line("[x:: 1] [y:: 2]", 0)
  assert_eq(#fields, 2)
  assert_eq(fields[1].key, "x")
  assert_eq(fields[1].col_start, 0)
  assert_eq(fields[2].key, "y")
  assert_eq(fields[2].col_start, 8)
end)

test("skips markdown link, finds later field", function()
  local fields = inf.parse_line("see [text](http://url) and [a:: b]", 0)
  assert_eq(#fields, 1)
  assert_eq(fields[1].key, "a")
  assert_eq(fields[1].value, "b")
  assert_eq(fields[1].col_start, 27)
end)

test("skips footnote references", function()
  local fields = inf.parse_line("claim [^1] and [note:: ok]", 0)
  assert_eq(#fields, 1)
  assert_eq(fields[1].key, "note")
end)

test("no fields on plain line", function()
  assert_eq(#inf.parse_line("no fields here", 0), 0)
end)

test("https scheme is not a standalone field", function()
  assert_eq(#inf.parse_line("https:: not a field because scheme", 0), 0)
end)

test("https scheme is not a bracket field", function()
  assert_eq(#inf.parse_line("see [https:: //example.com] there", 0), 0)
end)

-- ============================================================================
-- 2. inline_fields.classify_value / value_highlight
-- ============================================================================
print("\n--- inline_fields classification ---")

test("classify_value all types", function()
  assert_eq(inf.classify_value(""), "empty")
  assert_eq(inf.classify_value("   "), "empty")
  assert_eq(inf.classify_value("true"), "boolean")
  assert_eq(inf.classify_value("false"), "boolean")
  assert_eq(inf.classify_value("2026-02-18"), "date")
  assert_eq(inf.classify_value("2026-02-18T10:30"), "date", "ISO prefix counts as date")
  assert_eq(inf.classify_value("42"), "number")
  assert_eq(inf.classify_value("3.14"), "number")
  assert_eq(inf.classify_value("[[Some Note]]"), "link")
  assert_eq(inf.classify_value("plain words"), "text")
end)

test("value_highlight maps types to groups", function()
  assert_eq(inf.value_highlight("number"), "VaultFieldValueNumber")
  assert_eq(inf.value_highlight("boolean"), "VaultFieldValueBool")
  assert_eq(inf.value_highlight("date"), "VaultFieldValueDate")
  assert_eq(inf.value_highlight("link"), "VaultFieldValueLink")
  assert_eq(inf.value_highlight("text"), "VaultFieldValue")
  assert_eq(inf.value_highlight("empty"), "VaultFieldValue")
  assert_eq(inf.value_highlight("bogus"), "VaultFieldValue", "unknown type falls back")
end)

-- ============================================================================
-- 3. callout_utils
-- ============================================================================
print("\n--- callout_utils ---")

test("parse_header with suffix and title", function()
  local ctype, suffix, title = callout.parse_header("> [!NOTE]- Title")
  assert_eq(ctype, "NOTE")
  assert_eq(suffix, "-")
  assert_eq(title, "Title")
end)

test("parse_header uppercases type, no suffix", function()
  local ctype, suffix, title = callout.parse_header("> [!info] x")
  assert_eq(ctype, "INFO")
  assert_nil(suffix)
  assert_eq(title, "x")
end)

test("parse_header '+' suffix with empty title", function()
  local ctype, suffix, title = callout.parse_header("> [!warning]+")
  assert_eq(ctype, "WARNING")
  assert_eq(suffix, "+")
  assert_eq(title, "")
end)

test("parse_header non-callout returns nil,nil,''", function()
  local ctype, suffix, title = callout.parse_header("plain text")
  assert_nil(ctype)
  assert_nil(suffix)
  assert_eq(title, "")
  local c2 = callout.parse_header("> regular quote")
  assert_nil(c2)
end)

test("scan_blocks finds two blocks with boundaries and content", function()
  local lines = {
    "intro",
    "> [!NOTE]- My Title",
    "> content one",
    "> content two",
    "after",
    "> [!TIP] Second",
    "> body",
  }
  local blocks = callout.scan_blocks(lines)
  assert_eq(#blocks, 2)

  local b1 = blocks[1]
  assert_eq(b1.start_line, 2)
  assert_eq(b1.end_line, 4)
  assert_eq(b1.ctype, "NOTE")
  assert_eq(b1.suffix, "-")
  assert_eq(b1.title, "My Title")
  assert_deep_eq(b1.content_lines, { "> content one", "> content two" })

  local b2 = blocks[2]
  assert_eq(b2.start_line, 6)
  assert_eq(b2.end_line, 7)
  assert_eq(b2.ctype, "TIP")
  assert_nil(b2.suffix)
  assert_eq(b2.title, "Second")
  assert_deep_eq(b2.content_lines, { "> body" })
end)

test("scan_blocks header with no body has end_line == start_line", function()
  local blocks = callout.scan_blocks({ "> [!NOTE] solo", "not quoted" })
  assert_eq(#blocks, 1)
  assert_eq(blocks[1].start_line, 1)
  assert_eq(blocks[1].end_line, 1)
  assert_deep_eq(blocks[1].content_lines, {})
end)

test("scan_blocks empty input returns empty list", function()
  assert_eq(#callout.scan_blocks({}), 0)
end)

-- ============================================================================
-- 4. block_patterns
-- ============================================================================
print("\n--- block_patterns ---")

test("match_id extracts id without caret", function()
  assert_eq(bp.match_id("some text ^blk-abc123"), "blk-abc123")
  assert_eq(bp.match_id("trailing space ^blk-x1  "), "blk-x1")
end)

test("match_id returns nil when no id", function()
  assert_nil(bp.match_id("no id here"))
  assert_nil(bp.match_id("caret ^ alone"))
end)

test("extract_from_lines: no dedup, 1-indexed lines, stripped text", function()
  local blocks = bp.extract_from_lines({ "a ^id1", "plain", "b ^id2", "c ^id1" })
  assert_eq(#blocks, 3, "duplicates are kept")
  assert_deep_eq(blocks[1], { id = "id1", text = "a", line = 1 })
  assert_deep_eq(blocks[2], { id = "id2", text = "b", line = 3 })
  assert_deep_eq(blocks[3], { id = "id1", text = "c", line = 4 })
end)

test("extract_from_content dedups by id (first wins)", function()
  local blocks = bp.extract_from_content("a ^id1\nb ^id2\nc ^id1")
  assert_eq(#blocks, 2)
  assert_deep_eq(blocks[1], { id = "id1", text = "a", line = 1 })
  assert_deep_eq(blocks[2], { id = "id2", text = "b", line = 2 })
end)

test("extract_from_content accepts pre-split lines", function()
  local blocks = bp.extract_from_content("ignored", { "x ^only-one" })
  assert_eq(#blocks, 1)
  assert_eq(blocks[1].id, "only-one")
  assert_eq(blocks[1].text, "x")
end)

test("id_set_from_lines builds existence set", function()
  local ids = bp.id_set_from_lines({ "a ^id1", "plain", "b ^id2", "c ^id1" })
  assert_deep_eq(ids, { id1 = true, id2 = true })
end)

test("id_set_from_content handles \\r\\n and \\r line endings", function()
  local crlf = bp.id_set_from_content("a ^id1\r\nb ^id2")
  assert_deep_eq(crlf, { id1 = true, id2 = true })
  local cr = bp.id_set_from_content("a ^id3\rb ^id4")
  assert_deep_eq(cr, { id3 = true, id4 = true })
end)

-- ============================================================================
-- Summary
-- ============================================================================
_H.finish({ style = "results", exit = "os" })
