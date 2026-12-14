-- textDocument/completion + completionItem/resolve for Fortran.
--
-- WHY THIS EXISTS
--
-- This replaces `andrew.fortran.blink-source`, a blink.cmp source that handed
-- the SAME 388 items to every completion round in every context. Three things
-- were wrong with that and none of them could be fixed where it lived:
--
--   * It never saw the line. On `!$OMP PARALLEL DO PRIV` it offered the same
--     list it offers in a declaration, so the menu's top entries were the
--     PARITY intrinsic and a snippet, and the OpenMP clause was eighth.
--   * It had no `textEdit`, so blink inserted the LABEL -- and the labels were
--     documentation keys, not Fortran. Accepting the clause entry wrote
--     `!$OMP PARALLEL DO omp_private`, which is not a program.
--   * It shipped every markdown body on every keystroke, because a blink
--     source has nowhere to put a lazy document.
--
-- An LSP completion has the three fields that fix all of it: `textEdit` says
-- what to INSERT (`private($1)`) independently of what to SHOW (`private(…)`),
-- `filterText` says what to MATCH (`private`) independently of both, and
-- `resolveProvider` keeps the prose off the wire until one item is selected.
-- The request carries the line and the cursor, so the answer can depend on
-- where the cursor is.
--
-- CASE
--
-- Inserted text follows the lowercase house style, and the label shows
-- exactly what is inserted. The registry keeps the OpenMP specification's
-- upper-case spelling of directives and clauses (`PARALLEL DO`, `PRIVATE`)
-- for hover and documentation, so those items lowercase it here
-- (`!$OM|` -> `!$omp parallel do`, the spelling the OpenMP snippets write).
-- Keywords and omp_lib routines are lowercase in the registry already; MPI
-- names are library identifiers and keep their canonical spelling
-- (`MPI_Comm_rank`, `MPI_COMM_WORLD`).
--
-- THE CONTEXT RULE
--
-- Two contexts, decided from the line alone:
--
--   half-typed sentinel (`!$OM`) the `$` trigger's window  -> `omp <directive>`
--   directive line (`!$OMP …`)   right after the sentinel -> DIRECTIVES
--                                after a directive word   -> that directive's CLAUSES
--   ordinary line                identifier prefix        -> the registry
--
-- The two never mix. Off a directive line no clause is ever offered -- `private`
-- there is the Fortran statement, `do` is the loop -- and on a directive line
-- nothing from MPI or the keyword list is, because the words on that line are
-- clause names and clause arguments.
--
-- WHY NO INTRINSICS
--
-- blink concatenates the item lists of every attached client and does not
-- dedupe (`sources/lsp/init.lua:78-85`). fortls already returns the Fortran
-- intrinsics, so every intrinsic we added would appear twice. We answer
-- exactly what fortls cannot: MPI, OpenMP, the statement keywords.
--
-- SORT BUCKETS
--
-- basedpyright's `XX.YYYY.name` scheme (`completionProvider.ts:3604-3629`):
--
--   00  a syntactically required keyword -- on a directive line, the directives
--       and clauses ARE the grammar, so they outrank everything
--   09  a normal symbol: MPI and omp_lib procedures, constants, modules
--   10  a Fortran statement keyword
--   12  a name that merely REPEATS a VS Code snippet prefix in ./snippets
--
-- Bucket 12 is the one lesson worth carrying over from the blink source: those
-- items used to outrank the snippet of the same name, so `ompdo<CR>` inserted
-- the literal word instead of expanding the block. It was a `score_offset`
-- there; it is a sort bucket here, which is the portable spelling.

local M = {}

local lsp = require("andrew.fortran.lsp")
local openmp = require("andrew.fortran.openmp")
local registry = require("andrew.fortran.registry")
local render = require("andrew.fortran.render")

--- LSP CompletionItemKind for each registry kind.
local KIND = {
  subroutine = 3, -- Function
  ["function"] = 3,
  module = 9, -- Module
  constant = 21, -- Constant
  keyword = 14, -- Keyword
  directive = 14,
  clause = 14,
  type = 22, -- Struct
}

--- Sort buckets, above.
local B_GRAMMAR, B_SYMBOL, B_KEYWORD, B_SNIPPET = 0, 9, 10, 12

