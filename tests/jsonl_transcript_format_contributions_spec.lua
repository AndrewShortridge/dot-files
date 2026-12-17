-- Spec for andrew.jsonl.transcript_format's contributions: the text of one
-- record in, one contribution out, what that record adds to the
-- conversation.
--
-- WHAT THIS IS GUARDING
--
-- 1. A prompt record holding one text piece, with what a real one has in a
--    real one's order (the record's type, an id, a parent id, a timestamp,
--    the runtime and the message; in the message its role, its content, who
--    it is attributed to and its own time), is the start of a turn whose
--    pieces are that one text piece, its text exactly as the record has it;
--    a change of model, a record of a type no case here covers, is
--    unrecognised, named `model_change`.
-- 2. An assistant record holding text, with what a real one has in a real
--    one's order (in the message its role, its content, the API, provider
--    and model, the usage, the stop reason, its time, the request controls,
--    a response id, a credential id, a duration, the time to the first
--    token, the time it completed and the context snapshot), is a part of a
--    response whose pieces are its text pieces: one text piece for one, its
--    text exactly as the record has it, line feeds included, and two for
--    two, in the record's order.
-- 3. A tool result record naming a call, not failed, holding one text
--    piece, with what a real one has in a real one's order (in the message
--    its role, the call's id, the tool's name, its content, the details the
--    tool kept for the harness, whether it failed and its time), is the
--    result of a step whose step id is that call's id byte for byte, that
--    did not fail, and whose pieces are that one text piece, its text
--    exactly as the record has it.
-- 4. A prompt says whether the user or an agent wrote it: one attributed to
--    the user is the start of a turn whose author is the user, and the same
--    prompt attributed to an agent gives the same contribution but for its
--    author, an agent. The marks the harness adds to some prompts (synthetic,
--    steering, the rich form of its text beside the plain one, the message of
--    the agent it came from) change neither. A prompt that does not say who
--    wrote it, or names an author that is neither, is never reported as the
--    user's: it gets a contribution, any, and nothing is raised.
-- 5. A tool result record marked as failed is the result of a step that
--    failed, its pieces carried as any result's are; one marked as not
--    failed, or with no mark at all, is the result of a step that did not
--    fail, the failure a boolean in both. Two results that differ only in
--    that mark give contributions that differ only in whether they failed.
-- 6. An assistant record holding a piece of thinking is a part of a response
--    whose pieces are one thought, a step carrying the thinking's text
--    exactly as the record has it and nothing else: not the signature the
--    model signed it with, nor how long it took. A piece of thinking the
--    harness marked as narration is a thought like any other, and two
--    pieces of thinking are two thoughts, in the record's order.
-- 7. A prompt carries the time its message gives, as that number of
--    milliseconds since the Unix epoch: two prompts that differ only in that
--    time give contributions that differ only in their time, and a prompt
--    whose record was written down a minute after its message's time carries
--    the message's. A prompt whose message gives no time, or one that is not
--    a number (null, the text of the number, ISO text, true, a list), is still
--    the start of a turn and carries no time.
-- 8. A tool result record whose text the harness replaced with a one-line
--    stub, the time it did so written after the result's own, is the result
--    of a step whose one text piece is the stub's text exactly, failed or
--    not as the record says, with the fields of any result with one text
--    piece and no others: nothing in it says it is a stub. The stub in the
--    case is a made-up line of a real stub's size, not the harness's wording.
-- 9. A tool result record holding several text pieces is the result of a
--    step holding as many, in the record's order, each its text exactly as
--    the record has it: two give two, three give three, a piece that does
--    not end in a line feed followed by another stays two pieces, never
--    joined, and two pieces with the same text are both kept.
-- 10. An assistant record holding one tool call is a part of a response whose
--     pieces are one tool call, a step carrying the call's id, the tool's
--     name and the call's intent as its label, each exactly as the record has
--     it, and a list of arguments. Ids of both shapes real records have are
--     carried byte for byte (30 characters with an underscore after the fifth,
--     28 with one after the fourth), a tool no real transcript has gives the
--     same shape, and what streaming a call leaves beside its arguments (an
--     index, the arguments as partial text) is not carried.
-- 11. A prompt of several text pieces is the start of a turn holding as many
--     text pieces, in the record's order, each with its text exactly: none
--     is joined to the next, even one that does not end in a line feed, and
--     neither gains a character; two of the same text are both kept. Its
--     author and its time are those of the same prompt with one piece.
-- 12. A tool call's argument whose value is text is an argument carrying its
--     name and that text, each exactly as the record has it: a multi-line
--     shell script keeps its line feeds, tabs, quotes and backslashes, and its
--     last line feed when it has one; an empty text is kept, since an argument
--     is not a piece; and text that reads as another JSON value (an object, a
--     number, true, null) stays text. A name beginning with an underscore, or
--     holding capitals, a space or a digit, is carried as it is. Each call in
--     the case holds one argument.
-- 13. A tool result record holding an image whose data is base64 text is the
--     result of a step holding an image piece of the image's media type, as
--     written whatever the type, and its size in bytes: images of 1, 2, 3 and
--     3,000 bytes, their data ending in two padding characters, one and none,
--     are 1, 2, 3 and 3,000 bytes. The piece holds nothing else: not the
--     data, whole or in part, nor the level of detail some images state.
--     Text, an image, then text are those three pieces in that order.
-- 14. A prompt whose content the harness stored as text, not a list, is the
--     start of a turn holding that text as one text piece, exactly: a text of
--     several lines, tabs, quotes, brackets and percent signs stays one piece,
--     neither split nor trimmed. Its contribution equals, field for field,
--     that of the same prompt stored as a list of one text piece.
-- 15. A tool call's argument whose value is not text (a number, true, false,
--     null, a list or an object) is an argument carrying its name and JSON
--     text on one line that decodes to the record's value: a whole number is
--     written as one, 60 as `60`; an empty list is `[]` and an empty object
--     `{}`; values nested inside a list or an object are kept, text with its
--     line feeds and quotes among them. An argument carries text or JSON
--     text, never both. A number the encoder refuses (one written `1e400`)
--     raises nothing. Each call in the case holds one argument.
-- 16. A compaction record, with what a real one has in a real one's order
--     (its type, an id, a parent id, a timestamp, the runtime, the summary,
--     the short summary, the first record kept, the token counts before and
--     after, the method, the details and its two marks), is a compaction
--     carrying its summary exactly as the record has it: its line feeds, a
--     blank line, tabs and quotes kept, with a last line feed or without.
--     The same record whose short summary is null gives the same
--     contribution as one whose short summary is text.
-- 17. A tool result record holding an image the harness keeps in its store,
--     its data a reference to the store, is the result of a step holding an
--     image piece of its media type and no size: not zero, nor the
--     reference's length, and the reference is not carried. Data that is not
--     base64 text in any other way (empty, holding a space, a line feed or
--     another character base64 never has, padding before its last two
--     characters, a length that is not a multiple of four) has no size
--     either. Interpreting a stored image opens no file: loaded by path and
--     asked with Lua's files, libuv by both its names and the editor's
--     functions guarded, the module touches none of them, not even inside a
--     `pcall` of its own, and gives the same contribution; every guard is
--     put back before anything is asserted. An image whose data is missing
--     or not text (null, a number, true, a list, an object) gets a
--     contribution, any, and nothing is raised.
-- 18. A session header is facts about the session stating the directory the
--     session worked in, exactly as the header has it, and neither the
--     session's id nor the format's version. A header with no working
--     directory, or one that is null, a number, true, a list or an object,
--     still gives facts about the session, stating no working directory,
--     and nothing is raised.
-- 19. A tool call's arguments are in alphabetical order of name, whatever
--     order the record writes them in: `zeta`, `alpha`, `middle` are carried
--     as `alpha`, `middle`, `zeta`, and two calls holding the same arguments
--     written in different orders carry equal lists. The order is by the
--     bytes of the name: digits, then capitals, then the underscore, then
--     small letters. Text and JSON arguments are sorted together, by name
--     only, and no name and no value changes. The values in the case are in
--     another order than their names, so that no order of values passes.
-- 20. A tool call's label is not repeated among its arguments: an argument
--     whose value is text equal to the call's intent is left out, whatever
--     its name (`i`, `_i`, `title`), and when two are, both are. One whose
--     text only holds the label, or differs from it in case or in a space at
--     either end, is kept, as is one that is not text (a list or an object
--     holding the label, or a number, true or null that its label reads
--     as). The other arguments are kept unchanged, in alphabetical order of
--     name. Those the case keeps although they resemble the label are named
--     `i`, so that no rule by name passes.
-- 21. A session header states when the session started, as a number: the
--     milliseconds since the Unix epoch of its universal time, beside its
--     working directory. 2026-01-02T03:04:05.678Z is 1767323045678, the
--     first instant of 1970 is 0, and the first instant of 2000-03-01 (after
--     the leap day of a year divisible by 400), the last millisecond of
--     2024-02-29 and the last of 2026 are 951868800000, 1709251199999 and
--     1798761599999. The numbers are the same with the machine's time zone
--     set east and west of Greenwich, and the zone is put back before
--     anything is asserted. A time in any other form (no `Z`, an offset, a
--     date alone, a number, a month of 13) and a header with no time state
--     no start time, and still state the working directory.
-- 22. A prompt holding an image is the start of a turn holding the image
--     piece the same image gives in a tool result record (points 13 and 17),
--     whether its data is in the record or in the harness's store. Text, an
--     image, then text are those three pieces in that order, and a prompt
--     holding only an image is the start of a turn holding that one piece.
-- 23. A tool call stored with no intent takes as its label its argument `i`
--     when that is text, else its argument `_i` when that is text, and that
--     argument is not carried. An `_i` beside such an `i` is kept unless its
--     text equals the label, as in point 20. A call with neither, or whose
--     `i` is not text (a number, null, a list holding text), has no label
--     and carries every argument, those as JSON text; an `i` that is not
--     text beside an `_i` that is gives the label from `_i` and is kept. A
--     call with an intent takes its label from nothing else: an `i` saying
--     something else is kept. A `title` equal to the text gives no label,
--     so that no third name passes.
-- 24. A session header names the session that started it exactly as the
--     header gives it: by the path of the parent's transcript, or by a
--     session id. A forked session's header names it in the same way, and
--     its facts are those of the same header without what triggered the
--     fork. A continued session's header, its keys in a real one's order,
--     states its parent and not the session it continues (another session
--     in the case, so that taking the one for the other fails), and its
--     facts are those of the same header continuing none. A header naming
--     no parent states none.
-- 25. A record of a type no other case covers is unrecognised, named by its
--     type exactly: each type real transcripts hold that is not
--     conversation (`custom`, `custom_message`, `model_usage`,
--     `model_change`, `session_init`, `thinking_level_change`,
--     `credential_pin`, `service_tier_change`, `ttsr_injection`,
--     `mode_change`, `reset_boundary`), a notice attributed to the user
--     among them, and a type no transcript has. The type is compared byte
--     for byte: `Message`, `compactions`, `title` followed by a space and
--     `session_header`, each a prompt, a compaction, a title record and a
--     session header in all but its type, are named as written. None of
--     them gets a contribution of another kind.
-- 26. A tool call whose arguments are the empty object is a step like any
--     other: it carries its id, its tool and its label, and an empty list
--     of arguments, a list and never a missing field nor the decoder's
--     empty object. A call whose only argument is its label, beside an
--     intent equal to it or as the `i` its label is taken from (points 20
--     and 23), carries an empty list too. A call with no arguments field at
--     all, or with null, a list or text as its arguments, gets a
--     contribution, any, and nothing is raised, with an intent or without.
-- 27. A message whose role is neither the user's, the assistant's nor a
--     tool result's is unrecognised, named `message`: each other role real
--     transcripts hold (`developer`, `fileMention`, `custom`,
--     `bashExecution`) and one no transcript has, in a prompt, an assistant
--     record and a tool result record alike, so that nothing but the role
--     decides. The role is compared byte for byte: `User`, `assistant`
--     followed by a space and `toolresult` are other roles. A `developer`
--     message holding text, attributed to an agent as a real one is, is
--     unrecognised too: its text becomes no prompt's and no response's. A
--     message record with no message, a message that is not an object
--     (null, text, a number, a list), no role, or a role that is not text
--     (null, a number, true, a list, an object) gets a contribution, any,
--     and nothing is raised.
-- 28. A session header carrying a title states that title exactly as the
--     header has it (quotes, a tab, letters outside ASCII and a space at
--     either end kept), beside its start time and working directory, and
--     nothing of who set it: its facts are the same whether the title was
--     set automatically, by the user or by no one named. A header with the
--     title before its time and naming a parent, as some real ones are,
--     states the title and the parent. A header with no title, an empty
--     one, one made only of spaces, tabs, line feeds and carriage returns,
--     or one that is null, a number, true, a list or an object states no
--     title, and still states its working directory. A title made only of
--     a no-break space or of a vertical tab is not blank, and is kept.
-- 29. An assistant record holding a thought, text, a tool call, a second
--     tool call, a second thought and more text is a part of a response
--     holding six pieces of those kinds in that order, and one holding
--     three tool calls in a row holds three tool calls, each with its own
--     id, tool, label and arguments. Each order real records have is kept:
--     a thought then a call; a thought, text, then a call; text then a
--     call; a thought, a call, a thought, then text; and runs of one kind,
--     two thoughts then two calls. Two equal pieces, text, thoughts or
--     calls, are both kept, side by side or apart.
-- 30. Text that is not valid JSON (plain words, a prompt record cut off
--     half-way, empty text, blank text of spaces or of a tab), a JSON value
--     that is not an object (a list holding a prompt record, text, a
--     number, true, null), the empty object, a prompt record with no type
--     and one whose type is not text (null, a number, true, a list holding
--     `message`, an object) is each unrecognised, named by text that is not
--     empty, although the decoder raises on every text of the first kind,
--     empty and blank text included. Which name each gets is not pinned.
--     Nothing is raised and nothing is printed for any of them: no error
--     message, and nothing in the message history.
-- 31. A title record holding a title is facts about the session stating
--     that title exactly, kept as point 28 keeps a header's, and no other
--     fact: the time it was updated is not a start time. Its facts are the
--     same whoever set the title, as in point 28, and whatever its padding:
--     the pad the builder writes, an empty one, none, or a title that fills
--     the record. A title record whose title is empty or blank as point 28
--     says is still facts about the session, stating nothing: no title, not
--     an empty one.
-- 32. An assistant record holding no pieces, as a request that failed or
--     was aborted before the assistant produced anything leaves, is a part
--     of a response whose pieces are an empty list, a list and never a
--     missing field nor the decoder's empty object: it is not unrecognised
--     and not dropped. That holds whether it stopped, failed or was
--     aborted, with an error message or without, and the error message is
--     not carried.
-- 33. An argument that is not text is no record's text: nil, the number 3,
--     true, false, a table holding a prompt record's fields, a function
--     returning a prompt record and `vim.NIL` each get an unrecognised
--     contribution, named by text that is not empty, and so does a call
--     with no argument at all. A second argument changes nothing: a prompt
--     record followed by any of those values gets the contribution of the
--     prompt record alone. Nothing is raised and nothing is printed for
--     any of them.
-- 34. Text of an assistant record that is empty or blank, as point 28 says
--     of a title, adds no piece to the part of a response: one whose only
--     piece is blank text is a part of a response whose pieces are an
--     empty list, a list, as one holding no pieces is (point 32), and the
--     pieces around blank text keep their order, two texts with blank text
--     between them neither joined nor dropped. Text with one visible
--     character among blank space is kept whole, the space included.
-- 35. A change of title, with what a real one has in a real one's order
--     (its type, an id, a parent id, a timestamp, the runtime, the title,
--     who set it, and for a later change the title it replaces and what
--     triggered it), is facts about the session stating its new title
--     exactly, kept as point 28 keeps a header's, and no other fact: not
--     the title it replaces, not who set it, not what triggered it, and its
--     timestamp is not a start time. A first change and a later one each
--     give their own title, whichever is asked first and however often. A
--     change to a title that is empty or blank as point 28 says states
--     nothing, even when the title it replaces is not blank.
-- 36. The kinds of contribution are a closed list of names the module
--     owns, `CONTRIBUTION_KINDS`: it holds exactly "turn_start",
--     "response_part", "step_result", "compaction", "session_facts" and
--     "unrecognised", each once. The kinds of piece are another,
--     `PIECE_KINDS`, holding exactly "text", "image", "thought" and
--     "tool_call", each once. Both are written out here so that a renamed
--     or added kind fails a case, and no kind is named after a role or a
--     record type of the format (`message`, `user`, `assistant`,
--     `toolResult`, `session`, `title`); `compaction` is the glossary's
--     word as well as the format's. Every contribution the cases are given
--     has a kind named in the first list, each of its pieces one named in
--     the second, and each only the fields its kind has, as the cases reach
--     the module through a stand-in that checks them: a kind's name alone
--     says which shape it has. After every question the stand-in checks
--     too that both lists hold what they held when the module was loaded,
--     so interpreting changes neither.
-- 37. A piece of thinking whose text is empty or blank adds no piece to
--     the part of a response, as point 34 says of text, whether it carries
--     the signature the model signed it with or not, and a thought that is
--     not blank is kept whole as point 34 keeps text, with its signature or
--     without.
-- 38. A record's text with its line ending still attached, as a record
--     read from the file in slices may come, gets the contribution of the
--     same text without it: a prompt record, an assistant record and a
--     tool result record, each followed by a line feed, by a carriage
--     return and a line feed, or by spaces, give contributions equal to
--     their bare text's. The last piece of each ends in a line feed inside
--     the record and keeps exactly that one, neither lost nor doubled. A
--     text that is nothing but a line ending, a line feed or a carriage
--     return and a line feed, is a blank record and gets what blank text
--     gets (point 30): an unrecognised contribution named by text that is
--     not empty, and nothing is raised or printed.
-- 39. A prompt, an assistant record and a tool result record holding no
--     content, or content that is null, a number, an object, text, a list
--     holding text, a number, null or a list, or a list holding an object
--     with no type, each get a contribution, any, and nothing is raised and
--     nothing is printed for any of them: no error message, and nothing in
--     the message history. A prompt whose content is text is point 14's.
-- 40. A tool call and the tool result record answering it, both built with
--     one id, carry that id the same way: the id of the call's step and the
--     step id of the result are equal, and each is the id byte for byte, for
--     ids of both shapes point 10 names and for one with a space at either
--     end, which no real id has, so neither is trimmed, shortened or changed
--     in case. Two ids that differ only in the case of a letter, or only in
--     their last character, stay different: no call's id is the step id of a
--     result built with another id.
--
-- Run with:
--   nvim --headless -u NONE -l tests/jsonl_transcript_format_contributions_spec.lua
--
-- It loads the module and its fixtures file,
-- `tests/jsonl_transcript_format_fixtures.lua`, by path from beside itself
-- and runs the same ways as `tests/jsonl_transcript_format_spec.lua`, whose
-- header says how. Every record is written by the builder of the fixtures
-- file; nothing is copied from a real transcript.

