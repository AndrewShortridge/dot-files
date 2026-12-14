-- Spec for andrew.fortran.lsp_diagnostics -- the PUSHED diagnostics the
-- in-process Fortran server publishes.
--
-- WHAT IT PINS
--
-- Both rules exist because the mistake they catch is SILENT. Neither can be
-- checked by running the compiler, so a test is the only thing standing
-- between the rule and a regression nobody would notice:
--
--   1. `!$OMP PARALLEL DO` in a project not built with -fopenmp is a COMMENT.
--      The build succeeds, the tests pass, the loop runs single-threaded. The
--      rule must default to "not built with it" when it cannot tell, because
--      that is the hazardous state, and it must stand down the moment the
--      Makefile or `vim.g.fortran_openmp` says otherwise.
--   2. `call MPI_Comm_rank(MPI_COMM_WORLD, rank)` is a legal external call.
--      The F77 binding has no explicit interface, so MPI writes its status
--      through a dummy that was never passed. The count comes from the
--      registry's generated `interface[]`, and the rule must not fire on a
--      function (MPI_Wtime), on a call the walker could not follow to its
--      closing paren, or on a name the PROJECT defines itself.
--
-- And the delivery path matters as much as the content: the diagnostics are
-- pushed through dispatchers.notification, which is the only route by which
-- `codeDescription.href` survives into user_data.lsp on the client side. A
-- pull-model handler returning the identical table would lose it, and the
-- float would silently stop showing the rule reference.
--
-- Discriminating power (each verified by reintroducing the bug):
--   * "an OpenMP sentinel without the flag is a warning" fails if the rule
--     reads masked text (scan.mask blanks every comment, so it would see
--     nothing at all) or if the severity/tag pair is changed.
--   * "the flag silences it" fails if opts.openmp stops being honoured -- the
--     rule would then fire on every correctly built OpenMP project.
--   * "the href anchors the rule section" fails if M.href stops lowercasing,
--     which breaks every markdown anchor.
--   * "a short MPI call is an error naming the missing dummy" fails if the
--     arity comes from anywhere but entry.interface, and if `missing` stops
--     being the trailing slice it is the code action's only input.
--   * "the range covers the callee" fails if the range is taken from the paren
--     column instead of the name start.
--   * "a complete call is clean" and "a continued call is counted whole" fail
--     if arg_slots stops following `&`, which would make every wrapped call in
--     the corpus report as short.
--   * "a function reference is not counted" fails if the kind filter goes --
--     MPI_Wtime() would report "expects 0 arguments, 0 given" today and
--     something worse after any registry regeneration.
--   * "what follows the `$` decides" fails if the conditional branch stops
--     requiring whitespace (or end of line) after `!$`: every `!$acc` line in
--     an OpenACC file is then reported as OpenMP conditional compilation,
--     which is a warning on code that has nothing to do with -fopenmp.
--   * "`!$ use omp_lib` is exempt" and "the omp_lib quickfix's own edit does
--     not reintroduce the warning" fail together if the exemption goes -- the
--     quickfix then creates a fresh instance of the warning it just fixed.
--   * "under mpi_f08 a missing ierror is correct code" fails if the arity
--     stops reading the call's binding: `ierror` is OPTIONAL in mpi_f08, so
--     the rule would report an Error on a correctly written modern MPI file,
--     which is worse than not having the rule.
--   * "under `use mpi` the compiler owns a short call" fails if the rule
--     reports under the `mpi` module: gfortran already says "Missing actual
--     argument" there, so the same call would be reported twice.
--   * "the binding is read per scope" fails if the binding goes back to being
--     a property of the file: an `include 'mpif.h'` subroutine beside a
--     `use mpi` module would then lose its report (or the module's call gain
--     one), and host association (a contained procedure inheriting its
--     module's USE) would stop counting.
--   * "names the binding it was judged by" fails if the message hard-codes
--     `mpi`, which would tell the user to consult the wrong standard section.
--   * "a project-defined wrapper wins" fails if the project index stops being
--     consulted: a tree with its own MPI_SEND would light up entirely.
--   * "didOpen publishes through the dispatcher" fails if on_change stops
--     calling publish, or publishes before the buffer is loaded.
--   * "didClose withdraws them" fails if on_close publishes nil or nothing --
--     the stale list then reattaches to the next buffer to take the number.
--   * "textDocumentSync advertises save" fails if the `save` field is dropped
--     from the capability. nvim registers its BufWritePost -> didSave handler
--     ONLY when that field is present (vim/lsp/client.lua), so without it the
--     diagnostics are published once on didOpen and then never refresh -- a
--     fix applied and written stays underlined forever. Found live, because
--     nothing about the notification handler itself looks wrong.
--   * "didSave recomputes" fails if the notification stops being routed.
--   * "a real client sees code and codeDescription.href" fails if the
--     diagnostics are answered as a REQUEST result rather than pushed: nvim
--     only stashes user_data.lsp on the publishDiagnostics path.
--
-- Rules 3-7 (the style-guide rules no compiler or linter here checks):
--   * "a parallel region without default(none) warns" fails if directives are
--     read one line at a time (the clause on a `!$omp&` continuation would be
--     missed and a correct region reported), if `end parallel` or a plain
--     `!$omp do` is taken for a region, or if `!$acc parallel` is.
--   * "a long `!$omp&` chain costs time linear in its length" fails if each
--     continuation line copies or rescans the directive's text so far.
--   * "an unnamed critical warns" fails if `critical(name)` without a space is
--     not recognised as named.
--   * "a module or the program must own the file name" fails if the match is
--     case-sensitive (`Physics.F90`), if every module of a multi-module file
--     must match (a second report of fortitude's S211), or if submodules count.
--   * "naming conventions apply only when configured" fails if `nmax = 10` on
--     a kind line is taken for a kind, if a renamed `wp => real64` import is
--     missed, or if a malformed pattern raises instead of matching nothing.
--   * "the editor's convention wins over vim.g.fortran_naming" fails if the
--     precedence flips: Helix's setting would lose to a stray global.
--   * "your own MPI_ and PMPI_ names are reported" fails if an interface body
--     restating MPI_Barrier is reported, or a dummy is reported twice.
--
-- Slicing (the analysis yields to the event loop):
--   * "a sliced analysis publishes exactly the whole analysis" fails if the
--     analysis runs whole inside compute (no loop turn while it runs), or if
--     a pass loses state across a yield (the lists differ).
--   * "a newer didSave supersedes the run in flight" fails if on_change does
--     not cancel the run it replaces (the older version publishes first), or
--     if didClose does not (a list reappears after the withdrawal).
--
-- Run with: nvim --headless -u NONE -l tests/fortran_lsp_diagnostics_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true
local assert_nil, assert_deep_eq = _H.assert_nil, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local D = require("andrew.fortran.lsp_diagnostics")
local scan = require("andrew.fortran.scan")
local lsp = require("andrew.fortran.lsp")
local nvim_compat = require("andrew.utils.nvim_compat")

--- What lsp_diagnostics.analyse puts in `data` (lsp_diagnostics.lua:446, :498);
--- each rule fills in only its own fields.
---@class FortranLspDiagnosticsData
---@field rule string
---@field sentinel? string    ompDirectiveWithoutFlag only
---@field callee? string      mpiArgumentCount only
---@field missing? string[]   mpiArgumentCount only

--- The diagnostics lsp_diagnostics.analyse builds: the message is always a
--- plain string.
---@class FortranLspDiagnosticsDiagnostic: lsp.Diagnostic
---@field message string
---@field data FortranLspDiagnosticsData

-- ---------------------------------------------------------------------------
-- A project on disk with NO build file, so the openmp probe answers "no"
-- ---------------------------------------------------------------------------

local root = vim.fn.tempname()
vim.fn.mkdir(root .. "/code", "p")
-- `.git` is one of scan.project_root's markers, so the tree resolves to itself
-- rather than to whatever encloses the system temp directory.
vim.fn.mkdir(root .. "/.git", "p")

--- Only the diagnostics carrying `code`.
---@param list FortranLspDiagnosticsDiagnostic[]
---@param code string
---@return FortranLspDiagnosticsDiagnostic[]
local function only(list, code)
  local out = {} ---@type FortranLspDiagnosticsDiagnostic[]
  for _, d in ipairs(list) do
    if d.code == code then
      out[#out + 1] = d
    end
  end
  return out
end

--- The bytes a diagnostic's range covers on a single line.
---@param lines string[]
---@param d lsp.Diagnostic
---@return string
local function covered(lines, d)
  local line = lines[d.range.start.line + 1]
  return line:sub(d.range.start.character + 1, d.range["end"].character)
end

---@param name string
---@param lines string[]
---@return integer
local function fortran_buf(name, lines)
  local buf = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_buf_set_name(buf, name)
  vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
  vim.bo[buf].filetype = "fortran_free"
  return buf
end

-- ---------------------------------------------------------------------------
-- Rule 1 -- ompDirectiveWithoutFlag
-- ---------------------------------------------------------------------------

local OMP = {
  "program p",
  "  implicit none",
  "  integer :: i",
  "!$OMP PARALLEL DO PRIVATE(i)",
  "  do i = 1, 10",
  "  end do",
  "end program p",
}

test("an OpenMP sentinel without the flag is a warning", function()
  local ds = only(D.analyse(OMP, { openmp = false }), "ompDirectiveWithoutFlag")
  assert_eq(#ds, 1, "exactly one directive line: ")
  local d = ds[1]
  assert_eq(d.severity, 2, "Warning, not Error -- the code still builds: ")
  assert_eq(d.source, "fortran-extras", "the server names itself: ")
  assert_deep_eq(d.tags, { 1 }, "DiagnosticTag.Unnecessary -- the line is dead as built: ")
  assert_eq(d.range.start.line, 3, "the sentinel line: ")
  assert_eq(covered(OMP, d), "!$OMP PARALLEL", "sentinel plus the directive word: ")
  assert_true(d.message:find("-fopenmp", 1, true) ~= nil, "the message names the flag: ")
end)

test("the href anchors the rule's section in the reference", function()
  local ds = only(D.analyse(OMP, { openmp = false }), "ompDirectiveWithoutFlag")
  local href = assert(ds[1].codeDescription).href
  assert_true(
    href:sub(-#"#ompdirectivewithoutflag") == "#ompdirectivewithoutflag",
    "lowercased anchor: " .. href
  )
  assert_true(href:match("^file://") ~= nil, "a file URL vim.ui.open can open: " .. href)
  assert_true(
    href:find("/doc/fortran%-extras%.md#") ~= nil,
    "points at the rule reference: " .. href
  )
end)

test("the doc file the href points at exists, with a section per rule", function()
  local path = vim.fn.stdpath("config") .. "/" .. D.DOC
  assert_eq(vim.fn.filereadable(path), 1, "doc/fortran-extras.md is shipped: ")
  local body = table.concat(vim.fn.readfile(path), "\n")
  assert_true(body:find("\n## ompDirectiveWithoutFlag", 1, true) ~= nil, "rule 1 has a heading: ")
  assert_true(body:find("\n## mpiArgumentCount", 1, true) ~= nil, "rule 2 has a heading: ")
end)

test("the flag silences it", function()
  assert_eq(
    #only(D.analyse(OMP, { openmp = true }), "ompDirectiveWithoutFlag"),
    0,
    "built with -fopenmp: "
  )
end)

test("a fixed-form sentinel in column 1 counts", function()
  local lines = { "      PROGRAM P", "C$OMP PARALLEL DO", "      END" }
  local ds = only(D.analyse(lines, { openmp = false, fixed = true }), "ompDirectiveWithoutFlag")
  assert_eq(#ds, 1, "C$OMP is a sentinel too: ")
  assert_eq(covered(lines, ds[1]), "C$OMP PARALLEL", "the range spans it: ")
end)

test("an ordinary comment is not a sentinel", function()
  local lines = { "program p", "  ! $OMP PARALLEL DO", "  !! not a directive", "end program p" }
  assert_eq(
    #only(D.analyse(lines, { openmp = false }), "ompDirectiveWithoutFlag"),
    0,
    "no sentinel: "
  )
end)

test("what follows the `$` decides: OpenMP sentinels only, never OpenACC's", function()
  -- OpenMP 5.2 §3.2.2: the conditional-compilation sentinel is `!$` followed
  -- by a space, a tab or the end of the line; `!$omp` is followed by
  -- whitespace and a directive name. A `$` glued to a word belongs to another
  -- vendor -- `!$acc` is OpenACC, `!$dir` is a compiler directive -- and
  -- reporting either as an OpenMP conditional line is a false positive on a
  -- line that has nothing to do with -fopenmp.
  local cases = {
    { "!$OMP PARALLEL", "directive" },
    { "!$omp end do", "directive" },
    { "  !$OMP parallel do private(i)", "directive" },
    { "!$ use omp_lib", "conditional" },
    { "!$ x = 1", "conditional" },
    { "!$", "conditional" },
    { "!$acc parallel loop", nil },
    { "!$ACC KERNELS", nil },
    { "!$dir ivdep", nil },
    { "!$x = 1", nil },
    { "! $omp parallel", nil },
    { "  ! not a directive", nil },
  }
  local omp = require("andrew.fortran.openmp")
  for _, case in ipairs(cases) do
    assert_eq(omp.sentinel(case[1], false), case[2], ("free form %q: "):format(case[1]))
  end

  local fixed_cases = {
    { "c$omp parallel", "directive" },
    { "C$OMP END PARALLEL", "directive" },
    { "*$omp do", "directive" },
    { "C$    use omp_lib", "conditional" },
    { "c$acc parallel loop", nil },
    { "C$ACCEL", nil },
  }
  for _, case in ipairs(fixed_cases) do
    assert_eq(omp.sentinel(case[1], true), case[2], ("fixed form %q: "):format(case[1]))
  end
end)

test("an OpenACC directive is not an OpenMP diagnostic", function()
  local lines = {
    "program p",
    "  implicit none",
    "  integer :: i",
    "!$acc parallel loop",
    "  do i = 1, 10",
    "  end do",
    "end program p",
  }
  assert_eq(
    #only(D.analyse(lines, { openmp = false }), "ompDirectiveWithoutFlag"),
    0,
    "OpenACC is not ours: "
  )
end)

test("`!$ use omp_lib` is exempt -- it is the idiom, not the mistake", function()
  -- Otherwise the "Add `!$ use omp_lib`" quickfix inserts a fresh instance of
  -- the warning it just fixed, one line above the old one.
  local lines = {
    "program p",
    "  !$ use omp_lib",
    "  implicit none",
    "end program p",
  }
  assert_eq(
    #only(D.analyse(lines, { openmp = false }), "ompDirectiveWithoutFlag"),
    0,
    "the guard line is fine: "
  )

  for _, stmt in ipairs({
    "!$ USE OMP_LIB",
    "!$ use :: omp_lib",
    "!$ use omp_lib, only: omp_get_wtime",
    "!$ use omp_lib_kinds",
    "!$   use, intrinsic :: omp_lib",
  }) do
    local one = { "program p", "  " .. stmt, "end program p" }
    assert_eq(#only(D.analyse(one, { openmp = false }), "ompDirectiveWithoutFlag"), 0, stmt .. ": ")
  end

  -- But only that statement: any other conditional line still reports.
  local other = { "program p", "  !$ nthreads = omp_get_max_threads()", "end program p" }
  assert_eq(
    #only(D.analyse(other, { openmp = false }), "ompDirectiveWithoutFlag"),
    1,
    "a real conditional line: "
  )
end)

test("the omp_lib quickfix's own edit does not reintroduce the warning", function()
  local CA = require("andrew.fortran.lsp_codeaction")
  local lines = {
    "program p",
    "  implicit none",
    "  integer :: i",
    "!$OMP PARALLEL DO",
    "  do i = 1, 4",
    "  end do",
    "end program p",
  }
  local buf = fortran_buf(root .. "/code/omplib.f90", lines)
  local uri = nvim_compat.uri_from_buffer(buf)
  local before = #D.analyse(lines, { openmp = false })

  local got = nil ---@type lsp.CodeAction[]|nil
  CA.actions({
    textDocument = { uri = uri },
    range = { start = { line = 3, character = 0 }, ["end"] = { line = 3, character = 0 } },
    context = { diagnostics = {} },
    ---@param _ table|nil
    ---@param res table[]|nil
  }, function(_, res)
    got = res or {}
  end)
  assert_true(
    vim.wait(30000, function()
      return got ~= nil
    end, 20),
    "the provider answered: "
  )
  ---@cast got -nil

  local action ---@type lsp.CodeAction|nil
  for _, a in ipairs(got) do
    if a.title == CA.TITLE_OMP_LIB then
      action = a
    end
  end
  assert_true(action ~= nil, "the omp_lib quickfix is offered: ")
  ---@cast action -nil
  vim.lsp.util.apply_workspace_edit(assert(action.edit), "utf-8")

  local after_lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
  local after = D.analyse(after_lines, { openmp = false })
  assert_eq(#after, before, "applying the fix does not add a diagnostic: ")
  local inserted = nil ---@type integer|nil
  for lnum, line in ipairs(after_lines) do
    if line:find("use omp_lib", 1, true) then
      inserted = lnum - 1
    end
  end
  assert_true(inserted ~= nil, "the statement was inserted: ")
  for _, d in ipairs(after) do
    assert_true(d.range.start.line ~= inserted, "nothing is reported on the inserted line: ")
  end
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test("vim.g.fortran_openmp overrides the build-file probe", function()
  local saved = vim.g.fortran_openmp
  vim.g.fortran_openmp = true
  D.invalidate_openmp()
  assert_eq(D.openmp_enabled(root), true, "the escape hatch wins: ")
  vim.g.fortran_openmp = false
  D.invalidate_openmp()
  assert_eq(D.openmp_enabled(root), false, "and can force the warning on: ")
  vim.g.fortran_openmp = saved
  D.invalidate_openmp()
  assert_eq(
    D.openmp_enabled(root),
    false,
    "a project with no build file is assumed NOT to set it: "
  )
end)

test("a Makefile carrying -fopenmp turns the rule off", function()
  vim.fn.writefile({ "FC = gfortran", "FFLAGS = -O2 -fopenmp" }, root .. "/Makefile")
  D.invalidate_openmp()
  assert_eq(D.openmp_enabled(root), true, "the flag is visible in the build: ")
  vim.fn.delete(root .. "/Makefile")
  D.invalidate_openmp()
  assert_eq(D.openmp_enabled(root), false, "and gone once it is removed: ")
end)

-- ---------------------------------------------------------------------------
-- Rule 2 -- mpiArgumentCount
-- ---------------------------------------------------------------------------

local SHORT = {
  "program p",
  "  implicit none",
  "  integer :: rank",
  "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)",
  "end program p",
}

test("a short MPI call is an error naming the missing dummy", function()
  local ds = only(D.analyse(SHORT, { openmp = true }), "mpiArgumentCount")
  assert_eq(#ds, 1, "one bad call: ")
  local d = ds[1]
  assert_eq(d.severity, 1, "Error -- this one corrupts memory: ")
  assert_eq(d.source, "fortran-extras", "the server names itself: ")
  assert_eq(
    d.message,
    "MPI_Comm_rank expects 3 arguments in the `mpi` binding, 2 given — `ierror` is mandatory",
    "the message: "
  )
  assert_deep_eq(
    d.data,
    { rule = "mpiArgumentCount", callee = "mpi_comm_rank", missing = { "ierror" } },
    "data: "
  )
  assert_nil(d.tags, "nothing is unnecessary here: ")
end)

test("the range covers the callee, not the argument list", function()
  local d = only(D.analyse(SHORT, { openmp = true }), "mpiArgumentCount")[1]
  assert_eq(covered(SHORT, d), "MPI_Comm_rank", "exactly the name: ")
  assert_eq(d.range.start.line, 3, "on the call line: ")
end)

test("the href is the routine's own man page", function()
  local d = only(D.analyse(SHORT, { openmp = true }), "mpiArgumentCount")[1]
  assert_eq(
    assert(d.codeDescription).href,
    "https://www.open-mpi.org/doc/current/man3/MPI_Comm_rank.3.php",
    "man page: "
  )
end)

test("a complete call is clean", function()
  local lines = {
    "program p",
    "  integer :: rank, ierr",
    "  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)",
    "end program p",
  }
  assert_eq(#only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"), 0, "three arguments: ")
end)

test("a continued call is counted whole", function()
  local lines = {
    "program p",
    "  integer :: rank, ierr",
    "  call MPI_Comm_rank(MPI_COMM_WORLD, &",
    "                     rank, ierr)",
    "end program p",
  }
  assert_eq(
    #only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"),
    0,
    "the `&` is followed: "
  )
end)

test("a string literal continued across lines is one argument", function()
  -- gfortran reads six arguments here: `'abc` runs on through `d,e)f'`.
  -- Masked a line at a time, the continuation's `d,e)` was code: two
  -- arguments, the list closed early, and a false Error on a correct call.
  local fixed = {
    "      PROGRAM P",
    "      INCLUDE 'mpif.h'",
    "      CALL MPI_BCAST('abc",
    "     1d,e)f', 1, MPI_CHARACTER, 0, COMM, IERR)",
    "      END",
  }
  local free = {
    "program p",
    "  include 'mpif.h'",
    "  call MPI_Bcast('abc&",
    "    &d,e)f', 1, MPI_CHARACTER, 0, comm, ierr)",
    "end program p",
  }
  local opts = { openmp = true, fixed = true }
  assert_eq(#only(D.analyse(fixed, opts), "mpiArgumentCount"), 0, "fixed form: ")
  assert_eq(#only(D.analyse(free, { openmp = true }), "mpiArgumentCount"), 0, "free form: ")
  -- And a literal that really leaves the call short is still counted short.
  fixed[4] = "     1d,e)f', 1, MPI_CHARACTER, 0, COMM)"
  assert_eq(#only(D.analyse(fixed, opts), "mpiArgumentCount"), 1, "fixed form, short: ")
end)

test("an unclosed call is not reported", function()
  local lines = { "program p", "  call MPI_Comm_rank(MPI_COMM_WORLD, rank", "end program p" }
  assert_eq(
    #only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"),
    0,
    "half-typed is not wrong: "
  )
end)

test("a function reference is not counted", function()
  local lines = { "program p", "  double precision :: t", "  t = MPI_Wtime()", "end program p" }
  assert_eq(
    #only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"),
    0,
    "MPI_Wtime is a function: "
  )
end)

test("too many arguments reports the count without a missing list", function()
  local lines = { "program p", "  call MPI_Init(ierr, extra)", "end program p" }
  local ds = only(D.analyse(lines, { openmp = true }), "mpiArgumentCount")
  assert_eq(#ds, 1, "one bad call: ")
  assert_eq(
    ds[1].message,
    "MPI_Init expects 1 argument in the `mpi` binding, 2 given",
    "singular, no missing list: "
  )
  assert_deep_eq(ds[1].data.missing, {}, "nothing is missing: ")
end)

-- The binding in scope decides whether `ierror` is mandatory at all: in
-- `mpi` / `mpif.h` it is a plain final dummy, in `mpi_f08` it is OPTIONAL
-- (MPI-3.0 §17.1.6, and every registry entry's `binding_note`). Reporting the
-- f08 call would be an Error on the file that did it right.
local F08_SHORT = {
  "program p",
  "  use mpi_f08",
  "  implicit none",
  "  integer :: rank",
  "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)",
  "end program p",
}

test("under mpif.h a missing ierror is still an Error", function()
  local lines = {
    "program p",
    "  include 'mpif.h'",
    "  integer :: rank",
    "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)",
    "end program p",
  }
  local ds = only(D.analyse(lines, { openmp = true }), "mpiArgumentCount")
  assert_eq(#ds, 1, "the F77 binding has no optional dummies: ")
  assert_eq(ds[1].severity, 1, "Error: ")
  assert_true(
    ds[1].message:find("`mpi` binding", 1, true) ~= nil,
    "named as the mpi binding: " .. ds[1].message
  )
end)

test("under mpi_f08 a missing ierror is correct code, not a diagnostic", function()
  assert_eq(
    #only(D.analyse(F08_SHORT, { openmp = true }), "mpiArgumentCount"),
    0,
    "ierror is OPTIONAL there: "
  )
  local r = scan.scan_lines(F08_SHORT)
  assert_eq(
    D.mpi_scopes(r.masked, r.defs)[5],
    "mpi_f08",
    "the binding is read off the call's scope: "
  )
  for _, spelling in ipairs({
    "  use mpi_f08",
    "  use :: mpi_f08",
    "  use mpi_f08, only: MPI_Comm_rank",
  }) do
    local lines = vim.deepcopy(F08_SHORT)
    lines[2] = spelling
    assert_eq(#only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"), 0, spelling .. ": ")
  end
  -- Both modules in one scope read permissively: a false Error costs more
  -- than a missed report.
  local mixed = vim.deepcopy(F08_SHORT)
  table.insert(mixed, 2, "  use mpi")
  assert_eq(
    #only(D.analyse(mixed, { openmp = true }), "mpiArgumentCount"),
    0,
    "both modules in scope: "
  )
end)

test("under mpi_f08 a full argument list is clean too", function()
  local lines = vim.deepcopy(F08_SHORT)
  lines[4] = "  integer :: rank, ierr"
  lines[5] = "  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)"
  assert_eq(
    #only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"),
    0,
    "passing ierror is legal as well: "
  )
end)

test("under mpi_f08 a genuinely short call names the binding it was judged by", function()
  local lines = vim.deepcopy(F08_SHORT)
  lines[5] = "  call MPI_Comm_rank(MPI_COMM_WORLD)"
  local ds = only(D.analyse(lines, { openmp = true }), "mpiArgumentCount")
  assert_eq(#ds, 1, "`rank` is mandatory in every binding: ")
  assert_eq(
    ds[1].message,
    "MPI_Comm_rank expects 2 or 3 arguments in the `mpi_f08` binding, 1 given — `rank` is mandatory",
    "the message names the binding actually detected: "
  )
end)

test("under `use mpi` the compiler owns a short call", function()
  -- The module's explicit interface makes gfortran report the missing
  -- `ierror` itself ("Missing actual argument for argument 'ierror'"); a
  -- second report from here would be the duplicate this rule exists to avoid.
  for _, spelling in ipairs({
    "  use mpi",
    "  use :: mpi",
    "  use mpi, only: MPI_COMM_WORLD, MPI_Comm_rank",
  }) do
    local lines = vim.deepcopy(F08_SHORT)
    lines[2] = spelling
    assert_eq(#only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"), 0, spelling .. ": ")
  end
  -- A module that merely starts with `mpi` is not the binding.
  local other = vim.deepcopy(F08_SHORT)
  other[2] = "  use mpi_utils"
  assert_eq(
    #only(D.analyse(other, { openmp = true }), "mpiArgumentCount"),
    1,
    "`use mpi_utils` binds nothing: "
  )
end)

test("the binding is read per scope, not per file", function()
  local lines = {
    "module comm", -- 1
    "  use mpi", -- 2
    "  implicit none", -- 3
    "contains", -- 4
    "  subroutine ranks()", -- 5
    "    integer :: rank", -- 6
    "    call MPI_Comm_rank(MPI_COMM_WORLD, rank)", -- 7: the module's `use mpi`
    "  end subroutine ranks", -- 8
    "end module comm", -- 9
    "subroutine legacy()", -- 10
    "  include 'mpif.h'", -- 11
    "  integer :: rank", -- 12
    "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)", -- 13: F77, nothing checks it
    "end subroutine legacy", -- 14
    "subroutine modern()", -- 15
    "  use mpi_f08", -- 16
    "  integer :: rank", -- 17
    "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)", -- 18: ierror is optional
    "end subroutine modern", -- 19
  }
  local r = scan.scan_lines(lines)
  local scopes = D.mpi_scopes(r.masked, r.defs)
  assert_eq(scopes[7], "mpi", "a contained procedure inherits its module's USE: ")
  assert_eq(scopes[13], "mpif.h", "a sibling unit does not: ")
  assert_eq(scopes[18], "mpi_f08", "each unit reads its own USE: ")
  local ds = only(D.analyse(lines, { openmp = true }), "mpiArgumentCount")
  assert_eq(#ds, 1, "only the F77 call is reported: ")
  assert_eq(ds[1].range.start.line, 12, "on the include 'mpif.h' subroutine's call: ")
end)

test("the binding is read from any spelling of the USE, continued or not", function()
  -- mpi_scopes hands only lines holding `use` to the binder, relying on the
  -- masked text being lowercase: an UPPERCASE or Mixed-case USE, and one
  -- whose `only:` list runs onto a continuation, must bind all the same.
  local lines = {
    "subroutine upper()", -- 1
    "  USE MPI", -- 2
    "  call MPI_Barrier(MPI_COMM_WORLD)", -- 3
    "end subroutine upper", -- 4
    "subroutine mixed()", -- 5
    "  Use mpi_f08", -- 6
    "  call MPI_Barrier(MPI_COMM_WORLD)", -- 7
    "end subroutine mixed", -- 8
    "subroutine continued()", -- 9
    "  use mpi, only: MPI_Barrier, &", -- 10
    "                 MPI_COMM_WORLD", -- 11
    "  call MPI_Barrier(MPI_COMM_WORLD)", -- 12
    "end subroutine continued", -- 13
    "subroutine user()", -- 14
    "  integer :: userid", -- 15: `use` inside a name binds nothing
    "  call MPI_Barrier(MPI_COMM_WORLD)", -- 16
    "end subroutine user", -- 17
  }
  local r = scan.scan_lines(lines)
  local scopes = D.mpi_scopes(r.masked, r.defs)
  assert_eq(scopes[3], "mpi", "USE MPI: ")
  assert_eq(scopes[7], "mpi_f08", "Use mpi_f08: ")
  assert_eq(scopes[12], "mpi", "a USE continued onto the next line: ")
  assert_eq(scopes[16], "mpif.h", "a name containing `use`: ")
end)

test("a project-defined wrapper wins over the standard binding", function()
  local lines = { "program p", "  call MPI_Send(buf, n)", "end program p" }
  assert_eq(
    #only(D.analyse(lines, { openmp = true }), "mpiArgumentCount"),
    1,
    "without the project index it fires: "
  )
  local ds =
    only(D.analyse(lines, { openmp = true, project = { mpi_send = true } }), "mpiArgumentCount")
  assert_eq(#ds, 0, "the project's own MPI_Send owns the name: ")
end)

-- ---------------------------------------------------------------------------
-- Rules 3-7
-- ---------------------------------------------------------------------------

test("a parallel region without default(none) warns; its clause anywhere silences it", function()
  local lines = {
    "subroutine s(a)", -- 1
    "  real, intent(inout) :: a(:)", -- 2
    "  integer :: i", -- 3
    "  !$omp parallel do private(i)  ! hot loop", -- 4: reported
    "  do i = 1, size(a)", -- 5
    "  end do", -- 6
    "  !$omp end parallel do", -- 7: an end directive, never
    "  !$omp parallel do &", -- 8: clause on the continuation line
    "  !$omp& private(i) default(none) shared(a)", -- 9
    "  do i = 1, size(a)", -- 10
    "  end do", -- 11
    "  !$OMP PARALLEL", -- 12: reported, any case
    "  !$OMP END PARALLEL", -- 13
    "  !$omp do", -- 14: worksharing inside a region, not a region
    "  !$omp end do", -- 15
    "  !$acc parallel loop", -- 16: OpenACC
    "  !$omp target teams distribute parallel do default ( none )", -- 17: spaced clause
    "end subroutine s", -- 18
  }
  local ds = only(D.analyse(lines, { openmp = true }), "ompDefaultNone")
  assert_eq(#ds, 2, "lines 4 and 12 only: ")
  assert_eq(ds[1].range.start.line, 3, "the first region: ")
  assert_eq(covered(lines, ds[1]), "!$omp parallel", "the underline is the directive: ")
  assert_eq(ds[2].range.start.line, 11, "the bare PARALLEL: ")
  assert_eq(ds[1].severity, 2, "a warning: ")
  assert_true(
    ds[1].message:find("`!$omp parallel do`", 1, true) ~= nil,
    "naming the construct: " .. ds[1].message
  )

  local fixed = {
    "      subroutine s(n)",
    "c$omp parallel do",
    "c$omp+default(none) shared(n)",
    "      end",
  }
  assert_eq(
    #only(D.analyse(fixed, { openmp = true, fixed = true }), "ompDefaultNone"),
    0,
    "fixed-form continuation: "
  )
end)

test("a long `!$omp&` chain costs time linear in its length", function()
  --- The time D.directives takes over a parallel do continued on `n` lines
  --- (best of `runs`), after checking it read the chain as one directive.
  ---@param n integer
  ---@param runs integer
  ---@return number ms
  local function chain_ms(n, runs)
    local lines = { "!$omp parallel do &" }
    for k = 1, n do
      lines[k + 1] = ("!$omp& private(a%d) &"):format(k)
    end
    lines[#lines + 1] = "!$omp& default(none)"
    local best = math.huge
    for _ = 1, runs do
      local start = vim.uv.hrtime()
      local ds = D.directives(lines, false)
      best = math.min(best, (vim.uv.hrtime() - start) / 1e6)
      assert_eq(#ds, 1, n .. " lines, one directive: ")
      local tail = ("private%%(a%d%%)%%s+default%%(none%%)$"):format(n)
      assert_true(ds[1].text:find(tail) ~= nil, "the last two lines end its text: ")
    end
    return best
  end
  local short, long = chain_ms(1000, 3), chain_ms(10000, 1)
  -- Ten times the lines: about ten times the time when linear, a hundred
  -- when quadratic.
  assert_true(
    long < 30 * short + 5,
    ("10000 lines took %.1f ms, 1000 lines %.1f ms: "):format(long, short)
  )
end)

test("an unnamed critical warns, a named one does not", function()
  local lines = {
    "program p", -- 1
    "  !$omp critical", -- 2
    "  !$omp end critical", -- 3
    "  !$omp critical (update_total)", -- 4
    "  !$omp end critical (update_total)", -- 5
    "  !$omp critical(io)", -- 6
    "end program p", -- 7
  }
  local ds = only(D.analyse(lines, { openmp = true }), "ompCriticalUnnamed")
  assert_eq(#ds, 1, "one: ")
  assert_eq(ds[1].range.start.line, 1, "the unnamed one: ")
end)

test("a module or the program must own the file name", function()
  local mod = { "module physics", "end module physics" }
  local function count(lines, path)
    return #only(D.analyse(lines, { openmp = true, path = path }), "moduleFileName")
  end
  assert_eq(count(mod, "/src/physics.f90"), 0, "matching name: ")
  assert_eq(count(mod, "/src/Physics.F90"), 0, "case-insensitively, any extension: ")
  assert_eq(count(mod, nil), 0, "no path, no rule: ")
  local ds = only(D.analyse(mod, { openmp = true, path = "/src/phys.f90" }), "moduleFileName")
  assert_eq(#ds, 1, "a mismatch: ")
  assert_eq(covered(mod, ds[1]), "physics", "on the module name: ")
  assert_eq(
    ds[1].message,
    "module `physics` is in file `phys.f90`; name the file `physics.f90`",
    "the message: "
  )

  local two = { "module a", "end module a", "module b", "end module b" }
  assert_eq(count(two, "/src/b.f90"), 0, "one of several is enough (S211 owns the rest): ")
  assert_eq(count({ "program main", "end program main" }, "/src/run.f90"), 1, "a program counts: ")
  assert_eq(
    count({ "submodule (a) a_impl", "end submodule a_impl" }, "/src/x.f90"),
    0,
    "submodules do not: "
  )
  assert_eq(
    count({ "subroutine helper()", "end subroutine helper" }, "/src/x.f90"),
    0,
    "nor bare procedures: "
  )
end)

test("naming conventions apply only when configured", function()
  local lines = {
    "module physics", -- 1: module name off
    "  use, intrinsic :: iso_fortran_env, only: wp => real64, int32", -- 2: wp off, int32 not a definition
    "  integer, parameter :: dp = selected_real_kind(15, 307), nmax = 10", -- 3: dp ok, nmax not a kind
    "  integer, parameter :: double = kind(1.0d0)", -- 4: off
    "  type :: particle", -- 5: off
    "  end type particle", -- 6
    "  type :: cell_t", -- 7: ok
    "  end type cell_t", -- 8
    "end module physics", -- 9
  }
  local naming = { module = { "_mod$" }, type = { "_t$" }, kind = { "^[sdq]p$", "^i[1248]$" } }
  local got = {} ---@type string[]
  for _, d in ipairs(D.analyse(lines, { openmp = true, naming = naming })) do
    if d.code == "moduleNaming" or d.code == "typeNaming" or d.code == "kindNaming" then
      got[#got + 1] = ("%s:%d:%s"):format(d.code, d.range.start.line + 1, covered(lines, d))
    end
  end
  assert_deep_eq(
    got,
    { "moduleNaming:1:physics", "kindNaming:2:wp", "kindNaming:4:double", "typeNaming:5:particle" },
    "exactly the names that miss: "
  )
  assert_eq(
    #only(D.analyse(lines, { openmp = true }), "moduleNaming"),
    0,
    "no convention, no rule: "
  )
  local broken = D.analyse(lines, { openmp = true, naming = { module = { "[" } } })
  assert_eq(
    #only(broken, "moduleNaming"),
    1,
    "a malformed pattern matches nothing, without an error: "
  )
end)

test("the editor's convention wins over vim.g.fortran_naming", function()
  local editor = { module = { "_m$" } }
  vim.g.fortran_naming = { module = { "_mod$" } }
  D.configure({ naming = editor })
  assert_deep_eq(D.naming(), editor, "configured: ")
  D.configure(nil)
  assert_deep_eq(D.naming(), { module = { "_mod$" } }, "then vim.g: ")
  vim.g.fortran_naming = nil
  assert_nil(D.naming(), "then none: ")
end)

test("your own MPI_ and PMPI_ names are reported; MPI's own interfaces are not", function()
  local lines = {
    "module comm", -- 1
    "  use mpi, only: MPI_COMM_WORLD", -- 2: an import, not a definition
    "  integer :: mpi_rank_local, nrank", -- 3: reported
    "  interface", -- 4
    "    subroutine MPI_Barrier(comm, ierror)", -- 5: restating MPI's routine
    "      integer :: comm, ierror", -- 6
    "    end subroutine MPI_Barrier", -- 7
    "  end interface", -- 8
    "contains", -- 9
    "  subroutine pmpi_trace(mpi_tag)", -- 10: the procedure; the dummy is reported at its declaration
    "    integer, intent(in) :: mpi_tag", -- 11: reported
    "  end subroutine pmpi_trace", -- 12
    "end module comm", -- 13
  }
  local got = {} ---@type string[]
  for _, d in ipairs(only(D.analyse(lines, { openmp = true }), "mpiReservedName")) do
    got[#got + 1] = ("%d:%s"):format(d.range.start.line + 1, covered(lines, d))
  end
  assert_deep_eq(
    got,
    { "3:mpi_rank_local", "10:pmpi_trace", "11:mpi_tag" },
    "the file's own names, once each: "
  )
end)

-- ---------------------------------------------------------------------------
-- The push path
-- ---------------------------------------------------------------------------

--- One violation of each original rule and nothing else: the program is named
--- after its file (rule 5) and the region scopes its variables (rule 3).
---@param name string the file's base name
---@return string[]
local function both(name)
  return {
    "program " .. name,
    "  implicit none",
    "  integer :: rank",
    "!$OMP PARALLEL DO DEFAULT(NONE)",
    "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)",
    "end program " .. name,
  }
end

test("didOpen publishes through the dispatcher", function()
  local buf = fortran_buf(root .. "/code/push.f90", both("push"))
  local uri = nvim_compat.uri_from_buffer(buf)
  local seen = nil ---@type lsp.PublishDiagnosticsParams|nil
  local srv = lsp.server({ ---@type vim.lsp.rpc.Client
    ---@param method string
    ---@param params table
    notification = function(method, params)
      if method == "textDocument/publishDiagnostics" then
        seen = params
      end
    end,
  })
  srv.notify("textDocument/didOpen", { textDocument = { uri = uri } })
  assert_true(
    vim.wait(30000, function()
      return seen ~= nil
    end, 20),
    "a publishDiagnostics notification arrived: "
  )
  ---@cast seen -nil

  assert_eq(seen.uri, uri, "for this document: ")
  local codes = {} ---@type (string|integer)[]
  for _, d in ipairs(seen.diagnostics) do
    codes[#codes + 1] = d.code
  end
  table.sort(codes)
  assert_deep_eq(codes, { "mpiArgumentCount", "ompDirectiveWithoutFlag" }, "both rules fired: ")
  for _, d in ipairs(seen.diagnostics) do
    assert_true(
      d.codeDescription ~= nil and d.codeDescription.href ~= nil,
      d.code .. " carries an href: "
    )
  end
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test("textDocumentSync advertises save, or nvim never sends didSave", function()
  local sync = lsp.capabilities().textDocumentSync ---@type lsp.TextDocumentSyncOptions|nil
  assert_true(sync ~= nil, "document sync is declared: ")
  ---@cast sync -nil
  assert_true(sync.save ~= nil, "and `save` with it -- the didSave gate: ")
  assert_true(sync.openClose == true, "openClose stays, for didOpen/didClose: ")
end)

test("didSave recomputes and republishes", function()
  local buf = fortran_buf(root .. "/code/resave.f90", both("resave"))
  local uri = nvim_compat.uri_from_buffer(buf)
  local seen = nil ---@type lsp.PublishDiagnosticsParams|nil
  local srv = lsp.server({ ---@type vim.lsp.rpc.Client
    ---@param method string
    ---@param params table
    notification = function(method, params)
      if method == "textDocument/publishDiagnostics" then
        seen = params
      end
    end,
  })
  srv.notify("textDocument/didOpen", { textDocument = { uri = uri } })
  assert_true(
    vim.wait(30000, function()
      return seen ~= nil
    end, 20),
    "the first publish arrived: "
  )
  ---@cast seen -nil
  assert_eq(#seen.diagnostics, 2, "two rules on the way in: ")

  -- Repair the call in the buffer and save: the count rule must stand down.
  vim.api.nvim_buf_set_lines(
    buf,
    4,
    5,
    false,
    { "  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)" }
  )
  seen = nil
  srv.notify("textDocument/didSave", { textDocument = { uri = uri } })
  assert_true(
    vim.wait(30000, function()
      return seen ~= nil
    end, 20),
    "a second publish arrived: "
  )
  -- `seen` was reset to nil above; the wait just asserted the new publish.
  ---@cast seen lsp.PublishDiagnosticsParams
  local codes = {} ---@type (string|integer)[]
  for _, d in ipairs(seen.diagnostics) do
    codes[#codes + 1] = d.code
  end
  assert_deep_eq(codes, { "ompDirectiveWithoutFlag" }, "only the directive warning is left: ")
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test("didClose withdraws them", function()
  local seen = nil ---@type lsp.PublishDiagnosticsParams|nil
  local srv = lsp.server({ ---@type vim.lsp.rpc.Client
    ---@param method string
    ---@param params table
    notification = function(method, params)
      if method == "textDocument/publishDiagnostics" then
        seen = params
      end
    end,
  })
  srv.notify("textDocument/didClose", { textDocument = { uri = "file:///nowhere/x.f90" } })
  assert_true(
    vim.wait(5000, function()
      return seen ~= nil
    end, 10),
    "a notification arrived: "
  )
  ---@cast seen -nil
  assert_eq(seen.uri, "file:///nowhere/x.f90", "for the closed document: ")
  assert_eq(#seen.diagnostics, 0, "an EMPTY list, not nil: ")
end)

test("a real client sees code and codeDescription.href", function()
  local buf = fortran_buf(root .. "/code/live.f90", both("live"))
  local id = lsp.attach(buf)
  assert_true(id ~= nil, "the server attached: ")
  assert_true(
    vim.wait(30000, function()
      return #vim.diagnostic.get(buf) > 0
    end, 50),
    "diagnostics reached vim.diagnostic: "
  )

  local by_code = {} ---@type table<string|integer, vim.Diagnostic>
  for _, d in ipairs(vim.diagnostic.get(buf)) do
    -- A diagnostic without a code would already fail here: t[nil] = v raises.
    by_code[assert(d.code)] = d
  end
  assert_true(by_code.ompDirectiveWithoutFlag ~= nil, "the OpenMP rule is visible client-side: ")
  assert_true(by_code.mpiArgumentCount ~= nil, "the MPI rule is visible client-side: ")
  assert_eq(by_code.mpiArgumentCount.source, "fortran-extras", "source survives: ")

  -- The point of pushing rather than pulling: nvim parks the raw LSP
  -- diagnostic under user_data.lsp, which is the only place the href lives.
  local href =
    vim.tbl_get(by_code.ompDirectiveWithoutFlag, "user_data", "lsp", "codeDescription", "href")
  assert_true(href ~= nil, "codeDescription.href survived into user_data.lsp: ")
  assert_true(
    href:sub(-#"#ompdirectivewithoutflag") == "#ompdirectivewithoutflag",
    "and still anchors: " .. href
  )
  vim.api.nvim_buf_delete(buf, { force = true })
end)

-- ---------------------------------------------------------------------------
-- Slicing: the analysis yields to the event loop and publishes when complete
-- ---------------------------------------------------------------------------

--- Blocks of free-form source that between them fire every rule: modules
--- with kind parameters and derived types, F77 and mpi_f08 scopes with short
--- MPI calls (one continued), regions with and without default(none) and a
--- continued directive, an unnamed critical, the user's own MPI_ name, an
--- interface restating an MPI routine, a continued string.
local FREE_BLOCKS = {
  {
    "module solver_%d",
    "  use iso_fortran_env, only: dp => real64",
    "  integer, parameter :: wp = selected_real_kind(15)",
    "  type :: grid_%d",
    "    real :: x",
    "  end type",
    "  interface",
    "    subroutine MPI_Barrier(comm, ierror)",
    "      integer :: comm, ierror",
    "    end subroutine",
    "  end interface",
    "contains",
  },
  {
    "  subroutine work_%d(n)",
    "    include 'mpif.h'",
    "    integer :: n, ierr, rank, mpi_mine",
    "    call MPI_Comm_rank(MPI_COMM_WORLD, rank)",
    "    call MPI_Send(buf, n, MPI_REAL, 0, 1, &",
    "      MPI_COMM_WORLD)",
    "!$omp parallel do private(i) &",
    "!$omp& shared(a)",
    "    do i = 1, n",
    "      a(i) = i  ! !$omp critical",
    "    end do",
    "!$omp end parallel do",
    "!$omp parallel default(none)",
    "!$omp critical",
    "!$omp end critical",
    "!$omp end parallel",
    "!$ call omp_set_num_threads(4)",
    "  end subroutine",
  },
  {
    "  subroutine f08_%d()",
    "    use mpi_f08",
    "    call MPI_Barrier(MPI_COMM_WORLD)",
    "    print *, 'abc &",
    "    &call mpi_init'",
    "  end subroutine",
    "end module",
    "",
  },
}

--- The same rules in fixed form.
local FIXED_BLOCKS = {
  {
    "      SUBROUTINE WORK%d(N)",
    "      INCLUDE 'mpif.h'",
    "      INTEGER N, IERR, RANK",
    "C     A comment line between statements",
    "      CALL MPI_COMM_RANK(MPI_COMM_WORLD, RANK)",
    "      CALL MPI_SEND(BUF, N, MPI_REAL, 0, 1,",
    "     &              MPI_COMM_WORLD)",
    "C$OMP PARALLEL DO PRIVATE(I)",
    "C$OMP+SHARED(A)",
    "      DO I = 1, N",
    "        A(I) = I",
    "      END DO",
    "C$OMP END PARALLEL DO",
    "!$OMP CRITICAL",
    "!$OMP END CRITICAL",
    "      END",
  },
}

--- `n` lines repeating `blocks`, each `%d` numbered per repeat.
---@param blocks string[][]
---@param n integer
---@return string[]
local function realish(blocks, n)
  local out, k = {}, 0 ---@type string[], integer
  while #out < n do
    k = k + 1
    for _, block in ipairs(blocks) do
      for _, line in ipairs(block) do
        if #out < n then
          out[#out + 1] = line:format(k)
        end
      end
    end
  end
  return out
end

--- The project's signature index for `root`, built and cached.
---@return table<string, table>
local function signatures()
  local sigs = nil ---@type table<string, table>|nil
  require("andrew.fortran.lsp_inlayhint").ensure_signatures(root, function(s)
    sigs = s
  end)
  assert_true(
    vim.wait(30000, function()
      return sigs ~= nil
    end, 10),
    "the signature index was built: "
  )
  ---@cast sigs -nil
  return sigs
end

test("a sliced analysis publishes exactly the whole analysis, and lets the loop run", function()
  local IH = require("andrew.fortran.lsp_inlayhint")
  D.configure({ naming = { module = { "^m_" }, type = { "_t$" }, kind = { "^dp$" } } })
  local cases = {
    { name = "realish.f90", ft = "fortran_free", lines = realish(FREE_BLOCKS, 20000), rules = 9 },
    { name = "realish.f", ft = "fortran_fixed", lines = realish(FIXED_BLOCKS, 6000), rules = 4 },
  }
  for _, case in ipairs(cases) do
    local path = root .. "/code/" .. case.name
    local buf = fortran_buf(path, case.lines)
    vim.bo[buf].filetype = case.ft
    local sigs = signatures()
    -- Turns of the event loop taken while the analysis runs: none when it
    -- runs whole inside compute.
    local got, turns = nil, 0 ---@type table[]|nil, integer
    local timer = assert(vim.uv.new_timer())
    timer:start(1, 1, function()
      if got == nil then
        turns = turns + 1
      end
    end)
    D.compute(buf, function(diagnostics)
      got = diagnostics
    end)
    assert_true(
      vim.wait(30000, function()
        return got ~= nil
      end, 1),
      case.name .. ": the analysis completed: "
    )
    timer:stop()
    timer:close()

    local project = {} ---@type table<string, boolean>
    for lname, sig in pairs(sigs) do
      if sig.builtin ~= true then
        project[lname] = true
      end
    end
    local whole = D.analyse(case.lines, {
      openmp = false,
      fixed = IH.is_fixed(buf, path),
      project = project,
      sigs = sigs,
      path = path,
      naming = D.naming(),
    })
    local codes = {} ---@type table<string, boolean>
    for _, d in ipairs(whole) do
      codes[d.code] = true
    end
    assert_eq(#vim.tbl_keys(codes), case.rules, case.name .. ": rules fired: ")
    assert_deep_eq(got, whole, case.name .. ": sliced == whole: ")
    assert_true(turns > 0, case.name .. ": the event loop ran during the analysis: ")
    vim.api.nvim_buf_delete(buf, { force = true })
  end
  D.configure(nil)
end)

test("a newer didSave supersedes the run in flight, and didClose stops it", function()
  local buf = fortran_buf(root .. "/code/supersede.f90", realish(FREE_BLOCKS, 20000))
  local uri = nvim_compat.uri_from_buffer(buf)
  signatures()
  local published = {} ---@type { version: integer|nil, n: integer }[]
  ---@param diagnostics table[]
  ---@param version integer|nil
  local function publish(_, diagnostics, version)
    published[#published + 1] = { version = version, n = #diagnostics }
  end

  local start = vim.uv.hrtime()
  D.on_change({ textDocument = { uri = uri, version = 1 } }, publish)
  D.on_change({ textDocument = { uri = uri, version = 2 } }, publish)
  assert_true(
    vim.wait(30000, function()
      return #published > 0
    end, 1),
    "a publish arrived: "
  )
  local run_ms = (vim.uv.hrtime() - start) / 1e6
  -- Run 1 started first and would have finished first.
  assert_eq(published[1].version, 2, "the first publish is the newer run's: ")
  vim.wait(math.ceil(run_ms), function()
    return false
  end, 5)
  assert_eq(#published, 1, "the superseded run never publishes: ")

  D.on_change({ textDocument = { uri = uri, version = 3 } }, publish)
  D.on_close({ textDocument = { uri = uri } }, publish)
  vim.wait(math.ceil(2 * run_ms), function()
    return #published > 2
  end, 5)
  assert_eq(#published, 2, "after the close, nothing but its empty list: ")
  assert_eq(published[2].n, 0, "the close withdrew them: ")
  vim.api.nvim_buf_delete(buf, { force = true })
end)

vim.fn.delete(root, "rf")
_H.finish()
