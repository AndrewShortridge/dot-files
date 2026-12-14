-- Quickfixes for the three things that make a Fortran MPI/OpenMP file wrong in
-- a way nothing on this machine reports: no `use omp_lib`, no `include
-- 'mpif.h'`, and a `call MPI_...` missing its mandatory trailing `ierror`.
--
-- WHY THESE ARE CODE ACTIONS AND NOT SNIPPETS
--
-- All three are edits at a position the user cannot see from where the cursor
-- is. The `include` belongs after the last `use` line of a header that may be
-- forty lines up; the `ierror` belongs before a closing paren that may be
-- three continuation lines down. A snippet inserts at the cursor, which is
-- exactly the wrong place in every case.
--
-- WHERE THE OFFER COMES FROM
--
-- Two sources, because clients differ. `params.context.diagnostics` carries
-- whatever the client decided was under the cursor -- which for nvim's
-- vim.lsp.buf.code_action is the diagnostics at the cursor LINE, and for a
-- programmatic buf_request_sync is frequently an empty list. So when the
-- context is empty the analysis is re-run (andrew.fortran.lsp_diagnostics
-- .compute, sharing the cached project signature index with the published
-- diagnostics) and filtered to the requested range. The offer is then the same
-- either way, which is the only way a quickfix is testable without a client.
--
-- WHAT A REQUEST COSTS
--
-- Zed asks for code actions on every cursor move. The text is read from the
-- buffer's document scan (scan.document, kept current edit by edit), the
-- whole-file facts once per change of the buffer, and the MPI scopes only up
-- to the last line a forwarded diagnostic sits on. Scanning the buffer afresh
-- per request held the event loop 0.86-1.0 s on a 102k-line file. An answer
-- that waited on the re-run analysis while the buffer changed is
-- ContentModified: its diagnostics are positioned in text that is gone.
--
-- EVERY ACTION IS A PURE `edit`
--
-- No `command`. A command is a second round trip through the server for an
-- edit that is fully known now, and it is the half of the protocol that nvim
-- applies with the fewest guarantees about ordering. `edit.changes[uri]` is
-- applied by vim.lsp.util.apply_workspace_edit with the client's own offset
-- encoding -- utf-8 here (see andrew.fortran.lsp), so the byte columns the
-- scanner produces need no conversion.
local M = {}

local scan = require("andrew.fortran.scan")
local IH = require("andrew.fortran.lsp_inlayhint")
local D = require("andrew.fortran.lsp_diagnostics")
local lsp = require("andrew.fortran.lsp")
local openmp = require("andrew.fortran.openmp")

M.KIND = "quickfix"

M.TITLE_OMP_LIB = "Add `!$ use omp_lib`"
M.TITLE_MPIF_H = "Add `include 'mpif.h'`"
M.TITLE_IERROR = "Add the missing `ierror` argument"

--- The default name for the status argument when the buffer offers no example.
M.DEFAULT_STATUS = "ierr"

-- ---------------------------------------------------------------------------
-- Buffer facts
-- ---------------------------------------------------------------------------

-- Every question here is asked of the lines that hold a fixed text (a plain
-- find) and only then of a pattern: lowering and matching every line took
-- 57-67 ms per question over 102k lines. Some need the RAW line --
-- `include 'mpif.h'` has its string literal blanked by scan.mask, and
-- `!$ use omp_lib` is a comment to the masker -- the rest read the masked
-- one, whose code is lowercase and whose comments cannot fake an answer.

--- Does the buffer already say `use omp_lib`, as code or behind the `!$`
--- conditional-compilation sentinel (every sentinel holds a `$`)?
---@param lines string[] the raw lines
---@param masked string[] the masked lines
---@return boolean
function M.has_omp_lib(lines, masked)
  for l, line in ipairs(lines) do
    if
      (masked[l]:find("omp_lib", 1, true) or line:find("$", 1, true))
      and line:lower():find("%f[%w_]use%s+omp_lib%f[%W]")
    then
      return true
    end
  end
  return false
end

