-- =============================================================================
-- Transcript format: whether a JSONL file is a session transcript
-- =============================================================================
-- This module owns everything this config knows about the agent harness's
-- transcript format: nothing outside it knows what a session header looks
-- like, so its one reason to change is the harness changing that format. It
-- is how ADR 0001 (docs/adr/0001) lets this config know a format it does not
-- control: confined to one place, behind a check of the version a file
-- declares. The vocabulary (record, session transcript, transcript format)
-- is CONTEXT.md's; a session header is what the rule below defines, and a
-- title record is the record the harness may write before it.
--
-- `recognise` takes the text of a file's first two records, nil for a record
-- the file lacks, and gives one of three answers, the closed list of names
-- `ANSWER_KINDS`: `recognised`, a session transcript in the format version
-- this config understands; `unsupported_version`, a session transcript of an
-- unsupported version; and `not_a_session_transcript`, not a session
-- transcript. The rule, in one sentence: a record among the first two that
-- is a JSON object whose `type` is the text `session` is a session header,
-- and the file is recognised when its version is `SUPPORTED_VERSION`. Only
-- those two records are ever examined: it reads no file and looks for no
-- record inside a text it is given, so a session header after the second
-- record never counts. It never raises, whatever it is given, and an answer
-- holds nothing of the session header but the version an
-- `unsupported_version` answer carries.
--
-- Decisions the rule leaves open, settled here:
-- - The first session header decides. When both records are session headers,
--   the second is only the record after the first, so a file that opens by
--   declaring a version this config does not understand is left alone.
-- - A session header in the second record counts whatever the first record
--   is: a title record, an object of any other type or of none, text that is
--   not valid JSON, a JSON value that is not an object, or blank text. The
--   harness started writing a title record before the header at some point,
--   and what it writes there may change again.
-- - A header is judged by its decoded value, not its spelling: a version
--   written with a fraction of zero or an exponent is the number it equals,
--   and a version written as text is never `SUPPORTED_VERSION`, even the
--   text of that number.
-- - The version an `unsupported_version` answer carries is the one its
--   header declares when that is a number or text. A version that is neither
--   (null, which the decoder gives as `vim.NIL`, true, false, a list or an
--   object) is reported as "none", as a header with no version is.
--
-- It makes no editor calls and requires no other module of this config,
-- because it is to be loaded by path inside worker threads (PRDs 08 and 13),
-- which have a Lua state of their own and no editor to call. It may use the
-- JSON decoder and encoder, the only parts of `vim` it uses, which a worker
-- thread has too (`:help lua-loop-threading`).
--
-- Each of the two records is decoded whole, with no limit on its size, so
-- what recognising costs grows with the records. Measured by hand on an AMD
-- Ryzen 7 4800H with NVIM v0.13.0-dev-2122+g4ef4bed584 (LuaJIT
-- 2.1.1794386141), the median of 21 runs of `vim.uv.hrtime` around
-- `recognise`: a 4 MiB record of one long string takes 9.5 ms, whether it is
-- the only record, comes before a session header of the supported version or
-- is itself such a header with one long field; a 5.3 MB record made of
-- 200,000 small objects takes 45 ms; a session header of the supported
-- version of real size takes under a microsecond. In a real transcript the
-- first two records are small: a title record is 256 bytes and the session
-- headers surveyed are 127 to 1,255 bytes. Records of megabytes come from
-- other JSONL files, so whoever calls `recognise` on the main thread pays
-- that cost for them.
-- Pinned by tests/jsonl_transcript_format_spec.lua.

local M = {}

---@alias TranscriptFormatAnswerKind "recognised"|"unsupported_version"|"not_a_session_transcript"

---@class TranscriptFormatAnswer which of the three answers `recognise` gave
---@field kind TranscriptFormatAnswerKind
---@field version (number|string)? the version an unsupported session header declares, or "none"

---@class TranscriptSessionHeader a decoded session header
---@field type "session"
---@field version any the version it declares, whatever JSON value that is

---@alias TranscriptContributionKind "turn_start"|"response_part"|"step_result"|"compaction"|"session_facts"|"unrecognised"

---@alias TranscriptPieceKind "text"|"image"|"thought"|"tool_call"

---@alias TranscriptPiece TranscriptTextPiece|TranscriptImagePiece|TranscriptThoughtPiece|TranscriptToolCallPiece