local spec_directory = (debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") or "."
---@type SpecHelper
local _H = dofile(spec_directory .. "/spec_helper.lua")
local test, assert_eq = _H.test, _H.assert_eq

-- Made absolute: a relative path is resolved against the working directory of
-- the moment, which a case may change.
---@type string
local module_path =
  vim.fn.fnamemodify(spec_directory .. "/../lua/andrew/jsonl/transcript_format.lua", ":p")
---@module "andrew.jsonl.transcript_format"
local module_as_loaded = dofile(module_path)

--- One question a case asked the module through the stand-in below: the
--- arguments as handed over, `n` of them, and a copy of the contribution
--- taken when it was given, so that what a case later does to that
--- contribution changes nothing here.
---@class TranscriptContributionQuestion
---@field arguments { n: integer, [integer]: any }
---@field contribution TranscriptContribution

--- Every question the cases asked, in the order they asked it.
---@type TranscriptContributionQuestion[]
local questions_asked = {}

--- The two lists of kinds as the module held them when it was loaded,
--- before any case asked anything.
---@type { CONTRIBUTION_KINDS: TranscriptContributionKind[], PIECE_KINDS: TranscriptPieceKind[] }
local kinds_as_loaded = {
  CONTRIBUTION_KINDS = vim.deepcopy(module_as_loaded.CONTRIBUTION_KINDS),
  PIECE_KINDS = vim.deepcopy(module_as_loaded.PIECE_KINDS),
}

--- The fields a contribution or a piece of each kind may have besides its
--- kind.
---@type table<string, string[]>
local fields_of_kind = {
  turn_start = { "author", "time", "pieces" },
  response_part = { "pieces" },
  step_result = { "step_id", "has_failed", "pieces" },
  compaction = { "summary" },
  session_facts = { "title", "start_time", "working_directory", "started_by" },
  unrecognised = { "name" },
  text = { "text" },
  image = { "media_type", "size_in_bytes" },
  thought = { "text" },
  tool_call = { "id", "tool", "label", "arguments" },
}

--- Checks that `named`, a contribution or a piece, has a kind named in
--- `kinds` and no field that kind does not have.
---@param named table<string, any>
---@param kinds string[]
---@param list_name string
local function assert_shaped_by_its_kind(named, kinds, list_name)
  _H.assert_true(
    vim.list_contains(kinds, named.kind),
    "named in " .. list_name .. ": " .. vim.inspect(named)
  )
  for field in pairs(named) do
    _H.assert_true(
      field == "kind" or vim.list_contains(fields_of_kind[named.kind], field),
      "a field its kind has, " .. tostring(field) .. ": " .. vim.inspect(named)
    )
  end
end

--- The module as the cases reach it: its own fields, except that every
--- contribution `contribution_of` gives is first checked to be named in
--- `CONTRIBUTION_KINDS`, each of its pieces in `PIECE_KINDS`, each with
--- only the fields its kind has, and both lists to be as they were when the
--- module was loaded; the question is then kept in `questions_asked`.
--- The record text is handed over as given, however many arguments and of
--- whatever type.
---@module "andrew.jsonl.transcript_format"
local transcript_format = setmetatable({
  ---@param ... any
  ---@return TranscriptContribution
  contribution_of = function(...)
    local contribution = module_as_loaded.contribution_of(...)
    assert_shaped_by_its_kind(
      contribution,
      module_as_loaded.CONTRIBUTION_KINDS,
      "CONTRIBUTION_KINDS"
    )
    for _, piece in ipairs(contribution.pieces or {}) do
      assert_shaped_by_its_kind(piece, module_as_loaded.PIECE_KINDS, "PIECE_KINDS")
    end
    _H.assert_deep_eq({
      CONTRIBUTION_KINDS = module_as_loaded.CONTRIBUTION_KINDS,
      PIECE_KINDS = module_as_loaded.PIECE_KINDS,
    }, kinds_as_loaded, "the lists of kinds after interpreting")
    questions_asked[#questions_asked + 1] =
      { arguments = { n = select("#", ...), ... }, contribution = vim.deepcopy(contribution) }
    return contribution
  end,
}, { __index = module_as_loaded })

---@type TranscriptRecordBuilder
local records = dofile(spec_directory .. "/jsonl_transcript_format_fixtures.lua")

--- The contribution of a prompt record holding `text`, its message's fields
--- after its content the given JSON text, as
--- `records.prompt_record_with_fields_after_its_content_written` writes it.
---@param text string
---@param fields_text string
---@return TranscriptContribution
local function contribution_of_prompt_with(text, fields_text)
  return transcript_format.contribution_of(
    records.prompt_record_with_fields_after_its_content_written(text, fields_text)
  )
end

--- An assistant record holding one call of `example_tool` with the given id
--- and intent (nil for none), its arguments the named values given, each its
--- name and value, in the order given.
---@param id string
---@param intent string?
---@param written [string, any][]
---@return string
local function call_holding(id, intent, written)
  return records.assistant_record({
    records.tool_call_piece(id, "example_tool", written, intent),
  })
end

--- The part of a response holding one call of `example_tool` with the given
--- id, label (nil for none) and `arguments`.
---@param id string
---@param label string?
---@param arguments TranscriptArgument[]
---@return TranscriptContribution
local function response_part_of_a_call_with(id, label, arguments)
  return {
    kind = "response_part",
    pieces = {
      {
        kind = "tool_call",
        id = id,
        tool = "example_tool",
        label = label,
        arguments = arguments,
      },
    },
  }
end

--- The facts about the session that the session header `header` gives,
--- first checked to be facts about a session, the check named by
--- `description`.
---@param header string
---@param description string
---@return TranscriptSessionFacts
local function facts_of_session_header(header, description)
  local facts = transcript_format.contribution_of(header)
  assert_eq(facts.kind, "session_facts", description)
  ---@cast facts TranscriptSessionFacts
  return facts
end

--- A record of the given type with what most records have after it (an
--- id, a parent id and a timestamp), then the given fields, in the order
--- given.
---@param record_type string
---@param following [string, any][]
---@return string
local function record_of_type(record_type, following)
  ---@type [string, any][]
  local fields = {
    { "type", record_type },
    { "id", "00000010" },
    { "parentId", "0000000f" },
    { "timestamp", "2026-01-02T03:04:10.000Z" },
  }
  return records.object(vim.list_extend(fields, following))
end

--- The runtime most records hold, as a field `record_of_type` takes.
---@type [string, any]
local runtime = { "runtime", { version = "1.2.3" } }

--- The contribution of the given arguments, however many are handed
--- over, checked to come without raising and without printing anything.
---@param description string
---@param ... string?
---@return TranscriptContribution
local function contribution_without_raising_or_printing(description, ...)
  -- The spec's own report of each passing case is printed, so the
  -- message history is cleared before every question.
  vim.cmd("messages clear")
  vim.v.errmsg = ""
  local is_contributed, contribution = pcall(transcript_format.contribution_of, ...)
  _H.assert_true(is_contributed, description .. ": raised " .. tostring(contribution))
  assert_eq(vim.v.errmsg, "", description .. ": the error message")
  assert_eq(vim.fn.execute("messages"), "", description .. ": the message history")
  return contribution
end

--- Checks that a contribution is unrecognised, named by text that is not empty.
---@param contribution TranscriptContribution
---@param description string
local function assert_unrecognised(contribution, description)
  assert_eq(contribution.kind, "unrecognised", description)
  ---@cast contribution TranscriptUnrecognised
  assert_eq(type(contribution.name), "string", description .. ": the type of its name")
  _H.assert_true(contribution.name ~= "", description .. ": a name that is not empty")
end

--- Texts that are empty or blank as point 28 says of a title, sampled by
--- the cases of blank text and of a blank thought alike.
---@type string[]
local blank_texts = { "", " ", "\t", "\n", "\r", "\r\n", " \t\n\r ", "\n\n\n" }

--- Texts that are not blank, a visible character among blank space or
--- only a no-break space or a vertical tab, sampled by the same cases.
---@type string[]
local texts_that_are_not_blank = { " x ", "\n\t.\r\n", " \t\n\r!\r\n\t ", "\194\160", "\v" }

test(
  "a prompt record is the start of a turn holding its text as one text piece, "
    .. "and a change of model is unrecognised, named model_change",
  function()
    local text = 'Explain "the example" in two lines:\n\tthe first, then the second.'
    local contribution = transcript_format.contribution_of(records.prompt_record(text))
    assert_eq(contribution.kind, "turn_start", "a prompt record")
    _H.assert_deep_eq(
      contribution.pieces,
      { { kind = "text", text = text } },
      "a prompt record's pieces"
    )
    _H.assert_deep_eq(
      transcript_format.contribution_of(records.model_change()),
      { kind = "unrecognised", name = "model_change" },
      "a change of model"
    )
  end
)

test(
  "an assistant record holding text is a part of a response whose pieces are its text "
    .. "pieces, in the record's order",
  function()
    local text = "The answer, in two paragraphs:\n\nthe first,\nthen the second.\n"
    local contribution =
      transcript_format.contribution_of(records.assistant_record({ records.text_piece(text) }))
    assert_eq(contribution.kind, "response_part", "an assistant record holding one text piece")
    _H.assert_deep_eq(
      contribution.pieces,
      { { kind = "text", text = text } },
      "the pieces of an assistant record holding one text piece"
    )
    local two_texts = { "First, the plan.", "Then, the result:\n\tdone." }
    local contribution_of_two = transcript_format.contribution_of(records.assistant_record({
      records.text_piece(two_texts[1]),
      records.text_piece(two_texts[2]),
    }))
    assert_eq(contribution_of_two.kind, "response_part", "an assistant record holding two")
    _H.assert_deep_eq(
      contribution_of_two.pieces,
      { { kind = "text", text = two_texts[1] }, { kind = "text", text = two_texts[2] } },
      "the pieces of an assistant record holding two text pieces, in its order"
    )
  end
)

test(
  "a tool result record is the result of the step whose id it names, not failed, "
    .. "holding its text as one text piece",
  function()
    local call_id = "abcde_0AbCdEfGhIjKlMnOpQrStUvW"
    local text = 'example.lua:3:  local example = 2\n\tthe second line, "quoted"\n'
    local contribution =
      transcript_format.contribution_of(records.tool_result_record(call_id, text))
    assert_eq(contribution.kind, "step_result", "a tool result record")
    assert_eq(contribution.step_id, call_id, "the id of the step it answers, byte for byte")
    assert_eq(contribution.has_failed, false, "a tool result not marked as failed")
    _H.assert_deep_eq(
      contribution.pieces,
      { { kind = "text", text = text } },
      "a tool result record's pieces"
    )
  end
)

test(
  "a prompt says whether the user or an agent wrote it, whatever marks the harness added, "
    .. "and one that says neither is never the user's",
  function()
    local text = "Summarise the example file in one sentence."
    local time_text = '"timestamp":1767323045678'
    local by_the_user = contribution_of_prompt_with(text, '"attribution":"user",' .. time_text)
    assert_eq(by_the_user.kind, "turn_start", "a prompt attributed to the user")
    ---@cast by_the_user TranscriptTurnStart
    assert_eq(by_the_user.author, "user", "the author of a prompt attributed to the user")
    ---@type TranscriptContribution
    local by_an_agent = vim.tbl_extend("force", vim.deepcopy(by_the_user), { author = "agent" })
    -- The same prompt attributed to an agent and unmarked, then each mark where
    -- a real prompt carrying it has it, among the same fields.
    ---@type [string, string, TranscriptContribution][]
    local prompts_of_an_author = {
      { "attributed to an agent", '"attribution":"agent",' .. time_text, by_an_agent },
      {
        "marked as synthetic",
        time_text .. ',"synthetic":true,"attribution":"agent"',
        by_an_agent,
      },
      {
        "the user's, marked as steering",
        '"steering":true,"attribution":"user",' .. time_text,
        by_the_user,
      },
      {
        "an agent's, marked as steering",
        '"steering":true,"attribution":"agent",' .. time_text,
        by_an_agent,
      },
      {
        "with the rich form of its text",
        '"richText":[' .. vim.json.encode(text) .. '],"attribution":"user",' .. time_text,
        by_the_user,
      },
      {
        "with the message of the agent it came from",
        '"parentIrc":{"from":"example-agent","body":"Summarise the example file."},"attribution":"agent",'
          .. time_text
          .. ',"steering":true',
        by_an_agent,
      },
    }
    for _, prompt in ipairs(prompts_of_an_author) do
      _H.assert_deep_eq(
        contribution_of_prompt_with(text, prompt[2]),
        prompt[3],
        "a prompt " .. prompt[1]
      )
    end
    ---@type [string, string][]
    local prompts_of_neither = {
      { "that does not say who wrote it", time_text },
      { "attributed to null", '"attribution":null,' .. time_text },
      { "attributed to another author", '"attribution":"system",' .. time_text },
      { "attributed to the user in capitals", '"attribution":"USER",' .. time_text },
    }
    for _, prompt in ipairs(prompts_of_neither) do
      local contribution = contribution_of_prompt_with(text, prompt[2])
      _H.assert_true(
        contribution.kind ~= "turn_start" or contribution.author == "agent",
        "a prompt " .. prompt[1] .. " is not the user's: " .. vim.inspect(contribution)
      )
    end
  end
)

test(
  "a tool result record marked as failed is the result of a step that failed, its text "
    .. "carried as any other result's, and one not marked as failed or with no mark did not fail",
  function()
    local call_id = "abcde_1AbCdEfGhIjKlMnOpQrStUvW"
    local text = 'example.lua:3: attempt to index a nil value\n\tthe second line, "quoted"\n'
    local failed = transcript_format.contribution_of(
      records.tool_result_record_with_failure(call_id, text, true)
    )
    local not_failed = transcript_format.contribution_of(
      records.tool_result_record_with_failure(call_id, text, false)
    )
    local with_no_mark =
      transcript_format.contribution_of(records.tool_result_record_with_failure(call_id, text, nil))
    assert_eq(failed.kind, "step_result", "a tool result marked as failed")
    assert_eq(failed.has_failed, true, "a tool result marked as failed")
    assert_eq(not_failed.has_failed, false, "a tool result marked as not failed")
    assert_eq(with_no_mark.has_failed, false, "a tool result with no mark")
    _H.assert_deep_eq(
      failed.pieces,
      { { kind = "text", text = text } },
      "a failed tool result's pieces"
    )
    local not_failed_marked_as_failed = vim.deepcopy(not_failed)
    not_failed_marked_as_failed.has_failed = true
    _H.assert_deep_eq(failed, not_failed_marked_as_failed, "two results differing only in the mark")
  end
)

test(
  "an assistant record holding a piece of thinking is a part of a response whose pieces are "
    .. "one thought carrying its text alone, narration included, and two are two, in order",
  function()
    local text = 'The user asks for "the example";\n\tfirst read it, then answer.\n'
    local contribution = transcript_format.contribution_of(
      records.assistant_record({ records.thinking_piece(text, { { "duration", 2300 } }) })
    )
    assert_eq(contribution.kind, "response_part", "an assistant record holding one thought")
    _H.assert_deep_eq(
      contribution.pieces,
      { { kind = "thought", text = text } },
      "the pieces of an assistant record holding one piece of thinking"
    )
    local narration = "Reading the file before answering."
    _H.assert_deep_eq(
      transcript_format.contribution_of(records.assistant_record({
        records.thinking_piece(narration, { { "narration", true }, { "duration", 900 } }),
      })).pieces,
      { { kind = "thought", text = narration } },
      "the pieces of an assistant record holding a piece of thinking marked as narration"
    )
    local two_texts = { "First, what is asked.", "Then, how to answer it." }
    _H.assert_deep_eq(
      transcript_format.contribution_of(records.assistant_record({
        records.thinking_piece(two_texts[1]),
        records.thinking_piece(two_texts[2], { { "narration", true } }),
      })).pieces,
      { { kind = "thought", text = two_texts[1] }, { kind = "thought", text = two_texts[2] } },
      "the pieces of an assistant record holding two pieces of thinking, in its order"
    )
  end
)

test(
  "a prompt carries the time its message gives, as that number and not its record's, "
    .. "and a prompt whose message gives none as a number carries none",
  function()
    local text = "Summarise the example file in one sentence."
    ---@param time number?
    ---@return TranscriptTurnStart
    local function start_of_a_turn_given_at(time)
      return {
        kind = "turn_start",
        author = "user",
        time = time,
        pieces = { { kind = "text", text = text } },
      }
    end
    _H.assert_deep_eq(
      transcript_format.contribution_of(records.prompt_record(text)),
      start_of_a_turn_given_at(1767323045678),
      "a prompt whose message gives its time as 1767323045678"
    )
    -- A day later, then a minute before its record's time, 03:04:05.690Z: the
    -- record written down a minute after the prompt was given.
    for _, time in ipairs({ 1767409445678, 1767322985690 }) do
      _H.assert_deep_eq(
        contribution_of_prompt_with(text, '"attribution":"user","timestamp":' .. time),
        start_of_a_turn_given_at(time),
        "a prompt whose message gives its time as " .. time
      )
    end
    ---@type [string, string][]
    local prompts_with_no_time = {
      { "with no time", '"attribution":"user"' },
      { "whose time is null", '"attribution":"user","timestamp":null' },
      {
        "whose time is the text of the number",
        '"attribution":"user","timestamp":"1767323045678"',
      },
      { "whose time is ISO text", '"attribution":"user","timestamp":"2026-01-02T03:04:05.678Z"' },
      { "whose time is true", '"attribution":"user","timestamp":true' },
      { "whose time is a list", '"attribution":"user","timestamp":[1767323045678]' },
    }
    for _, prompt in ipairs(prompts_with_no_time) do
      _H.assert_deep_eq(
        contribution_of_prompt_with(text, prompt[2]),
        start_of_a_turn_given_at(nil),
        "a prompt " .. prompt[1]
      )
    end
  end
)

test(
  "a tool result record whose text the harness replaced with a stub is the result of a step "
    .. "holding the stub as its one text piece, failed as the record says, and nothing else",
  function()
    local call_id = "abcde_2AbCdEfGhIjKlMnOpQrStUvW"
    local stub = "(the 240 lines example_tool gave are not kept in this copy)"
    for _, has_failed in ipairs({ false, true }) do
      _H.assert_deep_eq(
        transcript_format.contribution_of(
          records.stubbed_tool_result_record(call_id, stub, has_failed)
        ),
        {
          kind = "step_result",
          step_id = call_id,
          has_failed = has_failed,
          pieces = { { kind = "text", text = stub } },
        },
        "a stubbed tool result, failed: " .. tostring(has_failed)
      )
    end
  end
)

test(
  "a tool result record holding several text pieces is the result of a step holding as many, "
    .. "in the record's order, each its text exactly, never joined, the same text twice kept twice",
  function()
    local call_id = "abcde_3AbCdEfGhIjKlMnOpQrStUvW"
    ---@type [string, string[]][]
    local results = {
      { "two text pieces", { "example.lua:3: 100% done", '\tthe second, "quoted"\n' } },
      { "three text pieces", { "First.\n", "Second.", "Third.\n" } },
      { "a piece with no line feed, then another", { "no line feed", "then another" } },
      { "two pieces with the same text", { "the same text\n", "the same text\n" } },
    }
    for _, result in ipairs(results) do
      ---@type string[]
      local pieces = {}
      ---@type TranscriptTextPiece[]
      local expected = {}
      for index, text in ipairs(result[2]) do
        pieces[index] = records.text_piece(text)
        expected[index] = { kind = "text", text = text }
      end
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.tool_result_record_holding(call_id, pieces)),
        { kind = "step_result", step_id = call_id, has_failed = false, pieces = expected },
        "a tool result holding " .. result[1]
      )
    end
  end
)

