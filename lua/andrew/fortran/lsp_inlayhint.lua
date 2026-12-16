-- Inlay hints for Fortran call sites: the callee's dummy-argument names,
-- shown against the actual arguments.
--
--       CALL HEATING(depth:A, temp:N)
--
-- WHY THIS IS WORTH MORE IN FORTRAN THAN ANYWHERE ELSE
--
-- Fortran 77 has no keyword arguments. Every call is positional, argument
-- intent is invisible at the call site, and the legacy trees this config is
-- aimed at routinely pass eight or ten scalars into a subroutine defined in
-- another file. Reading `CALL DIFFUSE(N, DT, F, T, Q, W, 0, 1)` tells you
-- nothing at all without opening diffuse.f. In Python the same feature is a
-- convenience; here it is the difference between reading a call and guessing.
--
-- fortls does not advertise inlayHintProvider, so this is additive: it can
-- never collide with it (see "THE ONE DESIGN RULE" in andrew.fortran.lsp).
--
-- HOW THE SIGNATURES ARE FOUND
--
-- One ripgrep pass for `subroutine|function`, grouped by file, each file read
-- once. Every hit line is re-scanned by the SAME code that scans a buffer
-- (scan._scan_definitions for the procedure name, scan._scan_declarations for
-- its dummy arguments), so a header inside a comment or a string is dropped
-- for free, and continued headers are followed to their end.
--
-- WHY `NAME(` IS FILTERED BY THE SIGNATURE INDEX
--
-- Fortran spells a function call and an array reference identically:
-- `Heating(t)` and `arr(i)` are the same syntax, and no amount of local
-- analysis separates them. The only sound filter is "is NAME a procedure this
-- project defines", which is exactly what the signature index answers. A local
-- array sharing a name with a procedure defined elsewhere will still get
-- hints; that is the same trade scan.project_calls already makes, and it is
-- the price of not having a type system.
local M = {}

local lsp = require("andrew.fortran.lsp")
local scan = require("andrew.fortran.scan")
local slice = require("andrew.fortran.slice")

--- LSP InlayHintKind.Parameter.
M.KIND_PARAMETER = 2

--- LSP InlayHintKind.Type -- the return-type hints.
M.KIND_TYPE = 1

--- Which hint families are enabled.
---
--- `vim.g.fortran_inlay_hints` is ABSENT by default and both families are on.
--- The table is read as a set of OVERRIDES, not as an exhaustive statement: a
--- field that is missing keeps its default, which is on. The two families are
--- independent (argument names annotate a call's actual arguments, return
--- types annotate its value), so `{ argument_names = false }` has to mean
--- "keep the return types" -- reading it as "turn everything else off as well"
--- silently disables a feature the user never mentioned.
---
--- `vim.g.fortran_inlay_hints = false` is the way to turn BOTH off. That
--- leaves the inlayHint capability advertised, so <leader>uh keeps working.
---@return { argument_names: boolean, return_types: boolean }
function M.settings()
  local g = vim.g.fortran_inlay_hints
  -- `0` as well as `false`, because a vimscript `let g:fortran_inlay_hints = 0`
  -- arrives here as a number.
  if g == false or g == 0 then
    return { argument_names = false, return_types = false }
  end
  if type(g) ~= "table" then
    return { argument_names = true, return_types = true }
  end
  local function on(v)
    return v ~= false and v ~= 0
  end
  return { argument_names = on(g.argument_names), return_types = on(g.return_types) }
end

--- How many lines a single continued statement may span before the walk gives
--- up. Real headers and calls run to a dozen continuations at the outside; the
--- cap exists so an unbalanced paren cannot walk the whole file.
M.MAX_CONTINUATION = 40

-- ---------------------------------------------------------------------------
-- Source form
-- ---------------------------------------------------------------------------

--- Extensions that mean fixed source form. Everything else -- .f90 and its
--- successors -- is free form. Listed rather than pattern-matched: `.fpp` is
--- fixed and `.f95` is free, and no readable pattern separates them.
M.FIXED_EXTENSIONS = { f = true, ["for"] = true, ftn = true, fpp = true, f77 = true }

--- Does a free-form line continue? Returns the last statement column too, so
--- the trailing `&` is not scanned as part of an argument.
---
--- Read backwards over the trailing blanks only: arg_slots asks once per call
--- site, and an end-anchored pattern is tried from every column, so a 150 KB
--- line of 4000 calls cost 4000 full-line scans (6.2 s per inlayHint).
---@param line string
---@return integer last, boolean continues
function M.free_extent(line)
  local i = #line
  local b = line:byte(i)
  -- Lua's %s: space, \t, \n, \v, \f, \r.
  while b == 32 or (b and b >= 9 and b <= 13) do
    i = i - 1
    b = line:byte(i)
  end
  if b == 38 then
    return i - 1, true
  end
  return #line, false