---@class TranscriptTextPiece text, in a prompt, a response or a step's result
---@field kind "text"
---@field text string

---@class TranscriptImagePiece an image, reported and never shown
---@field kind "image"
---@field media_type string
---@field size_in_bytes number? absent when the record does not give it

---@class TranscriptThoughtPiece a step of a response: a thought
---@field kind "thought"
---@field text string

---@class TranscriptToolCallPiece a step of a response: a tool call
---@field kind "tool_call"
---@field id string
---@field tool string
---@field label string? absent when the call has none
---@field arguments TranscriptArgument[]

---@class TranscriptArgument one named argument of a tool call
---@field name string
---@field text string? a string value, as it is
---@field json string? any other value, as JSON text

---@class TranscriptTurnStart the start of a turn: its prompt
---@field kind "turn_start"
---@field author "user"|"agent" who wrote the prompt
---@field time number? milliseconds since the Unix epoch, absent when the record gives none
---@field pieces (TranscriptTextPiece|TranscriptImagePiece)[]

---@class TranscriptResponsePart a part of a response: its text and steps, in order
---@field kind "response_part"
---@field pieces (TranscriptTextPiece|TranscriptThoughtPiece|TranscriptToolCallPiece)[]

---@class TranscriptStepResult the result of a step
---@field kind "step_result"
---@field step_id string the id of the step it answers
---@field has_failed boolean
---@field pieces (TranscriptTextPiece|TranscriptImagePiece)[]

---@class TranscriptCompaction a compaction
---@field kind "compaction"
---@field summary string

---@class TranscriptSessionFacts facts about the session, each absent when the record does not state it
---@field kind "session_facts"
---@field title string?
---@field start_time number? in the unit of a prompt's time
---@field working_directory string?
---@field started_by string? the session that started this one

---@class TranscriptUnrecognised a record this module does not interpret, named
---@field kind "unrecognised"
---@field name string

--- What one record adds to the conversation, told apart by its `kind`.
---@alias TranscriptContribution TranscriptTurnStart|TranscriptResponsePart|TranscriptStepResult|TranscriptCompaction|TranscriptSessionFacts|TranscriptUnrecognised

--- The one version of the transcript format this config understands, written
--- only here: `recognise` compares a session header's version with it. When
--- the harness starts writing another version, do not just change this
--- number: until this config has a reader for the new version, a file of it
--- stays a session transcript of an unsupported version and gets the record
--- preview, as ADR 0001 decided that a new format version needs a new
--- reader, not a change to the view. Write that reader first, then decide
--- what this constant becomes. Where a version 4 would live, inside this
--- module or beside it, is deliberately left undecided until there is one.
M.SUPPORTED_VERSION = 3

--- The name of every answer `recognise` gives, each once. The list is
--- closed: every answer's `kind` is one of these names, and the name alone
--- says which answer it is, so a caller branches on an answer without
--- looking for a version and can check against this list that it handles
--- every name.
---@type TranscriptFormatAnswerKind[]
M.ANSWER_KINDS = { "recognised", "unsupported_version", "not_a_session_transcript" }

--- The kind of every contribution `contribution_of` gives, each once. The
--- list is closed, as `ANSWER_KINDS` is: a contribution's `kind` is one of
--- these names, and the name says which other fields it has.
---@type TranscriptContributionKind[]
M.CONTRIBUTION_KINDS =
  { "turn_start", "response_part", "step_result", "compaction", "session_facts", "unrecognised" }

--- The kind of every piece a contribution holds, each once, a closed list too.
---@type TranscriptPieceKind[]
M.PIECE_KINDS = { "text", "image", "thought", "tool_call" }

--- The type a decoded record names: its `type` when it is an object whose
--- `type` is text, else nil.
---@param record any
---@return string?
local function type_named_by(record)
  if type(record) ~= "table" then
    return nil
  end
  ---@cast record table<string, any>
  local record_type = record.type
  if type(record_type) ~= "string" then
    return nil
  end
  return record_type
end

--- The decoded record when a record's text is a session header, else nil. The
--- decoder raises on text that is not JSON, so it runs under `pcall`, and with
--- no second argument: an explicit nil raises too.
---@param record_text string?
---@return TranscriptSessionHeader?
local function session_header_in(record_text)
  if type(record_text) ~= "string" then
    return nil
  end
  local is_decoded, record = pcall(vim.json.decode, record_text)
  if is_decoded and type_named_by(record) == "session" then
    return record
  end
  return nil
