-- Spec for lua/andrew/fortran/case.lua -- the "Fortran is written in
-- lowercase" house rule, for the names no other tool checks: intrinsic and
-- project procedures, module / type / program names, and the dotted logical
-- operators.
--
-- WHAT MAKES THIS HARD, and therefore what is pinned here:
--
-- Fortran spells a type specification and an intrinsic call identically.
-- `REAL(8) :: X` declares a variable; `Y = REAL(I)` calls the REAL intrinsic.
-- Same six characters, same following parenthesis, opposite meanings. The type
-- keyword is fortitude's (S233) to report, so the checker suppresses
-- type-keyword intrinsics in declaration position -- and every one of those
-- suppressions has a test.
--
-- The same ambiguity governs the other direction: `ARR(3)` and `ENERGY(T)` are
-- the same syntax, so a name is only ever flagged when it is a known intrinsic
-- or a procedure the project actually defines. An unknown name is left alone.
--
-- OWNERSHIP: fortitude S233 reports keywords, type specifiers, `intent(...)`
-- arguments and `.true.` / `.false.`; fortitude MOD021 reports `.eq.` and the
-- rest of the relational family. This rule must report none of those, or the
-- user sees every one twice. The "fortitude's" tests pin that boundary.
--
-- The fix is byte-length-preserving by construction (lowercase of ASCII is the
-- same width), which is what lets edits be applied in any order without
-- recomputing columns. "fix is idempotent" pins that end to end.
--
-- Discriminating power (each verified by reintroducing the bug):
--   * "type spec in declaration position" fails if is_type_spec_context goes --
--     every `REAL(8) :: X` in the project becomes a finding.
--   * "type spec as a function prefix" fails if only the `::` half is kept.
--   * "genuine intrinsic call IS flagged" fails if suppression is widened to
--     all occurrences of type-keyword intrinsics -- the over-correction.
--   * "unknown names are never flagged" fails if the known-set filter goes,
--     at which point every array index is a finding.
--   * "comments and strings" fails if scanning stops going through mask().
--   * "already-lowercase" fails if the `actual == lname` guard goes.
--   * "definitions and end statements" fails if the NAMED_UNIT_KEYWORDS pass
--     is dropped -- calls get lowercased and their definition does not.
--   * "fix is idempotent" fails if replacement stops preserving byte length,
--     or if it rewrites towards capitals.
--   * "all_calls" fails if the opt-in for external routines is dropped.
--   * "findings are in source order" fails if the sort in scan_lines goes.
--   * "language keywords are fortitude's" fails if a keyword pass comes back
--     (e.g. andrew.fortran.keywords wired into scan_line again).
--   * "S233 and MOD021 own .TRUE. and .GT." fails if `true` / `false` or any
--     of `eq ne lt le gt ge` is added to DOTTED_OPERATORS, and also if the
--     dotted rule goes -- `.AND.` / `.EQV.` on the same line must be reported.
--   * "fortran_case_operators = false" fails if options() stops reading the
--     global or scan_line stops honouring `opts.operators`.
--   * "fix lowercases a CALL target" fails if the fix touches the keyword or
--     the variable, or rewrites in the wrong direction.
--
-- Run with: nvim --headless -u NONE -l tests/fortran_case_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true
local assert_nil, assert_deep_eq = _H.assert_nil, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local case = require("andrew.fortran.case")
local intrinsics = require("andrew.fortran.intrinsics")

-- Helpers -------------------------------------------------------------------

local PROJECT_DEFS = {
  { lname = "heating", kind = "subroutine" },
  { lname = "energy", kind = "function" },
  { lname = "state", kind = "type" },
  { lname = "physics", kind = "module" },
}

-- Any subset of fortran.case.Options, merged over the defaults below.
---@class FortranCaseOverrides
---@field enabled? boolean
---@field severity? integer
---@field intrinsics? boolean
---@field defined? boolean
---@field documented? boolean
---@field all_calls? boolean
---@field units? boolean
---@field operators? boolean
---@field fixed? boolean
---@field unit_names? table<string, string>

-- One occurrence returned by case.scan_lines (which annotates it as a bare table).
---@class FortranCaseFinding
---@field lnum integer   1-based
---@field col integer    1-based
---@field name string    the name as written
---@field want string    its lowercase replacement
---@field source string  which rule found it