test(
  "an assistant record holding a tool call is a part of a response whose pieces are one tool "
    .. "call carrying its id, its tool and its label, and nothing streaming left beside it",
  function()
    local label = 'Reading "the example" file'
    ---@type [string, string, string, [string, any][]][]
    local calls = {
      { "with an id of 30 characters", "abcde_2AbCdEfGhIjKlMnOpQrStUvW", "read", {} },
      { "with an id of 28 characters", "abcd_0AbCdEfGhIjKlMnOpQrStUv", "read", {} },
      { "of a tool no transcript has", "abcde_3AbCdEfGhIjKlMnOpQrStUvW", "no_such_tool_0", {} },
      { "left with an index", "abcde_4AbCdEfGhIjKlMnOpQrStUvW", "read", { { "index", 1 } } },
      {
        "left with its arguments as partial text",
        "abcd_1AbCdEfGhIjKlMnOpQrStUv",
        "read",
        { { "partialArgs", '{"path":"/home/someone/projects/ex' }, { "streamIndex", 2 } },
      },
    }
    for _, call in ipairs(calls) do
      local description, id, tool, between = call[1], call[2], call[3], call[4]
      local contribution = transcript_format.contribution_of(records.assistant_record({
        records.tool_call_piece(id, tool, { { "path", "example.lua" } }, label, between),
      }))
      assert_eq(
        contribution.kind,
        "response_part",
        "an assistant record holding a call " .. description
      )
      assert_eq(
        #contribution.pieces,
        1,
        "the pieces of an assistant record holding a call " .. description
      )
      local piece = contribution.pieces[1]
      assert_eq(piece.kind, "tool_call", "the piece of a call " .. description)
      ---@cast piece TranscriptToolCallPiece
      _H.assert_deep_eq(
        piece,
        { kind = "tool_call", id = id, tool = tool, label = label, arguments = piece.arguments },
        "a call " .. description .. ", its id byte for byte and nothing streaming left beside it"
      )
      _H.assert_true(
        vim.islist(piece.arguments),
        "the arguments of a call " .. description .. ", a list"
      )
    end
  end
)

