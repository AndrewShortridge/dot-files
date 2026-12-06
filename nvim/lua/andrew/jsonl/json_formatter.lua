-- =============================================================================
-- JSON formatter: one JSON value as indented lines, and a line as its spans
-- =============================================================================
-- Two operations. `format` gives the lines of one value, trimmed where it is
-- long; `spans` classifies one line `format` produced into spans, the parts
-- of it worth colouring, each a start column, an end column and a kind.
-- The kinds are a closed list, `TOKEN_KINDS`: key, string, number, literal
-- and trimmed.
-- Columns are byte offsets counted from 0, the end exclusive, which is what
-- Neovim's highlight calls take. `spans` works from the line's text alone and
-- relies on the shapes `format` produces; it is not a JSON tokeniser. A line
-- of any other shape never makes `spans` raise: its spans are still ones a
-- caller can apply as they are, each inside the line, not empty and after
-- the one before, though which they are is not promised. A bare word where
-- a value goes gets a span only when it is one JSON can write there, a
-- number or exactly `true`, `false` or `null`, so a line such as
-- `hello world` has none.
--
-- `format` re-indents JSON TEXT. The value is never decoded, so what is
-- shown is what the file holds byte for byte: the keys in their order,
-- `1.2e-3` and a 20-digit integer as written. (Decoding into a Lua table
-- loses the order of the keys and rounds large integers; `jq` keeps the
-- order but rewrites numbers.)
--
-- Trimming is one rule for every value, with no size at which the output
-- starts behaving differently: an array shows its first `array_items` items,
-- a string its first `string_characters` characters, and a marker says how
-- much was left out. A marker starts with `…` and is not JSON; that is the
-- point of it.
--
--     "history": [
--       { ... },
--       … 9,979 more items
--     ],
--     "text": "the first 2,000 characters",  … 37,907 more characters
--
-- NO EDITOR CALLS, and no `vim` at all: the record preview loads this file by
-- path inside a worker thread, which has its own Lua state. Keep it to the Lua
-- standard library.
--
-- The text `format` is given is expected to be valid JSON; the caller checks.
-- Text that is not comes out re-indented as far as it can be read and never
-- raises. No line returned holds a line break, so the lines can be buffer
-- lines directly.
-- Pinned by tests/jsonl_json_formatter_spec.lua.

local M = {}

---@class JsonTrimLimits
---@field array_items integer items of an array shown before the rest is left out
---@field string_characters integer characters of a string shown before the rest is left out

---@alias JsonTokenKind "key"|"string"|"number"|"literal"|"trimmed"

---@class JsonSpan a part of one line worth colouring: a start column, an end column and a kind
---@field start_column integer first byte, counted from 0
---@field end_column integer byte after the last, counted from 0
---@field kind JsonTokenKind

---@type JsonTrimLimits
M.DEFAULT_LIMITS = { array_items = 20, string_characters = 2000 }

--- Every kind a span can have, each once. The list is closed: `spans`
--- returns no span of a kind not in it, so a caller mapping kinds to colours
--- can check against it that none goes uncoloured. Punctuation and
--- whitespace have no kind.
---@type JsonTokenKind[]
M.TOKEN_KINDS = { "key", "string", "number", "literal", "trimmed" }

local INDENT_UNIT = "  "
--- What every marker starts with. A formatted line holds it outside a string
--- only where something was left out.
local TRIM_MARK = "…"
--- Where the second of two markers on a line starts: two spaces after the
--- first, then its `…`. Only a line whose key and string value were both cut
--- has two, the key's first.
local NEXT_MARKER = INDENT_UNIT .. TRIM_MARK

local QUOTE, COMMA, COLON, BACKSLASH = 34, 44, 58, 92
local OPEN_ARRAY, CLOSE_ARRAY, OPEN_OBJECT, CLOSE_OBJECT = 91, 93, 123, 125
local LOWERCASE_U = 117
--- The three words JSON writes as they are, each anchored to where a word
--- starts.
local LITERAL_PATTERNS = { "^true", "^false", "^null" }

