-- Spec for scan.document: a buffer's scan kept current edit by edit.
--
-- WHAT IT PINS
--
-- A document rescans only the lines an edit touched, and past them only while
-- the carry a line leaves (a `call &`, a COMMON block or entity list broken by
-- `&`, a string literal continued onto the next line) differs from the one
-- the next line was scanned with. Its answer must be exactly scan_lines over
-- the buffer's text, whatever the edits were.
--
--   * "random edits" drives line inserts, deletions, replacements, in-line
--     typing, newline splits, joins and source-form flips at random, several
--     between reads, against a vocabulary full of continuations, and compares
--     every read with a full scan: records (with their lnum), masked lines
--     and the name counts. It fails if a carry is dropped across a range
--     boundary, if a shift leaves a stale slot, or if a merge of two dirty
--     ranges loses one. The seed is printed; FORTRAN_SCAN_SEED replays one.
--   * "an edit that opens a literal ..." fails if the masker reads each line
--     alone: the continuation's text inside the literal is then code, and
--     its names are recorded as references.
--   * "an edit rescans a few lines" fails if the document falls back to a
--     full rescan per edit, the cost it exists to remove.
--   * "a sliced build ..." fails if scan.document_start builds whole, stops
--     between requests, loses an edit made while it paused, or keeps
--     running after the buffer is wiped.
--
-- Run with: nvim --headless -u NONE -l tests/fortran_scan_document_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_true, assert_deep_eq = _H.test, _H.assert_true, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local scan = require("andrew.fortran.scan")

-- Lines chosen to open, continue and close every carried statement, in both
-- source forms, plus the text that only looks like one (a comment or string
-- ending in `&`).
local VOCAB = {
  "      common /blk/ alpha, &",
  "     & beta, gamma",
  "      common // x, y &",
  "      common / sp / u, &",
  "      common /bta, gamma",
  "      call &",
  "      call foo(a, &",
  "        b)",
  "      bar(1) = baz(2)",
  "      integer :: n, &",
  "        m, k",
  "      real*8 d(3), &",
  "      subroutine s(a, &",
  "        c)",
  "      parameter (p = 1, &",
  "        q = 2)",
  "      dimension e(2) ; f = 1",
  "      end",
  "      end subroutine s",
  "      module mm",
  "      type :: t",
  "c comment &",
  "! comment &",
  "      x = 'str &",
  "     1d,e)f', y(1)",
  "    &d,e)f' // z(2)",
  "&",
  "      & z",
  "",
}

--- math.random's two-bound form.
---@alias FortranScanSpecRand fun(m: integer, n: integer): integer

-- Text typed into a line: identifiers, separators and the continuation marker.
local TYPED = { "&", "x", ", ", "call ", "(", ")", "::", "\n", "!", "'", " common /c/ w" }