test(
  "a prompt of several text pieces is the start of a turn holding them, in the record's "
    .. "order, none joined to the next, two of the same text both kept",
  function()
    local one_piece = transcript_format.contribution_of(records.prompt_record("Read it."))
    assert_eq(one_piece.kind, "turn_start", "a prompt of one text piece")
    ---@cast one_piece TranscriptTurnStart
    ---@param texts string[]
    ---@return TranscriptContribution
    local function contribution_of_prompt_of(texts)
      ---@type string[]
      local pieces = {}
      for index, text in ipairs(texts) do
        pieces[index] = records.text_piece(text)
      end
      return transcript_format.contribution_of(records.prompt_record_holding(pieces))
    end
    ---@param texts string[]
    ---@return TranscriptTurnStart
    local function start_of_a_turn_of(texts)
      local start = vim.deepcopy(one_piece)
      start.pieces = {}
      for index, text in ipairs(texts) do
        start.pieces[index] = { kind = "text", text = text }
      end
      return start
    end
    local three_texts =
      { 'Read "the example" file', "\tthen the one beside it,", "and answer in two lines.\n" }
    _H.assert_deep_eq(
      contribution_of_prompt_of(three_texts),
      start_of_a_turn_of(three_texts),
      "a prompt of three text pieces, the first two not ending in a line feed"
    )
    local same_texts = { "Read it again.", "Read it again." }
    _H.assert_deep_eq(
      contribution_of_prompt_of(same_texts),
      start_of_a_turn_of(same_texts),
      "a prompt of two text pieces of the same text"
    )
  end
)

test(
  "a tool call's arguments whose values are text are named values, each its name and its text "
    .. "exactly, an empty text kept and text that reads as another JSON value kept as text",
  function()
    local id = "abcde_5AbCdEfGhIjKlMnOpQrStUvW"
    local label = "Running the example script"
    local script = '#!/usr/bin/env bash\nset -eu\nfor file in "$@"; do\n'
      .. "\tprintf '%s\\n' \"$file\" | sed -e 's/\\\\/\\//g'\ndone\n"
    -- Each call holds one argument: its description, its name and its text.
    ---@type [string, string, string][]
    local arguments = {
      { "a multi-line shell script ending in a line feed", "command", script },
      { "the same script with no last line feed", "command", script:sub(1, -2) },
      { "an empty text", "pattern", "" },
      { "text that reads as an object", "query", '{"a":1}' },
      { "text that reads as a number", "timeout", "12" },
      { "text that reads as true", "recursive", "true" },
      { "text that reads as null", "default", "null" },
      { "a name beginning with an underscore", "_i", "example.lua" },
      { "a name in two words, the second capitalised", "oldText", "example.lua" },
      { "a name with a capital, a space and a digit", "Path of file 2", "example.lua" },
    }
    for _, argument in ipairs(arguments) do
      local description, name, text = argument[1], argument[2], argument[3]
      _H.assert_deep_eq(
        transcript_format.contribution_of(call_holding(id, label, { { name, text } })),
        response_part_of_a_call_with(id, label, { { name = name, text = text } }),
        "a call whose one argument is " .. description
      )
    end
  end
)

test(
  "a tool result record holding an image is the result of a step holding an image piece of its "
    .. "media type and size in bytes, never its data or level of detail, in its place among text",
  function()
    local call_id = "abcde_4AbCdEfGhIjKlMnOpQrStUvW"
    ---@param size integer
    ---@return string
    local function data_of_an_image_of(size)
      ---@type string[]
      local bytes = {}
      for index = 1, size do
        bytes[index] = string.char((index * 37 + 11) % 256)
      end
      return vim.base64.encode(table.concat(bytes))
    end
    -- Its size in bytes, its media type, and the level of detail it states:
    -- the third a media type no real record has.
    ---@type [integer, string, string?][]
    local images = {
      { 1, "image/png" },
      { 2, "image/webp" },
      { 3, "image/x-example-type" },
      { 3000, "image/png", "high" },
    }
    for _, image in ipairs(images) do
      local data = data_of_an_image_of(image[1])
      _H.assert_deep_eq(
        transcript_format.contribution_of(
          records.tool_result_record_holding(
            call_id,
            { records.image_piece(data, image[2], image[3]) }
          )
        ),
        {
          kind = "step_result",
          step_id = call_id,
          has_failed = false,
          pieces = { { kind = "image", media_type = image[2], size_in_bytes = image[1] } },
        },
        "a tool result holding an image of "
          .. image[1]
          .. " bytes, its data ending "
          .. data:sub(-4)
      )
    end
    _H.assert_deep_eq(
      transcript_format.contribution_of(records.tool_result_record_holding(call_id, {
        records.text_piece("Before the image."),
        records.image_piece(data_of_an_image_of(3), "image/png"),
        records.text_piece("After the image.\n"),
      })).pieces,
      {
        { kind = "text", text = "Before the image." },
        { kind = "image", media_type = "image/png", size_in_bytes = 3 },
        { kind = "text", text = "After the image.\n" },
      },
      "a tool result holding text, an image, then text"
    )
  end
)

test(
  "a prompt stored as plain text is the start of a turn holding that text as one text "
    .. "piece, as the same prompt stored as a list of one text piece is",
  function()
    ---@type string[]
    local texts = {
      "Read the example file.",
      'First line, "quoted",\n\tsecond line ] with 100% of it,\n\nand a last line.\n',
    }
    for _, text in ipairs(texts) do
      local description = string.format("a prompt of the plain text %q", text)
      local contribution =
        transcript_format.contribution_of(records.prompt_record_of_plain_text(text))
      _H.assert_deep_eq(
        contribution.pieces,
        { { kind = "text", text = text } },
        description .. ", its text one piece exactly"
      )
      _H.assert_deep_eq(
        contribution,
        transcript_format.contribution_of(records.prompt_record(text)),
        description .. ", as the same prompt stored as a list of one text piece"
      )
    end
  end
)

test(
  "a tool call's arguments whose values are not text are named values carried as JSON text "
    .. "on one line, a whole number as one, [] and {} kept apart, nested values kept",
  function()
    local id = "abcde_6AbCdEfGhIjKlMnOpQrStUvW"
    local label = "Running the example tool"
    -- Each call holds one argument: its description, its name, its value and
    -- the JSON text it is carried as.
    ---@type [string, string, any, string][]
    local arguments = {
      { "a whole number", "timeout", 60, "60" },
      { "a number with a fraction", "ratio", 1.5, "1.5" },
      { "true", "recursive", true, "true" },
      { "false", "hidden", false, "false" },
      { "null", "limit", vim.NIL, "null" },
      { "an empty list", "paths", {}, "[]" },
      { "an empty object", "env", vim.empty_dict(), "{}" },
      {
        "a list holding text, a number, null, a list and an object",
        "ops",
        { 'first line\nsecond "quoted"', 2, vim.NIL, { true }, { path = "a\\b" } },
        '["first line\\nsecond \\"quoted\\"",2,null,[true],{"path":"a\\\\b"}]',
      },
      {
        "an object holding an empty list, an empty object and text",
        "options",
        { list = {}, object = vim.empty_dict(), note = "one\ntwo" },
        '{"list":[],"note":"one\\ntwo","object":{}}',
      },
    }
    for _, argument in ipairs(arguments) do
      local description, name, value, json = argument[1], argument[2], argument[3], argument[4]
      local contribution =
        transcript_format.contribution_of(call_holding(id, label, { { name, value } }))
      _H.assert_deep_eq(
        contribution,
        response_part_of_a_call_with(id, label, { { name = name, json = json } }),
        "a call whose one argument is " .. description
      )
      _H.assert_deep_eq(
        vim.json.decode(json),
        value,
        "the JSON text of " .. description .. ", decoded"
      )
      _H.assert_nil(json:find("\n", 1, true), "the JSON text of " .. description .. ", one line")
    end
    local infinite, substitutions =
      call_holding(id, label, { { "timeout", 0 } }):gsub('"timeout":0', '"timeout":1e400', 1)
    assert_eq(substitutions, 1, "the number the encoder refuses stands in the call's arguments")
    assert_eq(
      transcript_format.contribution_of(infinite).kind,
      "response_part",
      "a call whose one argument is a number the encoder refuses"
    )
  end
)

test(
  "a compaction record is a compaction carrying its summary exactly, its line feeds "
    .. "included, whether its short summary is text or null",
  function()
    ---@type string[]
    local summaries = {
      '## Goal\nRead the example file.\n\n## Done\n\t- read it, "quoted"',
      "## Goal\nRead the example file.\n",
    }
    for _, summary in ipairs(summaries) do
      local contribution =
        transcript_format.contribution_of(records.compaction_record(summary, "Read the file."))
      assert_eq(contribution.kind, "compaction", "a compaction record")
      ---@cast contribution TranscriptCompaction
      assert_eq(contribution.summary, summary, "its summary exactly")
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.compaction_record(summary, nil)),
        contribution,
        "a compaction record whose short summary is null"
      )
    end
  end
)

