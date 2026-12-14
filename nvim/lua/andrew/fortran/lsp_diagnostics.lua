-- Pushed diagnostics for the Fortran mistakes nothing else on this machine
-- reports: neither the compiler (the fortran_compiler server, as in Helix)
-- nor fortitude.
--
-- WHY THESE RULES AND NOTHING ELSE
--
-- The selection rule is SILENCE: a rule earns its place only when no compiler
-- or linter here would say anything about the mistake. gfortran already
-- reports everything it can see, and fortitude everything it lints, so a rule
-- that duplicates either is pure noise. The rules, in the order analyse runs
-- them:
--
--   1. ompDirectiveWithoutFlag and 2. mpiArgumentCount, below.
--   3. ompDefaultNone -- a `!$omp parallel` region without `default(none)`.
--      Every variable it does not list is SHARED, including a local the
--      compiler gave implicit SAVE; CP2K makes the clause mandatory and
--      Clerman & Spector (rule 162) recommend it for every region.
--   4. ompCriticalUnnamed -- an unnamed `!$omp critical`. All unnamed
--      critical sections in a program share ONE lock (CP2K: give each a name).
--   5. moduleFileName -- no module or program in the file is named after the
--      file: the one naming rule every style guide shares.
--   6. moduleNaming / typeNaming / kindNaming -- names that miss the project's
--      convention, when one is configured (M.configure, vim.g.fortran_naming).
--   7. mpiReservedName -- a name of your own beginning `MPI_` or `PMPI_`, a
--      prefix the MPI standard reserves for the library.
--
-- Rules 1 and 2 are the original pair, and the reasoning they were built on:
--
--   * `!$OMP PARALLEL DO` without -fopenmp is an ordinary comment. The file
--     compiles, the tests pass, and the loop runs single-threaded forever.
--     There is no warning available anywhere: to gfortran it is a comment, and
--     a comment is not something a compiler remarks on. Hence `tags = {1}`
--     (DiagnosticTag.Unnecessary) -- the line really is dead code as built.
--   * `call MPI_Comm_rank(MPI_COMM_WORLD, rank)` is a legal external call with
--     two arguments. The F77 `mpif.h` binding has no explicit interface, so
--     nothing checks the count; MPI then writes its status through a dummy
--     that was never passed and the program corrupts a stack slot or crashes
--     somewhere unrelated. `-fallow-argument-mismatch` -- which this config
--     sets deliberately, because the typeless MPI buffers need it (see
--     fortran_compiler in lsp/lspconfig.lua) -- demotes even the accidental
--     cross-call check to a warning. The interface data to catch it properly
--     is already in the registry, generated from the installed `mpi.mod`.
--     The rule is gated on the binding in SCOPE at the call (M.mpi_scopes):
--     it reports only under the F77 binding. `use mpi` gives every call an
--     explicit interface, so
--     gfortran reports a short call itself and a second report would be the
--     duplicate this module exists to avoid; `use mpi_f08` makes `ierror`
--     optional, so the same call is correct there (design §A1's binding_note).
--
-- PUSHED, NOT PULLED
--
-- The server hands each notification a `publish(uri, diagnostics)` bound to
-- `dispatchers.notification("textDocument/publishDiagnostics", ...)`. That is
-- the only route by which `codeDescription.href` survives: nvim's
-- vim/lsp/diagnostic.lua stashes the whole raw LSP diagnostic under
-- `user_data.lsp`, which is where lspconfig.lua's float `format` and
-- <leader>cH read the href from. A pull-model handler returning the same table
-- would lose it.
--
-- WHEN IT RUNS
--
-- didOpen and didSave only -- never on a keystroke. Rule 2 needs the
-- ripgrep-backed project signature index (to tell the standard binding from a
-- project's own `MPI_SEND` wrapper), and that is a subprocess. The index is
-- shared with andrew.fortran.lsp_inlayhint and built at most once per root, so
-- a save costs one buffer scan and no I/O at all. The scan runs in slices
-- (SLICING below), so requests are answered while it runs.
local M = {}

local lsp = require("andrew.fortran.lsp")
local openmp = require("andrew.fortran.openmp")
local scan = require("andrew.fortran.scan")
local IH = require("andrew.fortran.lsp_inlayhint")
local slice = require("andrew.fortran.slice")

-- SLICING. An analysis runs in slices (andrew.fortran.slice) and publishes
-- when it completes. Run whole, it held the stdio server after every didOpen
-- and didSave, and every request waited behind it: a hover sent every 20 ms
-- waited up to 0.29 s at 20k lines and 1.2 s at 100k; sliced, at most 0.04 s
-- and 0.09 s (the rest is the mirror's didOpen and the project index rebuild,
-- not this analysis). Each loop over the lines calls `pause` once per line. A
-- synchronous caller (a spec, M.analyse with no `opts.pause`) runs the same
-- code path, so the sliced result is the whole one;
-- tests/fortran_lsp_diagnostics_spec.lua compares the two.

--- The `source` field of every diagnostic here, matching the server name.
M.SOURCE = "fortran-extras"

--- Rule name -> LSP DiagnosticSeverity.
M.SEVERITY = {
  ompDirectiveWithoutFlag = 2,
  mpiArgumentCount = 1,
  ompDefaultNone = 2,
  ompCriticalUnnamed = 2,
  moduleFileName = 2,
  moduleNaming = 2,
  typeNaming = 2,
  kindNaming = 2,
  mpiReservedName = 2,
}

--- LSP DiagnosticTag.Unnecessary.
M.TAG_UNNECESSARY = 1

--- The rule reference the hrefs point into, relative to the config directory.
M.DOC = "doc/fortran-extras.md"

--- Rules documented under one shared heading, and that heading's anchor.
local SHARED_ANCHOR = {
  moduleNaming = "modulenaming-typenaming-kindnaming",
  typeNaming = "modulenaming-typenaming-kindnaming",
  kindNaming = "modulenaming-typenaming-kindnaming",
}

--- The documentation URL for a rule.
---
--- ONE template, like basedpyright's getDocumentationUrlForDiagnostic
--- (languageServerBase.ts:2020-2027): `<website>/#<rule>`. Ours is a local
--- file because the rules are local; `vim.ui.open` (bound to <leader>cH in
--- lspconfig.lua) opens a `file://` URL as happily as an https one. The anchor
--- is the LOWERCASED rule name because that is what a markdown renderer makes
--- of a `## ompDirectiveWithoutFlag` heading -- except for the three naming
--- rules, which share one section and so its anchor.
---@param code string
---@return string
function M.href(code)
  local anchor = SHARED_ANCHOR[code] or code:lower()
  return ("file://%s/%s#%s"):format(vim.fn.stdpath("config"), M.DOC, anchor)
end

-- ---------------------------------------------------------------------------
-- Which modules a buffer has in scope
-- ---------------------------------------------------------------------------

--- Does `stmt` open with a USE of module `mod`?
---
--- Every spelling the standard allows: `use mpi_f08`, `use :: mpi_f08`,
--- `use, intrinsic :: omp_lib`, and any of them with a trailing `, only: ...`
--- rename list. The `%f[^%w_]` frontier is what keeps `omp_lib` from matching
--- `omp_lib_kinds` and `mpi` from matching `mpi_f08`: Lua's `%w` is
--- alphanumerics only, so the frontier has to name `_` as part of the word
--- itself. Fortran is case-insensitive, so the caller passes a LOWERCASED line.
---@param stmt string a lowercased line (or the tail of one)
---@param mod string lowercase module name
---@return boolean
local function use_of(stmt, mod)
  return stmt:match("^%s*use%s+" .. mod .. "%f[^%w_]") ~= nil
    or stmt:match("^%s*use%s*::%s*" .. mod .. "%f[^%w_]") ~= nil
    or stmt:match("^%s*use%s*,[^:]*::%s*" .. mod .. "%f[^%w_]") ~= nil
end

--- Does any line of the buffer `use` module `mod`?
---@param lines string[]
---@param mod string lowercase module name
---@return boolean
function M.uses_module(lines, mod)
  for _, line in ipairs(lines) do
    if use_of(line:lower(), mod) then
      return true
    end
  end
  return false
end

--- The binding of a unit bound to `current` so far, after its statement
--- `stmt` (lowercased): `use mpi_f08` wins over `use mpi`.
---@param current string
---@param stmt string
---@return string
local function bind(current, stmt)
  if use_of(stmt, "mpi_f08") then
    return "mpi_f08"
  elseif use_of(stmt, "mpi") and current ~= "mpi_f08" then
    return "mpi"
  end
  return current
end

--- The MPI binding in scope on each line of a scanned buffer.
---
---   "mpif.h"  no MPI module in scope: the F77 binding (`include 'mpif.h'`,
---             or nothing at all). No explicit interface, so nothing checks a
---             call's argument count -- rule 2's whole territory.
---   "mpi"     `use mpi`: the module's explicit interfaces make the compiler
---             check every call (Open MPI's covers the choice-buffer routines
---             too: `MPI_Send` without `ierror` is gfortran's "Missing actual
---             argument"), so rule 2 stands down rather than repeat it.
---   "mpi_f08" `use mpi_f08`: the trailing `ierror` is OPTIONAL (MPI-3.0
---             §17.1.6, and every entry's `binding_note`), so a call without
---             it is correct.
---
--- A USE binds its program unit and every procedure that unit CONTAINS (host
--- association), not its siblings: one file routinely holds a `use mpi` module
--- beside an `include 'mpif.h'` subroutine, and judging the file as a whole
--- either silenced the F77 calls or reported the module's. Units are the ones
--- scan.nesting_depths counts. A unit with both modules in scope reads as
--- `mpi_f08`: being permissive costs a missed report, being strict costs a
--- false Error on legal code.
---
--- `masked_lines` are scan.mask's output, lowercase already (scan.mask_from
--- lowers every code byte and blanks the rest), so a line is handed to `bind`
--- only when it holds `use` at all: binding every line cost 180 of the
--- 257 ms this took over 102k lines.
---@param masked_lines string[] scan.scan_lines(...).masked, or a document's
---@param defs table[] scan.scan_lines(...).defs
---@param pause fun()|nil called once per line (see SLICING)
---@return table<integer, string> binding per line number
function M.mpi_scopes(masked_lines, defs, pause)
  pause = pause or slice.noop
  local depths = scan.nesting_depths(masked_lines, defs, pause)
  local open = {} ---@type string[] binding of each open unit, outermost first
  local bindings = {}
  for lnum, masked in ipairs(masked_lines) do
    pause()
    local depth = depths[lnum]
    while #open > depth do
      open[#open] = nil
    end
    while #open < depth do
      open[#open + 1] = open[#open] or "mpif.h"
    end
    if depth > 0 and masked:find("use", 1, true) then
      open[depth] = bind(open[depth], masked)
    end
    bindings[lnum] = open[depth] or "mpif.h"
  end
  return bindings
end

-- ---------------------------------------------------------------------------
-- Is this project built with -fopenmp?
-- ---------------------------------------------------------------------------

--- Build files read to answer it. A handful of small files at the project
--- root, read with readfile -- NOT a ripgrep pass, which would run on every
--- save of every .f90 to answer a question whose inputs change once a year.
M.BUILD_FILES =
  { "Makefile", "GNUmakefile", "makefile", "makefile.in", "CMakeLists.txt", "fpm.toml" }

--- Globs of further build fragments at the root.
M.BUILD_GLOBS = { "*.mk" }

local openmp_cache = {}

--- Drop the cached answer for `root` (or every root).
---@param root string|nil
function M.invalidate_openmp(root)
  if root then
    openmp_cache[root] = nil
  else
    openmp_cache = {}
  end
end

--- Does this project compile with OpenMP enabled?
---
--- Precedence:
---   1. `vim.g.fortran_openmp` when set -- the escape hatch, and the documented
---      way to silence the rule for a tree whose build system this cannot see
---      (a module file, a CI script, an IDE project).
---   2. The build files at the root, matched on the substring `openmp`, which
---      covers `-fopenmp`, `-qopenmp`, `FOPENMP=`, `find_package(OpenMP)` and
---      `OpenMP_Fortran_FLAGS` in one test.
---   3. NOT built with it. That asymmetry is the point of the rule: the
---      hazardous state is the default one, and a project with no build file
---      this understands is precisely where a directive is most likely to be
---      silently ignored.
---@param root string
---@return boolean
function M.openmp_enabled(root)
  local g = vim.g.fortran_openmp
  if g ~= nil then
    return g == true or g == 1
  end
  local cached = openmp_cache[root]
  if cached ~= nil then
    return cached
  end

  local paths = {}
  for _, name in ipairs(M.BUILD_FILES) do
    paths[#paths + 1] = root .. "/" .. name
  end
  for _, glob in ipairs(M.BUILD_GLOBS) do
    vim.list_extend(paths, vim.fn.glob(root .. "/" .. glob, false, true))
  end

  local found = false
  for _, path in ipairs(paths) do
    if vim.fn.filereadable(path) == 1 then
      local ok, content = pcall(vim.fn.readfile, path)
      if ok and type(content) == "table" then
        for _, line in ipairs(content) do
          if line:lower():find("openmp", 1, true) then
            found = true
            break
          end
        end
      end
    end
    if found then
      break
    end
  end

  openmp_cache[root] = found
  return found
end

-- ---------------------------------------------------------------------------
-- Rule 1 -- ompDirectiveWithoutFlag
-- ---------------------------------------------------------------------------

--- The OpenMP sentinel on `line` as the range this rule underlines.
---
--- Which lines carry one, and of which kind, is openmp.sentinel's answer --
--- the one recogniser the highlighter, hover and completion share, so an
--- OpenACC `!$acc` line is not OpenMP here either. Read from the RAW line on
--- purpose: scan.mask blanks everything from `!` onwards, which is exactly
--- what makes the rest of this module safe and exactly what would make this
--- rule see nothing.
---@param line string
---@param fixed boolean|nil
---@return { col: integer, len: integer, kind: string }|nil col/len are 1-based bytes
local function omp_span(line, fixed)
  local kind, send = openmp.sentinel(line, fixed)
  if not kind or not send then
    return nil
  end
  local col = send - 1
  local len = kind == "directive" and 5 or 2
  -- Extend the range over the directive word, so the underline lands on
  -- `!$OMP PARALLEL` rather than on a bare sentinel nobody can see.
  local gap, word = line:sub(col + len):match("^([ \t]*)([%a_][%w_]*)")
  if word then
    len = len + #gap + #word
  end
  return { col = col, len = len, kind = kind }
end

--- Is this conditional-compilation line the `!$ use omp_lib` idiom?
---
--- `!$ use omp_lib` is the ONE conditional line that is supposed to be a
--- comment without the flag: it is how a file stays compilable both ways, and
--- it is exactly what the "Add `!$ use omp_lib`" quickfix inserts. Reporting
--- it would mean the quickfix creates a fresh instance of the warning it just
--- fixed, one line above the old one.
---@param line string raw line
---@param s table the span omp_span returned for it
---@return boolean
function M.is_omp_lib_guard(line, s)
  if s.kind ~= "conditional" then
    return false
  end
  local stmt = line:sub(s.col + 2):lower()
  return use_of(stmt, "omp_lib") or use_of(stmt, "omp_lib_kinds")
end

--- The message for one sentinel kind.
---@param kind string
---@return string
local function omp_message(kind)
  if kind == "directive" then
    return "`!$OMP` directive in a project built without -fopenmp; it is a comment and the loop runs single-threaded"
  end
  return "`!$` conditional-compilation line in a project built without -fopenmp; "
    .. "it is a comment and the statement never runs"
end

-- ---------------------------------------------------------------------------
-- Rule 2 -- mpiArgumentCount
-- ---------------------------------------------------------------------------

local mpi_origin = nil

--- The registry entry for an MPI SUBROUTINE with a known interface, or nil.
---
--- Functions are excluded outright: `t = MPI_Wtime()` takes no arguments and a
--- count rule on a function reference cannot tell a call from an array
--- section. Only the `mpi` half of the registry qualifies -- the OpenMP
--- runtime has explicit interfaces in `omp_lib`, so gfortran already checks it
--- and a second opinion here would only ever be wrong.
---@param lname string lowercase name
---@return table|nil entry
function M.mpi_subroutine(lname)
  local ok, registry = pcall(require, "andrew.fortran.registry")
  if not ok then
    return nil
  end
  if not mpi_origin then
    mpi_origin = registry.names()
  end
  if mpi_origin[lname] ~= "mpi" then
    return nil
  end
  local e = registry.get(lname)
  if not e or e.kind ~= "subroutine" or type(e.interface) ~= "table" or #e.interface == 0 then
    return nil
  end
  return e
end

--- How many arguments the binding accepts: every dummy, and the mandatory
--- prefix. The registry is generated from `mpi.mod`, the `mpi` binding, which
--- has no optional dummies at all -- the range exists so that a regenerated
--- registry carrying optionals cannot start reporting false errors.
---
--- `binding` is the call's scope from M.mpi_scopes. Under `mpi_f08` the
--- trailing `ierror` is optional, so the same generated interface accepts
--- one fewer argument; the data does not change, the binding in scope does.
---@param entry table
---@param binding string|nil "mpif.h" (default) or "mpi_f08"
---@return integer required, integer total
function M.arity(entry, binding)
  local total = #entry.interface
  local required = total
  for i, d in ipairs(entry.interface) do
    if d.optional then
      required = i - 1
      break
    end
  end
  if binding == "mpi_f08" and total > 0 then
    local last = (entry.interface[total].name or ""):lower()
    if last == "ierror" or last == "ierr" then
      required = math.min(required, total - 1)
    end
  end
  return required, total
end

--- The message for a wrong argument count.
---
--- The F77 binding is named `mpi`: its counts are the `mpi` module's
--- interface (the registry is generated from `mpi.mod`), which is the
--- standard section the user has to read.
---@param entry table
---@param given integer
---@param missing string[]
---@param binding string the binding in scope at the call ("mpif.h" or "mpi_f08")
---@return string
local function mpi_message(entry, given, missing, binding)
  local required, total = M.arity(entry, binding)
  local expects = ("%d %s"):format(total, total == 1 and "argument" or "arguments")
  if required ~= total then
    expects = ("%d or %d arguments"):format(required, total)
  end
  local msg = ("%s expects %s in the `%s` binding, %d given"):format(
    entry.name or entry.kind,
    expects,
    binding == "mpif.h" and "mpi" or binding,
    given
  )
  if #missing > 0 then
    local quoted = {}
    for i, name in ipairs(missing) do
      quoted[i] = "`" .. name .. "`"
    end
    msg = msg
      .. " — "
      .. table.concat(quoted, ", ")
      .. (#missing == 1 and " is mandatory" or " are mandatory")
  end
  return msg
end

--- Start column (1-based) of the callee name whose `(` is at `open`.
---@param masked string
---@param open integer
---@return integer|nil
local function callee_start(masked, open)
  return masked:sub(1, open - 1):match("()[%a_][%w_]*%s*$")
end

--- One diagnostic of rule `code` on a single line.
---@param code string
---@param lnum integer 1-based
---@param col integer 1-based start byte
---@param len integer bytes covered
---@param message string
---@param data table|nil extra `data` fields
---@return table
local function diagnostic(code, lnum, col, len, message, data)
  local d = { rule = code }
  for k, v in pairs(data or {}) do
    d[k] = v
  end
  return {
    range = {
      start = { line = lnum - 1, character = col - 1 },
      ["end"] = { line = lnum - 1, character = col - 1 + len },
    },
    severity = M.SEVERITY[code],
    source = M.SOURCE,
    code = code,
    codeDescription = { href = M.href(code) },
    message = message,
    data = d,
  }
end

-- ---------------------------------------------------------------------------
-- Rules 3 and 4 -- ompDefaultNone, ompCriticalUnnamed
-- ---------------------------------------------------------------------------

--- The part of a directive line after `!$omp`, without a trailing comment.
---
--- A directive may end in an ordinary comment (`!$omp parallel do  ! hot
--- loop`); its `!` starts outside any quote. Directives hold no strings in
--- practice, but a quoted `!` costs nothing to respect.
---@param body string
---@return string
local function strip_comment(body)
  local quote
  for i = 1, #body do
    local c = body:sub(i, i)
    if quote then
      if c == quote then
        quote = nil
      end
    elseif c == "'" or c == '"' then
      quote = c
    elseif c == "!" then
      return body:sub(1, i - 1)
    end
  end
  return body
end

--- The text after the sentinel of a directive line, `body`, without its
--- leading continuation mark, and whether it continues the directive above.
---@param body string
---@param fixed boolean
---@param open boolean whether the directive above may continue here
---@return string body
---@return boolean continues
local function directive_body(body, fixed, open)
  if not open then
    return body, false
  elseif fixed then
    local c6 = body:sub(1, 1)
    if c6 ~= "" and c6 ~= " " and c6 ~= "0" then
      return body:sub(2), true
    end
    return body, false
  end
  return (body:gsub("^%s*&", "", 1)), true
end

--- `body` without a free-form trailing `&`, and whether the next sentinel
--- line may continue it. Only this line's own text is read: trimming the
--- directive's accumulated text instead made a chain of N continuation lines
--- cost O(N^2).
---@param body string
---@param fixed boolean
---@return string body
---@return boolean open
local function continuation_mark(body, fixed)
  if fixed then
    return body, true -- a fixed-form continuation is marked on the NEXT line
  end
  local amp = body:find("&%s*$")
  if amp then
    return body:sub(1, amp - 1), true
  end
  return body, false
end

--- Every OpenMP directive of the file as one statement.
---
--- A directive continues the way any statement does: free form ends the line
--- with `&` and starts the next sentinel line with an optional `&`; fixed form
--- puts a character other than blank or `0` in column 6 of the next sentinel
--- line (`c$omp+private(i)`). The clauses can therefore sit lines below the
--- directive name, and a rule that read one line would report a region whose
--- `default(none)` is on its second line.
---@param lines string[]
---@param fixed boolean
---@param pause fun()|nil called once per line (see SLICING)
---@return { lnum: integer, col: integer, len: integer, text: string }[] text lowercased, after the sentinel
function M.directives(lines, fixed, pause)
  pause = pause or slice.noop
  local out = {}
  -- The pieces of each directive, joined once at the end: appending each
  -- continuation line to the text so far copied it once per line.
  local parts = {} ---@type string[][]
  local open = false -- whether the last line was a directive that may continue
  for lnum, line in ipairs(lines) do
    pause()
    local s = omp_span(line, fixed)
    if not (s and s.kind == "directive") then
      open = false
    else
      local body, continues = directive_body(line:sub(s.col + 5), fixed, open)
      body, open = continuation_mark(strip_comment(body):lower(), fixed)
      if continues then
        local pieces = parts[#parts]
        pieces[#pieces + 1] = body
      else
        out[#out + 1] = { lnum = lnum, col = s.col, len = s.len }
        parts[#out] = { body }
      end
    end
  end
  for k, d in ipairs(out) do
    d.text = table.concat(parts[k], " ")
  end
  return out
end

--- Words that make up a directive NAME (`target teams distribute parallel do
--- simd`), as opposed to the clauses after it.
local DIRECTIVE_WORDS = {
  target = true,
  teams = true,
  distribute = true,
  parallel = true,
  ["do"] = true,
  simd = true,
  sections = true,
  workshare = true,
  loop = true,
  masked = true,
  master = true,
  taskloop = true,
}

--- The directive name's words, in order: `parallel do` for
--- `parallel do private(i) schedule(static)`.
---@param text string lowercased directive text after the sentinel
---@return string[]
local function directive_words(text)
  local words = {}
  local pos = 1
  while true do
    local _, e, word = text:find("^%s*([%a_][%w_]*)", pos)
    if not word then
      break
    end
    -- The first word always counts (`end`, `critical`, `barrier`, `parallel`);
    -- a later one only while the name is a compound of construct words.
    local compound = DIRECTIVE_WORDS[words[1]] or words[1] == "end"
    if #words > 0 and not (compound and DIRECTIVE_WORDS[word]) then
      break
    end
    words[#words + 1] = word
    pos = e + 1
    if text:find("^%s*[%(,]", pos) then
      break -- a clause's argument list or a clause separator: the name is over
    end
  end
  return words
end

--- Rules 3 and 4 over the file's directives.
---@param lines string[]
---@param fixed boolean
---@param out table[] accumulator
---@param pause fun() called once per line (see SLICING)
local function openmp_scoping(lines, fixed, out, pause)
  for _, d in ipairs(M.directives(lines, fixed, pause)) do
    local words = directive_words(d.text)
    if words[1] ~= "end" then
      if
        vim.tbl_contains(words, "parallel") and not d.text:find("%f[%w_]default%s*%(%s*none%s*%)")
      then
        out[#out + 1] = diagnostic(
          "ompDefaultNone",
          d.lnum,
          d.col,
          d.len,
          "`!$omp "
            .. table.concat(words, " ")
            .. "` without `default(none)`: "
            .. "every variable it does not list is shared between the threads"
        )
      end
      if words[1] == "critical" and not d.text:find("^%s*critical%s*%(") then
        out[#out + 1] = diagnostic(
          "ompCriticalUnnamed",
          d.lnum,
          d.col,
          d.len,
          "unnamed `!$omp critical`: every unnamed critical section in the program shares one lock; "
            .. "name it, `!$omp critical (name)`"
        )
      end
    end
  end
end

-- ---------------------------------------------------------------------------
-- Rule 5 -- moduleFileName
-- ---------------------------------------------------------------------------

--- No module or program in the file is named after the file.
---
--- Submodules are left out: their files follow the parent (`foo.f90`,
--- `foo_impl.f90`) by every convention that names them at all. A file with
--- several modules gets fortitude's S211; this rule only asks that ONE of
--- them owns the file name, so the two never report the same thing.
---@param defs table[] scan.scan_lines(...).defs
---@param path string|nil the file's path
---@param out table[] accumulator
local function module_file_name(defs, path, out)
  if not path or path == "" then
    return
  end
  local base = vim.fn.fnamemodify(path, ":t:r"):lower()
  local units = {}
  for _, def in ipairs(defs) do
    if def.kind == "module" or def.kind == "program" then
      if def.lname == base then
        return
      end
      units[#units + 1] = def
    end
  end
  local first = units[1]
  if first then
    local file = vim.fn.fnamemodify(path, ":t")
    out[#out + 1] = diagnostic(
      "moduleFileName",
      first.lnum,
      first.col,
      #first.lname,
      ("%s `%s` is in file `%s`; name the file `%s.%s`"):format(
        first.kind,
        first.name,
        file,
        first.lname,
        vim.fn.fnamemodify(path, ":e")
      ),
      { expected = first.lname }
    )
  end
end

-- ---------------------------------------------------------------------------
-- Rule 6 -- moduleNaming, typeNaming, kindNaming
-- ---------------------------------------------------------------------------

--- The naming convention handed over by the editor (M.configure); nil until
--- one is.
local configured_naming = nil

--- Take the editor's settings: `{ naming = { module = {...}, type = {...},
--- kind = {...} } }`, each a list of Lua patterns of which a lowercased name
--- must match at least one. The stdio host calls this with its
--- initializationOptions.
---@param options table|nil
function M.configure(options)
  configured_naming = type(options) == "table"
      and type(options.naming) == "table"
      and options.naming
    or nil
end

--- The naming convention in force: the editor's, else `vim.g.fortran_naming`,
--- else none (rule 6 off).
---@return table|nil
function M.naming()
  if configured_naming then
    return configured_naming
  end
  local g = vim.g.fortran_naming
  return type(g) == "table" and g or nil
end

--- Does `lname` match one of `patterns`? A malformed pattern matches nothing
--- rather than taking the whole server down.
---@param lname string
---@param patterns string[]
---@return boolean
local function matches_any(lname, patterns)
  for _, p in ipairs(patterns) do
    local ok, hit = pcall(string.find, lname, p)
    if ok and hit then
      return true
    end
  end
  return false
end

--- The value a declared name is given: what follows `name =` on its line.
---@param masked string lowercased masked line
---@param col integer 1-based column of the name
---@param lname string
---@return string|nil
local function initialiser(masked, col, lname)
  return masked:sub(col + #lname):match("^%s*=%s*(.*)")
end

--- Is `rhs` a kind value: `selected_real_kind(…)`, `selected_int_kind(…)`,
--- `kind(…)`, or an iso_fortran_env constant such as `real64`?
---@param rhs string
---@return boolean
local function is_kind_value(rhs)
  return rhs:match("^selected_real_kind%s*%(") ~= nil
    or rhs:match("^selected_int_kind%s*%(") ~= nil
    or rhs:match("^kind%s*%(") ~= nil
    or rhs:match("^real%d+%f[^%w_]") ~= nil
    or rhs:match("^int%d+%f[^%w_]") ~= nil
end

--- Is `decl` (a variable) an `integer, parameter` given a kind value?
---@param decl { lnum: integer, col: integer, lname: string }
---@param masked_lines string[]
---@return boolean
local function is_kind_parameter(decl, masked_lines)
  local masked = (masked_lines[decl.lnum] or ""):lower()
  if not (masked:match("^%s*integer%f[^%w_]") and masked:find("%f[%w_]parameter%f[^%w_]")) then
    return false
  end
  local rhs = initialiser(masked, decl.col, decl.lname)
  return rhs ~= nil and is_kind_value(rhs)
end

--- Append to `found` the local names a `use` statement `masked` (lowercased,
--- line `lnum`, raw text `raw`) gives kind values: `dp => real64`.
---@param masked string
---@param raw string
---@param lnum integer
---@param found table[]
local function kind_renames(masked, raw, lnum, found)
  local from = 1
  while true do
    local s, e, lname, target = masked:find("([%a_][%w_]*)%s*=>%s*([%a_][%w_]*)", from)
    if not s then
      return
    end
    if is_kind_value(target) then
      found[#found + 1] = { lnum = lnum, col = s, lname = lname, name = raw:sub(s, s + #lname - 1) }
    end
    from = e + 1
  end
end

--- Every kind parameter the file defines: `integer, parameter :: dp =
--- selected_real_kind(15, 307)` (or `kind(…)`, or `= real64`), and the local
--- name of a renamed import, `use iso_fortran_env, only: dp => real64`.
---@param buf_scan table scan.scan_lines result
---@param lines string[]
---@param pause fun() called once per line (see SLICING)
---@return { lnum: integer, col: integer, lname: string, name: string }[]
local function kind_parameters(buf_scan, lines, pause)
  local found = {}
  for _, decl in ipairs(buf_scan.decls) do
    pause()
    if decl.kind == "var" and is_kind_parameter(decl, buf_scan.masked) then
      found[#found + 1] = decl
    end
  end
  for lnum, raw in ipairs(buf_scan.masked) do
    pause()
    local masked = raw:lower()
    if masked:match("^%s*use%f[^%w_]") then
      kind_renames(masked, lines[lnum], lnum, found)
    end
  end
  return found
end

--- Rule 6's kindNaming over the file's kind parameters.
---@param buf_scan table
---@param lines string[]
---@param patterns string[]
---@param out table[] accumulator
---@param pause fun() called once per line (see SLICING)
local function kind_naming(buf_scan, lines, patterns, out, pause)
  for _, k in ipairs(kind_parameters(buf_scan, lines, pause)) do
    if not matches_any(k.lname, patterns) then
      out[#out + 1] = diagnostic(
        "kindNaming",
        k.lnum,
        k.col,
        #k.lname,
        ("kind parameter `%s` does not follow the naming convention (%s)"):format(
          k.name,
          table.concat(patterns, " or ")
        )
      )
    end
  end
end

--- Rule 6 over the file's definitions and kind parameters.
---@param buf_scan table
---@param lines string[]
---@param naming table
---@param out table[] accumulator
---@param pause fun() called once per line (see SLICING)
local function naming_convention(buf_scan, lines, naming, out, pause)
  local checks = {
    { code = "moduleNaming", what = "module", patterns = naming.module, kind = "module" },
    { code = "typeNaming", what = "derived type", patterns = naming.type, kind = "type" },
  }
  for _, check in ipairs(checks) do
    if type(check.patterns) == "table" and #check.patterns > 0 then
      for _, def in ipairs(buf_scan.defs) do
        if def.kind == check.kind and not matches_any(def.lname, check.patterns) then
          out[#out + 1] = diagnostic(
            check.code,
            def.lnum,
            def.col,
            #def.lname,
            ("%s name `%s` does not follow the naming convention (%s)"):format(
              check.what,
              def.name,
              table.concat(check.patterns, " or ")
            )
          )
        end
      end
    end
  end
  if type(naming.kind) == "table" and #naming.kind > 0 then
    kind_naming(buf_scan, lines, naming.kind, out, pause)
  end
end

-- ---------------------------------------------------------------------------
-- Rule 7 -- mpiReservedName
-- ---------------------------------------------------------------------------

--- Lines inside an interface block, where `subroutine MPI_Send(…)` restates
--- the library's own routine rather than naming something new.
---@param masked_lines string[]
---@param pause fun() called once per line (see SLICING)
---@return table<integer, boolean>
local function interface_lines(masked_lines, pause)
  local inside, depth = {}, 0
  for lnum, raw in ipairs(masked_lines) do
    pause()
    local masked = raw:lower()
    if masked:match("^%s*end%s*interface%f[^%w_]") then
      depth = math.max(depth - 1, 0)
    elseif
      masked:match("^%s*interface%f[^%w_]") or masked:match("^%s*abstract%s+interface%f[^%w_]")
    then
      depth = depth + 1
    elseif depth > 0 then
      inside[lnum] = true
    end
  end
  return inside
end

--- Rule 7: names of the file's own beginning `MPI_` / `PMPI_`.
---@param buf_scan table
---@param out table[] accumulator
---@param pause fun() called once per line (see SLICING)
local function mpi_reserved_names(buf_scan, out, pause)
  local inside = interface_lines(buf_scan.masked, pause)
  local function check(entry)
    if not inside[entry.lnum] and entry.lname:match("^p?mpi_") then
      out[#out + 1] = diagnostic(
        "mpiReservedName",
        entry.lnum,
        entry.col,
        #entry.lname,
        ("`%s`: names beginning `MPI_` or `PMPI_` are reserved for the MPI library"):format(
          entry.name
        )
      )
    end
  end
  for _, def in ipairs(buf_scan.defs) do
    check(def)
  end
  -- Variables only: a dummy argument is reported where it is declared, not a
  -- second time in the procedure's argument list.
  for _, decl in ipairs(buf_scan.decls) do
    if decl.kind == "var" then
      check(decl)
    end
  end
end

-- ---------------------------------------------------------------------------
-- The analysis
-- ---------------------------------------------------------------------------

--- Rule 1: OpenMP sentinels in a project not built with -fopenmp.
---@param lines string[]
---@param fixed boolean
---@param out table[] accumulator
---@param pause fun() called once per line (see SLICING)
local function omp_without_flag(lines, fixed, out, pause)
  for lnum, line in ipairs(lines) do
    pause()
    local s = omp_span(line, fixed)
    if s and not M.is_omp_lib_guard(line, s) then
      out[#out + 1] = {
        range = {
          start = { line = lnum - 1, character = s.col - 1 },
          ["end"] = { line = lnum - 1, character = s.col - 1 + s.len },
        },
        severity = M.SEVERITY.ompDirectiveWithoutFlag,
        source = M.SOURCE,
        code = "ompDirectiveWithoutFlag",
        codeDescription = { href = M.href("ompDirectiveWithoutFlag") },
        -- The line is genuinely dead code AS BUILT, which is what Unnecessary
        -- means. Following basedpyright, the tag comes from the rule's
        -- identity and not from its severity (languageServerBase.ts:2183-2189).
        tags = { M.TAG_UNNECESSARY },
        message = omp_message(s.kind),
        data = { rule = "ompDirectiveWithoutFlag", sentinel = s.kind },
      }
    end
  end
end

--- Rule 2's diagnostic for the MPI call `site` under `binding`; nil when its
--- argument count is right or cannot be known.
---@param buf_scan table
---@param lines string[] the raw lines buf_scan was made from
---@param site { lname: string, lnum: integer, open: integer }
---@param binding string
---@param fixed boolean
---@return table|nil
local function mpi_count_diagnostic(buf_scan, lines, site, binding, fixed)
  local entry = M.mpi_subroutine(site.lname)
  if not entry then
    return nil
  end
  -- The raw lines too: masking blanks the fixed-form column-6 mark.
  local slots, closed = IH.arg_slots(buf_scan.masked, lines, site.lnum, site.open, fixed)
  -- An unclosed list is a statement the walker could not follow to its end
  -- (truncated, over the continuation budget, unbalanced). Its count is a
  -- lower bound, not a count, and reporting it would fire on every half-typed
  -- line.
  if not closed then
    return nil
  end
  local given = #slots
  local required, total = M.arity(entry, binding)
  if given >= required and given <= total then
    return nil
  end
  local missing = {}
  for i = given + 1, required do
    missing[#missing + 1] = entry.interface[i].name
  end
  local col = callee_start(buf_scan.masked[site.lnum] or "", site.open) or site.open
  return {
    range = {
      start = { line = site.lnum - 1, character = col - 1 },
      ["end"] = { line = site.lnum - 1, character = col - 1 + #site.lname },
    },
    severity = M.SEVERITY.mpiArgumentCount,
    source = M.SOURCE,
    code = "mpiArgumentCount",
    -- The Open MPI man page beats a local rule reference whenever the entry
    -- carries one: it documents the routine the user got wrong, not the rule
    -- that noticed.
    codeDescription = { href = entry.href or M.href("mpiArgumentCount") },
    message = mpi_message(entry, given, missing, binding),
    data = { rule = "mpiArgumentCount", callee = site.lname, missing = missing },
  }
end

--- The standard MPI signatures, for an analysis given no project index.
---@return table
local function seeded_sigs()
  local sigs = {}
  local ok, mpi = pcall(require, "andrew.fortran.mpi")
  if ok then
    mpi.seed(sigs)
  end
  return sigs
end

--- Rule 2: MPI calls whose argument count disagrees with the binding.
---@param buf_scan table
---@param lines string[] the raw lines buf_scan was made from
---@param opts table M.analyse's
---@param out table[] accumulator
---@param pause fun() called once per line (see SLICING)
local function mpi_argument_counts(buf_scan, lines, opts, out, pause)
  local sigs = opts.sigs or seeded_sigs()
  local project = opts.project or {}
  -- The binding is a property of the SCOPE, not of the file or the project: a
  -- `use mpi` module and an `include 'mpif.h'` subroutine share files.
  local scopes = M.mpi_scopes(buf_scan.masked, buf_scan.defs, pause)
  for _, site in ipairs(IH.call_sites(buf_scan, sigs)) do
    pause()
    local binding = opts.binding or scopes[site.lnum]
    -- A project that defines its own MPI_SEND wrapper owns the name: the
    -- wrapper's real dummy list is what the call must match, and the standard
    -- binding says nothing about it. Under `use mpi` the compiler checks the
    -- call against the module's interface and reports a short one itself.
    if not project[site.lname] and binding ~= "mpi" then
      local d = mpi_count_diagnostic(buf_scan, lines, site, binding, opts.fixed == true)
      if d then
        out[#out + 1] = d
      end
    end
  end
end

--- `list` sorted by `less` (a bottom-up merge sort, stable), calling `pause`
--- once per element merged. table.sort cannot yield: on a 50k-line
--- directive chain (50k diagnostics) it made the analysis's last slice
--- 146 ms; merged in slices, the longest is 24 ms and the whole analysis
--- 0.78 s instead of 0.82 s. `list` is reused as scratch space.
---@param list table[]
---@param less fun(a: table, b: table): boolean
---@param pause fun()
---@return table[]
local function sorted(list, less, pause)
  local n = #list
  local src, dst, width = list, {}, 1
  while width < n do
    for lo = 1, n, 2 * width do
      local mid, hi = math.min(lo + width, n + 1), math.min(lo + 2 * width, n + 1)
      local i, j = lo, mid
      for k = lo, hi - 1 do
        pause()
        if j < hi and (i >= mid or less(src[j], src[i])) then
          dst[k], j = src[j], j + 1
        else
          dst[k], i = src[i], i + 1
        end
      end
    end
    src, dst, width = dst, src, width * 2
  end
  return src
end

--- Diagnostic order: by start line, then start column.
---@param a table
---@param b table
---@return boolean
local function by_start(a, b)
  if a.range.start.line ~= b.range.start.line then
    return a.range.start.line < b.range.start.line
  end
  return a.range.start.character < b.range.start.character
end

--- Diagnose one file's worth of lines.
---
--- PURE: no buffer, no autocmd, no subprocess. Everything the rules cannot
--- work out from the text arrives in `opts`, which is what makes the whole
--- thing testable on a fixture and what keeps `on_change` off the ripgrep path
--- on every keystroke.
---@param lines string[]
---@param opts { openmp: boolean|nil, fixed: boolean|nil, project: table<string, boolean>|nil, sigs: table|nil,
---            binding: string|nil, path: string|nil, naming: table|nil, pause: fun()|nil }|nil
---            `binding` forces one M.mpi_scopes value on every line; `path` is the file's (rule 5 is off
---            without it); `naming` is the M.naming convention (rule 6 is off without it); `pause` is
---            called once per line of every pass (SLICING; none when nil)
---@return table[] LSP Diagnostic[]
function M.analyse(lines, opts)
  opts = opts or {}
  local fixed = opts.fixed == true
  local pause = opts.pause or slice.noop
  local out = {}

  if opts.openmp ~= true then
    omp_without_flag(lines, fixed, out, pause)
  end
  local buf_scan = scan.scan_lines(lines, { fixed = fixed, pause = pause })
  mpi_argument_counts(buf_scan, lines, opts, out, pause)

  -- Rules 3-7.
  openmp_scoping(lines, fixed, out, pause)
  module_file_name(buf_scan.defs, opts.path, out)
  if type(opts.naming) == "table" then
    naming_convention(buf_scan, lines, opts.naming, out, pause)
  end
  mpi_reserved_names(buf_scan, out, pause)

  return sorted(out, by_start, pause)
end

-- ---------------------------------------------------------------------------
-- Buffer entry points
-- ---------------------------------------------------------------------------

--- Diagnose one loaded buffer, resolving everything `analyse` needs first.
---
--- Shared with andrew.fortran.lsp_codeaction, which needs the same answers to
--- decide what to offer -- so a quickfix is offered on exactly the lines the
--- diagnostic is published for, even when the client sends an empty
--- `context.diagnostics`.
---
--- The buffer is read at once; the analysis runs in slices (SLICING) and
--- `cb` is called when it completes, with the lines it read. Returns the
--- cancel function: after it, `cb` is not called.
---@param bufnr integer
---@param cb fun(diagnostics: table[], lines: string[]|nil)
---@return fun() cancel
function M.compute(bufnr, cb)
  if not vim.api.nvim_buf_is_loaded(bufnr) then
    cb({})
    return slice.noop
  end
  local lines = vim.api.nvim_buf_get_lines(bufnr, 0, -1, false)
  local path = vim.api.nvim_buf_get_name(bufnr)
  local root = scan.project_root(vim.fn.fnamemodify(path, ":h"))
  local fixed = IH.is_fixed(bufnr, path)
  local openmp_on = M.openmp_enabled(root)

  local cancelled, cancel_run = false, slice.noop
  IH.ensure_signatures(root, function(sigs)
    if cancelled then
      return
    end
    -- Anything the project itself defines is not the standard binding. The
    -- index marks builtins explicitly, so the test is a field read rather than
    -- a second scan.
    local project = {}
    for lname, sig in pairs(sigs) do
      if sig.builtin ~= true then
        project[lname] = true
      end
    end
    local opts = {
      openmp = openmp_on,
      fixed = fixed,
      project = project,
      sigs = sigs,
      path = path,
      naming = M.naming(),
    }
    -- An analysis that raised publishes nothing found, not a stale list.
    cancel_run = slice.run(function(pause)
      opts.pause = pause
      return M.analyse(lines, opts)
    end, function(diagnostics)
      cb(diagnostics or {}, lines)
    end)
  end)
  return function()
    cancelled = true
    cancel_run()
  end
end

--- The cancel function of each document's analysis still running for
--- on_change, by URI.
---@type table<string, fun()>
local running = {}

--- The lines each list on_change published was computed from, while the
--- list lives.
---@type table<table[], string[]>
local sources = setmetatable({}, { __mode = "k" })

--- The lines the published list `diagnostics` was computed from: the text
--- of the version the publish carries. A host that recodes columns
--- (andrew.fortran.lsp_stdio) recodes them against it, not against the
--- document's text by the time the publish goes out, which a change arriving
--- while the analysis ran has made newer. Nil for a list on_change did not
--- publish (a closed document's empty one).
---@param diagnostics table[]
---@return string[]|nil
function M.source_lines(diagnostics)
  return sources[diagnostics]
end

--- Stop the analysis running for `uri`, if any.
---@param uri string
local function cancel_running(uri)
  local cancel = running[uri]
  if cancel then
    running[uri] = nil
    cancel()
  end
end

--- textDocument/didOpen and textDocument/didSave. The publish carries the
--- notification's document version: compute reads the buffer before it
--- returns, so that is the version of the text diagnosed, even when a newer
--- change arrives while the analysis runs. A newer didOpen / didSave of the
--- document cancels the run it supersedes, so a stale list is never
--- published over a fresh one.
---@param params table
---@param publish fun(uri: string, diagnostics: table[], version: integer|nil)
function M.on_change(params, publish)
  local bufnr = lsp.request_buffer(params)
  -- The filetype gate is the server's, not a guess: a .h include file can be
  -- opened by the same client and is not Fortran source to diagnose.
  if not (bufnr and type(publish) == "function" and lsp.FILETYPES[vim.bo[bufnr].filetype]) then
    return
  end
  local document = params.textDocument
  local uri = document.uri
  cancel_running(uri)
  local done = false
  local cancel = M.compute(bufnr, function(diagnostics, lines)
    -- A newer run would have cancelled this one: the entry is this run's.
    done, running[uri] = true, nil
    sources[diagnostics] = lines
    publish(uri, diagnostics, document.version)
  end)
  -- compute may have published already (a cached index and a file analysed
  -- in one slice); only a run still going is kept.
  if not done then
    running[uri] = cancel
  end
end

--- textDocument/didClose. A closed document must have its diagnostics
--- withdrawn explicitly -- nvim keeps the last published list otherwise, and
--- it would reappear against the next buffer to take the number.
---@param params table
---@param publish fun(uri: string, diagnostics: table[])
function M.on_close(params, publish)
  local uri = params and params.textDocument and params.textDocument.uri
  if uri then
    -- A run finishing after the close would publish the list withdrawn here.
    cancel_running(uri)
  end
  if uri and type(publish) == "function" then
    publish(uri, {})
  end
end

--- Re-read the build files when one is written: adding `-fopenmp` to the
--- Makefile must clear every directive warning in the project, and the cache
--- would otherwise hold the old answer until nvim restarts.
function M.setup_invalidation()
  local group = vim.api.nvim_create_augroup("FortranExtrasOpenmpFlag", { clear = true })
  vim.api.nvim_create_autocmd("BufWritePost", {
    group = group,
    pattern = {
      "Makefile",
      "makefile",
      "GNUmakefile",
      "makefile.in",
      "*.mk",
      "CMakeLists.txt",
      "fpm.toml",
    },
    callback = function()
      M.invalidate_openmp()
    end,
  })
end

M.setup_invalidation()

return M
