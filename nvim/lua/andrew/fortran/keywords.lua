-- =============================================================================
-- Fortran language keywords, by class
-- =============================================================================
-- The statement keywords document-highlight refuses to highlight: with the
-- cursor on `if`, `do` or `end`, andrew.fortran.lsp_highlight answers nothing
-- rather than lighting up every `end` in the unit -- unless the unit declares
-- a variable of that name, which Fortran allows because it reserves nothing.
--
-- Keyword CASE is not checked here or anywhere in this config: fortitude's
-- S233 owns it (see andrew.fortran.case for who owns which case check).
--
-- The classes only group the list for reading; set() merges them.
--
-- WHAT IS DELIBERATELY ABSENT, and why -- each is far more often a variable
-- (or a specifier written `name=`) than a statement keyword, and leaving it
-- out keeps document-highlight working on it:
--
--   value, data, target, key       too common as variable names
--   in, out, inout                 `real :: in, out` is ordinary; as keywords
--                                  they only occur inside `intent(...)`
--   len, kind                      always written `len=` / `kind=`, and both
--                                  are intrinsic procedures too
--   unit, file, status, iostat,    I/O specifiers, written `name=` inside the
--   err, form, access, action,     statement's parentheses
--   position, recl, exist, ...
--   error                          only appears in `error stop`; far too
--                                  common a variable name to risk
--   go, to                         `go to` is archaic; `goto` is listed
--
-- The dotted operators and literals (`.and.`, `.true.`) are not identifiers,
-- so they are absent too.

local M = {}

---@type table<string, string[]>
local CLASSES = {
  -- Control constructs and the statements that transfer control.
  control = {
    "if", "then", "else", "elseif", "endif",
    "do", "enddo", "while", "concurrent",
    "select", "selectcase", "selecttype", "case", "default", "endselect",
    "end",
    "cycle", "exit", "continue", "goto",
    "where", "elsewhere", "endwhere",
    "forall", "endforall",
    "associate", "endassociate",
    "block", "endblock",
    "critical", "endcritical",
    "return", "stop", "call",
  },

  -- Program units and the keywords that introduce or qualify them.
  unit = {
    "program", "endprogram",
    "module", "endmodule", "submodule", "endsubmodule",
    "subroutine", "endsubroutine",
    "function", "endfunction",
    "interface", "endinterface", "abstract",
    "contains", "use", "only", "import",
    "result", "recursive", "pure", "elemental", "impure",
    "entry", "procedure", "generic", "operator", "assignment",
  },

  -- Type specifiers and declaration attributes.
  declaration = {
    "implicit", "none",
    "integer", "real", "complex", "logical", "character", "double", "precision",
    "type", "endtype", "class",
    "dimension", "allocatable", "pointer", "optional", "parameter", "save",
    "external", "intrinsic", "public", "private", "protected", "sequence",
    "bind", "volatile", "asynchronous", "contiguous", "codimension",
    "extends", "deferred", "nopass", "pass", "non_overridable",
    "intent",
    "common", "equivalence", "namelist", "enum", "enumerator",
  },

  -- I/O statements. The specifier names inside their parentheses are not
  -- listed; see the note above.
  io = {
    "write", "read", "print", "open", "close", "inquire",
    "rewind", "backspace", "endfile", "flush", "wait", "format",
  },

  -- Dynamic memory statements.
  memory = { "allocate", "deallocate", "nullify" },
}

--- Lowercase keyword -> its class, every class merged.
---@return table<string, string>
function M.set()
  local out = {}
  for class, words in pairs(CLASSES) do
    for _, word in ipairs(words) do
      out[word] = class
    end
  end
  return out
end

return M