--- Every byte that ends a scalar or changes the structure.
local STRUCTURAL_PATTERN = '[%[%]{},:"]'
--- A surrogate pair written as two `\u` escapes, a high surrogate directly
--- followed by a low one, the hexadecimal digits in either case.
local SURROGATE_PAIR_PATTERN = "^\\u[dD][89abAB]%x%x\\u[dD][c-fC-F]%x%x"

---@type table<integer, string>
local indent_of_depth = {}

---@param depth integer
---@return string
local function indent(depth)
  local text = indent_of_depth[depth]
  if not text then
    text = INDENT_UNIT:rep(depth)
    indent_of_depth[depth] = text
  end
  return text
end

--- Where the string opened at `open_at` closes. The end of the text when it
--- never does.
---@param text string
---@param open_at integer index of the opening quote
---@return integer close_at index of the closing quote
local function string_end(text, open_at)
  local position = open_at + 1
  while true do
    local hit = text:find('["\\]', position)
    if not hit then
      return #text
    end
    if text:byte(hit) ~= BACKSLASH then
      return hit
    end
    -- The byte after a backslash is part of the escape, a quote included.
    position = hit + 2
  end
end

--- The last byte of a string's content to keep so that at least
--- `character_limit` characters are shown, or nil when it has no more than
--- that. An escape is counted as the characters it is written with (`\n` is
--- two) and is never split, and neither is a multi-byte character. A
--- surrogate pair written as two `\u` escapes is one escape of twelve
--- characters, so it is never split either.
---@param text string
---@param first integer first byte of the content, after the opening quote
---@param last integer last byte of the content, before the closing quote
---@param character_limit integer
---@return integer? last_kept_byte
local function last_kept_byte(text, first, last, character_limit)
  local position, characters = first, 0
  while position <= last do
    if characters >= character_limit then
      return position - 1
    end
    local byte = text:byte(position)
    local width
    if byte == BACKSLASH then
      if text:byte(position + 1) ~= LOWERCASE_U then
        width = 2
      elseif text:find(SURROGATE_PAIR_PATTERN, position) then
        width = 12
      else
        width = 6
      end
      characters = characters + width
    else
      width = byte < 0xC0 and 1 or byte < 0xE0 and 2 or byte < 0xF0 and 3 or 4
      characters = characters + 1
    end
    position = position + width
  end
  return nil
end

--- Characters in a byte range of UTF-8 text.
---@param text string
---@param first integer
---@param last integer
---@return integer
local function character_count(text, first, last)
  local piece = text:sub(first, last)
  local _, continuation_bytes = piece:gsub("[\128-\191]", "")
  return #piece - continuation_bytes
end

--- `37907` as `37,907`.
---@param count integer
---@return string
local function with_thousands(count)
  local digits = tostring(count)
  local grouped = digits:reverse():gsub("(%d%d%d)", "%1,"):reverse()
  return (grouped:gsub("^,", ""))
end

--- The marker for `count` items or characters left out, in the singular
--- for exactly one: `… 1 more item`, `… 37,907 more characters`.
---@param count integer
---@param unit "item"|"character"
---@return string
local function marker_for(count, unit)
  return ("%s %s more %s%s"):format(TRIM_MARK, with_thousands(count), unit, count == 1 and "" or "s")
end

--- Pass over the rest of an array without keeping any of it.
---@param text string
---@param from integer first byte after the comma that follows the last item shown
---@return integer skipped_items
---@return integer close_at index of the array's closing bracket; past the end of the text when it has none
local function skip_items(text, from)
  local position, nesting, skipped_items = from, 0, 1
  while true do
    local at = text:find(STRUCTURAL_PATTERN, position)
    if not at then
      return skipped_items, #text + 1
    end
    local byte = text:byte(at)
    position = at + 1
    if byte == QUOTE then
      position = string_end(text, at) + 1
    elseif byte == OPEN_ARRAY or byte == OPEN_OBJECT then
      nesting = nesting + 1
    elseif byte == CLOSE_ARRAY or byte == CLOSE_OBJECT then
      if nesting == 0 then
        return skipped_items, at
      end
      nesting = nesting - 1
    elseif byte == COMMA and nesting == 0 then
      skipped_items = skipped_items + 1
    end
  end