end

--- Is this file fixed form?
---@param bufnr integer|nil
---@param path string|nil
---@return boolean
function M.is_fixed(bufnr, path)
  if bufnr and vim.api.nvim_buf_is_valid(bufnr) then
    local ft = vim.bo[bufnr].filetype
    if ft == "fortran_fixed" then
      return true
    end
    if ft == "fortran_free" then
      return false
    end
  end
  local name = path or (bufnr and vim.api.nvim_buf_get_name(bufnr)) or ""
  return M.FIXED_EXTENSIONS[(name:lower():match("%.(%w+)$") or "")] == true
end

-- ---------------------------------------------------------------------------
-- Argument-list walking
-- ---------------------------------------------------------------------------

--- Finish a slot: its position is its first non-blank character, its text the
--- whole thing trimmed.
---
--- The text comes from the MASKED line, so it is lowercased and has string
--- literals blanked. It is only ever compared against a dummy name and never
--- shown to anyone, so that is exactly what is wanted -- Fortran is
--- case-insensitive and the comparison should be too. A slot that is entirely blank (`CALL F(A,,B)`, or the
--- empty list `F()`) has no position and is recorded as a hole so that the
--- POSITIONS of the arguments after it stay correct.
---@param slot table|nil
---@return table|nil
local function close_slot(slot)
  if not slot then
    return nil
  end
  local first = nil
  local chars = {}
  for _, part in ipairs(slot.parts) do
    chars[#chars + 1] = part.ch
    if not first and part.ch:match("%S") then
      first = part
    end
  end
  local text = vim.trim(table.concat(chars))
  if not first or text == "" then
    return { empty = true }
  end
  return { lnum = first.lnum, col = first.col, text = text }
end

--- Feed the character `ch` at (lnum, col) to the walk `w`; true when it is the
--- `)` that closes the list.
---@param w { slots: table[], depth: integer, slot: { parts: table[] }|nil }
---@param ch string
---@param lnum integer
---@param col integer
---@return boolean
local function walk_char(w, ch, lnum, col)
  if ch == "(" then
    w.depth = w.depth + 1
    if w.depth == 1 then
      w.slot = { parts = {} }
      return false
    end
  elseif ch == ")" then
    w.depth = w.depth - 1
    if w.depth == 0 then
      w.slots[#w.slots + 1] = close_slot(w.slot)
      return true
    end
  elseif ch == "," and w.depth == 1 then
    w.slots[#w.slots + 1] = close_slot(w.slot)
    w.slot = { parts = {} }
    return false
  end
  if w.depth >= 1 then
    w.slot.parts[#w.slot.parts + 1] = { lnum = lnum, col = col, ch = ch }
  end
  return false
end

--- Walk columns from..to of `line`; the column of the `)` closing the list
--- when it is among them.
---@param w { slots: table[], depth: integer, slot: { parts: table[] }|nil }
---@param line string
---@param lnum integer
---@param from integer
---@param to integer
---@return integer|nil
local function walk_line(w, line, lnum, from, to)
  for col = from, to do
    if walk_char(w, line:sub(col, col), lnum, col) then
      return col
    end
  end
  return nil
end

--- The last statement column of masked `line`, and whether the statement may
--- go on past it: free form says so with a trailing `&`; in fixed form only
--- the next line's mark can tell.
---@param line string
---@param fixed boolean
---@return integer last, boolean continues
local function line_end(line, fixed)
  if fixed then
    return #line, true
  end
  return M.free_extent(line)
end

--- The columns of statement line `lnum` (one after the first) the walk reads,
--- and whether the statement goes on past it; nil when `lnum` does not
--- continue the statement. A fixed-form continuation is told by its raw
--- column-6 mark (scan.fixed_columns): scan.mask blanks the label field and
--- the mark, so the masked line reads from column 1.
---@param masked string[]
---@param raw string[]
---@param lnum integer
---@param fixed boolean
---@param continues boolean whether the line above may continue
---@return integer|nil from, integer to, boolean continues
local function continuation_span(masked, raw, lnum, fixed, continues)
  if not continues or lnum > #masked or (fixed and not scan.fixed_columns(raw[lnum] or "")) then
    return nil, 0, false
  end
  local line = masked[lnum]
  local to, more = line_end(line, fixed)
  return not fixed and line:match("^%s*&()") or 1, to, more
end

--- Walk the parenthesised list opened at (first_lnum, open_col).
---
--- Returns one entry per top-level argument, in order, each with the 1-based
--- (lnum, col) of its first non-blank character; entries for blank arguments
--- carry `empty = true` and no position. The second return is whether the list
--- actually closed -- an unclosed list means the statement was truncated or
--- malformed and its hints are not trustworthy. A closed list also reports the
--- 1-based (lnum, col) of the `)` itself: the return-type hint sits just after
--- it, and the "add the missing ierror" quickfix inserts just before it.
---
--- Commas inside nested parentheses do not split, and commas inside string
--- literals cannot appear at all: `masked` has had every literal blanked
--- length-preservingly by scan.mask, which is what makes a plain character
--- walk sound here.
---@param masked string[] masked lines, 1-based
---@param raw string[] the raw lines, indexed as `masked`; read in fixed form only
---@param first_lnum integer line holding the `(`
---@param open_col integer 1-based column of the `(`
---@param fixed boolean
---@return table[] slots, boolean closed, integer|nil close_lnum, integer|nil close_col
function M.arg_slots(masked, raw, first_lnum, open_col, fixed)
  -- `slot` is nil only until the `(` at open_col -- the first character
  -- walked -- opens the first one.
  local w = { slots = {}, depth = 0, slot = nil }
  local lnum = first_lnum
  local from = open_col ---@type integer|nil
  local to, continues = line_end(masked[lnum] or "", fixed)
  local budget = M.MAX_CONTINUATION
  while from and budget > 0 do
    budget = budget - 1
    local close = walk_line(w, masked[lnum] or "", lnum, from, to)
    if close then
      -- A single blank slot is the empty list `F()`, not one blank argument.
      -- Nothing else can produce exactly one empty slot.
      if #w.slots == 1 and w.slots[1].empty then
        return {}, true, lnum, close
      end
      return w.slots, true, lnum, close
    end
    lnum = lnum + 1
    from, to, continues = continuation_span(masked, raw, lnum, fixed, continues)
  end
  return w.slots, false
end

-- ---------------------------------------------------------------------------
-- Signature index
-- ---------------------------------------------------------------------------

--- The fixed-form statement starting at `lines[lnum]`: its lines up to the
--- last continuation (told by the raw column-6 mark, scan.fixed_columns),
--- masked and joined, the raw lines joined to match byte for byte, and the
--- line it ends on. scan.mask blanks each continuation's label field and
--- mark, so the joined text separates the lines' words and never reads the
--- mark as one.
---@param lines string[]
---@param lnum integer
---@return string masked, string raw, integer last_lnum
local function fixed_statement(lines, lnum)
  local raw = { lines[lnum] or "" }
  local masked = { scan.mask(raw[1], true) }
  local at = lnum
  while at - lnum < M.MAX_CONTINUATION do
    local nxt = lines[at + 1]
    if not (nxt and scan.fixed_columns(nxt)) then
      break
    end
    at = at + 1
    raw[#raw + 1], masked[#masked + 1] = nxt, scan.mask(nxt, true)
  end
  return table.concat(masked), table.concat(raw), at
end

--- The dummy arguments of the procedure header starting at `lines[lnum]`.
---
--- Free form: continuations are followed by re-entering
--- scan._scan_declarations with the state it returned, which tracks the `&`
--- -- how scan.project_declarations does it. Fixed form marks a continuation
--- on the NEXT line, which that state cannot see, so the statement is joined
--- first (fixed_statement) and scanned as the one line it is: a header whose
--- list opens on a continuation (`subroutine replicate` / `$ (n,name)`,
--- CHARMM's toppar/silicates/code/crystal.f) is read like any other.
---@param lines string[]
---@param lnum integer
---@param fixed boolean
---@return string[] names, integer last_lnum
function M.header_args(lines, lnum, fixed)
  local found = {}
  local at = lnum
  if fixed then
    local masked, raw
    masked, raw, at = fixed_statement(lines, lnum)
    scan._scan_declarations(masked, raw, lnum, found, { active = false })
  else
    local raw = lines[lnum] or ""
    local state =
      scan._scan_declarations(scan.mask(raw, false), raw, lnum, found, { active = false })
    while state.active and lines[at + 1] and at - lnum < M.MAX_CONTINUATION do
      at = at + 1
      raw = lines[at]
      state = scan._scan_declarations(scan.mask(raw, false), raw, at, found, state)
    end
  end

  local names = {}
  for _, d in ipairs(found) do
    if d.kind == "arg" then
      names[#names + 1] = d.name
    end
  end
  return names, at
end

--- The headers of one procedure candidate line: each subroutine/function it
--- defines that the file has not defined before, with its dummy arguments.
--- The header's continuation lines are marked consumed, so a continued header
--- is never re-read as a header of its own.
---@param file { path: string, lines: string[], fixed: boolean, seen: table<string, true>, consumed: table<integer, true>, defs: table[] }
---@param lnum integer
local function line_signatures(file, lnum)
  local found = {}
  local raw = file.lines[lnum] or ""
  scan._scan_definitions(scan.mask(raw, file.fixed), raw, lnum, found)
  for _, d in ipairs(found) do
    if (d.kind == "subroutine" or d.kind == "function") and not file.seen[d.lname] then
      file.seen[d.lname] = true
      local args, last = M.header_args(file.lines, lnum, file.fixed)
      for l = lnum + 1, last do
        file.consumed[l] = true
      end
      file.defs[#file.defs + 1] =
        { lname = d.lname, sig = { name = d.name, args = args, path = file.path, lnum = lnum } }
    end
  end
end

--- May raw `line` continue the statement `prev` (the raw line above) ends?
--- A superset of header_args' own test: fixed form reads the column-6 mark,
--- free form any `&` on `prev`.
---@param prev string
---@param line string
---@param fixed boolean
---@return boolean
local function may_continue(prev, line, fixed)
  if fixed then
    return scan.fixed_columns(line) ~= nil
  end
  return prev:find("&", 1, true) ~= nil
end

--- The line of `text` from byte `from` to the NL at `nl`, a CR before the NL
--- dropped as vim.fn.readfile drops it.
---@param text string
---@param from integer
---@param nl integer
---@return string
local function line_at(text, from, nl)
  return text:sub(from, nl > from and text:byte(nl - 1) == 13 and nl - 2 or nl - 1)
end

--- The lines of the file at `path` a header scan can read, by line number:
--- each candidate's, and after it the lines that may continue it (at most
--- MAX_CONTINUATION). nil when the file cannot be read. `pause` is called
--- once per line passed.
---
--- Not vim.fn.readfile, which makes a Lua string of every line and cannot
--- yield inside a file: 763 ms over CHARMM's 1,846 Fortran files, and a
--- 37,712-line file in one step. Every line as a string (`f:lines()`) can
--- yield, but grows the string table so fast that the collector's steps
--- reached 30 ms; the lines a header can span are a few percent of them.
---@param path string
---@param lnums integer[] the candidate lines, ascending
---@param fixed boolean
---@param pause fun()
---@return table<integer, string>|nil
local function read_lines(path, lnums, fixed, pause)
  local f = io.open(path, "rb")
  if not f then
    return nil
  end
  local text = f:read("a")
  f:close()
  if not text then
    return nil
  end
  local lines, k, left = {}, 1, 0
  local pos, l, n = 1, 0, #text
  while pos <= n and (lnums[k] or left > 0) do
    pause()
    l = l + 1
    local nl = text:find("\n", pos, true) or n + 1
    if l == lnums[k] then
      k, left = k + 1, M.MAX_CONTINUATION
      lines[l] = line_at(text, pos, nl)
    elseif left > 0 then
      local line = line_at(text, pos, nl)
      if may_continue(lines[l - 1], line, fixed) then
        lines[l], left = line, left - 1
      else
        left = 0
      end
    end
    pos = nl + 1
  end
  return lines
end

--- One file's procedure signatures, in file order: `{ lname, sig }` for the
--- first definition of each name in it. Nothing when the file cannot be read.
---@param path string
---@param lnums integer[] the candidate lines rg found, at least one
---@param pause fun() called once per line passed and per candidate
---@return { lname: string, sig: table }[]
local function file_signatures(path, lnums, pause)
  table.sort(lnums)
  local fixed = M.is_fixed(nil, path)
  local lines = read_lines(path, lnums, fixed, pause)
  if not lines then
    return {}
  end
  local file = {
    path = path,
    lines = lines,
    fixed = fixed,
    seen = {},
    consumed = {},
    defs = {},
  }
  for _, lnum in ipairs(lnums) do
    pause()
    if not file.consumed[lnum] then
      line_signatures(file, lnum)
    end
  end
  return file.defs
end

--- What a file's parse is keyed by: its size and mtime. nil for a file that
--- has gone, which then never matches.
---@param path string
---@return string|nil
local function stamp(path)
  local st = vim.uv.fs_stat(path)
  return st and ("%d:%d:%d"):format(st.size, st.mtime.sec, st.mtime.nsec) or nil
end

--- rg's candidate lines, grouped by file in the order rg reported the files.
---@param records { path: string, lnum: integer }[]
---@return table<string, integer[]> by_path, string[] order
local function group_by_path(records)
  local by_path, order = {}, {}
  for _, rec in ipairs(records) do
    local lnums = by_path[rec.path]
    if not lnums then
      lnums = {}
      by_path[rec.path] = lnums
      order[#order + 1] = rec.path
    end
    lnums[#lnums + 1] = rec.lnum
  end
  return by_path, order
end

--- Builtins fill GAPS only, and only after the project scan, so a project
--- that defines its own MPI_SEND wrapper keeps the wrapper's real dummy
--- names. MPI routines live in the library, never in the source, so without
--- this the six positional arguments of
--- `MPI_BCAST(crita, 1, MPI_DOUBLE_PRECISION, 0, MPI_COMM_WORLD, ierr)` got no
--- hints at all -- the case the feature is best at.
---@param sigs table<string, table>
local function seed_builtins(sigs)
  for _, mod in ipairs({ "andrew.fortran.mpi", "andrew.fortran.openmp" }) do
    local ok, builtins = pcall(require, mod)
    if ok then
      builtins.seed(sigs)
    end
  end
end

---@alias fortran.ih.Files table<string, { stamp: string|nil, defs: table[] }>

--- The index of rg's candidate `records`: name -> signature and the per-file
--- parses, re-reading only the files whose stamp differs from `known`'s.
---@param records { path: string, lnum: integer }[]
---@param known fortran.ih.Files
---@param pause fun() called once per file, line read and candidate
---@return { sigs: table<string, table>, files: fortran.ih.Files }
local function index_files(records, known, pause)
  local by_path, order = group_by_path(records)
  local sigs, files = {}, {}
  for _, path in ipairs(order) do
    pause()
    local st = stamp(path)
    local file = known[path]
    if not (file and st and file.stamp == st) then
      file = { stamp = st, defs = file_signatures(path, by_path[path], pause) }
    end
    files[path] = file
    for _, def in ipairs(file.defs) do
      if not sigs[def.lname] then
        sigs[def.lname] = def.sig
      end
    end
  end
  seed_builtins(sigs)
  return { sigs = sigs, files = files }
end

--- Procedure name -> signature, for the whole project.
---
--- `cb` receives a map keyed by LOWERCASE name:
---   { name = "HEATING", args = { "T", "K" }, path = ..., lnum = ... }
--- and this build's per-file parses, to hand to the next build as `known`.
--- A build that raised is reported and answers the builtins alone, with
--- `files` nil.
---
--- The files are read and parsed in slices (andrew.fortran.slice): built
--- whole, the first build on CHARMM's root (1,523 files) held the event loop
--- 1.6 s, so every request in that time -- a keystroke's completion, a
--- hover in another file -- waited for it.
---
--- The first definition of a name wins. An explicit INTERFACE block declares
--- the same header, so a name can legitimately be found twice with identical
--- dummy names; when they disagree the real definition and the interface have
--- drifted apart, which is ftnchek's problem to report, not this one's.
---
--- rg runs every time -- it is what finds new, deleted and edited headers,
--- 22 ms on a 1,895-file tree -- but a file whose size and mtime match its
--- entry in `known` is not read or parsed again: that was 140 of the 160 ms a
--- rebuild cost after each save.
---@param root string
---@param known fortran.ih.Files the previous build's parses
---@param cb fun(sigs: table<string, table>, files: fortran.ih.Files|nil)
function M.build_signatures(root, known, cb)
  scan.rg_lines(root, [[(?i)\b(?:subroutine|function)\b]], function(records)
    slice.run(function(pause)
      return index_files(records, known, pause)
    end, function(built)
      if built then
        return cb(built.sigs, built.files)
      end
      vim.notify(
        ("fortran-extras: signature index build for %s failed"):format(root),
        vim.log.levels.ERROR
      )
      local sigs = {}
      seed_builtins(sigs)
      cb(sigs, nil)
    end)
  end, scan.all_globs())
end

-- ---------------------------------------------------------------------------
-- Cache
-- ---------------------------------------------------------------------------

---@alias fortran.ih.Waiter fun(sigs: table<string, table>)

---@class fortran.ih.Build
---@field waiters fortran.ih.Waiter[] the callers this build answers
---@field stale boolean a file was written after it started
---@field dropped table<string, true>|nil files written since it started; nil for every file

---@class fortran.ih.Index
---@field sigs table<string, table>|nil nil until built, and after a write
---@field files table<string, { stamp: string|nil, defs: table[] }> the last build's parses
---@field build fortran.ih.Build|nil the build in flight
---@field queued fortran.ih.Waiter[]|nil callers that arrived after the build in flight went stale

--- One entry per root, mutated in place and never replaced: a build holds its
--- entry, so a write during it cannot orphan the callers it is to answer.
---@type table<string, fortran.ih.Index>
local indexes = {}

--- A Fortran file was written: `path` (absolute), or any file when nil.
---
--- Every root's index goes stale -- roots can nest. The written file's parse
--- is dropped whatever its stamp says, because a coarse-mtime filesystem can
--- leave a same-size rewrite looking unchanged. A build in flight is marked
--- stale: it still answers the callers already waiting on it, whose request
--- predates the write, but its index is not kept.
---@param path string|nil
function M.invalidate(path)
  for _, e in pairs(indexes) do
    e.sigs = nil
    if path then
      e.files[path] = nil
    else
      e.files = {}
    end
    local run = e.build
    if run then
      run.stale = true
      if path and run.dropped then
        run.dropped[path] = true
      else
        run.dropped = nil
      end
    end
  end
end

--- Hand `sigs` to each waiter. Each is a separate request the editor is
--- waiting on, so one consumer's error must not leave the rest unanswered.
---@param waiters fortran.ih.Waiter[]
---@param sigs table<string, table>
local function answer(waiters, sigs)
  for _, w in ipairs(waiters) do
    local ok, err = pcall(w, sigs)
    if not ok then
      vim.notify(
        ("fortran-extras: signature index consumer failed: %s"):format(err),
        vim.log.levels.ERROR
      )
    end
  end
end

--- Start a build of `e`'s index for `waiters`.
---
--- On completion the build answers its own waiters, always; keeps its index
--- only if it succeeded and no file was written meanwhile; and, when callers
--- arrived after such a write, starts exactly one rebuild for all of them.
---@param root string
---@param e fortran.ih.Index
---@param waiters fortran.ih.Waiter[]
local function start(root, e, waiters)
  local run = { waiters = waiters, stale = false, dropped = {} } ---@type fortran.ih.Build
  e.build = run
  M.build_signatures(root, e.files, function(sigs, files)
    e.build = nil
    if files and run.dropped then
      for path in pairs(run.dropped) do
        files[path] = nil
      end
      e.files = files
    end
    if files and not run.stale then
      e.sigs = sigs
    end
    local queued = e.queued
    e.queued = nil
    if queued then
      start(root, e, queued)
    end
    answer(run.waiters, sigs)
  end)
end

--- Signature index for `root`, built once per root and rebuilt after a write,
--- re-reading only the files that changed. Concurrent callers queue on the
--- build in flight rather than starting a second ripgrep; a caller arriving
--- after a write waits for the build that sees it.
---
--- Public because andrew.fortran.lsp_diagnostics needs the SAME index to tell
--- a standard MPI binding from a project-defined wrapper of the same name,
--- and hover and signature help need it to know what fortls owns: one build
--- per write, and the features cannot disagree about what the project defines.
---@param root string
---@param cb fortran.ih.Waiter
function M.ensure_signatures(root, cb)
  local e = indexes[root]
  if not e then
    e = { files = {} }
    indexes[root] = e
  end
  if e.sigs then
    return cb(e.sigs)
  end
  local run = e.build
  if not run then
    return start(root, e, { cb })
  end
  if run.stale then
    e.queued = e.queued or {}
    e.queued[#e.queued + 1] = cb
  else
    run.waiters[#run.waiters + 1] = cb
  end
end

-- ---------------------------------------------------------------------------
-- Result types
-- ---------------------------------------------------------------------------

local result_types = nil

--- LOWERCASE builtin function name -> declared result type.
---
--- Read from the registry rather than from the seeded signature index, because
--- mpi.seed/openmp.seed copy only `name` and `args` into it -- they were
--- written for argument-name hints, which never needed a result type. Keeping
--- the lookup here means neither of those modules has to change.
---
--- Only the registry's own entries appear, so a PROJECT function is never
--- given a return-type hint: fortls owns those, and a textual scan has no way
--- to recover the result type of `REAL*8 FUNCTION ENERGY(...)` reliably enough
--- to print it as if it were fact.
---@return table<string, string>
function M.result_types()
  if result_types then
    return result_types
  end
  local out = {}
  local ok, registry = pcall(require, "andrew.fortran.registry")
  if ok then
    for lname, sig in pairs(registry.signatures()) do
      if type(sig.result_type) == "string" and sig.result_type ~= "" then
        out[lname] = sig.result_type
      end
    end
  end
  result_types = out
  return out
end

-- ---------------------------------------------------------------------------
-- Call sites in a buffer
-- ---------------------------------------------------------------------------

--- Column of the `(` opening NAME's argument list, or nil.
--- Only whitespace may separate them -- `Foo (x)` is a legal call, `Foo x`
--- is not a call at all.
---@param masked string
---@param name_col integer
---@param name_len integer
---@return integer|nil
function M.paren_after(masked, name_col, name_len)
  return masked:match("^%s*()%(", name_col + name_len)
end

--- Every call site in `bufnr` whose callee has a known signature.
---
--- Both spellings are collected: `CALL NAME(...)` from the scanner's `calls`,
--- and `NAME(...)` from its `refs` (a function reference). The two overlap on
--- a CALL statement -- `scan_paren_names` matches the same name -- so sites
--- are keyed by (lnum, open paren column) and the first wins.
---
--- A procedure's OWN header is excluded: `SUBROUTINE HEATING(T, K)` is a
--- `NAME(` hit for HEATING, and labelling a definition's dummy arguments with
--- their own names is pure noise.
---@param buf_scan table a scan.scan_lines result, or a document's window
---@param sigs table<string, table>
---@return { lname: string, lnum: integer, open: integer }[]
function M.call_sites(buf_scan, sigs)
  local sites, seen = {}, {}
  local defined_here = {}
  for _, d in ipairs(buf_scan.defs) do
    defined_here[d.lnum .. "\0" .. d.lname] = true
  end

  local function take(rec)
    if not sigs[rec.lname] then
      return
    end
    if defined_here[rec.lnum .. "\0" .. rec.lname] then
      return
    end
    local masked = buf_scan.masked[rec.lnum]
    if not masked then
      return
    end
    local open = M.paren_after(masked, rec.col, #rec.name)
    if not open then
      return
    end
    local key = rec.lnum .. "\0" .. open
    if seen[key] then
      return
    end
    seen[key] = true
    sites[#sites + 1] = { lname = rec.lname, lnum = rec.lnum, open = open }
  end

  for _, rec in ipairs(buf_scan.calls) do
    take(rec)
  end
  for _, rec in ipairs(buf_scan.refs) do
    take(rec)
  end
  table.sort(sites, function(a, b)
    if a.lnum ~= b.lnum then
      return a.lnum < b.lnum
    end
    return a.open < b.open
  end)
  return sites
end

---@class fortran.ih.HintRun one build_hints call
---@field sigs table<string, table>
---@field masked string[]
---@field src { raw: string[], fixed: boolean }
---@field first integer
---@field last integer
---@field want { argument_names: boolean, return_types: boolean }
---@field rtypes table<string, string>
---@field hints table[] the answer, appended to

--- The argument-name hints of one closed call, on lines first..last.
---@param run fortran.ih.HintRun
---@param slots table[]
---@param args string[] the callee's dummy names
local function argument_hints(run, slots, args)
  for i, slot in ipairs(slots) do
    local dummy = args[i]
    if
      dummy
      and not slot.empty
      and slot.lnum >= run.first
      and slot.lnum <= run.last
      and slot.text:lower() ~= dummy:lower()
    then
      run.hints[#run.hints + 1] = {
        position = { line = slot.lnum - 1, character = slot.col - 1 },
        label = dummy .. ":",
        kind = M.KIND_PARAMETER,
        paddingRight = true,
      }
    end
  end
end

--- The hints of one call site.
---@param run fortran.ih.HintRun
---@param site { lname: string, lnum: integer, open: integer }
local function site_hints(run, site)
  local sig = run.sigs[site.lname]
  local slots, closed, close_lnum, close_col =
    M.arg_slots(run.masked, run.src.raw, site.lnum, site.open, run.src.fixed)
  if not closed or not close_lnum then
    return
  end
  if run.want.argument_names then
    argument_hints(run, slots, sig.args)
  end
  local rtype = sig.builtin == true and run.rtypes[site.lname] or nil
  if rtype and close_lnum >= run.first and close_lnum <= run.last then
    run.hints[#run.hints + 1] = {
      -- Just AFTER the `)`: close_col is 1-based, so the 0-based
      -- character one past it is close_col itself.
      position = { line = close_lnum - 1, character = close_col },
      label = ": " .. rtype,
      kind = M.KIND_TYPE,
      paddingLeft = true,
      -- Deliberately empty, like every hint here: accepting `: double
      -- precision` into an expression writes invalid Fortran.
      textEdits = {},
    }
  end
end

--- Build the hints for one buffer.
---
--- Two families, gated independently by M.settings():
---
---   ARGUMENT NAMES, against each actual argument. A hint is suppressed when
---   the actual argument is spelled the same as the dummy, which in Fortran is
---   the common case for pass-through wrappers and would otherwise double
---   every name on screen. Comparison is case-insensitive because Fortran is.
---
---   RETURN TYPES, just after the closing paren of a call to a BUILTIN
---   function whose result type the registry knows -- `t = omp_get_wtime(): double precision`.
---   This is the one hint that carries paddingLeft (a leading space, because
---   it abuts the `)`); argument-name hints carry paddingRight and never
---   paddingLeft. Fortran's implicit typing is exactly what makes it worth
---   printing: `t = mpi_wtime()` under IMPLICIT NONE is a compile error and
---   under implicit typing is a silently truncated REAL.
---@param buf_scan table
---@param sigs table<string, table>
---@param src { raw: string[], fixed: boolean } the buffer's raw lines and form
---@param first integer 1-based first line to emit for
---@param last integer 1-based last line to emit for
---@return table[] LSP InlayHint[]
function M.build_hints(buf_scan, sigs, src, first, last)
  local want = M.settings()
  if not (want.argument_names or want.return_types) then
    return {}
  end
  ---@type fortran.ih.HintRun
  local run = {
    sigs = sigs,
    masked = buf_scan.masked,
    src = src,
    first = first,
    last = last,
    want = want,
    rtypes = want.return_types and M.result_types() or {},
    hints = {},
  }
  for _, site in ipairs(M.call_sites(buf_scan, sigs)) do
    -- A call may open above the requested range and reach into it, so the
    -- window is widened on the way in and the HINTS are filtered on the way
    -- out. Filtering sites by line instead would drop the hints on the
    -- continuation lines of a call whose head is just off screen.
    if site.lnum >= first - M.MAX_CONTINUATION and site.lnum <= last then
      site_hints(run, site)
    end
  end
  return run.hints
end

-- ---------------------------------------------------------------------------
-- LSP entry point
-- ---------------------------------------------------------------------------

--- The 1-based first and last line of a request's range; the whole buffer
--- for an absent bound.
---@param range table|nil
---@param bufnr integer
---@return integer first, integer last
local function line_span(range, bufnr)
  range = range or {}
  local first = (range.start or {}).line or 0
  local last = (range["end"] or {}).line or (vim.api.nvim_buf_line_count(bufnr) - 1)
  return first + 1, last + 1
end

--- The hints for lines first..last of `bufnr`, from its document scan.
---
--- Only the records of the lines a hint can come from are taken: a call
--- opening up to MAX_CONTINUATION lines above the range can reach into it,
--- and build_hints drops every site outside that window anyway. Taking the
--- whole document's records cost a pass over every call in the file per
--- request.
---@param bufnr integer
---@param sigs table<string, table>
---@param first integer
---@param last integer
---@return table[]
local function hints_for(bufnr, sigs, first, last)
  local from = math.max(first - M.MAX_CONTINUATION, 1)
  local buf_scan = scan.document(bufnr):window(from, last)
  -- The raw lines a walk can reach: a call opening in the window runs at most
  -- MAX_CONTINUATION lines on.
  local raw = {}
  for i, line in
    ipairs(vim.api.nvim_buf_get_lines(bufnr, from - 1, last + M.MAX_CONTINUATION, false))
  do
    raw[from + i - 1] = line
  end
  local src = { raw = raw, fixed = M.is_fixed(bufnr, vim.api.nvim_buf_get_name(bufnr)) }
  return M.build_hints(buf_scan, sigs, src, first, last)
end

--- textDocument/inlayHint. A document the client has not opened answers
--- nothing; its file is never read.
---@param params table
---@param cb fun(err: table|nil, result: table[]|nil)
function M.inlay(params, cb)
  local bufnr = lsp.request_buffer(params)
  if not bufnr then
    return cb(nil, nil)
  end
  -- Both families off: answer before the ripgrep-backed signature index is
  -- touched, so a user who turned hints off pays nothing for the capability
  -- still being advertised.
  local want = M.settings()
  if not (want.argument_names or want.return_types) then
    return cb(nil, {})
  end
  local first, last = line_span(params.range, bufnr)
  local root = scan.project_root(vim.fn.fnamemodify(vim.api.nvim_buf_get_name(bufnr), ":h"))
  M.ensure_signatures(root, function(sigs)
    if not vim.api.nvim_buf_is_loaded(bufnr) then
      return cb(nil, nil)
    end
    local ok, res = pcall(hints_for, bufnr, sigs, first, last)
    cb(nil, ok and res or nil)
  end)
end

--- Rebuild the signature index when a file it reads is written: a dummy
--- argument added or renamed changes every call site's hints, and a stale
--- index would show the old names indefinitely. The extensions are the
--- index's own (scan.all_globs, matched case-insensitively as rg matches
--- them), so a written `.inc` or `.F95` invalidates it as surely as a `.f90`.
function M.setup_invalidation()
  local exts = {}
  for _, glob in ipairs(scan.all_globs()) do
    exts[glob:match("^%*%.(.+)$")] = true
  end
  local group = vim.api.nvim_create_augroup("FortranInlayHintCache", { clear = true })
  vim.api.nvim_create_autocmd("BufWritePost", {
    group = group,
    callback = function(ev)
      local name = vim.api.nvim_buf_get_name(ev.buf)
      if exts[name:lower():match("%.([^./]+)$") or ""] then
        M.invalidate(name)
      end
    end,
  })
end

M.setup_invalidation()

return M