---@param rand FortranScanSpecRand
---@param count integer
---@return string[]
local function random_lines(rand, count)
  local out = {} ---@type string[]
  for i = 1, count do
    out[i] = VOCAB[rand(1, #VOCAB)]
  end
  return out
end

--- A random (row, col) position in `buf`, 0-based.
---@param rand FortranScanSpecRand
---@param buf integer
---@return integer row, integer col
local function random_pos(rand, buf)
  local row = rand(0, vim.api.nvim_buf_line_count(buf) - 1)
  local text = vim.api.nvim_buf_get_lines(buf, row, row + 1, true)[1]
  return row, rand(0, #text)
end

---@type (fun(rand: FortranScanSpecRand, buf: integer))[]
local EDITS = {
  -- Insert lines.
  function(rand, buf)
    local at = rand(0, vim.api.nvim_buf_line_count(buf))
    vim.api.nvim_buf_set_lines(buf, at, at, true, random_lines(rand, rand(1, 4)))
  end,
  -- Delete lines.
  function(rand, buf)
    local n = vim.api.nvim_buf_line_count(buf)
    local first = rand(0, n - 1)
    vim.api.nvim_buf_set_lines(buf, first, math.min(n, first + rand(1, 3)), true, {})
  end,
  -- Replace lines.
  function(rand, buf)
    local n = vim.api.nvim_buf_line_count(buf)
    local first = rand(0, n - 1)
    vim.api.nvim_buf_set_lines(
      buf,
      first,
      math.min(n, first + rand(1, 3)),
      true,
      random_lines(rand, rand(0, 3))
    )
  end,
  -- Type into a line (a "\n" splits it).
  function(rand, buf)
    local row, col = random_pos(rand, buf)
    vim.api.nvim_buf_set_text(buf, row, col, row, col, vim.split(TYPED[rand(1, #TYPED)], "\n"))
  end,
  -- Delete a span, joining lines when it crosses one.
  function(rand, buf)
    local row, col = random_pos(rand, buf)
    local erow = math.min(vim.api.nvim_buf_line_count(buf) - 1, row + rand(0, 1))
    local etext = vim.api.nvim_buf_get_lines(buf, erow, erow + 1, true)[1]
    local ecol = erow == row and rand(col, #etext) or rand(0, #etext)
    vim.api.nvim_buf_set_text(buf, row, col, erow, ecol, {})
  end,
  -- Flip the source form: every line masks differently.
  function(_, buf)
    vim.b[buf].fortran_fixed_source = vim.b[buf].fortran_fixed_source == 1 and 0 or 1
  end,
}

--- Defined and declared names with their counts, from a full scan.
---@param full FortranScan
---@return table<string, integer>
local function count_names(full)
  local names = {} ---@type table<string, integer>
  for _, list in ipairs({ full.defs, full.decls }) do
    for _, rec in ipairs(list) do
      names[rec.lname] = (names[rec.lname] or 0) + 1
    end
  end
  return names
end

---@param buf integer
---@param label string
local function assert_matches_full_scan(buf, label)
  local doc = scan.document(buf)
  local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, true)
  local want = scan.scan_lines(lines, { fixed = scan.is_fixed(buf) })
  local got = doc:window(1, doc.n)
  for _, key in ipairs({ "defs", "calls", "refs", "decls", "masked" }) do
    assert_deep_eq(got[key], want[key], label .. " " .. key .. ":")
  end
  assert_deep_eq(doc.names, count_names(want), label .. " names:")
end

test("random edits leave the document equal to a full scan", function()
  local seed = tonumber(os.getenv("FORTRAN_SCAN_SEED")) or os.time()
  print(("  seed %d (FORTRAN_SCAN_SEED=%d replays it)"):format(seed, seed))
  math.randomseed(seed)
  local rand = math.random
  for round = 1, 40 do
    local buf = vim.api.nvim_create_buf(false, true)
    vim.api.nvim_buf_set_lines(buf, 0, -1, true, random_lines(rand, rand(1, 30)))
    assert_matches_full_scan(buf, ("round %d open"):format(round))
    for step = 1, 60 do
      for _ = 1, rand(1, 4) do
        EDITS[rand(1, #EDITS)](rand, buf)
      end
      assert_matches_full_scan(buf, ("round %d step %d"):format(round, step))
    end
    vim.api.nvim_buf_delete(buf, { force = true })
  end
end)

test("an edit that opens a literal carries it onto the lines it continues", function()
  local buf = vim.api.nvim_create_buf(false, true)
  vim.b[buf].fortran_fixed_source = 0
  vim.api.nvim_buf_set_lines(buf, 0, -1, true, { "x = 'a' // &", "  & y(1)", "z = w(2)" })
  scan.document(buf)
  vim.api.nvim_buf_set_text(buf, 0, 6, 0, 10, {})
  local doc = scan.document(buf)
  assert_deep_eq(doc.masked[2], (" "):rep(8), "the continuation is inside the literal:")
  assert_deep_eq(doc:line(2).refs, {}, "no reference is read out of the literal:")
  assert_deep_eq(doc.masked[3], "z = w(2)", "the next statement is code again:")
  assert_matches_full_scan(buf, "after opening the literal")
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test("an edit rescans a few lines, not the buffer", function()
  local buf = vim.api.nvim_create_buf(false, true)
  local lines = {} ---@type string[]
  for i = 1, 10000 do
    lines[i] = VOCAB[(i % #VOCAB) + 1]
  end
  vim.api.nvim_buf_set_lines(buf, 0, -1, true, lines)
  scan.document(buf)

  local mask, masked = scan.mask_carried, 0
  ---@param line string
  ---@param fixed boolean|nil
  ---@param quote string|nil
  ---@return string, string|nil
  scan.mask_carried = function(line, fixed, quote) ---@diagnostic disable-line: duplicate-set-field
    masked = masked + 1
    return mask(line, fixed, quote)
  end
  local ok, err = pcall(function()
    vim.api.nvim_buf_set_text(buf, 5000, 0, 5000, 0, { "x" })
    vim.api.nvim_buf_set_lines(buf, 7000, 7000, true, { "      integer :: q" })
    scan.document(buf)
  end)
  scan.mask_carried = mask
  assert_true(ok, err)
  assert_true(masked > 0 and masked < 50, ("two edits rescanned %d lines:"):format(masked))
  assert_matches_full_scan(buf, "after the counted edits")
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test("a sliced build, edited while it pauses, equals the synchronous build", function()
  local seed = tonumber(os.getenv("FORTRAN_SCAN_SEED")) or os.time()
  math.randomseed(seed)
  local rand = math.random
  local mask, masked = scan.mask_carried, 0
  ---@param line string
  ---@param fixed boolean|nil
  ---@param quote string|nil
  ---@return string, string|nil
  scan.mask_carried = function(line, fixed, quote) ---@diagnostic disable-line: duplicate-set-field
    masked = masked + 1
    return mask(line, fixed, quote)
  end
  local ok, err = pcall(function()
    for round = 1, 2 do
      local buf = vim.api.nvim_create_buf(false, true)
      vim.api.nvim_buf_set_lines(buf, 0, -1, true, random_lines(rand, 20000))
      masked = 0
      scan.document_start(buf)
      local first = masked
      assert_true(first > 0 and first < 20000, ("the first slice scanned %d lines:"):format(first))
      vim.wait(30)
      assert_true(masked > first, "the build goes on between requests:")
      if round == 1 then
        for _ = 1, 20 do
          EDITS[rand(1, #EDITS)](rand, buf)
        end
        -- The request finishes the rest now and applies the edits.
        assert_matches_full_scan(buf, ("seed %d, sliced"):format(seed))
        vim.api.nvim_buf_delete(buf, { force = true })
      else
        -- Wiping the buffer stops the build.
        vim.api.nvim_buf_delete(buf, { force = true })
        local stopped = masked
        vim.wait(30)
        assert_true(masked == stopped, "a slice ran after the buffer was wiped:")
      end
    end
  end)
  scan.mask_carried = mask
  assert_true(ok, err)
end)

_H.finish()