--- Does the buffer already say `include 'mpif.h'`?
---@param lines string[] the raw lines
---@param masked string[] the masked lines
---@return boolean
function M.includes_mpif_h(lines, masked)
  for l, code in ipairs(masked) do
    if
      code:find("include", 1, true)
      and lines[l]:lower():find("%f[%w_]include%s*['\"]%s*mpif%.h")
    then
      return true
    end
  end
  return false
end

--- Does any unit of the buffer `use mpi` or `use mpi_f08`?
---
--- Delegated to andrew.fortran.lsp_diagnostics so that the spellings the
--- diagnostic recognises (`use :: mpi_f08`, `use mpi, only: ...`) are exactly
--- the spellings that suppress the include quickfix: `include 'mpif.h'` in a
--- buffer that already says `use mpi_f08` would put two bindings of the same
--- names in one scope, which is a hard error. It is the very test
--- D.mpi_scopes binds a unit by, so without such a line every line of the
--- buffer is in `include 'mpif.h'` scope.
---@param masked string[] the masked lines
---@return boolean
function M.uses_mpi_module(masked)
  for _, code in ipairs(masked) do
    if code:find("mpi", 1, true) then
      local one = { code }
      if D.uses_module(one, "mpi") or D.uses_module(one, "mpi_f08") then
        return true
      end
    end
  end
  return false
end

--- Does the buffer carry an OpenMP sentinel at all? Every sentinel holds a
--- `$`.
---@param lines string[] the raw lines
---@param fixed boolean
---@return boolean
function M.has_omp_directive(lines, fixed)
  for _, line in ipairs(lines) do
    if line:find("$", 1, true) and openmp.sentinel(line, fixed) then
      return true
    end
  end
  return false
end

--- Does the buffer reference any MPI name?
---@param masked string[]
---@return boolean
function M.has_mpi_call(masked)
  for _, line in ipairs(masked) do
    if line:find("mpi_", 1, true) and line:find("%f[%w_]mpi_%a") then
      return true
    end
  end
  return false
end

-- ---------------------------------------------------------------------------
-- Where a declaration goes
-- ---------------------------------------------------------------------------

--- Definition kinds that head a scope a declaration can go into.
local HEADER_KINDS =
  { program = true, module = true, submodule = true, subroutine = true, ["function"] = true }

--- The first line that opens a program unit, read down to it alone; 0 when
--- none does.
---@param doc FortranScanDocument
---@return integer
local function first_header(doc)
  for l = 1, doc.n do
    for _, d in ipairs(doc:line(l).defs) do
      if HEADER_KINDS[d.kind] then
        return l
      end
    end
  end
  return 0
end

--- The 1-based line a `use`/`include` statement should be inserted BEFORE.
---
--- After the program/module/subroutine/function header, after any `use` lines
--- already there, and before `implicit none` -- which is the one ordering
--- Fortran actually enforces: a USE statement must precede IMPLICIT, and
--- INCLUDE is expanded in place so it has to sit where its declarations are
--- legal. Blank and comment lines between the `use` statements are walked over
--- but never become the target, so the insertion lands against code.
---@param doc FortranScanDocument
---@return integer lnum 1-based
---@return integer header 1-based (0 when there is none)
function M.insert_point(doc)
  local header = first_header(doc)
  local at = header + 1
  local target = at
  while at <= doc.n do
    local masked = doc.masked[at]
    if masked:match("^%s*use%f[%W]") then
      at = at + 1
      target = at
    elseif masked:match("^%s*$") then
      at = at + 1
    else
      break
    end
  end
  return target, header
end

--- The indentation an inserted statement should carry.
---
--- Fixed form is not a style question: columns 1-6 are reserved, so a
--- statement starts at column 7 and a `!$` sentinel starts at column 1. Free
--- form copies whatever the surrounding code does.
---@param raw table<integer, string|nil> the buffer's lines (M.raw_lines)
---@param target integer
---@param header integer
---@param fixed boolean
---@return string
function M.indent_for(raw, target, header, fixed)
  if fixed then
    return string.rep(" ", 6)
  end
  local ref = raw[target]
  local indent = ref and ref ~= "" and ref:match("^[ \t]*") or ""
  if indent == "" then
    indent = ((header > 0 and raw[header] or ""):match("^[ \t]*") or "") .. "  "
  end
  return indent
