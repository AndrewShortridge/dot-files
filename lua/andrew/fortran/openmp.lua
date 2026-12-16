-- =============================================================================
-- OpenMP support for Fortran
-- =============================================================================
--
-- SCOPE, HONESTLY STATED
--
-- A survey of every Fortran file in this user's trees on 2026-09-06 found
-- ZERO OpenMP: no `!$OMP` directives, no `omp_*` runtime calls, no
-- `USE omp_lib`. The only OpenMP on the machine is inside CHARMM and LAMMPS,
-- which are third-party and never edited here. This module was added anyway,
-- deliberately and with that known, so the tooling is already correct on the
-- day the first directive is written rather than silently wrong.
--
-- WHAT `-fopenmp` BUYS
--
-- Without it gfortran treats `!$OMP` as an ordinary comment, so a malformed
-- directive is silently ignored -- the worst failure mode available, because
-- the code then compiles and runs single-threaded. With it the directive is
-- parsed:
--
--     !$OMP PARALLEL DO PRIVATE(I) BOGUSCLAUSE(N)
--     Error: Failed to match clause at (1)
--     Error: Unexpected !$OMP END PARALLEL DO statement at (1)
--
-- Two notes on the flag. It implies `-frecursive`, which suppresses the
-- `-Wsurprising` "moved from stack to static storage" warnings -- that is a
-- real change to this project's current output, and it is the correct one,
-- since those warnings describe a hazard that only matters under threading.
-- And under `-fsyntax-only` no OpenMP runtime is linked, so the flag is free
-- for a project that has no OpenMP at all.
--
-- The `omp_*` signatures below feed andrew.fortran.lsp_inlayhint through the
-- same seeding path as the MPI ones; see andrew.fortran.mpi for why builtins
-- are seeded after the project scan rather than before it.
--
-- WHAT IS NOT HERE ANY MORE
--
-- `doc_keys` and `best_key` used to map a word on a directive line onto a key
-- of snippets/fortran-docs.json, trying both the `omp_<w>` and `omp<w>`
-- spellings and breaking the tie on body length. Nothing needs them now:
-- `registry.directive(word)` is the one door onto directive and clause
-- documentation, and hover (lsp_hover), completion (lsp_completion) and the
-- highlighter (highlight.spans) all go through it. `sentinel` stays, because
-- deciding WHETHER a line is a directive or conditional-compilation line is
-- still this module's job: it is the ONE recogniser, shared by the
-- highlighter, the semantic tokens, hover, completion, signature help and
-- the ompDirectiveWithoutFlag diagnostic, and the one place that knows
-- `!$acc` belongs to OpenACC and not to us (see `M.sentinel`).

local scan = require("andrew.fortran.scan")

local M = {}

--- Dummy-argument names for the OpenMP Fortran runtime (`omp_lib`), keyed by
--- LOWERCASE name. Zero-argument queries are present with an empty list for
--- the same reason as MPI_WTIME: naming the routine costs one line and makes
--- the table a complete answer.
---@type table<string, string[]>
M.SIGNATURES = {
  -- Thread team
  omp_set_num_threads = { "num_threads" },
  omp_get_num_threads = {},
  omp_get_max_threads = {},
  omp_get_thread_num = {},
  omp_get_num_procs = {},
  omp_in_parallel = {},
  omp_get_thread_limit = {},

  -- Nesting and levels
  omp_set_dynamic = { "dynamic_threads" },
  omp_get_dynamic = {},
  omp_set_nested = { "nested" },
  omp_get_nested = {},
  omp_set_max_active_levels = { "max_levels" },
  omp_get_max_active_levels = {},
  omp_get_level = {},
  omp_get_active_level = {},
  omp_get_ancestor_thread_num = { "level" },
  omp_get_team_size = { "level" },

  -- Scheduling
  omp_set_schedule = { "kind", "chunk_size" },
  omp_get_schedule = { "kind", "chunk_size" },

  -- Locks
  omp_init_lock = { "svar" },
  omp_destroy_lock = { "svar" },
  omp_set_lock = { "svar" },
  omp_unset_lock = { "svar" },
  omp_test_lock = { "svar" },
  omp_init_nest_lock = { "nvar" },
  omp_destroy_nest_lock = { "nvar" },
  omp_set_nest_lock = { "nvar" },
  omp_unset_nest_lock = { "nvar" },
  omp_test_nest_lock = { "nvar" },

  -- Timing
  omp_get_wtime = {},
  omp_get_wtick = {},
}

--- Fill `sigs` with any builtin not already defined by the project.
---
--- Names and argument lists come from `andrew.fortran.registry`, generated from
--- gfortran's own `omp_lib.f90`, which covers all 102 runtime routines rather
--- than the 31 hand-listed below and carries their real intents. SIGNATURES
--- stays as the fallback for a checkout with no generated data.
---@param sigs table<string, table>
---@return table<string, table> the same table, mutated
function M.seed(sigs)
  local ok, registry = pcall(require, "andrew.fortran.registry")
  if ok then
    local origin = registry.names()
    local seeded = false
    for lname, sig in pairs(registry.signatures()) do
      if origin[lname] == "openmp" then
        seeded = true
        if not sigs[lname] then
          sigs[lname] = { name = sig.name, args = sig.args, builtin = true }
        end
      end
    end
    if seeded then
      return sigs
    end
  end
  for lname, args in pairs(M.SIGNATURES) do
    if not sigs[lname] then
      sigs[lname] = { name = lname, args = args, builtin = true }
    end
  end
  return sigs
