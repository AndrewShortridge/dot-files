-- fortran-extras over stdio: the in-process server of andrew.fortran.lsp,
-- hosted for an editor that is not Neovim.
--
-- WHY THIS EXISTS
--
-- andrew.fortran.lsp is a Lua table handed to vim.lsp.start: no process, no
-- pipe. Helix, like every other editor, starts a language server as a process
-- and speaks JSON-RPC to its stdin and stdout. This module is the body of that
-- process. It runs inside a headless Neovim, so every provider runs unchanged
-- -- they go on reading buffers through vim.api -- and it adds the three
-- things an in-process server never needed:
--
--   * FRAMING. A `Content-Length` header around each JSON body, both ways.
--   * A DOCUMENT MIRROR. Inside Neovim the providers read the editor's own
--     buffer, which is why the server declares `change = 0`. Here the text
--     lives in another process, so the host asks for incremental sync and
--     keeps one scratch buffer per open document, named after the document's
--     path. The providers find it through `lsp.open_buffer`, which answers
--     only for these open documents: a request about any other URI gets
--     nothing, and no file is read for it. The buffer keeps no undo history:
--     each edit would otherwise be saved for the life of the process.
--   * THE WRITE EVENT. The providers drop their project caches on
--     BufWritePost. Nothing is written in this process, so didSave fires that
--     event for the mirror buffer.
--
-- Requests and notifications go through `lsp.server`, the same object
-- vim.lsp.start is given, so the two hosts cannot answer differently.
--
-- WHAT THIS PROCESS CANNOT SEE
--
--   * fortls. Hover leaves the standard intrinsics to fortls when fortls is
--     attached, and asks the client list to find out. The client list of this
--     process is empty; the editor says so instead, in its
--     initializationOptions: `{ "fortls": true }`.
--   * vim.g settings. There is no user config in this process, so the naming
--     convention lsp_diagnostics checks arrives in the same
--     initializationOptions: `{ "naming": { "module": [...], "type": [...],
--     "kind": [...] } }` (Lua patterns; see doc/fortran-extras.md).
--   * A build file written in the editor. The `-fopenmp` answer is cached per
--     project and dropped when a Makefile is written INSIDE Neovim; a Makefile
--     is not a Fortran document, so no didSave for it arrives here. Restart
--     the server after changing the flag.
--
-- POSITIONS. The providers count columns in bytes, and inside Neovim the
-- server declares `positionEncoding = "utf-8"`. An editor that offers utf-8
-- (Helix) gets exactly that. One that does not (omp and Zed offer none, which
-- means UTF-16) gets `utf-16`, and the host recodes every Position at the
-- boundary: the requests' and the edits' on the way in, the answers' and the
-- diagnostics' on the way out, against the mirrored text. Only a call
-- hierarchy item can lie in a document the editor has not opened; its line is
-- read from the file. A line of plain ASCII is the same in both and is left
-- alone; an answer with no Position on another line goes out uncopied. A
-- publishDiagnostics is recoded against the text its analysis read, the
-- version it carries, not the mirror's text by the time it goes out.
-- Semantic tokens are the exception: their columns are relative integers, not
-- Positions, so the provider counts them in the declared encoding itself and
-- the host passes the answer through untouched.
--
-- VERSIONS. Each publishDiagnostics carries the version of the text it was
-- computed from. didOpen names its version; didSave, which names none, gets
-- the mirror's (that of the last didOpen / didChange) before the server sees
-- it. An editor waiting for a fresh report (omp) trusts a versioned publish at
-- once, and takes an unversioned empty one from a new server for a
-- placeholder.
--
-- Run by scripts/fortran-extras-stdio.lua.

local lsp = require("andrew.fortran.lsp")
local nvim_compat = require("andrew.utils.nvim_compat")

local M = {}

local HEADER_END = "\r\n\r\n"

--- TextDocumentSyncKind.Incremental: each didChange carries the edited
--- ranges. Full sync re-sent and re-split the whole document per keystroke:
--- 110 ms per edit on a 100k-line file.
local INCREMENTAL_SYNC = 2

--- JSON-RPC InternalError.
local INTERNAL_ERROR = -32603

--- Answers already counted in the editor's encoding (lsp.declare_encoding):
--- they hold no Positions, so they skip the recoding copy and go to the wire
--- by M.encode's token fast path.
local ENCODED_ANSWERS = {
  ["textDocument/semanticTokens/full"] = true,
  ["textDocument/semanticTokens/range"] = true,
}

