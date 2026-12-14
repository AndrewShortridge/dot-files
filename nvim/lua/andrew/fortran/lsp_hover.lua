-- =============================================================================
-- textDocument/hover for the in-process `fortran-extras` server
-- =============================================================================
--
-- WHY THIS EXISTS
--
-- `K` used to be a keymap closure in lspconfig.lua that read
-- `snippets/fortran-docs.json` directly and opened its own float. That cost
-- four defects at once, every one of them invisible to a test because the
-- logic lived inside a keymap:
--
--   * the float was opened with `focus = false` and no `focus_id`, so a
--     150-line intrinsic doc was shown in 18 rows with no way to scroll it;
--   * it had no hover `range`, so nothing was highlighted under the cursor;
--   * when nothing matched it fell through to `vim.lsp.buf.hover()` only
--     after the JSON had already answered -- and the JSON answers for 74
--     short snippet abbreviations (`dp`, `mat`, `pi`, `flush`), so hovering
--     the user's OWN variable named `dp` showed a snippet's documentation;
--   * on `!$OMP PARALLEL DO REDUCTION(+:sum)` it resolved `sum` through the
--     general doc table and showed the SUM intrinsic, which has nothing to do
--     with the reduction operator under the cursor.
--
-- Moving the answer here makes `K` plain `vim.lsp.buf.hover()`, which brings
-- `focus_id` (a scrollable float), the range highlight and the correct "No
-- information available" message for free -- and puts the rule in a function
-- a spec can call.
--
-- THE ANSWER RULE (design section B2), in order
--
--   1. No identifier under the byte position -> nil. The line is read as
--      colouring reads it (andrew.fortran.highlight), so what is hoverable is
--      what is coloured: a word inside a `!` comment or a string literal (one
--      continued from the line above too) answers nil, as does a component
--      (`a%mpi_init`) or a `$`-name (`mpi_init$`). A word inside `!$OMP ...`
--      -- a comment to the compiler -- is read from the sentinel on.
--   2. On an OpenMP directive line, ONLY the directive/clause index is
--      consulted, and a miss answers nil rather than falling through. A bare
--      word on a directive line is a clause argument or one of the user's
--      variables; it is never an intrinsic.
--   3. A project-defined symbol answers nil. fortls owns it, with scope
--      awareness a textual scan cannot match, and this is also what stops the
--      snippet keys from shadowing local variables.
--   4. Registry, then -- only for a name that really is a Fortran intrinsic,
--      and only when fortls is NOT attached -- the legacy JSON prose. Miss ->
--      nil. fortls documents every standard intrinsic itself, so serving the
--      prose alongside it is exactly the double answer rule B2 forbids: `K` on
--      `size(a)` produced one float carrying both a `# fortls` and a
--      `# fortran-extras` banner. The prose is kept for the no-fortls case so
--      a machine without the server installed still gets something.
--
-- Steps 3 and 4 are ordered as written, but `M.hover` runs a cheap probe
-- first: when steps 1, 2 and 4 cannot produce an answer at all there is no
-- point paying for the project index, so the buffer is never scanned and
-- ripgrep is never started for a hover over an ordinary variable.
local M = {}

local lsp = require("andrew.fortran.lsp")
local highlight = require("andrew.fortran.highlight")
local inlay = require("andrew.fortran.lsp_inlayhint")
local registry = require("andrew.fortran.registry")
local render = require("andrew.fortran.render")
local scan = require("andrew.fortran.scan")

-- ---------------------------------------------------------------------------
-- The word under the cursor
-- ---------------------------------------------------------------------------

--- The text of `line` whose words can be hovered, and the column offset of
--- its byte 1 in `line`. The line is read as colouring reads it
--- (highlight.read_line): a word inside a comment or a string literal -- one
--- continued from the line above too -- is blanked and answers nothing. A
--- directive line is read from its sentinel on (masked whole, as the comment
--- it is to the compiler, it would leave no clause to document), its trailing
--- comment and strings blanked as highlight.directive_tail blanks them.
---@param line string
---@param fixed boolean
---@param carry string|nil the literal continued onto `line`
---@return string|nil view
---@return integer offset
---@return boolean directive
local function hover_view(line, fixed, carry)
  local masked, _, kind, send = highlight.read_line(line, fixed, carry)
  if kind == "directive" then
    ---@cast send integer
    return highlight.directive_tail(line, send, fixed), send, true
  end
  return masked, 0, false
end