end

--- A whole-line insertion at `lnum` (1-based).
---@param uri string
---@param lnum integer
---@param text string
---@return table WorkspaceEdit
local function line_insert(uri, lnum, text)
  local pos = { line = lnum - 1, character = 0 }
  return {
    changes = { [uri] = { { range = { start = pos, ["end"] = pos }, newText = text .. "\n" } } },
  }
end

---@class FortranCodeActionFacts what a buffer's text says, once per change
---@field tick integer the changedtick they were read at
---@field fixed boolean the source form they were read in
---@field omp_lib boolean the `use omp_lib` action is offered
---@field mpif_h boolean the `include 'mpif.h'` action is offered
---@field mpi_module boolean some unit uses `mpi` or `mpi_f08` (M.uses_mpi_module)
---@field target integer M.insert_point's
---@field header integer M.insert_point's

--- The facts of each buffer asked about, for its changedtick then: requests
--- on cursor moves between two edits read them for nothing.
---@type table<integer, FortranCodeActionFacts>
local facts_of = {}

--- The whole-file facts of `ctx`'s buffer, read at most once per change.
---@param ctx FortranCodeActionContext
---@return FortranCodeActionFacts
local function buffer_facts(ctx)
  local facts = facts_of[ctx.bufnr]
  if facts and facts.tick == ctx.tick and facts.fixed == ctx.fixed then
    return facts
  end
  local lines = vim.api.nvim_buf_get_lines(ctx.bufnr, 0, -1, false)
  local masked = ctx.doc.masked
  local target, header = M.insert_point(ctx.doc)
  local mpi_module = M.uses_mpi_module(masked)
  facts = {
    tick = ctx.tick,
    fixed = ctx.fixed,
    omp_lib = M.has_omp_directive(lines, ctx.fixed) and not M.has_omp_lib(lines, masked),
    mpif_h = not mpi_module and M.has_mpi_call(masked) and not M.includes_mpif_h(lines, masked),
    mpi_module = mpi_module,
    target = target,
    header = header,
  }
  facts_of[ctx.bufnr] = facts
  return facts
end

-- ---------------------------------------------------------------------------
-- The status-argument name
-- ---------------------------------------------------------------------------

