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

--- The module as the cases reach it: its own fields, except that every
--- contribution `contribution_of` gives is first checked to be named in
--- `CONTRIBUTION_KINDS` and the question is then kept in `questions_asked`.
--- The record text is handed over as given, however many arguments and of
--- whatever type.
---@module "andrew.jsonl.transcript_format"
local transcript_format = setmetatable({
  ---@param ... any
  ---@return TranscriptContribution
  contribution_of = function(...)
    local contribution = module_as_loaded.contribution_of(...)
    _H.assert_true(
      vim.list_contains(module_as_loaded.CONTRIBUTION_KINDS, contribution.kind),
      "a contribution named in CONTRIBUTION_KINDS: " .. vim.inspect(contribution)
    )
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
    --- A record of the given type with what most records have after it (an
    --- id, a parent id and a timestamp), then the given fields, in the
    --- order given.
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
    ---@type [string, any]
    local runtime = { "runtime", { version = "1.2.3" } }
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

_H.finish()
