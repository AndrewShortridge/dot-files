-- textDocument/semanticTokens for fortran-extras: the library colouring of
-- andrew.fortran.highlight, for an editor that is not Neovim.
--
-- Inside Neovim, highlight.lua paints MPI names, the OpenMP runtime and its
-- constants, and OpenMP directive and clause names with extmarks. Another
-- editor (Zed) has no extmarks, so the same spans go out as semantic tokens
-- and the editor's theme rules colour them. Both draw from highlight.spans,
-- so the two editors colour exactly the same names.
--
-- OPT-IN. andrew.fortran.lsp advertises the provider only when the client's
-- initializationOptions say `"semanticTokens": true`. Neovim never does (it
-- has the extmarks; tokens too would paint every name twice), nor does Helix.
--
-- POSITIONS. Token data is a flat list of relative integers, which the stdio
-- host's Position recoding cannot see into, so columns are counted here in the
-- encoding the editor negotiated (lsp.declare_encoding).
--
-- FRESHNESS. The tokens depend on the document text alone (the registry is
-- static), so the server never sends workspace/semanticTokens/refresh: Zed
-- 1.32 asks again by itself after every edit (editor.rs: Event::Edited ->
-- update_lsp_data -> refresh_semantic_tokens, 50 ms debounce, keyed on the
-- buffer version), always for the whole document (it offers no range).
--
-- COST. Spans are a function of one line's text and of the string literal
-- continued onto it from above (highlight.masked's `carry`), so they are
-- cached per (carry, line TEXT), and a request after an edit computes only
-- the lines the edit made.
-- On a generated 20k-line file (20000 tokens), in-process, best of 7: 55-60 ms
-- for the first answer (54-65 ms before continued literals were carried), 6-8
-- ms after a one-line edit (10-11 ms before), plus 3 ms to frame it
-- (lsp_stdio.encode).
-- The cache holds the last full pass only, so switching documents costs the
-- next answer a first-answer pass. tests/fortran_semantic_tokens_spec.lua
-- prints its own numbers.
local highlight = require("andrew.fortran.highlight")
local lsp = require("andrew.fortran.lsp")
local scan = require("andrew.fortran.scan")

local M = {}

--- The legend. Index = token type number on the wire.
M.LEGEND = {
  tokenTypes = { "fortranMpi", "fortranOpenmp" },
  tokenModifiers = {},
}

--- highlight.lua group -> token type number (0-based index into the legend).
---@type table<string, integer>
local TYPE_OF_GROUP = {
  FortranMPIKeyword = 0,
  FortranOMPKeyword = 1,
}

--- The semanticTokensProvider capability.
---@return table
function M.provider()
  return { legend = M.LEGEND, full = true, range = true }
end

-- ---------------------------------------------------------------------------
-- Per-line cache
-- ---------------------------------------------------------------------------

--- One line's tokens as flat byte-column triples: start, end, type, ...; in
--- `carry` the delimiter of a literal the line continues onto the next, and
--- `wide` when the line holds non-ASCII (its UTF-16 columns differ from its
--- bytes). Both are nil on almost every line, so they cost those nothing.
---@class fortran.semantic.Cells
---@field carry string|nil
---@field wide true|nil
---@field [integer] integer

--- Key -> cells. A key is the line text, prefixed with the delimiter of a
--- literal continued onto it and a newline (which no line holds) when there
--- is one: the same text inside and outside a continued literal colours
--- differently.
---@alias fortran.semantic.Generation table<string, fortran.semantic.Cells>

--- The last full pass, per source form (the same text masks differently in
--- fixed form). Bounded by construction: a full pass builds a new generation
--- from the old one and drops the old, so it holds only lines of the last
--- document asked for. A range pass reads it and leaves it alone: a
--- viewport's worth of lines must not evict the rest.
---@type table<boolean, fortran.semantic.Generation>
local cache = { [false] = {}, [true] = {} }

--- The cells of every line without a token or a continued literal, shared.
--- Never written to.
local NO_CELLS = {} ---@type fortran.semantic.Cells

--- The cells of one line.
---@param ctx fortran.highlight.Context its `out` is empty, and left empty
---@param raw string
---@param carry string|nil the literal continued onto `raw`
---@return fortran.semantic.Cells
local function compute(ctx, raw, carry)
  local out = ctx.out
  local next_carry = highlight.line_spans(ctx, 0, raw, carry, nil)
  if out[1] == nil then
    return next_carry and { carry = next_carry } or NO_CELLS
  end
  local cells = {} ---@type fortran.semantic.Cells
  cells.carry = next_carry
  -- Decided once per line text, here, rather than on every answer: a
  -- pattern find is not compiled by LuaJIT and cost the hot loop 1.5 ms per
  -- 20k-line answer.
  if raw:find("[\128-\255]") then
    cells.wide = true
  end
  for k = 1, #out do
    local s = out[k]
    cells[3 * k - 2] = s.start_col
    cells[3 * k - 1] = s.end_col
    cells[3 * k] = TYPE_OF_GROUP[s.group]
    out[k] = nil
  end
  return cells
end

-- ---------------------------------------------------------------------------
-- Encoding
-- ---------------------------------------------------------------------------

---@class fortran.semantic.Writer
---@field utf16 boolean the editor counts UTF-16 code units
---@field data integer[]
---@field n integer entries written
---@field line integer row of the last token
---@field start integer start column of the last token

--- `byte` of `text` counted in UTF-16 code units when `wide`.
---@param text string
---@param byte integer
---@param wide boolean|nil the line holds non-ASCII and the editor counts UTF-16
---@return integer
local function column(text, byte, wide)
  if not wide then
    return byte
  end
  return vim.str_utfindex(text, "utf-16", byte, false)
end

--- Append one line's tokens, relative-encoded.
---@param w fortran.semantic.Writer
---@param row integer
---@param raw string
---@param cells fortran.semantic.Cells
local function write_line(w, row, raw, cells)
  local wide = w.utf16 and cells.wide
  local data, n = w.data, w.n
  local prev_line, prev_start = w.line, row == w.line and w.start or 0
  for k = 1, #cells, 3 do
    local start_col = column(raw, cells[k], wide)
    data[n + 1] = row - prev_line
    data[n + 2] = start_col - prev_start
    data[n + 3] = column(raw, cells[k + 1], wide) - start_col
    data[n + 4] = cells[k + 2]
    data[n + 5] = 0
    n = n + 5
    prev_line, prev_start = row, start_col
  end
  w.n, w.line, w.start = n, prev_line, prev_start
end

-- ---------------------------------------------------------------------------
-- A pass
-- ---------------------------------------------------------------------------

---@class fortran.semantic.Pass
---@field cur fortran.semantic.Generation the generation this pass builds
---@field prev fortran.semantic.Generation the last full pass's
---@field ctx fortran.highlight.Context|nil nil: the registry names nothing
---@field w fortran.semantic.Writer
---@field first integer row of lines[1]

--- The cache key of `raw` with the literal `carry` continued onto it.
---@param raw string
---@param carry string|nil
---@return string
local function key_of(raw, carry)
  return carry and (carry .. "\n" .. raw) or raw
end

--- Write lines[i..] from the generations up to the first line neither holds.
--- Returns that line's index (#lines + 1: none) and the literal continued
--- onto it.
---
--- Lookups and writes only, the computing kept out in `run`: a first pass
--- computes every line, and with the computation inside this loop LuaJIT
--- stopped compiling it, which left every later pass slower (12.5 against
--- 10.5 ms per 20k-line answer after an edit).
---@param pass fortran.semantic.Pass
---@param lines string[]
---@param i integer
---@param carry string|nil
---@return integer
---@return string|nil
local function cached_run(pass, lines, i, carry)
  local cur, prev, w, row0 = pass.cur, pass.prev, pass.w, pass.first - 1
  for j = i, #lines do
    local raw = lines[j]
    local key = key_of(raw, carry)
    local cells = cur[key] or prev[key]
    if not cells then
      return j, carry
    end
    cur[key] = cells
    if cells[1] then
      write_line(w, row0 + j, raw, cells)
    end
    carry = cells.carry
  end
  return #lines + 1, carry
end

--- Write the tokens of every line of `lines`, through `pass.cur`: carried
--- over from `pass.prev` or computed. `carry` is the literal continued onto
--- lines[1].
---@param pass fortran.semantic.Pass
---@param lines string[]
---@param carry string|nil
local function run(pass, lines, carry)
  local ctx = pass.ctx
  local i = 1
  while true do
    i, carry = cached_run(pass, lines, i, carry)
    local raw = lines[i]
    if not raw then
      return
    end
    local cells = ctx and compute(ctx, raw, carry) or NO_CELLS
    pass.cur[key_of(raw, carry)] = cells
    if cells[1] then
      write_line(pass.w, pass.first + i - 1, raw, cells)
    end
    carry = cells.carry
    i = i + 1
  end
end

--- Tokens of rows `[first, last)` of `bufnr`, relative to the document
--- start as both the full and the range answer are.
---@param bufnr integer
---@param first integer
---@param last integer -1 for the whole rest of the buffer, a full pass, whose lines become the cache
---@param encoding string the negotiated position encoding
---@return { data: integer[] }
local function tokens(bufnr, first, last, encoding)
  local fixed = scan.is_fixed(bufnr)
  local lines = vim.api.nvim_buf_get_lines(bufnr, first, last, false)
  local carry = first > 0 and highlight.carry_at(highlight.line_source(bufnr), first, fixed) or nil
  ---@type fortran.semantic.Writer
  local w = { utf16 = encoding == "utf-16", data = {}, n = 0, line = 0, start = 0 }
  ---@type fortran.semantic.Pass
  local pass =
    { cur = {}, prev = cache[fixed], ctx = highlight.context(fixed), w = w, first = first }
  run(pass, lines, carry)
  if last == -1 then
    cache[fixed] = pass.cur
  end
  return { data = w.data }
end

-- ---------------------------------------------------------------------------
-- Requests
-- ---------------------------------------------------------------------------

--- The buffer of the request's document, when the editor has it open; nil
--- otherwise. Never reads a file from disk: tokens are for the text the
--- editor shows, and a URI it never opened (or closed) has none.
---@param params table
---@return integer|nil
local function buffer_of(params)
  local document = params.textDocument
  local uri = type(document) == "table" and document.uri or nil
  return type(uri) == "string" and lsp.open_buffer(uri) or nil
end

--- Answer textDocument/semanticTokens/full.
---@param params table
---@param encoding string the negotiated position encoding
---@return { data: integer[] }|nil
function M.full(params, encoding)
  local bufnr = buffer_of(params)
  if not bufnr then
    return nil
  end
  return tokens(bufnr, 0, -1, encoding)
end

--- Rows `[first, last)` a Range touches; an end at column 0 excludes its row.
---@param range any
---@return integer|nil first nil, together with last, for a malformed range
---@return integer|nil last
local function rows_of(range)
  if type(range) ~= "table" then
    return nil, nil
  end
  local start_lnum = lsp.from_pos(range.start)
  local end_lnum, end_col = lsp.from_pos(range["end"])
  if not (start_lnum and end_lnum and end_col) then
    return nil, nil
  end
  -- from_pos is 1-based: row end_lnum - 1 counts when its column is past 0.
  local first = start_lnum - 1
  return first, math.max(first, end_col > 1 and end_lnum or end_lnum - 1)
end

--- Answer textDocument/semanticTokens/range: every token on the rows the
--- range touches (a broader answer is allowed; tokens never span rows).
---@param params table
---@param encoding string the negotiated position encoding
---@return { data: integer[] }|nil
function M.range(params, encoding)
  local bufnr = buffer_of(params)
  local first, last = rows_of(params.range)
  if not (bufnr and first and last) then
    return nil
  end
  return tokens(bufnr, first, last, encoding)
end

return M