end

--- Recognise a file by the text of its first two records: the first of them
--- that is a session header decides.
---@param first_record_text string? the text of the file's first record, nil when it has none
---@param second_record_text string? the text of its second record, nil when it has none
---@return TranscriptFormatAnswer
function M.recognise(first_record_text, second_record_text)
  local header = session_header_in(first_record_text) or session_header_in(second_record_text)
  if not header then
    return { kind = "not_a_session_transcript" }
  end
  if header.version == M.SUPPORTED_VERSION then
    return { kind = "recognised" }
  end
  local version = header.version
  local is_declared = type(version) == "number" or type(version) == "string"
  return { kind = "unsupported_version", version = is_declared and version or "none" }
end

--- Whether text is blank: empty, or made only of spaces, tabs, line feeds
--- and carriage returns. Only those four count: `%s` would also take a
--- vertical tab and a form feed, and depends on the locale, and a no-break
--- space or any other invisible character outside ASCII is text to show; a
--- rule for those would need a Unicode table this module does not own.
---@param text string
---@return boolean
local function is_blank(text)
  return not text:find("[^ \t\n\r]")
end

--- The text piece one piece of a message's content is, nil when it is not
--- a text piece.
---@param piece table<string, any>
---@return TranscriptTextPiece?
local function text_piece_of(piece)
  if piece.type == "text" and type(piece.text) == "string" then
    return { kind = "text", text = piece.text }
  end
  return nil
end

