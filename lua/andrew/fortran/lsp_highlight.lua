-- textDocument/documentHighlight for Fortran, over the line scanner.
--
-- WHY THIS EXISTS
--
-- fortls 3.2.2 does not advertise documentHighlight, so in a Fortran buffer
-- `]]` / `[[` / `<a-n>` / `<a-p>` are never bound (andrew.lsp_keymaps gates
-- them on the capability) and Snacks.words never lights up the word under the
-- cursor. andrew.fortran.lsp supplies the capability; this module supplies the
-- answer.
--
-- WHY SCOPED TO THE PROGRAM UNIT
--
-- The naive answer -- every occurrence of the word in the file -- is actively
-- wrong for the F77-descended code this config is aimed at. Main.f90 in the
-- project this was built against is 522 lines holding a dozen subroutines,
-- every one of which declares its own `I`, `J`, `NNODE`. Highlighting the `I`
-- of one loop across the whole file would light up ten unrelated subroutines
-- and make `]]` jump into a different procedure. So the answer is restricted
-- to the innermost enclosing program unit, found with the SAME open/close
-- logic scan.nesting_depths uses: `end if` and `end do` close a construct, a
-- bare `end` (which is all F77 writes) closes a unit.
--
-- This is scoping by NESTING, not by declaration: a name used in a subroutine
-- that is really a COMMON-block global still highlights only within that
-- subroutine. That is the conservative direction -- it under-reports rather
-- than dragging in unrelated variables that happen to share a spelling, which
-- is exactly what implicit typing makes common.
--
-- WHY THE CURSOR TOKEN COMES FROM THE MASKED LINE
--
-- Lines are read as colouring reads them (andrew.fortran.highlight's
-- read_line): comments and string literals -- one continued from the line
-- above too -- are blanked length-preservingly, so a cursor sitting in a
-- comment finds no identifier and the request answers nothing -- no argument
-- needed about whether prose words should highlight. A conditional `!$` line
-- is code. Columns are unchanged by masking, so the positions map straight
-- back into the raw line. Names are scan.WORD (`mpi_init$` is not
-- `mpi_init`), and a component (`a%x`) is another name than a bare `x`.
--
-- WHY KEYWORDS ARE DROPPED
--
-- Fortran reserves nothing, so `if`, `do` and `end` are ordinary identifier
-- tokens to the scanner. Lighting up every `if` in a subroutine (and putting
-- `]]` on them) is noise, so a token that is only a keyword answers nothing --
-- unless the unit actually declares something by that name, in which case it
-- is a variable and gets the normal treatment.
--
-- PERFORMANCE
--
-- This fires on every cursor movement via Snacks.words. A 522-line scan per
-- CursorMoved is the regression pattern this config has hit repeatedly, so
-- everything derived from the buffer text is cached against its changedtick
-- and the per-line identifier tokenisation is done lazily, only for the lines
-- of the unit the cursor is actually in.

local M = {}

local highlight = require("andrew.fortran.highlight")
local scan = require("andrew.fortran.scan")
local keywords = require("andrew.fortran.keywords")
local lsp = require("andrew.fortran.lsp")

-- LSP DocumentHighlightKind.
local TEXT, WRITE, READ = 1, 2, 3
M.KIND = { text = TEXT, write = WRITE, read = READ }

-- Same set scan.nesting_depths counts by: constructs (`if`, `do`, `select`,
-- `block`) are deliberately absent, because `end if` must not close a
-- subroutine.
local UNIT_END_KEYWORDS = {
  program = true,
  module = true,
  submodule = true,
  subroutine = true,
  ["function"] = true,
  type = true,
  interface = true,
}

local KEYWORD_SET = keywords.set()

-- ---------------------------------------------------------------------------
-- Program units
-- ---------------------------------------------------------------------------