--- The methods whose answer can hold Positions in a document the editor has
--- not opened: call hierarchy items, which name the file of the procedure.
--- Their lines are read from the file. Every other answer is about the open
--- document the request named (one about any other is answered nil).
local CROSS_FILE = {
  ["textDocument/prepareCallHierarchy"] = true,
  ["callHierarchy/incomingCalls"] = true,
  ["callHierarchy/outgoingCalls"] = true,
}

-- ---------------------------------------------------------------------------
-- Position encoding
-- ---------------------------------------------------------------------------

--- A source of document lines: `read(uri, line)` is line `line` (0-based) of
--- the document, nil when there is none.
---@alias FortranStdioLines fun(uri: string, line: integer): string|nil

--- A reader of document lines: from its mirror when the editor has it open,
--- else -- only when `disk` -- from the file, read once per reader.
---@param mirrors table<string, integer>
---@param disk boolean
---@return FortranStdioLines
local function line_reader(mirrors, disk)
  local files = {} ---@type table<string, string[]|false>
  return function(uri, line)
    local bufnr = mirrors[uri]
    if bufnr then
      return vim.api.nvim_buf_get_lines(bufnr, line, line + 1, false)[1]
    elseif not disk then
      return nil
    end
    local lines = files[uri]
    if lines == nil then
      local path = uri:match("^file:") and nvim_compat.uri_to_file_name(uri)
      lines = path and vim.fn.filereadable(path) == 1 and vim.fn.readfile(path) or false
      files[uri] = lines
    end
    return lines and lines[line + 1] or nil
  end
end

--- The UTF-8 length each byte from 128 up announces when it leads a
--- character, as Neovim's utf8len_tab has it: 1 for a continuation byte and
--- for 0xFE and 0xFF.
local LEAD_LENGTH = (function()
  local lengths = {} ---@type table<integer, integer>
  for byte = 128, 255 do
    lengths[byte] = 1
  end
  -- First byte, last byte, length.
  for _, leads in ipairs({
    { 0xC0, 0xDF, 2 },
    { 0xE0, 0xEF, 3 },
    { 0xF0, 0xF7, 4 },
    { 0xF8, 0xFB, 5 },
    { 0xFC, 0xFD, 6 },
  }) do
    for byte = leads[1], leads[2] do
      lengths[byte] = leads[3]
    end
  end
  return lengths
end)()

--- The byte length and UTF-16 length of the character starting with the
--- byte at `at` (1-based, 128 or more) of `text`. A lead byte its
--- continuation bytes do not follow is one byte and one unit, as Neovim
--- counts it; a code point past the Basic Multilingual Plane is two units.
---@param text string
---@param at integer
---@return integer bytes
---@return integer units
local function char_size(text, at)
  local lead = text:byte(at)
  local length = LEAD_LENGTH[lead]
  local code = lead % 2 ^ (7 - length)
  for i = at + 1, at + length - 1 do
    local byte = text:byte(i)
    if not byte or byte < 0x80 or byte > 0xBF then
      return 1, 1
    end
    code = code * 64 + byte - 0x80
  end
  return length, length > 1 and code > 0xFFFF and 2 or 1
end

--- How the columns of one line map between bytes and UTF-16 units. A line
--- of plain ASCII has no map: its columns are the same in both. Otherwise
--- one flat array, four integers for each character outside ASCII, in line
--- order: its start and end byte, then its start and end UTF-16 unit, all
--- 0-based columns. `bytes` and `units` are the line's two lengths.
---@class FortranStdioColumns
---@field bytes integer
---@field units integer
---@field [integer] integer

--- The offsets, within a character's four integers, of its byte and its
--- UTF-16 columns.
local BYTES, UNITS = 0, 2

