-- Spec for lua/andrew/fortran/lsp_semantic_tokens.lua -- fortran-extras'
-- semantic tokens, the library colouring of andrew.fortran.highlight for an
-- editor without extmarks (Zed) -- through the stdio host an editor talks to.
--
-- WHAT IT PINS
--
--   1. The gate. Tokens are advertised and answered only for a client whose
--      initializationOptions say `semanticTokens = true`. Neovim (in-process)
--      and Helix never do: Neovim would paint every name twice.
--   2. The legend: exactly fortranMpi and fortranOpenmp, no modifiers -- the
--      names Zed's semantic_token_rules match.
--   3. The tokens are highlight.spans' set: MPI and omp_lib names, directive
--      and clause names on `!$omp` lines, nothing in a comment or a string.
--   4. Columns in the negotiated encoding: UTF-16 for an editor that offers
--      no utf-8 (Zed), bytes for one that does.
--   5. Range answers: the rows asked for, relative to the document start.
--   6. The per-line cache: an answer after an edit equals a fresh computation.
--   7. The two fast paths (highlight.masked's comment path and lsp_stdio's
--      token framing) agree with their references.
--
-- Discriminating power (each verified by reintroducing the bug):
--   * "without the option ..." fails if lsp.lua advertises the provider
--     unconditionally, or answers requests while off.
--   * "full tokens ..." fails if a directive line goes through the masker
--     (it is a comment there) or the type numbers drift from the legend.
--   * "UTF-16 columns ..." fails if the provider ignores the declared
--     encoding, or if the host stops declaring it.
--   * "a range ..." fails if range data is encoded relative to its first row.
--   * "an answer after edits equals a fresh computation" fails if the cache
--     is keyed by row instead of line text, or a range pass evicts it.
--   * "a resumed literal holding `#` ..." fails if a resumed line is tested
--     for a comment or preprocessor line (it blanked), if a fixed-form
--     column-6 `!` or quote is read as a comment or literal, or if a
--     tab-format line is cut at byte 72 instead of column 72.
--   * "masked's comment fast path ..." fails if the fast path keeps a
--     quote-bearing line or mis-sizes the blanked tail.
--   * "a token answer frames ..." fails if the fast path drops the id or
--     emits anything vim.json would not.
--   * "the launcher passes ..." fails if the stdio script stops handing the
--     initializationOptions to the server.
--
-- Run with: nvim --headless -u NONE -l tests/fortran_semantic_tokens_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true
local assert_nil, assert_deep_eq = _H.assert_nil, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local stdio = require("andrew.fortran.lsp_stdio")
local lsp = require("andrew.fortran.lsp")
local highlight = require("andrew.fortran.highlight")
local scan = require("andrew.fortran.scan")
local nvim_compat = require("andrew.utils.nvim_compat")

local LAUNCHER = vim.fn.stdpath("config") .. "/scripts/fortran-extras-stdio.lua"
local MPI, OMP = 0, 1

local SAMPLE = table.concat({
  "program demo", -- 0
  "  use mpi", -- 1
  "  use omp_lib", -- 2
  "  implicit none", -- 3
  "  integer :: ierr, rank, i", -- 4
  "  real(8) :: t0", -- 5
  "  ! call MPI_INIT here is only a comment", -- 6
  "  call MPI_Init(ierr)", -- 7
  "  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)", -- 8
  "  t0 = omp_get_wtime()", -- 9
  "  print *, 'call MPI_INIT in a string', omp_sched_static", -- 10
  "!$omp parallel do private(i)", -- 11
  "  do i = 1, 4", -- 12
  "  end do", -- 13
  "!$omp end parallel do", -- 14
  "  print *, 'é→', MPI_COMM_WORLD; call MPI_Finalize(ierr)", -- 15
  "end program demo", -- 16
  "",
}, "\n")

-- Helpers -------------------------------------------------------------------

---@class FortranSemanticSpecClient
---@field receive fun(message: table)
---@field sent table[]

local next_id = 0