--- How one line moves the stack of open units: -1 when it closes a unit,
--- else the number of units it opens -- `opens` definitions, plus an unnamed
--- or abstract `interface`, which no definition record marks but which `end
--- interface` will close.
---@param masked string
---@param opens integer definitions on the line that open a unit
---@return integer
local function unit_event(masked, opens)
  local endkw = masked:match("^%s*end%s*([%a_]*)")
  if endkw ~= nil and (endkw == "" or UNIT_END_KEYWORDS[endkw]) then
    return -1
  end
  local unnamed = masked:match("^%s*interface%s*$") or masked:match("^%s*abstract%s+interface%s*$")
  return opens + (unnamed and 1 or 0)
end

--- How many of `defs` open a program unit.
---@param defs table[]
---@return integer
local function unit_opens(defs)
  local n = 0
  for _, d in ipairs(defs) do
    if UNIT_END_KEYWORDS[d.kind] then
      n = n + 1
    end
  end
  return n
end

--- The line opening the innermost unit that contains `lnum`, or nil.
---
--- Walked up from `lnum`, counting the closes not yet matched: the first
--- line opening more units than that count opens the unit still open at
--- `lnum` -- the one a stack of units built from line 1 would hold on top.
---@param event fun(l: integer): integer unit_event of line `l`
---@param lnum integer
---@return integer|nil
local function open_above(event, lnum)
  local l, unmatched = lnum, 0
  if event(lnum) < 0 then
    -- A closing line belongs to the unit it closes.
    l, unmatched = lnum - 1, 1
  end
  while l >= 1 do
    local ev = event(l)
    if ev < 0 then
      unmatched = unmatched + 1
    elseif ev > unmatched then
      return l
    else
      unmatched = unmatched - ev
    end
    l = l - 1
  end
  return nil
end

--- The line closing the innermost unit open just after `lnum`; `n`, the last
--- line, when it is never closed (a truncated buffer, an include file).
---@param event fun(l: integer): integer
---@param n integer
---@param lnum integer
---@return integer
local function close_below(event, n, lnum)
  local depth = 0
  for l = lnum + 1, n do
    local ev = event(l)
    if ev >= 0 then
      depth = depth + ev
    elseif depth == 0 then
      return l
    else
      depth = depth - 1
    end
  end
  return n
end

--- First and last line of the innermost unit containing `lnum` of `n` lines.
---
--- Walked out from the line rather than stacked from the top of the file, so
--- a request costs the unit, not the file. Falls back to the whole file when
--- the line is outside every unit -- an include file of bare COMMON blocks
--- has no unit at all, and answering nothing there would be worse than
--- answering file-wide.
---@param event fun(l: integer): integer
---@param n integer
---@param lnum integer
---@return integer first, integer last
local function innermost_unit(event, n, lnum)
  local first = open_above(event, lnum)
  if not first then
    return 1, n
  end
  if event(lnum) < 0 then
    return first, lnum
  end
  return first, close_below(event, n, lnum)
end