--- The identifier spanning 1-based byte column `col` of `line`: a name as
--- colouring sees it (scan.WORD), outside comments and string literals, and
--- not a component (`a%mpi_init` is the user's own name, fortls's to answer).
---@param line string|nil
---@param col integer|nil 1-based byte column
---@param fixed boolean|nil fixed-form source
---@param carry string|nil the literal continued onto `line` (highlight.carry_at)
---@return string|nil word source-cased spelling
---@return integer|nil scol 1-based start column
---@return integer|nil ecol 1-based end column (inclusive)
function M.word_at(line, col, fixed, carry)
  if type(line) ~= "string" or type(col) ~= "number" then
    return nil
  end
  local view, offset, directive = hover_view(line, fixed == true, carry)
  if not view then
    return nil
  end
  local init = 1
  while true do
    local s, e = view:find(scan.WORD, init)
    if not s or s + offset > col then
      return nil
    end
    if col <= e + offset then
      if not directive and scan.is_component(view, s) then
        return nil
      end
      return line:sub(s + offset, e + offset), s + offset, e + offset
    end
    init = e + 1
  end
end

-- ---------------------------------------------------------------------------
-- The "fortls owns it" oracle
-- ---------------------------------------------------------------------------

--- Names defined or declared in one buffer, lowercase.
---
--- Both halves matter. `defs` carries the procedures the file defines, which
--- is what makes `K` on a call to a local subroutine silent so fortls's own
--- (scope-aware, signature-carrying) hover is the only answer. `decls` carries
--- dummy arguments, locals and parameters, which is what stops the legacy
--- JSON's `dp`, `mat`, `count` and `pi` keys from documenting a variable of
--- the same name -- the shadowing bug that motivated the whole rule.
---
--- Kept by the buffer's document scan, which rescans only the lines an edit
--- touched: hover is a keypress, and a full rescan costs 0.7 s at 100k lines.
--- The table is the document's own: read it, never write it.
---@param bufnr integer a loaded buffer
---@return table<string, integer> count of each name; truthy exactly when present
function M.buffer_locals(bufnr)
  return scan.document(bufnr).names
end

-- The project-wide half of the oracle is lsp_inlayhint's signature index
-- (ensure_signatures), rebuilt after each write: one ripgrep pass per project
-- rather than one per feature, and hover and inlay hints can never disagree
-- about what the project defines.

--- Would fortls answer for this name?
---
--- `sig.builtin` marks the MPI/OpenMP entries lsp_inlayhint seeds into the
--- index to give library calls argument hints. Those are OURS, not the
--- project's -- treating them as project symbols would silence every MPI
--- hover, which is the one thing this server exists to provide.
---@param lname string lowercase name
---@param locals table<string, true>|nil names from the current buffer
---@param project table<string, table>|nil the signature index for the root
---@return boolean
function M.is_project_symbol(lname, locals, project)
  if locals and locals[lname] then
    return true
  end
  if project then
    local sig = project[lname]
    if type(sig) == "table" and sig.builtin ~= true then
      return true
    end
  end
  return false
end

-- ---------------------------------------------------------------------------
-- The answer
-- ---------------------------------------------------------------------------

--- The legacy `snippets/fortran-docs.json` prose for `word`, the last resort,
--- gated twice.
---
--- On fortls being ABSENT, because fortls knows the standard intrinsics: with
--- it attached, `K` on `size(a)` returned prose here AND a fortls hover, and
--- vim.lsp.buf.hover concatenated the two into a single ~320-line float under
--- `# fortls` / `# fortran-extras` banners (buf.lua:141-145). Rule B2 says
--- this server is silent wherever fortls would answer, and the 82 intrinsics
--- the JSON covers are precisely such names. Nothing is lost on a machine
--- that has no fortls, which is the case this branch now exists for.
---
--- And on the name being a real intrinsic, because without that gate the
--- JSON's ~210 snippet abbreviations (`dp`, `mat`, `pi`, `vec`, ...) answer
--- for ordinary variables -- the F4 defect.
---@param word string
---@param fortls boolean|nil
---@return table|nil MarkupContent
local function legacy_prose(word, fortls)
  if fortls or not require("andrew.fortran.intrinsics").is(word) then
    return nil
  end
  local ok, docs = pcall(require, "andrew.fortran.docs")
  local prose = ok and docs.get(word) or nil
  return type(prose) == "string" and prose ~= "" and { kind = "markdown", value = prose } or nil
end

--- Steps 3 and 4 for `word` on a line of code: nil for the project's own
--- names, else the registry's documentation, else the legacy prose.
---@param word string
---@param opts { locals?: table, project?: table, fortls?: boolean }
---@return table|nil MarkupContent
local function code_contents(word, opts)
  if M.is_project_symbol(word:lower(), opts.locals, opts.project) then
    return nil
  end
  local entry = registry.get(word)
  -- The canonical spelling, not the cursor's: `mpi_comm_rank` typed in lower
  -- case still documents itself as `MPI_Comm_rank`, which is how the standard
  -- spells it and how the rest of the float refers to it.
  return entry and render.hover(entry) or legacy_prose(word, opts.fortls)
end