--- Modules worth offering after `use`. `mpi` is not a registry entry of its
--- own (the 700 MPI names are), but `use mpi` is the line this config's
--- project actually writes, so it is offered without documentation rather
--- than not offered at all.
local USE_EXTRA = { { lname = "mpi", name = "mpi" } }

-- ---------------------------------------------------------------------------
-- Snippet prefixes
-- ---------------------------------------------------------------------------

---@type table<string, boolean>|nil
local snippet_triggers = nil
---@type table[]|nil
local ordinary = nil
---@type table[]|nil
local directives = nil

--- This config's own snippets directory, resolved from THIS file's path.
---
--- Not `stdpath("config")`: every spec in this repo runs under `nvim -u NONE`,
--- where the two differ. Same rule as `registry.data_dir`.
---@return string
local function snippet_dir()
  local src = debug.getinfo(1, "S").source
  local path = src:sub(1, 1) == "@" and src:sub(2) or src
  return vim.fn.fnamemodify(path, ":p:h:h:h:h") .. "/snippets"
end

--- Every VS Code snippet prefix this config contributes, lowercased.
---
--- Ported from `blink-source.lua:get_snippet_triggers`. A registry name that
--- is also a snippet prefix (`mpi_init`, `do`, `if`) must not outrank the
--- snippet of that name, or accepting it inserts the bare word where the user
--- was expanding a block -- so it lands in sort bucket 12.
---@return table<string, boolean>
function M.snippet_prefixes()
  if snippet_triggers then
    return snippet_triggers
  end
  snippet_triggers = {}

  local dir = snippet_dir()
  local pkg = io.open(dir .. "/package.json", "r")
  if not pkg then
    return snippet_triggers
  end
  local ok, manifest = pcall(vim.json.decode, pkg:read("*a"))
  pkg:close()
  if not ok or type(manifest) ~= "table" then
    return snippet_triggers
  end

  for _, entry in ipairs((manifest.contributes or {}).snippets or {}) do
    local rel = type(entry) == "table" and entry.path
    if type(rel) == "string" then
      local f = io.open(dir .. "/" .. rel:gsub("^%./", ""), "r")
      if f then
        local ok_snips, snips = pcall(vim.json.decode, f:read("*a"))
        f:close()
        if ok_snips and type(snips) == "table" then
          for _, snip in pairs(snips) do
            ---@type string|string[]|false|nil
            local prefix = type(snip) == "table" and snip.prefix
            if type(prefix) == "string" then
              prefix = { prefix }
            end
            if type(prefix) == "table" then
              for _, p in ipairs(prefix) do
                if type(p) == "string" then
                  snippet_triggers[p:lower()] = true
                end
              end
            end
          end
        end
      end
    end
  end
  return snippet_triggers
end

--- Drop every cache. Tests call this after `registry.reset()`.
function M.reset()
  snippet_triggers, ordinary, directives = nil, nil, nil
end

-- ---------------------------------------------------------------------------
-- Candidate sets
-- ---------------------------------------------------------------------------