--- First and last line of the innermost program unit containing `lnum`, for
--- a scan's masked lines and definitions. See innermost_unit.
---@param masked_lines string[]
---@param defs table[] scanner definition records
---@param lnum integer 1-based
---@return integer first, integer last
function M.unit_range(masked_lines, defs, lnum)
  local opens = {} ---@type table<integer, integer>
  for _, d in ipairs(defs) do
    if UNIT_END_KEYWORDS[d.kind] then
      opens[d.lnum] = (opens[d.lnum] or 0) + 1
    end
  end
  return innermost_unit(function(l)
    return unit_event(masked_lines[l], opens[l] or 0)
  end, #masked_lines, lnum)
end

-- ---------------------------------------------------------------------------
-- Read / write classification
-- ---------------------------------------------------------------------------

--- Parenthesis nesting depth immediately before `col` on a masked line.
---@param masked string
---@param col integer
---@return integer
local function depth_before(masked, col)
  local depth = 0
  for i = 1, col - 1 do
    local ch = masked:sub(i, i)
    if ch == "(" or ch == "[" then
      depth = depth + 1
    elseif ch == ")" or ch == "]" then
      depth = depth - 1
    end
  end
  return depth
end

--- True when the token at (col, len) is the target of an assignment.
---
--- The token must sit at paren depth 0 -- that single test disposes of the
--- whole family of `=` signs that are not assignments: `real(kind=8) :: x`,
--- `open(unit=7, file=...)`, `call sub(n=3)` and every other keyword argument
--- lives inside parentheses.
---
--- Past the name an arbitrary run of parenthesised subscripts is allowed
--- (`grid(i,j) = 0`, `s(1:3)(2:2) = 'x'`), then the next non-blank byte must
--- be a `=` that does not begin `==`. The other comparison operators need no
--- test of their own: `/=`, `<=` and `>=` put their first character where the
--- `=` would have to be. `=>` IS an assignment (pointer association), so only
--- a following `=` disqualifies.
---@param masked string
---@param col integer 1-based
---@param len integer
---@return boolean
function M.is_assignment_target(masked, col, len)
  if depth_before(masked, col) ~= 0 then
    return false
  end

  local i = col + len
  while true do
    local _, e = masked:find("^%s*%b()", i)
    if not e then
      break
    end
    i = e + 1
  end

  local j = masked:match("^%s*()", i)
  if masked:sub(j, j) ~= "=" then
    return false
  end
  return masked:sub(j + 1, j + 1) ~= "="
end

-- ---------------------------------------------------------------------------
-- Per-buffer state, cached against changedtick
-- ---------------------------------------------------------------------------

---@class FortranHighlightToken
---@field lname string
---@field col integer
---@field component boolean a component (`a%x`): another name than a bare `x`

---@class FortranHighlightEntry
---@field tick integer
---@field doc FortranScanDocument the buffer's scan at `tick`
---@field line_at fun(row: integer): string|nil raw text of a 0-based row
---@field views table<integer, string> per line, as colouring reads it; filled on demand
---@field carries table<integer, string|false> the literal each viewed line continues
---@field tokens table<integer, FortranHighlightToken[]> per line, filled on demand

---@type table<integer, FortranHighlightEntry>
local cache = {}

--- Drop every cached entry. Exported for the spec; nothing in normal
--- operation needs it, because changedtick invalidates entries on its own.
function M.reset_cache()
  cache = {}
end

--- The buffer's scan and its tokenised lines for the current changedtick.
--- The scan is the buffer's document (scan.document), which rescans only
--- what an edit touched; the tokens are redone per edit, only for the lines
--- of the unit the cursor is actually in.
---@param bufnr integer
---@return FortranHighlightEntry
local function analysis(bufnr)
  local tick = vim.api.nvim_buf_get_changedtick(bufnr)
  local entry = cache[bufnr]
  if entry and entry.tick == tick then
    return entry
  end
  -- A buffer that has been wiped never comes back; its entry would otherwise
  -- live as long as the session.
  for buf in pairs(cache) do
    if not vim.api.nvim_buf_is_valid(buf) then
      cache[buf] = nil
    end
  end
  entry = {
    tick = tick,
    doc = scan.document(bufnr),
    line_at = highlight.line_source(bufnr),
    views = {},
    carries = {},
    tokens = {},
  }
  cache[bufnr] = entry
  return entry
end

--- Line `lnum` as colouring reads it (highlight.read_line), so what is
--- highlighted is what is coloured and hovered: a string literal continued
--- from the line above is blanked, a conditional `!$` line is code. A
--- directive line reads as blank: its words are clauses, not the unit's names.
--- Records the literal the line continues onto the next, so a walk down a
--- unit carries it from line to line instead of looking back each time.
---@param entry FortranHighlightEntry
---@param lnum integer
---@return string
local function view_of(entry, lnum)
  local fixed, above = entry.doc.fixed, entry.carries[lnum - 1]
  local carry ---@type string|nil
  if above == nil then
    carry = highlight.carry_at(entry.line_at, lnum - 1, fixed)
  else
    carry = above or nil
  end
  local masked, out, kind = highlight.read_line(entry.line_at(lnum - 1) or "", fixed, carry)
  entry.carries[lnum] = out or false
  return kind ~= "directive" and masked or ""
end

--- Identifier tokens of one line, tokenised at most once per changedtick.
---@param entry FortranHighlightEntry
---@param lnum integer
---@return FortranHighlightToken[]
local function tokens_of(entry, lnum)
  local toks = entry.tokens[lnum]
  if not toks then
    local view = view_of(entry, lnum)
    toks = scan.identifiers(view) --[[@as FortranHighlightToken[] ]]
    for _, tok in ipairs(toks) do
      tok.component = scan.is_component(view, tok.col)
    end
    entry.views[lnum], entry.tokens[lnum] = view, toks
  end
  return toks
end

--- Is a name declared at (lnum, col)? A declaration is reported as a write
--- without re-deciding what a declaration looks like.
---@param doc FortranScanDocument
---@param lnum integer
---@param col integer
---@return boolean
local function declared_at(doc, lnum, col)
  for _, d in ipairs(doc:line(lnum).decls) do
    if d.col == col then
      return true
    end
  end
  return false
end

--- The identifier under 1-based byte column `col` of line `lnum`, taken from
--- the MASKED line so a comment or a string literal holds none at all.
---@param entry FortranHighlightEntry
---@param lnum integer
---@param col integer
---@return FortranHighlightToken|nil
local function token_under(entry, lnum, col)
  for _, tok in ipairs(tokens_of(entry, lnum)) do
    if tok.col > col then
      return nil
    end
    if col < tok.col + #tok.lname then
      return tok
    end
  end
  return nil
end

--- Every occurrence of `target` in lines first..last, as DocumentHighlights.
--- A component (`a%x`) and a bare name (`x`) are different names.
---@param entry FortranHighlightEntry
---@param target FortranHighlightToken
---@param first integer
---@param last integer
---@return table[]
local function occurrences(entry, target, first, last)
  local doc, lname, len, out = entry.doc, target.lname, #target.lname, {}
  for l = first, last do
    for _, tok in ipairs(tokens_of(entry, l)) do
      if tok.lname == lname and tok.component == target.component then
        local write = declared_at(doc, l, tok.col)
          or M.is_assignment_target(entry.views[l], tok.col, len)
        out[#out + 1] = { range = lsp.name_range(l, tok.col, len), kind = write and WRITE or READ }
      end
    end
  end
  return out
end

-- ---------------------------------------------------------------------------
-- The request
-- ---------------------------------------------------------------------------

--- The open document's entry and the position's line and byte column; nil
--- when the document is not open or the position is not on one of its lines.
---@param params table
---@return { entry: FortranHighlightEntry, lnum: integer, col: integer }|nil
local function request_target(params)
  local bufnr = lsp.request_buffer(params)
  local lnum, col = lsp.from_pos(params and params.position)
  if not (bufnr and lnum and col) then
    return nil
  end
  local entry = analysis(bufnr)
  return entry.doc.masked[lnum] and { entry = entry, lnum = lnum, col = col } or nil
end

--- Answer textDocument/documentHighlight.
---
--- Synchronous: andrew.fortran.lsp's dispatcher hands the return value
--- straight to the RPC callback. A document the client has not opened
--- answers nothing; its file is never read.
---@param params { textDocument: { uri: string }, position: { line: integer, character: integer } }
---@return table[]|nil highlights DocumentHighlight[], or nil when there is nothing to say
function M.highlight(params)
  local at = request_target(params)
  if not at then
    return nil
  end
  local entry, lnum = at.entry, at.lnum
  local doc = entry.doc
  local target = token_under(entry, lnum, at.col)
  -- A token that is only a keyword answers nothing -- unless the file
  -- declares or defines something by that name (see WHY KEYWORDS ARE DROPPED).
  if not target or (KEYWORD_SET[target.lname] and not doc.names[target.lname]) then
    return nil
  end

  local first, last = innermost_unit(function(l)
    return unit_event(doc.masked[l], unit_opens(doc:line(l).defs))
  end, doc.n, lnum)
  local out = occurrences(entry, target, first, last)
  return #out > 0 and out or nil
end

return M