-- The procedure tests exercise the PROCEDURE rule in isolation, so unit names
-- and dotted operators are off unless a test turns them on.
---@param overrides? FortranCaseOverrides
---@return fortran.case.Options
local function opts(overrides)
  local o = {
    enabled = true,
    severity = vim.diagnostic.severity.WARN,
    intrinsics = true,
    defined = true,
    documented = false,
    all_calls = false,
    units = false,
    operators = false,
    unit_names = {},
  }
  return vim.tbl_extend("force", o, overrides or {})
end

---@param lines string[]
---@param overrides? FortranCaseOverrides
---@return FortranCaseFinding[]
local function findings(lines, overrides)
  local o = opts(overrides)
  return case.scan_lines(lines, case.known_names(PROJECT_DEFS, o), o)
end

--- Every rule on, unit names resolved -- what the buffer check runs.
---@param lines string[]
---@return FortranCaseFinding[]
local function all_findings(lines)
  local o = opts({ units = true, operators = true })
  o.unit_names = case.known_units(PROJECT_DEFS, o)
  return case.scan_lines(lines, case.known_names(PROJECT_DEFS, o), o)
end

--- opts() with unit names (module / type / program) on, so the unit rule is
--- exercised alone.
---@param lines string[]
---@return FortranCaseFinding[]
local function unit_findings(lines)
  local o = opts({ units = true })
  o.unit_names = case.known_units(PROJECT_DEFS, o)
  return case.scan_lines(lines, case.known_names(PROJECT_DEFS, o), o)
end

---@param lines string[]
---@return FortranCaseFinding[]
local function operator_findings(lines)
  return findings(lines, { operators = true })
end