--- A hosted server that has answered `initialize`, and that answer.
---@param options table|nil initializationOptions
---@param encodings string[]|nil the editor's offered position encodings
---@return FortranSemanticSpecClient client
---@return table capabilities
local function start(options, encodings)
  local sent = {} ---@type table[]
  local receive = stdio.host(function(message)
    sent[#sent + 1] = message
  end, function() end)
  local client = { receive = receive, sent = sent }
  next_id = next_id + 1
  local id = next_id
  receive({
    jsonrpc = "2.0",
    id = id,
    method = "initialize",
    params = {
      capabilities = { general = { positionEncodings = encodings } },
      initializationOptions = options,
    },
  })
  local reply ---@type table|nil
  vim.wait(10000, function()
    reply = sent[#sent]
    return reply ~= nil and reply.id == id
  end, 5)
  assert_true(reply ~= nil and reply.id == id, "initialize was answered:")
  ---@cast reply -nil
  return client, reply.result.capabilities
end

--- Send one request and return its result (vim.NIL for null).
---@param client FortranSemanticSpecClient
---@param method string
---@param params table
---@return any
local function request(client, method, params)
  next_id = next_id + 1
  local id = next_id
  client.receive({ jsonrpc = "2.0", id = id, method = method, params = params })
  local reply ---@type table|nil
  assert_true(
    vim.wait(10000, function()
      for _, message in ipairs(client.sent) do
        if message.id == id then
          reply = message
          return true
        end
      end
      return false
    end, 5),
    method .. " was answered:"
  )
  ---@cast reply -nil
  return reply.result
end

--- A document URI inside a fresh project (a `.git` marker keeps the
--- diagnostics' project scan out of this repository).
---@param name string
---@return string
local function document(name)
  local dir = vim.fn.tempname()
  vim.fn.mkdir(dir .. "/.git", "p")
  return nvim_compat.uri_from_file_name(dir .. "/" .. name)
end

---@param client FortranSemanticSpecClient
---@param uri string
---@param text string
---@param language string|nil
local function open(client, uri, text, language)
  client.receive({
    jsonrpc = "2.0",
    method = "textDocument/didOpen",
    params = {
      textDocument = { uri = uri, languageId = language or "fortran", version = 1, text = text },
    },
  })
end

--- Relative token data -> absolute { line, col, length, type } rows.
---@param data integer[]
---@return integer[][]
local function decode(data)
  local out = {} ---@type integer[][]
  local line, col = 0, 0
  for k = 1, #data, 5 do
    line = line + data[k]
    col = data[k] == 0 and col + data[k + 1] or data[k + 1]
    out[#out + 1] = { line, col, data[k + 2], data[k + 3] }
  end
  return out
end

--- The decoded tokens of `uri`.
---@param client FortranSemanticSpecClient
---@param uri string
---@return integer[][]
local function full(client, uri)
  local result =
    request(client, "textDocument/semanticTokens/full", { textDocument = { uri = uri } })
  assert_true(type(result) == "table", "full answered tokens:")
  return decode(result.data)
end

--- The tokens of row `line` among `tokens`.
---@param tokens integer[][]
---@param line integer
---@return integer[][]
local function on_line(tokens, line)
  return vim.tbl_filter(function(t)
    return t[1] == line
  end, tokens)
end

--- Reference encoding: highlight.spans over all lines, byte columns.
---@param lines string[]
---@param fixed boolean|nil
---@return integer[][]
local function reference(lines, fixed)
  local type_of = { FortranMPIKeyword = MPI, FortranOMPKeyword = OMP }
  local out = {} ---@type integer[][]
  for _, s in ipairs((highlight.spans(lines, fixed == true))) do
    out[#out + 1] = { s.line, s.start_col, s.end_col - s.start_col, type_of[s.group] }
  end
  return out
end

local ZED = { fortls = true, semanticTokens = true }

-- The gate --------------------------------------------------------------------

test("without the option no provider is advertised and requests answer null", function()
  local helix, caps = start({ fortls = true }, { "utf-8" })
  assert_nil(caps.semanticTokensProvider, "Helix's options get no provider:")
  local uri = document("gate.f90")
  open(helix, uri, SAMPLE)
  local result =
    request(helix, "textDocument/semanticTokens/full", { textDocument = { uri = uri } })
  assert_eq(result, vim.NIL, "a stray request answers null:")

  local got ---@type table|nil
  lsp.dispatch("initialize", { capabilities = {} }, function(_, r)
    got = r
  end)
  ---@cast got -nil
  assert_nil(got.capabilities.semanticTokensProvider, "nvim's in-process client gets none:")
end)

test("with the option the legend is exactly the two types", function()
  local _, caps = start(ZED, { "utf-16" })
  assert_deep_eq(caps.semanticTokensProvider, {
    legend = {
      tokenTypes = { "fortranMpi", "fortranOpenmp" },
      tokenModifiers = {},
    },
    full = true,
    range = true,
  }, "provider:")
  assert_eq(caps.positionEncoding, "utf-16", "Zed counts in UTF-16:")
end)

-- The tokens ------------------------------------------------------------------

test("full tokens: MPI, omp_lib, its constants, directive and clause names", function()
  local zed = start(ZED, { "utf-16" })
  local uri = document("full.f90")
  open(zed, uri, SAMPLE)
  local tokens = full(zed, uri)
  local upto14 = vim.tbl_filter(function(t)
    return t[1] <= 14
  end, tokens)
  assert_deep_eq(upto14, {
    { 1, 6, 3, MPI }, -- mpi, the module
    { 2, 6, 7, OMP }, -- omp_lib
    { 7, 7, 8, MPI }, -- MPI_Init
    { 8, 7, 13, MPI }, -- MPI_Comm_rank
    { 8, 21, 14, MPI }, -- MPI_COMM_WORLD
    { 9, 7, 13, OMP }, -- omp_get_wtime
    { 10, 40, 16, OMP }, -- omp_sched_static
    { 11, 0, 2, OMP }, -- !$
    { 11, 2, 3, OMP }, -- omp
    { 11, 6, 8, OMP }, -- parallel
    { 11, 15, 2, OMP }, -- do
    { 11, 18, 7, OMP }, -- private; `i` is no clause
    { 14, 0, 2, OMP }, -- !$
    { 14, 2, 3, OMP }, -- omp; `end` names no construct
    { 14, 10, 8, OMP }, -- parallel
    { 14, 19, 2, OMP }, -- do
  }, "tokens:")
end)

test("nothing inside a comment or a string", function()
  local zed = start(ZED, { "utf-16" })
  local uri = document("skip.f90")
  open(zed, uri, SAMPLE)
  local tokens = full(zed, uri)
  assert_deep_eq(on_line(tokens, 6), {}, "`! call MPI_INIT` comment:")
  assert_deep_eq(on_line(tokens, 10), { { 10, 40, 16, OMP } }, "only the name after the string:")
end)

test("UTF-16 columns count é and → as one unit each; a utf-8 editor gets bytes", function()
  local zed = start(ZED, { "utf-16" })
  local uri = document("wide.f90")
  open(zed, uri, SAMPLE)
  assert_deep_eq(
    on_line(full(zed, uri), 15),
    { { 15, 17, 14, MPI }, { 15, 38, 12, MPI } },
    "UTF-16:"
  )

  local bytes_editor = start(ZED, { "utf-8", "utf-16" })
  local uri8 = document("wide8.f90")
  open(bytes_editor, uri8, SAMPLE)
  assert_deep_eq(
    on_line(full(bytes_editor, uri8), 15),
    { { 15, 20, 14, MPI }, { 15, 41, 12, MPI } },
    "utf-8:"
  )
end)

test("a range answers its rows, relative to the document start", function()
  local zed = start(ZED, { "utf-16" })
  local uri = document("range.f90")
  open(zed, uri, SAMPLE)
  local result = request(zed, "textDocument/semanticTokens/range", {
    textDocument = { uri = uri },
    range = { start = { line = 8, character = 4 }, ["end"] = { line = 10, character = 0 } },
  })
  assert_deep_eq(decode(result.data), {
    { 8, 7, 13, MPI },
    { 8, 21, 14, MPI },
    { 9, 7, 13, OMP },
  }, "rows 8 and 9; the end at column 0 excludes row 10:")
end)

test("fixed form: a C$OMP sentinel is a directive, a C comment is not code", function()
  local zed = start(ZED, { "utf-16" })
  local uri = document("old.f")
  open(
    zed,
    uri,
    "C     call MPI_INIT(ierr)\nC$OMP PARALLEL DO\n      call MPI_INIT(ierr)\n",
    "fortran_fixed"
  )
  assert_deep_eq(full(zed, uri), {
    { 1, 0, 2, OMP },
    { 1, 2, 3, OMP },
    { 1, 6, 8, OMP },
    { 1, 15, 2, OMP },
    { 2, 11, 8, MPI },
  }, "tokens:")
end)

-- The colouring cases -----------------------------------------------------------

--- Lines whose reading depends on a sentinel, a continued literal or a name
--- byte: the cases the spans got wrong, and the random tests' pool.
local TRICKY = {
  "!$ call omp_set_num_threads(4)",
  "!$ n = omp_get_max_threads()",
  "!$ call MPI_Barrier(MPI_COMM_WORLD, i)",
  '!$ print *, "parallel do private"',
  "!$omp parallel do private(i) ! TODO: shared reduction",
  '  print *, "abc &',
  '  &MPI_COMM_WORLD def"',
  "  ! a comment between continuation lines: MPI_Send",
  "  print *, 'it''s &",
  "  call mpi_init$(ierr); x = a%mpi_init + b % MPI_Send",
  "  call PMPI_Send(buf, 1, MPI_INTEGER, 0, 0, MPI_COMM_WORLD, ierr)",
  "  type(MPI_Status) :: st",
}

--- Open `text` and return its full tokens.
---@param text string
---@param name string file name (its extension picks the form for scan.is_fixed)
---@param language string|nil
---@return integer[][]
local function tokens_of(text, name, language)
  local zed = start(ZED, { "utf-8" })
  local uri = document(name)
  open(zed, uri, text, language)
  return full(zed, uri)
end

test("a document the editor never opened answers null and is not read from disk", function()
  local zed = start(ZED, { "utf-8" })
  local uri = document("unopened.f90")
  local path = nvim_compat.uri_to_file_name(uri)
  vim.fn.writefile({ "call MPI_Init(ierr)" }, path)
  local result = request(zed, "textDocument/semanticTokens/full", { textDocument = { uri = uri } })
  assert_eq(result, vim.NIL, "full:")
  assert_eq(vim.fn.bufnr(path), -1, "no buffer was made for the file:")
end)

test("a conditional-compilation line is code: its MPI and OpenMP names colour", function()
  local lines = { TRICKY[1], TRICKY[2], TRICKY[3], TRICKY[4] }
  local got = tokens_of(table.concat(lines, "\n"), "cond.f90")
  assert_deep_eq(got, {
    { 0, 0, 2, OMP }, -- !$
    { 0, 8, 19, OMP }, -- omp_set_num_threads
    { 1, 0, 2, OMP },
    { 1, 7, 19, OMP }, -- omp_get_max_threads
    { 2, 0, 2, OMP },
    { 2, 8, 11, MPI }, -- MPI_Barrier
    { 2, 20, 14, MPI }, -- MPI_COMM_WORLD
    { 3, 0, 2, OMP }, -- the string's `parallel do private` is no directive
  }, "tokens:")
  assert_deep_eq(got, reference(lines), "tokens == spans:")
end)

test("a directive's trailing comment is no clause", function()
  local got = tokens_of(TRICKY[5], "trail.f90")
  assert_deep_eq(got, {
    { 0, 0, 2, OMP },
    { 0, 2, 3, OMP },
    { 0, 6, 8, OMP }, -- parallel
    { 0, 15, 2, OMP }, -- do
    { 0, 18, 7, OMP }, -- private; not `shared` or `reduction` after the `!`
  }, "tokens:")
end)

test("a continued string hides the names on its continuation lines", function()
  local lines = { TRICKY[6], TRICKY[8], TRICKY[7], "  call MPI_Finalize(ierr)" }
  local got = tokens_of(table.concat(lines, "\n"), "cont.f90")
  assert_deep_eq(got, { { 3, 7, 12, MPI } }, "only the code after the literal closes:")
  assert_deep_eq(got, reference(lines), "tokens == spans:")
  -- A range starting inside the literal must know it is inside one.
  local zed = start(ZED, { "utf-8" })
  local uri = document("cont_range.f90")
  open(zed, uri, table.concat(lines, "\n"))
  local result = request(zed, "textDocument/semanticTokens/range", {
    textDocument = { uri = uri },
    range = { start = { line = 2, character = 0 }, ["end"] = { line = 4, character = 0 } },
  })
  assert_deep_eq(decode(result.data), { { 3, 7, 12, MPI } }, "range from the continuation line:")
end)

test("fixed form: column-6 continuation, column-7 `!$`, the sequence field", function()
  local pad = function(s)
    return s .. (" "):rep(72 - #s)
  end
  local lines = {
    pad("      PRINT *, 'ABC"),
    "     &MPI_COMM_WORLD DEF'",
    "      !$OMP PARALLEL",
    pad("      CALL MPI_INIT(IERR)") .. "MPI_SEND",
    "C$    CALL OMP_SET_NUM_THREADS(4)",
  }
  local got = tokens_of(table.concat(lines, "\n"), "old.f", "fortran_fixed")
  assert_deep_eq(got, {
    { 3, 11, 8, MPI }, -- MPI_INIT; not MPI_SEND in columns 73-80
    { 4, 0, 2, OMP },
    { 4, 11, 19, OMP },
  }, "tokens:")
  assert_deep_eq(got, reference(lines, true), "tokens == spans:")
end)

test("a resumed literal holding `#`, column-6 marks, tab-format lines", function()
  local free = { '  print *, "abc &', '  &#def", MPI_COMM_WORLD' }
  local got = tokens_of(table.concat(free, "\n"), "hash.f90")
  assert_deep_eq(got, { { 1, 10, 14, MPI } }, "free form, `#` inside the resumed literal:")
  assert_deep_eq(got, reference(free), "free form, tokens == spans:")
  local call = "      CALL MPI_BARRIER("
  local tab = "\tCALL MPI_INIT(IERR)"
  local fixed = {
    "      PRINT *, 'ABC" .. (" "):rep(53),
    "     &#DEF', MPI_COMM_WORLD",
    call,
    "     !MPI_COMM_WORLD, IERR)", -- `!` in column 6 continues (gfortran)
    call,
    "     'MPI_COMM_WORLD, IERR)", -- so does a quote
    -- A leading tab is columns 1-6: column 72 is byte 67, inside MPI_SEND.
    tab .. (" "):rep(62 - #tab) .. "MPI_SEND",
    call,
    -- Tab format, the digit in column 6: column 72 is byte 68.
    "\t1" .. (" "):rep(61) .. "MPI_SEND)",
  }
  got = tokens_of(table.concat(fixed, "\n"), "marks.f", "fortran_fixed")
  assert_deep_eq(got, {
    { 1, 13, 14, MPI },
    { 2, 11, 11, MPI },
    { 3, 6, 14, MPI },
    { 4, 11, 11, MPI },
    { 5, 6, 14, MPI },
    { 6, 6, 8, MPI }, -- MPI_INIT; neither MPI_SEND is whole by column 72
    { 7, 11, 11, MPI },
  }, "fixed form:")
  assert_deep_eq(got, reference(fixed, true), "fixed form, tokens == spans:")
end)

test("free form: C$OMP is no sentinel", function()
  assert_deep_eq(tokens_of("C$OMP PARALLEL DO\n", "free.f90"), {}, "tokens:")
end)

test("names: `$` is a name byte, a component is the user's, PMPI_ is MPI", function()
  local got = tokens_of(table.concat({ TRICKY[10], TRICKY[11], TRICKY[12] }, "\n"), "names.f90")
  assert_deep_eq(got, {
    { 1, 7, 9, MPI }, -- PMPI_Send
    { 1, 25, 11, MPI }, -- MPI_INTEGER
    { 1, 44, 14, MPI }, -- MPI_COMM_WORLD
    { 2, 7, 10, MPI }, -- MPI_Status
  }, "tokens:")
end)

test("the cache key holds the continued literal, not just the text", function()
  local zed = start(ZED, { "utf-8" })
  local uri = document("key.f90")
  local barrier = "call MPI_Barrier(MPI_COMM_WORLD, i)"
  local versions = {
    { "x = 1", barrier },
    { '  print *, "abc &', barrier }, -- the same text, now inside the literal
    { "x = 1", barrier },
  }
  open(zed, uri, table.concat(versions[1], "\n"))
  for version, lines in ipairs(versions) do
    if version > 1 then
      zed.receive({
        jsonrpc = "2.0",
        method = "textDocument/didChange",
        params = {
          textDocument = { uri = uri, version = version },
          contentChanges = { { text = table.concat(lines, "\n") } },
        },
      })
    end
    assert_deep_eq(full(zed, uri), reference(lines), "version " .. version .. ":")
  end
  assert_eq(#reference(versions[2]), 0, "inside the literal nothing colours:")
end)

test("an answer after edits equals a fresh computation", function()
  local seed = os.time()
  print("    seed " .. seed)
  math.randomseed(seed)
  local pool = vim.split(SAMPLE, "\n", { plain = true })
  vim.list_extend(pool, TRICKY)
  local zed = start(ZED, { "utf-8" })
  local uri = document("edits.f90")
  local lines = {} ---@type string[]
  for i = 1, 200 do
    lines[i] = pool[math.random(#pool)]
  end
  open(zed, uri, table.concat(lines, "\n"))
  for version = 2, 6 do
    local want = reference(lines)
    assert_deep_eq(full(zed, uri), want, "version " .. (version - 1) .. ":")
    -- A range anywhere answers what the full pass has on its rows.
    local first = math.random(0, #lines - 1)
    local last = math.min(#lines, first + math.random(1, 40))
    local ranged = request(zed, "textDocument/semanticTokens/range", {
      textDocument = { uri = uri },
      range = { start = { line = first, character = 0 }, ["end"] = { line = last, character = 0 } },
    })
    assert_deep_eq(
      decode(ranged.data),
      vim.tbl_filter(function(t)
        return t[1] >= first and t[1] < last
      end, want),
      ("version %d, rows [%d, %d):"):format(version - 1, first, last)
    )
    for _ = 1, 10 do
      lines[math.random(#lines)] = pool[math.random(#pool)]
        .. (math.random(2) == 1 and " ! MPI_Send" or "")
    end
    -- A range pass in between must not cost the full pass its cache.
    request(zed, "textDocument/semanticTokens/range", {
      textDocument = { uri = uri },
      range = { start = { line = 0, character = 0 }, ["end"] = { line = 3, character = 0 } },
    })
    zed.receive({
      jsonrpc = "2.0",
      method = "textDocument/didChange",
      params = {
        textDocument = { uri = uri, version = version },
        contentChanges = { { text = table.concat(lines, "\n") } },
      },
    })
  end
  assert_deep_eq(full(zed, uri), reference(lines), "last version:")
end)

-- The fast paths --------------------------------------------------------------

test("masked's comment fast path agrees with scan.mask", function()
  local seed = os.time()
  print("    seed " .. seed)
  math.randomseed(seed)
  local alphabet = { "a", "B", "_", "1", " ", "!", "'", '"', "c", "C", "*", "#", "MPI_INIT" }
  for _ = 1, 3000 do
    local parts = {} ---@type string[]
    for k = 1, math.random(0, 12) do
      parts[k] = alphabet[math.random(#alphabet)]
    end
    local raw = table.concat(parts)
    for _, fixed in ipairs({ false, true }) do
      local want = scan.mask(raw, fixed)
      local got = highlight.masked(raw, fixed)
      local case = ("%q (fixed=%s):"):format(raw, tostring(fixed))
      -- nil promises an all-blank mask; anything else is the mask itself.
      if got == nil then
        assert_true(not want:find("%S"), "nil for a line with code " .. case)
      else
        assert_eq(got, want, case)
      end
    end
  end
end)

test("a token answer frames to what vim.json.encode would send", function()
  for _, data in ipairs({ {}, { 0, 6, 7, 2, 0, 5, 7, 8, 1, 0 } }) do
    local plain = { jsonrpc = "2.0", id = 42, result = { data = data } }
    local fast = { jsonrpc = "2.0", id = 42, result = stdio.token_answer({ data = data }) }
    local want = stdio.decoder()(stdio.encode(plain))[1]
    local got = stdio.decoder()(stdio.encode(fast))[1]
    assert_deep_eq(got, want, #data .. " integers:")
  end
end)

-- The process -----------------------------------------------------------------

test("the launcher passes initializationOptions to the server", function()
  local server = vim.system(
    { vim.v.progpath, "--headless", "-u", "NONE", "-i", "NONE", "-l", LAUNCHER },
    { stdin = true }
  )
  server:write(
    stdio.encode({
      jsonrpc = "2.0",
      id = 1,
      method = "initialize",
      params = { capabilities = {}, initializationOptions = ZED },
    })
      .. stdio.encode({ jsonrpc = "2.0", id = 2, method = "shutdown" })
      .. stdio.encode({ jsonrpc = "2.0", method = "exit" })
  )
  local result = server:wait(20000)
  assert_eq(result.code, 0, "a clean exit (stderr: " .. tostring(result.stderr) .. "):")
  local reply = stdio.decoder()(result.stdout or "")[1]
  assert_true(
    reply ~= nil and reply.result.capabilities.semanticTokensProvider ~= nil,
    "the provider is advertised:"
  )
end)

-- Cost ------------------------------------------------------------------------

test("a 20k-line document: first answer and the answer after an edit", function()
  local block = vim.split(SAMPLE, "\n", { plain = true })
  local lines = {} ---@type string[]
  for i = 1, 20000 do
    -- Unique text per block, so the first pass caches nothing in advance.
    lines[i] = block[(i - 1) % #block + 1] .. (" ! line %d"):format(i)
  end
  local zed = start(ZED, { "utf-16" })
  local uri = document("big.f90")
  open(zed, uri, table.concat(lines, "\n"))
  local params = { textDocument = { uri = uri } }
  -- The didOpen diagnostics run on a scheduled callback; a first request
  -- drains them so they are not timed as tokens.
  local drain = {
    textDocument = { uri = uri },
    range = {
      start = { line = 0, character = 0 },
      ["end"] = { line = 0, character = 0 },
    },
  }
  request(zed, "textDocument/semanticTokens/range", drain)
  local t0 = vim.uv.hrtime()
  request(zed, "textDocument/semanticTokens/full", params)
  local first_ms = (vim.uv.hrtime() - t0) / 1e6
  lines[100] = "  call MPI_Barrier(MPI_COMM_WORLD, ierr)"
  zed.receive({
    jsonrpc = "2.0",
    method = "textDocument/didChange",
    params = {
      textDocument = { uri = uri, version = 2 },
      contentChanges = { { text = table.concat(lines, "\n") } },
    },
  })
  request(zed, "textDocument/semanticTokens/range", drain)
  local t1 = vim.uv.hrtime()
  request(zed, "textDocument/semanticTokens/full", params)
  local edit_ms = (vim.uv.hrtime() - t1) / 1e6
  print(("    20k lines: first %.1f ms, after an edit %.1f ms"):format(first_ms, edit_ms))
  -- Generous ceilings: a regression to per-request recomputation of every
  -- line shows as the second number approaching the first.
  assert_true(first_ms < 1000, "first answer under a second:")
  assert_true(edit_ms < first_ms, "the edit re-request reuses the cache:")
end)

_H.finish()