--- The raw spelling of the last argument of the MPI call at `site`, when the
--- call is correctly formed and that argument is a plain name; else nil.
---@param raw table<integer, string|nil>
---@param masked string[]
---@param site { lname: string, lnum: integer, open: integer }
---@param fixed boolean
---@return string|nil
local function last_argument(raw, masked, site, fixed)
  local entry = D.mpi_subroutine(site.lname)
  if not entry then
    return nil
  end
  local slots, closed = IH.arg_slots(masked, raw, site.lnum, site.open, fixed)
  local _, total = D.arity(entry)
  if not closed or #slots ~= total then
    return nil
  end
  -- nil for a call that takes no arguments.
  local last = slots[#slots]
  if not last or last.empty or not last.text:match("^[%a_][%w_]*$") then
    return nil
  end
  local name = (raw[last.lnum] or ""):sub(last.col, last.col + #last.text - 1)
  return name:match("^[%a_][%w_]*$") and name or nil
end

--- The records of the lines of `doc` that name anything `mpi_...`, in
--- scan_lines' shape: every MPI call site is on one of them, and a plain find
--- skips the rest without reading their records.
---@param doc FortranScanDocument
---@return FortranScan
local function mpi_lines(doc)
  local out = { defs = {}, calls = {}, refs = {}, decls = {}, masked = doc.masked }
  for l, masked in ipairs(doc.masked) do
    if masked:find("mpi_", 1, true) then
      local recs = doc:line(l)
      vim.list_extend(out.defs, recs.defs)
      vim.list_extend(out.calls, recs.calls)
      vim.list_extend(out.refs, recs.refs)
    end
  end
  return out
end

--- What this buffer calls the MPI status argument.
---
--- The most common variable passed LAST to a correctly-formed MPI call, taken
--- from the raw line so the user's own casing survives (`IERR`, `ierr`,
--- `mpi_err` are all real in this corpus). A file with no correct call to copy
--- falls back to `ierr`, which is what every example in the registry uses.
---@param ctx FortranCodeActionContext
---@param sigs table
---@return string
function M.status_name(ctx, sigs)
  local counts, order = {}, {}
  for _, site in ipairs(IH.call_sites(mpi_lines(ctx.doc), sigs)) do
    local name = last_argument(ctx.raw, ctx.doc.masked, site, ctx.fixed)
    if name then
      if counts[name] == nil then
        counts[name] = 0
        order[#order + 1] = name
      end
      counts[name] = counts[name] + 1
    end
  end

  local best, best_n = nil, 0
  for _, name in ipairs(order) do
    if counts[name] > best_n then
      best, best_n = name, counts[name]
    end
  end
  return best or M.DEFAULT_STATUS
end

-- ---------------------------------------------------------------------------
-- The ierror fix
-- ---------------------------------------------------------------------------

--- The edit that adds the missing status argument to the call the diagnostic
--- `d` points at.
---
--- The insertion point is the closing paren reported by arg_slots, NOT the end
--- of the diagnostic's line: a continued call closes somewhere below, and
--- appending to the head line would put the argument inside the first
--- continuation instead of at the end of the list.
---@param ctx FortranCodeActionContext
---@param d table the mpiArgumentCount diagnostic
---@param status string
---@return table|nil WorkspaceEdit
function M.ierror_edit(ctx, d, status)
  local lnum = d.range.start.line + 1
  local name_col = d.range.start.character + 1
  local name_len = d.range["end"].character - d.range.start.character
  local masked = ctx.doc.masked[lnum]
  if not masked or name_len <= 0 then
    return nil
  end
  local open = IH.paren_after(masked, name_col, name_len)
  if not open then
    return nil
  end
  local _, closed, close_lnum, close_col =
    IH.arg_slots(ctx.doc.masked, ctx.raw, lnum, open, ctx.fixed)
  if not closed or not close_lnum then
    return nil
  end
  local pos = { line = close_lnum - 1, character = close_col - 1 }
  return {
    changes = {
      [ctx.uri] = { { range = { start = pos, ["end"] = pos }, newText = ", " .. status } },
    },
  }
end

-- ---------------------------------------------------------------------------
-- Assembly
-- ---------------------------------------------------------------------------

--- Is this diagnostic an "ierror is missing" report?
---@param d table
---@return boolean
local function is_ierror(d)
  local data = d and d.data
  if type(data) ~= "table" or data.rule ~= "mpiArgumentCount" then
    return false
  end
  local missing = data.missing
  return type(missing) == "table" and #missing == 1 and tostring(missing[1]):lower() == "ierror"
end

--- Drop diagnostics that repeat a (code, range) already seen.
---
--- Both sources can produce the same report: a client that forwards the OpenMP
--- warning still leaves `ierror_diags` empty, which sends the provider down the
--- re-derivation path, which recomputes that same warning. Two entries in one
--- action's `diagnostics` array is one underline claimed twice -- nvim then
--- counts the action as fixing two problems.
---@param list table[]
---@return table[]
local function dedupe(list)
  local seen, out = {}, {}
  for _, d in ipairs(list) do
    local r = d.range or {}
    local s, e = r.start or {}, r["end"] or {}
    local key = table.concat({
      tostring(d.code),
      s.line or -1,
      s.character or -1,
      e.line or -1,
      e.character or -1,
    }, ":")
    if not seen[key] then
      seen[key] = true
      out[#out + 1] = d
    end
  end
  return out
end

--- Diagnostics from `list` whose start line lies inside `range`.
---@param list table[]
---@param range table|nil
---@return table[]
local function in_range(list, range)
  if not range or not range.start then
    return list
  end
  local first = range.start.line
  local last = (range["end"] or range.start).line
  local out = {}
  for _, d in ipairs(list) do
    local line = d.range and d.range.start and d.range.start.line
    if line and line >= first and line <= last then
      out[#out + 1] = d
    end
  end
  return out
end

---@class FortranCodeActionContext
---@field uri string
---@field bufnr integer
---@field tick integer the buffer's changedtick when the request arrived
---@field doc FortranScanDocument the buffer's scan at `tick`
---@field raw table<integer, string|nil> its lines, read on first use (M.raw_lines)
---@field fixed boolean
---@field omp_diags table[]
---@field ierror_diags table[]

--- Sort the diagnostics of `list` this module fixes into `ctx`.
---@param ctx FortranCodeActionContext
---@param list table[]
local function take_diagnostics(ctx, list)
  for _, d in ipairs(list) do
    if is_ierror(d) then
      ctx.ierror_diags[#ctx.ierror_diags + 1] = d
    elseif type(d.data) == "table" and d.data.rule == "ompDirectiveWithoutFlag" then
      ctx.omp_diags[#ctx.omp_diags + 1] = d
    end
  end
end

--- The `use omp_lib` action, when the buffer has a directive and no omp_lib.
---@param ctx FortranCodeActionContext
---@param facts FortranCodeActionFacts
---@return table|nil
local function omp_lib_action(ctx, facts)
  if not facts.omp_lib then
    return nil
  end
  local indent = M.indent_for(ctx.raw, facts.target, facts.header, ctx.fixed)
  -- The sentinel MUST be in column 1 in fixed form, so the statement is
  -- pushed to column 7 by padding after `!$` rather than by indenting it.
  local text = ctx.fixed and ("!$" .. string.rep(" ", 4) .. "use omp_lib")
    or (indent .. "!$ use omp_lib")
  return {
    title = M.TITLE_OMP_LIB,
    kind = M.KIND,
    isPreferred = true,
    diagnostics = #ctx.omp_diags > 0 and ctx.omp_diags or nil,
    edit = line_insert(ctx.uri, facts.target, text),
  }
end

--- The `include 'mpif.h'` action, when the buffer calls MPI with no binding.
---@param ctx FortranCodeActionContext
---@param facts FortranCodeActionFacts
---@return table|nil
local function mpif_h_action(ctx, facts)
  if not facts.mpif_h then
    return nil
  end
  local indent = M.indent_for(ctx.raw, facts.target, facts.header, ctx.fixed)
  return {
    title = M.TITLE_MPIF_H,
    kind = M.KIND,
    isPreferred = true,
    edit = line_insert(ctx.uri, facts.target, indent .. "include 'mpif.h'"),
  }
end

--- One `ierror` action per missing-ierror diagnostic that has an edit.
---@param ctx FortranCodeActionContext
---@param sigs table<string, table>
---@param out table[] the actions, appended to
local function ierror_actions(ctx, sigs, out)
  if #ctx.ierror_diags == 0 then
    return
  end
  local status = M.status_name(ctx, sigs)
  for _, d in ipairs(ctx.ierror_diags) do
    local edit = M.ierror_edit(ctx, d, status)
    if edit then
      out[#out + 1] = {
        title = M.TITLE_IERROR,
        kind = M.KIND,
        isPreferred = true,
        diagnostics = { d },
        edit = edit,
      }
    end
  end
end

--- Keep only the client's `ierror` diagnostics in `include 'mpif.h'` scope.
--- Only the F77 binding has an `ierror` to add: `use mpi_f08` makes it
--- OPTIONAL, and under `use mpi` the compiler owns the report. A stale
--- mpiArgumentCount forwarded by the client must not resurrect the offer in
--- either scope.
---
--- In a buffer no unit of which uses an MPI module every line is in
--- `include 'mpif.h'` scope. Otherwise a line's scope is decided by the lines
--- above it alone, so the scopes are read down to the last diagnostic's line
--- and no further.
---@param ctx FortranCodeActionContext
local function keep_mpif_h_scope(ctx)
  local last = 0
  for _, d in ipairs(ctx.ierror_diags) do
    last = math.max(last, d.range.start.line + 1)
  end
  if last == 0 or not buffer_facts(ctx).mpi_module then
    return
  end
  local doc = ctx.doc
  local scopes = D.mpi_scopes(vim.list_slice(doc.masked, 1, last), doc:defs(1, last))
  ctx.ierror_diags = vim.tbl_filter(function(d)
    return scopes[d.range.start.line + 1] == "mpif.h"
  end, ctx.ierror_diags)
end

--- The answer, once every diagnostic input is in hand.
---@param ctx FortranCodeActionContext
---@return table[]
local function build_actions(ctx)
  ctx.ierror_diags = dedupe(ctx.ierror_diags)
  ctx.omp_diags = dedupe(ctx.omp_diags)
  -- The signature index is only needed to pick the status name, and
  -- call_sites over a seeded MPI table answers that without touching ripgrep.
  local sigs = {}
  local ok, mpi = pcall(require, "andrew.fortran.mpi")
  if ok then
    mpi.seed(sigs)
  end
  local facts = buffer_facts(ctx)
  local out = {}
  out[#out + 1] = omp_lib_action(ctx, facts)
  out[#out + 1] = mpif_h_action(ctx, facts)
  ierror_actions(ctx, sigs, out)
  return out
end

--- The lines of loaded buffer `bufnr`, each read from it on first use: the
--- actions read a handful, and reading all 102k cost 8 ms a request.
---@param bufnr integer
---@return table<integer, string|nil>
function M.raw_lines(bufnr)
  return setmetatable({}, {
    __index = function(raw, l)
      local line = vim.api.nvim_buf_get_lines(bufnr, l - 1, l, false)[1]
      rawset(raw, l, line)
      return line
    end,
  })
end

--- The re-run analysis is in: answer from it, unless the buffer changed
--- while it ran -- its diagnostics are positioned in the old text.
---@param ctx FortranCodeActionContext
---@param range table|nil the request's
---@param cb fun(err: table|nil, result: table[]|nil)
---@return fun(diags: table[])
local function on_analysis(ctx, range, cb)
  return function(diags)
    if not vim.api.nvim_buf_is_loaded(ctx.bufnr) then
      return cb(nil, nil)
    end
    if vim.api.nvim_buf_get_changedtick(ctx.bufnr) ~= ctx.tick then
      return cb({
        code = vim.lsp.protocol.ErrorCodes.ContentModified,
        message = "the document changed while its code actions were computed",
      }, nil)
    end
    take_diagnostics(ctx, in_range(diags, range))
    cb(nil, build_actions(ctx))
  end
end

--- textDocument/codeAction. A document the client has not opened answers
--- nothing; its file is never read.
---@param params table
---@param cb fun(err: table|nil, result: table[]|nil)
function M.actions(params, cb)
  local bufnr = lsp.request_buffer(params)
  if not bufnr then
    return cb(nil, nil)
  end
  local doc = scan.document(bufnr)
  ---@type FortranCodeActionContext
  local ctx = {
    uri = params.textDocument.uri,
    bufnr = bufnr,
    tick = vim.api.nvim_buf_get_changedtick(bufnr),
    doc = doc,
    raw = M.raw_lines(bufnr),
    fixed = doc.fixed,
    omp_diags = {},
    ierror_diags = {},
  }
  take_diagnostics(ctx, (params.context or {}).diagnostics or {})
  keep_mpif_h_scope(ctx)
  if #ctx.ierror_diags > 0 then
    -- The client already told us what is wrong.
    return cb(nil, build_actions(ctx))
  end

  -- No usable context: re-derive the diagnostics for this buffer and keep the
  -- ones inside the requested range, so `vim.lsp.buf.code_action` on the call
  -- line offers the fix whether or not the client forwards diagnostics.
  D.compute(bufnr, on_analysis(ctx, params.range, cb))
end

return M