--- The hover for column `col` of `line`, with no buffer and no client.
---
--- `opts.locals` and `opts.project` are the two halves of the ownership oracle
--- (step 3); leaving them nil means "nothing is owned by fortls", which is the
--- shape every pure spec case wants and which `M.hover` never uses.
---
--- `opts.fortls` is the third half of the same oracle, for the ONE class of
--- name the other two cannot see: a standard intrinsic belongs to no project
--- and to no buffer, yet fortls answers for it. `M.hover` sets it from the
--- attached clients; a pure spec passes it explicitly.
---
--- `opts.carry` is the string literal continued onto `line` from the line
--- above (highlight.carry_at); nil when none.
---@param line string|nil the RAW source line
---@param col integer|nil 1-based byte column
---@param opts { lnum?: integer, fixed?: boolean, carry?: string, filetype?: string, locals?: table, project?: table, fortls?: boolean }|nil
---@return table|nil lsp.Hover
function M.answer(line, col, opts)
  opts = opts or {}

  -- Step 1a: this server answers for Fortran only. The filetype is checked
  -- only when the caller supplies one, so a pure spec need not fake a buffer.
  if opts.filetype ~= nil and not lsp.FILETYPES[opts.filetype] then
    return nil
  end

  -- Step 1b: a word, in code, under the cursor.
  local word, scol, ecol = M.word_at(line, col, opts.fixed, opts.carry)
  if not word then
    return nil
  end

  local contents ---@type table|nil
  if
    require("andrew.fortran.openmp").is_directive(line --[[@as string]], opts.fixed)
  then
    -- Step 2: a directive line is a closed world.
    local entry = registry.directive(word)
    contents = entry and render.hover(entry) or nil
  else
    contents = code_contents(word, opts)
  end
  if not contents then
    return nil
  end
  -- word_at answers a word only for a string line, and always with its columns.
  local range = lsp.name_range(opts.lnum or 1, scol --[[@as integer]], ecol - scol + 1)
  return { contents = contents, range = range }
end

-- ---------------------------------------------------------------------------
-- LSP entry point
-- ---------------------------------------------------------------------------

--- Line and 1-based byte column of `position` in `bufnr`; nil off the text.
---@param bufnr integer
---@param position table|nil
---@return { bufnr: integer, line: string, lnum: integer, col: integer }|nil
local function line_target(bufnr, position)
  local lnum, col = lsp.from_pos(position)
  if not (lnum and col) then
    return nil
  end
  local line = vim.api.nvim_buf_get_lines(bufnr, lnum - 1, lnum, false)[1]
  return line and { bufnr = bufnr, line = line, lnum = lnum, col = col } or nil
end

--- The open Fortran document a request is about, and the line and 1-based
--- byte column of its position; nil when the document is not open (nothing
--- is read from disk), not Fortran, or the position is not on a line.
---@param params table
---@return { bufnr: integer, line: string, lnum: integer, col: integer }|nil
local function hover_target(params)
  local bufnr = lsp.request_buffer(params)
  if not bufnr then
    return nil
  end
  return lsp.FILETYPES[vim.bo[bufnr].filetype] and line_target(bufnr, params.position) or nil
end

--- textDocument/hover.
---@param params table
---@param cb fun(err: table|nil, result: table|nil)
function M.hover(params, cb)
  local target = hover_target(params)
  if not target then
    return cb(nil, nil)
  end
  local bufnr, line, col = target.bufnr, target.line, target.col
  local fixed = scan.is_fixed(bufnr)
  local base = {
    lnum = target.lnum,
    fixed = fixed,
    carry = highlight.carry_at(highlight.line_source(bufnr), target.lnum - 1, fixed),
    fortls = lsp.fortls_serves(bufnr),
  }

  -- The probe. Steps 1, 2 and 4 with no ownership information: when they
  -- cannot answer, ownership cannot change that, so the buffer is not scanned
  -- and the project index is not built. This is what keeps a hover over an
  -- ordinary variable free.
  local probe = M.answer(line, col, base)
  if not probe then
    return cb(nil, nil)
  end

  -- Step 2 never consults the oracle: a clause is ours whatever the project
  -- happens to call its variables.
  if require("andrew.fortran.openmp").is_directive(line, base.fixed) then
    return cb(nil, probe)
  end

  local opts = vim.tbl_extend("force", base, { locals = M.buffer_locals(bufnr) })
  local word = M.word_at(line, col, fixed, base.carry)
  if word and opts.locals[word:lower()] then
    return cb(nil, nil)
  end

  local root = scan.project_root(vim.fn.fnamemodify(vim.api.nvim_buf_get_name(bufnr), ":h"))
  inlay.ensure_signatures(root, function(sigs)
    opts.project = sigs
    local ok, res = pcall(M.answer, line, col, opts)
    cb(nil, ok and res or nil)
  end)
end

return M
