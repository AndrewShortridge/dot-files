-- Fortran custom syntax highlighting module
--
-- Colours the library names andrew.fortran.registry documents -- the MPI
-- bindings, the OpenMP runtime and its constants, and the OpenMP directives
-- and clauses -- in groups the user's themes link into their palette. The
-- Fortran statement keywords are tree-sitter's and are left alone.
--
-- WHY THE REGISTRY AND NOT THE DOCS FILE
--
-- This list used to come from snippets/fortran-docs.json, which is GENERATED
-- from the VS Code snippets: ~210 of its 388 keys are snippet abbreviations,
-- not Fortran names. So ordinary variables called `count`, `mat`, `dp`, `pi`
-- or `flush` were painted as library names (omp-audit S3b). The registry holds
-- only names that exist, and it is the same source hover and completion answer
-- from, so what is coloured, what is hoverable and what is completable are now
-- one set.
--
-- WHY EXTMARKS AND NOT `syntax match`
--
-- This module used to register `syntax match FortranMPIKeyword /\c\<mpi_init\>/
-- containedin=ALL` for every documented keyword. Those rules DID register --
-- `synID()` on `MPI_INIT` answered `FortranMPIKeyword` -- and nothing was ever
-- drawn. andrew.plugins.treesitter enables tree-sitter highlighting for
-- fortran, tree-sitter paints with extmarks at priority 100, and regex-syntax
-- highlighting sits at priority 0 underneath. Since the parser has a capture
-- for every identifier, every one of these rules lost. `matchadd(..., 1000)`
-- does not help either: match priority only orders matches against syntax, not
-- against the extmark layer. The colours appeared on exactly one kind of file:
-- one over 20000 lines, where treesitter.lua's `disable` predicate turns the
-- tree-sitter highlighter off entirely.
--
-- So the paint has to happen in the same layer, above it: extmarks in a
-- dedicated namespace at priority 150.
--
-- WHY INCREMENTAL
--
-- `syntax match` was free to register because the regex engine only ever runs
-- over the lines being drawn. Extmarks are not: placing one per keyword over a
-- whole buffer is work proportional to the file, and Fortran files here run to
-- 20k lines. So only the VISIBLE range of each window showing the buffer is
-- ever painted, refreshed on scroll/resize and -- via nvim_buf_attach's
-- on_lines -- for just the changed lines on an edit, debounced so a burst of
-- keystrokes costs one pass.
--
-- WHY COMMENTS ARE SKIPPED TWICE
--
-- scan.mask blanks comments and string literals length-preservingly, which is
-- what keeps `MPI_INIT` inside a `!` comment or a 'call MPI_INIT here' string
-- from being coloured (the old regex path coloured both). When a fortran
-- tree-sitter parser is available its (comment)/(string_literal) nodes are
-- consulted as well, so a construct the hand-written masker gets wrong still
-- comes out uncoloured. Neither path is required: with no parser the masker
-- alone decides, and nothing throws.
--
-- OpenMP sentinel lines are the deliberate exception. `!$OMP PARALLEL DO` and
-- `!$ call omp_set_num_threads(4)` are comments to both the masker and the
-- parser -- comments to a compiler without -fopenmp, which is the whole hazard
-- andrew.fortran.openmp exists to surface -- so openmp.code_view recognises
-- them first. A directive line is masked from its sentinel on and its words
-- resolved against the directive index; a conditional-compilation line is
-- code once its two sentinel bytes are blanked.
--
-- WHY A LINE CAN DEPEND ON THE ONE ABOVE
--
-- A string literal can be continued (`print *, "abc &` / `&def"`), so whether
-- a name is inside a literal is not a function of its own line. The spans
-- carry the open delimiter from line to line (M.masked's `carry`), and a
-- caller starting mid-file asks M.carry_at for the state at its first row.
--
-- ONE SET OF SPANS
--
-- What gets coloured is decided by M.spans, a pure function of the lines.
-- The extmark painter here and fortran-extras' semantic tokens
-- (andrew.fortran.lsp_semantic_tokens, which Zed themes) both draw from it,
-- so Neovim and the other editor colour exactly the same names.
local openmp = require("andrew.fortran.openmp")
local scan = require("andrew.fortran.scan")

local M = {}

--- Above tree-sitter's 100, below anything a user would add by hand for
--- diagnostics or search. See the header for why this number is the fix.
M.PRIORITY = 150

--- The two groups, with the link targets the user's colours depend on.
--- Re-applied on ColorScheme: these are plain `link =` definitions and a
--- colorscheme's `hi clear` removes them outright, so without the autocmd a
--- single light/dark switch permanently dropped the MPI and OpenMP colouring.
--- tests/theme_switch_spec.lua guards it.
M.LINKS = {
  FortranMPIKeyword = "Constant",
  FortranOMPKeyword = "PreProc",
}

local MPI_GROUP = "FortranMPIKeyword"
local OMP_GROUP = "FortranOMPKeyword"

local NS = vim.api.nvim_create_namespace("fortran_custom_highlight")

--- Debounce for the edit/scroll refresh. Long enough that a fast typist pays
--- for one pass per pause, short enough that the colour lands before the eye
--- leaves the line.
local DEBOUNCE_MS = 40

--- Extra lines painted above and below the viewport, so a one-line scroll or a
--- `zz` does not expose an unpainted edge before the debounce fires.
local MARGIN = 8

--- Namespace, exposed for tests and for anyone inspecting the marks.
---@return integer
function M.namespace()
  return NS
end

function M.setup_highlights()
  for group, target in pairs(M.LINKS) do
    vim.api.nvim_set_hl(0, group, { link = target })
  end

  vim.api.nvim_create_autocmd("ColorScheme", {
    group = vim.api.nvim_create_augroup("FortranHighlights", { clear = true }),
    callback = function()
      for group, target in pairs(M.LINKS) do
        vim.api.nvim_set_hl(0, group, { link = target })
      end
    end,
  })
end

-- ---------------------------------------------------------------------------
-- Word list
-- ---------------------------------------------------------------------------

local word_group = nil

--- Which group each of registry.names()'s origins paints in.
---
--- The registry's third file, `keywords`, is deliberately absent. Those are
--- the 93 Fortran STATEMENT keywords -- `program`, `integer`, `call`, `do`,
--- `end` -- and colouring them is tree-sitter's job, done correctly and
--- already. Painting them here would put an extmark at priority 150 over
--- tree-sitter's own and recolour every keyword in the file. They are in the
--- registry so that hover and completion can answer for them, not so that
--- this module paints them -- which is why there is no third group: the old
--- FortranCustomKeyword was the colour of the snippet-docs names that were
--- neither MPI nor OpenMP, and nothing has produced it since the registry
--- replaced that list.
local ORIGIN_GROUP = {
  mpi = MPI_GROUP,
  openmp = OMP_GROUP,
}

--- Lowercase name -> highlight group, built once from the REGISTRY.
---
--- This used to read all 388 keys of snippets/fortran-docs.json. That file is
--- generated from the VS Code snippets, so ~210 of its keys are snippet
--- ABBREVIATIONS rather than Fortran names, and ordinary variables called
--- `count`, `mat`, `dp`, `pi` or `flush` were being painted as library names
--- and hovered with an unrelated snippet body (omp-audit S3b). The registry
--- holds only names that exist: MPI's bindings, the omp_lib runtime and its
--- constants, the Fortran statement keywords. So the coloured set, the
--- hoverable set and the completable set are now ONE set.
---
--- Only identifier-shaped keys can ever match a token, so a multi-word
--- directive key (`parallel_do`) is dropped here -- directive lines are
--- painted by paint_directive, which resolves whole words against the
--- directive index. Lookup is by the LOWERCASE spelling because Fortran is
--- case-insensitive and scan.mask hands back lowercased text.
---
--- An origin with no entry in ORIGIN_GROUP contributes nothing: see there for
--- why the statement keywords are left to tree-sitter.
---@return table<string, string>
function M.words()
  if word_group then
    return word_group
  end
  word_group = {}
  local ok, names = pcall(function()
    return require("andrew.fortran.registry").names()
  end)
  if ok and type(names) == "table" then
    for lname, origin in pairs(names) do
      local group = ORIGIN_GROUP[origin]
      if group and type(lname) == "string" and lname:match("^[%a_][%w_]*$") then
        word_group[lname] = group
      end
    end
  end
  return word_group
end

--- Drop the cached word list (after registry.reset(), or in a test).
function M.reset_words()
  word_group = nil
end

-- ---------------------------------------------------------------------------
-- Comment / string masking
-- ---------------------------------------------------------------------------

--- `masked`, or nil when it holds no code.
---@param masked string
---@return string|nil
local function code_or_nil(masked)
  return masked:find("%S") and masked or nil
end

--- Where a literal continued from the line above resumes: the rules are
--- scan's, which the document scans carry a literal by as well.
local resume_column = scan.resume_column

--- M.masked for a line that starts inside a continued literal `carry`
--- (scan.mask_carried); a fixed-form line that is no continuation ends the
--- literal and takes the fast paths.
---@param raw string
---@param fixed boolean
---@param carry string
---@return string|nil masked
---@return string|nil carry
local function resume(raw, fixed, carry)
  if not resume_column(raw, fixed) then
    return M.masked(raw, fixed, nil)
  end
  local masked, open = scan.mask_carried(raw, fixed, carry)
  return code_or_nil(masked), open
end

--- The bytes `from`..`cut` of `raw` that can hold code: in fixed form the
--- columns after a continuation mark, up to column 72 (scan.fixed_columns).
---@param raw string
---@param fixed boolean
---@return integer from
---@return integer cut
local function code_span(raw, fixed)
  if not fixed then
    return 1, #raw
  end
  local mark, width = scan.fixed_columns(raw)
  return mark and mark + 1 or 1, math.min(#raw, width)
end

--- scan.mask of `raw`, whose code is bytes `from`..`cut`, when no literal
--- opens there; nil when one does.
---@param raw string
---@param from integer
---@param cut integer
---@return string|nil
local function mask_plain(raw, from, cut)
  local special = raw:find("[!'\"]", from)
  if not special or special > cut then
    if from == 1 and cut == #raw then
      return raw:lower()
    end
    return (" "):rep(from - 1) .. raw:sub(from, cut):lower() .. (" "):rep(#raw - cut)
  end
  local quote = raw:find("['\"]", special)
  if quote and quote <= cut then
    return nil
  end
  return (" "):rep(from - 1) .. raw:sub(from, special - 1):lower() .. (" "):rep(#raw - special + 1)
end

--- Lowercased, comment- and string-blanked copy of `raw`, same byte length,
--- or nil when the line holds no code; and the delimiter of a literal it
--- continues onto the next line.
---
--- `carry` is the delimiter of a literal continued onto `raw` from above (the
--- previous line's second result; nil at a statement start). A comment or
--- blank line between continuation lines passes it through.
---
--- The fast paths matter: they run for every visible line on every scroll, and
--- for every line of the document on each semantic-tokens request. A line with
--- no `!`, quote or fixed-form column-1 marker cannot contain a comment or a
--- literal, so `:lower()` (one C-level pass) is exactly what scan.mask would
--- have produced byte for byte, without its per-byte table. A line with a `!`
--- but no quote is code up to that `!` and comment after it, which is again
--- what scan.mask produces: on 20k lines each carrying a trailing comment,
--- 20 ms against scan.mask's 38 ms. scan.mask stays the reference;
--- tests/fortran_semantic_tokens_spec.lua checks the two agree. In fixed form
--- the code is columns 7-72 of a continuation line (its mark, even a `!` or a
--- quote, is no code) and columns 1-72 of an initial one (scan.fixed_columns).
---@param raw string
---@param fixed boolean
---@param carry string|nil
---@return string|nil masked
---@return string|nil carry
function M.masked(raw, fixed, carry)
  if carry then
    return resume(raw, fixed, carry)
  end
  if raw == "" or scan.no_fortran(raw, fixed) then
    return nil, nil
  end
  local plain = mask_plain(raw, code_span(raw, fixed))
  if plain then
    return code_or_nil(plain), nil
  end
  local masked, open = scan.mask_from(raw, fixed, nil)
  return code_or_nil(masked), scan.continued_literal(raw, fixed, open)
end

-- ---------------------------------------------------------------------------
-- Tree-sitter comment / string ranges
-- ---------------------------------------------------------------------------

local TS_QUERY = "[(comment) (string_literal)] @fortran_hl_skip"
local ts_query = nil
local ts_query_tried = false

--- The comment/string query, parsed on first use; nil without a parser.
---@return vim.treesitter.Query|nil
local function skip_query()
  if not ts_query_tried then
    ts_query_tried = true
    local okq, q = pcall(vim.treesitter.query.parse, "fortran", TS_QUERY)
    ts_query = okq and q or nil
  end
  return ts_query
end

--- Record `[scol, ecol)` of `row` in `skip`.
---@param skip table<integer, integer[][]>
---@param row integer
---@param scol integer
---@param ecol integer
local function add_skip(skip, row, scol, ecol)
  local list = skip[row]
  if not list then
    list = {}
    skip[row] = list
  end
  list[#list + 1] = { scol, ecol }
end

--- Record one node's range; its interior rows are skipped whole.
---@param skip table<integer, integer[][]>
---@param sr integer
---@param sc integer
---@param er integer
---@param ec integer
local function add_node_skip(skip, sr, sc, er, ec)
  if er == sr then
    add_skip(skip, sr, sc, ec)
    return
  end
  add_skip(skip, sr, sc, math.huge)
  for row = sr + 1, er - 1 do
    add_skip(skip, row, 0, math.huge)
  end
  add_skip(skip, er, 0, ec)
end

--- Byte ranges of every comment and string literal the fortran parser sees in
--- `[first, last)`, as `skip[row] = { {scol, ecol}, ... }` (0-based cols, ecol
--- exclusive; a multi-row node contributes a full-line entry for its interior
--- rows). nil when there is no parser or no query -- the caller then relies on
--- the masker alone.
---@param bufnr integer
---@param first integer 0-based
---@param last integer 0-based exclusive
---@return table<integer, integer[][]>|nil
function M.ts_skip(bufnr, first, last)
  local okp, parser = pcall(vim.treesitter.get_parser, bufnr, "fortran")
  if not okp or not parser then
    return nil
  end
  local query = skip_query()
  if not query then
    return nil
  end
  -- NEVER force a parse here. `parser:parse({first, last})` on a 5000-line
  -- Fortran buffer with a dirty tree measured 85-95 ms -- per keystroke, since
  -- every edit dirties the tree. That is precisely the typing stutter this
  -- module must not cause, and it would be paid to refine an answer the masker
  -- already has right.
  --
  -- So the tree is read only when it is already current, which with the
  -- tree-sitter highlighter enabled (andrew.plugins.treesitter) is the normal
  -- state: it re-parses on redraw, well inside the debounce. While a burst of
  -- keystrokes is in flight the answer comes from scan.mask alone, and the next
  -- viewport refresh picks the tree back up.
  --
  -- Validity is asked for THIS ROW RANGE only, and with injections excluded:
  -- the highlighter parses lazily, region by region, so `is_valid()` for the
  -- whole document is false almost all the time on a large file even though the
  -- fifty lines on screen are perfectly up to date.
  local okv, valid = pcall(parser.is_valid, parser, true, { first, 0, last, 0 })
  if not okv or not valid then
    return nil
  end
  local trees = parser:trees()
  if not trees or not next(trees) then
    return nil
  end

  local skip = {}
  local ok = pcall(function()
    for _, tree in pairs(trees) do
      for _, node in query:iter_captures(tree:root(), bufnr, first, last) do
        add_node_skip(skip, node:range())
      end
    end
  end)
  if not ok then
    return nil
  end
  return skip
end

--- Is `[scol, ecol)` inside one of `ranges`?
---@param ranges integer[][]|nil
---@param scol integer 0-based
---@return boolean
local function in_ranges(ranges, scol)
  if not ranges then
    return false
  end
  for _, r in ipairs(ranges) do
    if scol >= r[1] and scol < r[2] then
      return true
    end
  end
  return false
end

-- ---------------------------------------------------------------------------
-- Spans
-- ---------------------------------------------------------------------------

---@class fortran.highlight.Span
---@field line integer 0-based row
---@field start_col integer 0-based byte column
---@field end_col integer 0-based byte column, exclusive
---@field group string a key of M.LINKS

--- Append one span to `out`.
---@param out fortran.highlight.Span[]
---@param row integer
---@param scol integer
---@param ecol integer
---@param group string
local function push(out, row, scol, ecol, group)
  out[#out + 1] = { line = row, start_col = scol, end_col = ecol, group = group }
end

--- An identifier as these spans see it -- and as hover and documentHighlight
--- see it (scan.WORD).
local WORD = scan.WORD
local is_component = scan.is_component

---@class fortran.highlight.Context
---@field out fortran.highlight.Span[] spans appended so far
---@field words table<string, string> M.words()
---@field directive fun(word: string): table|nil registry.directive
---@field fixed boolean fixed-form source

--- A span context over `out` for one source form, or nil when the registry
--- has no names (then nothing is ever coloured).
---@param fixed boolean
---@param out fortran.highlight.Span[]|nil
---@return fortran.highlight.Context|nil
function M.context(fixed, out)
  local words = M.words()
  if next(words) == nil then
    return nil
  end
  local directive = require("andrew.fortran.registry").directive
  return { out = out or {}, words = words, directive = directive, fixed = fixed }
end

--- The text of directive line `raw` after its sentinel's `$` at `send`, as
--- its words are read: a trailing comment and string literals blanked; byte
--- 1 is byte `send + 1` of `raw`. Fixed form stops at column 72.
---@param raw string
---@param send integer 1-based byte of the sentinel's `$`
---@param fixed boolean
---@return string
function M.directive_tail(raw, send, fixed)
  local tail = raw:sub(send + 1, fixed and select(2, scan.fixed_columns(raw)) or -1)
  return tail:find("[!'\"]") and scan.mask(tail, false) or tail
end

--- The spans of one OpenMP directive line.
---
--- The sentinel (`!$`, `C$`, `*$`) is coloured outright; the words after it are
--- coloured when registry.directive resolves them, which is the SAME door
--- hover and completion go through -- so `PARALLEL`, `DO` and `PRIVATE` colour,
--- the structural `END` does not (it names no construct), and a clause argument
--- the user happens to call `sum` does not either, because the directive index
--- holds no intrinsics. The text after the sentinel is masked first: a word in
--- a trailing `! comment` or a string is no clause.
---@param ctx fortran.highlight.Context
---@param row integer 0-based
---@param raw string
---@param send integer 1-based byte of the sentinel's `$`
local function directive_spans(ctx, row, raw, send)
  local out = ctx.out
  push(out, row, send - 2, send, OMP_GROUP)
  local masked = M.directive_tail(raw, send, ctx.fixed)
  local init = 1
  while true do
    local ws, we = masked:find(WORD, init)
    if not ws or not we then
      break
    end
    if ctx.directive(masked:sub(ws, we)) then
      push(out, row, send + ws - 1, send + we, OMP_GROUP)
    end
    init = we + 1
  end
end

--- The spans of the library names in one masked code line.
---@param ctx fortran.highlight.Context
---@param row integer 0-based
---@param masked string
---@param ranges integer[][]|nil tree-sitter comment/string ranges of the row
local function word_spans(ctx, row, masked, ranges)
  local words = ctx.words
  local init = 1
  while true do
    local ws, we = masked:find(WORD, init)
    if not ws or not we then
      break
    end
    local group = words[masked:sub(ws, we)]
    if group and not is_component(masked, ws) and not in_ranges(ranges, ws - 1) then
      push(ctx.out, row, ws - 1, we, group)
    end
    init = we + 1
  end
end

--- One line read for colouring: its masked code (nil for none), the literal
--- it continues onto the next line, and its OpenMP sentinel.
---@param raw string
---@param fixed boolean
---@param carry string|nil the literal continued onto `raw`
---@return string|nil masked
---@return string|nil carry
---@return "directive"|"conditional"|nil kind
---@return integer|nil send
local function read_line(raw, fixed, carry)
  local text, kind, send = openmp.code_view(raw, fixed)
  if kind == "directive" then
    return nil, nil, kind, send
  end
  local masked, out = M.masked(text, fixed, carry)
  return masked, out, kind, send
end
M.read_line = read_line

--- Append the spans of one line to `ctx.out`; return the literal it continues
--- onto the next line (feed it back as the next call's `carry`).
---@param ctx fortran.highlight.Context
---@param row integer 0-based
---@param raw string
---@param carry string|nil the literal continued onto `raw`
---@param ranges integer[][]|nil tree-sitter comment/string ranges of the row
---@return string|nil carry
function M.line_spans(ctx, row, raw, carry, ranges)
  local masked, out, kind, send = read_line(raw, ctx.fixed, carry)
  if kind == "directive" then
    ---@cast send integer
    directive_spans(ctx, row, raw, send)
  elseif kind == "conditional" then
    ---@cast send integer
    push(ctx.out, row, send - 2, send, OMP_GROUP)
  end
  if masked then
    -- The parser reads a whole conditional line as a comment; its trailing
    -- comment is already blanked by the masker.
    word_spans(ctx, row, masked, kind ~= "conditional" and ranges or nil)
  end
  return out
end

--- Every coloured span of `lines`, in line then column order, and the literal
--- the last line continues onto the line after it.
---
--- Pure in the text: the same lines always give the same spans, whichever
--- editor asks. `skip` (M.ts_skip's answer, rows numbered from `first`) only
--- ever removes code-line spans; sentinel lines (directive and conditional)
--- are comments to the parser, so it is not consulted on them.
---@param lines string[]
---@param fixed boolean fixed-form source
---@param first integer|nil 0-based row of lines[1]; 0 when nil
---@param skip table<integer, integer[][]>|nil
---@param carry string|nil the literal continued onto lines[1] (M.carry_at)
---@return fortran.highlight.Span[]
---@return string|nil carry
function M.spans(lines, fixed, first, skip, carry)
  local ctx = M.context(fixed)
  if not ctx then
    return {}, nil
  end
  first = first or 0
  for i, raw in ipairs(lines) do
    local row = first + i - 1
    carry = M.line_spans(ctx, row, raw, carry, skip and skip[row])
  end
  return ctx.out, carry
end

-- ---------------------------------------------------------------------------
-- Continued literals across a range boundary
-- ---------------------------------------------------------------------------

--- How far M.carry_at looks back, and paint looks ahead, along a chain of
--- lines a literal could continue across. The standard allows 255
--- continuation lines; this leaves room for comment lines between them.
local CARRY_REACH = 1000

--- Could a literal open at the end of `prev` still be open on `raw`?
---
--- A cheap structural test, true whenever the answer might be yes. Fixed
--- form: `raw` is a continuation or a comment line (the next line decides).
--- Free form: `prev` has an `&` (only a line ending in one continues a
--- literal) or is a comment line (which passes one through).
---@param prev string
---@param raw string
---@param fixed boolean
---@return boolean
function M.links(prev, raw, fixed)
  if fixed then
    return resume_column(raw, true) ~= nil
  end
  return prev:find("&", 1, true) ~= nil or resume_column(prev, false) == 0
end

--- The literal continued onto row `row` from the rows above it, or nil.
---
--- Walks back while M.links holds to a row no literal reaches, then reads
--- forward to `row`. Usually that is zero rows: the row above is a plain
--- statement.
---@param line_at fun(row: integer): string|nil raw text of a 0-based row
---@param row integer 0-based
---@param fixed boolean
---@return string|nil
function M.carry_at(line_at, row, fixed)
  local cur = line_at(row)
  local start = row
  while cur and start > 0 and row - start < CARRY_REACH do
    local prev = line_at(start - 1)
    if not prev or not M.links(prev, cur, fixed) then
      break
    end
    start, cur = start - 1, prev
  end
  local carry = nil
  for r = start, row - 1 do
    local _, out = read_line(line_at(r) or "", fixed, carry)
    carry = out
  end
  return carry
end

--- `carry_at`'s line source over a buffer.
---@param bufnr integer
---@return fun(row: integer): string|nil
function M.line_source(bufnr)
  return function(row)
    return vim.api.nvim_buf_get_lines(bufnr, row, row + 1, false)[1]
  end
end

-- ---------------------------------------------------------------------------
-- Painting
-- ---------------------------------------------------------------------------

--- Clear and repaint `[first, last)` (0-based, `last` exclusive).
---
--- Clearing is scoped to the same range: on an edit the rest of the buffer's
--- marks must survive, and on a scroll repainting a range that is already
--- painted has to be idempotent.
---@param bufnr integer
---@param first integer
---@param last integer
function M.paint(bufnr, first, last)
  if not vim.api.nvim_buf_is_loaded(bufnr) then
    return
  end
  local count = vim.api.nvim_buf_line_count(bufnr)
  first = math.max(0, first)
  last = math.min(count, last)
  if first >= last then
    return
  end

  if not M.enabled() then
    vim.api.nvim_buf_clear_namespace(bufnr, NS, first, last)
    return
  end

  local fixed = scan.is_fixed(bufnr)
  local line_at = M.line_source(bufnr)
  local lines = vim.api.nvim_buf_get_lines(bufnr, first, last, false)
  -- An edit in range can open or close a literal continued past `last`, so
  -- the rows below that could continue one are repainted with it.
  local reach = last + CARRY_REACH
  while last < math.min(count, reach) do
    local nxt = line_at(last)
    if not nxt or not M.links(lines[#lines], nxt, fixed) then
      break
    end
    lines[#lines + 1] = nxt
    last = last + 1
  end
  vim.api.nvim_buf_clear_namespace(bufnr, NS, first, last)
  local carry = M.carry_at(line_at, first, fixed)
  for _, s in ipairs((M.spans(lines, fixed, first, M.ts_skip(bufnr, first, last), carry))) do
    pcall(vim.api.nvim_buf_set_extmark, bufnr, NS, s.line, s.start_col, {
      end_row = s.line,
      end_col = s.end_col,
      hl_group = s.group,
      priority = M.PRIORITY,
    })
  end
end

--- `bufnr`, with nil and 0 meaning the current buffer.
---@param bufnr integer|nil
---@return integer
local function resolve(bufnr)
  if bufnr == nil or bufnr == 0 then
    return vim.api.nvim_get_current_buf()
  end
  return bufnr
end

--- The padded row range window `win` shows.
---@param win integer
---@return integer|nil lo 0-based; nil, together with hi, for no window info
---@return integer|nil hi exclusive
local function window_range(win)
  local info = vim.fn.getwininfo(win)[1]
  if not info then
    return nil, nil
  end
  return math.max(0, (info.topline or 1) - 1 - MARGIN), (info.botline or 1) + MARGIN
end

--- Union of the visible ranges of every window showing `bufnr`, padded by
--- MARGIN. Returns nil when the buffer is not on screen.
---@param bufnr integer|nil
---@return integer|nil first 0-based; nil, together with last, when off screen
---@return integer|nil last exclusive
function M.viewport(bufnr)
  local first, last ---@type integer|nil, integer|nil
  for _, win in ipairs(vim.fn.win_findbuf(resolve(bufnr))) do
    local lo, hi = window_range(win)
    if lo and hi then
      first = math.min(first or lo, lo)
      last = math.max(last or hi, hi)
    end
  end
  return first, last
end

-- ---------------------------------------------------------------------------
-- Per-buffer lifecycle
-- ---------------------------------------------------------------------------

---@class fortran.highlight.BufState
---@field timer? uv.uv_timer_t
---@field lo? integer
---@field hi? integer
---@field viewport? boolean repaint whatever is visible, superseding lo/hi
---@field flushing? boolean a flush is scheduled on the main loop
---@field group integer

---@type table<integer, fortran.highlight.BufState>
local state = {}

--- Is the feature on? Off means: attached, but painting nothing.
---@return boolean
function M.enabled()
  return vim.g.fortran_highlight ~= false and vim.g.fortran_highlight ~= 0
end

local function stop_timer(st)
  if st.timer then
    pcall(st.timer.stop, st.timer)
    if not st.timer:is_closing() then
      pcall(st.timer.close, st.timer)
    end
    st.timer = nil
  end
end

--- The rows of a queued edit `[a, b)` to paint now, given the viewport.
---
--- Only the on-screen part needs paint now; the rest is painted by the
--- viewport refresh if it ever scrolls into view. An edit wholly above the
--- screen can still open or close a literal continued into it, so the top
--- visible row is painted: M.paint reads its carry from the edited rows and
--- goes on down the rows that literal could reach. lo/hi are queued as a
--- pair, and viewport() answers both or neither.
---@param a integer
---@param b integer
---@param vlo integer|nil
---@param vhi integer|nil
---@return integer a
---@return integer b
local function visible_part(a, b, vlo, vhi)
  if not (vlo and vhi) then
    return a, b
  end
  if b <= vlo then
    return vlo, vlo + 1
  end
  return math.max(a, vlo), math.min(b, vhi)
end

--- Paint what the debounce queued for `bufnr`.
---@param bufnr integer
local function flush(bufnr)
  local cur = state[bufnr]
  if not cur then
    return
  end
  local a, b, vp = cur.lo, cur.hi, cur.viewport
  cur.lo, cur.hi, cur.viewport, cur.flushing = nil, nil, false, false
  if not (vp or a) or not vim.api.nvim_buf_is_loaded(bufnr) then
    return -- nothing queued, or nothing to paint on
  end
  local vlo, vhi = M.viewport(bufnr)
  if vp then
    a, b = vlo, vhi
  elseif a and b then
    a, b = visible_part(a, b, vlo, vhi)
  end
  if a and b then
    M.paint(bufnr, a, b)
  end
end

--- Merge `[lo, hi)` into what `st` has queued; nil `lo` queues the viewport.
---@param st fortran.highlight.BufState
---@param lo integer|nil
---@param hi integer|nil
local function enqueue(st, lo, hi)
  if lo == nil or hi == nil then
    st.lo, st.hi = nil, nil
    st.viewport = true
  elseif not st.viewport then
    st.lo = math.min(st.lo or lo, lo)
    st.hi = math.max(st.hi or hi, hi)
  end
end

--- Queue `[lo, hi)` for painting, coalescing with anything already queued.
--- `lo`/`hi` nil means "whatever is visible when the timer fires".
---
--- At most one flush is ever scheduled: once the timer has fired, whatever is
--- queued meanwhile goes with the flush already waiting. Restarting the timer
--- instead scheduled one flush per firing while the main loop was busy (291
--- for a 291-character burst), and each after the first repainted the whole
--- screen; now that burst paints once.
---@param bufnr integer
---@param lo integer|nil
---@param hi integer|nil
local function schedule(bufnr, lo, hi)
  local st = state[bufnr]
  if not st then
    return
  end
  enqueue(st, lo, hi)
  if st.flushing then
    return
  end

  if not st.timer then
    local ok, timer = pcall(vim.uv.new_timer)
    if not ok or not timer then
      return
    end
    st.timer = timer
  end
  st.timer:stop()
  st.timer:start(DEBOUNCE_MS, 0, function()
    st.flushing = true
    vim.schedule(function()
      flush(bufnr)
    end)
  end)
end

--- WinScrolled and WinResized match their pattern against the WINDOW ID, not
--- the buffer, so `buffer = bufnr` on them produces a `<buffer=N>` pattern that
--- can never fire -- which is how a scroll silently stopped repainting during
--- development. They have to be global, and they dispatch to the attached
--- buffers shown in the windows the event changed.
---
--- Created with the first attach and deleted with the last, so nothing outlives
--- the feature being in use.
local view_group = nil

--- The windows a view event changed. WinScrolled keys v:event by window id
--- (plus "all"), WinResized lists them in v:event.windows, and WinEnter
--- changes only the window entered.
---@param event string
---@return integer[]
local function changed_windows(event)
  if event == "WinEnter" then
    return { vim.api.nvim_get_current_win() }
  end
  if event == "WinResized" then
    return vim.v.event.windows
  end
  local wins = {} ---@type integer[]
  for key in pairs(vim.v.event) do
    local win = tonumber(key)
    if win then
      wins[#wins + 1] = win
    end
  end
  return wins
end

--- Repaint the attached buffers shown in the windows `event` changed.
---
--- Every attached buffer on screen used to be repainted on every event, so
--- any float scrolling or resizing (incline redrawing its label, the
--- completion menu, a hover) repainted the whole viewport of each Fortran
--- buffer on screen. A float showing an attached buffer (a definition peek)
--- still counts: M.viewport paints the rows it shows.
---@param event string
local function on_view_change(event)
  for _, win in ipairs(changed_windows(event)) do
    -- An earlier handler of the same event may have closed the window.
    if vim.api.nvim_win_is_valid(win) then
      local bufnr = vim.api.nvim_win_get_buf(win)
      if state[bufnr] then
        schedule(bufnr, nil, nil)
      end
    end
  end
end

local function ensure_view_autocmds()
  if view_group then
    return
  end
  view_group = vim.api.nvim_create_augroup("FortranHighlightView", { clear = true })
  vim.api.nvim_create_autocmd({ "WinScrolled", "WinResized", "WinEnter" }, {
    group = view_group,
    callback = function(ev)
      on_view_change(ev.event)
    end,
  })
end

local function drop_view_autocmds()
  if view_group and next(state) == nil then
    pcall(vim.api.nvim_del_augroup_by_id, view_group)
    view_group = nil
  end
end

--- Paint the visible range of `bufnr` now, no debounce. Returns the range.
---@param bufnr integer
function M.refresh(bufnr)
  bufnr = resolve(bufnr)
  if not vim.api.nvim_buf_is_loaded(bufnr) then
    return
  end
  local lo, hi = M.viewport(bufnr)
  if not lo then
    return
  end
  M.paint(bufnr, lo, hi --[[@as integer]])
end

--- Drop every mark this module made in `bufnr`.
---@param bufnr integer
function M.clear(bufnr)
  if vim.api.nvim_buf_is_valid(bufnr) then
    pcall(vim.api.nvim_buf_clear_namespace, bufnr, NS, 0, -1)
  end
end

--- Tear down everything attached to `bufnr`. Safe to call twice; called from
--- BufWipeout, from a filetype change away from Fortran, and from
--- nvim_buf_attach's on_detach, so it must be.
---@param bufnr integer
function M.detach(bufnr)
  local st = state[bufnr]
  if not st then
    return
  end
  state[bufnr] = nil
  stop_timer(st)
  if st.group then
    pcall(vim.api.nvim_del_augroup_by_id, st.group)
  end
  drop_view_autocmds()
  M.clear(bufnr)
end

--- True while `bufnr` is attached (test hook).
---@param bufnr integer
---@return boolean
function M.attached(bufnr)
  return state[bufnr] ~= nil
end

--- Number of attached buffers (test hook for leak checks).
---@return integer
function M.attached_count()
  return vim.tbl_count(state)
end

local FORTRAN_FILETYPES =
  { fortran = true, fortran_free = true, fortran_fixed = true, f90 = true, f95 = true }

---@param bufnr integer
---@return boolean
local function is_fortran(bufnr)
  return FORTRAN_FILETYPES[vim.bo[bufnr].filetype] == true
end

--- Attach to a Fortran buffer: paint what is visible, then keep it painted.
---
--- Idempotent -- FileType can fire more than once for the same buffer (a
--- `:setfiletype`, a modeline, reloading the file), and attaching twice would
--- double every extmark and every timer.
---@param bufnr integer|nil
function M.attach(bufnr)
  bufnr = resolve(bufnr)
  if state[bufnr] or not vim.api.nvim_buf_is_loaded(bufnr) then
    return
  end

  local group = vim.api.nvim_create_augroup("FortranHighlightBuf" .. bufnr, { clear = true })
  state[bufnr] = { group = group }

  vim.api.nvim_buf_attach(bufnr, false, {
    on_lines = function(_, b, _, first, last_old, last_new)
      if not state[b] then
        return true -- detach
      end
      -- Stale marks in the replaced span go now, not on the debounce: the
      -- range shrinks when lines are deleted, and marks left in the gap would
      -- be drawn on the wrong text until the timer fired.
      pcall(vim.api.nvim_buf_clear_namespace, b, NS, first, math.max(last_old, last_new))
      schedule(b, first, math.max(last_old, last_new) + 1)
    end,
    on_detach = function(_, b)
      vim.schedule(function()
        M.detach(b)
      end)
    end,
    on_reload = function(_, b)
      schedule(b, nil, nil)
    end,
  })

  ensure_view_autocmds()

  -- The rest do support a buffer-local pattern. CursorHold is the belt for the
  -- braces: it catches any way the viewport moved that WinScrolled missed.
  vim.api.nvim_create_autocmd({ "BufWinEnter", "CursorHold", "InsertLeave" }, {
    group = group,
    buffer = bufnr,
    callback = function()
      schedule(bufnr, nil, nil)
    end,
  })

  -- A buffer that stops being Fortran must stop being painted, and a wiped
  -- buffer must not leave a timer or an augroup behind.
  vim.api.nvim_create_autocmd("FileType", {
    group = group,
    buffer = bufnr,
    callback = function()
      if not is_fortran(bufnr) then
        M.detach(bufnr)
      end
    end,
  })
  vim.api.nvim_create_autocmd({ "BufWipeout", "BufDelete" }, {
    group = group,
    buffer = bufnr,
    callback = function()
      M.detach(bufnr)
    end,
  })

  M.refresh(bufnr)
end

--- Backwards-compatible name: this used to register `syntax match` rules.
M.apply = M.attach

--- Flip the feature for the session and repaint (or unpaint) every attached
--- buffer. Bound to :FortranHighlightToggle in andrew.fortran.init.
---@return boolean now on?
function M.toggle()
  local now = not M.enabled()
  vim.g.fortran_highlight = now
  for bufnr in pairs(state) do
    if vim.api.nvim_buf_is_loaded(bufnr) then
      if now then
        M.refresh(bufnr)
      else
        M.clear(bufnr)
      end
    end
  end
  return now
end

return M