test(
  "a tool result record holding an image stored outside it is the result of a step holding an "
    .. "image piece of its media type and no size, as is one whose data is not base64, and "
    .. "interpreting it opens no file",
  function()
    local call_id = "abcde_6AbCdEfGhIjKlMnOpQrStUvW"
    ---@type TranscriptContribution
    local with_no_size = {
      kind = "step_result",
      step_id = call_id,
      has_failed = false,
      pieces = { { kind = "image", media_type = "image/webp" } },
    }
    -- Each image piece with what its data is: a reference to the store, then
    -- data that is not base64 text in other ways.
    ---@type [string, string][]
    local images = {
      { "a reference to the store", records.stored_image_piece("image/webp") },
      { "empty", records.image_piece("", "image/webp") },
      { "holding a space", records.image_piece("AAAA AAA", "image/webp") },
      { "holding a line feed", records.image_piece("AAAA\nAAA", "image/webp") },
      { "holding an exclamation mark", records.image_piece("AAA!", "image/webp") },
      { "holding an asterisk", records.image_piece("AA*A", "image/webp") },
      { "holding padding before its end", records.image_piece("AA=A", "image/webp") },
      { "padding alone", records.image_piece("====", "image/webp") },
      { "five characters long", records.image_piece("AAAAA", "image/webp") },
    }
    for _, image in ipairs(images) do
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.tool_result_record_holding(call_id, { image[2] })),
        with_no_size,
        "a tool result holding an image whose data is " .. image[1]
      )
    end

    -- Asked again, of a copy loaded by path while every way to a file's
    -- bytes or size is guarded: Lua's files, libuv by both its names and the
    -- editor's functions. Each guard is replaced through its owner seen as a
    -- table of names (AGENTS.md, stubs of runtime functions).
    local stored_image_record =
      records.tool_result_record_holding(call_id, { records.stored_image_piece("image/webp") })
    ---@type string[]
    local touches = {}
    --- A stand-in for one way to a file: reading a field of it is kept in
    --- `touches` under its name and raises, so that a touch the module
    --- catches is still seen.
    ---@param name string
    ---@return table
    local function guard(name)
      return setmetatable({}, {
        ---@param _ table
        ---@param key any
        __index = function(_, key)
          touches[#touches + 1] = name .. "." .. tostring(key)
          error("the module touched " .. name .. "." .. tostring(key), 2)
        end,
      })
    end
    local globals = _G --[[@as table<string, any>]]
    local editor = vim --[[@as table<string, any>]]
    local real_io, real_uv, real_loop, real_fn = globals.io, editor.uv, editor.loop, editor.fn
    globals.io, editor.uv, editor.loop, editor.fn =
      guard("io"), guard("vim.uv"), guard("vim.loop"), guard("vim.fn")
    local is_given, contribution_or_error = pcall(function()
      ---@module "andrew.jsonl.transcript_format"
      local guarded_copy = dofile(module_path)
      return guarded_copy.contribution_of(stored_image_record)
    end)
    -- Put back before anything is asserted, as the helpers that assert raise.
    globals.io, editor.uv, editor.loop, editor.fn = real_io, real_uv, real_loop, real_fn
    _H.assert_deep_eq(touches, {}, "the ways to a file interpreting a stored image touched")
    _H.assert_true(
      is_given,
      "with every way to a file guarded: " .. tostring(contribution_or_error)
    )
    _H.assert_deep_eq(
      contribution_or_error,
      with_no_size,
      "a tool result holding a stored image, with every way to a file guarded"
    )

    -- Each image piece with what its data is: missing, then not text.
    ---@type [string, string][]
    local images_without_text = {
      { "missing", records.object({ { "type", "image" }, { "mimeType", "image/webp" } }) },
    }
    ---@type [string, any][]
    local data_not_text = {
      { "null", vim.NIL },
      { "a number", 12 },
      { "true", true },
      { "a list", { "AQ==" } },
      { "an object", { data = "AQ==" } },
    }
    for _, data in ipairs(data_not_text) do
      images_without_text[#images_without_text + 1] =
        { data[1], records.image_piece(data[2], "image/webp") }
    end
    for _, image in ipairs(images_without_text) do
      local is_contributed, contribution_or_raised = pcall(
        transcript_format.contribution_of,
        records.tool_result_record_holding(call_id, { image[2] })
      )
      _H.assert_true(
        is_contributed,
        "a tool result holding an image whose data is "
          .. image[1]
          .. ": "
          .. tostring(contribution_or_raised)
      )
    end
  end
)

test(
  "a session header gives facts about the session stating its working directory exactly, "
    .. "not its id or version, and one with none as text states none",
  function()
    local field = records.session_header_fields(3)
    local contribution = facts_of_session_header(records.session_header(3), "a session header")
    assert_eq(contribution.working_directory, field.cwd[2], "its working directory exactly")
    ---@type table<string, any>
    local stated = contribution
    for key, value in pairs(stated) do
      _H.assert_true(
        value ~= field.id[2] and value ~= field.version[2],
        "the header's id or version is not stated, as " .. key
      )
    end
    ---@type [string, [string, any][]][]
    local headers_with_no_working_directory = {
      { "with no working directory", { field.type, field.version, field.id, field.timestamp } },
    }
    for _, value in ipairs({ vim.NIL, 3, true, { "/home/someone" }, { path = "/home/someone" } }) do
      headers_with_no_working_directory[#headers_with_no_working_directory + 1] = {
        "whose working directory is " .. vim.json.encode(value),
        { field.type, field.version, field.id, field.timestamp, { "cwd", value } },
      }
    end
    for _, header in ipairs(headers_with_no_working_directory) do
      local facts =
        facts_of_session_header(records.object(header[2]), "a session header " .. header[1])
      _H.assert_nil(
        facts.working_directory,
        "the working directory of a session header " .. header[1]
      )
    end
  end
)

test(
  "a tool call's arguments are in alphabetical order of name, by its bytes, whatever order "
    .. "the record writes them in, text and JSON arguments sorted together, none changed",
  function()
    local id = "abcde_7AbCdEfGhIjKlMnOpQrStUvW"
    local label = "Running the example tool"
    -- Each call: its description, its arguments as the record writes them,
    -- each its name and value in that order, and the arguments it carries.
    ---@type [string, [string, any][], TranscriptArgument[]][]
    local calls = {
      {
        "zeta, alpha, middle",
        { { "zeta", "first" }, { "alpha", "second" }, { "middle", "third" } },
        {
          { name = "alpha", text = "second" },
          { name = "middle", text = "third" },
          { name = "zeta", text = "first" },
        },
      },
      {
        "names beginning with a small letter, the underscore, a capital and a digit",
        { { "alpha", "first" }, { "_under", "second" }, { "Zeta", "third" }, { "2nd", "fourth" } },
        {
          { name = "2nd", text = "fourth" },
          { name = "Zeta", text = "third" },
          { name = "_under", text = "second" },
          { name = "alpha", text = "first" },
        },
      },
      {
        "text and JSON arguments mixed",
        {
          { "timeout", 60 },
          { "path", "example.lua" },
          { "recursive", true },
          { "i", "Listing the example files" },
          { "env", vim.empty_dict() },
          { "command", "ls -la\n" },
          { "limit", vim.NIL },
          { "_i", "example" },
        },
        {
          { name = "_i", text = "example" },
          { name = "command", text = "ls -la\n" },
          { name = "env", json = "{}" },
          { name = "i", text = "Listing the example files" },
          { name = "limit", json = "null" },
          { name = "path", text = "example.lua" },
          { name = "recursive", json = "true" },
          { name = "timeout", json = "60" },
        },
      },
    }
    for _, call in ipairs(calls) do
      local description, written, carried = call[1], call[2], call[3]
      local contribution = transcript_format.contribution_of(call_holding(id, label, written))
      _H.assert_deep_eq(
        contribution,
        response_part_of_a_call_with(id, label, carried),
        "a call whose record writes its arguments as " .. description
      )
      ---@type [string, any][]
      local written_in_reverse = {}
      for index = #written, 1, -1 do
        written_in_reverse[#written_in_reverse + 1] = written[index]
      end
      _H.assert_deep_eq(
        transcript_format.contribution_of(call_holding(id, label, written_in_reverse)),
        contribution,
        "a call whose record writes its arguments as " .. description .. ", in reverse"
      )
    end
  end
)

test(
  "a tool call's label is not repeated among its arguments: an argument whose value is text "
    .. "equal to it is left out, whatever its name, and every other argument is kept, in order",
  function()
    local id = "abcde_8AbCdEfGhIjKlMnOpQrStUvW"
    local label = "Reading the example file"
    -- Each call: its description, its label, its arguments as the record
    -- writes them, each its name and value in that order, and the arguments
    -- it carries.
    ---@type [string, string, [string, any][], TranscriptArgument[]][]
    local calls = {
      {
        "the label also as its argument i, among others",
        label,
        {
          { "zeta", "last" },
          { "i", label },
          { "command", "cat example.lua\n" },
          { "timeout", 60 },
          { "alpha", "first" },
        },
        {
          { name = "alpha", text = "first" },
          { name = "command", text = "cat example.lua\n" },
          { name = "timeout", json = "60" },
          { name = "zeta", text = "last" },
        },
      },
      {
        "the label also as its argument _i",
        label,
        { { "path", "example.lua" }, { "_i", label } },
        { { name = "path", text = "example.lua" } },
      },
      {
        "the label also as its argument title",
        label,
        { { "code", "print(1)" }, { "title", label } },
        { { name = "code", text = "print(1)" } },
      },
      {
        "the label as two of its arguments",
        label,
        { { "i", label }, { "path", "example.lua" }, { "_i", label } },
        { { name = "path", text = "example.lua" } },
      },
      {
        "only the label as an argument",
        label,
        { { "i", label } },
        {},
      },
      {
        "an i holding the label and more",
        label,
        { { "i", label .. ", then the next" } },
        { { name = "i", text = label .. ", then the next" } },
      },
      {
        "an i that is the label in other case",
        label,
        { { "i", label:lower() } },
        { { name = "i", text = label:lower() } },
      },
      {
        "an i that is the label after a space",
        label,
        { { "i", " " .. label } },
        { { name = "i", text = " " .. label } },
      },
      {
        "an i that is the label before a space",
        label,
        { { "i", label .. " " } },
        { { name = "i", text = label .. " " } },
      },
      {
        "an i that is a list holding the label",
        label,
        { { "i", { label } } },
        { { name = "i", json = '["Reading the example file"]' } },
      },
      {
        "an i that is an object holding the label",
        label,
        { { "i", { i = label } } },
        { { name = "i", json = '{"i":"Reading the example file"}' } },
      },
      {
        "an i that is the number its label reads as",
        "60",
        { { "i", 60 } },
        { { name = "i", json = "60" } },
      },
      {
        "an i that is true, its label true",
        "true",
        { { "i", true } },
        { { name = "i", json = "true" } },
      },
      {
        "an i that is null, its label null",
        "null",
        { { "i", vim.NIL } },
        { { name = "i", json = "null" } },
      },
    }
    for _, call in ipairs(calls) do
      local description, call_label, written, carried = call[1], call[2], call[3], call[4]
      _H.assert_deep_eq(
        transcript_format.contribution_of(call_holding(id, call_label, written)),
        response_part_of_a_call_with(id, call_label, carried),
        "a call with " .. description
      )
    end
  end
)

test(
  "a session header states when the session started in milliseconds since the Unix epoch, "
    .. "whatever the machine's time zone, and one whose time is in any other form states none",
  function()
    local field = records.session_header_fields(3)
    ---@param header_fields [string, any][]
    ---@param description string
    ---@return TranscriptSessionFacts
    local function facts_of(header_fields, description)
      local facts = facts_of_session_header(records.object(header_fields), description)
      assert_eq(facts.working_directory, field.cwd[2], "the working directory of " .. description)
      return facts
    end
    ---@param timestamp any
    ---@return TranscriptSessionFacts
    local function facts_of_a_header_started_at(timestamp)
      return facts_of(
        { field.type, field.version, field.id, { "timestamp", timestamp }, field.cwd },
        "a session header whose time is " .. vim.json.encode(timestamp)
      )
    end

    -- Each time with the instant it is, asked with the machine's zone, then
    -- with a zone east and one west of Greenwich, put back before anything
    -- is asserted, as the helpers that assert raise.
    ---@type [string, number][]
    local starts = {
      { "2026-01-02T03:04:05.678Z", 1767323045678 },
      { "1970-01-01T00:00:00.000Z", 0 },
      { "2000-03-01T00:00:00.000Z", 951868800000 },
      { "2024-02-29T23:59:59.999Z", 1709251199999 },
      { "2026-12-31T23:59:59.999Z", 1798761599999 },
    }
    ---@type string[]
    local zones = { "JST-9", "HST10" }
    for _, start in ipairs(starts) do
      assert_eq(facts_of_a_header_started_at(start[1]).start_time, start[2], start[1])
    end
    local machine_zone = vim.env.TZ
    ---@type table<string, any>
    local start_times_in_zone = {}
    local is_asked, error_raised = pcall(function()
      for _, zone in ipairs(zones) do
        vim.env.TZ = zone
        for _, start in ipairs(starts) do
          start_times_in_zone[start[1] .. " in " .. zone] =
            facts_of_a_header_started_at(start[1]).start_time
        end
      end
    end)
    vim.env.TZ = machine_zone
    _H.assert_true(is_asked, "with the time zone set: " .. tostring(error_raised))
    for _, zone in ipairs(zones) do
      for _, start in ipairs(starts) do
        local asked = start[1] .. " in " .. zone
        assert_eq(start_times_in_zone[asked], start[2], asked)
      end
    end

    for _, timestamp in ipairs({
      "2026-01-02T03:04:05.678",
      "2026-01-02T03:04:05.678+01:00",
      "2026-01-02",
      1767323045678,
      "2026-13-02T03:04:05.678Z",
    }) do
      _H.assert_nil(
        facts_of_a_header_started_at(timestamp).start_time,
        "the start time of a session header whose time is " .. vim.json.encode(timestamp)
      )
    end
    local facts_with_no_time =
      facts_of({ field.type, field.version, field.id, field.cwd }, "a session header with no time")
    _H.assert_nil(facts_with_no_time.start_time, "the start time of a session header with no time")
  end
)

test(
  "a prompt holding an image is the start of a turn holding the piece the same image gives "
    .. "in a result, in its place among text, and one holding only an image holds that piece",
  function()
    local call_id = "abcde_7AbCdEfGhIjKlMnOpQrStUvW"
    -- Each image with what its data is and the piece it gives in a result:
    -- three bytes in the record, then a reference to the harness's store.
    ---@type [string, string, TranscriptImagePiece][]
    local images = {
      {
        "in the record",
        records.image_piece(vim.base64.encode("abc"), "image/png"),
        { kind = "image", media_type = "image/png", size_in_bytes = 3 },
      },
      {
        "a reference to the store",
        records.stored_image_piece("image/webp"),
        { kind = "image", media_type = "image/webp" },
      },
    }
    local one_piece = transcript_format.contribution_of(records.prompt_record("Read it."))
    assert_eq(one_piece.kind, "turn_start", "a prompt of one text piece")
    ---@cast one_piece TranscriptTurnStart
    ---@param pieces TranscriptPiece[]
    ---@return TranscriptTurnStart
    local function start_of_a_turn_holding(pieces)
      local start = vim.deepcopy(one_piece)
      start.pieces = pieces
      return start
    end
    for _, image in ipairs(images) do
      local description, image_piece, piece_in_a_result = image[1], image[2], image[3]
      _H.assert_deep_eq(
        transcript_format.contribution_of(
          records.tool_result_record_holding(call_id, { image_piece })
        ).pieces,
        { piece_in_a_result },
        "a tool result holding an image whose data is " .. description
      )
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.prompt_record_holding({
          records.text_piece("Before the image."),
          image_piece,
          records.text_piece("After the image.\n"),
        })),
        start_of_a_turn_holding({
          { kind = "text", text = "Before the image." },
          piece_in_a_result,
          { kind = "text", text = "After the image.\n" },
        }),
        "a prompt of text, an image whose data is " .. description .. ", then text"
      )
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.prompt_record_holding({ image_piece })),
        start_of_a_turn_holding({ piece_in_a_result }),
        "a prompt holding only an image whose data is " .. description
      )
    end
  end
)