end

--- One JSON value as indented lines.
---@param text string the value as JSON text
---@param limits JsonTrimLimits? nil shows everything
---@return string[] lines none for text that is blank
---@return integer trimmed_places how many arrays and strings were cut short
function M.format(text, limits)
  if not text:find("%S") then
    return {}, 0
  end

  ---@type string[]
  local lines = {}
  ---@type string[]
  local pieces = {}
  local depth = 0
  --- Per depth: how many items of the array open there are shown so far;
  --- false for an object.
  ---@type table<integer, integer|false>
  local shown_items = {}
  --- The markers of the strings cut on the current line, a cut key's before
  --- its value's, each after two spaces; they go at the end of the line, after
  --- its comma if it gets one.
  ---@type string?
  local line_marker = nil
  local trimmed_places = 0

  local function end_line()
    if line_marker then
      pieces[#pieces + 1] = line_marker
      line_marker = nil
    end
    local line = table.concat(pieces)
    -- Only text that is not valid JSON has a line break here, inside a string
    -- or between the bytes of a word; each piece of it becomes a line. Two
    -- plain finds cost nothing on valid JSON; a pattern find would.
    if line:find("\n", 1, true) or line:find("\r", 1, true) then
      for part in (line:gsub("\r\n?", "\n") .. "\n"):gmatch("([^\n]*)\n") do
        lines[#lines + 1] = part
      end
    else
      lines[#lines + 1] = line
    end
    pieces = { indent(depth) }
  end

  local position, length = 1, #text
  while position <= length do
    local at = text:find(STRUCTURAL_PATTERN, position)
    -- A number, true, false or null sits between two structural bytes.
    local scalar = text:sub(position, (at or length + 1) - 1):match("^%s*(.-)%s*$")
    if scalar ~= "" then
      pieces[#pieces + 1] = scalar
    end
    if not at then
      break
    end

    local byte = text:byte(at)
    position = at + 1
    if byte == QUOTE then
      local close_at = string_end(text, at)
      local kept_until = limits and last_kept_byte(text, at + 1, close_at - 1, limits.string_characters)
      if kept_until then
        pieces[#pieces + 1] = text:sub(at, kept_until) .. '"'
        local left_out = character_count(text, kept_until + 1, close_at - 1)
        line_marker = (line_marker or "") .. INDENT_UNIT .. marker_for(left_out, "character")
        trimmed_places = trimmed_places + 1
      else
        pieces[#pieces + 1] = text:sub(at, close_at)
      end
      position = close_at + 1
    elseif byte == OPEN_ARRAY or byte == OPEN_OBJECT then
      local closer = byte == OPEN_ARRAY and CLOSE_ARRAY or CLOSE_OBJECT
      local next_at = text:find("%S", at + 1)
      if next_at and text:byte(next_at) == closer then
        -- An empty array or object stays on one line.
        pieces[#pieces + 1] = string.char(byte, closer)
        position = next_at + 1
      else
        pieces[#pieces + 1] = string.char(byte)
        depth = depth + 1
        shown_items[depth] = byte == OPEN_ARRAY and 1
        end_line()
      end
    elseif byte == CLOSE_ARRAY or byte == CLOSE_OBJECT then
      if depth > 0 then
        shown_items[depth] = nil
        depth = depth - 1
      end
      end_line()
      pieces[#pieces + 1] = string.char(byte)
    elseif byte == COMMA then
      pieces[#pieces + 1] = ","
      local items = shown_items[depth]
      if limits and items and items >= limits.array_items then
        end_line()
        local skipped_items, close_at = skip_items(text, position)
        pieces[#pieces + 1] = marker_for(skipped_items, "item")
        trimmed_places = trimmed_places + 1
        -- The closing bracket is handled by the next round of the loop.
        position = close_at
      else
        if items then
          shown_items[depth] = items + 1
        end
        end_line()
      end
    else
      pieces[#pieces + 1] = ": "
    end
  end
  end_line()
  -- end_line() started a line that nothing was put on.
  return lines, trimmed_places
end

--- The kind of the word from `first` to `last` of a line: number when it is
--- a number as JSON writes one (an optional minus, digits, an optional
--- fraction, an optional exponent), literal when it is exactly `true`,
--- `false` or `null`, nil for any other word. Every check is a find anchored
--- in the line itself, so no piece of the line is copied, however long the
--- word.
---@param line string
---@param first integer first byte of the word
---@param last integer last byte of the word
---@return JsonTokenKind? kind
local function word_kind(line, first, last)
  local _, number_last = line:find("^%-?%d+", first)
  if number_last then
    local _, fraction_last = line:find("^%.%d+", number_last + 1)
    number_last = fraction_last or number_last
    local _, exponent_last = line:find("^[eE][+-]?%d+", number_last + 1)
    number_last = exponent_last or number_last
    return number_last == last and "number" or nil
  end
  for _, literal_pattern in ipairs(LITERAL_PATTERNS) do
    local _, literal_last = line:find(literal_pattern, first)
    if literal_last == last then
      return "literal"
    end
  end
  return nil
end

--- The spans of one line `format` produced, the parts of it worth colouring,
--- in the order they occur on the line. Works on the line alone, so only the
--- lines on screen ever need it. Any other line, of whatever shape, gets
--- spans that are each inside it, not empty, of a listed kind and after the
--- one before; classifying it never raises, and a word on it that is not a
--- number, `true`, `false` or `null` gets no span.
---@param line string a line as `format` returns it, or any other text
---@return JsonSpan[] spans in the order they occur on the line
function M.spans(line)
  ---@type JsonSpan[]
  local spans = {}
  local position = line:find("%S")
  if not position then
    return spans
  end

  ---@param first integer
  ---@param last integer
  ---@param kind JsonTokenKind
  local function add(first, last, kind)
    spans[#spans + 1] = { start_column = first - 1, end_column = last, kind = kind }
  end

  -- A marker on a line of its own: the rest of an array.
  if line:sub(position, position + #TRIM_MARK - 1) == TRIM_MARK then
    add(position, #line, "trimmed")
    return spans
  end

  if line:byte(position) == QUOTE then
    local close_at = string_end(line, position)
    if line:byte(close_at + 1) == COLON then
      add(position, close_at, "key")
      position = line:find("%S", close_at + 2)
      if not position then
        return spans
      end
    end
  end

  -- What follows the key, or starts the line, is a value: a string, or a
  -- word up to a comma or a space, which is a span only when it is a number
  -- or a literal (`word_kind`). A comma there is the line's punctuation, as
  -- a bracket or a brace is, and opens no span: taken for a word, it would
  -- give a span that ends where it starts.
  local byte = line:byte(position)
  local value_end = position
  if byte == QUOTE then
    value_end = string_end(line, position)
    add(position, value_end, "string")
  elseif
    byte ~= COMMA
    and byte ~= OPEN_ARRAY
    and byte ~= CLOSE_ARRAY
    and byte ~= OPEN_OBJECT
    and byte ~= CLOSE_OBJECT
  then
    value_end = (line:find("[,%s]", position) or #line + 1) - 1
    local kind = word_kind(line, position, value_end)
    if kind then
      add(position, value_end, kind)
    end
  end

  -- The markers after a value, one span each: the rest of a cut key, of a
  -- cut string, or of both, the key's first. Each ends before the two spaces
  -- that start the next, the last at the end of the line.
  local marker_at = line:find(TRIM_MARK, value_end + 1, true)
  while marker_at do
    local next_marker_at = line:find(NEXT_MARKER, marker_at + #TRIM_MARK, true)
    add(marker_at, next_marker_at and next_marker_at - 1 or #line, "trimmed")
    marker_at = next_marker_at and next_marker_at + #INDENT_UNIT
  end
  return spans
end

return M