---@param list FortranCaseFinding[]
---@return string[]  "lnum:col name->want" per finding
local function summarize(list)
  local out = {} ---@type string[]
  for _, f in ipairs(list) do
    out[#out + 1] = string.format("%d:%d %s->%s", f.lnum, f.col, f.name, f.want)
  end
  return out
end

--- Apply every finding the way case.fix does, without a buffer.
---@param src string[]
---@param found FortranCaseFinding[]
---@return string[]
local function apply(src, found)
  local out = vim.deepcopy(src)
  for _, f in ipairs(found) do
    local line = out[f.lnum]
    out[f.lnum] = line:sub(1, f.col - 1) .. f.want .. line:sub(f.col + #f.name)
  end
  return out
end

-- ---------------------------------------------------------------------------

test("known_names labels intrinsics and project procedures apart", function()
  local known = case.known_names(PROJECT_DEFS, opts())
  assert_eq(known.sqrt, "intrinsic")
  assert_eq(known.heating, "defined")
  assert_eq(known.energy, "defined")
  assert_nil(known.state, "a derived type is not a procedure:")
  assert_nil(known.physics, "nor is a module:")
  assert_nil(known.write, "write is a statement, not an intrinsic:")
  assert_nil(known.allocate, "allocate is a statement:")
  assert_true(known.allocated ~= nil, "allocated() however is an intrinsic:")
end)

test("known_names honours the per-source switches", function()
  assert_nil(case.known_names(PROJECT_DEFS, opts({ intrinsics = false })).sqrt)
  assert_nil(case.known_names(PROJECT_DEFS, opts({ defined = false })).heating)
end)

test("type spec in declaration position is not a call", function()
  assert_deep_eq(summarize(findings({
    "  REAL(8) :: T",
    "  CHARACTER(LEN=*), INTENT(IN) :: MSG",
    "  TYPE(STATE), INTENT(INOUT) :: S",
    "  INTEGER(KIND=INT64) :: N",
    "  CLASS(BASE), POINTER :: P",
  })), {}, "declarations must produce nothing:")
end)

test("type spec as a function prefix is not a call", function()
  assert_deep_eq(summarize(findings({ "  REAL(8) FUNCTION ENERGY(T) RESULT(E)" })),
    { "1:20 ENERGY->energy" },
    "only the procedure name, never the REAL prefix:")
end)

test("a genuine intrinsic call IS flagged even for type-keyword names", function()
  assert_deep_eq(summarize(findings({ "  Y = REAL(I) + INT(X) + CHAR(65)" })),
    { "1:7 REAL->real", "1:17 INT->int", "1:26 CHAR->char" })
end)

test("unknown names are never flagged", function()
  assert_deep_eq(summarize(findings({
    "  Y = ARR(3) + MYLOCALTHING(4)",
    "  CALL EXTERNALLIB_THING(X)",
  })), {}, "Fortran cannot distinguish these from array indexing:")
end)

test("all_calls opts in to CALL targets the project does not define", function()
  assert_deep_eq(summarize(findings({ "  call MPI_Init(ierr)" }, { all_calls = true })),
    { "1:8 MPI_Init->mpi_init" })
  assert_deep_eq(summarize(findings({ "  call MPI_Init(ierr)" })), {},
    "off by default -- external libraries have their own conventions:")
end)

test("call with arbitrary whitespace is flagged at the callee", function()
  assert_deep_eq(summarize(findings({
    "  call HEATING(t)",
    "  call        HEATING(t)",
    "  call\tHEATING(t)",
  })), { "1:8 HEATING->heating", "2:15 HEATING->heating", "3:8 HEATING->heating" })
end)

test("an argument-less call is flagged -- the CALL rule, not the paren rule", function()
  -- With parentheses present the paren scan would find these anyway, so this
  -- is the case that actually exercises `call <whitespace> NAME`.
  assert_deep_eq(summarize(findings({
    "  call HEATING",
    "  call        HEATING",
    "  call\tHEATING",
  })), { "1:8 HEATING->heating", "2:15 HEATING->heating", "3:8 HEATING->heating" })
end)

test("comments and string literals are never flagged", function()
  assert_deep_eq(summarize(findings({
    "  ! CALL HEATING(T) AND SQRT(X)",
    "  WRITE(*,*) 'CALL HEATING(T)'",
  })), {})
end)

test("already-lowercase names produce no finding", function()
  assert_deep_eq(summarize(findings({
    "  CALL heating(T)",
    "  Y = sqrt(X)",
    "  call mpi_init(ierr)",
  }, { all_calls = true })), {})
end)

test("mixed case is flagged, including a single capital letter", function()
  assert_deep_eq(summarize(findings({ "  y = sqrT(x)" })), { "1:7 sqrT->sqrt" })
end)

test("definitions and end statements are flagged with their calls", function()
  assert_deep_eq(summarize(findings({
    "SUBROUTINE HEATING(T)",
    "  CALL HEATING(T)",
    "END SUBROUTINE HEATING",
  })), { "1:12 HEATING->heating", "2:8 HEATING->heating", "3:16 HEATING->heating" },
    "a half-converted procedure is worse than one left in capitals:")
end)

test("each name is reported once even when several rules match it", function()
  -- `subroutine Heating(` matches both the paren scan and the unit-keyword
  -- scan; the finding must not be duplicated.
  assert_eq(#findings({ "subroutine Heating(t)" }), 1)
end)

test("to_diagnostics converts to 0-based nvim ranges", function()
  local diags = case.to_diagnostics(findings({ "  call Heating(t)" }), vim.diagnostic.severity.WARN)
  assert_eq(#diags, 1)
  assert_eq(diags[1].lnum, 0, "0-based line:")
  assert_eq(diags[1].col, 7, "0-based column:")
  assert_eq(diags[1].end_col, 14, "range covers exactly the name:")
  assert_eq(diags[1].source, "fortran-case")
  assert_eq(diags[1].code, "lowercase")
  assert_eq(diags[1].message, "defined 'Heating' should be 'heating'")
  assert_eq(diags[1].severity, vim.diagnostic.severity.WARN)
end)

test("fix rewrites only the names and is idempotent", function()
  local lines = {
    "SUBROUTINE HEATING(T)",
    "  REAL(8) :: T, ARR(10)",
    "  ! CALL HEATING(T)",
    "  CALL        HEATING(T)",
    "  T = ENERGY(T) + ARR(3) + SQRT(T)",
    "  WRITE(*,*) 'CALL HEATING(T)'",
    "END SUBROUTINE HEATING",
  }

  local o = opts()
  local known = case.known_names(PROJECT_DEFS, o)
  ---@param src string[]
  ---@return string[]
  local function fix(src)
    return apply(src, case.scan_lines(src, known, o))
  end

  local fixed = fix(lines)
  assert_deep_eq(fixed, {
    "SUBROUTINE heating(T)",
    "  REAL(8) :: T, ARR(10)",
    "  ! CALL HEATING(T)",
    "  CALL        heating(T)",
    "  T = energy(T) + ARR(3) + sqrt(T)",
    "  WRITE(*,*) 'CALL HEATING(T)'",
    "END SUBROUTINE heating",
  })

  for i, line in ipairs(fixed) do
    assert_eq(#line, #lines[i], "replacement is byte-length preserving on line " .. i .. ":")
  end
  assert_eq(#case.scan_lines(fixed, known, o), 0, "a second pass finds nothing:")
  assert_deep_eq(fix(fixed), fixed, "fix is idempotent:")
end)

test("is_type_spec_context is exercised directly at both shapes", function()
  local scan = require("andrew.fortran.scan")
  local decl = "  REAL(8), INTENT(IN) :: T"
  assert_true(case.is_type_spec_context(scan.mask(decl), 3, "real"), "left of the `::`:")

  local prefix = "REAL(8) FUNCTION ENERGY(T)"
  assert_true(case.is_type_spec_context(scan.mask(prefix), 1, "real"), "prefix of a function statement:")

  local call = "  Y = REAL(I)"
  assert_true(not case.is_type_spec_context(scan.mask(call), 7, "real"), "a genuine call is not a type spec:")
end)

test("every ambiguous type keyword is guarded, and only the ambiguous ones", function()
  -- The suppression only matters for names that are BOTH a type keyword and an
  -- intrinsic procedure -- those are the ones the checker would otherwise flag
  -- inside a declaration. Each must appear in both sets.
  for _, name in ipairs({ "real", "logical", "len", "int", "char", "cmplx", "dble", "kind" }) do
    assert_true(intrinsics.type_spec[name], name .. " must be treated as a type keyword")
    assert_true(intrinsics.set[name], name .. " must also be a known intrinsic")
  end

  -- These are type keywords with no intrinsic of the same name. Listing them
  -- in type_spec is harmless (nothing ever looks them up) but listing them as
  -- INTRINSICS would be a bug: `INTEGER :: N` would become a finding on any
  -- line without a `::`, e.g. inside an interface body.
  for _, name in ipairs({ "integer", "character", "double", "type", "class" }) do
    assert_true(intrinsics.type_spec[name], name .. " must be treated as a type keyword")
    assert_nil(intrinsics.set[name], name .. " is not an intrinsic procedure")
  end
end)

test("findings are in source order within a line", function()
  -- The dotted rule runs after the CALL rule, so `HEATING` is found before
  -- the `.AND.` to its left; the sort puts them back in reading order.
  assert_deep_eq(summarize(all_findings({ "    IF (A .AND. B) CALL HEATING(T)", "    WRITE(*,*) TRIM(S)" })), {
    "1:12 AND->and", "1:25 HEATING->heating", "2:16 TRIM->trim",
  })
end)

-- ---------------------------------------------------------------------------
-- What fortitude owns (S233 keywords and literals, MOD021 relational operators)
-- ---------------------------------------------------------------------------

test("language keywords are fortitude's, never reported here", function()
  assert_deep_eq(summarize(all_findings({
    "      SUBROUTINE STEP(S)",
    "      INTEGER, INTENT(INOUT) :: S",
    "      REAL(8) :: X",
    "      IF (S > 0) THEN",
    "        DO I = 1, 10",
    "          CALL STEP(S)",
    "        END DO",
    "      ELSE",
    "        WRITE(*,*) S",
    "      END IF",
    "      CONTAINS",
    "      END SUBROUTINE STEP",
  })), {}, "S233 reports every one of these; a second report is noise:")
end)

test("S233 and MOD021 own .TRUE. and .GT.; the logical operators are ours", function()
  assert_deep_eq(summarize(operator_findings({
    "    IF (X .GT. 1.0 .AND. FLAG .EQV. .TRUE.) THEN",
    "    OK = A .EQ. B .OR. C .NE. D .AND. E .LT. F .AND. G .LE. H .AND. I .GE. J",
    "    LOGICAL :: DONE = .FALSE.",
  })), {
    "1:21 AND->and", "1:32 EQV->eqv",
    "2:20 OR->or", "2:34 AND->and", "2:49 AND->and", "2:64 AND->and",
  }, "only the logical operators -- literals are S233's, relational MOD021's:")
end)

test("dotted operators are lowercased between their dots", function()
  local lines = { "    if (a .AND. .NOT. b .OR. c .EQV. d .NEQV. e) then" }
  local found = operator_findings(lines)
  assert_deep_eq(summarize(found), {
    "1:12 AND->and", "1:18 NOT->not", "1:26 OR->or", "1:33 EQV->eqv", "1:41 NEQV->neqv",
  })
  assert_deep_eq(apply(lines, found), { "    if (a .and. .not. b .or. c .eqv. d .neqv. e) then" },
    "only the letters -- the dots keep the replacement the same width:")
end)

test("a dotted operator right of a `::` is still an operator", function()
  -- `logical :: flag = .NOT. done` puts the operator in the entity list. A
  -- `.not.` is never a variable name, so no declaration guard may hide it.
  assert_deep_eq(summarize(operator_findings({ "  logical :: flag = .NOT. done" })), {
    "1:22 NOT->not",
  })
end)

test("a dotted word that is not an operator is left alone", function()
  assert_deep_eq(summarize(operator_findings({ "    if (a .MYOP. b) then" })), {},
    "user-defined operators are not the config's business:")
end)

test("operators in comments and strings are untouched", function()
  assert_deep_eq(summarize(operator_findings({
    "    ! a .AND. b",
    "    s = '.OR.'",
  })), {})
end)

test("fortran_case_operators = false disables the dotted rule", function()
  local saved = vim.g.fortran_case_operators
  local line = { "    IF (A .AND. B) X = 1" }

  vim.g.fortran_case_operators = nil
  local on = case.options()
  assert_true(on.operators, "the dotted rule is on by default:")
  assert_deep_eq(summarize(case.scan_lines(line, {}, on)), { "1:12 AND->and" })

  vim.g.fortran_case_operators = false
  local off = case.options()
  assert_deep_eq(summarize(case.scan_lines(line, {}, off)), {}, "false turns it off:")

  vim.g.fortran_case_operators = saved
end)

test("fix lowercases a CALL target and leaves the keyword and the variable", function()
  local lines = { "      CALL HEATING(T)" }
  assert_deep_eq(apply(lines, all_findings(lines)), { "      CALL heating(T)" },
    "CALL is S233's and T is a variable; only the procedure name is ours:")
end)

-- ---------------------------------------------------------------------------
-- Module, submodule, program and derived-type NAMES
-- ---------------------------------------------------------------------------

test("unit names are opt-outable and off does not reach them", function()
  local off = opts()
  assert_deep_eq(case.known_units(PROJECT_DEFS, off), {}, "units = false yields nothing:")
  local on = opts({ units = true })
  assert_eq(case.known_units(PROJECT_DEFS, on).physics, "module")
  assert_eq(case.known_units(PROJECT_DEFS, on).state, "type")
  assert_nil(case.known_units(PROJECT_DEFS, on).heating, "a subroutine is not a unit:")
end)

test("a unit name is found next to every keyword that can introduce it", function()
  assert_deep_eq(summarize(unit_findings({
    "MODULE PHYSICS",
    "END MODULE PHYSICS",
    "  USE PHYSICS",
    "  USE PHYSICS, ONLY: X",
    "  TYPE :: STATE",
    "  END TYPE STATE",
    "  TYPE(STATE) :: S",
    "  CLASS(STATE), POINTER :: P",
    "  TYPE, EXTENDS(STATE) :: BIG",
  })), {
    "1:8 PHYSICS->physics",
    "2:12 PHYSICS->physics",
    "3:7 PHYSICS->physics",
    "4:7 PHYSICS->physics",
    "5:11 STATE->state",
    "6:12 STATE->state",
    "7:8 STATE->state",
    "8:9 STATE->state",
    "9:17 STATE->state",
  })
end)

test("a structure constructor is caught by the invocation scan", function()
  assert_deep_eq(summarize(unit_findings({ "    S = STATE(1.0D0)" })), { "1:9 STATE->state" })
end)

test("a variable that merely resembles a unit name is left alone", function()
  assert_deep_eq(summarize(unit_findings({
    "  REAL :: STATE_OF_CHARGE, PHYSICS_MODE",
    "  X = STATE_OF_CHARGE",
  })), {}, "the unit rule only fires next to a unit keyword:")
end)

-- ---------------------------------------------------------------------------
-- Import and access lists
-- ---------------------------------------------------------------------------

test("only: and access statements name procedures, declarations do not", function()
  assert_deep_eq(summarize(findings({
    "  USE PHYSICS, ONLY: HEATING, ENERGY",
    "  PUBLIC :: HEATING",
    "  INTRINSIC :: SQRT",
  })), {
    "1:22 HEATING->heating", "1:31 ENERGY->energy",
    "2:13 HEATING->heating",
    "3:16 SQRT->sqrt",
  })

  -- The same syntax in a type declaration declares variables of those names.
  assert_deep_eq(summarize(findings({ "  REAL :: ENERGY, HEATING" })), {},
    "`REAL :: ENERGY` declares a variable, it does not name the function:")
end)

_H.finish()