test(
  "a tool call stored with no intent takes its label from its argument i, else _i, when that "
    .. "is text, and one with an intent, or with neither argument as text, does not",
  function()
    local id = "abcde_9AbCdEfGhIjKlMnOpQrStUvW"
    local label = "Reading the example file"
    -- Each call: its description, its intent (nil for none), its arguments as
    -- the record writes them, each its name and value in that order, its
    -- label (nil for none) and the arguments it carries.
    ---@type { description: string, intent: string?, written: [string, any][], label: string?, carried: TranscriptArgument[] }[]
    local calls = {
      {
        description = "no intent and its label as i",
        written = { { "path", "example.lua" }, { "i", label } },
        label = label,
        carried = { { name = "path", text = "example.lua" } },
      },
      {
        description = "no intent and its label as _i",
        written = { { "path", "example.lua" }, { "_i", label } },
        label = label,
        carried = { { name = "path", text = "example.lua" } },
      },
      {
        description = "no intent, i and an _i that says something else",
        written = { { "_i", "Something else" }, { "i", label } },
        label = label,
        carried = { { name = "_i", text = "Something else" } },
      },
      {
        description = "no intent, i and an _i equal to it",
        written = { { "_i", label }, { "i", label } },
        label = label,
        carried = {},
      },
      {
        description = "no intent and neither",
        written = { { "title", label }, { "path", "example.lua" } },
        carried = {
          { name = "path", text = "example.lua" },
          { name = "title", text = label },
        },
      },
      {
        description = "an intent and an i that says something else",
        intent = label,
        written = { { "i", "Something else" } },
        label = label,
        carried = { { name = "i", text = "Something else" } },
      },
      {
        description = "no intent and an i that is a number",
        written = { { "i", 60 } },
        carried = { { name = "i", json = "60" } },
      },
      {
        description = "no intent and an i that is null",
        written = { { "i", vim.NIL } },
        carried = { { name = "i", json = "null" } },
      },
      {
        description = "no intent and an i that is a list holding text",
        written = { { "i", { label } } },
        carried = { { name = "i", json = '["Reading the example file"]' } },
      },
      {
        description = "no intent, an i that is true and _i",
        written = { { "i", true }, { "_i", label } },
        label = label,
        carried = { { name = "i", json = "true" } },
      },
    }
    for _, call in ipairs(calls) do
      _H.assert_deep_eq(
        transcript_format.contribution_of(call_holding(id, call.intent, call.written)),
        response_part_of_a_call_with(id, call.label, call.carried),
        "a call with " .. call.description
      )
    end
  end
)

test(
  "a session header names the session that started it exactly as it gives it, by a path or "
    .. "an id, a forked one too with no trigger carried, only the parent of a continued one, "
    .. "and one naming none states none",
  function()
    local field = records.session_header_fields(3)
    local parent_path = records.parent_session_file()
    local parent_id = "00000000-0000-4000-8000-000000000000"
    for _, parent in ipairs({ parent_path, parent_id }) do
      local description = "a session header whose parent is " .. parent
      local facts =
        facts_of_session_header(records.session_header(3, { session = parent }), description)
      assert_eq(facts.started_by, parent, "the session that started " .. description)
      _H.assert_deep_eq(
        facts_of_session_header(
          records.session_header(3, { session = parent, fork_trigger = "example" }),
          "a forked " .. description
        ),
        facts,
        "the facts of a forked " .. description .. ", its trigger not carried"
      )
    end

    _H.assert_nil(
      facts_of_session_header(records.session_header(3), "a session header naming no parent").started_by,
      "the session that started a session header naming no parent"
    )

    local continued_session = "00000000-0000-4000-8000-00000000000f"
    local continued = facts_of_session_header(
      records.object({
        field.type,
        field.id,
        field.timestamp,
        { "parentSession", parent_id },
        { "continuationOf", continued_session },
        field.version,
        field.cwd,
      }),
      "a continued session's header"
    )
    assert_eq(continued.started_by, parent_id, "the session that started a continued session")
    _H.assert_deep_eq(
      continued,
      facts_of_session_header(
        records.object({
          field.type,
          field.id,
          field.timestamp,
          { "parentSession", parent_id },
          field.version,
          field.cwd,
        }),
        "the same header continuing none"
      ),
      "the facts of a continued session's header, the session it continues not carried"
    )
  end
)

test(
  "a record of a type no other case covers is unrecognised, named by its type exactly, "
    .. "and one whose type only resembles a covered one is named as written",
  function()
    -- Each record with the type it is named by.
    ---@type [string, string][]
    local typed_records = {
      {
        "custom",
        records.object({
          { "type", "custom" },
          { "customType", "example-extension-state" },
          { "data", { count = 1 } },
          { "id", "00000010" },
          { "parentId", "0000000f" },
          { "timestamp", "2026-01-02T03:04:10.000Z" },
          runtime,
        }),
      },
      {
        "custom_message",
        records.object({
          { "type", "custom_message" },
          { "customType", "example-notice" },
          { "content", "A notice the harness showed the user." },
          { "display", true },
          { "details", { source = "example" } },
          { "attribution", "user" },
          { "id", "00000010" },
          { "parentId", "0000000f" },
          { "timestamp", "2026-01-02T03:04:10.000Z" },
          runtime,
        }),
      },
      {
        "model_usage",
        record_of_type("model_usage", {
          runtime,
          { "purpose", "title" },
          { "api", "example-api" },
          { "provider", "example-provider" },
          { "model", "example-model" },
          { "usage", { input = 12, output = 34 } },
          { "stopReason", "stop" },
          { "duration", 900 },
          { "ttft", 300 },
          { "completion", { text = "An example title" } },
        }),
      },
      { "model_change", records.model_change() },
      {
        "session_init",
        record_of_type("session_init", {
          runtime,
          { "systemPrompt", "You are an example agent." },
          { "task", "Read the example file." },
          { "tools", { "read", "edit" } },
          { "mountedTools", { "read" } },
          { "agent", "example-agent" },
          { "resolvedModel", "example-provider/example-model" },
          { "readOnly", false },
          { "spawns", "example-agent" },
        }),
      },
      { "thinking_level_change", records.thinking_level_change() },
      {
        "credential_pin",
        record_of_type(
          "credential_pin",
          { runtime, { "provider", "example-provider" }, { "hash", "0123456789abcdef" } }
        ),
      },
      {
        "service_tier_change",
        record_of_type("service_tier_change", { runtime, { "serviceTier", vim.NIL } }),
      },
      {
        "ttsr_injection",
        record_of_type("ttsr_injection", { runtime, { "injectedRules", { "example-rule" } } }),
      },
      {
        "mode_change",
        record_of_type("mode_change", { { "mode", "plan" }, { "data", { reason = "example" } } }),
      },
      { "reset_boundary", record_of_type("reset_boundary", {}) },
      { "example_type", record_of_type("example_type", { runtime }) },
      { "Message", records.record_with_type(records.prompt_record("Read it."), "Message") },
      {
        "compactions",
        records.record_with_type(records.compaction_record("A summary.\n"), "compactions"),
      },
      {
        "title ",
        records.record_with_type(records.title_record("An example title"), "title "),
      },
      {
        "session_header",
        records.record_with_type(records.session_header(3), "session_header"),
      },
    }
    for _, typed_record in ipairs(typed_records) do
      local record_type, record_text = typed_record[1], typed_record[2]
      _H.assert_deep_eq(
        transcript_format.contribution_of(record_text),
        { kind = "unrecognised", name = record_type },
        "a record of the type " .. vim.json.encode(record_type)
      )
    end
  end
)

test(
  "a tool call with no arguments carries an empty list of them, as does one whose only argument "
    .. "is its label, and one whose arguments are missing or not an object gets a contribution",
  function()
    local id = "abcde_0BcDeFgHiJkLmNoPqRsTuVwX"
    local label = "Listing the example directory"
    -- Each call: its description, its intent (nil for none) and its
    -- arguments as the record writes them.
    ---@type { description: string, intent: string?, written: [string, any][] }[]
    local calls = {
      { description = "the empty object as its arguments", intent = label, written = {} },
      { description = "only its label as i", intent = label, written = { { "i", label } } },
      { description = "no intent and only its label as i", written = { { "i", label } } },
    }
    for _, call in ipairs(calls) do
      local contribution =
        transcript_format.contribution_of(call_holding(id, call.intent, call.written))
      _H.assert_deep_eq(
        contribution,
        response_part_of_a_call_with(id, label, {}),
        "a call with " .. call.description
      )
      local piece = contribution.pieces[1]
      ---@cast piece TranscriptToolCallPiece
      _H.assert_true(
        vim.islist(piece.arguments),
        "the arguments of a call with " .. call.description .. ", a list"
      )
    end
    ---@type [string, string][]
    local replacements = {
      { "no arguments field", "" },
      { "null as its arguments", ',"arguments":null' },
      { "an empty list as its arguments", ',"arguments":[]' },
      { "a list as its arguments", ',"arguments":["example.lua"]' },
      { "text as its arguments", ',"arguments":"example.lua"' },
    }
    -- The label of a call with no intent is looked for among its
    -- arguments, so each replacement is asked of both.
    ---@type { naming: string, intent: string? }[]
    local intents = { { naming = "an intent", intent = label }, { naming = "no intent" } }
    for _, intent in ipairs(intents) do
      local with_no_arguments = call_holding(id, intent.intent, {})
      for _, replacement in ipairs(replacements) do
        local described = "a call with " .. intent.naming .. " and " .. replacement[1]
        local record, substitutions = with_no_arguments:gsub(',"arguments":{}', replacement[2], 1)
        assert_eq(substitutions, 1, "the arguments replaced in " .. described)
        local is_contributed, contribution_or_raised =
          pcall(transcript_format.contribution_of, record)
        _H.assert_true(is_contributed, described .. ": " .. tostring(contribution_or_raised))
      end
    end
  end
)