--- Every completable non-directive entry, sorted, as `{lname, entry, origin}`.
---
--- Built from `registry.names()` rather than `registry.entries()` because the
--- LOWERCASE KEY is what `data.k` must carry -- an entry's display name is not
--- always its key (`double precision` is keyed `doubleprecision`).
---@return table[]
local function ordinary_candidates()
  if ordinary then
    return ordinary
  end
  ordinary = {}
  for lname, origin in pairs(registry.names()) do
    local e = registry.get(lname)
    if e then
      ordinary[#ordinary + 1] = { lname = lname, entry = e, origin = origin }
    end
  end
  table.sort(ordinary, function(a, b)
    return a.lname < b.lname
  end)
  return ordinary
end

--- Every directive and clause, sorted, as `{lname, entry}`.
---
--- `registry.entries()` cannot answer this: directives and clauses are kept
--- out of the general index on purpose (a bare `private` off a directive line
--- is the Fortran statement), so they are read from the raw table that
--- `registry.load()` returns.
---@return table[] directives, table[] clauses
local function directive_candidates()
  if directives then
    return directives[1], directives[2]
  end
  local dirs, clauses = {}, {}
  local files = registry.load()
  for lname, e in pairs(files.openmp or {}) do
    if lname ~= "_meta" and type(e) == "table" then
      if e.kind == "directive" then
        dirs[#dirs + 1] = { lname = lname, entry = e }
      elseif e.kind == "clause" then
        clauses[#clauses + 1] = { lname = lname, entry = e }
      end
    end
  end
  local by_name = function(a, b)
    return a.lname < b.lname
  end
  table.sort(dirs, by_name)
  table.sort(clauses, by_name)
  directives = { dirs, clauses }
  return dirs, clauses
end

-- ---------------------------------------------------------------------------
-- Line context
-- ---------------------------------------------------------------------------

--- The identifier being typed, ending at `col` (0-based byte offset).
---
--- The prefix must be the WHOLE word before the cursor. A client's word is
--- wider than a Fortran name: Zed and blink both count digits (and Zed any
--- letter) as word characters, so they ask on `x = 2|` and match what comes
--- back against `2`. An empty prefix there used to answer the whole registry,
--- `MPI_2COMPLEX` matched the `2`, and Zed's Enter-accepts turned `x = 2`⏎
--- into `x = 2MPI_2COMPLEX`. A number (`2`, `1e5`, `1.0_dp`'s `0_dp`) or a
--- word with a non-ASCII byte in it names nothing this server knows, so the
--- answer there is nil: offer nothing.
---@param line string
---@param col integer
---@return string|nil prefix lowercase, "" at no word, nil at a word that is not a Fortran name
local function typed_prefix(line, col)
  local word = line:sub(1, col):match("[%w_\128-\255]*$")
  if word == "" or word:find("^[%a_][%w_]*$") then
    return word:lower()
  end
  return nil
end

--- Length-preserving comment/string mask of `line`, lowercased.
---@param line string
---@param fixed boolean|nil
---@return string
local function masked(line, fixed)
  if not line:find("[!'\"]") and not fixed then
    return line:lower()
  end
  return require("andrew.fortran.scan").mask(line, fixed and true or false)
end

--- True when the cursor at `col` sits inside a comment or a string literal.
---
--- The test is on the last non-blank byte at or before the cursor: if masking
--- blanked it, the cursor is inside something that is not code. That covers
--- both `! call MPI_Comm_r|` (the whole tail is blanked) and a cursor sitting
--- one space past a `'literal'`.
---@param line string
---@param col integer 0-based byte offset
---@param fixed boolean|nil
---@return boolean
local function in_comment(line, col, fixed)
  local m = masked(line, fixed)
  local i = col
  while i > 0 and line:sub(i, i):match("%s") do
    i = i - 1
  end
  if i == 0 then
    return false
  end
  return m:sub(i, i) ~= line:sub(i, i):lower()
end

--- Where the cursor sits on an OpenMP directive line.
---
--- Returns `nil` when `line` is not an `!$OMP` line at all -- a bare `!$`
--- sentinel is conditional compilation of ORDINARY Fortran, so `!$ use
--- omp_lib` completes like code and not like a directive, and `!$acc` is
--- OpenACC, whose clause names are not the ones in this registry.
---
--- `openmp.sentinel` has already established that `omp` follows the `$`
--- immediately and as a whole token, so the directive word starts three bytes
--- past it. `!$ omp parallel` -- a space between the two -- is a conditional
--- line under the OpenMP 5.2 §3.2.2 grammar, not a directive.
---@param line string
---@param col integer 0-based byte offset
---@param prefix string the identifier being typed
---@param fixed boolean|nil fixed-form source
---@return { clause: boolean, head: string }|nil
local function directive_context(line, col, prefix, fixed)
  local kind, sentinel = openmp.sentinel(line, fixed)
  if kind ~= "directive" or not sentinel then
    return nil
  end
  local omp_end = sentinel + 3
  -- Text between the `OMP` token and the first byte of the typed prefix.
  local pstart = col - #prefix
  local head = pstart >= omp_end and line:sub(omp_end + 1, pstart) or ""
  return { clause = head:find("%S") ~= nil, head = head }
end

--- The half-typed sentinel under the cursor: `!$`, `!$O`, `!$OM`, `!$OMP`.
---
--- `$` is this server's ONE completion trigger character (design E1), and
--- until this window existed it triggered nothing a user could use: at `!$`
--- the typed prefix is empty so the answer was zero items, and at `!$OM` the
--- sentinel was blanked by `code_view` and `om` completed as ordinary code --
--- 168 `omp_lib` runtime routines, every one of them illegal on a directive
--- line. Inside the window the only legal continuation is `omp ` plus a
--- directive name, so that is the whole list.
---
--- The tail must be blank: a cursor parked in front of existing text is an
--- edit of a line that already has a directive on it, not a fresh sentinel.
---@param line string
---@param col integer 0-based byte offset of the cursor
---@param fixed boolean|nil fixed-form source
---@return integer|nil send 1-based byte index of the sentinel's `$`
local function sentinel_window(line, col, fixed)
  local before = line:sub(1, col)
  local send = openmp.sentinel_end(before, fixed)
  if not send then
    return nil
  end
  if not before:sub(send + 1):match("^[oO]?[mM]?[pP]?$") then
    return nil
  end
  if line:sub(col + 1):find("%S") then
    return nil
  end
  return send
end

--- The directive entry named by the words of `head`, longest match first.
---
--- `head` on `!$OMP PARALLEL DO PRIVATE(i) SHA|` is ` PARALLEL DO PRIVATE(i) `,
--- whose leading identifier words are PARALLEL, DO, PRIVATE; `parallel_do`
--- resolves and `parallel_do_private` does not, so PARALLEL DO wins. Knowing
--- WHICH directive is what makes `NOWAIT` disappear from a `PARALLEL DO` line,
--- where it is illegal.
---@param head string
---@return table|nil
local function head_directive(head)
  local words = {}
  for word in head:gmatch("[%a_][%w_]*") do
    words[#words + 1] = word:lower()
  end
  for n = #words, 1, -1 do
    local e = registry.directive(table.concat(words, "_", 1, n))
    if e and e.kind == "directive" then
      return e
    end
  end
  return nil
end

-- ---------------------------------------------------------------------------
-- Item construction
-- ---------------------------------------------------------------------------

---@param lnum integer 0-based line
---@param col integer 0-based byte offset of the cursor
---@param prefix string
---@return table
local function edit_range(lnum, col, prefix)
  return {
    start = { line = lnum, character = col - #prefix },
    ["end"] = { line = lnum, character = col },
  }
end

--- `XX.YYYY.name`, the shape every sortText in this module has.
---@param bucket integer
---@param rank integer
---@param lname string
---@return string
local function sort_text(bucket, rank, lname)
  return ("%02d.%04d.%s"):format(bucket, rank, lname)
end

--- True when `p` is a prefix of any spelling of the multi-word name `lname`.
---
--- A directive is keyed `parallel_do` and displayed `PARALLEL DO`, and both
--- `par` and `paralleldo` are things a user types for it.
---@param lname string
---@param p string lowercase
---@return boolean
local function matches(lname, p)
  if p == "" then
    return true
  end
  if lname:sub(1, #p) == p then
    return true
  end
  local spaced = lname:gsub("_", " ")
  local flat = lname:gsub("_", "")
  return spaced:sub(1, #p) == p or flat:sub(1, #p) == p
end

--- What blink should MATCH this directive on.
---
--- `filterText` defaults to the displayed spelling (`parallel do`, so `par`
--- matches). A user typing the run-together spelling gets the run-together
--- filterText instead, so `paralleldo` matches by prefix rather than relying
--- on the fuzzy matcher bridging the space.
---@param lname string
---@param p string lowercase typed prefix
---@return string
local function filter_text(lname, p)
  local spaced = lname:gsub("_", " ")
  if p ~= "" and spaced:sub(1, #p) ~= p then
    local flat = lname:gsub("_", "")
    if flat:sub(1, #p) == p then
      return flat
    end
  end
  return spaced
end

--- A directive item: `parallel do` -> `!$omp parallel do`.
---@param lname string
---@param entry table
---@param range table
---@param p string
---@return table
local function directive_item(lname, entry, range, p)
  local detail, label_details = render.detail(entry)
  local text = entry.name:lower()
  return {
    label = text,
    kind = KIND.directive,
    detail = detail,
    labelDetails = label_details,
    filterText = filter_text(lname, p),
    textEdit = { range = range, newText = text },
    sortText = sort_text(B_GRAMMAR, 0, lname),
    data = { k = lname, directive = true },
  }
end

--- A directive item inside the sentinel window: `!$om|` -> `!$omp parallel do`.
---
--- The edit replaces the half-typed `omp` as well as adding the directive, so
--- it has to carry the word itself; the label and `filterText` are the same
--- string, which is what the user is typing at that point (`om`, `omp p`).
---@param lname string
---@param entry table
---@param range table start just past the `$`, end at the cursor
---@return table
local function sentinel_item(lname, entry, range)
  local detail, label_details = render.detail(entry)
  local text = "omp " .. entry.name:lower()
  return {
    label = text,
    kind = KIND.directive,
    detail = detail,
    labelDetails = label_details,
    filterText = text,
    insertTextFormat = 1,
    textEdit = { range = range, newText = text },
    sortText = sort_text(B_GRAMMAR, 0, lname),
    data = { k = lname, directive = true },
  }
end

--- A clause item: `private(…)` shown, `private($1)` inserted, `private` matched.
---
--- A snippet, not the bare `private(` design A7 asked for. That text was
--- chosen on the assumption that nvim-autopairs would close the paren; it does
--- not, and cannot -- autopairs reacts to TYPED keys, and blink's own
--- `auto_brackets` only fires for Function and Method items. Accepting the
--- clause therefore left `private(` unbalanced. `insertTextFormat = 2` with a
--- `$1` between the parens leaves the cursor where the list goes and the paren
--- closed; blink expands it through `snippets.preset = "luasnip"`.
--- A clause that takes no argument list (`nowait`) keeps plain text: a snippet
--- with no placeholder would only cost an expansion.
---@param lname string
---@param entry table
---@param range table
---@return table
local function clause_item(lname, entry, range)
  local takes_args = type(entry.signature) == "string" and entry.signature:find("(", 1, true) ~= nil
  local detail, label_details = render.detail(entry)
  local name = entry.name:lower()
  return {
    label = takes_args and (name .. "(…)") or name,
    kind = KIND.clause,
    detail = detail,
    labelDetails = label_details,
    filterText = name,
    insertTextFormat = takes_args and 2 or 1,
    textEdit = { range = range, newText = takes_args and (name .. "($1)") or name },
    sortText = sort_text(B_GRAMMAR, 9999, lname),
    data = { k = lname, directive = true },
  }
end

--- An ordinary item: an MPI or omp_lib name, a constant, a keyword, a module.
---@param cand table {lname, entry, origin}
---@param range table
---@return table
local function ordinary_item(cand, range)
  local entry = cand.entry
  local detail, label_details = render.detail(entry)
  local bucket = B_SYMBOL
  if M.snippet_prefixes()[cand.lname] then
    bucket = B_SNIPPET
  elseif cand.origin == "keyword" then
    bucket = B_KEYWORD
  end
  return {
    label = entry.name,
    kind = KIND[entry.kind] or 3,
    detail = detail,
    labelDetails = label_details,
    filterText = entry.name,
    textEdit = { range = range, newText = entry.name },
    sortText = sort_text(bucket, 9999, cand.lname),
    data = { k = cand.lname },
  }
end

-- ---------------------------------------------------------------------------
-- The answer
-- ---------------------------------------------------------------------------

--- The `$` trigger's own window: every directive, as `omp <directive>`.
---@param lnum integer 0-based line
---@param send integer 1-based byte index of the sentinel's `$`
---@param col integer 0-based byte offset of the cursor
---@return table[]
local function sentinel_answer(lnum, send, col)
  local srange = {
    start = { line = lnum, character = send },
    ["end"] = { line = lnum, character = col },
  }
  local out = {}
  for _, c in ipairs((directive_candidates())) do
    out[#out + 1] = sentinel_item(c.lname, c.entry, srange)
  end
  return out
end

--- Whether the clause `entry` may follow the directive `dir`.
---
--- When the directive is identifiable, its own clause list (`allowed`)
--- decides; `valid_on` is the fallback for the directives that carry no list,
--- and an unidentifiable head allows everything.
---@param entry table
---@param dir table|nil
---@param allowed table<string, boolean>|nil
---@return boolean
local function clause_allowed(entry, dir, allowed)
  if allowed then
    return allowed[entry.name:lower()] == true
  end
  if not dir or type(entry.valid_on) ~= "table" then
    return true
  end
  local want = (dir.name or ""):lower():gsub(" ", "_")
  for _, on in ipairs(entry.valid_on) do
    if on:lower():gsub(" ", "_") == want then
      return true
    end
  end
  return false
end

--- The answer on an `!$OMP` line: directives right after the sentinel, the
--- named directive's clauses after a directive word.
---@param ctx { clause: boolean, head: string }
---@param p string lowercase typed prefix
---@param range table
---@return table[]
local function directive_answer(ctx, p, range)
  local dirs, clauses = directive_candidates()
  local out = {}
  if not ctx.clause then
    for _, c in ipairs(dirs) do
      if matches(c.lname, p) then
        out[#out + 1] = directive_item(c.lname, c.entry, range, p)
      end
    end
    return out
  end
  local dir = head_directive(ctx.head)
  local allowed = nil
  if dir and type(dir.clauses) == "table" then
    allowed = {}
    for _, name in ipairs(dir.clauses) do
      allowed[name:lower()] = true
    end
  end
  for _, c in ipairs(clauses) do
    if clause_allowed(c.entry, dir, allowed) and matches(c.lname, p) then
      out[#out + 1] = clause_item(c.lname, c.entry, range)
    end
  end
  return out
end

--- Statement heads whose next word is the name of the unit they open.
local OPENS_NAME = { "program", "subroutine", "function", "procedure", "type", "block%s*data" }

--- Units whose `end` statement may repeat their name.
local ENDS_NAME = {
  "program",
  "subroutine",
  "function",
  "module",
  "submodule",
  "type",
  "interface",
  "procedure",
  "block%s*data",
}

--- True when the word at the end of `before` is an entity a declaration
--- declares: after its `::`, outside any parenthesis and before any `=`
--- (`integer :: i, n|`, but not `integer :: a(MPI_STATUS_S|` or
--- `integer :: k = MPI_SU|`). A `generic ::` binds `operator(…)` and
--- `assignment(=)`, keywords both, so it is not a declaration here.
---@param before string masked, lowercased line up to the cursor
---@return boolean
local function declares_name(before)
  local tail = before:match("::(.*)$")
  if not tail or before:find("^%s*generic%f[^%w_]") then
    return false
  end
  return not tail:gsub("%b()", ""):find("[(=]")
end

--- True when the word at the end of `before` names the unit its statement
--- opens or ends (`program p|`, `end program p|`, `endsubroutine s|`), or an
--- entity a declaration declares (`integer :: n|`).
---
--- That slot holds the user's own name, which no registry entry ever is --
--- and the keywords that begin with its letters are exactly what Zed's
--- Enter-accepts used to write there: `end program p`⏎ saved `end program
--- pointer`. `module` and `interface` OPEN a statement whose next word may be
--- a keyword (`module procedure`, `interface operator`), so only their `end`
--- form counts; `type is` is not a word this registry holds.
---@param before string masked, lowercased line up to the cursor
---@return boolean
local function in_name_slot(before)
  if declares_name(before) then
    return true
  end
  for _, kw in ipairs(OPENS_NAME) do
    if before:find("%f[%w_]" .. kw .. "%s+[%w_]*$") then
      return true
    end
  end
  for _, kw in ipairs(ENDS_NAME) do
    if before:find("%f[%w_]end%s*" .. kw .. "%s+[%w_]*$") then
      return true
    end
  end
  return false
end

--- Statements whose closing `)` may be followed by a keyword: a logical `if`
--- or `where` takes a whole statement, an `if (…)` its `then`.
local PAREN_HEADS =
  { ["if"] = true, ["elseif"] = true, ["else"] = true, where = true, forall = true }

--- Statements whose `,` opens an attribute or `only` list of keywords, before
--- any `::` (`real(dp), alloca|`, `use m, on|`).
local LIST_HEADS = { type = true, class = true, procedure = true, use = true }

--- What may follow a type keyword in a statement head: a function prefix
--- (`integer pure function`), never a statement -- `integer n` is a
--- declaration of `n`.
local AFTER_TYPE = {
  ["function"] = true,
  pure = true,
  impure = true,
  elemental = true,
  recursive = true,
  module = true,
}

--- The registry's own keyword set, `{lname = kind}`.
---@type table<string, string>|nil
local keyword_kinds = nil

---@return table<string, string>
local function keywords()
  if not keyword_kinds then
    keyword_kinds = {}
    for _, c in ipairs(ordinary_candidates()) do
      if c.origin == "keyword" then
        keyword_kinds[c.lname] = c.entry.kind
      end
    end
  end
  return keyword_kinds
end

--- True when `stmt` ends in a keyword list: a declaration's attributes or a
--- `use`'s `only` before any `::`, or a `generic ::` binding.
---@param stmt string
---@param head string the statement's first word
---@return boolean
local function list_slot(stmt, head)
  if head == "generic" then
    return stmt:find("::%s*$") ~= nil
  end
  local listed = LIST_HEADS[head] or keywords()[head] == "type"
  return listed and stmt:find(",%s*$") ~= nil and not stmt:find("::", 1, true)
end

--- Which statement keywords may stand where the word being typed starts.
---
--- A keyword is a statement head, an attribute in a declaration's list, or
--- the word after another keyword (`end do`, `select case`, `implicit none`,
--- `integer function`); it is never an operand. Offered after `=`, `,` or an
--- operator, the keywords that begin with a variable's letters are what
--- Zed's Enter-accepts wrote in place of a newline: `x = comm`⏎ became
--- `x = common`, `do i = 1, n`⏎ `do i = 1, namelist`.
---@param lead string masked, lowercased line up to the typed word
---@return table<string, boolean>|boolean allowed true = every keyword, false = none, else that set
local function keyword_slot(lead)
  -- The statement this word is in: past any `;`, statement label and
  -- construct name (`outer: do`, but not a `::`).
  local stmt = lead:match("[^;]*$"):gsub("^%s*%d+%s", ""):gsub("^%s*[%a_][%w_]*%s*:%f[^:]", "")
  if not stmt:find("%S") then
    return true
  end
  local head = stmt:match("^%s*([%a_][%w_]*)") or ""
  if stmt:find("%)%s*$") then
    return PAREN_HEADS[head] == true
  end
  local word = stmt:match("%f[%w_]([%a_][%w_]*)%s+$")
  if word then
    local kind = keywords()[word]
    return kind == "type" and AFTER_TYPE or kind ~= nil
  end
  return list_slot(stmt, head)
end

--- Whether the candidate `c` may stand in a keyword slot answered `kw`.
---@param c table {lname, entry, origin}
---@param kw table<string, boolean>|boolean
---@return boolean
local function keyword_allowed(c, kw)
  if c.origin ~= "keyword" or kw == true then
    return true
  end
  return type(kw) == "table" and kw[c.lname] == true
end

--- The `use mpi` module, which has no registry entry of its own.
---@param out table[] appended to
---@param p string lowercase typed prefix
---@param range table
local function add_use_extra(out, p, range)
  for _, extra in ipairs(USE_EXTRA) do
    if matches(extra.lname, p) then
      out[#out + 1] = {
        label = extra.name,
        kind = KIND.module,
        detail = "module",
        labelDetails = { description = extra.name },
        filterText = extra.name,
        textEdit = { range = range, newText = extra.name },
        sortText = sort_text(B_SYMBOL, 9999, extra.lname),
        data = { k = extra.lname },
      }
    end
  end
end

--- The masked, lowercased code before the cursor on an ordinary line, or nil
--- where nothing is completed there: in a comment or string, in the name slot
--- of a unit, and at an empty prefix on a keystroke.
---@param line string
---@param col integer 0-based byte offset of the cursor
---@param p string lowercase typed prefix
---@param opts { trigger_kind: integer|nil, fixed: boolean|nil }
---@return string|nil
local function ordinary_before(line, col, p, opts)
  local code = openmp.code_view(line, opts.fixed)
  if in_comment(code, col, opts.fixed) then
    return nil
  end
  -- An empty prefix on a keystroke would dump the whole registry into the
  -- menu. Only an explicit invoke (<C-space>) gets that.
  if p == "" and opts.trigger_kind ~= 1 then
    return nil
  end
  local before = masked(code, opts.fixed):sub(1, col)
  if in_name_slot(before) then
    return nil
  end
  return before
end

--- The answer on an ordinary code line: the registry, narrowed after `use`
--- and `call`.
---@param line string
---@param col integer 0-based byte offset of the cursor
---@param p string lowercase typed prefix
---@param range table
---@param opts { trigger_kind: integer|nil, fixed: boolean|nil }
---@return table[]
local function ordinary_answer(line, col, p, range, opts)
  local before = ordinary_before(line, col, p, opts)
  if not before then
    return {}
  end
  local after_use = before:find("%f[%w_]use%s+[%w_]*$") ~= nil
  local want = nil
  if after_use then
    want = "module"
  elseif before:find("%f[%w_]call%s+[%w_]*$") then
    want = "subroutine"
  end
  local kw = keyword_slot(before:sub(1, #before - #p))
  local out = {}
  for _, c in ipairs(ordinary_candidates()) do
    if keyword_allowed(c, kw) and (not want or c.entry.kind == want) and matches(c.lname, p) then
      out[#out + 1] = ordinary_item(c, range)
    end
  end
  if after_use then
    add_use_extra(out, p, range)
  end
  return out
end

--- True when the typed word already IS one of the `items` (case-insensitive,
--- as Fortran is).
---
--- Then the menu has nothing to complete, and a client whose Enter accepts
--- the selected item turns the user's newline into an edit: Zed's Enter on
--- `if (a) then`, `!$omp parallel` or `call MPI_Init` accepted `then`,
--- `parallel` or a longer `MPI_Init_thread` instead of breaking the line. A
--- longer name is one more keystroke away, where the word is a prefix again.
---@param items table[]
---@param p string lowercase typed prefix
---@return boolean
local function completes_word(items, p)
  for _, it in ipairs(items) do
    if it.filterText:lower() == p then
      return true
    end
  end
  return false
end

--- Completion items for `line` with the cursor at byte `col`.
---
--- Pure: no buffer, no window, no plugin. `opts.line` is the 0-based line
--- number the ranges are built against, `opts.trigger_kind` the LSP
--- `context.triggerKind`, `opts.fixed` whether the file is fixed form.
---@param line string
---@param col integer 0-based byte offset of the cursor
---@param opts { line: integer|nil, trigger_kind: integer|nil, fixed: boolean|nil }|nil
---@return table[]
function M.items(line, col, opts)
  if type(line) ~= "string" then
    return {}
  end
  opts = opts or {}
  col = math.max(0, math.min(col or #line, #line))
  local lnum = opts.line or 0

  -- The `$` trigger's own window, ahead of everything: inside it the line is
  -- not yet a directive line AND not code, so neither branch below answers it.
  local send = sentinel_window(line, col, opts.fixed)
  if send then
    return sentinel_answer(lnum, send, col)
  end

  local p = typed_prefix(line, col)
  if not p then
    return {}
  end
  local range = edit_range(lnum, col, p)
  local ctx = directive_context(line, col, p, opts.fixed)
  local out
  if ctx then
    out = directive_answer(ctx, p, range)
  else
    out = ordinary_answer(line, col, p, range, opts)
  end
  if completes_word(out, p) then
    return {}
  end
  return out
end

-- ---------------------------------------------------------------------------
-- LSP entry points
-- ---------------------------------------------------------------------------

--- textDocument/completion.
---@param params table
---@param cb fun(err: table|nil, result: table|nil)
function M.complete(params, cb)
  local pos = params and params.position
  local bufnr = pos and lsp.request_buffer(params)
  if not bufnr then
    return cb(nil, nil)
  end
  local lnum = pos.line or 0
  local line = vim.api.nvim_buf_get_lines(bufnr, lnum, lnum + 1, false)[1]
  if not line then
    return cb(nil, nil)
  end
  local ok, items = pcall(M.items, line, pos.character or #line, {
    line = lnum,
    trigger_kind = (params.context or {}).triggerKind,
    fixed = require("andrew.fortran.scan").is_fixed(bufnr),
  })
  -- Incomplete, always: the answer for a longer word is NOT the client-side
  -- filter of a shorter one's. `th` offers `then`, and `then` must offer
  -- nothing -- but Zed, given a complete list, filters the `th` menu on
  -- `e` and `n` without asking again, and its Enter accepted the stale
  -- `then` instead of breaking the line. Asking again costs one items()
  -- call, well under a millisecond (fortran_lsp_completion_spec pins 5 ms).
  return cb(nil, { isIncomplete = true, items = ok and items or {} })
end

--- completionItem/resolve -- adds exactly one field, `documentation`.
---
--- The initial list carries no prose at all: 900 markdown bodies is what the
--- old blink source shipped on every keystroke, and this is the mechanism
--- that removes it. `data.k` is the registry key, so the lookup is one hash.
---@param item table
---@param cb fun(err: table|nil, result: table|nil)
function M.resolve(item, cb)
  if type(item) ~= "table" then
    return cb(nil, item)
  end
  local data = item.data
  local k = type(data) == "table" and data.k or nil
  if type(k) ~= "string" then
    return cb(nil, item)
  end
  local entry
  if data.directive then
    entry = registry.directive(k)
  else
    entry = registry.get(k)
  end
  if not entry then
    return cb(nil, item)
  end
  item.documentation = render.completion_doc(entry)
  return cb(nil, item)
end

return M