--- The pieces a message's content holds, in order: what `piece_of` makes
--- of each object of a content list, nil for no piece.
---@param piece_of fun(piece: table<string, any>): TranscriptPiece?
---@param content any
---@return TranscriptPiece[]
local function pieces_made_by(piece_of, content)
  ---@type TranscriptPiece[]
  local pieces = {}
  if type(content) ~= "table" then
    return pieces
  end
  ---@cast content any[]
  for _, piece in ipairs(content) do
    if type(piece) == "table" then
      pieces[#pieces + 1] = piece_of(piece)
    end
  end
  return pieces
end

--- The number of bytes base64 text decodes to, 3n/4 - p for n characters
--- ending in p padding characters, worked out without decoding it; nil when
--- the text is not base64: empty, of a length that is not a multiple of four,
--- or holding a character outside the alphabet, or padding anywhere but in
--- its last two characters.
---@param data string
---@return number?
local function size_of_base64(data)
  if #data == 0 or #data % 4 ~= 0 then
    return nil
  end
  -- The alphabet is written out, as `%w` depends on the locale. Finding
  -- where it ends, then matching the padding from there, took about 13 ms on
  -- a 4 MiB image whether or not its last character was out of place, where
  -- one match of "^[A-Za-z0-9+/]*=?=?$" took 54 ms on the second, as it
  -- backtracks.
  local end_of_alphabet = data:match("^[A-Za-z0-9+/]*()")
  local padding = data:match("^=?=?$", end_of_alphabet)
  if not padding then
    return nil
  end
  return #data * 3 / 4 - #padding
end

--- The image piece one piece of a message's content is, nil when it is not
--- an image whose media type and data are text: its media type as written
--- and, when its data is base64 text, the number of bytes that decodes to.
--- Data that is not, as when the harness keeps the image in a store of its
--- own and writes a reference in its place, gives no size: the record's text
--- is all that is read. Never the data itself, nor the level of detail some
--- images state.
---@param piece table<string, any>
---@return TranscriptImagePiece?
local function image_piece_of(piece)
  local data = piece.data
  if piece.type ~= "image" or type(piece.mimeType) ~= "string" or type(data) ~= "string" then
    return nil
  end
  return { kind = "image", media_type = piece.mimeType, size_in_bytes = size_of_base64(data) }
end

--- The piece of a step's result or of a prompt one piece of a tool's or a
--- prompt's content is: a text piece or an image piece, nil when it is
--- neither.
---@param piece table<string, any>
---@return (TranscriptTextPiece|TranscriptImagePiece)?
local function result_piece_of(piece)
  return text_piece_of(piece) or image_piece_of(piece)
end

--- The pieces of a step's result or of a prompt a tool's or a prompt's
--- content holds, in order: a text piece for each text piece and an image
--- piece for each image.
---@param content any
---@return (TranscriptTextPiece|TranscriptImagePiece)[]
local function result_pieces_of(content)
  return pieces_made_by(result_piece_of, content)
end

--- The thought one piece of an assistant's content is, nil when it is not a
--- piece of thinking or its text is blank: the model's thinking was kept
--- from the harness and only its signature was stored, and an empty step
--- would show for it. Its text alone, never its signature or how long it
--- took, and a piece of thinking marked as narration is a thought too.
---@param piece table<string, any>
---@return TranscriptThoughtPiece?
local function thought_of(piece)
  if
    piece.type == "thinking"
    and type(piece.thinking) == "string"
    and not is_blank(piece.thinking)
  then
    return { kind = "thought", text = piece.thinking }
  end
  return nil
end

--- The argument one named value of a tool call is: a text value carried as
--- text, exactly as the record has it, and any other value carried as JSON
--- text, encoded again from the decoded value on one line, with the keys of
--- every object inside it sorted so that the same value is the same text in
--- every Lua state; nil for a value the encoder refuses, a number the
--- decoder read as infinite or not a number. The encoder raises on those,
--- so it runs under `pcall`.
---@param name string
---@param value any
---@return TranscriptArgument?
local function argument_of(name, value)
  if type(value) == "string" then
    return { name = name, text = value }
  end
  local is_encoded, json = pcall(vim.json.encode, value, { sort_keys = true })
  if not is_encoded then
    return nil
  end
  return { name = name, json = json }
end

--- Whether one argument comes before another in a tool call's list: by the
--- bytes of their names, which Lua's `<` compares whatever the locale.
---@param first TranscriptArgument
---@param second TranscriptArgument
---@return boolean
local function is_named_before(first, second)
  return first.name < second.name
end

--- The arguments of a tool call: one for each of its named values, as
--- `argument_of` carries it. An empty text is kept, since an argument is not
--- a piece, and text that reads as another JSON value stays text. They are
--- in alphabetical order of name, text and JSON arguments together: the
--- decoder keeps no order of the record's, and the same tool should always
--- look the same. A value that is text equal to the call's label, byte for
--- byte, is left out, whatever its name, since the contribution carries the
--- label once: the harness has stored it under several names already, so
--- the rule is by value and no list of names can fall behind.
---@param arguments any
---@param label string? the call's label, nil when it has none
---@return TranscriptArgument[]
local function arguments_of(arguments, label)
  ---@type TranscriptArgument[]
  local carried = {}
  if type(arguments) ~= "table" then
    return carried
  end
  ---@cast arguments table<any, any>
  for name, value in pairs(arguments) do
    if type(name) == "string" and value ~= label then
      carried[#carried + 1] = argument_of(name, value)
    end
  end
  table.sort(carried, is_named_before)
  return carried
end

--- The names of the argument the harness asks every tool to store its
--- label in, in the order they are looked at: the one place this module
--- knows an argument by name.
---@type string[]
local LABEL_ARGUMENT_NAMES = { "i", "_i" }

--- The label of a call stored with no intent: the value of the first of its
--- arguments named in `LABEL_ARGUMENT_NAMES` whose value is text, nil when
--- none is.
---@param arguments any
---@return string?
local function label_argument_of(arguments)
  if type(arguments) ~= "table" then
    return nil
  end
  for _, name in ipairs(LABEL_ARGUMENT_NAMES) do
    if type(arguments[name]) == "string" then
      return arguments[name]
    end
  end
  return nil
end

--- The tool call one piece of an assistant's content is, nil when it is not
--- a call: the call's id and the tool's name, each as the record has it, its
--- label and a list of arguments. The label is the call's intent when that
--- is text; a call stored with no such intent takes what `label_argument_of`
--- finds, and has no label when that is nothing. No tool is known by name,
--- and nothing else of the call is carried, not what streaming it left beside
--- its arguments.
---@param piece table<string, any>
---@return TranscriptToolCallPiece?
local function tool_call_of(piece)
  if piece.type ~= "toolCall" or type(piece.id) ~= "string" or type(piece.name) ~= "string" then
    return nil
  end
  local label = type(piece.intent) == "string" and piece.intent
    or label_argument_of(piece.arguments)
  return {
    kind = "tool_call",
    id = piece.id,
    tool = piece.name,
    label = label,
    arguments = arguments_of(piece.arguments, label),
  }
end

--- The text piece of a response one piece of an assistant's content is,
--- nil when it is not a text piece or its text is blank: the model said
--- nothing between two steps, and an empty line would show for it.
---@param piece table<string, any>
---@return TranscriptTextPiece?
local function response_text_of(piece)
  local text_piece = text_piece_of(piece)
  if text_piece and is_blank(text_piece.text) then
    return nil
  end
  return text_piece
end

--- The piece of a response one piece of an assistant's content is: a
--- thought or a text piece whose text is not blank, or a tool call, nil
--- when it is none of them.
---@param piece table<string, any>
---@return (TranscriptTextPiece|TranscriptThoughtPiece|TranscriptToolCallPiece)?
local function response_piece_of(piece)
  return thought_of(piece) or response_text_of(piece) or tool_call_of(piece)
end

--- The pieces of a response an assistant's content holds, in order: a
--- thought for each piece of thinking that is not blank, a text piece for
--- each text piece that is not blank and a tool call for each call.
---@param content any
---@return (TranscriptTextPiece|TranscriptThoughtPiece|TranscriptToolCallPiece)[]
local function response_pieces_of(content)
  return pieces_made_by(response_piece_of, content)
end

--- The pieces of a prompt, in order: its text as one text piece, exactly,
--- when the harness stored its content as text, not a list, else what
--- `result_pieces_of` makes of its content: an image is the same piece in a
--- prompt as in a step's result.
---@param content any
---@return (TranscriptTextPiece|TranscriptImagePiece)[]
local function prompt_pieces_of(content)
  if type(content) == "string" then
    return { { kind = "text", text = content } }
  end
  return result_pieces_of(content)
end

--- Who wrote a prompt, by whom its message attributes it to: the user only
--- when it says so, and an agent otherwise, so that a prompt that names no
--- author, or one that is neither, is never shown as the user's.
---@param message table<string, any>
---@return "user"|"agent"
local function author_of(message)
  if message.attribution == "user" then
    return "user"
  end
  return "agent"
end

--- When a prompt was given: its message's own time, a number of milliseconds
--- since the Unix epoch, when it is a number, else nil; never the record's
--- time, which is when the prompt was written down.
---@param message table<string, any>
---@return number?
local function time_of(message)
  local time = message.timestamp
  if type(time) ~= "number" then
    return nil
  end
  return time
end

--- The contribution of a message record, by its message: a prompt starts a
--- turn, at its message's time, the assistant's content is a part of a
--- response, and a tool's result is the result of the step whose id it
--- names.
---@param message any
---@return TranscriptContribution
local function contribution_of_message(message)
  if type(message) == "table" and message.role == "user" then
    return {
      kind = "turn_start",
      author = author_of(message),
      time = time_of(message),
      pieces = prompt_pieces_of(message.content),
    }
  end
  if type(message) == "table" and message.role == "assistant" then
    return { kind = "response_part", pieces = response_pieces_of(message.content) }
  end
  if type(message) == "table" and message.role == "toolResult" then
    ---@cast message table<string, any>
    return {
      kind = "step_result",
      step_id = message.toolCallId,
      has_failed = message.isError == true,
      pieces = result_pieces_of(message.content),
    }
  end
  return { kind = "unrecognised", name = "message" }
end

--- The contribution of a compaction record: a compaction carrying its
--- summary exactly, nil when the summary is not text.
---@param record table<string, any>
---@return TranscriptCompaction?
local function compaction_of(record)
  if type(record.summary) ~= "string" then
    return nil
  end
  return { kind = "compaction", summary = record.summary }
end

--- The number of days from 1970-01-01 to a date of the Gregorian calendar,
--- counted from the date itself: whole-number arithmetic on years that
--- start in March, so that a leap day is the last day of its year.
---@param year number
---@param month number
---@param day number
---@return number
local function days_since_epoch(year, month, day)
  local year_from_march = month <= 2 and year - 1 or year
  local era = math.floor(year_from_march / 400)
  local year_of_era = year_from_march - era * 400
  local day_of_year = math.floor((153 * ((month + 9) % 12) + 2) / 5) + day - 1
  local day_of_era = year_of_era * 365
    + math.floor(year_of_era / 4)
    - math.floor(year_of_era / 100)
    + day_of_year
  return era * 146097 + day_of_era - 719468
end

--- Whether a month and a day of a year name a date of the calendar: the
--- month one of 1 to 12 and the day one of that month's days.
---@param year number
---@param month number
---@param day number
---@return boolean
local function is_date(year, month, day)
  if month < 1 or month > 12 or day < 1 then
    return false
  end
  local next_year, next_month = year, month + 1
  if month == 12 then
    next_year, next_month = year + 1, 1
  end
  return days_since_epoch(year, month, day) < days_since_epoch(next_year, next_month, 1)
end

--- When a session started, from its header's ISO text in universal time,
--- `YYYY-MM-DDTHH:MM:SS.mmmZ`, as milliseconds since the Unix epoch, counted
--- from the date itself and not through the machine's time zone; nil for
--- text in any other form and for anything that is not text.
---@param timestamp any
---@return number?
local function start_time_of(timestamp)
  if type(timestamp) ~= "string" then
    return nil
  end
  ---@type string[]
  local digits = { timestamp:match("^(%d%d%d%d)%-(%d%d)%-(%d%d)T(%d%d):(%d%d):(%d%d)%.(%d%d%d)Z$") }
  ---@type number[]
  local numbers = {}
  for index, text in ipairs(digits) do
    numbers[index] = tonumber(text)
  end
  if #numbers == 0 then
    return nil
  end
  local year, month, day = numbers[1], numbers[2], numbers[3]
  local hour, minute, second = numbers[4], numbers[5], numbers[6]
  if not is_date(year, month, day) or hour > 23 or minute > 59 or second > 59 then
    return nil
  end
  local minutes = (days_since_epoch(year, month, day) * 24 + hour) * 60 + minute
  return (minutes * 60 + second) * 1000 + numbers[7]
end

--- A session's title, exactly as the record holds it, when that is text and
--- not blank as `is_blank` says; nil for no title, for blank text and for
--- anything that is not text.
---@param title any
---@return string?
local function title_of(title)
  if type(title) ~= "string" or is_blank(title) then
    return nil
  end
  return title
end

--- The contribution of a session header: facts about the session, stating
--- the directory it worked in exactly when that is text, when it started,
--- and nothing of the session's id or the format's version.
--- It states the session that started this one exactly as the header names
--- it when that is text, by the path of its transcript or by a session id,
--- and nothing of what triggered a fork or of a session it continues.
--- It states the title the header carries, and nothing of who set it.
---@param record table<string, any>
---@return TranscriptSessionFacts
local function session_facts_of(record)
  local working_directory = type(record.cwd) == "string" and record.cwd or nil
  local started_by = type(record.parentSession) == "string" and record.parentSession or nil
  return {
    kind = "session_facts",
    title = title_of(record.title),
    start_time = start_time_of(record.timestamp),
    working_directory = working_directory,
    started_by = started_by,
  }
end

--- The contribution of a title record: facts about the session stating its
--- title as `title_of` gives it, and nothing else: not who set it, nor when
--- it was updated, which is not when the session started.
--- A change of title gives the same: its new title, and nothing of the
--- title it replaces, who set it or what triggered the change.
---@param record table<string, any>
---@return TranscriptSessionFacts
local function title_facts_of(record)
  return { kind = "session_facts", title = title_of(record.title) }
end

--- The contribution of one record, from its text alone: what it adds to the
--- conversation. It never raises: a record this module does not interpret
--- is unrecognised, named by its type, and text that is not JSON or names
--- no type is unrecognised too, named "not valid JSON" or "no type". As in
--- `session_header_in`, the decoder runs under `pcall`, with the text alone.
---@param record_text string
---@return TranscriptContribution
function M.contribution_of(record_text)
  local is_decoded, record = pcall(vim.json.decode, record_text)
  if not is_decoded then
    return { kind = "unrecognised", name = "not valid JSON" }
  end
  local record_type = type_named_by(record)
  if not record_type then
    return { kind = "unrecognised", name = "no type" }
  end
  if record_type == "message" then
    return contribution_of_message(record.message)
  end
  if record_type == "compaction" then
    return compaction_of(record) or { kind = "unrecognised", name = record_type }
  end
  if record_type == "session" then
    return session_facts_of(record)
  end
  if record_type == "title" or record_type == "title_change" then
    return title_facts_of(record)
  end
  return { kind = "unrecognised", name = record_type }
end

return M