test(
  "a message of a role neither the user's, the assistant's nor a tool result's is "
    .. "unrecognised, named `message`, its role compared exactly, "
    .. "and a malformed one raises nothing",
  function()
    -- Each record a role is written into, with what it is.
    ---@type [string, string][]
    local message_records = {
      { "a prompt", records.prompt_record("Read the example file.") },
      {
        "an assistant record",
        records.assistant_record({ records.text_piece("I read the example file.") }),
      },
      {
        "a tool result record",
        records.tool_result_record("abcde_8AbCdEfGhIjKlMnOpQrStUvW", "The example file's text."),
      },
    }
    ---@type string[]
    local other_roles = {
      "developer",
      "fileMention",
      "custom",
      "bashExecution",
      "example_role",
      "User",
      "assistant ",
      "toolresult",
    }
    for _, role in ipairs(other_roles) do
      for _, message_record in ipairs(message_records) do
        _H.assert_deep_eq(
          transcript_format.contribution_of(
            records.message_record_with_role(message_record[2], role)
          ),
          { kind = "unrecognised", name = "message" },
          message_record[1] .. " whose role is " .. vim.json.encode(role)
        )
      end
    end

    _H.assert_deep_eq(
      transcript_format.contribution_of(
        records.message_record_with_role(
          records.prompt_record_with_fields_after_its_content_written(
            "Read the example file.",
            '"attribution":"agent","timestamp":1767323045678,"synthetic":true'
          ),
          "developer"
        )
      ),
      { kind = "unrecognised", name = "message" },
      "a developer message holding text, attributed to an agent"
    )

    local prompt = records.prompt_record("Read the example file.")
    -- Each malformed message record with what is wrong with it.
    ---@type [string, string][]
    local malformed_records = {
      { "no message", record_of_type("message", { runtime }) },
      {
        "a message that is null",
        record_of_type("message", { runtime, { "message", vim.NIL } }),
      },
      {
        "a message that is text",
        record_of_type("message", { runtime, { "message", "user" } }),
      },
      { "a message that is a number", record_of_type("message", { runtime, { "message", 3 } }) },
      {
        "a message that is a list",
        record_of_type("message", { runtime, { "message", { "user" } } }),
      },
      { "no role", records.message_record_with_role(prompt, nil) },
    }
    ---@type [string, any][]
    local roles_not_text = {
      { "null", vim.NIL },
      { "a number", 3 },
      { "true", true },
      { "a list", { "user" } },
      { "an object", { role = "user" } },
    }
    for _, role in ipairs(roles_not_text) do
      malformed_records[#malformed_records + 1] =
        { "a role that is " .. role[1], records.message_record_with_role(prompt, role[2]) }
    end
    for _, malformed_record in ipairs(malformed_records) do
      local is_contributed, contribution_or_raised =
        pcall(transcript_format.contribution_of, malformed_record[2])
      _H.assert_true(
        is_contributed,
        "a message record with " .. malformed_record[1] .. ": " .. tostring(contribution_or_raised)
      )
    end
  end
)

test(
  "a session header carrying a title states it exactly beside its other facts, nothing of "
    .. "who set it, and one with no title, a blank one or one not text states none",
  function()
    local field = records.session_header_fields(3)
    local title = ' The "example" title:\tcaf\195\169 \226\128\148 done '
    ---@param description string what follows "a session header " in the check's name
    ---@param title_fields [string, any][] the fields after its working directory
    ---@return TranscriptSessionFacts
    local function facts_of_a_header_with(description, title_fields)
      ---@type [string, any][]
      local fields = { field.type, field.version, field.id, field.timestamp, field.cwd }
      vim.list_extend(fields, title_fields)
      return facts_of_session_header(records.object(fields), "a session header " .. description)
    end
    local facts =
      facts_of_a_header_with("carrying a title", { { "title", title }, { "titleSource", "auto" } })
    _H.assert_deep_eq(facts, {
      kind = "session_facts",
      title = title,
      start_time = 1767323045678,
      working_directory = field.cwd[2],
    }, "the facts of a session header carrying a title")

    ---@type [string, [string, any][]][]
    local sources = {
      { "set by the user", { { "title", title }, { "titleSource", "user" } } },
      { "set by no one named", { { "title", title } } },
    }
    for _, source in ipairs(sources) do
      _H.assert_deep_eq(
        facts_of_a_header_with("whose title is " .. source[1], source[2]),
        facts,
        "the facts of a session header whose title is " .. source[1] .. ", who set it not carried"
      )
    end

    local parent = records.parent_session_file()
    _H.assert_deep_eq(
      facts_of_session_header(
        records.object({
          field.type,
          field.version,
          field.id,
          { "title", title },
          { "titleSource", "auto" },
          field.timestamp,
          field.cwd,
          { "parentSession", parent },
        }),
        "a session header with its title before its time"
      ),
      vim.tbl_extend("error", facts, { started_by = parent }),
      "the facts of a session header with its title before its time, naming a parent"
    )

    ---@type [string, [string, any][]][]
    local headers_with_no_title = {
      { "with no title", {} },
    }
    for _, value in ipairs({ "", " ", " \t\n\r ", vim.NIL, 3, true, { title }, { text = title } }) do
      headers_with_no_title[#headers_with_no_title + 1] = {
        "whose title is " .. vim.json.encode(value),
        { { "title", value } },
      }
    end
    for _, header in ipairs(headers_with_no_title) do
      local facts_with_no_title = facts_of_a_header_with(header[1], header[2])
      _H.assert_nil(facts_with_no_title.title, "the title of a session header " .. header[1])
      assert_eq(
        facts_with_no_title.working_directory,
        field.cwd[2],
        "the working directory of a session header " .. header[1]
      )
    end

    for _, kept in ipairs({ "\194\160", "\v" }) do
      local description = "whose title is " .. vim.json.encode(kept)
      assert_eq(
        facts_of_a_header_with(description, { { "title", kept } }).title,
        kept,
        "the title of a session header " .. description
      )
    end
  end
)

test(
  "an assistant record holding thoughts, text and tool calls is a part of a response holding "
    .. "them in the record's order, each call its own, two equal pieces both kept",
  function()
    local first_thought = "First, find where the example file is read."
    local second_thought = "It is read in one place only; say where."
    local first_text = "Reading the example file and listing its directory.\n"
    local last_text = "The example file is read once, in example.lua, line 3."
    -- Each piece the records below hold, by name: the piece as a record
    -- writes it, then the piece of a response it is. The three calls differ
    -- in id (both shapes of a real one's), tool, label and every argument,
    -- text and other values alike, so that a call given another's is told
    -- apart; the third has no intent and takes its label from its `i`.
    ---@type table<string, [string, TranscriptTextPiece|TranscriptThoughtPiece|TranscriptToolCallPiece]>
    local pieces = {
      first_thought = {
        records.thinking_piece(first_thought, { { "duration", 900 } }),
        { kind = "thought", text = first_thought },
      },
      second_thought = {
        records.thinking_piece(second_thought, { { "duration", 400 } }),
        { kind = "thought", text = second_thought },
      },
      first_text = { records.text_piece(first_text), { kind = "text", text = first_text } },
      last_text = { records.text_piece(last_text), { kind = "text", text = last_text } },
      reading_call = {
        records.tool_call_piece(
          "abcde_5AbCdEfGhIjKlMnOpQrStUvW",
          "read",
          { { "path", "example.lua" }, { "limit", 20 } },
          "Reading the example file"
        ),
        {
          kind = "tool_call",
          id = "abcde_5AbCdEfGhIjKlMnOpQrStUvW",
          tool = "read",
          label = "Reading the example file",
          arguments = { { name = "limit", json = "20" }, { name = "path", text = "example.lua" } },
        },
      },
      listing_call = {
        records.tool_call_piece(
          "abcd_2AbCdEfGhIjKlMnOpQrStUv",
          "bash",
          { { "command", "ls -la\n" }, { "timeout", 30 } },
          "Listing the example directory"
        ),
        {
          kind = "tool_call",
          id = "abcd_2AbCdEfGhIjKlMnOpQrStUv",
          tool = "bash",
          label = "Listing the example directory",
          arguments = { { name = "command", text = "ls -la\n" }, { name = "timeout", json = "30" } },
        },
      },
      searching_call = {
        records.tool_call_piece("abcde_6AbCdEfGhIjKlMnOpQrStUvW", "grep", {
          { "pattern", "local example" },
          { "i", "Searching for the example" },
          { "ignoreCase", false },
        }),
        {
          kind = "tool_call",
          id = "abcde_6AbCdEfGhIjKlMnOpQrStUvW",
          tool = "grep",
          label = "Searching for the example",
          arguments = {
            { name = "ignoreCase", json = "false" },
            { name = "pattern", text = "local example" },
          },
        },
      },
    }
    -- Each record: what it holds, then the names of its pieces in its order.
    ---@type [string, string[]][]
    local assistant_records = {
      {
        "a thought, text, two calls, a thought and text",
        {
          "first_thought",
          "first_text",
          "reading_call",
          "listing_call",
          "second_thought",
          "last_text",
        },
      },
      { "three calls in a row", { "reading_call", "listing_call", "searching_call" } },
      { "a thought then a call", { "first_thought", "reading_call" } },
      { "a thought, text, then a call", { "first_thought", "first_text", "reading_call" } },
      { "text then a call", { "first_text", "listing_call" } },
      {
        "a thought, a call, a thought, then text",
        { "first_thought", "searching_call", "second_thought", "last_text" },
      },
      {
        "two thoughts then two calls",
        { "first_thought", "second_thought", "listing_call", "reading_call" },
      },
      { "the same text twice, side by side", { "first_text", "first_text" } },
      { "the same thought twice, side by side", { "second_thought", "second_thought" } },
      { "the same call twice, side by side", { "reading_call", "reading_call" } },
      { "text, a thought, then the same text", { "last_text", "first_thought", "last_text" } },
      { "a call, text, then the same call", { "listing_call", "first_text", "listing_call" } },
    }
    for _, assistant_record in ipairs(assistant_records) do
      ---@type string[]
      local written = {}
      ---@type (TranscriptTextPiece|TranscriptThoughtPiece|TranscriptToolCallPiece)[]
      local expected = {}
      for index, name in ipairs(assistant_record[2]) do
        written[index] = pieces[name][1]
        expected[index] = pieces[name][2]
      end
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.assistant_record(written)),
        { kind = "response_part", pieces = expected },
        "an assistant record holding " .. assistant_record[1]
      )
    end
  end
)

