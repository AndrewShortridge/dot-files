-- tests/jsonl_transcript_format_fixtures.lua
-- What the transcript format's specs share: the synthetic record builder,
-- `TranscriptRecordBuilder`; nothing is copied from a real transcript.
-- Not a spec itself: its name does not end in `_spec.lua`,
-- so tests/run_all.lua does not run it.
--
-- Loading the file changes nothing else: it touches neither the runtime path
-- nor `package.path` and loads no module, so a spec can still check what
-- finding the module by its name loads. A spec loads it by path from its own
-- directory, before any case changes the working directory: that path may be
-- relative, and this file finds the spec helper beside it through it.
--
-- Usage:
--   ---@type TranscriptRecordBuilder
--   local records = dofile(spec_directory .. "/jsonl_transcript_format_fixtures.lua")

local directory = (debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") or "."
-- A harness of its own, for its assertions only: a failed assertion raises,
-- and the spec's `test()` reports it as that case's failure.
---@type SpecHelper
local _H = dofile(directory .. "/spec_helper.lua")

--- Writes the records the cases need as JSON text, keys in the order the
--- harness writes them (`object`: in the order its caller gives), with
--- made-up ids, times and directories; `session_header_fields` gives the
--- fields of a session header for a case to put in its own order.
---@class TranscriptRecordBuilder
local records = {}

--- The parent session a session header names: the path of the parent's
--- transcript or its session id, and, for a forked session, what triggered
--- the fork.
---@class SessionHeaderParent
---@field session string
---@field fork_trigger string?

--- The path of a parent session's transcript that a session header names:
--- a file in the harness's sessions directory, named by the time the parent
--- session started and its session id `00000000-0000-4000-8000-000000000000`.
---@return string
function records.parent_session_file()
  return "/home/someone/.omp/agent/sessions/-home-someone-projects-example/"
    .. "2026-01-02T03-04-05-678Z_00000000-0000-4000-8000-000000000000.jsonl"
end

--- The fields of a session header, each its key and its value: its type,
--- the given version, an id, a timestamp and a working directory.
---@param version number|string
---@return table<"type"|"version"|"id"|"timestamp"|"cwd", [string, any]>
function records.session_header_fields(version)
  return {
    type = { "type", "session" },
    version = { "version", version },
    id = { "id", "00000000-0000-4000-8000-000000000001" },
    timestamp = { "timestamp", "2026-01-02T03:04:05.678Z" },
    cwd = { "cwd", "/home/someone/projects/example" },
  }
end

--- A session header: its type, its version, an id, a timestamp and a working
--- directory, in that order, then, when a `parent` is given, the parent
--- session it names and what triggered the fork when there was one.
---@param version number|string
---@param parent? SessionHeaderParent
---@return string
function records.session_header(version, parent)
  local field = records.session_header_fields(version)
  ---@type [string, any][]
  local fields = { field.type, field.version, field.id, field.timestamp, field.cwd }
  if parent then
    fields[#fields + 1] = { "parentSession", parent.session }
    if parent.fork_trigger then
      fields[#fields + 1] = { "forkTrigger", parent.fork_trigger }
    end
  end
  return records.object(fields)
end

--- A session header holding what `session_header` writes with no parent, its
--- version written as the given JSON text: a spelling of a number that the
--- encoder refuses to write (`1e400`, `NaN`) or never writes (`3.0`, `3e0`,
--- `4.0`), or a version that is neither a number nor text (`null`, `[3]`).
---@param version_text string
---@return string
function records.session_header_with_version_written(version_text)
  local before_version, after_version = records.session_header(0):match('^(.-"version":)0(,.*)$')
  return before_version .. version_text .. after_version
end

--- A session header holding what `session_header` writes with no parent,
--- but no version: its type, an id, a timestamp and a working directory.
---@return string
function records.session_header_with_no_version()
  local field = records.session_header_fields(0)
  return records.object({ field.type, field.id, field.timestamp, field.cwd })
end

--- The kind of record that follows a session header in a real transcript: a
--- change of model.
---@return string
function records.model_change()
  return '{"type":"model_change","id":"0000000a","parentId":null,'
    .. '"timestamp":"2026-01-02T03:04:05.700Z","model":"example-provider/example-model"}'
end

--- A record of another type that a real transcript has: a change of thinking
--- level.
---@return string
function records.thinking_level_change()
  return records.object({
    { "type", "thinking_level_change" },
    { "id", "0000000b" },
    { "parentId", vim.NIL },
    { "timestamp", "2026-01-02T03:04:05.700Z" },
    { "thinkingLevel", "high" },
  })
end

--- A record of what one of the harness's tools did, as its logs beside the
--- transcripts hold it: its type `call`, an agent, a tool, a start, a label
--- and an end, in that order, the times in milliseconds since the epoch.
---@return string
function records.call_record()
  return records.object({
    { "type", "call" },
    { "agent", "example-agent" },
    { "tool", "example-tool" },
    { "start", 1767323045678 },
    { "label", "an example call" },
    { "end", 1767323045900 },
  })
end

--- A record of a change a tool made to a file, as the harness's logs beside
--- the transcripts hold it: its type `change`, a time, an agent, a tool, a
--- path, an edit (a list of hunks, each a position, a count and its text)
--- and a checksum, in that order.
---@return string
function records.change_record()
  return records.object({
    { "type", "change" },
    { "at", 1767323045700 },
    { "agent", "example-agent" },
    { "tool", "example-tool" },
    { "path", "/home/someone/projects/example/example.lua" },
    { "edit", { { 3, 1, { "local example = 2" } } } },
    { "sum", "0123456789abc" },
  })
end

--- A title record: its type, a format number, the title, who set it when
--- `source` is given, the time it was updated and a pad of spaces, in that
--- order. The harness rewrites it in place when the title changes, so it pads
--- it to 256 bytes with its line feed, counted in bytes, not characters,
--- whatever the title holds; the text returned has no line feed.
---@param title string
---@param source? "auto"|"user"
---@return string
function records.title_record(title, source)
  return records.title_record_with_title_written(vim.json.encode(title), source)
end

--- A title record as `title_record` writes it, its title written as the
--- given JSON text.
---@param title_text string
---@param source? "auto"|"user"
---@return string
function records.title_record_with_title_written(title_text, source)
  local opening = string.format(
    '{"type":"title","v":1,"title":%s%s,"updatedAt":"2026-01-02T03:04:06.000Z","pad":"',
    title_text,
    source and string.format(',"source":"%s"', source) or ""
  )
  local closing = '"}'
  local length_without_line_feed = 255
  return opening .. string.rep(" ", length_without_line_feed - #opening - #closing) .. closing
end

--- A record that is an object holding the given fields and nothing else, in
--- the order given: each field is its key and its value, which the JSON
--- encoder writes (`vim.NIL` is null).
---@param fields [string, any][]
---@return string
function records.object(fields)
  ---@type string[]
  local members = {}
  for _, field in ipairs(fields) do
    members[#members + 1] = vim.json.encode(field[1]) .. ":" .. vim.json.encode(field[2])
  end
  return "{" .. table.concat(members, ",") .. "}"
end

--- A session header of the given version with the given text inserted
--- into its working directory, after `/home/someone`.
---@param version number
---@param inserted string
---@return string
function records.session_header_with_text_in_its_working_directory(version, inserted)
  local header, substitutions =
    records.session_header(version):gsub('"/home/someone', '"/home/someone' .. inserted, 1)
  _H.assert_eq(substitutions, 1, "the inserted text stands in the working directory")
  return header
end

--- A message record, as the harness writes every one: its type `message`,
--- the given id, parent id and timestamp, the runtime and the given message
--- (its JSON text), in that order.
---@param id string
---@param parent_id string
---@param timestamp string
---@param message_text string
---@return string
local function message_record(id, parent_id, timestamp, message_text)
  return string.format(
    '{"type":"message","id":"%s","parentId":"%s","timestamp":"%s",'
      .. '"runtime":{"version":"1.2.3"},"message":%s}',
    id,
    parent_id,
    timestamp,
    message_text
  )
end

--- A prompt record, the record of what the user typed: a message record
--- whose message holds its role `user`, its content (a list of one
--- `text_piece` of the given text), who it is attributed to and its own
--- time, in milliseconds since the epoch, in that order.
---@param text string
---@return string
function records.prompt_record(text)
  local text_piece = records.text_piece(text)
  local message = string.format(
    '{"role":"user","content":[%s],"attribution":"user","timestamp":1767323045678}',
    text_piece
  )
  return message_record("0000000c", "0000000b", "2026-01-02T03:04:05.690Z", message)
end

--- A text piece of a message's content, a prompt's, an assistant record's or
--- a tool result record's: its type `text` and the given text, in that order.
---@param text string
---@return string
function records.text_piece(text)
  return records.object({ { "type", "text" }, { "text", text } })
end

--- An assistant record, the record of a part of the assistant's answer,
--- mostly telemetry as a real one is: a message record whose message holds
--- its role `assistant`, its content (a list of the given pieces, each
--- the JSON text of one, in the order given), the API, provider and model,
--- the usage, the stop reason, its own time, the request controls, a
--- response id, a credential id, a duration, the time to the first token,
--- the time it completed and the context snapshot, in that order; every time
--- is in milliseconds.
---@param pieces string[]
---@return string
function records.assistant_record(pieces)
  local message = string.format(
    '{"role":"assistant","content":[%s],"api":"example-api","provider":"example-provider",'
      .. '"model":"example-model","usage":{"input":12,"output":34,"cacheRead":5600,'
      .. '"cacheWrite":78,"totalTokens":5724,"cost":{"input":0.00006,"output":0.00085,'
      .. '"cacheRead":0.0028,"cacheWrite":0.00049,"total":0.0042},"cttl":{"ephemeral1h":78}},'
      .. '"stopReason":"stop","timestamp":1767323045700,"requestControls":{"messageIndex":1,'
      .. '"tools":{"declared":["read","edit"],"deferred":[],"active":["read","edit"]},'
      .. '"effort":{"topLevel":"high","tail":"high"}},"responseId":"response-0000000d",'
      .. '"credentialId":1,"duration":2300,"ttft":450,"completedAt":1767323048000,'
      .. '"contextSnapshot":{"promptTokens":5690,"nonMessageTokens":3400,'
      .. '"toolSchemaTokens":2100,"compactionEpoch":0}}',
    table.concat(pieces, ",")
  )
  return message_record("0000000d", "0000000c", "2026-01-02T03:04:08.000Z", message)
end

--- A tool result record, the record of what a tool gave back: a message
--- record whose message holds its role `toolResult`, the id of the call it
--- answers, the tool's name, its content (a list of one `text_piece` of the
--- given text), the details the tool kept for the harness (an object of a
--- few keys), whether it failed (it did not) and its own time, in
--- milliseconds since the epoch, in that order.
---@param call_id string
---@param text string
---@return string
function records.tool_result_record(call_id, text)
  local text_piece = records.text_piece(text)
  local message = string.format(
    '{"role":"toolResult","toolCallId":%s,"toolName":"example_tool","content":[%s],'
      .. '"details":{"timeoutSeconds":300,"wallTimeMs":1234},"isError":false,'
      .. '"timestamp":1767323045800}',
    vim.json.encode(call_id),
    text_piece
  )
  return message_record("0000000e", "0000000d", "2026-01-02T03:04:05.800Z", message)
end

--- A prompt record as `prompt_record` writes it, but its message holding,
--- after its role and its content, the given fields written as JSON text in
--- place of who it is attributed to and its own time: one or more members,
--- such as `"attribution":"agent","timestamp":1767323045678`, in the order the
--- case gives, with any marks the harness adds to some prompts.
---@param text string
---@param fields_text string
---@return string
function records.prompt_record_with_fields_after_its_content_written(text, fields_text)
  local up_to_content = records.prompt_record(text):match("^(.*%]),[^%]]*}}$")
  _H.assert_true(up_to_content ~= nil, "a prompt record whose message ends after its content")
  return up_to_content .. "," .. fields_text .. "}}"
end

--- A tool result record as `tool_result_record` writes it, but for whether
--- it failed: marked as failed when `has_failed` is true, as not failed when
--- it is false, and with no mark at all when it is nil.
---@param call_id string
---@param text string
---@param has_failed boolean?
---@return string
function records.tool_result_record_with_failure(call_id, text, has_failed)
  local mark = has_failed == nil and "" or ',"isError":' .. vim.json.encode(has_failed)
  local record, substitutions =
    records.tool_result_record(call_id, text):gsub(',"isError":false', mark, 1)
  _H.assert_eq(substitutions, 1, "the mark stands where a tool result record has it")
  return record
end

--- A piece of thinking of an assistant record's content: its type
--- `thinking`, the given text and the signature the model signed it with,
--- made-up opaque text of 1,200 bytes, in that order, then the given
--- `following` fields in the order given: how long it took (`duration`, in
--- milliseconds), the harness's mark of narration (`narration`), or both,
--- the mark first, as a real one has them.
---@param text string
---@param following? [string, any][]
---@return string
function records.thinking_piece(text, following)
  ---@type [string, any][]
  local fields = {
    { "type", "thinking" },
    { "thinking", text },
    { "thinkingSignature", string.rep("c2lnbmVkIGJ5IHRo", 75) },
  }
  for _, field in ipairs(following or {}) do
    fields[#fields + 1] = field
  end
  return records.object(fields)
end

--- A tool result record whose text the harness replaced with a stub, as
--- it writes one: what `tool_result_record_with_failure` writes of the stub,
--- failed as given, then, after its own time, the time the text was replaced,
--- in milliseconds since the epoch.
---@param call_id string
---@param stub string
---@param has_failed boolean
---@return string
function records.stubbed_tool_result_record(call_id, stub, has_failed)
  local record, substitutions = records
    .tool_result_record_with_failure(call_id, stub, has_failed)
    :gsub('("timestamp":1767323045800)}}$', '%1,"prunedAt":1767326764800}}', 1)
  _H.assert_eq(substitutions, 1, "the time the text was replaced stands after the result's own")
  return record
end

--- The given record with the list of its content, which the given key
--- follows, holding the given pieces, joined by commas, in place of what it
--- held.
---@param record string
---@param following_key string
---@param pieces string[]
---@return string
local function with_content_holding(record, following_key, pieces)
  local before_content, after_content =
    record:match('^(.-"content":%[).-(%],"' .. following_key .. '".*)$')
  _H.assert_true(before_content ~= nil, "a record whose content is a list before " .. following_key)
  return before_content .. table.concat(pieces, ",") .. after_content
end

--- A tool result record as `tool_result_record` writes it, but its content
--- a list of the given pieces, each the JSON text of one, in the order given.
---@param call_id string
---@param pieces string[]
---@return string
function records.tool_result_record_holding(call_id, pieces)
  return with_content_holding(records.tool_result_record(call_id, ""), "details", pieces)
end

--- A tool call of an assistant record's content: its type `toolCall`, the
--- given id, the tool's name and arguments (an object of the given fields,
--- in the order given), then the given `between` fields in the order given,
--- what streaming the call sometimes leaves (`index`, or `partialArgs` and
--- `streamIndex`), then its intent when one is given, in that order.
---@param id string
---@param tool string
---@param arguments [string, any][]
---@param intent string?
---@param between? [string, any][]
---@return string
function records.tool_call_piece(id, tool, arguments, intent, between)
  ---@type [string, any][]
  local fields = { { "type", "toolCall" }, { "id", id }, { "name", tool } }
  local opening = records.object(fields):sub(1, -2)
  ---@type [string, any][]
  local following = vim.list_extend({}, between or {})
  if intent then
    following[#following + 1] = { "intent", intent }
  end
  local rest = #following > 0 and "," .. records.object(following):sub(2, -2) or ""
  return opening .. ',"arguments":' .. records.object(arguments) .. rest .. "}"
end

--- A prompt record as `prompt_record` writes it, but its content a list of
--- the given pieces, each the JSON text of one, in the order given.
---@param pieces string[]
---@return string
function records.prompt_record_holding(pieces)
  return with_content_holding(records.prompt_record(""), "attribution", pieces)
end

--- An image piece of a prompt's or a tool result record's content: its type
--- `image`, the given data as JSON encodes it, base64 text when the image is
--- in the record, the given media type and, when `detail` is given, the
--- level of detail it states, in that order.
---@param data any
---@param media_type string
---@param detail? string
---@return string
function records.image_piece(data, media_type, detail)
  ---@type [string, any][]
  local fields = { { "type", "image" }, { "data", data }, { "mimeType", media_type } }
  if detail then
    fields[#fields + 1] = { "detail", detail }
  end
  return records.object(fields)
end

--- A prompt record as `prompt_record` writes it, but its content the given
--- text itself, written as a JSON string, in place of a list of pieces.
---@param text string
---@return string
function records.prompt_record_of_plain_text(text)
  local before_content, after_content =
    records.prompt_record_holding({}):match('^(.-"content":)%[%](.*)$')
  _H.assert_true(before_content ~= nil, "a prompt record whose content is an empty list")
  return before_content .. vim.json.encode(text) .. after_content
end

--- A compaction record, the record of the point where the harness replaced
--- what the assistant remembered with a summary: its type `compaction`, an
--- id, a parent id, a timestamp, the runtime, the given summary, the given
--- short summary (null when it is nil), the id of the first record kept, the
--- token counts before and after, the method, the details (the files read
--- and the files modified) and its two marks, that no extension wrote it and
--- what it preserved, in that order.
---@param summary string
---@param short_summary string?
---@return string
function records.compaction_record(summary, short_summary)
  return string.format(
    '{"type":"compaction","id":"0000000f","parentId":"0000000e",'
      .. '"timestamp":"2026-01-02T03:04:09.000Z","runtime":{"version":"1.2.3"},'
      .. '"summary":%s,"shortSummary":%s,"firstKeptEntryId":"0000000c",'
      .. '"tokensBefore":180000,"tokensAfter":12000,"method":"remote",'
      .. '"details":{"readFiles":["/home/someone/projects/example/example.lua"],'
      .. '"modifiedFiles":[]},"fromExtension":false,"preserveData":{}}',
    vim.json.encode(summary),
    vim.json.encode(short_summary or vim.NIL)
  )
end

--- An image piece of a tool result record's content as most real ones are,
--- the image kept in the harness's store and not in the record: written as
--- `image_piece` writes one, its data a reference to the store, `blob:sha256:`
--- then a made-up hash of 64 hexadecimal digits, 76 characters in all.
---@param media_type string
---@return string
function records.stored_image_piece(media_type)
  return records.image_piece("blob:sha256:" .. string.rep("0123456789abcdef", 4), media_type)
end

--- The given record, whose first member is its type, with the given type
--- written in its place, as JSON encodes it (`vim.NIL` is null), or with no
--- type when it is nil; the rest of the record is unchanged.
---@param record string
---@param record_type any
---@return string
function records.record_with_type(record, record_type)
  local after_type = record:match('^{"type":"[^"]*",(.*)$')
  _H.assert_true(after_type ~= nil, "a record whose first member is its type")
  local type_text = record_type == nil and "" or '"type":' .. vim.json.encode(record_type) .. ","
  return "{" .. type_text .. after_type
end

--- The given message record, whose message's first member is its role, with
--- the given role written in its place, as JSON encodes it (`vim.NIL` is
--- null), or with no role when it is nil; the rest of the record is
--- unchanged.
---@param record string
---@param role any
---@return string
function records.message_record_with_role(record, role)
  local before_role, after_role = record:match('^(.-"message":{)"role":"[^"]*",(.*)$')
  _H.assert_true(before_role ~= nil, "a message record whose message opens with its role")
  local role_text = role == nil and "" or '"role":' .. vim.json.encode(role) .. ","
  return before_role .. role_text .. after_role
end

--- A failed assistant record, the record of a request that failed or was
--- aborted before the assistant produced anything, keys in a real failed
--- one's order: a message record whose message holds its role `assistant`,
--- its content (the empty list), the API, provider and model, the usage
--- (nothing used), the given stop reason, its own time, the request
--- controls, an error status, an error id, the given error message (left
--- out when it is nil), a duration, a credential id and the time it
--- completed, in that order; every time is in milliseconds.
---@param stop_reason string
---@param error_message string?
---@return string
function records.failed_assistant_record(stop_reason, error_message)
  local error_message_text = error_message and ',"errorMessage":' .. vim.json.encode(error_message)
    or ""
  local message = string.format(
    '{"role":"assistant","content":[],"api":"example-api","provider":"example-provider",'
      .. '"model":"example-model","usage":{"input":0,"output":0,"cacheRead":0,"cacheWrite":0,'
      .. '"totalTokens":0,"cost":{"input":0,"output":0,"cacheRead":0,"cacheWrite":0,"total":0}},'
      .. '"stopReason":%s,"timestamp":1767323045700,"requestControls":{"messageIndex":1,'
      .. '"tools":{"declared":["read","edit"],"deferred":[],"active":["read","edit"]},'
      .. '"effort":{"topLevel":"high","tail":"high"}},"errorStatus":500,"errorId":1%s,'
      .. '"duration":2300,"credentialId":1,"completedAt":1767323048000}',
    vim.json.encode(stop_reason),
    error_message_text
  )
  return message_record("0000000d", "0000000c", "2026-01-02T03:04:08.000Z", message)
end

--- A change of title, the record the harness appends when a session's title
--- changes: its type `title_change`, an id, a parent id, a timestamp, the
--- runtime, the new title and who set it, then, for a later change, when
--- `previous_title` is given, the title it replaces and what triggered the
--- change, in that order.
---@param title string
---@param source "auto"|"user"
---@param previous_title? string
---@return string
function records.title_change_record(title, source, previous_title)
  ---@type [string, any][]
  local fields = {
    { "type", "title_change" },
    { "id", "00000011" },
    { "parentId", "00000010" },
    { "timestamp", "2026-01-02T03:04:11.000Z" },
    { "runtime", { version = "1.2.3" } },
    { "title", title },
    { "source", source },
  }
  if previous_title then
    vim.list_extend(fields, { { "previousTitle", previous_title }, { "trigger", "replan" } })
  end
  return records.object(fields)
end

return records