--- The column map of `text`, nil when it is plain ASCII. One pass: the
--- ASCII runs between wide characters are skipped by one find each.
---@param text string
---@return FortranStdioColumns|nil
local function columns_of(text)
  local at = text:find("[\128-\255]")
  if not at then
    return nil
  end
  local map = { bytes = #text, units = 0 } ---@type FortranStdioColumns
  local count, shift = 0, 0
  while at do
    local bytes, units = char_size(text, at)
    local start = at - 1
    map[count + 1], map[count + 2] = start, start + bytes
    map[count + 3], map[count + 4] = start - shift, start - shift + units
    count, shift = count + 4, shift + bytes - units
    at = text:find("[\128-\255]", at + bytes)
  end
  map.units = #text - shift
  return map
end

--- Column `col` of the line `map` maps, converted from the unit `from` to
--- the unit `to` (BYTES or UNITS). As vim.str_utfindex and vim.str_byteindex
--- have it, a column inside a character becomes the character's end, and a
--- column past the line the line's end. A binary search for the last
--- character that starts before `col`: the line between it and `col` is
--- ASCII, one unit a byte.
---@param map FortranStdioColumns
---@param col integer
---@param from integer
---@param to integer
---@return integer
local function convert(map, col, from, to)
  local lo, hi = 0, #map / 4
  while lo < hi do
    local mid = math.ceil((lo + hi) / 2)
    if map[mid * 4 - 3 + from] < col then
      lo = mid
    else
      hi = mid - 1
    end
  end
  local result = col
  if lo > 0 then
    local base = lo * 4 - 3
    result = map[base + to + 1] + math.max(col - map[base + from + 1], 0)
  end
  return math.min(result, to == BYTES and map.bytes or map.units)
end

--- Column `col` of the line `text` recoded: from bytes to UTF-16 units when
--- `to_units`, else back. The single-position form of what the host does to
--- every Position, for the spec to hold against vim.str_utfindex.
---@param text string
---@param col integer
---@param to_units boolean
---@return integer
function M.recode_column(text, col, to_units)
  local map = columns_of(text)
  if not map then
    return col
  end
  return to_units and convert(map, col, BYTES, UNITS) or convert(map, col, UNITS, BYTES)
end

--- A reader of column maps, for one message: `columns(uri, line)` is the map
--- of line `line` (0-based) of the document, nil when the line is plain ASCII
--- or not there. Each line is read and mapped once per reader. Read again
--- for every Position, a 256 KB line was copied out of the buffer and scanned
--- once per inlay hint on it: 16.7 s for its 5698 hints.
---@alias FortranStdioColumnReader fun(uri: string, line: integer): FortranStdioColumns|nil

---@param read FortranStdioLines
---@return FortranStdioColumnReader
local function column_reader(read)
  local documents = {} ---@type table<string, table<integer, FortranStdioColumns|false>>
  return function(uri, line)
    local maps = documents[uri]
    if not maps then
      maps = {}
      documents[uri] = maps
    end
    local map = maps[line]
    if map == nil then
      local text = read(uri, line)
      map = text and columns_of(text) or false
      maps[line] = map
    end
    return map or nil
  end
end

--- Is `value` an LSP Position?
---@param value table
---@return boolean
local function is_position(value)
  return type(value.line) == "number" and type(value.character) == "number"
end

--- The document the Positions inside `value` belong to: its own `uri` (a
--- Location, a call hierarchy item, a diagnostic's related information), its
--- `textDocument.uri` (request params), else `uri`, the enclosing one.
---@param value table
---@param uri string|nil
---@return string|nil
local function document_of(value, uri)
  if type(value.uri) == "string" then
    return value.uri
  end
  local document = value.textDocument
  return type(document) == "table" and document.uri or uri
end

--- The document of the child `key` of a table about `own`: a URI key names
--- its own (WorkspaceEdit.changes), and an incoming call's `fromRanges` lie in
--- its caller, `caller`.
---@param key any
---@param own string|nil
---@param caller string|nil
---@return string|nil
local function child_document(key, own, caller)
  if type(key) ~= "string" then
    return own
  end
  -- The plain find first: most keys are field names, with no colon.
  if key:find(":", 1, true) and key:find("^%a[%w+.-]*:") then
    return key
  end
  return key == "fromRanges" and caller or own
end

--- Which way a Position is recoded: the unit its column is counted in, and
--- the unit it is to be counted in.
---@class FortranStdioDirection
---@field from integer BYTES or UNITS
---@field to integer

---@type FortranStdioDirection
local TO_EDITOR = { from = BYTES, to = UNITS }
---@type FortranStdioDirection
local FROM_EDITOR = { from = UNITS, to = BYTES }

--- A shallow copy of `value`, its metatable kept (vim.empty_dict()'s marks
--- an empty object).
---@param value table
---@return table
local function shallow_copy(value)
  local copy = {}
  for key, child in pairs(value) do
    copy[key] = child
  end
  return setmetatable(copy, getmetatable(value))
end

--- `position` of the document `uri` recoded: a copy, or `position` itself
--- when its line is plain ASCII or not there.
---@param position { line: integer, character: integer }
---@param uri string|nil
---@param columns FortranStdioColumnReader
---@param direction FortranStdioDirection
---@return { line: integer, character: integer }
local function recoded_position(position, uri, columns, direction)
  local map = uri and columns(uri, position.line)
  if not map then
    return position
  end
  local copy = shallow_copy(position)
  copy.character = convert(map, position.character, direction.from, direction.to)
  return copy
end

--- `value` with every Position inside it recoded between the providers'
--- byte columns and the editor's UTF-16 ones. Copy on write: `value` is left
--- as it is (a provider may hand out a table it keeps), and only the tables
--- on the path to a recoded Position are copied; one with none is returned
--- itself. Copying the whole of every answer took 375 ms for a publish of
--- 50k diagnostics on ASCII lines, where nothing changes.
---
--- `uri` is the document the message is about. A Position without a
--- document, or on a line that is not there, passes unchanged -- a completion
--- item sent back to be resolved comes back as the editor last saw it.
---@param value table
---@param uri string|nil
---@param columns FortranStdioColumnReader
---@param direction FortranStdioDirection
---@return table
local function recoded(value, uri, columns, direction)
  if is_position(value) then
    return recoded_position(value, uri, columns, direction)
  end
  local own = document_of(value, uri)
  local caller = type(value.from) == "table" and value.from.uri or nil
  local copy = nil ---@type table|nil
  for key, child in pairs(value) do
    if type(child) == "table" then
      local new = recoded(child, child_document(key, own, caller), columns, direction)
      if new ~= child then
        copy = copy or shallow_copy(value)
        copy[key] = new
      end
    end
  end
  return copy or value
end

--- Does the editor count columns in UTF-16? Yes unless its initialize
--- offers utf-8: an editor that offers nothing means UTF-16.
---@param params table initialize's params
---@return boolean
local function counts_utf16(params)
  local general = type(params.capabilities) == "table" and params.capabilities.general
  local offered = type(general) == "table" and general.positionEncodings
  return not (type(offered) == "table" and vim.tbl_contains(offered, "utf-8"))
end

-- ---------------------------------------------------------------------------
-- Framing
-- ---------------------------------------------------------------------------

--- Metatable marking a semantic-tokens answer `{ data = integer[] }`.
local TOKEN_ANSWER = {}

--- Mark `result`, a semantic-tokens answer, for M.encode's fast path.
---@param result { data: integer[] }
---@return { data: integer[] }
function M.token_answer(result)
  return setmetatable(result, TOKEN_ANSWER)
end

--- One JSON-RPC message as the bytes that go on the wire.
---
--- A marked token answer is written by table.concat: on a 20k-line file its
--- 90000 integers took vim.json.encode 20 ms and table.concat 3 ms, paid on
--- every edit. vim.json.encode stays the reference; the spec checks both
--- decode to the same message.
---@param message table
---@return string
function M.encode(message)
  local result = message.result
  local body ---@type string
  if getmetatable(result) == TOKEN_ANSWER then
    body = ('{"jsonrpc":"2.0","id":%s,"result":{"data":[%s]}}'):format(
      vim.json.encode(message.id),
      table.concat(result.data, ",")
    )
  else
    body = vim.json.encode(message)
  end
  return "Content-Length: " .. #body .. HEADER_END .. body
end

--- The JSON body `body` as a message, or nil when it is not one.
---@param body string
---@return table|nil
local function decode_body(body)
  local ok, message = pcall(vim.json.decode, body, { luanil = { object = true } })
  return ok and type(message) == "table" and message or nil
end

--- A decoder for one input stream.
---
--- The returned function takes the bytes as they arrive, in chunks of any
--- size, and returns the messages those bytes completed. A JSON `null` field
--- decodes to nil, which is what the providers were written against: Neovim's
--- client builds its params in Lua and leaves an absent field absent. A
--- `null` element of an array stays vim.NIL: as nil it would be a hole the
--- array's length and ipairs stop at, or silently drop at its end, so a
--- didChange of `[change, null]` would apply its first change.
---
--- Unread input is `data` from byte `pos` on, then the chunks in `parts`.
--- The chunks are joined only when a header is not yet found in `data` or a
--- body is complete, and consumed input is skipped by moving `pos`, so each
--- byte is copied a bounded number of times. Appending each chunk to one
--- string instead copied a multi-megabyte didOpen once per 64 KiB read.
---@return fun(chunk: string): table[]
function M.decoder()
  local data, pos = "", 1
  local parts, parts_size = {}, 0 ---@type string[], integer
  local length = nil ---@type integer|nil the body length of the header just read

  local function join()
    data = data:sub(pos) .. table.concat(parts)
    pos, parts, parts_size = 1, {}, 0
  end

  --- Read the next header from `data`; false when it is not all there yet.
  ---@return boolean
  local function read_header()
    local header_last = data:find(HEADER_END, pos, true)
    if not header_last and parts[1] then
      join()
      header_last = data:find(HEADER_END, pos, true)
    end
    if not header_last then
      return false
    end
    -- A header block that names no length frames nothing. Skipping it is the
    -- only way to reach the next message.
    length = tonumber(data:sub(pos, header_last):lower():match("content%-length:%s*(%d+)"))
    pos = header_last + #HEADER_END
    return true
  end

  return function(chunk)
    parts[#parts + 1] = chunk
    parts_size = parts_size + #chunk
    local messages = {} ---@type table[]
    while true do
      if not length then
        if not read_header() then
          break
        end
      elseif #data - pos + 1 + parts_size < length then
        break
      else
        if #data - pos + 1 < length then
          join()
        end
        messages[#messages + 1] = decode_body(data:sub(pos, pos + length - 1))
        pos, length = pos + length, nil
      end
    end
    return messages
  end
end

-- ---------------------------------------------------------------------------
-- The document mirror
-- ---------------------------------------------------------------------------

--- The lines of `text`, each without its CRLF's carriage return. A plain
--- find per line: vim.split's "\r?\n" pattern took 4x as long.
---@param text string
---@return string[]
local function split_lines(text)
  local lines, count, first = {}, 0, 1 ---@type string[], integer, integer
  while true do
    local newline = text:find("\n", first, true)
    if not newline then
      break
    end
    local last = newline - 1
    if last >= first and text:byte(last) == 13 then
      last = last - 1
    end
    count = count + 1
    lines[count] = text:sub(first, last)
    first = newline + 1
  end
  lines[count + 1] = text:sub(first)
  return lines
end

--- The mirror buffer of each open document, by URI.
---@type table<string, integer>
local mirrors = {}
lsp.declare_documents(mirrors)

-- A buffer holds a document as Neovim holds a file it read: a final newline
-- ends the last line rather than starting an empty one, and is recorded in
-- 'endofline' -- so a provider sees the lines it sees in-process. The
-- editor's Positions count that empty last line; `fit_end` and
-- `restore_end` lend it to the buffer around an edit that reaches it.

--- Replace the whole of buffer `bufnr` with `text`.
---@param bufnr integer
---@param text string
local function set_document(bufnr, text)
  local lines = split_lines(text)
  local eol = #lines > 1 and lines[#lines] == ""
  if eol then
    lines[#lines] = nil
  end
  vim.api.nvim_buf_set_lines(bufnr, 0, -1, false, lines)
  vim.bo[bufnr].endofline = eol
end

--- Give buffer `bufnr` the document's empty last line when `row`, the last
--- row an edit reaches, is that line.
---@param bufnr integer
---@param row integer 0-based
local function fit_end(bufnr, row)
  local count = vim.api.nvim_buf_line_count(bufnr)
  if row >= count and vim.bo[bufnr].endofline then
    vim.api.nvim_buf_set_lines(bufnr, count, count, false, { "" })
    vim.bo[bufnr].endofline = false
  end
end

--- Turn an empty last line of buffer `bufnr` (lent by `fit_end`, or left by
--- an edit that ended the document with a newline) back into 'endofline'.
---@param bufnr integer
local function restore_end(bufnr)
  if vim.bo[bufnr].endofline then
    return
  end
  local count = vim.api.nvim_buf_line_count(bufnr)
  if count > 1 and vim.api.nvim_buf_get_lines(bufnr, count - 1, count, true)[1] == "" then
    vim.api.nvim_buf_set_lines(bufnr, count - 1, count, true, {})
    vim.bo[bufnr].endofline = true
  end
end

--- Is `value` a non-negative integer, as a Position's fields are?
---@param value any
---@return boolean
local function is_index(value)
  return type(value) == "number" and value >= 0 and value % 1 == 0
end

--- Is `value` a Position a change can name?
---@param value any
---@return boolean
local function is_change_position(value)
  return type(value) == "table" and is_index(value.line) and is_index(value.character)
end

--- Can the mirror apply `change`: text, and either no range or one whose
--- start is not after its end? Checked for every change of a didChange before
--- any is applied, so a malformed one cannot leave the mirror half edited.
---@param change any
---@return boolean
local function is_valid_change(change)
  if type(change) ~= "table" or type(change.text) ~= "string" then
    return false
  end
  local range = change.range
  if type(range) ~= "table" then
    return range == nil
  end
  local start, finish = range.start, range["end"]
  return is_change_position(start)
    and is_change_position(finish)
    and (
      start.line < finish.line
      or start.line == finish.line and start.character <= finish.character
    )
end

--- The row and byte column of `position` in buffer `bufnr`, clamped as LSP
--- has it: a character past the end of its line is the end of the line, and
--- a line past the end of the document is the end of the document. Row
--- `count` is the document's empty last line ('endofline'), which `fit_end`
--- lends the buffer. Clamping keeps the order of two positions, so a valid
--- range stays one.
---@param bufnr integer
---@param position { line: integer, character: integer }
---@param utf16 boolean whether `character` counts UTF-16 units
---@return integer row
---@return integer col
---@return boolean past whether the line was past the end of the document
local function locate(bufnr, position, utf16)
  local count = vim.api.nvim_buf_line_count(bufnr)
  local last = vim.bo[bufnr].endofline and count or count - 1
  local row, character = position.line, position.character
  if row > last then
    row, character = last, math.huge
  end
  if row == count then
    return row, 0, character == math.huge
  end
  local text = vim.api.nvim_buf_get_lines(bufnr, row, row + 1, true)[1]
  if character == math.huge then
    return row, #text, true
  end
  local map = columns_of(text)
  if not map then
    return row, math.min(character, #text), false
  end
  -- A column inside a character, in either unit, is the character's end:
  -- splitting it would put invalid UTF-8 in the mirror.
  return row, convert(map, character, utf16 and UNITS or BYTES, BYTES), false
end

--- Apply one TextDocumentContentChangeEvent (is_valid_change) to buffer
--- `bufnr`: a range edit, or the whole document when it has no range.
--- Returns whether the range ran past the end of the document.
---@param bufnr integer
---@param change { range: table|nil, text: string }
---@param utf16 boolean whether the editor counts columns in UTF-16
---@return boolean past
local function apply_change(bufnr, change, utf16)
  local range = change.range
  if not range then
    set_document(bufnr, change.text)
    return false
  end
  -- The start is located first: lending the empty last line moves no row.
  local start_row, start_col = locate(bufnr, range.start, utf16)
  local end_row, end_col, past = locate(bufnr, range["end"], utf16)
  fit_end(bufnr, end_row)
  vim.api.nvim_buf_set_text(bufnr, start_row, start_col, end_row, end_col, split_lines(change.text))
  restore_end(bufnr)
  return past
end

--- Start mirroring a document the editor opened.
---
--- `nofile`: the buffer carries the document's path as its name and never
--- touches the file -- no read, no swap file, no "changed on disk" prompt.
--- The filetype is the editor's language id when that is a Fortran filetype
--- and stays empty otherwise, so the providers' own filetype gate goes on
--- deciding what is Fortran.
---@param document { uri: string, languageId: string, text: string }
local function open(document)
  local bufnr = nvim_compat.uri_to_buffer(document.uri)
  vim.bo[bufnr].buftype = "nofile"
  vim.fn.bufload(bufnr)
  vim.bo[bufnr].undolevels = -1
  if lsp.FILETYPES[document.languageId] then
    vim.bo[bufnr].filetype = document.languageId
  end
  set_document(bufnr, document.text)
  mirrors[document.uri] = bufnr
end

--- What each document notification does to the mirror, before the server
--- itself is told. `utf16`: whether the editor counts columns in UTF-16.
--- Returns false when the notification was refused, leaving the mirror as it
--- was, and what was wrong with it (refused or not) for the log.
---@type table<string, fun(params: table, utf16: boolean): boolean|nil, string|nil>
local document_events = {
  ["textDocument/didOpen"] = function(params)
    open(params.textDocument)
  end,

  -- In order: each change's range is in the text the previous one left. All
  -- are checked first, so a buggy client's message applies whole or not at
  -- all; a range past the end is clamped (locate) and applied.
  ["textDocument/didChange"] = function(params, utf16)
    local bufnr = mirrors[params.textDocument.uri]
    if not bufnr then
      return
    end
    local changes = params.contentChanges
    if type(changes) ~= "table" then
      return false, "no contentChanges"
    end
    for k, change in ipairs(changes) do
      if not is_valid_change(change) then
        return false, ("change %d is malformed; none applied"):format(k)
      end
    end
    local past = false
    for _, change in ipairs(changes) do
      past = apply_change(bufnr, change, utf16) or past
    end
    return true, past and "a range past the end of the document, clamped to it" or nil
  end,

  -- The providers invalidate on BufWritePost; see THE WRITE EVENT above.
  ["textDocument/didSave"] = function(params)
    local bufnr = mirrors[params.textDocument.uri]
    if bufnr then
      vim.api.nvim_exec_autocmds("BufWritePost", { buffer = bufnr, modeline = false })
    end
  end,

  -- Wiped, not hidden: BufWipeout is what empties the per-buffer caches.
  ["textDocument/didClose"] = function(params)
    local uri = params.textDocument.uri
    local bufnr = mirrors[uri]
    if bufnr then
      mirrors[uri] = nil
      vim.api.nvim_buf_delete(bufnr, { force = true })
    end
  end,
}

-- ---------------------------------------------------------------------------
-- The host
-- ---------------------------------------------------------------------------

--- The InternalError reply to request `id`. A request that fails outside its
--- handler's own trap must still be answered: the editor would wait out its
--- timeout, holding back the other server's answer to the same request.
---@param id integer|string
---@param err any
---@return table
local function internal_error(id, err)
  return { jsonrpc = "2.0", id = id, error = { code = INTERNAL_ERROR, message = tostring(err) } }
end

--- Host the server for one client.
---
--- Returns the function to hand each decoded message to. Everything the
--- server says goes to `send`, as a message table; `on_exit` is called once,
--- with the process's exit code, when the client says `exit`.
---@param send fun(message: table)
---@param on_exit fun(code: integer)
---@return fun(message: table)
function M.host(send, on_exit)
  local shutdown_requested = false
  -- Whether the editor counts in UTF-16 (it offered no utf-8): see POSITIONS.
  local recode = false
  --- The mirror's version of each open document.
  ---@type table<string, integer>
  local versions = {}
  -- One malformed notification is logged; a buggy client sends them on every
  -- keystroke, and the log would fill with the same line.
  local logged_malformed = false

  --- `value` as the editor counts columns: recoded (copy on write) when it
  --- counts in UTF-16, else `value` itself. `read` gives the lines its
  --- Positions are in.
  ---@param value any
  ---@param uri string|nil the document the message is about
  ---@param read FortranStdioLines
  ---@return any
  local function for_editor(value, uri, read)
    if not recode or type(value) ~= "table" then
      return value
    end
    return recoded(value, uri, column_reader(read), TO_EDITOR)
  end

  --- The lines a publishDiagnostics' Positions are in: those of the text
  --- the analysis read (lsp_diagnostics.source_lines), which the editor
  --- knows by the publish's version, not the mirror's newer text -- a
  --- didChange arriving while the analysis runs would shift its columns.
  ---@param params { uri: string, diagnostics: table[] }
  ---@return FortranStdioLines
  local function published_lines(params)
    local mirror = line_reader(mirrors, false)
    local lines = require("andrew.fortran.lsp_diagnostics").source_lines(params.diagnostics)
    if not lines then
      return mirror
    end
    return function(uri, line)
      if uri == params.uri then
        return lines[line + 1]
      end
      return mirror(uri, line)
    end
  end

  --- The provider's answer to `method` as it goes on the wire.
  ---@param method string
  ---@param result any
  ---@param uri string|nil the document the request is about
  ---@return any
  local function wire_result(method, result, uri)
    if method == "initialize" then
      result.capabilities.textDocumentSync.change = INCREMENTAL_SYNC
      if recode then
        result.capabilities.positionEncoding = "utf-16"
      end
      return result
    elseif not ENCODED_ANSWERS[method] then
      return for_editor(result, uri, line_reader(mirrors, CROSS_FILE[method] == true))
    end
    return result ~= nil and M.token_answer(result) or nil
  end

  local rpc = lsp.server({
    notification = function(method, params)
      if recode and method == "textDocument/publishDiagnostics" then
        params = for_editor(params, nil, published_lines(params))
      end
      send({ jsonrpc = "2.0", method = method, params = params })
    end,
  })

  ---@param id integer|string
  ---@param method string
  ---@param params table
  local function request(id, method, params)
    if method == "initialize" then
      local options = params.initializationOptions
      lsp.declare_fortls(type(options) == "table" and options.fortls == true)
      -- The naming convention the diagnostics check (lsp_diagnostics rule 6).
      require("andrew.fortran.lsp_diagnostics").configure(options)
      recode = counts_utf16(params)
      lsp.declare_encoding(recode and "utf-16" or "utf-8")
    elseif method == "shutdown" then
      shutdown_requested = true
    elseif recode then
      -- A request about a document the editor has not opened is answered
      -- nil, so its Positions pass unread; a call hierarchy item (incoming /
      -- outgoing calls) may lie in any file of the project.
      local read = line_reader(mirrors, params.item ~= nil)
      params = recoded(params, nil, column_reader(read), FROM_EDITOR)
    end
    local document = params.textDocument or params.item
    local uri = type(document) == "table" and document.uri or nil
    rpc.request(method, params, function(err, result)
      if err then
        return send({ jsonrpc = "2.0", id = id, error = err })
      end
      local ok, answer = pcall(wire_result, method, result, uri)
      if not ok then
        vim.notify(("fortran-extras: %s answer failed: %s"):format(method, answer))
        return send(internal_error(id, answer))
      end
      -- `result` must be on the wire even when there is none: vim.NIL is null.
      send({ jsonrpc = "2.0", id = id, result = answer == nil and vim.NIL or answer })
    end)
  end

  ---@param method string
  ---@param params table
  local function notify(method, params)
    if method == "exit" then
      rpc.notify(method)
      -- Scheduled like every reply, so a reply still queued (shutdown's, when
      -- both arrive in one read) is written before the process ends. The exit
      -- code is the protocol's: 0 only after a shutdown request.
      vim.schedule(function()
        on_exit(shutdown_requested and 0 or 1)
      end)
      return
    end
    local document = params.textDocument
    local track = document_events[method]
    if track then
      local applied, problem = track(params, recode)
      if problem and not logged_malformed then
        logged_malformed = true
        vim.notify(
          ("fortran-extras: %s of %s: %s (further ones are not logged)"):format(
            method,
            document.uri,
            problem
          )
        )
      end
      if applied == false then
        return -- the mirror is unchanged, and so is its version
      end
    end
    -- Recorded once the mirror holds the text it names.
    if method == "textDocument/didClose" then
      versions[document.uri] = nil
    elseif method == "textDocument/didSave" then
      document.version = versions[document.uri]
    elseif method == "textDocument/didOpen" or method == "textDocument/didChange" then
      versions[document.uri] = document.version
    end
    rpc.notify(method, params)
  end

  return function(message)
    local method = message.method
    if type(method) ~= "string" then
      -- A response. This server sends the client no requests.
      return
    end
    if message.id == nil then
      return notify(method, message.params or {})
    end
    local ok, err = pcall(request, message.id, method, message.params or {})
    if not ok then
      send(internal_error(message.id, err))
      -- Still a failure for the caller to report.
      error(err, 0)
    end
  end
end

-- ---------------------------------------------------------------------------
-- The process
-- ---------------------------------------------------------------------------

--- Serve one client on stdin and stdout until it says `exit` or closes stdin.
--- Does not return.
function M.serve()
  -- stdout is the wire and stderr the editor's log, which it reads by the
  -- line. Neovim's own vim.notify writes its message unterminated.
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.notify = function(msg)
    io.stderr:write(tostring(msg), "\n")
  end

  local exit_code ---@type integer|nil
  local channel = 0

  --- A message the encoder refuses must not leave its request unanswered:
  --- the editor would wait out its timeout, holding back the other server's
  --- answer to the same request.
  ---@param message table
  local function send(message)
    local ok, frame = pcall(M.encode, message)
    if not ok then
      vim.notify(("fortran-extras: unencodable %s: %s"):format(message.method or "reply", frame))
      if message.method ~= nil or message.id == nil then
        return
      end
      frame = M.encode(internal_error(message.id, frame))
    end
    vim.fn.chansend(channel, frame)
  end

  local decode = M.decoder()
  local receive = M.host(send, function(code)
    exit_code = code
  end)

  channel = vim.fn.stdioopen({
    ---@param data string[]
    on_stdin = function(_, data)
      -- |channel-lines|: a lone empty string is the end of input. The editor
      -- is gone without saying `exit`.
      if #data == 1 and data[1] == "" then
        exit_code = exit_code or 1
        return
      end
      for _, message in ipairs(decode(table.concat(data, "\n"))) do
        local ok, err = pcall(receive, message)
        if not ok then
          vim.notify(("fortran-extras: %s failed: %s"):format(tostring(message.method), err))
        end
      end
    end,
  })

  -- `nvim -l` ends with its script, so the script is what waits. vim.wait
  -- runs the event loop: input, scheduled replies and the scanner's rg
  -- processes are all handled inside it, as they arrive.
  while exit_code == nil do
    vim.wait(60000, function()
      return exit_code ~= nil
    end, 60000)
  end
  os.exit(exit_code)
end

return M