test(
  "text that is not valid JSON, a JSON value that is not an object, and an object with no "
    .. "type or a type that is not text are each unrecognised, named, and nothing is raised "
    .. "or printed",
  function()
    local prompt = records.prompt_record("Read the example file.")
    -- Each text with what it is.
    ---@type [string, string][]
    local texts = {
      { "plain words", "Read the example file." },
      { "a prompt record cut off half-way", prompt:sub(1, math.floor(#prompt / 2)) },
      { "empty text", "" },
      { "blank text of spaces", "   " },
      { "blank text of a tab", "\t" },
      { "a list holding a prompt record", "[" .. prompt .. "]" },
      { "text", '"message"' },
      { "a number", "3" },
      { "true", "true" },
      { "null", "null" },
      { "the empty object", "{}" },
      { "a prompt record with no type", records.record_with_type(prompt, nil) },
    }
    ---@type [string, any][]
    local types_not_text = {
      { "null", vim.NIL },
      { "a number", 3 },
      { "true", true },
      { "a list holding message", { "message" } },
      { "an object", { type = "message" } },
    }
    for _, type_not_text in ipairs(types_not_text) do
      texts[#texts + 1] = {
        "a prompt record whose type is " .. type_not_text[1],
        records.record_with_type(prompt, type_not_text[2]),
      }
    end
    for _, text in ipairs(texts) do
      assert_unrecognised(contribution_without_raising_or_printing(text[1], text[2]), text[1])
    end
  end
)

test(
  "a title record holding a title states it exactly and nothing else, whoever set it and "
    .. "whatever its padding, and one whose title is empty or blank states nothing",
  function()
    --- The title records holding `title`, set automatically, by the user and
    --- by no one named, each with the builder's pad, an empty pad and none,
    --- each beside what follows "a title record " in its check's name.
    ---@param title string
    ---@param description string what follows "a title record " for each of them
    ---@return [string, string][]
    local function title_records_holding(title, description)
      ---@type [string, string][]
      local as_set = {
        { "set by no one named", records.title_record(title) },
        { "set automatically", records.title_record(title, "auto") },
        { "set by the user", records.title_record(title, "user") },
      }
      ---@type [string, string][]
      local title_records = {}
      for _, set in ipairs(as_set) do
        local described = description .. ", " .. set[1]
        local with_an_empty_pad, pads_emptied = set[2]:gsub('"pad":" *"', '"pad":""')
        assert_eq(pads_emptied, 1, "the pads emptied in a title record " .. described)
        local with_no_pad, pads_removed = set[2]:gsub(',"pad":" *"', "")
        assert_eq(pads_removed, 1, "the pads removed from a title record " .. described)
        vim.list_extend(title_records, {
          { described, set[2] },
          { described .. ", with an empty pad", with_an_empty_pad },
          { described .. ", with no pad", with_no_pad },
        })
      end
      return title_records
    end

    local title = ' The "example" title:\tcaf\195\169 \226\128\148 done '
    for _, title_record in ipairs(title_records_holding(title, "holding a title")) do
      _H.assert_deep_eq(
        transcript_format.contribution_of(title_record[2]),
        { kind = "session_facts", title = title },
        "the facts of a title record " .. title_record[1]
      )
    end

    local filling_title = string.rep("x", 174)
    local filled_record = records.title_record(filling_title)
    _H.assert_match(filled_record, '"pad":""}$', "the pad of a title record its title fills")
    _H.assert_deep_eq(
      transcript_format.contribution_of(filled_record),
      { kind = "session_facts", title = filling_title },
      "the facts of a title record its title fills"
    )

    for _, blank in ipairs({ "", " ", " \t\n\r " }) do
      local description = "whose title is " .. vim.json.encode(blank)
      for _, title_record in ipairs(title_records_holding(blank, description)) do
        _H.assert_deep_eq(
          transcript_format.contribution_of(title_record[2]),
          { kind = "session_facts" },
          "the facts of a title record " .. title_record[1]
        )
      end
    end
  end
)

test(
  "an assistant record holding no pieces is a part of a response whose pieces are an empty "
    .. "list, whether it stopped, failed or was aborted, its error message not carried",
  function()
    ---@type string[]
    local stop_reasons = { "stop", "error", "aborted" }
    -- Each error message a record carries, by what it is: a made-up one,
    -- then none.
    ---@type { naming: string, error_message: string? }[]
    local error_messages = {
      {
        naming = "an error message",
        error_message = "An example failure: the request was refused.",
      },
      { naming = "no error message" },
    }
    for _, stop_reason in ipairs(stop_reasons) do
      for _, error_message in ipairs(error_messages) do
        local described = "an assistant record holding no pieces, its stop reason "
          .. vim.json.encode(stop_reason)
          .. ", with "
          .. error_message.naming
        local contribution = transcript_format.contribution_of(
          records.failed_assistant_record(stop_reason, error_message.error_message)
        )
        _H.assert_deep_eq(contribution, { kind = "response_part", pieces = {} }, described)
        _H.assert_true(vim.islist(contribution.pieces), "the pieces of " .. described .. ", a list")
      end
    end
  end
)

test(
  "an argument that is not text is no record: nil, a number, a boolean, a table, a function or "
    .. "vim.NIL, or no argument at all, gets an unrecognised contribution, a second argument "
    .. "changes nothing, and nothing is raised or printed",
  function()
    local prompt = records.prompt_record("Read the example file.")
    --- An argument that is not text handed to `contribution_of`, and how a
    --- failure names it.
    ---@class TranscriptContributionArgumentThatIsNotText
    ---@field description string
    ---@field value number|boolean|table|function|vim.NIL|nil

    ---@type TranscriptContributionArgumentThatIsNotText[]
    local arguments_that_are_not_text = {
      { description = "nil" },
      { description = "the number 3", value = 3 },
      { description = "true", value = true },
      { description = "false", value = false },
      { description = "a table holding a prompt record's fields", value = vim.json.decode(prompt) },
      {
        description = "a function returning a prompt record",
        value = function()
          return prompt
        end,
      },
      { description = "vim.NIL", value = vim.NIL },
    }
    assert_unrecognised(contribution_without_raising_or_printing("no argument"), "no argument")
    local of_the_prompt_alone = transcript_format.contribution_of(prompt)
    assert_eq(of_the_prompt_alone.kind, "turn_start", "a prompt record alone")
    for _, argument in ipairs(arguments_that_are_not_text) do
      assert_unrecognised(
        contribution_without_raising_or_printing(
          argument.description,
          -- Invalid on purpose: an argument that is not text is no record.
          ---@diagnostic disable-next-line: param-type-mismatch
          argument.value
        ),
        argument.description
      )
      local after_the_prompt = "a prompt record, then " .. argument.description
      _H.assert_deep_eq(
        contribution_without_raising_or_printing(
          after_the_prompt,
          prompt,
          -- Invalid on purpose: a second argument is no part of the record.
          ---@diagnostic disable-next-line: param-type-mismatch
          argument.value
        ),
        of_the_prompt_alone,
        after_the_prompt
      )
    end
  end
)

test(
  "blank text of an assistant record adds no piece to the part of a response, the pieces "
    .. "around it in order, and text with anything visible is kept whole",
  function()
    local thought = "First, find where the example file is read."
    local first_text = "The example file is read once."
    local last_text = "It is read in example.lua, line 3."
    ---@type TranscriptToolCallPiece
    local reading_call = {
      kind = "tool_call",
      id = "abcde_7AbCdEfGhIjKlMnOpQrStUvW",
      tool = "read",
      label = "Reading the example file",
      arguments = { { name = "path", text = "example.lua" } },
    }
    for _, blank in ipairs(blank_texts) do
      local blank_piece = records.text_piece(blank)
      local described = "an assistant record whose only piece is the text "
        .. vim.json.encode(blank)
      local contribution =
        transcript_format.contribution_of(records.assistant_record({ blank_piece }))
      _H.assert_deep_eq(contribution, { kind = "response_part", pieces = {} }, described)
      _H.assert_true(vim.islist(contribution.pieces), "the pieces of " .. described .. ", a list")

      _H.assert_deep_eq(
        transcript_format.contribution_of(records.assistant_record({
          blank_piece,
          records.thinking_piece(thought, { { "duration", 900 } }),
          blank_piece,
          records.tool_call_piece(
            reading_call.id,
            reading_call.tool,
            { { "path", "example.lua" } },
            reading_call.label
          ),
          blank_piece,
          records.text_piece(first_text),
          blank_piece,
          records.text_piece(last_text),
          blank_piece,
        })),
        {
          kind = "response_part",
          pieces = {
            { kind = "thought", text = thought },
            reading_call,
            { kind = "text", text = first_text },
            { kind = "text", text = last_text },
          },
        },
        "an assistant record holding the text "
          .. vim.json.encode(blank)
          .. " before, between and after a thought, a call and two texts"
      )
    end

    for _, kept in ipairs(texts_that_are_not_blank) do
      _H.assert_deep_eq(
        transcript_format.contribution_of(records.assistant_record({ records.text_piece(kept) })),
        { kind = "response_part", pieces = { { kind = "text", text = kept } } },
        "an assistant record whose only piece is the text " .. vim.json.encode(kept)
      )
    end
  end
)

test(
  "a change of title states its new title exactly and nothing else, whoever set it, each its "
    .. "own whichever is asked first, and one to a blank title states nothing",
  function()
    local title = ' The "example" title:\tcaf\195\169 \226\128\148 done '
    local later_title = " A later\ttitle \226\128\148 renamed "
    _H.assert_match(
      records.title_change_record(later_title, "auto", title),
      '^{"type":"title_change","id":"[^"]+","parentId":"[^"]+","timestamp":"[^"]+",'
        .. '"runtime":{"version":"[^"]+"},"title":".+","source":"auto",'
        .. '"previousTitle":".+","trigger":"[^"]+"}$',
      "a later change of title, its members in a real one's order"
    )

    for _, source in ipairs({ "auto", "user" }) do
      local set_by = ", set by " .. (source == "auto" and "the harness" or "the user")
      ---@type [string, string, string][]
      local changes = {
        {
          "the first change of title" .. set_by,
          records.title_change_record(title, source),
          title,
        },
        {
          "a later change of title" .. set_by,
          records.title_change_record(later_title, source, title),
          later_title,
        },
      }
      for _, index in ipairs({ 2, 1, 2, 1 }) do
        _H.assert_deep_eq(
          transcript_format.contribution_of(changes[index][2]),
          { kind = "session_facts", title = changes[index][3] },
          "the facts of " .. changes[index][1]
        )
      end

      for _, blank in ipairs({ "", " ", " \t\n\r " }) do
        local to_blank = " to " .. vim.json.encode(blank) .. set_by
        _H.assert_deep_eq(
          transcript_format.contribution_of(records.title_change_record(blank, source)),
          { kind = "session_facts" },
          "the facts of the first change of title" .. to_blank
        )
        _H.assert_deep_eq(
          transcript_format.contribution_of(records.title_change_record(blank, source, title)),
          { kind = "session_facts" },
          "the facts of a later change of title" .. to_blank
        )
      end
    end
  end
)

test(
  "the kinds of contribution and of piece are closed lists of names the module owns, each "
    .. "name once, none named after a role or a record type of the format",
  function()
    -- Each list: its name in the module, the list, and its names sorted.
    ---@type [string, string[], string[]][]
    local lists = {
      {
        "CONTRIBUTION_KINDS",
        transcript_format.CONTRIBUTION_KINDS,
        {
          "compaction",
          "response_part",
          "session_facts",
          "step_result",
          "turn_start",
          "unrecognised",
        },
      },
      { "PIECE_KINDS", transcript_format.PIECE_KINDS, { "image", "text", "thought", "tool_call" } },
    }
    ---@type string[]
    local names_of_the_format = { "message", "user", "assistant", "toolResult", "session", "title" }
    for _, list in ipairs(lists) do
      local list_name, kinds, expected = list[1], list[2], list[3]
      _H.assert_true(vim.islist(kinds), list_name .. ", a list: " .. vim.inspect(kinds))
      ---@type string[]
      local sorted_kinds = vim.list_extend({}, kinds)
      table.sort(sorted_kinds)
      _H.assert_deep_eq(sorted_kinds, expected, "the names in " .. list_name .. ", sorted")
      for _, name in ipairs(names_of_the_format) do
        _H.assert_false(vim.list_contains(kinds, name), list_name .. " naming " .. name)
      end
    end
  end
)

test(
  "a blank thought adds no piece to the part of a response, with its signature or without, "
    .. "the pieces around it in order, and a thought with anything visible is kept whole",
  function()
    local thought = "First, find where the example file is read."
    local text = "It is read in example.lua, line 3."
    ---@type TranscriptToolCallPiece
    local reading_call = {
      kind = "tool_call",
      id = "abcde_8AbCdEfGhIjKlMnOpQrStUvW",
      tool = "read",
      label = "Reading the example file",
      arguments = { { name = "path", text = "example.lua" } },
    }
    ---@param thinking string
    ---@return [string, string][]
    local function pieces_of_thinking(thinking)
      return {
        { "with its signature", records.thinking_piece(thinking, { { "duration", 900 } }) },
        {
          "with no signature",
          records.object({ { "type", "thinking" }, { "thinking", thinking } }),
        },
      }
    end
    for _, blank in ipairs(blank_texts) do
      for _, blank_piece in ipairs(pieces_of_thinking(blank)) do
        local described = "an assistant record whose only piece is the thought "
          .. vim.json.encode(blank)
          .. ", "
          .. blank_piece[1]
        local contribution =
          transcript_format.contribution_of(records.assistant_record({ blank_piece[2] }))
        _H.assert_deep_eq(contribution, { kind = "response_part", pieces = {} }, described)
        _H.assert_true(vim.islist(contribution.pieces), "the pieces of " .. described .. ", a list")

        _H.assert_deep_eq(
          transcript_format.contribution_of(records.assistant_record({
            blank_piece[2],
            records.thinking_piece(thought),
            blank_piece[2],
            records.tool_call_piece(
              reading_call.id,
              reading_call.tool,
              { { "path", "example.lua" } },
              reading_call.label
            ),
            blank_piece[2],
            records.text_piece(text),
            blank_piece[2],
          })),
          {
            kind = "response_part",
            pieces = {
              { kind = "thought", text = thought },
              reading_call,
              { kind = "text", text = text },
            },
          },
          "an assistant record holding the thought "
            .. vim.json.encode(blank)
            .. ", "
            .. blank_piece[1]
            .. ", before, between and after a thought, a call and text"
        )
      end
    end

    for _, kept in ipairs(texts_that_are_not_blank) do
      for _, kept_piece in ipairs(pieces_of_thinking(kept)) do
        _H.assert_deep_eq(
          transcript_format.contribution_of(records.assistant_record({ kept_piece[2] })),
          { kind = "response_part", pieces = { { kind = "thought", text = kept } } },
          "an assistant record whose only piece is the thought "
            .. vim.json.encode(kept)
            .. ", "
            .. kept_piece[1]
        )
      end
    end
  end
)

test(
  "a record's text with its line ending still attached gets the contribution of the same "
    .. "text without it, and a text that is nothing but a line ending is a blank record",
  function()
    local call_id = "abcde_0AbCdEfGhIjKlMnOpQrStUvW"
    local prompt_text = "Read the example file,\n\tthen summarise it.\n"
    local response_text = "The example file, in short:\n"
    local result_text = 'example.lua:3:  local example = 2\n\t"quoted"\n'
    -- Each record's bare text, what it is, and the contribution of that text,
    -- its last piece ending in one line feed inside the record.
    ---@type [string, string, TranscriptContribution][]
    local bare_records = {
      {
        "a prompt record",
        records.prompt_record(prompt_text),
        {
          kind = "turn_start",
          author = "user",
          time = 1767323045678,
          pieces = { { kind = "text", text = prompt_text } },
        },
      },
      {
        "an assistant record",
        records.assistant_record({ records.text_piece(response_text) }),
        { kind = "response_part", pieces = { { kind = "text", text = response_text } } },
      },
      {
        "a tool result record",
        records.tool_result_record(call_id, result_text),
        {
          kind = "step_result",
          step_id = call_id,
          has_failed = false,
          pieces = { { kind = "text", text = result_text } },
        },
      },
    }
    ---@type [string, string][]
    local endings = {
      { "a line feed", "\n" },
      { "a carriage return and a line feed", "\r\n" },
      { "spaces", "  " },
    }
    for _, bare in ipairs(bare_records) do
      _H.assert_deep_eq(transcript_format.contribution_of(bare[2]), bare[3], bare[1])
      for _, ending in ipairs(endings) do
        _H.assert_deep_eq(
          transcript_format.contribution_of(bare[2] .. ending[2]),
          bare[3],
          bare[1] .. " followed by " .. ending[1]
        )
      end
    end
    for _, ending in ipairs({ endings[1], endings[2] }) do
      local blank_record = "a text that is nothing but " .. ending[1]
      assert_unrecognised(
        contribution_without_raising_or_printing(blank_record, ending[2]),
        blank_record
      )
    end
  end
)

test(
  "a prompt, an assistant record and a tool result record with no content, or content that "
    .. "is not a list of pieces, each get a contribution, and nothing is raised or printed",
  function()
    -- Each record, its content the empty list, with what it is.
    ---@type [string, string][]
    local message_records = {
      { "a prompt", records.prompt_record_holding({}) },
      { "an assistant record", records.assistant_record({}) },
      {
        "a tool result record",
        records.tool_result_record_holding("abcde_9AbCdEfGhIjKlMnOpQrStUvW", {}),
      },
    }
    -- Each content with what it is, written in place of the empty list.
    ---@type [string, string][]
    local contents = {
      { "no content", "" },
      { "content that is null", '"content":null,' },
      { "content that is a number", '"content":3,' },
      { "content that is an object", '"content":{"type":"text","text":"Read the example file."},' },
      { "content that is text", '"content":"Read the example file.",' },
      { "a list holding text", '"content":["Read the example file."],' },
      { "a list holding a number", '"content":[3],' },
      { "a list holding null", '"content":[null],' },
      { "a list holding a list", '"content":[["Read the example file."]],' },
      { "a list holding an object with no type", '"content":[{"text":"Read the example file."}],' },
    }
    for _, message_record in ipairs(message_records) do
      for _, content in ipairs(contents) do
        local described = message_record[1] .. " with " .. content[1]
        local record, substitutions = message_record[2]:gsub('"content":%[%],', content[2], 1)
        assert_eq(substitutions, 1, "the content replaced in " .. described)
        contribution_without_raising_or_printing(described, record)
      end
    end
  end
)

test(
  "a tool call and the result answering it carry the same step id, byte for byte, "
    .. "and two ids differing only in the case of a letter or in their last character stay different",
  function()
    ---@type [string, string][]
    local ids = {
      { "of 30 characters", "abcde_0CdEfGhIjKlMnOpQrStUvWxY" },
      { "of 30 characters differing in case", "abcde_0cdEfGhIjKlMnOpQrStUvWxY" },
      { "of 30 characters differing in its last", "abcde_0CdEfGhIjKlMnOpQrStUvWxZ" },
      { "of 28 characters", "abcd_3AbCdEfGhIjKlMnOpQrStUv" },
      { "of 28 characters differing in case", "abcd_3abCdEfGhIjKlMnOpQrStUv" },
      { "of 28 characters differing in its last", "abcd_3AbCdEfGhIjKlMnOpQrStUw" },
      { "with a space at either end", " abcde_0CdEfGhIjKlMnOpQrStUvWxY " },
    }
    for _, named in ipairs(ids) do
      local description, id = named[1], named[2]
      local call = transcript_format.contribution_of(
        call_holding(id, "Reading the example", { { "path", "example.lua" } })
      )
      local result = transcript_format.contribution_of(records.tool_result_record(id, "done\n"))
      assert_eq(call.kind, "response_part", "the call with an id " .. description)
      ---@cast call TranscriptResponsePart
      local piece = call.pieces[1]
      assert_eq(piece.kind, "tool_call", "the piece of the call with an id " .. description)
      ---@cast piece TranscriptToolCallPiece
      assert_eq(result.kind, "step_result", "the result with an id " .. description)
      ---@cast result TranscriptStepResult
      assert_eq(piece.id, id, "the id of the call's step, byte for byte, " .. description)
      assert_eq(result.step_id, id, "the step id of the result, byte for byte, " .. description)
    end
  end
)

_H.finish()