end

--- Byte index of the `$` of a sentinel-shaped `!$` opening `line`, by
--- source form; nil when the line has none.
---
--- Free form: `!$` as the first non-blank text (`x = 1 !$OMP` is a comment).
--- Fixed form: `!$`, `c$`, `C$` or `*$` in columns 1-2 and nowhere else; in
--- column 7 a `!` opens an ordinary comment. This is only WHERE a sentinel can
--- sit -- what follows the `$` decides whose it is (see M.sentinel), and the
--- completion `$` trigger asks this alone for a half-typed `!$OM`.
---@param line string
---@param fixed boolean|nil
---@return integer|nil
function M.sentinel_end(line, fixed)
  if fixed then
    return (scan.FIXED_COMMENT[line:byte(1)] and line:byte(2) == 36) and 2 or nil
  end
  local _, send = line:find("^%s*!%$")
  return send
end

--- Does the text after a `!$` make it the conditional-compilation sentinel?
--- Free form: a blank or nothing. Fixed form: columns 3-5 blank or a label.
---@param rest string the line after the `$`
---@param fixed boolean|nil
---@return boolean
local function conditional_after(rest, fixed)
  if fixed then
    return rest:sub(1, 3):find("^[%d \t]*$") ~= nil
  end
  return rest == "" or rest:find("^[ \t]") ~= nil
end

--- Which OpenMP sentinel opens `line`, and where it ends.
---
--- OpenMP 5.2 §3.2.2 spells both sentinels as TOKENS, not as prefixes:
---
---   * the directive sentinel is `!$omp` (fixed form also `c$omp` / `*$omp`,
---     columns 1-5) followed by a boundary: free form a non-word byte, fixed
---     form anything but a letter or `_` in column 6 (a blank or `0` opens a
---     directive, any other byte continues one);
---   * the conditional-compilation sentinel is `!$` (fixed form also `c$` /
---     `*$`). Free form: followed by a blank or the end of the line. Fixed
---     form: columns 3-5 blank or a label, column 6 the usual continuation
---     column. It turns the REST of the line into live Fortran under -fopenmp
---     and leaves it a comment without, so the same source is two programs
---     depending on a flag.
---
--- Requiring that boundary is the whole point of this function. `!$` is not a
--- reserved prefix: `!$acc parallel loop` is OpenACC, `!$ACC DATA` likewise,
--- `!$dir` is somebody else's directive and `!$x=1` is nothing at all. A
--- prefix-only test read every one of them as OpenMP, and hover, completion
--- and the highlighter each take a directive line to be a CLOSED WORLD -- so
--- on an OpenACC line hover answered from the OpenMP clause index, completion
--- offered OpenMP clauses, and the sentinel was painted as ours.
---@param line string
---@param fixed boolean|nil fixed-form source; nil or false is free form
---@return "directive"|"conditional"|nil kind
---@return integer|nil send 1-based byte index of the sentinel's `$`
function M.sentinel(line, fixed)
  if type(line) ~= "string" then
    return nil
  end
  local send = M.sentinel_end(line, fixed)
  if not send then
    return nil
  end
  local rest = line:sub(send + 1)
  -- `omp` as a whole token. `!$ompx` (the vendor-extension sentinel),
  -- `!$omp_get_wtime()` and `!$acc` are deliberately not ours.
  if rest:find(fixed and "^[oO][mM][pP]%f[^%a_]" or "^[oO][mM][pP]%f[^%w_]") then
    return "directive", send
  end
  if conditional_after(rest, fixed) then
    return "conditional", send
  end
  return nil
end

--- True when `line` is an OpenMP DIRECTIVE line (`!$omp ...`).
---
--- A conditional-compilation line (`!$ call omp_set_num_threads(4)`) is not
--- one: it is ordinary Fortran behind a two-byte prefix, so hover, signature
--- help, completion and the highlighter read it as code (see M.code_view);
--- only a directive line is the closed world of directive and clause names.
---@param line string
---@param fixed boolean|nil fixed-form source
---@return boolean
function M.is_directive(line, fixed)
  return M.sentinel(line, fixed) == "directive"
end

--- `line` with a conditional-compilation sentinel blanked out, plus what
--- M.sentinel answered for it.
---
--- `!$ use omp_lib` is ORDINARY Fortran that only compiles under -fopenmp, so
--- the text after the sentinel must read like code -- but the masker (and
--- every compiler without the flag) sees a comment and blanks the whole line.
--- Blanking just the sentinel bytes is length-preserving, so every column
--- still means what it meant. Any other line comes back unchanged: a
--- directive line is not code, and `!$acc` is a comment to a Fortran compiler.
---@param line string
---@param fixed boolean|nil fixed-form source
---@return string view
---@return "directive"|"conditional"|nil kind
---@return integer|nil send 1-based byte index of the sentinel's `$`
function M.code_view(line, fixed)
  local kind, send = M.sentinel(line, fixed)
  if kind ~= "conditional" or not send then
    return line, kind, send
  end
  return (" "):rep(send) .. line:sub(send + 1), kind, send
end

return M
